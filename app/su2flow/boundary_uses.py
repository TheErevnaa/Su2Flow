"""What each boundary is used for: forces, averages, surface files. The table below More settings of the Monitors page
has the first two, the list on Run Conditions (surface_files) the third."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QGroupBox, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout

from core.su2model.objects.boundary import ROLES as KEYS

from . import boundary_form as form
from .boundary_names import shown

# name of the use, heading, hint, small word in the boundary list
USES = (('monitoring', 'Forces', 'Sum the forces, the moments and the heat flux of this boundary', 'forces'),
        ('plotting', 'Output', 'Write this boundary to the surface result files', 'surface output'),
        ('analyze', 'Averages', 'Calculate averages on this boundary, such as mass flow and pressure', 'averages'))
TABLE = tuple(use for use in USES if use[0] != 'plotting')
TABLE_KEYS = tuple(KEYS[name] for name, *_ in TABLE)
MOST_ROWS = 14


def used(case, scope, name):
    return [str(m) for m in case.get(KEYS[name], scope).value or () if str(m).upper() != 'NONE']


def words(case, scope, marker):
    """The uses of one boundary in small words, such as 'forces, surface output'."""
    return ', '.join(word for name, _, _, word in USES if marker in used(case, scope, name))


def boundaries(session, scope):
    """The boundaries of the mesh, then those that only the case names."""
    from .page_hints import mesh_markers
    case = session.case
    found = list(mesh_markers(session, scope))
    for owner in dict.fromkeys((scope, 'master')):
        found += [item.id for item in case.objects('Boundary', owner) if item.fields()['kind'] is not None]
    for name, *_ in USES:
        found += used(case, scope, name)
    return list(dict.fromkeys(map(str, found)))


def put(session, scope, marker, name, on):
    """One tick: the lists that this zone reads, as one step for Undo. Returns False when nothing changes."""
    case = session.case
    held = [use for use, *_ in USES if marker in used(case, scope, use)]
    if (name in held) is on:
        return False
    roles = [use for use, *_ in USES if (on if use == name else use in held)]
    title = next(heading for use, heading, _, _ in USES if use == name)
    session.edit(f'{title} of {marker}', lambda draft: form.set_shared(draft, scope, 'master', marker, None, roles))
    return True


class UsesTable(QTableWidget):
    """A row for each boundary, a tick for each use."""

    def __init__(self, panel, scope):
        super().__init__()
        self.panel, self.scope = panel, scope
        self.setObjectName('su2_boundary_uses')
        self.setAccessibleName('Uses of the boundaries')
        session = panel.document.session
        case, names = session.case, boundaries(session, scope)
        self.uses = [use for use in TABLE if KEYS[use[0]] in session.active[scope] or case.is_set(KEYS[use[0]], scope)]
        self.setColumnCount(1+len(self.uses))
        self.setHorizontalHeaderLabels(['Boundary', *(use[1] for use in self.uses)])
        self.setRowCount(len(names))
        self.verticalHeader().hide()
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        head = self.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        head.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        head.setMinimumSectionSize(50)
        for column, (_, _, hint, _) in enumerate(self.uses, 1):
            self.horizontalHeaderItem(column).setToolTip(hint)
        for row, marker in enumerate(names):
            item = QTableWidgetItem(marker)
            item.setToolTip(marker+'\n'+form.caption(session, scope, marker))
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.setItem(row, 0, item)
            for column, (name, heading, hint, _) in enumerate(self.uses, 1):
                tick = QTableWidgetItem()
                tick.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                tick.setCheckState(Qt.CheckState.Checked if marker in used(case, scope, name) else Qt.CheckState.Unchecked)
                tick.setToolTip(hint)
                tick.setData(Qt.ItemDataRole.AccessibleTextRole, f'{heading}, {marker}')
                self.setItem(row, column, tick)
        rows = min(max(len(names), 1), MOST_ROWS)
        self.setFixedHeight(head.sizeHint().height()+rows*self.rowHeight(0)+2*self.frameWidth()+2 if names else 0)
        self.itemChanged.connect(self.ticked)

    def ticked(self, item):
        document, name = self.panel.document, self.uses[item.column()-1][0]
        marker, on = self.item(item.row(), 0).text(), item.checkState() == Qt.CheckState.Checked
        try:
            if (self.scope, KEYS[name]) in document.pending:
                raise ValueError('Apply or revert your changes to this list first.')
            put(document.session, self.scope, marker, name, on)
        except ValueError as exc:
            self.blockSignals(True)
            item.setCheckState(Qt.CheckState.Unchecked if on else Qt.CheckState.Checked)
            self.blockSignals(False)
            self.panel.note(shown(exc))
            return
        from PySide6.QtCore import QTimer
        self.panel.at_use = item.row(), item.column()       # the rows are built again: the keys go on from here
        QTimer.singleShot(0, self.panel, document.refresh)


def add(panel, body, scope):
    """The table as the first group below More settings. True when the case can use it."""
    session = panel.document.session
    if not any(key in session.active[scope] or session.case.is_set(key, scope) for key in TABLE_KEYS):
        return False
    had = getattr(panel, 'uses_table', None)
    from .desktop_native import valid
    focus = valid(had) and had.hasFocus()
    box = QGroupBox('Monitored Boundaries')
    column = QVBoxLayout(box)
    table = panel.uses_table = UsesTable(panel, scope)
    column.addWidget(table)
    text = ''
    if not table.rowCount():
        text = 'Load a mesh to choose the boundaries for forces and averages.'
    elif not words_of_all(session.case, scope):
        text = 'No boundary is ticked. The run then gives no forces and no averages.'
    if text:
        column.addWidget(QLabel(text, objectName='su2_uses_note', wordWrap=True))
    if any(form.inherited(session.case, scope, key) for key in TABLE_KEYS):
        column.addWidget(QLabel('This zone uses the list of the whole case. A tick there changes it for every zone.',
                                objectName='su2_uses_master', wordWrap=True))
    body.layout().insertWidget(0, box)
    at = getattr(panel, 'at_use', None)
    if focus and at is not None and at[0] < table.rowCount() and at[1] < table.columnCount():
        table.setCurrentCell(*at)
        table.setFocus()
    return True


def words_of_all(case, scope):
    return [name for name, *_ in TABLE if used(case, scope, name)]


def hint(session, scopes):
    """The line on the page Boundary Conditions that leads to the monitors."""
    none = not any(words_of_all(session.case, scope) for scope in scopes)
    return (('No boundary is used for forces or averages yet. ' if none else 'Forces, mass flow and averages: ')
            + '<a href="#">'+('Choose them' if none else 'choose the boundaries')+' under Monitors</a>')
