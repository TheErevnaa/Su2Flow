#!/usr/bin/env python
# -*- coding: utf-8 -*-

import asyncio
import logging
from datetime import datetime
from pathlib import Path

import qasync

from filelock import Timeout

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QMessageBox

from widgets.async_message_box import AsyncMessageBox
from su2flow_core import vtk_threads

from su2flow_ui.app import app
from su2flow_ui.core_utils import tasks
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb import temp_project
from su2flow_ui.coredb.app_settings import AppSettings
from su2flow_ui.core_utils.project_path_check import projectPathError
from su2flow_ui.coredb.filedb import FileDB
from su2flow_ui.coredb.project import Project, ProjectOpenType, removeTempProjectFolder
from su2flow_ui.view.main_window.project_recovery import (
    noProjectText, offerRestore, resolveProjectDirectory, showRecoveredNotice)


logger = logging.getLogger(__name__)


class StartWindowApp(QObject):
    def __init__(self):
        super().__init__()

        self._applicationLock = None
        self._tempScanDone = False

        app.restarted.connect(self._restart)
        app.projectCreated.connect(self._openProject)

    async def start(self, path=None):
        vtk_threads.vtkThreadLock = asyncio.Lock()

        recoverable = await self._scanTempProjects()

        if path is not None:
            # CLI argument — open existing project directly
            await self._projectSelected(path)
            return

        # STB-13: a temp project left by a crash, with unsaved changes in its
        # recovery copy, is offered once before a fresh one is created.
        # Several windows may start after one crash: each folder is offered by one of them.
        for directory, candidate in recoverable:
            offer = await asyncio.to_thread(temp_project.takeOffer, directory)
            if offer is None:
                continue
            try:
                if await self._offerTempProjectRecovery(directory, candidate):
                    return
            finally:
                offer.release()
            break

        # No project specified — create temp project and open directly
        await self._createTempProject()

    async def _scanTempProjects(self) -> list:
        """STB-13, once per process: find temp projects left in the system
        temp folder, start removing the stale ones in the background and
        return the ones with a recovery copy, newest first."""
        if self._tempScanDone:
            return []
        self._tempScanDone = True
        try:
            scan = await asyncio.to_thread(temp_project.scanTempProjects)
        except Exception:
            logger.warning('Scanning the temp folder for old projects failed', exc_info=True)
            return []
        if scan.stale:
            tasks.spawn(self._removeStaleTempProjects(scan.stale), owner=self,
                        name='remove stale temp projects')
        return scan.recoverable

    async def _removeStaleTempProjects(self, folders):
        try:
            await asyncio.to_thread(temp_project.removeStaleTempProjects, folders)
        except Exception:
            logger.warning('Removing old temp projects failed', exc_info=True)

    async def _offerTempProjectRecovery(self, directory, candidate) -> bool:
        """Ask whether to reopen an unsaved temp project from its recovery
        copy. True when it was opened. A No removes the recovery copy, so the
        folder is swept once it is stale. Cancel, Esc and X keep it: the next start asks again."""
        saved = datetime.fromtimestamp(candidate.mtime).strftime('%Y-%m-%d %H:%M')
        reply = await AsyncMessageBox().question(
            None, self.tr('Recover unsaved project'),
            self.tr('SU2Flow closed before this project was saved. Open the changes kept up to {0}?'
                    '\n\nNo discards these changes. Cancel keeps them, and the next '
                    'start asks again.').format(saved),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Yes)
        if reply == QMessageBox.StandardButton.No:
            try:
                candidate.path.unlink(missing_ok=True)
            except OSError:
                logger.warning('Could not remove %s', candidate.path, exc_info=True)
        if reply != QMessageBox.StandardButton.Yes:
            return False

        if self._applicationLock is None:
            try:
                self._applicationLock = AppSettings.acquireLock(5)
            except Timeout:
                await self._reportAlreadyRunning()
                return True
        try:
            await asyncio.to_thread(FileDB.restoreFromCandidate, directory, candidate.path)
            await Project.open(Path(directory).resolve(), ProjectOpenType.EXISTING, temp=True)
        except Exception as e:
            logger.exception('Reopening the unsaved project %s failed', directory)
            await AsyncMessageBox().warning(
                None, self.tr('Recover unsaved project'),
                self.tr('The unsaved project could not be opened.\n\n{0}').format(str(e)))
            return False
        await app.openMainWindowStaged()  # R11.24 S: app.openMainWindow() in its own loop turn (su2flow_ui/app.py)
        return True

    async def _createTempProject(self):
        """Create a temporary unsaved project and open the main window."""
        if self._applicationLock is None:
            try:
                self._applicationLock = AppSettings.acquireLock(5)
            except Timeout:
                # Another SU2Flow holds su2flow.lock. Returning silently here left a
                # windowless process running forever (quitOnLastWindowClosed is off
                # and main._start loops), so tell the user and exit instead.
                await self._reportAlreadyRunning()
                return

        # 1. Create temp directory (STB-13: the sweep knows these names)
        temp_dir = temp_project.createTempProjectDirectory()

        if app.window is not None:
            # In-place: close the current project (if any) and open the temp one
            # into the live window. reopen() creates the fresh CoreDB after the
            # old one is destroyed.
            openedProject = await Project.reopen(
                temp_dir.resolve(), ProjectOpenType.NEW, prepareCoreDB=coredb.createDB)
            openedProject.markAsTempProject()
            self._cleanupPendingTempDir()
            await app.openMainWindowStaged()  # R11.24 S: app.openMainWindow() in its own loop turn (su2flow_ui/app.py)
            return

        # 2. Initialize CoreDB with safe defaults
        coredb.createDB()

        # 3. Open as new project (saves CoreDB, creates local.cfg)
        openedProject = await Project.open(temp_dir.resolve(), ProjectOpenType.NEW)

        # 4. Mark as temporary — do NOT add to recent projects
        openedProject.markAsTempProject()

        # 5. Open main window directly
        await app.openMainWindowStaged()  # R11.24 S: app.openMainWindow() in its own loop turn (su2flow_ui/app.py)

    async def _reportAlreadyRunning(self):
        from su2flow_ui.local_api import launch
        if await asyncio.to_thread(launch.refuse_start, 'Another SU2Flow window is open on this computer. '
                                                        'Save the work there, close that window and start again.'):
            app.quit()      # nobody sees a message box of a window that a program started
            return
        await AsyncMessageBox().warning(
            None, self.tr('SU2Flow is already running'),
            self.tr('Another SU2Flow window is already open.\n\n'
                    'Please save your work there, or close it without saving, '
                    'then start SU2Flow again.'))
        app.quit()

    @qasync.asyncSlot()
    async def _restart(self):
        pendingProjectPath = app.pending_project_path
        pendingNewProject = app.pending_new_project
        app.clearPendingProjectAction()

        if pendingNewProject:
            if hasattr(pendingNewProject, 'buildCoreDB'):   # LF: the wizard was accepted first
                return await self._openNewProject(pendingNewProject)
            # Otherwise the wizard builds the CoreDB: close first, in place (Cancel -> temp project).
            if app.window is not None and Project.loaded():
                await Project.closeInPlace()
            # A1-02: parented to the window, so the wizard is modal over it and
            # nothing in the window (Save, Open) runs while no project is open.
            app.plug.createProject(
                app.window,
                on_rejected=self._wizardRejected)
            return

        if pendingProjectPath is not None:
            # _openProject recovers into a temp project in place on failure, so
            # the window is never left stranded — no extra fallback needed here.
            # A1-08: File > Open / Open Recent already offered the restore.
            await self._openProject(
                self._resolveProjectDirectory(Path(pendingProjectPath)),
                ProjectOpenType.EXISTING, restoreOffered=True)
            return

        await self.start()

    def _wizardRejected(self):
        """A cancelled New Project wizard: open a fresh temp project. The
        task is held (owner=self) so it is not dropped half-way."""
        tasks.spawn(self._createTempProject(), owner=self, name='open a temp project')

    @qasync.asyncSlot()
    async def _projectSelected(self, directory):
        path = self._resolveProjectDirectory(Path(directory))
        if path is None:
            # T3-19: a command-line path that is not a project.
            await AsyncMessageBox().warning(None, self.tr('Project Open Error'),
                                            noProjectText(directory))
            await self._createTempProject()
            return
        if (problem := projectPathError(path)) is not None:  # STB-20
            await AsyncMessageBox().warning(None, self.tr('Project Open Error'), problem)
            await self._createTempProject()
            return
        if not await self._openProject(path, ProjectOpenType.EXISTING) and app.window is None:
            await self._createTempProject()     # never a program without a window

    @qasync.asyncSlot()
    async def _openProject(self, path, openType, restoreOffered=False, prepareCoreDB=None):
        # When a window already exists, swap the project in place instead of
        # building a new window (no disappear/reappear flash).
        inPlace = app.window is not None
        openedProject = None

        if (path is not None and openType == ProjectOpenType.EXISTING and not restoreOffered
                and not await offerRestore(app.window, path)):
            # STB-03: the user declined to restore a missing or damaged
            # configuration.h5, so nothing is opened.
            await self._createTempProject()
            return False

        try:
            if path is None:
                raise FileNotFoundError
            if not inPlace:
                openedProject = await Project.open(path.resolve(), openType)
            elif openType == ProjectOpenType.EXISTING:
                # Existing-project switch: close current, then open the target.
                openedProject = await Project.reopen(path.resolve(), openType)
            else:
                # NEW/MESH from the wizard: the CoreDB is already built and the
                # old project was closed in _restart, so just open in place.
                openedProject = await Project.openInPlace(path.resolve(), openType, prepareCoreDB=prepareCoreDB)
        except FileNotFoundError:
            await AsyncMessageBox().warning(None, self.tr('Project Open Error'),
                                            noProjectText(path) if path is not None else       # T3-19
                                            self.tr('{0} is not an SU2Flow project.').format(self.tr('The folder')))
        except Timeout:
            await AsyncMessageBox().warning(None, self.tr('Project Open Error'),
                                            self.tr('{0} is open in another program.').format(path.name))
        except Exception as ex:
            logger.warning('Opening %s failed', path, exc_info=True)
            await AsyncMessageBox().warning(None, self.tr('Project Open Error'),
                                            self.tr('The project could not be opened.\n\n{0}').format(
                                                _osErrorText(ex) if isinstance(ex, OSError)
                                                else str(ex) or type(ex).__name__))

        if openedProject is None:
            if inPlace:
                # The open failed or was rejected, but the window is still live
                # (the singleton was teardown-cleaned, not nulled). Recover into a
                # fresh temp project so the window — and its loading overlay — do
                # not get stranded.
                await self._createTempProject()
                return False
            await Project.close()
            return False

        self._cleanupPendingTempDir()
        await app.openMainWindowStaged()  # R11.24 S: app.openMainWindow() in its own loop turn (su2flow_ui/app.py)
        showRecoveredNotice(app.window, openedProject.recoveredFrom)
        return True

    def _cleanupPendingTempDir(self):
        """Remove the previous temp project's directory, if one was queued for
        deletion. Deferred to here because its lock is only released once the
        in-place project close has run."""
        temp_path = app.pending_cleanup_temp_path
        app.pending_cleanup_temp_path = None
        if temp_path:
            # A1-01: only a provable temp project folder, never the project now open.
            keep = ()
            try:
                if Project.loaded():
                    keep = (Project.instance().path,)
            except Exception:
                logger.debug('No open project to keep', exc_info=True)
            try:
                removeTempProjectFolder(temp_path, keep)
            except Exception:
                logger.exception('Failed to remove temp project directory: %s', temp_path)

    def _resolveProjectDirectory(self, directory: Path):
        return resolveProjectDirectory(directory)

    async def _openNewProject(self, request):
        """LF: the switch an accepted New Project wizard asked for, reached
        after the window's close flow. Only now does the current project close;
        the wizard's CoreDB is made after that (prepareCoreDB), and a failed
        open falls back to a temp project as any failed in-place open does."""
        if app.window is None:
            # Not expected (New Project is a window action): open it fresh.
            if Project.loaded():
                await Project.close()
            request.buildCoreDB()
            return await self._openProject(request.path, request.openType)
        if Project.loaded():
            await Project.closeInPlace()
        return await self._openProject(request.path, request.openType,
                                       prepareCoreDB=request.buildCoreDB)


def _osErrorText(e: OSError) -> str:
    if e.strerror:
        return f'{e.strerror}: {e.filename}' if e.filename else e.strerror
    return str(e) or type(e).__name__


# Backward-compat alias for legacy callers. Will be removed once all
# imports migrate to StartWindowApp.
Baram = StartWindowApp




# R11.8 FF-0985 (2026-12-13; module tail, FF-H712): an open or new a command started shows its error boxes
# ("Project Open Error", "Permission Error") in the status bar and in window.project.status, not as a modal
# that holds every API call (view/main_window/window_host.py, commandErrorBox).  A person's open is unchanged.
from su2flow_ui.view.main_window import window_host as _windowHost  # noqa: E402

AsyncMessageBox = _windowHost.commandErrorBox(AsyncMessageBox)
