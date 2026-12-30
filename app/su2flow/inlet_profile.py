"""Where the values of an inlet come from: typed numbers, a profile file, a built profile or the free stream."""
from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

from .desktop_disk import DiskKind
from .field_errors import mark
from .inlet_built_state import FILE, KINDS, USE, file_name, from_file

# CConfig.cpp 9744: what an inlet without a record uses.
FREE_STREAM = {'SA': ('FREESTREAM_NU_FACTOR',), 'SST': ('FREESTREAM_TURBULENCEINTENSITY', 'FREESTREAM_TURB2LAMVISCRATIO')}
EMPTY = 'Empty: values of the free stream.'
NO_MODEL = 'No turbulence values: this case has no turbulence model.'


def sentence(name, boxes='The boxes below are'):
    """CDriver.cpp 1102-1149: with a file SU2 never copies the typed numbers. An inlet that the file does not name stays at zero."""
    return (f'The values come from the file {name}. {boxes} not used. With no entry for this boundary in the file, its values '
            'stay at zero.')


def report(session):
    """The same sentence for the check of the settings, once for each zone."""
    from .profile_shapes import inputs_of, summary
    case = session.case
    found = []
    for scope in case.zone_scopes() or ['master']:
        made = inputs_of(case, scope)
        if made:
            found += [f'Inlet {name}: The program built the profile in the file {file_name(case, scope)}: {summary(row)}.'
                      for name, row in made.items()]
            continue
        inlets = [row.marker for kind, key in KINDS.items() if from_file(case, scope, kind) for row in case.get(key, scope).value or ()]
        if inlets:
            found.append(f'Inlet {", ".join(inlets)}: '+sentence(file_name(case, scope), 'The typed numbers are'))
    return found


class ProfileSource(DiskKind):
    """The choice Values from with the name of the file. It has the file box and Browse of the disk window."""

    def __init__(self, session, scope, rows, draft=None):
        from .profile_shapes import inputs_of
        QObject.__init__(self, rows.parentWidget())
        self.session, self.scope, self.rows = session, scope, rows
        case = session.case
        self.made = bool(inputs_of(case, scope))        # the program made the file of the zone and knows how
        marker = getattr(rows.parentWidget().window(), 'marker', None)
        on, name = draft or ((2 if marker in inputs_of(case, scope) else 0) if self.made else int(case.get(USE, scope).value is True),
                             '' if self.made else str(case.get(FILE, scope).value or ''))
        self.combo = QComboBox()
        self.combo.setObjectName('su2_inlet_source')
        self.combo.addItems(['Typed numbers', 'Profile file', 'Built profile'])
        self.combo.setItemData(2, 'The program makes the file from a few numbers, for example for wind over ground.', Qt.ToolTipRole)
        self.combo.setCurrentIndex(on)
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
        """The typed speed and turbulence do not act."""
        return self.combo.currentIndex() > 0

    def by_file(self):
        return self.combo.currentIndex() == 1

    def built(self):
        return self.combo.currentIndex() == 2

    def texts(self):
        return self.combo.currentIndex(), self.boxes[FILE].text()

    def tell(self, *_):
        from .inlet_built import MULTIGRID, grids
        if self.by_file():
            said = (sentence(self.boxes[FILE].text().strip() or '…')
                    .replace('are not used.', 'are not used, but the configuration needs a number in each.')
                    + ' The file gives the turbulence too. The choice holds for all inlets of this zone.')
            if grids(self.session.case, self.scope):
                said += ' '+MULTIGRID+(' OK switches multigrid off.' if self.settings() else '')
        else:
            said = ('Another inlet of this zone has a built profile. Its file holds the numbers of this inlet too, and OK makes it again.'
                    if self.made and not self.built() and self.others() else '')
        self.note.setText(said)

    def others(self):
        """The other inlets of the zone with a built profile."""
        from .profile_shapes import inputs_of
        marker = getattr(self.combo.window(), 'marker', None)
        return [name for name in inputs_of(self.session.case, self.scope) if name != marker]

    def show_file(self, *_):
        self.tell()
        self.rows.setRowVisible(self.line, self.by_file())
        self.rows.setRowVisible(self.note, bool(self.note.text()))
        self.changed.emit()

    def wrong(self):
        box = self.boxes[FILE]
        return [box] if self.by_file() and mark([box], [self.problem(box)], self.problem) else []

    def settings(self):
        from . import inlet_built
        case, name = self.session.case, self.boxes[FILE].text().strip()
        if self.built() or self.combo.currentIndex() == 0 and self.made and self.others():
            return inlet_built.settings(self.combo.window(), self)
        found = []
        if self.on() != (case.get(USE, self.scope).value is True):
            found.append((USE, self.on()))
        if self.by_file() and (name != str(case.get(FILE, self.scope).value) or not case.is_set(FILE, self.scope)):
            found.append((FILE, name))
        if found and self.by_file() and inlet_built.grids(case, self.scope):
            found.append((inlet_built.MG, 0))
        return found


class Turbulence(QGroupBox):
    """A group that always stands there. It is in use as soon as one of its boxes has a text or a preset is chosen."""

    boxes, editor, note = (), None, None

    def isChecked(self):
        if hasattr(self.editor, 'in_use'):
            return self.editor.in_use()
        return any(box.text().strip() for box in self.boxes)

    def setChecked(self, on):
        if on:
            return
        if hasattr(self.editor, 'clear'):
            self.editor.clear()
        for box in self.boxes:
            box.clear()

    def grey(self, editor, case, scope):
        """The numbers that SU2 uses for an empty box."""
        self.editor = editor
        self.boxes = [f for f in editor.fields if isinstance(f, QLineEdit)]
        keys = FREE_STREAM.get(case.get('KIND_TURB_MODEL', scope).value, ())
        fields = editor.solver_boxes() if hasattr(editor, 'solver_boxes') else self.boxes
        for box, key in zip(fields, keys):
            box.setPlaceholderText(f'{float(case.get(key, scope).value):g}')
        self.note = QLabel(EMPTY, objectName='su2_turbulence_note')
        self.layout().addWidget(self.note)
        editor.changed.connect(self.tell)
        self.tell()

    def tell(self):
        """A preset has no box that could be empty."""
        self.note.setVisible(bool(self.editor.fields))


def no_model(case, scope, kind):
    """One line instead of the group Turbulence, or ''."""
    from .page_hints import FLOW, INC
    solver = case.get('SOLVER', scope).value
    if kind not in KINDS or solver not in (*FLOW, *INC):
        return ''
    turbulent = str(solver).endswith('RANS') and case.get('KIND_TURB_MODEL', scope).value not in (None, 'NONE')
    return '' if turbulent else NO_MODEL
