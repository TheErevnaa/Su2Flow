"""Relative velocity and co-rotating view of SU2 solutions, kept as display settings of the project.

The files and their Velocity stay as SU2 wrote them. Both are applied again to every frame that is read.
"""
import math
from functools import wraps
from tempfile import TemporaryDirectory

FIELD = 'Relative velocity'
HINT = ' To load it as written, turn off View, Co-rotating view.'


def add(window, data, zones=1):
    """data with the display settings of the project. Called for each decoded zone of each frame."""
    return _corotate(window, _relative(window, data, zones), zones)


def _relative(window, data, zones):
    if not getattr(window, 'su2_relative', False):
        return data
    if data.GetPointData().HasArray(FIELD):
        raise ValueError(f'The solution already has a field named {FIELD}.')
    if not data.GetPointData().HasArray('Grid_Velocity'):
        window.appendConsole(f'No {FIELD}: the solution has no Grid_Velocity.\n')
        return data
    from .rotating_frame import relative
    try:
        return relative(data, configured(window) if zones == 1 else None)[0]
    except ValueError as exc:
        raise ValueError(f'{exc} To load it without this field, turn off View, Relative velocity from grid velocity.') from exc


def _corotate(window, data, zones):
    if not getattr(window, 'su2_corotating', False):
        return data
    from .rotating_frame import CommonFrame
    name, base, moving = getattr(window, 'su2_reading', (None, None, False))
    common = window.__dict__.setdefault('su2_common_frame', CommonFrame())
    names = list(window.su2_blocks)
    series = getattr(window, 'su2_is_series', False)
    if name is None or name == names[0]:
        common.restart()
        if not series:
            common.moved = False
    try:
        if base is not None:
            from .mesh_scale import matching
            base = matching(base, data)
        out = common.view(data, base, moving)
        # A series is judged over several frames, because its first frame may be unmoved.
        if not series and zones == len(names) and name == names[-1] and not common.moved:
            raise ValueError('The mesh has not moved in this solution, so there is no rotation to follow.')
        return out
    except ValueError as exc:
        raise ValueError(f'{exc}{HINT}') from exc


def check_series(context, store):
    """Decode a middle and the last frame too, so an unsuitable series is refused before it is shown."""
    if not getattr(context, 'su2_corotating', False):
        return
    keys = list(store)
    for key in dict.fromkeys((keys[0], keys[len(keys) // 2], keys[-1])):
        store.blocks(key)
    if not context.su2_common_frame.moved:
        raise ValueError(f'The mesh does not move in the checked frames, so there is no rotation to follow.{HINT}')


def follow(results):
    """Tell add() which zone is read, its unmoved mesh and whether its coordinates move."""
    original = results.prepare_region

    @wraps(original)
    def prepare_region(window, path, zone, name, base, moving=False):
        window.su2_reading = name, base, moving
        try:
            return original(window, path, zone, name, base, moving)
        finally:
            del window.su2_reading
    results.prepare_region = prepare_region


def view(window):
    """Plain display settings for a process that reads the same files, or None."""
    relative = bool(getattr(window, 'su2_relative', False))
    corotating = bool(getattr(window, 'su2_corotating', False))
    if not relative and not corotating:
        return None
    single = len(window.su2_geometry[1].zones) == 1
    return dict(relative=relative, corotating=corotating, rate=configured(window) if single else None)


def configured(window):
    """ROTATION_RATE of a single rotating-frame zone, or None when the setup does not state one."""
    document = getattr(window, 'su2_document', None)
    if document is None:
        return None
    case = document.session.case
    if case.get('GRID_MOVEMENT').value != 'ROTATING_FRAME':
        return None
    rate = case.get('ROTATION_RATE').value
    try:
        rate = [float(v) for v in rate]
    except (TypeError, ValueError):
        return None
    return rate if len(rate) == 3 else None


def _frame(window):
    """([(scope, label, origin, unit axis, rpm)], why nothing is offered, whether a zone rotates)."""
    from .quantity_force import refusal
    document = getattr(window, 'su2_document', None)
    if document is None:
        return [], '', False
    case = document.session.case
    if not any(case.get('GRID_MOVEMENT', scope).value == 'ROTATING_FRAME' for scope in case.scopes()):
        return [], 'No zone of this case has a rotating frame. Enter the axis and the speed.', False
    if refusal(case):
        return [], refusal(case), True
    scope = 'master'
    try:
        origin, rate = ([float(v) for v in case.get(key, scope).value] for key in ('MOTION_ORIGIN', 'ROTATION_RATE'))
    except (TypeError, ValueError):
        origin = rate = []
    size = math.hypot(*rate)
    if len(origin) != 3 or len(rate) != 3 or not 0 < size < math.inf:
        return [], 'Enter three values each for MOTION_ORIGIN and ROTATION_RATE, with a rate other than zero.', True
    return [(scope, 'The rotating frame of this case', origin, [v/size for v in rate], size*30/math.pi)], '', True


def zones(window):
    """The rotating frame that the force report can use, for its Rotating zone box."""
    return _frame(window)[0]


def zones_note(window):
    """(why the box offers no zone, whether that needs attention because a zone does rotate)."""
    return _frame(window)[1:]


def _switch(window, setting, enabled):
    """Change a setting and read the held solution again. False when there is nothing to read."""
    import su2_results
    from .desktop_project import replay
    if type(enabled) is not bool:
        raise ValueError('Use true or false.')
    if not su2_results.active(window) or getattr(window, 'su2_solution', None) is None:
        if enabled:
            raise ValueError('Load an SU2 solution first.')
        setattr(window, setting, False)     # a setting that refuses new files can always be turned off
        return False
    before = getattr(window, setting, False)
    if enabled != before:
        setattr(window, setting, enabled)
        try:
            with TemporaryDirectory(prefix='su2flow-frames-') as folder:
                replay(window, window.su2_solution, folder, restore=False)
        except BaseException:
            setattr(window, setting, before)
            raise
    return True


def corotating(window, enabled):
    """Draw the loaded solution on the unmoved mesh, or as written. A refusal keeps the current result."""
    before = getattr(window, 'su2_corotating', False)
    loaded = _switch(window, 'su2_corotating', enabled)
    if loaded and enabled != before:
        window.appendConsole(
            'Co-rotating view: every frame is on the unmoved mesh and vectors follow the mesh axes. '
            'Limiters and turbulent stress components keep the solver axes.\n' if enabled
            else 'Co-rotating view off. The solution is shown as written.\n')
    return dict(enabled=enabled, zones=list(window.su2_blocks) if loaded else [])


def apply(window, enabled):
    """Add or remove the field for the loaded solution. A refusal keeps the current result."""
    before = getattr(window, 'su2_relative', False)
    if not _switch(window, 'su2_relative', enabled):
        return dict(enabled=False, field=None, zones=[])
    if enabled != before:
        window.appendConsole(f'{FIELD} = Velocity - Grid_Velocity, in the units of the file.\n' if enabled
                             else f'{FIELD} removed. The solution is unchanged.\n')
    found = [name for name, block in window.su2_blocks.items()
             if block['internalMesh'].dataSet.GetPointData().HasArray(FIELD)]
    if enabled and not found:
        apply(window, False)
        raise ValueError('No zone has a Grid_Velocity vector. Add GRID_VELOCITY to VOLUME_OUTPUT and run again.')
    return dict(enabled=enabled, field=FIELD if enabled else None, zones=found)


def install(cls):
    from . import desktop_view_switch as switches
    import su2_results
    follow(su2_results)
    init = cls.__init__
    reset = cls._resetForReload

    @wraps(reset)
    def clear(window, *args, **kwargs):
        for name in ('su2_corotating', 'su2_common_frame'):
            window.__dict__.pop(name, None)
        return reset(window, *args, **kwargs)

    def setup(window):
        init(window)
        menu = window._ui.menuView

        def entry(text, tip, setting, change, title):
            action = menu.addAction(text)
            action.setCheckable(True)
            action.setToolTip(tip)

            def refresh():
                on = bool(getattr(window, setting, False))
                action.setEnabled(on or su2_results.active(window) and getattr(window, 'su2_solution', None) is not None)
                action.setChecked(on)

            def choose(checked):
                switches.choose(window, change, checked, title, refresh)
            action.triggered.connect(choose)
            menu.aboutToShow.connect(refresh)
        entry('Relative velocity from grid velocity',
              'Adds Velocity minus Grid_Velocity. The solver files are not changed.',
              'su2_relative', switches.apply, 'Relative velocity')
        entry('Co-rotating view',
              'Shows a rigidly moving mesh at rest and turns vectors with it. The solver files are not changed.',
              'su2_corotating', switches.corotating, 'Co-rotating view')
    cls.__init__ = setup
    cls._resetForReload = clear
