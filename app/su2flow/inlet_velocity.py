"""Velocity of an inlet as magnitude and direction, components, normal to the boundary, angles or a flow rate.

The record of the boundary always holds the numbers of SU2. The formulas are in inlet_velocity_math.py. How the user gave
the numbers stays in a comment line, see given_values.py.
"""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QVBoxLayout, QWidget

from . import boundary_form as form, given_values, inlet_velocity_math as math
from .boundary_area import patch as measure
from .boundary_choices import KIND_BY_NAME
from .boundary_panels import Group
from .boundary_support import COMPRESSIBLE, INC
from .inlet_velocity_math import Wrong
from .plain_names import of
from .setting_combo import SettingCombo
from .inlet_velocity_state import CHANGED, KEYS, TOPIC, TYPE, Known, cells_of, checks, zone_of  # noqa: F401

TITLES = dict(velocity='Velocity given as', faces='Velocity given as', supersonic='Velocity given as',
              direction='Direction given as', outlet='Flow given as')
FACES = ('The solver takes the direction from each face of the boundary. “Flow Direction from Face Normal” under More settings on '
         'this page is on.')
NAMES = dict(direction='Magnitude and direction', components='X, Y and Z', normal='Normal to the boundary', angles='Magnitude and angles',
             volume_flow='Volume flow', mass_flow='Mass flow', speed='Magnitude', mach='Mach number and direction')


def method_name(where, kind, method):
    axes = 'X, Y and Z' if where.dimension == 3 else 'X and Y'
    if method == 'components' or kind == 'direction' and method == 'direction':
        return axes
    return 'Angles' if kind == 'direction' and method == 'angles' else NAMES[method]


def text(value):
    return f'{value:.15g}'


class Values(QWidget):
    """The boxes of an inlet or an outlet with the choice how its velocity is given. It has the protocol of desktop_boundary.Boxes."""
    changed = Signal()

    def __init__(self, where, key, cells, texts, draft, choice):
        super().__init__()
        self.owner, self.key, self.cells, self.wrong = where, key, list(cells), []
        self._limit = lambda value: ''
        self._patch = None
        self.inner = self.combo = None
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.note = QLabel(wordWrap=True, objectName='su2_velocity_result')
        self.drafts = dict((draft or {}).get('drafts') or {})
        old = (draft or {}).get('choice')
        self.know(choice)
        if choice in self.drafts:
            self.restore(self.drafts[choice])
        elif draft and old != choice:           # the numbers of another type have another meaning
            self.start(self.carried(self.drafts.get(old)))
        else:
            self.start(list(map(str, texts)), self.known.inputs if given_values.same(texts, self.known.stored) else None)
        self.build()

    # ------------------------------------------------------------ what is shown
    def know(self, choice):
        self.known = Known(self.owner.session, self.owner.scope, self.owner.home, self.owner.marker, self.key, choice, self.owner.mesh())
        self.where, self.form, self.choice = self.known.where, self.known.form, choice
        self.methods = math.methods(self.where, self.form)
        self.at = self.known.before(len(self.cells))

    def start(self, texts, inputs=None):
        """Show the numbers of SU2, or the inputs of the user when they are known."""
        texts = (texts+['']*len(self.cells))[:len(self.cells)]
        self.first, self.method, self.old = texts[:self.at], self.methods[0], {}
        self.typed = {self.method: dict(zip(math.roles(self.where, self.form, self.method), texts[self.at:]))}
        if inputs:
            self.method, self.old = inputs['method'], inputs.get('basis', {})
            self.typed[self.method] = dict(inputs['values'])
        self.opened = self.state()

    def restore(self, held):
        self.first, self.method, self.typed, self.old, self.opened = (
            list(held['first']), held['method'], {k: dict(v) for k, v in held['typed'].items()}, held['old'], held['opened'])

    def state(self):
        return self.choice, self.method, tuple(self.first), tuple(self.typed[self.method].items())

    def untouched(self):
        """The window shows what the case holds."""
        return self.state() == self.opened and self.choice == self.known.stored_choice and len(self.known.stored) == len(self.cells)

    def carried(self, held):
        """The texts for another type: only numbers with the same name and unit stay."""
        texts = ['']*len(self.cells)
        if held:
            names = dict(zip(held['names'], held['texts']))
            texts = [names.get(cell[0], '') for cell in self.cells]
        return texts

    def draft(self):
        self.collect()
        names = [cell[0] for cell in self.cells]
        now = dict(first=self.first, method=self.method, typed=self.typed, old=self.old, opened=self.opened, names=names, texts=self.texts())
        return dict(choice=self.choice, drafts={**self.drafts, self.choice: now})

    def choose(self, choice):
        """Another type for all inlets. The numbers of the old one wait until it is chosen again."""
        if choice == self.choice:
            return
        held = self.draft()
        self.drafts, before = held['drafts'], held['drafts'][self.choice]
        self.cells = cells_of(self.owner.session, self.known.zone, self.key, self.known.index, choice)
        self.know(choice)
        if choice in self.drafts:
            self.restore(self.drafts[choice])
        elif choice == self.known.stored_choice and self.known.stored:
            self.start(self.known.stored, self.known.inputs)
        else:
            self.start(self.carried(before))
        self.build()
        self.changed.emit()

    def patch(self):
        """The boundary in the loaded mesh, or None. Measured once, and only when a method needs it."""
        if self._patch is None:
            zone = self.owner.mesh()
            self._patch = (measure(zone, self.owner.marker) if zone is not None else None,)
        return self._patch[0]

    def build(self):
        from .desktop_boundary import Boxes
        if self.inner is not None:
            if self.combo is not None:
                self.combo.setParent(self)
            self.note.setParent(self)
            self.column.removeWidget(self.inner)
            self.inner.hide()
            self.inner.deleteLater()
        roles = math.roles(self.where, self.form, self.method)
        names = [cell[0] for cell in self.cells[self.at:]] if self.method == self.methods[0] else []
        if self.form == 'outlet' and self.where.dimension == 2:
            names = []                          # a flow per metre of depth
        self.places = {role: self.at+i for i, role in enumerate(roles)}
        cells = self.cells[:self.at]+[(names[i] if i < len(names) else math.label(self.where, r), 'float', ()) for i, r in enumerate(roles)]
        shown = self.first+[self.typed[self.method].get(r, '') for r in roles]
        self.inner = Boxes(cells, shown, key=self.key, dimension=self.where.dimension, condition=self.owner.kind)
        self.inner.limit = self._limit
        self.fields = self.inner.fields
        self.column.addWidget(self.inner)
        self.inner.changed.connect(self.edited)
        self.place_choice()
        self.say()

    def place_choice(self):
        """The choice stands above the boxes that it changes, the numbers of SU2 below them."""
        names = self.inner.names
        if self.form == 'plain' or not names:
            self.note.hide()
            return
        first = names[self.at] if len(names) > self.at else None
        rows = (first or names[-1]).parentWidget().layout()
        if len(self.methods) > 1:
            if self.combo is None:
                self.combo = QComboBox(objectName='su2_velocity_method')
                self.combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                self.combo.setMinimumContentsLength(10)
                self.combo.currentIndexChanged.connect(self.switch)
            self.combo.blockSignals(True)
            self.combo.clear()
            for method in self.methods:
                self.combo.addItem(method_name(self.where, self.form, method), method)
            self.combo.setCurrentIndex(self.methods.index(self.method))
            self.combo.blockSignals(False)
            label = QLabel(TITLES[self.form], wordWrap=True)
            label.setBuddy(self.combo)
            self.combo.setAccessibleName(TITLES[self.form])
            rows.insertRow(rows.getWidgetPosition(first)[0] if first else rows.rowCount(), label, self.combo)
            self.combo.show()
            chain = [*self.fields[:self.at], self.combo, *self.fields[self.at:]]
            for one, two in zip(chain, chain[1:]):
                QWidget.setTabOrder(one, two)
        elif self.combo is not None:
            self.combo.hide()
        rows.addRow(self.note)

    # ------------------------------------------------------------ the numbers
    @property
    def limit(self):
        return self._limit

    @limit.setter
    def limit(self, rule):
        self._limit = self.inner.limit = rule

    def collect(self):
        texts = self.inner.texts()
        self.first = texts[:self.at]
        self.typed[self.method] = {role: texts[i] for role, i in self.places.items()}

    def numbers(self, method=None):
        """(all numbers of the record, basis, note). ValueError when a box is wrong."""
        self.collect()
        method = method or self.method
        cells, texts = self.inner.cells, self.inner.texts()
        before = [form.number(c[0], t) if c[1] == 'float' else t for c, t in zip(cells[:self.at], texts)]
        typed = {role: form.number(math.label(self.where, role), self.typed[method].get(role, ''))
                 for role in math.roles(self.where, self.form, method)}
        patch = self.patch() if {'inward', 'area'} & set(math.needs(self.form, method)) else None
        found, base, note = self.known.result(method, typed, before, patch, self.old)
        return before+found, base, note

    def moved(self):
        """What has changed around the numbers since they were given: the mesh, the density or the gas."""
        try:
            return math.moved(self.old, self.numbers()[1])
        except ValueError:
            return []

    def switch(self, *_):
        """Another way to give the same velocity. The boxes start with the numbers of now."""
        method, focus = self.combo.currentData(), self.combo.hasFocus()
        old = self.method
        try:
            now = self.numbers()[0]
        except ValueError:
            now = None
        try:
            patch = self.patch() if {'inward', 'area'} & set(math.needs(self.form, method)) else None
            try:
                before = [form.number(c[0], t) for c, t in zip(self.inner.cells, self.first)]
                base = math.basis(self.where, self.form, method, before, patch, self.old)
            except Wrong:
                base = None                     # a density or a temperature that is still missing
            except ValueError as exc:
                if str(exc) in (math.FLAT_ONLY, math.NO_MESH):
                    raise
                base = None
                if patch is None and {'inward', 'area'} & set(math.needs(self.form, method)):
                    raise ValueError(math.NO_MESH) from None
                if patch is not None and 'inward' in math.needs(self.form, method) and not patch.flat:
                    raise ValueError(math.FLAT_ONLY) from None
        except ValueError as exc:
            self.combo.blockSignals(True)
            self.combo.setCurrentIndex(self.methods.index(old))
            self.combo.blockSignals(False)
            self.say(str(exc))
            return
        if not self.fits(method, now):
            if now is not None and base is not None:
                found = math.inputs(self.where, self.form, method, now[self.at:], base)
                self.typed[method] = {r: text(v) for r, v in found.items()}
            else:                               # a box with the same name keeps its text
                self.typed[method] = {r: self.typed[old].get(r, '') for r in math.roles(self.where, self.form, method)}
        self.method = method
        self.build()
        if focus:
            self.combo.setFocus()
        self.changed.emit()

    def fits(self, method, now):
        """Whether the texts that this method had before still give the numbers of now."""
        if method not in self.typed or now is None:
            return False
        try:
            before = self.numbers(method)[0]
        except ValueError:
            return False
        return all(abs(a-b) <= 1e-9*max(1., abs(a), abs(b)) for a, b in zip(before, now))

    # ------------------------------------------------------------ the line below the boxes
    def edited(self):
        for field in self.fields:
            if field.property('su2_error'):
                self.refuse(field, self.problem(field))
        self.say()
        self.changed.emit()

    def say(self, refused=''):
        lines = []
        try:
            values, base, note = self.numbers()
            found = values[self.at:]
            typed = [self.typed[self.method].get(r, '') for r in math.roles(self.where, self.form, self.method)]
            if self.method != self.methods[0] or not given_values.same(found[:len(typed)], typed):
                lines.append('For the solver: '+math.result_text(self.where, self.form, self.method, found, base))
            if self.form == 'supersonic' and self.where.gas:
                speed = sum(v*v for v in found[:self.where.dimension])**.5
                mach = speed/math.basis(self.where, self.form, 'mach', values)['sound']
                lines.append((f'Mach number {mach:.4g}.' if self.method != 'mach' else '')+(' A supersonic inlet needs a Mach number above 1.' if mach <= 1 else ''))
            moved = math.moved(self.old, base)
            if moved:
                lines.append(' '.join(CHANGED[n]+'.' for n in moved)+' OK writes the new numbers.')
            lines.append(note)
        except ValueError:
            if self.method != self.methods[0]:
                lines.append('The numbers for the solver appear here when the boxes are filled.')
        if self.form in ('faces', 'held'):
            lines.append(FACES)
        if self.where.viscous and self.method in ('volume_flow', 'mass_flow') and self.form != 'outlet':
            lines.append('At a wall the speed is that of the wall, so the flow in the run is lower. A finer mesh at the wall brings it closer.')
        lines.append(refused)
        said = ' '.join(filter(None, lines))
        self.note.setText(said)
        self.note.setVisible(bool(said) and self.form != 'plain')

    # ------------------------------------------------------------ the protocol of Boxes
    def texts(self):
        """The numbers of SU2 as texts, whatever the user typed. A wrong entry of SU2's own form stays as it is."""
        self.collect()
        if self.untouched():
            return list(self.known.stored)
        own = [self.typed[self.method].get(r, '') for r in math.roles(self.where, self.form, self.method)]
        if self.method == self.methods[0] and self.form not in ('faces', 'held'):
            rest = self.known.stored[self.at+len(own):] or ['0']*(len(self.cells)-self.at-len(own))
            return [*self.first, *own, *rest][:len(self.cells)]
        try:
            return [*self.first, *map(text, self.numbers()[0][self.at:])]
        except ValueError:
            return [*self.first, *['']*(len(self.cells)-self.at)]

    record = texts

    def problem(self, field):
        """What is wrong with one box, or ''. A direction of 0 is told at its first box."""
        i = self.fields.index(field)
        found = self.inner.problem(field)
        if found:
            return found
        role = next((r for r, place in self.places.items() if place == i), '')
        try:
            if role in ('speed', 'volume_flow', 'mass_flow'):
                math.not_negative(form.number(role, field.text()), role)      # told also while another box is wrong
            self.numbers()
        except Wrong as exc:
            place = self.places.get(exc.role, 0 if exc.role in ('density', 'temperature') else self.at)
            return str(exc) if place == i else ''
        except ValueError:
            return ''                           # another box has the fault
        return ''

    def values(self):
        self.collect()
        self.wrong = []
        if self.untouched() and not self.moved():
            return form.convert(self.cells, self.known.stored)
        found = [self.problem(field) for field in self.fields]
        for field, said in zip(self.fields, found):
            self.refuse(field, said)
        self.wrong = [field for field, said in zip(self.fields, found) if said]
        if self.wrong:
            raise ValueError(next(filter(None, found)))
        return self.numbers()[0]

    def refuse(self, field, said):
        from .field_errors import mark
        mark([field], [str(said)], self.problem)

    def given(self):
        """The inputs for the comment line. SU2's own form needs none."""
        if self.form == 'plain' or self.untouched() and not self.moved():
            return []
        numbers, base, _ = self.numbers()
        return [remembered(self.method, self.methods[0], self.typed[self.method], numbers[self.at:], base)]


def remembered(method, first, typed, numbers, base):
    """(topic, inputs, result) for given_values.keep. The numbers that SU2 reads as they were typed need no line."""
    if method == first and given_values.same(list(typed.values()), numbers[:len(typed)]):
        return TOPIC, None, numbers
    return TOPIC, dict(method=method, values=dict(typed), basis=base), numbers


class InletType(Group):
    """The type of the compressible inlets. SU2 has one for all inlets of a zone."""
    above = True

    def __init__(self, where):
        super().__init__('Inlet type')
        self.setObjectName('su2_inlet_type_group')
        self.where = where
        self.zone = zone_of(where.case, where.scope, where.home)
        self.now = str(where.case.get(TYPE, self.zone).value)
        self.combo = SettingCombo('', of(TYPE))
        self.combo.setObjectName('su2_inlet_type')
        types = list(where.session.options(TYPE, self.zone))
        self.combo.addItems(types if self.now in types else [*types, self.now])
        self.combo.setCurrentIndex(self.combo.findText(self.now))
        # The window writes to the scope of the condition. A zone with a type of its own does not read that one.
        own = self.zone != where.scope and TYPE in where.case.keys(self.zone)
        self.combo.setEnabled(not own)
        rows = QFormLayout(self)
        rows.addRow('Type', self.combo)
        self.note = QLabel(wordWrap=True, objectName='su2_inlet_type_note')
        rows.addRow(self.note)
        self.own = own
        self.combo.currentIndexChanged.connect(self.choose)
        self.tell()

    def others(self):
        return [str(row.marker) for row in self.where.case.get('MARKER_INLET', self.zone).value or () if str(row.marker) != self.where.marker]

    def tell(self):
        said = 'The type holds for all inlets of this zone.'
        if self.own:
            said += ' This zone has a type of its own, and the condition is set for the whole case. Change the type in the settings of the zone.'
        others = self.others()
        if self.combo.currentText() != self.now and others:
            said += (f' The numbers of {", ".join(others)} stay as typed and get the new meaning. Open '
                     f'{"it" if len(others) == 1 else "each of them"} and enter new values.')
        self.note.setText(said)

    def choose(self, *_):
        self.tell()
        values = getattr(self.window(), 'values', None)
        if isinstance(values, Values):
            values.choose(self.combo.currentText())
        self.changed.emit()

    def draft(self):
        return self.combo.currentText()

    def restore(self, draft):
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(self.combo.findText(draft))
        self.combo.blockSignals(False)
        self.tell()

    def settings(self):
        chosen = self.combo.currentText()
        return [(TYPE, chosen)] if chosen != self.now else []


# ---------------------------------------------------------------------- hooks
def editor(where, key, cells, texts, draft):
    if key not in KEYS or KIND_BY_NAME.get(where.kind) is None or KIND_BY_NAME[where.kind].key != key:
        return None
    solver = where.case.get('SOLVER', zone_of(where.case, where.scope, where.home)).value
    if key == 'MARKER_OUTLET' and solver not in INC:
        return None
    choice = where.type()
    if solver in INC and key != 'MARKER_SUPERSONIC_INLET' and not choice:
        return None                             # the type comes first
    if solver in COMPRESSIBLE and key == 'MARKER_INLET':
        choice = (draft or {}).get('choice') or str(where.case.get(TYPE, zone_of(where.case, where.scope, where.home)).value)
        cells = cells_of(where.session, zone_of(where.case, where.scope, where.home), key, form.row(where.session, where.scope, key, where.marker)[0], choice)
    values = Values(where, key, cells, texts, draft, choice)
    return values if values.form != 'plain' or solver in INC or key == 'MARKER_INLET' and solver in COMPRESSIBLE else None


def groups(where):
    zone = zone_of(where.case, where.scope, where.home)
    acts = where.kind == 'inlet' and where.case.get('SOLVER', zone).value in COMPRESSIBLE
    return [InletType(where)] if acts else []


def page_line(case, scope, key):
    """The type in the settings of the page: a text while an inlet has the choice in its window. '' keeps the box."""
    if key != TYPE or case.get('SOLVER', scope).value not in COMPRESSIBLE or not case.get('MARKER_INLET', scope).value:
        return ''
    now = str(case.get(TYPE, scope).value)
    return of(TYPE).get(now, now)+'. Change it in the window of an inlet, because the numbers of the inlet belong to its type.'


# ---------------------------------------------------------------------- API
DESCRIPTIONS = {
    'boundary.inlet.velocity.get': 'Read how the velocity, direction or flow of an inlet or outlet is given, the methods that act there and the '
                                   'numbers of the solver.',
    'boundary.inlet.velocity.set': 'Give the velocity, direction or flow of an inlet or outlet by one of its methods, such as normal, angles, mach '
                                   'or volume_flow. SU2Flow writes the numbers of SU2 in one undo step.',
}


def _slug(label):
    """The name of a number in front of the velocity: Total temperature (K) is total_temperature."""
    return label.partition(' (')[0].lower().replace(' ', '_')


def commands(window):
    from .original_commands_more import FLAG, NAMES as TEXTS, NOTE, OBJECTS
    from .setup_ops import SCOPE, TEXT, check_marker, check_scope, contract, mesh_zones, result, session_of

    def known(marker, scope, inlet_type=None):
        session = session_of(window)
        check_scope(session, scope)
        check_marker(window, scope, marker)
        owner, held = form.condition(session, scope, marker)
        kind = (held or {}).get('kind')
        spec = KIND_BY_NAME.get(kind)
        if spec is None or spec.key not in KEYS:
            raise ValueError(f'{marker} is no inlet or outlet. Set its condition with boundary.type.set first.')
        if inlet_type is not None:
            solver = session.case.get('SOLVER', scope).value
            types = list(session.options(TYPE, scope)) if spec.key == 'MARKER_INLET' and solver in COMPRESSIBLE else []
            if inlet_type not in types:
                raise ValueError(f'inlet_type is one of {", ".join(types)}.' if types else
                                 'inlet_type acts for a compressible inlet only. Use inc_inlet_type of boundary.type.set for an incompressible one.')
        zone = next((z for z in mesh_zones(window, scope) if any(m.name == marker for m in z.markers)), None)
        found = Known(session, owner, scope, marker, spec.key, inlet_type, zone)
        if found.form == 'plain':
            raise ValueError(f'{marker} has no velocity to give. Use boundary.type.set for its values.')
        found.kind, found.mesh = kind, zone
        found.cells = cells_of(session, found.zone, spec.key, found.index, found.choice)
        return found

    def side(found, method):
        needed = {'inward', 'area'} & set(math.needs(found.form, method))
        return measure(found.mesh, found.marker) if needed and found.mesh is not None else None

    def report(found, scope):
        at, where = math.BEFORE[found.form], found.where
        inputs = found.inputs or {}
        method = inputs.get('method') or math.methods(where, found.form)[0]
        old = inputs.get('basis', {})
        typed = dict(inputs['values']) if inputs else dict(zip(math.roles(where, found.form, method), found.stored[at:]))
        changed = []
        if old:
            try:
                before = [float(t) for t in found.stored[:at]]
                changed = math.moved(old, math.basis(where, found.form, method, before, side(found, method), old))
            except ValueError as exc:
                changed = [str(exc)]
        offers = [dict(method=m, label=method_name(where, found.form, m) if m in NAMES else m,
                       values=[dict(name=r, label=math.label(where, r)) for r in math.roles(where, found.form, m)])
                  for m in math.methods(where, found.form)]
        return dict(marker=found.marker, scope=scope, condition=found.kind, type=found.choice or None, method=method, values=typed,
                    state={_slug(c[0]): t for c, t in zip(found.cells[:at], found.stored)}, methods=offers,
                    numbers=[dict(label=c[0], value=float(t)) for c, t in zip(found.cells, found.stored)], outdated=changed,
                    note=FACES if found.form in ('faces', 'held') else None)

    def get(marker, scope='master'):
        return report(known(marker, scope), scope)

    def put(marker, method, values, state=None, inlet_type=None, scope='master'):
        found = known(marker, scope, inlet_type)
        where, at = found.where, math.BEFORE[found.form]
        methods = math.methods(where, found.form)
        if method not in methods:
            raise ValueError(f'method is one of {", ".join(methods)} for {marker}.')
        roles = math.roles(where, found.form, method)
        if not isinstance(values, dict) or set(values) != set(roles):
            raise ValueError(f'values needs {", ".join(roles) or "no entry"} for the method {method}.')
        typed = {r: str(values[r]) for r in roles}
        numbers = {r: form.number(math.label(where, r), typed[r]) for r in roles}
        same = found.choice == found.stored_choice
        names = [_slug(c[0]) for c in found.cells[:at]]
        unknown = [n for n in state or {} if n not in names]
        if unknown:
            raise ValueError(f'{unknown[0]!r} is no value of this inlet. Its values are {", ".join(names)}.')
        before = []
        for name, cell, held in zip(names, found.cells, found.stored):
            given = (state or {}).get(name, held if same else None)
            if given is None:
                raise ValueError(f'The type changes, so state needs {" and ".join(names)}.')
            before.append(form.number(cell[0], str(given)))
        old = (found.inputs or {}).get('basis')
        patch = side(found, method)
        tail, base, note = found.result(method, numbers, before, patch, old)
        record = form.named(found.kind, before+tail)
        aligned = form.aligned(found.session, found.zone, found.kind)
        if aligned:
            record[aligned[0]] = found.choice
        steps = len(found.session.undo_stack)
        others = [str(r.marker) for r in found.session.case.get('MARKER_INLET', found.scope).value or () if str(r.marker) != marker]
        form.apply(found.session, found.scope, marker, found.kind, record, home=scope, settings=[] if same else [(TYPE, found.choice)],
                   given=[remembered(method, methods[0], typed, tail, base)])
        changed = len(found.session.undo_stack) != steps
        if changed:
            window.su2_document.refresh()
        return dict(report(known(marker, scope), scope), changed=changed, inlets_to_review=[] if same else others)

    rows = dict(marker=TEXT, scope=TEXT, condition=TEXT, type=NOTE, method=TEXT, values=dict(type='object'), state=dict(type='object'),
                methods=OBJECTS, numbers=OBJECTS, outdated=TEXTS, note=NOTE)
    marker = dict(type='string', nullable=False, description='Exact boundary name, an inlet, a supersonic inlet or an outlet.')
    every = sorted({m for table in math.METHODS.values() for m in table} - {'plain'})
    return {
        'boundary.inlet.velocity.get': contract(get, result('How the velocity is given, and the numbers of SU2.', **rows), marker=marker, scope=SCOPE),
        'boundary.inlet.velocity.set': contract(put, result('The new values and the numbers of SU2.', **rows, changed=FLAG, inlets_to_review=TEXTS),
                                                marker=marker, scope=SCOPE,
                                                method=dict(type='string', nullable=False, enum=every,
                                                            description='One of the methods that boundary.inlet.velocity.get lists for this boundary.'),
                                                values=dict(type='object', nullable=False, description=(
                                                    'The numbers of the method by name, such as {"speed": 12.5} for normal. '
                                                    'The names and units are in the methods of boundary.inlet.velocity.get.')),
                                                state=dict(type='object', nullable=True, description=(
                                                    'New values in front of the velocity, such as temperature or density. The others stay.')),
                                                inlet_type=dict(type='string', nullable=True, enum=['TOTAL_CONDITIONS', 'MASS_FLOW'], description=(
                                                    'New type of all compressible inlets of the zone. It needs all of state.'))),
    }
