"""Where a file window opens when its caller gives no folder.

First the folder used last for this kind of file, else the results of the run (exports) or the project folder
(loading), else the last project folder, else the home folder. Qt itself would take the folder of the process,
which is the program folder.
"""
import os
from pathlib import Path
import re

MESH = ('su2', 'cgns', 'foammesh', 'foamesh')
EXPORT = 'getSaveFileName'
FOLDER = 'getExistingDirectory'


def _kind(call, filters):
    """The name under which a folder is kept: the first file ending, apart for loading and saving."""
    if call == FOLDER:
        return 'folder'
    first = re.search(r'\*\.(\w+)', filters or '')
    ending = first.group(1).lower() if first else 'any'
    if call == EXPORT:
        return f'save {ending}'
    return 'mesh' if ending in MESH else f'load {ending}'


def _kept():
    """All kept folders. The mesh folder has its own setting, which the API reads and sets too."""
    from su2flow_ui.coredb.app_settings import AppSettings, SettingKey
    try:
        found = AppSettings._get(SettingKey.RECENT_FILE_FOLDERS, {})
        mesh = AppSettings._get(SettingKey.RECENT_MESH_DIRECTORY, None)
    except (OSError, TypeError):            # no settings: a worker process or a test
        return {}
    return {**(found if isinstance(found, dict) else {}), **({'mesh': mesh} if mesh else {})}


def remember(chosen, call, filters=''):
    """Keep the folder of ``chosen`` (a path or a list of them) for the next window of this kind."""
    if isinstance(chosen, (list, tuple)):
        chosen = chosen[0] if chosen else ''
    if not chosen:
        return
    folder = str(chosen if call == FOLDER else Path(chosen).parent)
    kind = _kind(call, filters)
    if _kept().get(kind) == folder:
        return
    from su2flow_ui.coredb.app_settings import AppSettings
    try:
        AppSettings.updateRecentMeshDirectory(folder) if kind == 'mesh' else AppSettings.updateRecentFileFolder(kind, folder)
    except (OSError, TypeError):            # the choice itself counts, not the note about it
        pass


def _window(parent):
    """The main window behind a page or a dialog."""
    from PySide6.QtWidgets import QApplication
    while parent is not None:
        if hasattr(parent, 'su2_job'):
            return parent
        parent = parent.parentWidget() if hasattr(parent, 'parentWidget') else None
    return next((w for w in QApplication.topLevelWidgets() if hasattr(w, 'su2_job')), None)


def _project(window):
    """The folder of the open project. A project that was never saved has none: its folder is deleted later."""
    project = getattr(window, '_project', None)
    path = getattr(project, 'path', None)
    return Path(path) if path and not getattr(project, 'isTempProject', False) else None


def _places(parent, call, filters):
    from su2flow_ui.core_utils.project_path_check import enclosingProject
    from su2flow_ui.coredb.app_settings import AppSettings
    from .desktop_series import start_folder
    window = _window(parent)
    project = _project(window)
    last = _kept().get(_kind(call, filters))
    if last and enclosingProject(Path(last)/'file') in (None, project):     # not inside another project
        yield last
    if call == EXPORT and window is not None and (project or not getattr(window, '_project', None)):
        yield start_folder(window)
    yield project
    try:
        yield AppSettings.getRecentLocation()
    except (OSError, TypeError):
        pass


def folder(parent, call=EXPORT, filters=''):
    return next((str(p) for p in _places(parent, call, filters) if p and Path(p).is_dir()), str(Path.home()))


def start(parent, given, call, filters=''):
    """The start place for a file window. A full path stays as it is."""
    given = str(given or '')
    if os.path.isabs(given) and (os.path.isdir(given) or os.path.isdir(os.path.dirname(given))):
        return given
    here = folder(parent, call, filters)
    if call == FOLDER or not given:
        return here
    name = os.path.basename(given) if os.path.isabs(given) else re.sub(r'[\\/]', '_', given)
    return str(Path(here)/name)


def columns(dialog):
    """Give the list of Qt's own window (Linux) readable columns. The window of Windows keeps its own."""
    from PySide6.QtWidgets import QHeaderView, QSplitter, QTreeView
    files = dialog.findChild(QTreeView, 'treeView')
    if files is None:
        return
    dialog.resize(max(dialog.width(), 860), max(dialog.height(), 480))
    split = dialog.findChild(QSplitter, 'splitter')
    if split is not None:
        split.setSizes([140, max(split.width()-140, 400)])
    header = files.header()
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)      # the name takes what the others leave
    for section, width in enumerate((90, 110, 170), 1):
        header.resizeSection(section, width)


def _shown():
    from PySide6.QtWidgets import QApplication, QFileDialog
    dialog = QApplication.activeModalWidget()
    if isinstance(dialog, QFileDialog):
        columns(dialog)


def shown(call):
    """``QFileDialog.open`` for the windows that a page builds itself."""
    def open(self, *args):
        from PySide6.QtCore import QTimer
        call(self, *args)
        QTimer.singleShot(0, self, lambda: columns(self))       # after Qt has laid it out
    return open


def placed(call, name):
    """The static file function ``name`` of Qt with a start place."""
    def run(parent=None, caption='', dir='', *rest, **more):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        filters = '' if name == FOLDER else rest[0] if rest else more.get('filter', '')
        if QApplication.instance() is not None:
            QTimer.singleShot(0, _shown)            # runs in the loop of the window
        answer = call(parent, caption, start(parent, dir, name, filters), *rest, **more)
        remember(answer if name == FOLDER else answer[0], name, filters)
        return answer
    run.__name__, run.__doc__ = name, call.__doc__
    return run
