"""A periodic pair as a translation measured from the mesh, or as a number of sectors or an angle about X, Y or Z.

SU2 stores a centre, three angles and a translation. They lead from the first boundary of the record to the second one,
and the way back has the opposite signs (option_structure.inl 1751-1775). periodic.py has the same transform.
"""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QGroupBox, QLabel, QLineEdit, QVBoxLayout, QWidget

from . import boundary_form as form, given_values
from .box_captions import BoxGrid
from .box_need import BOX_WIDTH
from .field_errors import mark

KEY, TOPIC = 'MARKER_PERIODIC', 'periodic'
SOLVER, TRANSLATION, SECTORS, ANGLE = 'solver_values', 'translation', 'sectors', 'angle'
METHODS = {SOLVER: 'Centre, angles and translation', TRANSLATION: 'Translation from the mesh',
           SECTORS: 'Rotation: number of sectors', ANGLE: 'Rotation: angle'}
CENTRE = ('centre_x', 'centre_y', 'centre_z')
NAMES = {'sectors': 'Sectors in the full circle', 'angle': 'Angle to the partner boundary (deg)',
         'centre_x': 'X of the rotation centre', 'centre_y': 'Y of the rotation centre', 'centre_z': 'Z of the rotation centre'}
NO_MESH = 'No mesh is loaded, so the pair is not checked.'


# ---------------------------------------------------------------- without a window
def problem(name, value):
    """What is wrong with one number of a method, or ''."""
    if name == 'sectors' and (value != int(value) or value < 2):
        return f'{NAMES[name]} needs a whole number of 2 or more.'
    if name == 'angle' and not 0 < abs(value) <= 180:
        return f'{NAMES[name]} must be above 0 and at most 180, or the same with a minus sign.'
    return ''


def rotation(axis, angle, centre):
    """The nine values of a turn about one axis."""
    turn = [0., 0., 0.]
    turn['XYZ'.index(axis)] = float(angle)
    return (*map(float, centre), *turn, 0., 0., 0.)


def translation(zone, first, second):
    """The nine values of the vector between the centres of two boundaries."""
    from .boundary_area import patch
    one, two = patch(zone, first).centre, patch(zone, second).centre
    return (*[0.]*6, *(float(f'{b-a:.12g}') for a, b in zip(one, two)))


def convert(method, inputs, zone=None, pair=None):
    """(nine values, what the mesh says, whether it matches or None). ``zone`` has the lengths of the solver.

    The sign of a number of sectors comes from the mesh. Without a mesh it is positive."""
    from .periodic import check
    if method == TRANSLATION:
        if zone is None or pair is None:
            raise ValueError('The translation is measured from the mesh. Load a mesh and choose the partner boundary.')
        values = translation(zone, *pair)
        reason, stats = check(zone, *pair, values)
        if reason:
            raise ValueError(f'A translation does not join {pair[0]} and {pair[1]}: {reason}')
        return values, matched(stats), True
    for name in ('sectors',) if method == SECTORS else ('angle',):
        said = problem(name, inputs[name])
        if said:
            raise ValueError(said)
    centre = [inputs.get(name, 0.) for name in CENTRE]
    angle = 360/inputs['sectors'] if method == SECTORS else inputs['angle']
    values = rotation(inputs['axis'], angle, centre)
    if method == SECTORS and zone is not None and pair is not None and angle < 180:
        other = rotation(inputs['axis'], -angle, centre)
        if check(zone, *pair, values)[0] and not check(zone, *pair, other)[0]:
            values = other
    return (values, *look(zone, pair, values))


def matched(stats):
    return f'The two boundaries match: {stats["points_per_side"]} points on each side.'


def look(zone, pair, values):
    """(sentence, matches or None) of nine values."""
    from .periodic import check
    if zone is None or pair is None:
        return (NO_MESH if zone is None else 'Choose the partner boundary to check the pair.'), None
    reason, stats = check(zone, *pair, tuple(values))
    return ('The two boundaries do not match. '+reason, False) if reason else (matched(stats), True)


def single_turn(values):
    """(axis, angle, centre) when nine values are a turn about one axis and nothing else, else None."""
    turns = [(axis, v) for axis, v in zip('XYZ', values[3:6]) if v]
    return (*turns[0], values[:3]) if len(turns) == 1 and not any(values[6:9]) else None


def kept(method, axis='', texts=None):
    """The inputs that the case remembers."""
    return dict(method=method) if method == TRANSLATION else dict(
        method=method, axis=axis, **{name: texts[name] for name in (method, *CENTRE)})


def order(session, scope, marker, partner):
    """The boundaries in the order of the record, see boundary_form.order."""
    now = form.condition(session, scope, marker)[1] or {}
    return (partner, marker) if now.get('kind') == 'periodic' and now.get('side') == 1 else (marker, partner)


def solver_zone(zone, case, scope):
    """The mesh with the lengths that SU2_CFD computes with, or None."""
    if zone is None or not hasattr(zone, 'points'):
        return None
    from .mesh_scale import computed
    return computed(zone, case, scope)


def apart(case, zones):
    """[(scope, first, second, reason)] of the pairs that do not fit on each other in the loaded zones."""
    found = []
    for scope, zone in zip(case.zone_scopes() or ['master'], zones):
        names = {m.name for m in getattr(zone, 'markers', ())}
        for row in case.get('MARKER_PERIODIC', scope).value or ():
            first, second = str(getattr(row, 'marker', '')), str(getattr(row, 'partner', ''))
            try:
                values = tuple(float(v) for v in row.values)
            except (AttributeError, TypeError, ValueError):
                continue                        # an expression, or a record that the run check has told
            if not {first, second} <= names or not hasattr(zone, 'points'):
                continue
            told = zone.__dict__.setdefault('_su2_pairs', {})      # the mesh stays, so each answer is worked out once
            key = first, second, values, *(str(case.get(k, scope).value) for k in ('SYSTEM_MEASUREMENTS', 'MESH_SCALE_CHANGE') if k in case.table)
            if key not in told:
                if len(told) > 50:
                    told.clear()
                from .periodic import check
                told[key] = check(solver_zone(zone, case, scope), first, second, values)[0]
            if told[key]:
                found.append((scope, first, second, told[key]))
    return found


# ---------------------------------------------------------------- the boxes
class Boxes(QWidget):
    changed = Signal()

    def __init__(self, where, cells, texts, draft):
        super().__init__()
        from .desktop_boundary import Boxes as Plain
        self.where, self.cells, self.wrong, self.linked = where, list(cells), [], None
        self.limit = lambda value: ''
        self.two = where.dimension == 2
        self.start = [str(t) for t in texts] or ['']*len(cells)
        self.edited, self._zone = False, False
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        group = QGroupBox('Rotation and Translation')
        column.addWidget(group)
        inner = QVBoxLayout(group)
        self.combo = QComboBox()
        self.combo.setObjectName('su2_periodic_method')
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(12)
        for name, title in METHODS.items():
            self.combo.addItem(title, name)
        self.rows = rows = QFormLayout()
        inner.addLayout(rows)
        rows.addRow('Given as', self.combo)
        self.axis = QComboBox()
        self.axis.setObjectName('su2_periodic_axis')
        self.axis.addItems(['Z'] if self.two else ['X', 'Y', 'Z'])
        self.axis.setCurrentIndex(self.axis.count()-1)
        self.boxes = {}
        for name, title in NAMES.items():
            box = QLineEdit('0' if name in CENTRE else '')
            box.setMinimumWidth(BOX_WIDTH)
            box.setObjectName('su2_periodic_'+name)
            box.setAccessibleName(title)
            box.setToolTip(title)
            box.setProperty('su2_help', title)
            self.boxes[name] = box
        for name in ('sectors', 'angle'):
            rows.addRow(QLabel(NAMES[name], wordWrap=True), self.boxes[name])
        rows.addRow('Rotation axis', self.axis)
        self.centre = QWidget()
        grid = BoxGrid(self.centre)
        grid.setContentsMargins(0, 0, 0, 0)
        self.places = CENTRE[:2] if self.two else CENTRE
        if self.two:
            self.boxes['centre_z'].setParent(self)
            self.boxes['centre_z'].hide()
        grid.place([self.boxes[n] for n in self.places], list('XYZ'[:len(self.places)]))
        unit = self.cells[0][0].partition('(')[2]
        name = QLabel('Rotation centre'+(f' ({unit}' if unit else ''), wordWrap=True)
        name.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        rows.addRow(name, self.centre)
        self.plain = Plain(cells, self.start if texts else (), KEY, where.dimension)
        inner.addWidget(self.plain)
        self.line = QLabel(wordWrap=True, objectName='su2_periodic_match')
        inner.addWidget(self.line)
        self.shown = SOLVER
        inputs = None if draft or not texts else self.remembered(texts)
        if draft:
            method, axis, held, self.edited = draft
            self.axis.setCurrentText(axis)
            for key, text in held.items():
                self.boxes[key].setText(text)
            self.choose_quietly(method)
        elif inputs:
            self.axis.setCurrentText(inputs.get('axis', 'Z'))
            for key in set(inputs) & set(self.boxes):
                self.boxes[key].setText(str(inputs[key]))
            self.choose_quietly(inputs['method'])
        self.timer = QTimer(self, singleShot=True, interval=250)
        self.timer.timeout.connect(self.tell)
        self.combo.currentIndexChanged.connect(self.choose)
        self.axis.currentIndexChanged.connect(self.touched)
        for box in self.boxes.values():
            box.textChanged.connect(self.touched)
        self.plain.changed.connect(self.touched)
        self.arrange()
        self.timer.start()

    def remembered(self, texts):
        case, scope = self.where.case, self.where.scope
        names = [self.where.marker, *(m for m in self.where.markers if m != self.where.marker)]
        stored = form.row(self.where.session, scope, KEY, self.where.marker)[1][:2]     # it opens from both boundaries
        for name in (n for n in names if n in stored):
            found = given_values.read(case, scope, name, TOPIC, texts)
            if not found or found.get('method') not in METHODS or found['method'] == SOLVER:
                continue
            need = {TRANSLATION: set(), SECTORS: {'sectors', 'axis', *CENTRE}, ANGLE: {'angle', 'axis', *CENTRE}}[found['method']]
            if need <= set(found):
                return found
        return None

    # ---- state
    @property
    def method(self):
        return self.combo.currentData()

    @property
    def fields(self):
        if self.method == SOLVER:
            return self.plain.fields
        return [] if self.method == TRANSLATION else [self.boxes[self.method], *(self.boxes[n] for n in self.places)]

    def dialog(self):
        at = self.parentWidget()
        while at is not None and not hasattr(at, 'partner_note'):
            at = at.parentWidget()
        return at

    def pair(self):
        dialog = self.dialog()
        combo = getattr(dialog, 'partner', None)
        if combo is not None and combo is not self.linked:
            self.linked = combo
            combo.currentIndexChanged.connect(self.timer.start)
        now = form.condition(self.where.session, self.where.scope, self.where.marker)[1] or {}
        partner = combo.currentText() if combo is not None else now.get('partner') if now.get('kind') == 'periodic' else ''
        return order(self.where.session, self.where.scope, self.where.marker, partner) if partner else None

    def zone(self):
        if self._zone is False:
            self._zone = solver_zone(self.where.mesh(), self.where.case, self.where.home)
        return self._zone

    def inputs(self):
        """The typed values of the method as numbers. The first wrong one raises."""
        if self.method == TRANSLATION:
            return {}
        found = dict(axis=self.axis.currentText())
        for name in (self.method, *self.places):
            said = self.problem(self.boxes[name])
            if said:
                raise ValueError(said)
            found[name] = form.number(NAMES[name], self.boxes[name].text())
        return found

    def result(self):
        """(nine texts, sentence, matches)."""
        if self.method == SOLVER:
            return self.plain.texts(), *look(self.zone(), self.pair(), form.convert(self.plain.cells, self.plain.record()))
        values, said, good = convert(self.method, self.inputs(), self.zone(), self.pair())
        return [repr(v+0.) for v in values], said, good

    def texts(self):
        if self.method == SOLVER:
            return self.plain.texts()
        if not self.new():
            return list(self.start)
        try:
            found = self.result()[0]
        except ValueError:
            return ['']*len(self.cells)
        return found

    def record(self):
        return self.plain.record() if self.method == SOLVER else self.texts()

    def draft(self):
        return self.method, self.axis.currentText(), {n: b.text() for n, b in self.boxes.items()}, self.edited

    def new(self):
        """Another partner needs other numbers for the same sectors."""
        now = form.condition(self.where.session, self.where.scope, self.where.marker)[1] or {}
        first = now.get('partner') if now.get('kind') == 'periodic' else None
        combo = getattr(self.dialog(), 'partner', None)
        return self.edited or self.method != SOLVER and combo is not None and combo.currentText() != first

    def given(self):
        if not self.new():
            return []
        if self.method == SOLVER:
            return [(TOPIC, None, [])]
        texts = {name: box.text().strip() for name, box in self.boxes.items()}
        return [(TOPIC, kept(self.method, self.axis.currentText(), texts), self.texts())]

    # ---- checks
    def problem(self, field):
        if field in self.plain.fields:
            return self.plain.problem(field)
        name = next(n for n, box in self.boxes.items() if box is field)
        try:
            return problem(name, form.number(NAMES[name], field.text()))
        except ValueError as exc:
            return str(exc)

    def values(self):
        self.wrong = []
        if self.method == SOLVER:
            try:
                return self.plain.values()
            finally:
                self.wrong = getattr(self.plain, 'wrong', [])
        found = [self.problem(field) for field in self.fields]
        for field, text in zip(self.fields, found):
            self.refuse(field, text)
        self.wrong = [field for field, text in zip(self.fields, found) if text]
        if self.wrong:
            raise ValueError(next(filter(None, found)))
        if self.new():
            try:
                self.result()
            except ValueError:
                self.tell()
                self.wrong = [self.combo]
                raise
        return [float(text) for text in self.texts()]

    def refuse(self, field, text):
        if field in self.plain.fields:
            self.plain.refuse(field, text)
        elif isinstance(field, QLineEdit):
            mark([field], [str(text)], self.problem)

    # ---- screen
    def choose_quietly(self, method):
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(max(0, self.combo.findData(method)))
        self.combo.blockSignals(False)
        self.shown = self.method

    def touched(self, *_):
        self.edited = True
        self.timer.start()
        self.changed.emit()

    def choose(self, *_):
        """The new form starts with the same motion where it can show it."""
        new, old = self.method, self.shown
        self.choose_quietly(old)
        try:
            values = [float(v) for v in self.texts()]
        except ValueError:
            values = None
        self.choose_quietly(new)
        for box in self.boxes.values():
            self.refuse(box, '')
        if values and new == SOLVER:
            for field, value in zip(self.plain.fields, values):
                field.setText(f'{value:.12g}')
        turn = single_turn(values) if values else None
        if turn and new in (SECTORS, ANGLE) and self.axis.findText(turn[0]) >= 0:
            axis, angle, centre = turn
            count = 360/abs(angle)
            self.axis.setCurrentText(axis)
            self.boxes['angle'].setText(f'{angle:.12g}')
            self.boxes['sectors'].setText(str(round(count)) if abs(count-round(count)) < 1e-6*count and count > 1.5 else '')
            for name, value in zip(CENTRE, centre):
                self.boxes[name].setText(f'{value:.12g}')
        self.arrange()
        self.touched()

    def arrange(self):
        turn = self.method in (SECTORS, ANGLE)
        for name in ('sectors', 'angle'):
            self.rows.setRowVisible(self.boxes[name], self.method == name)
        self.rows.setRowVisible(self.axis, turn and not self.two)
        self.rows.setRowVisible(self.centre, turn)
        self.plain.setVisible(self.method == SOLVER)

    def tell(self, *_):
        """Whether the pair matches, before OK."""
        try:
            texts, said, _ = self.result()
            if self.method == TRANSLATION:
                shown = [6, 7] if self.two else [6, 7, 8]
            else:
                shown = [i for i in (3, 4, 5) if self.method != SOLVER and float(texts[i])]
            if shown:
                said = 'The solver gets '+', '.join(
                    f'{self.cells[i][0][0].lower()}{self.cells[i][0][1:]} = {float(texts[i]):.6g}' for i in shown)+'. '+said
        except ValueError as exc:
            said = str(exc) if self.method == TRANSLATION else ''       # a wrong box has its own line
        self.line.setText(said)
        self.line.setVisible(bool(said))


def editor(where, key, cells, texts, draft=None):
    return Boxes(where, cells, texts, draft) if key == KEY and len(cells) == 9 else None


# ---------------------------------------------------------------- API
DESCRIPTIONS = {
    'boundary.periodic.convert': 'Calculate the nine values of a periodic pair from a number of sectors, an angle or the mesh.',
    'boundary.periodic.set': 'Join two boundaries to a periodic pair by one of the methods of the window.',
}


def api_inputs(method, values):
    given = dict(values or {})
    if method == TRANSLATION:
        if given:
            raise ValueError('translation takes no values. It is measured from the mesh.')
        return given
    names = {method, 'axis', *CENTRE}
    if set(given)-names:
        raise ValueError(f'{method} does not use {", ".join(sorted(set(given)-names))}.')
    if given.get('axis') not in ('X', 'Y', 'Z'):
        raise ValueError('axis is X, Y or Z.')
    given = {**dict.fromkeys(CENTRE, 0.), **given}
    for name in (method, *CENTRE):
        if type(given.get(name)) not in (int, float) or not abs(given[name]) < float('inf'):
            raise ValueError(f'{NAMES[name]} needs one number.')
    return given


def commands(window):
    from . import original_boundary as ob
    from .original_commands_more import FLAG, NOTE, OBJECTS, geometry
    from .setup_ops import CONFIRM, SCOPE, TEXT, check_marker, check_scope, contract, result, session_of
    NAMES9 = [f'{part}_{axis}' for part in ('rotation_centre', 'rotation_angles', 'translation') for axis in 'xyz']

    def prepared(marker, partner, method, values, scope):
        session = session_of(window)
        check_scope(session, scope)
        for name in (marker, partner):
            check_marker(window, scope, name)
        inputs = api_inputs(method, values)
        zone = next((z for z in geometry(window) if {m.name for m in z.markers} >= {marker, partner}), None)
        zone = solver_zone(zone, session.case, scope)
        if inputs.get('axis', 'Z') != 'Z' and session.case.mesh_dimension(scope) == 2:
            raise ValueError('A 2D mesh turns about Z only.')
        nine, said, good = convert(method, inputs, zone, order(session, scope, marker, partner))
        return session, inputs, nine, dict(marker=marker, partner=partner, scope=scope, method=method,
                                           values=dict(zip(NAMES9, nine)), matches=good, reason=None if good else said)

    def calculate(marker, partner, method, values=None, scope='master'):
        return prepared(marker, partner, method, values, scope)[3]

    def store(marker, partner, method, values=None, scope='master', confirm=False):
        session, inputs, nine, said = prepared(marker, partner, method, values, scope)
        owner = form.condition(session, scope, marker)[0]
        draft = ob.draft_of(session)
        report = ob.change_type(window, draft, scope, marker, 'periodic', said['values'], partner)
        rows = ob.difference(session.case, draft.case)
        if rows and report['replaced'] and confirm is not True:
            raise ValueError('This replaces '+', '.join(f"{r['condition']} on {r['marker']}" for r in report['replaced'])
                             + '. Set confirm to true to proceed.')
        held = kept(method, inputs.get('axis'), {k: f'{v:.12g}' for k, v in inputs.items() if k != 'axis'})
        texts = [repr(v+0.) for v in nine]
        known = given_values.read(session.case, owner, marker, TOPIC, texts) == held
        if rows or not known:
            form.apply(session, owner, marker, 'periodic', dict(form.named('periodic', list(nine)), partner=partner),
                       home=scope, linked=True, given=[(TOPIC, held, texts)])
        return dict(said, changed=bool(rows) or not known, changes=rows)

    one = lambda text: dict(type='string', nullable=False, description=text)
    arguments = dict(
        marker=one('Exact SU2 marker name.'), partner=one('Second marker of the periodic pair.'),
        method=dict(type='string', nullable=False, choices=[TRANSLATION, SECTORS, ANGLE], description='How the pair is given.'),
        values=dict(type='object', nullable=True, description=(
            'sectors or angle in degrees, with axis X, Y or Z and centre_x, centre_y and centre_z in the unit of the solver. '
            'The sign of sectors comes from the mesh. translation takes no values.')), scope=SCOPE)
    out = dict(marker=TEXT, partner=TEXT, scope=TEXT, method=TEXT, values=dict(type='object'),
               matches=dict(type=['boolean', 'null']), reason=NOTE)
    return {
        'boundary.periodic.convert': contract(calculate, result('The nine values and whether the two boundaries match.', **out), **arguments),
        'boundary.periodic.set': contract(store, result('The stored values and the changed keys. One undo step.', **out,
                                                        changed=FLAG, changes=OBJECTS), **arguments,
                                          confirm={**CONFIRM, 'description': 'Set true to replace a condition that exists.'}),
    }
