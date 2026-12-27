#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Open a project whose configuration.h5 is missing or damaged (GH F1, STB-03).

FileDB keeps the previous saved version (.bak) and the file of an interrupted
save (.tmp) next to configuration.h5. A folder that has local.cfg and either a
configuration.h5 or a usable recovery file is a project. Before it is opened
the user is asked whether to restore it from the newest recovery file.
"""

import asyncio
import errno
import logging
import os
import uuid
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QMessageBox

from su2flow_ui.coredb.filedb import FileDB

logger = logging.getLogger(__name__)

_notices = set()   # keeps the non-modal notices alive until they close


def _tr(text):
    return QCoreApplication.translate('ProjectRecovery', text)


def isProjectDirectory(directory: Path) -> bool:
    """local.cfg plus configuration.h5, or plus a recovery file for it."""
    if not (directory / 'local.cfg').is_file() and not (directory / 'local.cfg.corrupt').is_file():
        return False        # the second: an unreadable local.cfg, which an earlier version moved aside
    return FileDB.exists(directory) or bool(FileDB.findRecoveryCandidates(directory))


def resolveProjectDirectory(directory: Path):
    """The project folder that holds *directory* (itself or a parent), or None."""
    for candidate in [directory, *directory.parents]:
        if isProjectDirectory(candidate):
            return candidate
    return None


def noProjectText(path) -> str:
    """Why *path* opens no project: nothing is there, or it is something else."""
    path = Path(path)
    # A line of a message may otherwise end after "C:". U+2060 forbids that and takes no space.
    shown = str(path).replace(':', ':\u2060')
    try:
        there = path.exists()
    except OSError:         # a drive or server that does not answer
        there = False
    if there:
        return _tr('{0} is not an SU2Flow project.').format(shown)
    if path.suffix.lower() == '.su2flow':
        return _tr('This project file is not there. It may have been moved, renamed or deleted.\n\n{0}').format(shown)
    return _tr('This project folder is not there. It may have been moved, renamed or deleted.\n\n{0}').format(shown)


async def _ask(parent, title, text, noText=None):
    """Restore / Cancel without a nested event loop. True for Restore. With *noText* a button of that name
    stands between them. False for it, None for Cancel, Esc and X."""
    box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=parent)
    box.addButton(QMessageBox.StandardButton.Yes)
    box.button(QMessageBox.StandardButton.Yes).setText(_tr('Restore'))
    if noText:
        box.addButton(QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.No).setText(noText)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(QMessageBox.StandardButton.Yes)
    box.setWindowModality(Qt.WindowModality.ApplicationModal)
    future = asyncio.get_running_loop().create_future()

    def finished(_result):
        if not future.done():
            clicked = box.clickedButton()
            answer = box.standardButton(clicked) if clicked is not None else None
            future.set_result({QMessageBox.StandardButton.Yes: True,
                               QMessageBox.StandardButton.No: False}.get(answer))

    box.finished.connect(finished)
    box.open()
    return await future


async def _askUnsaved(parent, title, text):
    """Restore / Open saved version / Cancel: True, False, None."""
    return await _ask(parent, title, text, noText=_tr('Open saved version'))


async def offerRestore(parent, directory: Path, ask=_ask, askUnsaved=_askUnsaved) -> bool:
    """If configuration.h5 in *directory* is missing or damaged and a
    recovery file exists, ask to restore it and do so on Restore.

    STB-04: if configuration.h5 is fine but an autosaved recovery copy of
    unsaved changes is newer, ask whether to restore those changes or to open
    the saved version. Without a choice nothing is opened and the copy stays.

    Returns True when the project can be opened (nothing to restore, or
    restored, or the saved version chosen), False when the user cancelled or
    the restore failed.
    """
    candidates = await asyncio.to_thread(FileDB.findRecoveryCandidates, directory)
    if not candidates:
        return True

    candidate = candidates[0]
    saved = datetime.fromtimestamp(candidate.mtime).strftime('%Y-%m-%d %H:%M')
    mainIsFine = await asyncio.to_thread(FileDB.isReadable, Path(directory) / FileDB.FILE_NAME)
    if candidate.kind == 'recovery' and mainIsFine:
        text = _tr('This project has changes from {0} that were not saved. Restore them?\n\n'
                   'Open saved version discards these changes with the next save or close. '
                   'Cancel opens nothing and keeps them.').format(saved)
        restore = await askUnsaved(parent, _tr('Open project'), text)
        if restore is None:
            return False
        if not restore:
            return True   # open the saved version; the copy goes on the next save or close
    else:
        text = _tr('The saved project has lost its mesh and settings. The copy {0} (saved {1}) still has them. '
                   'Restore it?' if mainIsFine else
                   'configuration.h5 is missing or damaged. Restore from {0} (saved {1})?').format(
            candidate.path.name, saved)
        if not await ask(parent, _tr('Open project'), text):
            return False

    try:
        await asyncio.to_thread(FileDB.restoreFromCandidate, directory, candidate.path)
    except OSError as e:
        logger.warning('Restoring %s from %s failed', directory, candidate.path, exc_info=True)
        box = QMessageBox(QMessageBox.Icon.Warning, _tr('Open project'),
                          _tr('The project could not be restored.\n\n{0}').format(str(e)),
                          parent=parent)
        _showNonModal(box)
        return False
    return True


def showRecoveredNotice(parent, recoveredFrom):
    """Non-modal notice after an open that restored the previous saved version."""
    if recoveredFrom is None:
        return None
    box = QMessageBox(
        QMessageBox.Icon.Information, _tr('Project restored'),
        _tr('configuration.h5 could not be read. The previous saved version ({0}) was restored; '
            'changes made after that save may be missing.').format(Path(recoveredFrom).name),
        parent=parent)
    _showNonModal(box)
    return box


def showLocalSettingsNotice(parent):
    """Non-modal notice after an open that found an unreadable local.cfg."""
    return showNotice(parent, _tr('Project settings'), _tr(
        'local.cfg of this project could not be read, so its settings were reset: the number of cores is the default '
        'and the states of the batch runs are empty. The case itself is not affected. '
        'The old file is kept as local.cfg.corrupt.'))


def showNotice(parent, title, text):
    """A non-modal warning that does not stop the user's work."""
    box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=parent)
    _showNonModal(box)
    return box


def _showNonModal(box: QMessageBox):
    box.setWindowModality(Qt.WindowModality.NonModal)
    box.setModal(False)
    _notices.add(box)
    box.finished.connect(lambda _r: _notices.discard(box))
    box.show()

# Several windows (2026-12-23; module tail). A project that another window has open is refused before anything in
# its folder is read, restored or asked about. Every way to open a project asks offerRestore first.
_offerRestoreOfFreeProject = offerRestore


def openElsewhere(directory: Path) -> bool:
    """Another process holds the lock of this project. The system frees the lock of a process that ended."""
    from su2flow_ui.coredb.project import Project
    from su2flow.open_here import open_elsewhere
    directory = Path(directory).resolve()
    if Project.loaded() and getattr(Project.instance(), '_settings', None) is not None and Project.instance().path == directory:
        return False
    return open_elsewhere(directory)


def openElsewhereText(directory: Path) -> str:
    return _tr('{0} is open in another SU2Flow window. Nothing was opened here.').format(Path(directory).name)


def writeProblem(directory: Path):
    """Why the project in *directory* cannot be opened from there, or None. An open project keeps its working
    copy and local.cfg in its folder."""
    directory = Path(directory)
    settings = directory / 'local.cfg'
    text = None
    if os.name == 'nt' and settings.is_file() and not os.access(settings, os.W_OK):
        text = _tr('The files of {0} are read-only.')
    else:
        probe = directory / f'.su2flow-{uuid.uuid4().hex}.tmp'
        try:
            with open(probe, 'xb'):
                pass
            probe.unlink()
        except PermissionError:
            text = _tr('SU2Flow may not write in the folder {0}.')
        except OSError as e:
            if e.errno != errno.EROFS:
                return None     # the open reports it
            text = _tr('The drive of {0} is read-only.')
    return text and text.format(directory) + _tr(
        ' Nothing was opened. Copy the project to a folder where you can write, take the Read-only mark off the '
        'copied files and open the copy.')


def damagedText(directory: Path) -> str:
    return _tr('configuration.h5 in {0} is damaged or is not a project file, and there is no copy beside it to '
               'restore. Put a backup of this file in the folder and open the project again, or start a new '
               'project.').format(directory)


def isBeyondRepair(directory: Path) -> bool:
    """configuration.h5 is damaged and nothing beside it can replace it."""
    return FileDB.isDamaged(Path(directory) / FileDB.FILE_NAME) and not FileDB.findRecoveryCandidates(directory)


def openRefusal(directory: Path):
    """(reason, text) when the project cannot be opened here, else None. Found before the open project is closed.
    Blocking."""
    if openElsewhere(directory):
        return 'open_elsewhere', openElsewhereText(directory)
    if (text := writeProblem(directory)) is not None:
        return 'read_only', text
    if isBeyondRepair(directory):
        return 'damaged', damagedText(directory)
    return None


async def offerRestore(parent, directory: Path, ask=_ask, askUnsaved=_askUnsaved) -> bool:
    if (refused := await asyncio.to_thread(openRefusal, directory)) is not None:
        box = QMessageBox(QMessageBox.Icon.Warning, _tr('Project Open Error'), refused[1], parent=parent)
        _showNonModal(box)
        return False
    return await _offerRestoreOfFreeProject(parent, directory, ask, askUnsaved)
