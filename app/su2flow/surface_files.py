"""Run Conditions: which boundaries SU2 writes to the surface result files (CConfig.cpp 1626, MARKER_PLOTTING)."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from . import boundary_uses
from .boundary_form import inherited
from .boundary_names import shown
from .monitor_window import new_list, tick_list

KEY = 'MARKER_PLOTTING'
TITLE = 'Boundaries in the Surface Files'


class SurfaceFiles(QWidget):
    """A list of the boundaries with ticks. Each tick is one step for Undo."""

    def __init__(self, panel, scope):
        super().__init__()
        self.panel, self.scope = panel, scope
        self.setObjectName('su2_'+KEY)
        session = panel.document.session
        case, names = session.case, boundary_uses.boundaries(session, scope)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.list = new_list(TITLE, 0)
        self.setFocusProxy(self.list)
        held = boundary_uses.used(case, scope, 'plotting')
        tick_list(self.list, [(name, name) for name in names], held)
        rows = min(len(names), 6)
        self.list.setFixedHeight(rows*max(self.list.sizeHintForRow(0), 22)+2*self.list.frameWidth()+4 if names else 0)
        column.addWidget(self.list)
        self.list.setHidden(not names)          # after it has its place: a list without one is a window
        text = ('Load a mesh to choose the boundaries.' if not names else
                'No boundary is ticked. The surface files are then empty.' if not held else '')
        if inherited(case, scope, KEY):
            text += ' This zone uses the list of the whole case. A tick here changes it for every zone.'
        if text:
            column.addWidget(QLabel(text.strip(), objectName='su2_surface_files_note', wordWrap=True))
        self.list.itemChanged.connect(self.ticked)

    def ticked(self, item):
        document, on = self.panel.document, item.checkState() == Qt.Checked
        try:
            if (self.scope, KEY) in document.pending:
                raise ValueError('Apply or revert your changes to this list first.')
            boundary_uses.put(document.session, self.scope, item.data(Qt.UserRole), 'plotting', on)
        except ValueError as exc:
            self.list.blockSignals(True)
            item.setCheckState(Qt.Unchecked if on else Qt.Checked)
            self.list.blockSignals(False)
            self.panel.note(shown(exc))
            return
        QTimer.singleShot(0, self.panel, document.refresh)


def row(panel, form, scope):
    form.addRow(QLabel(TITLE, wordWrap=True), SurfaceFiles(panel, scope))
