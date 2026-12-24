"""Oil-flow lines on SU2 walls, along the skin friction the solution holds.

SU2 8.6.0 writes the vector Skin_Friction_Coefficient (VOLUME_OUTPUT group
PRIMITIVE). It is the tangential stress times one constant, so the lines follow
the wall shear stress. No stress value is shown.
"""
from functools import wraps

FIELD = 'Skin_Friction_Coefficient'
VISCOUS = ('RANS', 'NAVIER_STOKES', 'INC_RANS', 'INC_NAVIER_STOKES', 'NEMO_NAVIER_STOKES')
WALLS = ('MARKER_HEATFLUX', 'MARKER_ISOTHERMAL', 'MARKER_HEATTRANSFER', 'MARKER_SMOLUCHOWSKI_MAXWELL')


def viscous_walls(case, scope='master'):
    """The walls SU2 writes skin friction on: CConfig::GetViscous_Wall of 8.6.0."""
    found = {row.marker for key in WALLS for row in case.get(key, scope).value or ()}
    return found | set(_names(case.get('MARKER_CHT_INTERFACE', scope).value))


def _names(value):
    for item in value or ():
        if isinstance(item, str):
            yield item
        else:
            yield from _names(item)


def zone_walls(window):
    """(walls, reasons) by region name: the viscous walls of each zone, or why it has none."""
    from .boundary_form import scope_for
    zones = window.su2_geometry[1].zones
    session = getattr(getattr(window, 'su2_document', None), 'session', None)
    ids = [getattr(zone, 'zone_id', 0) for zone in zones]
    walls, reasons = {}, {}
    for number, zone in zip(ids, zones):
        region = f'zone{number}' if len(zones) > 1 else ''
        walls[region] = set()
        if zone.ndime != 3:
            reasons[region] = 'Oil flow needs a 3D case. The walls of a 2D SU2 mesh are lines.'
            continue
        if session is None:
            reasons[region] = 'Load the matching SU2 configuration to identify viscous walls.'
            continue
        case = session.case
        try:
            scope = scope_for(case, ids, region)
        except ValueError as exc:
            reasons[region] = str(exc)
            continue
        if case.get('SOLVER', scope).value not in VISCOUS or case.get('MATH_PROBLEM', scope).value != 'DIRECT':
            reasons[region] = 'Oil flow needs a direct viscous flow case. This solver writes no skin friction.'
            continue
        walls[region] = viscous_walls(case, scope) & {marker.name for marker in zone.markers}
        if not walls[region]:
            reasons[region] = 'No viscous wall of the configuration is in this mesh.'
    return walls, reasons


def refusal(window, region=None):
    """Why this SU2 case, or one zone of it, has no oil flow, or ''. One usable zone is enough for the case."""
    walls, reasons = zone_walls(window)
    if region is not None and len(walls) > 1:
        return f'{region} · {reasons[region]}' if region in reasons else ''
    if any(walls.values()):
        return ''
    if len(set(reasons.values())) == 1:
        return next(iter(reasons.values()))
    return ' '.join(f'{name} · {why}' for name, why in reasons.items())


def _region(window, bcid):
    """The zone of a marker. The blocks of a single zone have no zone level above them."""
    from su2flow_ui.coredb.boundary_db import BoundaryDB
    return BoundaryDB.getBoundaryRegion(bcid) if len(window.su2_geometry[1].zones) > 1 else ''


def wall_items(window):
    """The selector entries of the viscous walls."""
    from su2flow_ui.coredb.boundary_db import BoundaryDB
    walls, _ = zone_walls(window)
    if not any(walls.values()):
        return []
    return [item for item in BoundaryDB.getBoundarySelectorItems()
            if BoundaryDB.getBoundaryName(item.data) in walls.get(_region(window, item.data), ())]


def wall_surface(block, patch, region=''):
    """A copy of the wall with one 3-component FIELD, or ValueError with the reason."""
    import numpy as np
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    from su2flow_ui.volume_ops import flow_ops
    found = flow_ops.findPatchSurface(block, patch, region)
    if found is None or not found.GetNumberOfPoints():
        raise ValueError(f'The boundary {patch} is not in the loaded solution.')
    data = found.GetPointData()
    parts = [data.GetArray(FIELD)]
    if parts[0] is None:
        parts = [data.GetArray(f'{FIELD}_{axis}') for axis in 'xyz']
    if any(part is None for part in parts):
        raise ValueError(f'The solution has no {FIELD}. Request PRIMITIVE in VOLUME_OUTPUT and run SU2 again.')
    values = np.column_stack([vtk_to_numpy(part) for part in parts]).astype(float)
    if values.shape[1] != 3 or not np.isfinite(values).all():
        raise ValueError(f'{FIELD} on {patch} is not a finite 3D vector.')
    if not values.any():
        raise ValueError(f'{FIELD} is zero everywhere on {patch}. SU2 writes it on viscous walls only.')
    surface = found.NewInstance()
    surface.CopyStructure(found)
    array = numpy_to_vtk(values, deep=True)
    array.SetName(FIELD)
    surface.GetPointData().AddArray(array)
    return surface


def trace(block, patch, region, seeds, max_steps):
    from su2flow_ui.base.render.sources import OIL_FLOW_AUTO_LENGTH, SeedConfig, SeedType, TracerConfig, makeSeedPoints
    from su2flow_ui.volume_ops import flow_ops
    from vtkmodules.vtkCommonDataModel import vtkPolyData
    surface = wall_surface(block, patch, region)
    points = makeSeedPoints(SeedConfig(seedType=SeedType.POLYDATA, polyData=surface, maxPolyDataPoints=int(seeds)))
    tracer = flow_ops.buildOilFlowTracer(surface, points, TracerConfig(
        maxSteps=int(max_steps), maxLength=float(OIL_FLOW_AUTO_LENGTH), terminalSpeed=1e-12), shearArray=FIELD)
    tracer.Update()
    lines = vtkPolyData()
    lines.DeepCopy(tracer.GetOutput())
    if not lines.GetNumberOfLines():
        raise ValueError(f'No oil-flow line could be traced on {patch}.')
    return lines


def install():
    from su2flow_ui.commands.results_graphics import custom
    from su2flow_ui.view.results.graphics import graphic_view, oil_flow_dialog as dialogs
    from . import desktop_volume
    from .held_volume import on_worker
    build = dialogs.buildOilFlow
    if getattr(build, 'su2_skin_friction', False):
        return
    items, refused = custom.oil_flow_wall_items, custom.oil_flow_refusal
    Provider = next(c for c in vars(graphic_view).values() if isinstance(c, type) and '_wallPatches' in vars(c))
    patches = Provider._wallPatches

    @wraps(build)
    async def build_lines(graphic, patchBcid, seeds, maxSteps):
        window = desktop_volume._active()
        if window is None:
            return await build(graphic, patchBcid, seeds, maxSteps)
        from su2flow_ui.coredb.boundary_db import BoundaryDB
        why = why_not(patchBcid)
        if why:
            raise dialogs.OilFlowError(why)
        try:
            return await on_worker(trace, await desktop_volume._raw_ahead(window, graphic.time),
                                   BoundaryDB.getBoundaryName(patchBcid), _region(window, patchBcid),
                                   seeds, maxSteps)
        except ValueError as exc:
            raise dialogs.OilFlowError(str(exc)) from exc
    build_lines.su2_skin_friction = True

    @wraps(items)
    def walls():
        window = desktop_volume._active()
        return items() if window is None else wall_items(window)

    @wraps(refused)
    def why_not(patch=None):
        window = desktop_volume._active()
        if window is None:
            return refused(patch)
        why = refusal(window)
        if not why and patch is not None and str(patch) not in {str(i.data) for i in wall_items(window)}:
            try:
                why = refusal(window, _region(window, patch))
            except (LookupError, ValueError):       # an unknown marker
                why = ''
            why = why or 'Choose a viscous wall of the SU2 configuration.'
        return why

    def wall_ids():
        window = desktop_volume._active()
        return patches() if window is None else [item.data for item in wall_items(window)]

    dialogs.buildOilFlow = build_lines
    custom.oil_flow_wall_items, custom.oil_flow_refusal = walls, why_not
    Provider._wallPatches = staticmethod(wall_ids)
