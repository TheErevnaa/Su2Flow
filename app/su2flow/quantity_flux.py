"""Signed SU2 8.6.0 boundary-vertex fluxes on mesh-aligned Results snapshots."""
from dataclasses import dataclass
from urllib.parse import unquote
import math

import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkIdList

from core.su2_quality import FACES
from . import quantity_times, run_units


@dataclass
class MarkerGeometry:
    vertex_ids: np.ndarray
    vertex_area: np.ndarray
    vertex_normal: np.ndarray
    vertex_mass: np.ndarray | None
    vertex_volume: np.ndarray | None
    basis: str


def field_choices(dataset):
    return [('auto', 'automatic (mass or volume by flow type)'), ('mass', 'mass (signed mass flow)'),
            ('volume', 'volume (signed volume flow)')]


def _zone(window, region):
    zones = window.su2_geometry[1].zones
    if len(zones) == 1:
        return zones[0]
    for zone in zones:
        if f'zone{zone.zone_id}' == region:
            return zone
    raise ValueError(f'No matching zone for {region}.')


def _owner(grid, ids):
    """Find a unique volume owner, checking actual local faces, not just node membership."""
    target = set(ids)
    links, nodes = vtkIdList(), vtkIdList()
    grid.GetPointCells(ids[0], links)
    owners = []
    for i in range(links.GetNumberOfIds()):
        cell = links.GetId(i)
        grid.GetCellPoints(cell, nodes)
        faces = FACES.get(grid.GetCellType(cell), ())
        if any({nodes.GetId(j) for j in face} == target for face in faces):
            owners.append([nodes.GetId(j) for j in range(nodes.GetNumberOfIds())])
    if len(owners) != 1:
        raise ValueError('A boundary face must have exactly one volume owner.')
    return owners[0]


def _normals(grid, zone, marker, axis):
    """Accumulate SU2 dual contributions before taking vertex magnitudes.

    See CPhysicalGeometry::SetBoundControlVolume and CFlowOutput::SetCustomOutputs.
    Orient each facet into its owner, independent of original marker winding.
    """
    if zone.ndime not in (2, 3) or not marker.cells:
        raise ValueError('Select a non-empty linear boundary.')
    xyz = vtk_to_numpy(grid.GetPoints().GetData()).astype(float, copy=False)
    if len(xyz) != len(zone.points):
        raise ValueError('The selected grid and mesh have different point counts.')
    if axis and (zone.ndime != 2 or np.any(xyz[:, 1] < 0) or np.any(xyz[:, 2] != 0)):
        raise ValueError('Axisymmetric results require nonnegative radius in the x-y plane.')
    allowed = {3: 2} if zone.ndime == 2 else {5: 3, 9: 4}
    ids = np.asarray(sorted({i for cell in marker.cells for i in cell[1:]}), dtype=np.int64)
    index = {n: j for j, n in enumerate(ids)}
    vectors = np.zeros((len(ids), 3))
    neighbors = {}
    seen = set()
    for kind, *nodes in marker.cells:
        face = tuple(sorted(nodes))
        if (len(nodes) != allowed.get(kind) or len(set(nodes)) != len(nodes) or
                min(nodes) < 0 or max(nodes) >= len(xyz) or face in seen):
            raise ValueError('Invalid or repeated boundary facet.')
        seen.add(face)
        owner = _owner(grid, nodes)
        p = xyz[nodes]
        centre = p.mean(axis=0)
        if kind == 3:
            dx, dy, dz = (p[1] - p[0]) / 2
            if dz:
                raise ValueError('A 2D boundary must lie in the x-y plane.')
            parts = np.array([[-dy, dx, 0.], [-dy, dx, 0.]])
            if axis:
                for a, b in (nodes, nodes[::-1]):
                    neighbors.setdefault(a, set()).add(xyz[b, 1])
        else:
            # Half-edge midpoints and face centre define the dual patch of each vertex.
            half = (np.roll(p, -1, axis=0) - np.roll(p, 1, axis=0)) / 2
            parts = np.cross(half, centre - p) / 2
        signs = parts @ (xyz[owner].mean(axis=0) - centre)
        if np.all(signs < 0):
            parts *= -1
        elif not np.all(signs > 0):
            raise ValueError('Degenerate or ambiguously oriented boundary facet.')
        vectors[[index[i] for i in nodes]] += parts
    area = np.linalg.norm(vectors, axis=1)
    if not np.isfinite(area).all() or np.any(area <= 0):
        raise ValueError('Invalid or cancelling boundary vertex normals.')
    unit = vectors / area[:, None]
    if axis:
        # CFlowOutput::GetAxiFactor uses half the adjacent marker radius on the axis.
        for j, node in enumerate(ids):
            radius = xyz[node, 1]
            if radius > 1e-16:
                area[j] *= 2 * np.pi * radius
            else:
                if len(neighbors[node]) != 1:
                    raise ValueError('Ambiguous neighbor radius on the symmetry axis.')
                area[j] *= np.pi * next(iter(neighbors[node]))
    return ids, area, unit


def _values(grid, key, ids, components):
    array = grid.GetPointData().GetArray(key)
    if (array is None or array.GetNumberOfComponents() not in components
            or array.GetNumberOfTuples() != grid.GetNumberOfPoints()):
        return None
    values = vtk_to_numpy(array)[ids].astype(float, copy=False)
    return values if np.isfinite(values).all() else None


def geometry(window, region, blocks, marker):
    zone = _zone(window, region)
    patch = next((item for item in zone.markers if item.name == marker), None)
    if patch is None:
        raise ValueError(f'Unknown boundary {marker} in {region}.')
    grid = blocks[region]['internalMesh'].dataSet
    axis = run_units.axisymmetric(window, region)
    ids, area, normal = _normals(grid, zone, patch, axis)
    dim = zone.ndime
    density = _values(grid, 'Density', ids, (1,))
    if density is not None and np.any(density <= 0):
        density = None

    def projected(name):
        values = _values(grid, name, ids, (dim, 3))
        if values is None:
            return None
        return np.einsum('ij,ij->i', values[:, :dim], normal[:, :dim]) * area

    mass = projected('Momentum')
    volume = projected('Velocity')
    if density is not None:
        if mass is None and volume is not None:
            mass = volume * density
        if volume is None and mass is not None:
            volume = mass / density
    basis = 'axisymmetric' if axis else 'per unit depth' if dim == 2 else '3D'
    return MarkerGeometry(ids, area, normal, mass, volume, basis)


def _kind(window, options, region, why=None):
    """'mass' or 'volume'. ``why``: a list that takes the reason of the automatic choice."""
    field = str(options.get('field') or 'auto').strip()
    if field in ('mass', 'massFlowRate'):
        return 'mass'
    if field in ('volume', 'volumeFlowRate'):
        return 'volume'
    if field not in ('auto', 'phi', 'automatic'):  # the last two are what older projects saved
        raise ValueError('Choose mass or volume flow from the point solution.')
    session = getattr(getattr(window, 'su2_document', None), 'session', None)
    solver, density = '', 'CONSTANT'
    try:
        ran = run_units.run_of(window, region).case
        solver = str(ran.value('SOLVER'))
        if solver.startswith('INC_'):
            density = str(ran.value('INC_DENSITY_MODEL'))
    except run_units.Unknown:
        pass    # An imported result. The open project says which flow SU2 solves.
    if not solver and session:
        case = session.case
        scope = 'master'
        if len(window.su2_geometry[1].zones) > 1:
            zone = _zone(window, region)
            scope = f'zone:{zone.zone_id}'
        if scope in case.scopes() and case.is_set('SOLVER', scope):
            solver = str(case.get('SOLVER', scope).value)
            if solver.startswith('INC_'):
                density = str(case.get('INC_DENSITY_MODEL', scope).value or 'CONSTANT')
    why = [] if why is None else why
    if solver.startswith('INC_'):
        if density != 'CONSTANT':
            why.append('Automatic took mass flow: the density changes with temperature or mixture.')
            return 'mass'
        why.append('Automatic took volume flow: the density is constant.')
        return 'volume'
    if solver in ('EULER', 'NAVIER_STOKES', 'RANS', 'NEMO_EULER', 'NEMO_NAVIER_STOKES'):
        why.append('Automatic took mass flow: the flow is compressible.')
        return 'mass'
    raise ValueError('Choose mass or volume flow explicitly for this case settings.')


def _markers(zone, options, qc):
    available = [m.name for m in zone.markers if m.cells]
    selected = []
    for token in qc.words(options.get('patches')):
        name = token if token in available else unquote(token.removeprefix('boundary:'), errors='strict')
        if name not in available:
            raise ValueError(f'No non-empty boundary named {name} in the selected zone.')
        if name in selected:
            raise ValueError('Choose distinct boundaries for the flux report.')
        selected.append(name)
    pattern = str(options.get('filter') or '').strip().casefold()
    result = [name for name in (selected or available) if pattern in name.casefold()]
    if not result:
        raise ValueError('No boundaries match the selected filter.')
    return result


def _compute(window, options, over_time, qc):
    if str(options.get('displayUnit') or '').strip():
        raise ValueError('Clear the display unit. Flow units depend on the loaded solution.')
    region = quantity_times.region(window, options)
    why = []
    kind = _kind(window, options, region, why)
    markers = _markers(_zone(window, region), options, qc)
    include_net = qc.flag(options.get('includeNet'), True)
    labels = markers + (['Net'] if include_net else [])
    selected = quantity_times.frames(window, options, overTime=over_time)
    series = []
    for stamp, blocks in selected:
        time = None if stamp is None else float(stamp)
        values = []
        for marker in markers:
            frame = f'{region}/{marker}' + ('' if stamp is None else f' at {stamp} s')
            try:
                with np.errstate(over='raise', invalid='raise', divide='raise'):
                    geo = geometry(window, region, blocks, marker)
                weights = geo.vertex_mass if kind == 'mass' else geo.vertex_volume
                if weights is None or not np.isfinite(weights).all():
                    required = 'Momentum or Velocity and Density' if kind == 'mass' else 'Velocity or Momentum and Density'
                    raise ValueError(f'{kind.capitalize()} flow requires finite {required} at the boundary.')
                values.append(math.fsum(weights))
            except (KeyError, IndexError, ValueError, FloatingPointError, OverflowError) as exc:
                raise ValueError(f'{frame} · {exc}') from exc
        if include_net:
            values.append(math.fsum(values))
        if stamp is not None:
            series.append([time, *values])
    title = f'{kind.capitalize()} flow'
    notes = [*why, f'{region} · Values as the solver stores them, {geo.basis}. Positive flux enters the zone.',
             'Boundary vertex normals use the selected mesh coordinates and the loaded flow velocity.',
             *run_units.axis_note(window, region, _zone(window, region).ndime)]
    if getattr(window.su2_solution, 'moving', False):
        notes.append('Absolute flow at each frame. Grid velocity is not subtracted.')
    rows = [[label, value] for label, value in zip(labels, values)]
    result = qc.QuantityResult('flux', ['Boundary', title], ['', ''], rows, time=time,
                               summary=f'{title} · {region} · {geo.basis}', notes=notes)
    if include_net:
        result.lastValue = f'net {kind} flow {qc.fmt(values[-1])}'
    elif len(markers) == 1:
        result.lastValue = f'{markers[0]} · {title} = {qc.fmt(values[0])}'
    else:
        result.lastValue = f'{len(markers)} boundaries · {title}'
    from . import quantity_flow_units
    unit=quantity_flow_units.unit(window,kind)
    if unit:
        result.units[1]=unit
        prefix=f'net {kind} flow' if include_net else (f'{markers[0]} · {title} =' if len(markers)==1 else 'patches')
        quantity_flow_units.annotate(qc,result,prefix)
    else:
        unit=quantity_flow_units.from_run(qc,window,result,kind,region)
    result.computedOverTime = len(series) > 1
    if series and (over_time or result.computedOverTime):
        result.seriesHeaders = ['Time', *labels]
        result.seriesUnits = ['s'] + [unit]*len(labels)
        from .quantity_field_units import scaled
        result.series = scaled(result, series, uniform=True)
    return result


def compute(window, options, *, overTime=False):
    from su2flow_ui.services.results_api import _quantity as qc
    try:
        if not isinstance(options, dict) or type(overTime) is not bool:
            raise ValueError('Supply flux options and a boolean over-time setting.')
        return _compute(window, options, overTime, qc)
    except (ValueError, OverflowError) as exc:
        raise qc.QuantityRefusal(str(exc)) from exc
