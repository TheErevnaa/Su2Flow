"""Give the FoamFlow 1.1.7 Plots page the loaded SU2 grid and SU2 first settings.

1.1.7 asks ``plots_page._plotVolume`` for a held volume. It also accepts a plain
grid, which volume_ops holds in this process for one request.
"""
from functools import wraps

from su2flow_ui.app import app
import su2_results

FIRST_FIELDS = ('Pressure', 'mag(Velocity)', 'Temperature', 'Density')
# Viscous walls first. MARKER_EULER is SU2's slip wall.
WALLS = ('MARKER_HEATFLUX', 'MARKER_ISOTHERMAL', 'MARKER_HEATTRANSFER',
         'MARKER_SMOLUCHOWSKI_MAXWELL', 'MARKER_EULER')


def _case():
    document = getattr(app.window, 'su2_document', None)
    return getattr(getattr(document, 'session', None), 'case', None)


def su2_open():
    return _case() is not None or su2_results.active(app.window)


def length_unit():
    """m, ft or in: the unit of the lengths in the window."""
    from .length_labels import unit
    return unit(app.window)


def screen_field(editor):
    """The plotted quantity that matches the colours of the current SU2 graphic."""
    from su2flow_ui.base.constants import FieldType, VectorComponent
    from .surface_fields import PointField
    page = editor._workspace
    if page is None:
        return ''
    try:
        uids = page._viewport.activeGraphicUids()
        graphic = page._resolveGraphic(uids[-1]) if uids else None
        field = getattr(graphic, 'field', None)
    except (AttributeError, RuntimeError, LookupError):
        return ''
    if isinstance(field, PointField):
        name = field.name
    else:
        from su2flow_ui.case_io.solver_field import getSolverFieldName
        try:
            name = getSolverFieldName(field)
        except (AttributeError, KeyError, ValueError, TypeError):
            return ''
        # These display aliases carry the same recorded SU2 arrays.
        name = {'p': 'Pressure', 'U': 'Velocity', 'T': 'Temperature', 'rho': 'Density'}.get(name, name)
    if getattr(field, 'type', None) != FieldType.VECTOR:
        return name
    part = {VectorComponent.X: 'x', VectorComponent.Y: 'y', VectorComponent.Z: 'z'}.get(
        getattr(graphic, 'fieldComponent', None))
    return f'{name}_{part}' if part else f'mag({name})'


def choose(keys, shown=''):
    if shown in keys:
        return shown
    return next((k for k in FIRST_FIELDS if k in keys), keys[0] if keys else '')


def configured_walls(case, markers):
    """Walls assigned in the configuration, in key order. Names never imply a role."""
    found = []
    for scope in case.scopes():
        for key in WALLS:
            for row in case.get(key, scope).value or ():
                name = getattr(row, 'marker', row)
                if name in markers and name not in found:
                    found.append(name)
    return found


def install(pp):
    from su2flow_ui.base.plot import plot_labels
    from su2flow_ui.view.results.plots import plot_editor_layout as layout
    from .desktop_spatial import grid, ready

    read = pp._plotVolume
    if getattr(read, 'su2_volume', False):
        return
    first, shown, walls = layout.firstField, layout.fieldOnScreen, layout.wallNames
    residual, title = plot_labels.isResidual, plot_labels.xTitle

    @wraps(read)
    async def volume(time=None, region=''):
        if ready(app.window):
            return grid(app.window, time, region)
        return await read(time, region)

    @wraps(shown)
    def on_screen(editor):
        return screen_field(editor) if ready(app.window) else shown(editor)

    @wraps(first)
    def first_field(editor):
        if not ready(app.window):
            return first(editor)
        return choose([k for k, _ in editor._series._options], on_screen(editor))

    @wraps(walls)
    def wall_names():
        if not su2_open():
            return walls()
        case = _case()
        if case is None or not ready(app.window):
            return []
        block = app.window.su2_blocks.get(su2_results.region(app.window))
        return configured_walls(case, list(block['boundary'])) if block is not None else []

    @wraps(residual)
    def is_residual(column):
        # SU2 rms and max columns are log10 already.
        return False if su2_open() else residual(column)

    @wraps(title)
    def axis_title(name):
        text = title(name)
        return f'{text[:-4]} [{length_unit()}]' if text.endswith(' [m]') else text

    volume.su2_volume = True
    pp._plotVolume = volume
    layout.fieldOnScreen = on_screen
    layout.firstField = first_field
    layout.wallNames = wall_names
    plot_labels.isResidual = is_residual
    plot_labels.xTitle = axis_title
