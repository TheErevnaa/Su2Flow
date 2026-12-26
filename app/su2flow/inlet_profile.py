"""Where the values of an inlet come from: typed numbers, a profile file or the free stream."""
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

from .desktop_disk import DiskKind
from .field_errors import mark

USE, FILE = 'SPECIFIED_INLET_PROFILE', 'INLET_FILENAME'
# CDriver.cpp 1110: SU2 reads the file for these two conditions only.
KINDS = {'inlet': 'MARKER_INLET', 'supersonic_inlet': 'MARKER_SUPERSONIC_INLET'}
# CConfig.cpp 9744: what an inlet without a record uses.
FREE_STREAM = {'SA': ('FREESTREAM_NU_FACTOR',), 'SST': ('FREESTREAM_TURBULENCEINTENSITY', 'FREESTREAM_TURB2LAMVISCRATIO')}
EMPTY = 'Empty: values of the free stream.'
NO_MODEL = 'No turbulence values: this case has no turbulence model.'


def file_name(case, scope):
    from .config_rules_files import structural_name
    return structural_name(case, scope, FILE)


def from_file(case, scope, kind):
    """The profile file that gives the values of this condition, or ''."""
    return str(file_name(case, scope) or '') if kind in KINDS and case.get(USE, scope).value is True else ''


def sentence(name, boxes='The boxes below are'):
    return f'The values come from the file {name}. {boxes} used only where the file has no entry for this boundary.'


def report(session):
    """The same sentence for the check of the settings, once for each zone."""
    case = session.case
    found = []
    for scope in case.zone_scopes() or ['master']:
        inlets = [row.marker for kind, key in KINDS.items() if from_file(case, scope, kind) for row in case.get(key, scope).value or ()]
        if inlets:
            found.append(f'Inlet {", ".join(inlets)}: '+sentence(file_name(case, scope), 'The typed numbers are'))
    return found


class ProfileSource(DiskKind):
    """The choice Values from with the name of the file. It has the file box and Browse of the disk window."""

    def __init__(self, session, scope, rows, draft=None):
        QObject.__init__(self, rows.parentWidget())
        self.session, self.scope, self.rows = session, scope, rows
        case = session.case
        on, name = draft or (case.get(USE, scope).value is True, str(case.get(FILE, scope).value or ''))
        self.combo = QComboBox()
        self.combo.setObjectName('su2_inlet_source')
        self.combo.addItems(['Typed numbers', 'Profile file'])
        self.combo.setCurrentIndex(int(on))
        rows.addRow('Values from', self.combo)
        box = QLineEdit(name)
        box.setObjectName('su2_'+FILE)
        box.setAccessibleName('Profile file')
        box.textChanged.connect(self.tell)
        button = QPushButton('Browse…')
        button.clicked.connect(lambda: self.browse(FILE))
        self.line = QWidget()
        row = QHBoxLayout(self.line)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(box, 1)
        row.addWidget(button)
        rows.addRow('Profile file', self.line)
        self.boxes = {FILE: box}
        self.note = QLabel(wordWrap=True, objectName='su2_profile_note')
        rows.addRow(self.note)
        self.combo.currentIndexChanged.connect(self.show_file)
        self.show_file()

    def on(self):
        return self.combo.currentIndex() == 1

    def texts(self):
        return self.on(), self.boxes[FILE].text()

    def tell(self, *_):
        self.note.setText(sentence(self.boxes[FILE].text().strip() or '…')
                          + ' The file gives the turbulence too. The choice holds for all inlets of this zone.')

    def show_file(self, *_):
        self.tell()
        self.rows.setRowVisible(self.line, self.on())
        self.rows.setRowVisible(self.note, self.on())
        self.changed.emit()

    def wrong(self):
        box = self.boxes[FILE]
        return [box] if self.on() and mark([box], [self.problem(box)], self.problem) else []

    def settings(self):
        case, name = self.session.case, self.boxes[FILE].text().strip()
        found = []
        if self.on() != (case.get(USE, self.scope).value is True):
            found.append((USE, self.on()))
        if self.on() and (name != str(case.get(FILE, self.scope).value) or not case.is_set(FILE, self.scope)):
            found.append((FILE, name))
        return found


class Turbulence(QGroupBox):
    """A group that always stands there. It is in use as soon as one of its boxes has a text."""

    boxes = ()

    def isChecked(self):
        return any(box.text().strip() for box in self.boxes)

    def setChecked(self, on):
        if not on:
            for box in self.boxes:
                box.clear()

    def grey(self, editor, case, scope):
        """The numbers that SU2 uses for an empty box."""
        self.boxes = [f for f in editor.fields if isinstance(f, QLineEdit)]
        keys = FREE_STREAM.get(case.get('KIND_TURB_MODEL', scope).value, ())
        for box, key in zip(self.boxes, keys):
            box.setPlaceholderText(f'{float(case.get(key, scope).value):g}')
        self.layout().addWidget(QLabel(EMPTY, objectName='su2_turbulence_note'))


def no_model(case, scope, kind):
    """One line instead of the group Turbulence, or ''."""
    from .page_hints import FLOW, INC
    solver = case.get('SOLVER', scope).value
    if kind != 'inlet' or solver not in (*FLOW, *INC):
        return ''
    turbulent = str(solver).endswith('RANS') and case.get('KIND_TURB_MODEL', scope).value not in (None, 'NONE')
    return '' if turbulent else NO_MODEL
