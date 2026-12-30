"""The free stream of a zone, edited in the window of a far-field boundary."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QLineEdit, QWidget

from . import far_field_state as state
from .boundary_panels import Group
from .box_captions import BoxGrid
from .box_need import BOX_WIDTH
from .value_names import unit_text

FAR = 'farfield'
GIVEN_AS = dict(velocity='Velocity given as', direction='Direction given as', state='State given as')
TRIPLES = {'velocity': 'Velocity', 'direction': 'Direction'}
HINTS = dict(
    angle_of_attack='Turns the flow from the X axis of the mesh towards Z, in 2D towards Y. This is the angle of attack (AOA) of a body '
                    'that lies along X.',
    sideslip='Turns the flow from the X axis of the mesh towards Y. This is the sideslip angle of a body that lies along X.',
    direction_x='The length of the direction does not matter.', direction_y='The length of the direction does not matter.',
    direction_z='The length of the direction does not matter.', pressure='Absolute static pressure.', temperature='Static temperature.',
    length='The length that the Reynolds number refers to.')


def unit_of(session, scope, name):
    """The unit of a box in the unit system of the case, or ''."""
    us = session.case.get('SYSTEM_MEASUREMENTS', scope).value == 'US'
    if name == 'altitude':
        return 'ft' if us else 'm'
    key = state.BOXES[name][1]
    unit = session.schema.get(key).unit if key else None
    return unit_text(unit['us' if us else 'si']) if unit else ''


def digits(value):
    return format(value, '.5g')


class FreeStream(Group):
    """Boxes of the chosen methods. The numbers of SU2 come from far_field_state."""

    def __init__(self, where, now):
        super().__init__('Free stream')
        self.setObjectName('su2_free_stream')
        self.session, self.home, self.marker, self.now = where.session, where.home, where.marker, now
        self.names = list(dict.fromkeys((where.marker, *state.far(where.case, where.scope))))
        self.inputs = state.remembered(self.session, where.scope, where.home, where.marker, now)
        self.touched = self.filling = False
        self.form = form = QFormLayout(self)
        form.addRow(QLabel(' '.join(state.sentences(self.session, self.home, now)), wordWrap=True, objectName='su2_free_stream_scope'))
        self.lists, self.boxes, self.rows = {}, {}, {}
        self.choice('velocity')
        self.single('mach')
        self.single('speed')
        self.triple('velocity')
        self.choice('direction')
        self.single('angle_of_attack')
        self.single('sideslip')
        self.triple('direction')
        self.choice('state')
        for name in ('altitude', 'reynolds', 'length', 'pressure', 'temperature', 'density', 'temperature_ve'):
            self.single(name)
        self.result = QLabel(wordWrap=True, objectName='su2_free_stream_result')
        form.addRow(self.result)
        self.write(self.inputs)
        self.arrange()

    # ------------------------------------------------------------ the widgets
    def choice(self, name):
        rows = state.choices(self.now, name)
        if len(rows) < 2:
            return
        box = QComboBox(objectName='su2_free_stream_'+name)
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for value, words in rows:
            box.addItem(words, value)
        box.setAccessibleName(GIVEN_AS[name])
        box.currentIndexChanged.connect(lambda _: self.chosen(name))
        self.form.addRow(GIVEN_AS[name], box)
        self.lists[name] = self.rows[name+'_list'] = box

    def box(self, name):
        box = QLineEdit(objectName='su2_free_stream_'+name)
        box.setAccessibleName(state.title(self.now, name))
        box.setMinimumWidth(BOX_WIDTH)
        box.setProperty('su2_help', HINTS.get(name, ''))
        box.setToolTip(HINTS.get(name, ''))
        box.setPlaceholderText(state.default(self.now, name))
        box.textChanged.connect(self.edited)
        self.boxes[name] = box
        return box

    def caption(self, name, words):
        unit = unit_of(self.session, self.home, name)
        return QLabel(f'{words} ({unit})' if unit else words, wordWrap=True)

    def single(self, name):
        if not state.may_act(self.now, name):
            return
        words = 'Density' if name == 'density' else state.title(self.now, name)
        self.rows[name] = self.box(name)
        self.form.addRow(self.caption(name, words), self.rows[name])

    def triple(self, name):
        names = state.axes(name, self.now)
        host = QWidget()
        grid = BoxGrid(host)
        grid.setContentsMargins(0, 0, 0, 0)
        boxes = [self.box(each) for each in names]
        if len(names) == 3:                     # the whole width, so three long numbers stay in one row
            unit = unit_of(self.session, self.home, names[0])
            grid.place(boxes, [f'{TRIPLES[name]} {axis}'+(f' ({unit})' if unit else '') for axis in 'XYZ'])
            self.form.addRow(host)
        else:
            grid.place(boxes, list('XY'))
            self.form.addRow(self.caption(names[0], TRIPLES[name]), host)
        self.rows.update({each: host for each in names})

    # ------------------------------------------------------------- the entries
    def write(self, inputs):
        self.filling = True
        for name, box in self.lists.items():
            box.setCurrentIndex(box.findData(inputs[name]))
        for name, box in self.boxes.items():
            if name in inputs:
                box.setText(inputs[name])
        self.filling = False

    def read(self):
        return {**self.inputs, **{name: box.currentData() for name, box in self.lists.items()},
                **{name: box.text() for name, box in self.boxes.items()}}

    def chosen(self, name):
        """Another way to give the same flow: the new boxes start with the state that the old ones gave."""
        if self.filling:
            return
        self.touched = True
        before = {**self.read(), name: self.inputs[name]}
        after = self.read()
        values, wrong = state.solve(self.now, before)
        new = [each for each in state.shown(self.now, after) if each not in state.shown(self.now, before)]
        found = {} if wrong else state.fill(self.now, before, values)
        self.inputs = after
        self.write({**after, **{each: found[each] for each in new if each in found}})
        self.arrange()
        self.changed.emit()

    def edited(self, *_):
        if self.filling:
            return
        self.touched = True
        self.tell()
        self.changed.emit()

    def arrange(self):
        inputs = self.read()
        self.inputs = inputs
        shown = set(state.shown(self.now, inputs)) | {'velocity_list', 'state_list'}
        if inputs['velocity'] != 'components':
            shown.add('direction_list')
        for host in set(self.rows.values()):
            self.form.setRowVisible(host, any(name in shown for name, each in self.rows.items() if each is host))
        self.tell()

    def tell(self):
        """What the solver gets, as far as the boxes do not show it."""
        inputs = self.read()
        values, wrong = state.solve(self.now, inputs)
        shown = state.shown(self.now, inputs)
        text = []
        if not wrong:
            then = state.outcome(self.now, values)
            got, n = state.derived(then), then.numbers
            if self.now.family != 'incompressible' and 'mach' not in shown:
                text.append(f"Mach number {digits(n['MACH_NUMBER'])}")
            if got.get('speed') is not None and 'speed' not in shown:
                text.append(f"speed {digits(got['speed'])} {unit_of(self.session, self.home, 'speed')}")
            if self.now.family != 'incompressible' and 'angle_of_attack' not in shown:
                text += [f"{state.title(self.now, name)} {digits(n[key])}°" for name, key in
                         (('angle_of_attack', 'AOA'), ('sideslip', 'SIDESLIP_ANGLE'))[:1 if self.now.flat else 2]]
            for name in ('pressure', 'temperature', 'reynolds') if self.now.family != 'incompressible' else ():
                if name in got and name not in shown:
                    unit = unit_of(self.session, self.home, name)
                    text.append(f"{state.title(self.now, name)} {digits(got[name])}{' '+unit if unit else ''}")
        line = 'This gives: '+', '.join(part if part.startswith(('Mach', 'Reynolds')) else part[0].lower()+part[1:] for part in text)+'.'
        found = [line] if text else []
        if inputs['state'] == 'reynolds' and not wrong and 'pressure' not in got:
            found.append('The solver calculates the pressure from the Reynolds number.')
        if inputs['state'] == 'altitude':
            found.append(f'Standard atmosphere, from 0 to {state.top(self.now.us)}.')
        if self.now.family != 'incompressible':
            found.append(state.ANGLES)
        if self.now.family == 'compressible' and not self.now.gas:
            found.append('A speed needs a gas with a fixed gas constant, such as air. Here only the Mach number can be given.')
        self.result.setText(' '.join(found))
        self.result.setVisible(bool(found))

    def speed(self):
        """The flow speed of the boxes in the unit of the case, or None."""
        values, wrong = state.solve(self.now, self.read())
        return None if wrong else state.derived(state.outcome(self.now, values)).get('speed')

    def stream(self):
        """The numbers that the boxes give now, for the group of the turbulence."""
        values, wrong = state.solve(self.now, self.read())
        return {} if wrong else {key: value for key, value in state.outcome(self.now, values).numbers.items() if value is not None}

    # -------------------------------------------------------------- the window
    def draft(self):
        return self.touched, self.read()

    def restore(self, draft):
        touched, inputs = draft
        self.write(inputs)
        self.arrange()
        self.touched = touched

    def problem(self, box):
        return state.solve(self.now, self.read())[1].get(next(n for n, b in self.boxes.items() if b is box), '')

    def wrong(self):
        from .field_errors import mark
        found = state.solve(self.now, self.read())[1] if self.touched else {}
        mark(list(self.boxes.values()), [found.get(name, '') for name in self.boxes], self.problem)
        return [self.boxes[name] for name in state.shown(self.now, self.read()) if name in found]

    def settings(self):
        return state.edits(self.now, state.solve(self.now, self.read())[0]) if self.touched else []

    def given(self):
        if not self.touched:
            return []
        inputs = self.read()
        then = state.outcome(self.now, state.solve(self.now, inputs)[0])
        return [state.note(then, inputs, state.noted(self.session.case, self.names))]


class Apart(Group):
    """The list of this boundary stands in the whole case and the zone has a free stream of its own."""

    def __init__(self):
        super().__init__('Free stream')
        layout = QFormLayout(self)
        layout.addRow(QLabel('This boundary is set for the whole case, but this zone has free-stream values of its own. '
                             'Change them on the pages Reference Values and Initialization of this zone.', wordWrap=True))


def state_of(session, home, mesh=None):
    dimension = session.case.mesh_dimension(home) or getattr(mesh, 'ndime', None)
    return state.facts(session, home, dimension)


def groups(where):
    if where.kind != FAR:
        return []
    now = state_of(where.session, where.home, where.mesh())
    if now is None:
        return []
    if state.apart(where.case, where.scope, where.home, now):
        return [Apart()]
    mine = FreeStream(where, now)
    from . import turbulence_given
    make = getattr(turbulence_given, 'free_stream_group', None)
    theirs = make(where) if make else None
    if theirs is None:
        return [mine]
    if hasattr(theirs, 'speed'):
        theirs.speed, theirs.values = mine.speed, mine.stream
        theirs.refresh()
        mine.changed.connect(theirs.refresh)
    return [mine, theirs]


# ------------------------------------------------------------ one place for a setting
def elsewhere(document, scope):
    """{setting: far-field boundary} of the settings that the far-field window edits in place of the pages.

    Only while the window can be opened: a mesh with that boundary is loaded. An edit that waits keeps its box."""
    from . import desktop_boundary
    session = document.session
    if session is None or not desktop_boundary.active() or getattr(desktop_boundary.app.window, 'su2_document', None) is not document:
        return {}
    marker = first(session, scope)
    if marker is None:
        return {}
    return {key: marker for key in held(session, scope) if (scope, key) not in document.pending}


def held(session, scope):
    """The settings of this configuration that belong to its far-field boundaries."""
    case = session.case
    if not state.far(case, scope):
        return []
    place = scope if 'MARKER_FAR' in case.keys(scope) else 'master'
    zones = [zone for zone in case.zone_scopes() if 'MARKER_FAR' not in case.keys(zone)] if scope == 'master' else []
    found = []
    for each in zones or [scope]:
        kind = state.family(case.get('SOLVER', each).value)
        keys = state.keys_of(kind)
        if place != each and any(key in case.keys(each) for key in keys):
            continue                                        # see Apart
        if kind == 'incompressible':
            now = state.facts(session, each)
            keys = ['INC_VELOCITY_INIT', *(f'INC_{name.upper()}_INIT' for name in now.acts)]
        found += keys
        found += turbulence_keys(case, each, place)
    return list(dict.fromkeys(found))


def turbulence_keys(case, scope, place):
    """The settings of the group that turbulence_given adds to the window."""
    from . import turbulence_given as given
    model = given.model_of(case, scope) if hasattr(given, 'free_stream_group') else None
    if model is None:
        return []
    keys = list(given.KEYS[model])+([given.INTENSITY] if model == 'SA' and given.transition(case, scope) else [])
    return [] if place != scope and any(key in case.keys(scope) for key in keys) else keys


def first(session, scope):
    """The first far-field boundary that the loaded mesh has in this configuration, or None."""
    from . import desktop_boundary
    zones = desktop_boundary.app.window.su2_geometry[1].zones
    scopes = list(session.case.zone_scopes())
    if scope != 'master' and len(scopes) == len(zones):
        zones = [zones[scopes.index(scope)]]
    names = {str(m.name) for zone in zones for m in zone.markers}
    return next((name for name in state.far(session.case, scope) if name in names), None)


def rows(document, ident, scope):
    """[(group, key)] of the lines that stand on a page in place of the boxes."""
    from .native_pages import LINKS, PAGES
    session = document.session
    there = elsewhere(document, scope)
    linked = tuple((title, keys) for title, _, keys in LINKS.get(ident, ()))
    if session.case.mesh_dimension(scope) == 2 and not session.case.get('SIDESLIP_ANGLE', scope).value:
        there = {key: marker for key, marker in there.items() if key != 'SIDESLIP_ANGLE'}       # not read in 2D, and the window has no box for it
    return [(title, key) for title, keys in (*PAGES.get(ident, ()), *linked) for key in keys
            if key in there and (key in session.active[scope] or session.case.is_set(key, scope))]


def summary(document, keys, scope='master'):
    """The present values as one line for each setting, with one link to the window. '' without a far-field boundary."""
    from html import escape
    from .desktop_general import link
    from .home_links import with_unit
    session = document.session
    there = elsewhere(document, scope)
    lines = [f'{escape(session.nav.item(key).label or key)}: {escape(with_unit(session, key, scope))}' for key in keys if key in there]
    if not lines:
        return ''
    marker = there[next(key for key in keys if key in there)]
    lines[0] += ' · '+link('farfield/'+scope, 'Set at the boundary '+marker)
    return '<br>'.join(lines)


def open_window(window, scope):
    """Show the window of the first far-field boundary of a configuration. False when there is none."""
    from su2flow_ui.view.main_window.navigator_view import MenuItem
    from . import desktop_boundary
    marker = first(window.su2_document.session, scope)
    if marker is None or not window.navigateToMenu('MENU_SETUP_BOUNDARY_CONDITIONS'):
        return False
    tries = [40]
    def reveal():
        page = window._menuPages[MenuItem.MENU_SETUP_BOUNDARY_CONDITIONS.value].widget
        item = page is not None and window._contentView.currentPage() is page and page.isVisible() and item_of(page, scope, marker)
        if item:
            desktop_boundary.open_form(page, item)
        elif tries[0]:                          # the page before this one may still be saving
            tries[0] -= 1
            QTimer.singleShot(50, window, reveal)
    QTimer.singleShot(50, window, reveal)
    return True


def item_of(page, scope, marker):
    from .desktop_boundary import scope_of
    def fits(item):
        try:
            return item.bcname() == marker and scope in ('master', scope_of(item.rname))
        except ValueError:
            return False
    return next((item for item in page._boundaries.values() if fits(item)), None)


# ------------------------------------------------------------------ the API
DESCRIPTIONS = {
    'boundary.far_field.get': 'Reads the free stream of a far-field boundary: how it was given, its values and what SU2 calculates from it.',
    'boundary.far_field.set': 'Sets the free stream of a far-field boundary as Mach number, speed or X, Y and Z, with a direction and a state.'}


def place_of(window, marker, scope):
    """(session, scope of the condition, facts) of a far-field boundary."""
    from . import boundary_form as form
    from .setup_ops import check_marker, check_scope, mesh_zones, session_of
    session = session_of(window)
    check_scope(session, scope)
    check_marker(window, scope, marker)
    place, record = form.condition(session, scope, marker)
    if (record or {}).get('kind') != FAR:
        raise ValueError(f'{marker} is no far-field boundary. Set this condition with boundary edit first.')
    now = state_of(session, scope, mesh_zones(window, scope)[0])
    if now is None:
        raise ValueError(f"SOLVER = {session.case.get('SOLVER', scope).value} has no free stream.")
    if state.apart(session.case, place, scope, now):
        raise ValueError(f'The far-field list stands in the whole case, but {scope} has free-stream values of its own. '
                         'Change these settings in the zone.')
    return session, place, now


def answer(session, place, scope, marker, now):
    inputs = state.remembered(session, place, scope, marker, now)
    return dict(marker=marker, scope=scope, condition_scope=place, boundaries=state.far(session.case, scope),
                **{name: inputs[name] or None for name in state.CHOICES},
                choices={name: [value for value, _ in state.choices(now, name)] for name in state.CHOICES},
                values=[dict(name=name, label=state.title(now, name), unit=unit_of(session, scope, name) or None,
                             value=inputs[name].strip() or None, default=state.default(now, name) or None)
                        for name in state.shown(now, inputs)],
                settings={key: list(value) if isinstance(value, tuple) else value for key, value in now.numbers.items()},
                calculated=state.derived(now), notes=state.sentences(session, scope, now))


def commands(window):
    from .setup_ops import SCOPE, TEXT, contract, result

    def far_field_get(marker, scope='master'):
        session, place, now = place_of(window, marker, scope)
        return answer(session, place, scope, marker, now)

    def far_field_set(marker, values=None, velocity=None, direction=None, state_as=None, scope='master'):
        from . import boundary_form as form
        session, place, now = place_of(window, marker, scope)
        inputs = state.remembered(session, place, scope, marker, now)
        before = dict(inputs)
        for name, wanted in (('velocity', velocity), ('direction', direction), ('state', state_as)):
            offered = [value for value, _ in state.choices(now, name)]
            if wanted is not None and wanted not in offered:
                raise ValueError(f"{'state_as' if name == 'state' else name} is one of {', '.join(offered)}." if offered else
                                 f"{'state_as' if name == 'state' else name} does not act with this solver.")
            if wanted is not None and wanted != inputs[name]:
                numbers, wrong = state.solve(now, inputs)
                found = {} if wrong else state.fill(now, inputs, numbers)
                old = state.shown(now, inputs)
                inputs[name] = wanted
                inputs.update({each: found[each] for each in state.shown(now, inputs) if each not in old and each in found})
        shown = state.shown(now, inputs)
        if values is not None and not isinstance(values, dict):
            raise ValueError('Supply values as names with numbers.')
        for name, value in (values or {}).items():
            if name not in shown:
                raise ValueError(f'{name} is no value here. Use '+', '.join(shown)+'.')
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float, str))):
                raise ValueError(f'{name} takes one number.')
            inputs[name] = '' if value is None else state.plain_number(value) if isinstance(value, (int, float)) else value
        if inputs == before:
            return dict(answer(session, place, scope, marker, now), changed=[])
        numbers, wrong = state.solve(now, inputs)
        if wrong:
            raise ValueError(' '.join(f'{name}: {text}' for name, text in wrong.items()))
        settings = state.edits(now, numbers)
        names = [marker, *state.far(session.case, place)]
        form.apply(session, place, marker, FAR, {}, home=scope, settings=settings,
                   given=[state.note(state.outcome(now, numbers), inputs, state.noted(session.case, names))])
        window.su2_document.refresh()
        return dict(answer(session, place, scope, marker, place_of(window, marker, scope)[2]), changed=[key for key, _ in settings])

    marker = dict(type='string', nullable=False, description='Exact name of a far-field boundary.')
    def one_of(name, what):
        return dict(type='string', nullable=True, description=what+' Omit it to keep the present choice.',
                    schema=dict(type=['string', 'null'], enum=[*(value for value, _ in state.CHOICES[name]), None]))
    values = dict(type='object', nullable=True, description='Numbers by the names of boundary.far_field.get. null takes a value out, and the default of the solver acts.',
                  schema=dict(type='object', additionalProperties=dict(type=['number', 'string', 'null'])))
    out = dict(marker=TEXT, scope=TEXT, condition_scope=TEXT, boundaries=dict(type='array', items=TEXT), velocity=dict(type=['string', 'null']),
               direction=dict(type=['string', 'null']), state=dict(type=['string', 'null']), choices=dict(type='object'),
               values=dict(type='array', items=dict(type='object')), settings=dict(type='object'), calculated=dict(type='object'),
               notes=dict(type='array', items=TEXT))
    return {'boundary.far_field.get': contract(far_field_get, result('The free stream of all far-field boundaries of this configuration.', **out),
                                               marker=marker, scope=SCOPE),
            'boundary.far_field.set': contract(far_field_set, result('The free stream after the change.', **out, changed=dict(type='array', items=TEXT)),
                                               marker=marker, values=values, scope=SCOPE,
                                               velocity=one_of('velocity', 'How the speed is given.'),
                                               direction=one_of('direction', 'How the direction is given.'),
                                               state_as=one_of('state', 'How pressure and temperature are given.'))}
