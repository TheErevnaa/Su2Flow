# -*- coding: utf-8 -*-
"""A FoamMesh file (.foammesh) dropped on the window, and the Mesh menu's import summary.

File > Load Mesh > FoamMesh and a dropped file run the same import, su2flow/desktop_handoff.py.
"""
from pathlib import Path

SUFFIXES = ('.foammesh', '.foamesh')


def importAllowed(window) -> bool:
    """False while a solver runs (File > Load Mesh is disabled then) or the mesh is being edited."""
    menu = getattr(window._ui, 'menuLoadMesh', None)
    return (menu is None or menu.isEnabled()) and not getattr(window, 'su2_transform_busy', False)


def importFoamMeshFromPath(self, path):
    """Import a dropped file. Returns the task, or None when an import cannot start now."""
    from PySide6.QtWidgets import QMessageBox
    from su2flow_ui.core_utils import tasks
    from su2flow import desktop_handoff
    if not importAllowed(self):
        QMessageBox.information(self, self.tr('FoamMesh file'),
                                self.tr('A mesh cannot be imported now. A calculation or a mesh edit is running.'))
        return None
    return tasks.spawn(desktop_handoff.open_file(self, Path(path)), owner=self, name='import a .foammesh')


def droppedFoamMesh(event):
    mime = event.mimeData()
    if mime is None or not mime.hasUrls():
        return None
    for url in mime.urls():
        if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in SUFFIXES:
            return Path(url.toLocalFile())
    return None


def _withDrops(old, name):
    def handler(self, event):
        path = droppedFoamMesh(event)
        if path is None:
            return old(self, event)
        event.acceptProposedAction()
        if name == 'dropEvent':
            self.importFoamMeshFromPath(path)
        return None
    handler.__name__ = name
    handler.__wrapped__ = old
    return handler


def handoff(window):
    """The FoamMesh record of the mesh now in the project, or None."""
    import su2_results
    return getattr(window, 'su2_handoff', None) if su2_results.active(window) else None


def showFoamMeshSummary(self):
    from PySide6.QtWidgets import QMessageBox
    from su2flow import desktop_handoff
    info = handoff(self)
    QMessageBox.information(self, self.tr('FoamMesh Import Summary'), desktop_handoff.summary(info) if info else
                            self.tr('The mesh of this project did not come from a FoamMesh file.'))


def _withFoamMeshActions(old):
    def _connectSignalsSlots(self, *args, **kwargs):
        from PySide6.QtGui import QAction
        out = old(self, *args, **kwargs)
        ui = self._ui
        action = QAction(self.tr('FoamMesh Import Summary...'), self)
        action.setObjectName('actionFoamMeshSummary')
        action.triggered.connect(lambda _checked=False: self.showFoamMeshSummary())
        ui.menuMesh.insertAction(ui.actionMeshScale, action)
        self._actionFoamMeshSummary = action
        from su2flow.button_state import action_state
        ui.menuMesh.aboutToShow.connect(lambda: action_state(action, '' if handoff(self) is not None else
                                                             'The mesh did not come from a FoamMesh file.'))
        self.setAcceptDrops(True)
        return out
    _connectSignalsSlots.__wrapped__ = old
    return _connectSignalsSlots


def install(MainWindow):
    """Called once from main_window.py's tail."""
    MainWindow.importFoamMeshFromPath = importFoamMeshFromPath
    MainWindow.showFoamMeshSummary = showFoamMeshSummary
    MainWindow.dragEnterEvent = _withDrops(MainWindow.dragEnterEvent, 'dragEnterEvent')
    MainWindow.dragMoveEvent = _withDrops(MainWindow.dragMoveEvent, 'dragMoveEvent')
    MainWindow.dropEvent = _withDrops(MainWindow.dropEvent, 'dropEvent')
    MainWindow._connectSignalsSlots = _withFoamMeshActions(MainWindow._connectSignalsSlots)
