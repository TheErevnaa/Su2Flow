"""Parts of the window of a monitor: the values, the value of each boundary, and console, file and plot."""
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QWidget)

from . import monitor_kinds as kinds

WORDS = {'console': ('Print to console', 'Prints the values in the table of the run'),
         'file': ('Write to file', 'The values are columns of the history file of the run'),
         'plot': ('Plot', 'Draw the values as curves beside the residuals. The curves are read from the history file')}


def tick_list(rows, name, chosen):
    """Fill a list with (text, data) and a tick for each."""
    rows.clear()
    for text, data in name:
        item = QListWidgetItem(text, rows)
        item.setData(Qt.UserRole, data)
        item.setToolTip(text)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked if data in chosen else Qt.Unchecked)


def ticked(rows):
    return [rows.item(i).data(Qt.UserRole) for i in range(rows.count()) if rows.item(i).checkState() == Qt.Checked]


class TickList(QListWidget):
    """A list that starts low, so that the window fits a small screen. It grows with the window."""

    def sizeHint(self):
        return QSize(super().sizeHint().width(), self.minimumHeight()+30)


class Chosen(QWidget):
    """The chosen boundaries, with a button that opens the list window of the program."""
    changed = Signal()

    def __init__(self, label, empty='No boundary is chosen'):
        super().__init__()
        self._names, self._offer, self._label = [], [], label
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.addWidget(QLabel(label), 0, 0)
        grid.setColumnStretch(0, 1)
        self.select = QPushButton('Select…')
        self.select.setToolTip(f'Choose from the list: {label.lower()}')
        self.select.clicked.connect(self.open)
        grid.addWidget(self.select, 0, 1)
        self.rows = TickList()
        self.rows.setMinimumHeight(64)
        self.rows.setSelectionMode(QAbstractItemView.NoSelection)
        self.rows.setAccessibleName(label)
        self.rows.setToolTip('Choose with Select…')
        self.rows.itemDoubleClicked.connect(lambda *_: self.open())
        grid.addWidget(self.rows, 1, 0, 1, 2)
        self._empty = empty

    def offer(self, names, chosen):
        """``names`` can be chosen. A chosen one that the mesh does not have stays."""
        self._offer = list(dict.fromkeys([*names, *chosen]))
        self.choose(chosen)

    def choose(self, names):
        self._names = list(names)
        self.rows.clear()
        self.rows.addItems(self._names or [self._empty])
        if not self._names:
            self.rows.item(0).setFlags(Qt.NoItemFlags)
        self.changed.emit()

    def names(self):
        return list(self._names)

    def open(self):
        from su2flow_ui.base.selector_item import SelectorItem
        from su2flow_ui.view.widgets.multi_selector_dialog import MultiSelectorDialog
        self.dialog = MultiSelectorDialog(self.window(), self._label, [SelectorItem(n, n, n) for n in self._offer], self._names)
        self.dialog.accepted.connect(lambda: self.choose(self.dialog.selectedItems()))
        self.dialog.open()


class ChosenLine(QWidget):
    """Several names in one line that is only shown, with a button that opens the list window."""
    changed = Signal()

    def __init__(self, title):
        super().__init__()
        self._title, self._offer, self._names = title, {}, []
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.line = QLineEdit(readOnly=True)
        self.line.setPlaceholderText('None')
        self.line.setAccessibleName(title)
        self.select = QPushButton('Select…')
        self.select.clicked.connect(self.open)
        row.addWidget(self.line, 1)
        row.addWidget(self.select)

    def offer(self, choices, chosen=None):
        """``choices`` is {name: words}."""
        self._offer = dict(choices)
        self.choose([n for n in (self._names if chosen is None else chosen) if n in choices])

    def choose(self, names):
        changed, self._names = list(names) != self._names, list(names)
        self.line.setText(', '.join(self._offer.get(n, n) for n in self._names))
        self.line.setToolTip(self.line.text())
        self.line.setCursorPosition(0)
        if changed:
            self.changed.emit()

    def names(self):
        return list(self._names)

    def open(self):
        from su2flow_ui.base.selector_item import SelectorItem
        from su2flow_ui.view.widgets.multi_selector_dialog import MultiSelectorDialog
        self.dialog = MultiSelectorDialog(self.window(), self._title, [
            SelectorItem(words, f'{name} {words}', name) for name, words in self._offer.items()], self._names)
        self.dialog.accepted.connect(lambda: self.choose(self.dialog.selectedItems()))
        self.dialog.open()


def new_list(accessible, height):
    rows = TickList()
    rows.setSelectionMode(QAbstractItemView.NoSelection)
    rows.setAccessibleName(accessible)
    rows.setMinimumHeight(height)
    rows.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return rows


class Outputs(QWidget):
    """Where the values go: three ticks. A plot reads the history file, so its tick sets the one of the file."""

    def __init__(self):
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        self.boxes = {}
        for column, (name, (title, tip)) in enumerate(WORDS.items()):
            box = self.boxes[name] = QCheckBox(title)
            box.setObjectName('monitor_'+name)
            box.setToolTip(tip)
            grid.addWidget(box, column//2, column % 2)
        self.boxes['plot'].clicked.connect(lambda on: on and self.boxes['file'].setChecked(True))
        self.boxes['file'].toggled.connect(lambda on: on or self.boxes['plot'].setChecked(False))

    def state(self):
        return {name: box.isChecked() for name, box in self.boxes.items()}

    def fill(self, values):
        for name in ('file', 'console', 'plot'):
            self.boxes[name].setChecked(values[name])

    def lock(self, name, reason):
        box = self.boxes[name]
        box.setEnabled(not reason)
        box.setToolTip(reason or WORDS[name][1])


def outputs_of(case, scope, held):
    """The ticks of an existing monitor, or those of a new one: file and plot on."""
    return {k: bool(held[k]) for k in WORDS} if held else dict(console=False, file=True, plot=True)


def lock(outputs, case, scope, kind, held):
    """Turn off what SU2 does not do here, each with its reason."""
    from .output_choices import family
    for name in WORDS:
        outputs.lock(name, '')
    if family(case, scope).startswith('adjoint') and kind in kinds.KINDS:
        for name in WORDS:
            outputs.lock(name, kinds.refusal(case, scope, kind))
    elif kind == 'force' and kinds.always_after(case, scope):
        outputs.boxes['file'].setChecked(True)
        outputs.lock('file', kinds.FILE_LOCKED)


def notes(case, scope, kind, outputs, values=(), each=False, boundaries=()):
    """What the user should know about this monitor, one sentence for each limit of SU2."""
    from .output_choices import family
    said, on, count = [], outputs.state(), len(boundaries)
    adjoint = family(case, scope).startswith('adjoint')
    if kind == 'force':
        said.append(kinds.ONE_FORCE)
        if not outputs.boxes['file'].isEnabled() and not adjoint:
            said.append(kinds.FILE_LOCKED)
    if adjoint and kind in kinds.KINDS:
        said.append(kinds.refusal(case, scope, kind))
    elif kind in ('force', 'heat_flux'):
        said.append(kinds.SHARED[kinds.FORCES])
    if kind == 'mass_flow' and not adjoint:
        said.append('Mass flow is positive into the flow region and negative out of it.')
        if kinds.DROP in values:
            said.append(kinds.drop_words(case, scope, boundaries))
        if count > 1:
            others = set(values)-{'SURFACE_MASSFLOW', kinds.DROP}
            said.append('The solver writes the total and the value of each boundary.'
                        + (' The total of an average is the sum of the averages, so read the values of the boundaries.' if others else ''))
    if kind == 'heat_flux' and case.get('AXISYMMETRIC', scope).value:
        said.append('The solver does not carry this sum around the axis.')
    if kind in kinds.KINDS and on['console']:
        columns = kinds.console_columns(case, scope, kind, values, each, count)
        said.append(f'The console gets {columns} more column{"" if columns == 1 else "s"}.')
    if kinds.zoned(case, scope) and not adjoint:
        if on['file'] and not kinds.writes(case, scope):
            said.append('This turns on the history file of this zone.')
        if on['console'] and not kinds.prints(case, scope):
            said.append('This turns on the console table of this zone.')
    return ' '.join(said)


def follow_plots(window):
    """Read the history again after a choice of curves changed."""
    import asyncio
    document, job = getattr(window, 'su2_document', None), getattr(window, 'su2_job', None)
    if document is None or not hasattr(document, 'session'):
        return
    from . import monitor_display
    now = monitor_display.wanted(document.session), monitor_display.layout(document.session)
    before = window.__dict__.get('su2_plots')
    window.su2_plots = now
    if before is None or before == now or job is None or not hasattr(window, 'su2_monitor_data'):
        return
    from . import desktop_residuals, setup_charts
    setup_charts.redraw(window)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    window.su2_plot_task = asyncio.ensure_future(desktop_residuals.refresh(job))
