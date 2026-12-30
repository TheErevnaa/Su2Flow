"""Turbulence as intensity and ratio, length scale, hydraulic diameter, k and omega, or a preset.

``editor`` gives the boxes of the group Turbulence of an inlet. ``free_stream_group(where)`` gives a Group with the same
methods for the free stream of the zone, or None without a turbulence model. Its maker may set two callables:
``speed()`` is the typed speed of the free stream or None, and ``values()`` is {setting: value} of other boxes that are not
stored yet, such as {'FREESTREAM_TEMPERATURE': 300.}. ``refresh()`` calculates again when these boxes change.
"""
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from . import boundary_form as form, given_values, possible_values, turbulence_math as maths
from .box_need import BOX_WIDTH
from .boundary_panels import Group
from .field_errors import mark
from .turbulence import INTENSITY
from .turbulence_state import (KEY, KEYS, METHODS, SOLVER, STREAM, TOPIC, bcm, by_density, checks, inches, inlet_flow, label,  # noqa: F401
                               model_of, near, number, numbers_of, reader, remembered, stored_flow, stored_type, stream_flow,
                               transition, words)

LENGTH = ('This is the mixing length l: omega = √k / (0.548 l), about 0.07 of the hydraulic diameter. Newer Fluent manuals '
          'use another length L with eps = k^1.5 / L. For such a value enter 0.164 L.')
DIAMETER = 'The length scale is 0.07 of the hydraulic diameter: omega = √k / (0.548 · 0.07 · diameter).'
BCM = 'The transition option of this SA model multiplies the factor by 0.005.'
STALE = ('These numbers were given as {}. The velocity, density or viscosity is another one now, so the numbers of the solver '
         'are shown. Choose that method again to calculate them anew.')


# ---------------------------------------------------------------- the boxes
class Boxes(QWidget):
    """Given as, the boxes of that method, and what the solver gets. It stands in for desktop_boundary.Boxes."""
    changed = Signal()

    def __init__(self, model, cells, texts, flow, us=False, single='', inputs=None, draft=None, hints=()):
        super().__init__()
        self.model, self.cells, self.flow, self.us = model, list(cells), flow, us
        self.limit = lambda value: ''
        self.keys = ()                         # the settings of the solver values, where each is one of its own
        self.wrong = []
        self.stale = self.past = ''            # numbers that no longer follow from the inputs, and their method
        solver = METHODS[model][SOLVER][1]
        texts = [str(t) for t in texts][:len(solver)]
        self.start = texts+['']*(len(solver)-len(texts))
        self.edited = False
        self.combo = QComboBox()
        self.combo.setObjectName('su2_turbulence_method')
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(12)         # a long entry makes no window wider
        for name, (title, _) in METHODS[model].items():
            self.combo.addItem(title, name)
        self.rows = rows = QFormLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.addRow('Turbulence given as', self.combo)
        self.boxes = {}
        for name in dict.fromkeys(n for _, names in METHODS[model].values() for n in names):
            box = QLineEdit()
            box.setMinimumWidth(BOX_WIDTH)
            box.setObjectName('su2_turbulence_'+name)
            title = label(name, us)
            box.setAccessibleName(self.cells[solver.index(name)][0] if name in solver and self.cells else title)
            help_ = hints[solver.index(name)] if name in solver and hints else title
            box.setProperty('su2_help', help_)
            box.setToolTip(help_)
            caption = QLabel(title, wordWrap=True)
            caption.setBuddy(box)
            rows.addRow(caption, box)
            self.boxes[name] = box
        self.lines = {}
        for name in ('how', 'result', 'why'):
            self.lines[name] = QLabel(wordWrap=True, objectName='su2_turbulence_'+name)
            rows.addRow(self.lines[name])
        for name, text in zip(solver, self.start):
            self.boxes[name].setText(text)
        method = SOLVER
        if draft:
            method, held, self.edited = draft
            for name, text in held.items():
                if name in self.boxes:
                    self.boxes[name].setText(text)
        elif inputs:
            for name in METHODS[model][inputs['method']][1]:
                self.boxes[name].setText(str(inputs[name]))
            try:
                method = inputs['method'] if near(numbers_of(model, inputs, flow(), us), self.start) else SOLVER
            except ValueError:
                pass
            if method == SOLVER:
                self.past = inputs['method']
                self.stale = STALE.format(words(model, inputs, us))
        self.combo.setCurrentIndex(max(0, self.combo.findData(method)))
        self.shown = self.method
        self.single = single
        if single:                              # only the numbers of the solver
            rows.setRowVisible(self.combo, False)
        self.combo.currentIndexChanged.connect(self.choose)
        for box in self.boxes.values():
            box.textChanged.connect(self.touched)
        self.refresh()

    # ---- state
    @property
    def method(self):
        return self.combo.currentData()

    @property
    def names(self):
        return METHODS[self.model][self.method][1]

    @property
    def fields(self):
        return [self.boxes[name] for name in self.names]

    def solver_boxes(self):
        return [self.boxes[name] for name in METHODS[self.model][SOLVER][1]]

    def in_use(self):
        """A preset is in use without a box. Empty boxes stand for the free stream."""
        return not self.names or any(box.text().strip() for box in self.fields)

    def clear(self):
        self.combo.setCurrentIndex(0)
        for box in self.fields:
            box.clear()

    def draft(self):
        return self.method, {name: box.text() for name, box in self.boxes.items()}, self.edited

    def numbers(self, method=None):
        """The numbers of SU2, or ValueError."""
        method = method or self.method
        values = {}
        for name in METHODS[self.model][method][1]:
            try:
                values[name] = form.number(label(name, self.us), self.boxes[name].text())
            except ValueError as exc:
                raise maths.Wrong(str(exc), name) from None
        return maths.convert(self.model, method, values, self.flow() if method in maths.NEED_FLOW else None, self.us)

    def texts(self):
        if self.method == SOLVER:
            return [box.text() for box in self.fields]
        try:
            found = [maths.text(v) for v in self.numbers()]
        except ValueError:
            return ['']*len(self.start)
        try:
            return list(self.start) if not self.edited and near(found, self.start) else found
        except ValueError:
            return found

    record = texts

    def given(self):
        texts = self.texts()
        if not self.edited and texts == self.start:
            return []
        if self.method == SOLVER:
            return [(TOPIC, None, [])]
        return [(TOPIC, dict(method=self.method, **{n: self.boxes[n].text().strip() for n in self.names}), texts)]

    # ---- checks
    def problem(self, field):
        name = next(n for n, box in self.boxes.items() if box is field)
        title = label(name, self.us)
        try:
            value = form.number(title, field.text())
            if self.method != SOLVER:
                maths.check(self.method, {**{n: 1. for n in self.names}, name: value}, self.model)
        except ValueError as exc:
            return str(exc)
        if self.method != SOLVER:
            return ''
        key = dict(zip(self.names, self.keys)).get(name)
        return self.limit(value) or (possible_values.problem(key, 0, value) if key else '')

    def values(self):
        found = [self.problem(field) for field in self.fields]
        self.wrong = [field for field, text in zip(self.fields, found) if text]
        for field, text in zip(self.fields, found):
            self.refuse(field, text)
        if self.wrong:
            raise ValueError(next(filter(None, found)))
        try:
            self.numbers()
        except ValueError as exc:
            self.wrong = self.fields[:1]
            self.refuse(self.wrong[0], exc)
            raise
        return [float(text) for text in self.texts()]

    def refuse(self, field, text):
        # a message about the flow goes with the next edit, one about the number with the right number
        mark([field], [str(text)], self.problem if field in self.fields else None)

    # ---- screen
    def touched(self, *_):
        self.edited = True
        self.refresh()
        self.changed.emit()

    def choose(self, *_):
        """Another method starts with the same turbulence. What was typed there before stays if it still means the same."""
        old, self.shown = self.shown, self.method
        try:
            now = self.numbers(old) if any(self.boxes[n].text().strip() for n in METHODS[self.model][old][1]) \
                or not METHODS[self.model][old][1] else None
        except ValueError:
            now = None
        keep = self.method == self.past
        self.edited, self.stale, self.past = True, '', ''
        for box in self.boxes.values():
            self.refuse(box, '')
        if now and self.names and not keep:
            try:
                same = near(self.numbers(), now)
            except ValueError:
                same = False
            if not same:
                percent = number(self.boxes['intensity_percent'].text())
                values = maths.inverse(self.model, self.method, now, self.flow(), self.us, percent/100 if percent else None)
                if not values and self.model == 'SST' and 'intensity_percent' in self.names:
                    values = dict(intensity_percent=100*now[0])
                for name, value in values.items():
                    self.boxes[name].setText(maths.text(value) if self.method == SOLVER else f'{value:.6g}')
        self.refresh()
        self.changed.emit()

    def refresh(self, *_):
        """The rows of the method and the numbers that follow from it."""
        flow, used = self.flow(), self.names
        for name, box in self.boxes.items():
            self.rows.setRowVisible(box, name in used)
        for name in maths.NEED_FLOW:
            at = self.combo.findData(name)
            if at >= 0:
                from su2flow_ui.view.widgets.combo_items import setComboItemEnabled      # checks run without the window
                setComboItemEnabled(self.combo, at, not flow.never, flow.never)
        how = LENGTH if 'length_scale' in used else DIAMETER if 'hydraulic_diameter' in used else self.single
        self.say('how', how)
        self.say('result', self.outcome(flow))
        self.say('why', self.stale or ('' if self.single else flow.never))

    def say(self, name, text):
        self.lines[name].setText(text)
        self.rows.setRowVisible(self.lines[name], bool(text))

    def outcome(self, flow):
        """What the solver gets, in words."""
        if not self.in_use():
            return ''
        if self.method in maths.NEED_FLOW and flow.missing:
            return flow.missing
        try:
            numbers = self.numbers()
        except ValueError:
            return ''
        said = []
        if self.method != SOLVER:
            said.append(f'The solver gets the viscosity factor {numbers[0]:.4g}.' if self.model == 'SA' else
                        f'The solver gets the intensity {numbers[0]:.4g} ({100*numbers[0]:.4g} %) and the viscosity ratio {numbers[1]:.4g}.')
        if self.single or not all(n > 0 for n in numbers):
            return ' '.join(said)
        if self.model == 'SA':
            if self.method != 'viscosity_ratio':
                said.append(f'Turbulent to laminar viscosity ratio: {maths.ratio_of(numbers[0]):.4g}.')
        elif flow.known:
            found = maths.state(self.model, numbers, flow)
            units = [maths.VALUES[n][1+self.us] for n in ('k', 'omega')]
            said.append(f'k = {found["k"]:.4g} {units[0]}, omega = {found["omega"]:.4g} {units[1]}.')
        return ' '.join(said)


class InletBoxes(Boxes):
    """The boxes of an inlet. Speed, density and temperature come from the open window, or else from the case."""

    def __init__(self, where, cells, texts, draft):
        from .page_hints import box_hint
        self.where, self.linked = where, None
        case, home, model = where.case, where.home, model_of(where.case, where.home)
        super().__init__(model, cells, texts, self.state, inches(case, home), BCM if model == 'SA' and bcm(case, home) else '',
                         remembered(case, where.scope, where.marker, TOPIC, model, texts), draft,
                         [box_hint(KEY, cell[0], where.dimension) for cell in cells])
        QTimer.singleShot(0, self, self.refresh)

    def dialog(self):
        at = self.parentWidget()
        while at is not None and not hasattr(at, 'optional'):
            at = at.parentWidget()
        return at

    def state(self):
        dialog = self.dialog()
        values = getattr(dialog, 'values', None)
        if values is None:
            return stored_flow(self.where.session, self.where.home, self.where.marker)
        chosen = dialog.findChild(QComboBox, 'su2_inlet_type')      # the type of a compressible inlet, before OK
        kind = chosen.currentText() if chosen is not None else self.where.type() if dialog.type is not None else \
            stored_type(self.where.session, self.where.home, self.where.marker, self.where.scope)
        return inlet_flow(self.where.case, self.where.home, self.where.kind, kind, values.texts())

    def refresh(self, *_):
        dialog = self.dialog()
        values = getattr(dialog, 'values', None)
        if values is not None and values is not self.linked:        # the type of the inlet makes new boxes
            if self.linked is None and dialog.type is not None:
                dialog.type.currentIndexChanged.connect(self.refresh)
            chosen = dialog.findChild(QComboBox, 'su2_inlet_type') if self.linked is None else None
            if chosen is not None:
                chosen.currentIndexChanged.connect(self.refresh)
                chosen.currentIndexChanged.connect(lambda *_: QTimer.singleShot(0, self, self.refresh))     # its boxes are made again
            self.linked = values
            values.changed.connect(self.refresh)
        super().refresh()


def editor(where, key, cells, texts, draft=None):
    if key != KEY or model_of(where.case, where.home) is None or \
            len(cells) != len(METHODS[model_of(where.case, where.home)][SOLVER][1]):
        return None
    return InletBoxes(where, cells, texts, draft)


# ---------------------------------------------------------------- the free stream
class FreeStream(Group):
    def __init__(self, where, model):
        super().__init__('Turbulence of the Free Stream')
        self.setObjectName('su2_free_stream_turbulence')
        self.where, self.speed, self.values = where, None, None
        case, home = where.case, where.home
        self.keys = KEYS[model]
        self.held = {key: str(getattr(case.get(key, home).value, 'text', case.get(key, home).value))
                     for key in (*self.keys, INTENSITY)}
        texts = [self.held[key] for key in self.keys]
        self.boxes = Boxes(model, [], texts, self.state, inches(case, home), BCM if model == 'SA' and bcm(case, home) else '',
                           remembered(case, where.scope, where.marker, STREAM, model, texts))
        self.boxes.keys = self.keys
        column = QVBoxLayout(self)
        column.addWidget(self.boxes)
        # The settings go to the list of the condition. A zone with values of its own does not read that list.
        self.blocked = home != where.scope and any(key in case.keys(home) for key in (*self.keys, INTENSITY))
        if self.blocked:
            self.boxes.setEnabled(False)
            column.addWidget(QLabel('This zone has turbulence values of its own. This boundary belongs to the list of the whole case '
                                    'and does not change them.', wordWrap=True))
        self.extra = None
        if model == 'SA' and transition(case, home):
            self.extra = QLineEdit(self.held[INTENSITY], objectName='su2_turbulence_transition')
            self.extra.setAccessibleName(label('intensity_fraction'))
            self.extra.setProperty('su2_help', 'The transition model reads this intensity of the free stream.')
            self.extra.textChanged.connect(self.told)
            self.boxes.rows.insertRow(1, QLabel(label('intensity_fraction')+' for the transition model', wordWrap=True), self.extra)
        self.boxes.changed.connect(self.told)
        self.refresh()

    def state(self):
        speed = self.speed() if callable(self.speed) else None
        over = self.values() if callable(self.values) else None
        try:
            return stream_flow(self.where.case, self.where.home, speed, over)
        except (TypeError, ValueError):
            return maths.Flow(missing='Enter the state of the free stream first.')

    def refresh(self):
        self.boxes.refresh()
        if self.extra is not None:              # a method with an intensity gives it to both models
            self.boxes.rows.setRowVisible(self.extra, 'intensity_percent' not in self.boxes.names)

    def told(self, *_):
        self.refresh()
        self.changed.emit()

    def draft(self):
        return self.boxes.draft(), self.extra.text() if self.extra is not None else None

    def restore(self, draft):
        (method, texts, edited), extra = draft
        for name, text in texts.items():
            if name in self.boxes.boxes:
                self.boxes.boxes[name].setText(text)
        self.boxes.combo.blockSignals(True)
        self.boxes.combo.setCurrentIndex(max(0, self.boxes.combo.findData(method)))
        self.boxes.combo.blockSignals(False)
        self.boxes.shown, self.boxes.edited = method, edited
        if self.extra is not None and extra is not None:
            self.extra.setText(extra)
        self.refresh()

    def wrong(self):
        try:
            self.boxes.values()
            found = []
        except ValueError:
            found = list(self.boxes.wrong)
        if self.extra is not None and 'intensity_percent' not in self.boxes.names:
            check = lambda box: field_problem(label('intensity_fraction'), box.text())
            if mark([self.extra], [check(self.extra)], check):
                found.append(self.extra)
        return found

    def settings(self):
        if self.blocked:
            return []
        new = dict(zip(self.keys, self.boxes.texts()))
        if self.extra is not None:
            new[INTENSITY] = (maths.text(number(self.boxes.boxes['intensity_percent'].text())/100)
                              if 'intensity_percent' in self.boxes.names else self.extra.text().strip())
        return [(key, float(text)) for key, text in new.items() if not given_values.same([text], [self.held[key]])]

    def given(self):
        return [] if self.blocked else [(STREAM, inputs, result) for _, inputs, result in self.boxes.given()]


def field_problem(title, text):
    try:
        return '' if form.number(title, text) > 0 else f'{title} must be above 0.'
    except ValueError as exc:
        return str(exc)


def free_stream_group(where):
    model = model_of(where.case, where.home)
    return FreeStream(where, model) if model else None


# ---------------------------------------------------------------- API
DESCRIPTIONS = {
    'boundary.turbulence.convert': 'Calculate the turbulence numbers of the solver from a length scale, a hydraulic diameter, k and omega or a preset.',
    'boundary.turbulence.method.set': 'Set the turbulence of an inlet or of the free stream by one of the methods of the window.',
}


def check_names(model, method, *more):
    if model not in list(METHODS):
        raise ValueError(f'model is one of {", ".join(METHODS)}.')
    if method not in (*METHODS[model], *more):
        raise ValueError(f'method is one of {", ".join((*METHODS[model], *more))} with the model {model}.')


def converted(model, method, values, speed=None, density=None, viscosity=None, length_unit='m'):
    check_names(model, method)
    flow = None
    given = dict(speed=speed, density=density, viscosity=viscosity)
    if any(v is not None for v in given.values()):
        for name, value in given.items():
            if type(value) not in (int, float) or not 0 < value < float('inf'):
                raise ValueError(f'{name} needs one number above 0.')
        flow = maths.Flow(**given)
    numbers = maths.convert(model, method, values or {}, flow, length_unit == 'in')
    return report(model, method, numbers, flow, length_unit == 'in')


def report(model, method, numbers, flow, us):
    known = flow is not None and flow.known and all(n > 0 for n in numbers)
    state = maths.state(model, numbers, flow) if known or model == 'SA' else {}
    return dict(model=model, method=method, solver_values=dict(zip(METHODS[model][SOLVER][1], numbers)),
                viscosity_ratio=state.get('viscosity_ratio', numbers[-1]), k=state.get('k'), omega=state.get('omega'),
                length_scale=state['length_scale']*(maths.FEET if us else 1) if 'length_scale' in state else None)


def set_turbulence(window, method, values, marker, scope, confirm):
    """The same numbers and the same remembered inputs as OK in the window. One undo step."""
    from .original_boundary import difference, draft_of
    from .setup_ops import check_marker, check_scope, session_of
    session = session_of(window)
    check_scope(session, scope)
    case, model = session.case, model_of(session.case, scope)
    if model is None:
        raise ValueError(f'{scope} has no turbulence model, so it reads no turbulence values.')
    if marker is not None:
        check_marker(window, scope, marker)
    check_names(model, method, 'free_stream')
    us, owner = inches(case, scope), scope
    if marker is not None:
        owner, now = form.condition(session, scope, marker)
        if (now or {}).get('kind') not in ('inlet', 'supersonic_inlet'):
            raise ValueError(f'{marker} is not an inlet. Set its condition first.')
    if model == 'SA' and bcm(case, scope) and method not in (SOLVER, 'free_stream'):
        raise ValueError(BCM+' Give the factor with solver_values.')
    flow = stored_flow(session, scope, marker) if marker is not None else stream_flow(case, scope)
    inputs = None
    if method == 'free_stream':
        if marker is None or values:
            raise ValueError('free_stream takes no values and needs a marker. The inlet then has no numbers of its own.')
        texts = []
    else:
        numbers = maths.convert(model, method, values or {}, flow, us)
        texts = [maths.text(v) for v in numbers]
        if method != SOLVER:
            inputs = dict(method=method, **{name: f'{value:.12g}' for name, value in (values or {}).items()})
    draft = draft_of(session)

    def change(target):
        if marker is None:
            both = dict(zip(KEYS[model], texts))
            if model == 'SA' and transition(case, scope) and 'intensity_percent' in (inputs or {}):
                both[INTENSITY] = maths.text(values['intensity_percent']/100)
            for key, text in both.items():
                if not given_values.same([str(getattr(target.get(key, scope).value, 'text', '')) or '0'], [text]):
                    session.write_field(target, key, text, scope, True)
            given_values.keep(target, scope, '', STREAM, inputs, texts)
            return
        value = form.companion('inlet_turbulent', [float(t) for t in texts]) if texts else None
        form.set_shared(target, scope, owner, marker, {'inlet_turbulent': value}, None) if owner != scope else \
            form.item_of(target, scope, marker).set('inlet_turbulent', value)
        given_values.keep(target, owner, marker, TOPIC, inputs, texts)
    change(draft.case)
    rows = difference(case, draft.case)
    changed = bool(rows) or draft.case.document(owner).to_text() != case.document(owner).to_text()
    if changed and confirm is not True and (marker is None or form.row(session, scope, KEY, marker)[1]):    # the free stream always has values
        raise ValueError('This replaces the turbulence values that are set. Set confirm to true to proceed.')
    if changed:
        session.edit('turbulence '+(marker or 'of the free stream'), change)
    said = report(model, method, [float(t) for t in texts], flow, us) if texts else dict(
        model=model, method=method, solver_values={}, viscosity_ratio=None, k=None, omega=None, length_scale=None)
    return dict(changed=changed, changes=rows, **said, marker=marker, scope=scope)


def commands(window):
    from .original_commands_more import FLAG, NOTE, OBJECTS
    from .setup_ops import CONFIRM, SCOPE, TEXT, contract, result
    names = sorted({name for methods in METHODS.values() for name in methods})
    values = dict(type='object', nullable=True, description=(
        'One number for each value of the method: '+', '.join(maths.VALUES)+'. intensity_percent is in percent and '
        'intensity_fraction is a fraction. A length is the mixing length, omega = sqrt(k) / (0.548 length). '
        'Presets take no values.'))
    amount = lambda text: dict(type='number', nullable=True, description=text)
    out = dict(model=TEXT, method=TEXT, solver_values=dict(type='object'), viscosity_ratio=dict(type=['number', 'null']),
               k=dict(type=['number', 'null']), omega=dict(type=['number', 'null']), length_scale=dict(type=['number', 'null']))

    def convert(model, method, values=None, speed=None, density=None, viscosity=None, length_unit='m'):
        return converted(model, method, values, speed, density, viscosity, length_unit)

    def store(method, values=None, marker=None, scope='master', confirm=False):
        return set_turbulence(window, method, values, marker, scope, confirm)

    return {
        'boundary.turbulence.convert': contract(
            convert, result('The numbers that the solver reads, with k, omega and the length scale where the flow is given.', **out),
            model=dict(type='string', nullable=False, choices=list(METHODS), description='Turbulence model.'),
            method=dict(type='string', nullable=False, choices=names, description='How the turbulence is given.'), values=values,
            speed=amount('Speed at the boundary in m/s. Length scale, hydraulic diameter and k_omega need it.'),
            density=amount('Density at the boundary in kg/m3.'), viscosity=amount('Laminar viscosity at the boundary in Pa s.'),
            length_unit=dict(type='string', nullable=False, choices=['m', 'in'], description=(
                'Unit of the lengths. With in the speed is in ft/s, the density in slug/ft3 and the viscosity in lbf s/ft2.'))),
        'boundary.turbulence.method.set': contract(
            store, result('The stored numbers and the changed keys. One undo step.', **out, marker=NOTE, scope=TEXT,
                          changed=FLAG, changes=OBJECTS),
            method=dict(type='string', nullable=False, choices=[*names, 'free_stream'], description=(
                'How the turbulence is given. free_stream removes the numbers of the inlet, so it uses the free stream.')),
            values=values, marker=dict(type='string', nullable=True, description=(
                'Exact inlet marker. Omit it for the free stream of the configuration. Lengths are in the unit of the mesh.')),
            scope=SCOPE, confirm={**CONFIRM, 'description': 'Set true to replace the values of an inlet or to change the free stream.'}),
    }
