"""Open a file in this window. Used by a second start (open_window.py) and by a program that hosts the window.

    open_here(path, chosen=False) -> (code, message)

path     absolute path of a .foammesh or .foamesh file, or of a .su2flow project folder.
chosen   True when the person has already chosen this window for the file. Then only the usual question about
         unsaved changes is asked. Otherwise another case first asks whether to open it as a new project.
returns  at once, without a dialog: ('', '') when the file is taken. Otherwise a code and a sentence for the person,
         and nothing changes: 'busy' (SU2 runs in this window), 'file_refused' (not such a file, or not readable).

Call it in the window thread, with the event loop running. A taken file waits while a dialog is open or a mesh or
project is being read. Then the same case with a new mesh goes to the revision review, the same mesh only gives a
notice, and anything else replaces the open project after the question about unsaved changes. Cancel keeps
everything. Later refusals, such as a damaged file, are shown in the window.
"""
import asyncio
import logging
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from .open_window import SUFFIXES

logger = logging.getLogger(__name__)

TITLE = 'FoamMesh'
PROJECT = '.su2flow'
RUNNING = ('The solver is working in this window, so the mesh stays as it is. Wait until the run ends or stop it. '
           'Then open the file again.')


def forward(window):
    """Bring the window to the front. An open dialog stays above it."""
    if window is None:
        return
    if window.isMinimized():
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
    for widget in filter(None, (window, QApplication.activeModalWidget())):
        widget.raise_()
        widget.activateWindow()
    if not window.isActiveWindow():
        QApplication.alert(window)


def project():
    """The folder of the open project, None while projects change."""
    from su2flow_ui.coredb.project import Project
    return Project.instance().path if Project.loaded() and Project.instance()._settings is not None else None


def waiting(window):
    """True while a file must not touch the window."""
    from su2flow_ui.coredb.project import Project
    from su2flow_ui.view.main_window.main_window import CloseState
    from .import_cancel import current
    host = getattr(window, '_windowCommandHost', None)
    return bool(window is None or project() is None or Project.instance().isSaving
                or not window._loadingOverlay.isHidden() or QApplication.activeModalWidget() is not None
                or current(window) is not None or getattr(window, 'su2_transform_busy', False)
                or getattr(window, '_fileActionsDisabled', None) or window._closeState != CloseState.NONE
                or getattr(window, '_closeRunning', False)
                or host is not None and host.loading())


def choice(window, data):
    """'loaded', 'revision', 'results' (of the old mesh), 'empty' or 'other'."""
    import su2_results
    from su2flow_ui.coredb import coredb
    from .handoff_revision import same_revision
    previous = getattr(window, 'su2_handoff', None) if su2_results.active(window) else None
    if previous and previous['provenance']['caseId'] == data['provenance']['caseId']:
        if same_revision(previous, data):
            return 'loaded'
        return 'results' if window.su2_solution else 'revision'
    return 'other' if previous or coredb.CoreDB().hasMesh() else 'empty'


def open_elsewhere(path):
    """True while another SU2Flow holds the lock of this project."""
    from filelock import Timeout
    from su2flow_ui.core_utils.atomic_io import load_yaml_settings
    from su2flow_ui.coredb.project_settings import ProjectSettings
    settings = ProjectSettings()
    ident = (load_yaml_settings(path/'local.cfg') or {}).get('case_uuid')
    if not ident or not settings.load(ident) or not settings.path or Path(settings.path) != path.resolve():
        return False        # new here, moved or copied: opening it gives it settings of its own
    try:
        settings.acquireLock(.01).release()
    except Timeout:
        return True
    return False


def refusal(path):
    """Why this window does not take the file, as (code, message), or ('', '')."""
    from su2flow_ui.app import app
    from su2flow_ui.view.main_window.project_recovery import isProjectDirectory
    path = Path(path)
    job = getattr(app.window, 'su2_job', None)
    if job is not None and job.active:
        return 'busy', RUNNING
    if not path.is_absolute() or path.suffix.lower() not in (*SUFFIXES, PROJECT):
        return 'file_refused', 'SU2Flow opens FoamMesh files (.foammesh) and SU2Flow projects (.su2flow).'
    try:
        if path.suffix.lower() == PROJECT:
            good = isProjectDirectory(path)
        else:
            with path.open('rb') as file:
                good = bool(file.read(1))
    except OSError:
        good = False
    return ('', '') if good else ('file_refused', f'{path.name} cannot be found or read.')


class Arrivals:
    def __init__(self):
        self.paths, self.ready, self.task = {}, False, None      # path: chosen

    def second_start(self, path):
        """Called by the channel. An empty path only brings the window forward."""
        from su2flow_ui.app import app
        forward(app.window)
        if path:
            code, message = self.take(path)
            if code:
                from .desktop_handoff import refused
                refused(app.window, ValueError(message))

    def case(self):
        """The FoamMesh case in this window, for the choice between several windows."""
        from su2flow_ui.app import app
        return ((getattr(app.window, 'su2_handoff', None) or {}).get('provenance') or {}).get('caseId')

    def take(self, path, chosen=False):
        code, message = refusal(path)
        if not code:
            path = str(path)
            self.paths.pop(path, None)
            self.paths[path] = chosen
            self.go()
        return code, message

    def begin(self):
        """The start is done, with the file of the first start."""
        self.ready = True
        self.go()

    def go(self):
        from su2flow_ui.core_utils import tasks
        if self.ready and self.paths and (self.task is None or self.task.done()):
            self.task = tasks.spawn(self.work(), name='open a FoamMesh file from a second start')

    async def work(self):
        from su2flow_ui.app import app
        while self.paths:
            await self.free(next(reversed(self.paths)))
            name = next(iter(self.paths))
            path, chosen = Path(name), self.paths.pop(name)
            try:
                await (self.open_project if path.suffix.lower() == PROJECT else self.open)(app.window, path, chosen)
            except Exception as exc:
                from .desktop_handoff import refused
                refused(app.window, exc)

    async def free(self, name=None):
        from su2flow_ui.app import app
        from su2flow_ui.view.widgets.notice import showNotice
        told = name is None
        while waiting(app.window):
            if not told and app.window is not None:
                told = True
                showNotice(app.window, TITLE, f'{Path(name).name} opens when the open dialog or task is finished.')
            await asyncio.sleep(.2)

    async def open_project(self, window, path, chosen):
        from su2flow_ui.view.widgets.notice import showNotice
        if window.su2_job.active:
            raise ValueError(RUNNING)
        if project() == path.resolve():
            showNotice(window, 'SU2Flow', f'{path.name} is already open in this window.')
            return
        if await asyncio.to_thread(open_elsewhere, path):       # before anything closes
            raise ValueError(f'{path.name} is open in another SU2Flow window. Nothing was opened here.')
        await window._openRecentProject(str(path))      # asks about unsaved changes

    async def open(self, window, path, chosen):
        from su2flow_ui.view.widgets.notice import showNotice
        from .desktop_handoff import open_file, receive
        with TemporaryDirectory(prefix='su2in_', ignore_cleanup_errors=True) as folder:
            copy = Path(folder)/path.name       # the original is closed again after this one copy
            data = await asyncio.to_thread(receive, path, copy)
            await self.free()
            what = choice(window, data)         # nothing else runs between this and the next step
            del data
            if what == 'loaded':
                text = f'{path.name} is already loaded. Your settings are unchanged.'
                window.appendConsole(text + '\n')
                showNotice(window, TITLE, text)
                return
            if window.su2_job.active:
                raise ValueError(RUNNING)
            if what in ('other', 'results') and not await self.new_project(window, path.name, what, chosen):
                return
            await open_file(window, copy)

    async def new_project(self, window, name, what, chosen):
        """Ask, then close the open project as File > Close Project does, with its own question about saving."""
        from su2flow_ui.app import app
        from su2flow_ui.view.main_window.main_window import CloseType
        reason = (f'{name} has a new mesh, and this project shows results of the old one.' if what == 'results' else
                  f'{name} belongs to another case than the mesh in this project.')
        button = QMessageBox.StandardButton
        reply = button.Yes if chosen else await window._askButtons(
            QMessageBox.Icon.Question, TITLE,
            reason + '\n\nOpen it as a new project? If this project has unsaved changes, SU2Flow asks about them first.',
            [(button.Yes, 'Open as a new project'), (button.Cancel, 'Cancel')], button.Yes)
        if reply != button.Yes:
            return False
        before = project()
        if getattr(window, '_closeRunning', False):
            return False
        if not await window._asyncClose(CloseType.CLOSE_PROJECT):
            app.clearPendingProjectAction()
            return False
        for _ in range(50):
            await asyncio.sleep(.1)
            await self.free()
            if project() != before:
                return True
        raise ValueError('The new project could not be opened. Start SU2Flow again, then press Open in SU2Flow '
                         'in FoamMesh.')


arrivals = Arrivals()


def open_here(path, chosen=False):
    """See the top of this file."""
    return arrivals.take(path, chosen)
