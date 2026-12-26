"""Whole-region and saved-selection SU2 volume reports on imported VTK snapshots, without solver calls."""
import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy, numpy_to_vtk
from vtkmodules.vtkFiltersCore import vtkCellCenters, vtkPointDataToCellData

from . import cell_sizes, pressure_level, quality_fields, quantity_point as fields, quantity_times, run_units


def field_choices(dataset):
    return (fields.field_choices(dataset) +
            [(token, label + ' (cell)') for token, label in fields.field_choices(dataset, cell=True)])


def _part(values, component):
    if component == 'MAGNITUDE':
        return np.linalg.norm(values, axis=1)
    return values if component is None else values[:, component]


def _sample(grid, token):
    cell = isinstance(token, str) and token.startswith(('SU2Cell:', 'su2:cell:'))
    array, component, label = fields.resolve_field(grid, token, cell=cell)
    values = vtk_to_numpy(array).astype(float, copy=False)
    if not np.isfinite(values).all() and not pressure_level.blank(array.GetName()):
        raise ValueError(f'{label} contains non-finite values.')
    if not cell:
        # Copy only the selected array into a private structure. This avoids
        # point/cell name collisions and integer truncation in VTK averaging.
        scratch = grid.NewInstance()
        scratch.CopyStructure(grid)
        source = numpy_to_vtk(np.ascontiguousarray(values), deep=True)
        source.SetName('selected')
        scratch.GetPointData().AddArray(source)
        average = vtkPointDataToCellData()
        average.SetInputData(scratch)
        average.Update()
        values = vtk_to_numpy(average.GetOutput().GetCellData().GetArray('selected'))
    return _part(values, component), label, cell


def straight_prism_volumes(points):
    """Positive volumes of six-node prisms in SU2 order, including signed cuts."""
    deltas = points[:,3:] - points[:,:3]
    if not np.allclose(deltas, deltas[:,:1], rtol=1e-10, atol=0):
        raise ValueError('Check for twisted or inverted prisms. Only straight prisms are supported.')
    # A large lateral extrusion can hide a folded face in the relative
    # tolerance above. Check each corresponding triangle edge on its own scale.
    bottom, top = points[:,:3], points[:,3:]
    base_edges = np.roll(bottom, -1, axis=1) - bottom
    top_edges = np.roll(top, -1, axis=1) - top
    scales = np.max(np.abs(base_edges), axis=2)
    if np.any(np.max(np.abs(top_edges - base_edges), axis=2) > 1.e-10 * scales):
        raise ValueError('Check for twisted or inverted prisms. The end faces must be translations.')
    # The Jacobian is affine over each triangle and quadratic in height.
    # Nonnegative Bernstein coefficients at every corner certify the full span.
    # Reject ambiguous near-singular cases instead of integrating a signed fold.
    lower_a, lower_b = base_edges[:,0], -base_edges[:,2]
    upper_a, upper_b = top_edges[:,0], -top_edges[:,2]
    middle = (np.cross(lower_a, upper_b) + np.cross(upper_a, lower_b)) * .5
    for normal in (np.cross(lower_a, lower_b), middle, np.cross(upper_a, upper_b)):
        jac = np.einsum('ij,ikj->ik', normal, deltas)
        if not np.isfinite(jac).all() or np.any(jac <= 0):
            raise ValueError('Check for inverted or degenerate prisms.')
    physical = np.einsum('ij,ij->i', np.cross(lower_a, lower_b), deltas[:,0]) / 2
    if not np.isfinite(physical).all() or np.any(physical <= 0):
        raise ValueError('Check for inverted or degenerate prisms.')
    return physical


def _verify_native_prisms(window, grid):
    """Require a matching steady direct run and independent VTU connectivity."""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from core.mesh_tools import load, grid as original_grid
    from .quantity_flow_units import matched_case
    from .volume_layout import vtk_grouped
    from .volume_solution import dataset

    solution = getattr(window, 'su2_solution', None)
    if (not isinstance(solution, tuple) or len(solution) != 2 or solution[0] != '.vtu'
            or len(window.su2_blocks) != 1
            or matched_case(window, dimensional=False) is None):
        raise ValueError('Inverted prism or unverified order. Load the matching steady direct VTU.')
    # Rebuild from the checked bytes, independently of mutable viewport objects.
    try:
        with TemporaryDirectory() as folder:
            mesh = Path(folder) / 'source.su2'
            mesh.write_bytes(window.su2_raw_mesh)
            reference = original_grid(load(mesh)[0])
            _check_frame(grid, reference, False, 'Volume', None)
            coords = vtk_to_numpy(reference.GetPoints().GetData())
            if not np.array_equal(coords, vtk_to_numpy(grid.GetPoints().GetData())):
                raise ValueError('Prism coordinates differ from the saved run.')
            path = Path(folder) / 'solution.vtu'
            path.write_bytes(solution[1])
            source = dataset(path)
            if (not source.IsA('vtkUnstructuredGrid') or source.GetNumberOfPoints() != len(coords)
                    or source.GetNumberOfCells() != grid.GetNumberOfCells()):
                raise ValueError('Expected a matching steady volume.')
            points = vtk_to_numpy(source.GetPoints().GetData())
            if not vtk_grouped(path, source, reference, coords, points):
                raise ValueError('Prism connectivity differs from the saved volume.')
    except (OSError, RuntimeError) as exc:
        raise ValueError('Unable to verify prism order against the saved volume.') from exc


def _native_rows(points):
    from .cell_orientation import TESTS
    positive = np.ones(len(points), dtype=bool)
    for i, j, k, m in TESTS[13][1]:
        origin = points[:, i]
        cross = np.cross(points[:, j] - origin, points[:, k] - origin)
        sign = np.einsum('ij,ij->i', cross, points[:, m] - origin)
        positive &= np.isfinite(sign) & (sign > 0)
    return positive


def _prism_sizes(grid, measure, native_window=None):
    """Verify straight SU2/CGNS prisms without relying on VTK's wedge sign.

    VTK 9.5 and 9.7 give opposite signs for the same connectivity. Use
    SU2 node order to check orientation and compare VTK's magnitude.
    """
    from .vtk_compat import cell_types
    prisms = np.flatnonzero(vtk_to_numpy(cell_types(grid)) == 13)
    if not len(prisms):
        return measure
    cells = grid.GetCells()
    offsets = vtk_to_numpy(cells.GetOffsetsArray())
    connectivity = vtk_to_numpy(cells.GetConnectivityArray())
    if np.any(offsets[prisms+1] - offsets[prisms] != 6):
        raise ValueError('Expected six nodes per prism.')
    xyz = vtk_to_numpy(grid.GetPoints().GetData())
    verified = False
    result = measure.copy()
    for start in range(0, len(prisms), 32768):
        ids = prisms[start:start+32768]
        points = xyz[connectivity[offsets[ids,None] + np.arange(6)]].astype(float)
        if native_window is not None:
            native = _native_rows(points)
            if native.any():
                from .volume_layout import FLIPS
                if not verified:
                    _verify_native_prisms(native_window, grid)
                    verified = True
                points[native] = points[native][:, FLIPS[13]]
        physical = straight_prism_volumes(points)
        if not np.allclose(physical, np.abs(measure[ids]), rtol=1e-10, atol=0):
            raise ValueError('Check for inverted prisms or inconsistent prism volumes.')
        result[ids] = physical
    return result


def _geometry(grid, axis, native_window=None, left=None):
    """The measure of each cell. ``left``: a list that takes the cells without a positive one, when they
    are few (quality_fields.SHARE); without it, or when they are many, one such cell refuses."""
    n = grid.GetNumberOfCells()
    if not n:
        raise ValueError('The selected zone has no cells.')
    ghost = grid.GetCellData().GetArray('vtkGhostType')
    if ghost is not None and vtk_to_numpy(ghost).any():
        raise ValueError('Merge duplicate or hidden cells before reporting.')
    dim = grid.GetCell(0).GetCellDimension()
    if dim not in (2, 3) or (axis and dim != 2):
        raise ValueError('Select a 2D or 3D internal mesh consistent with the case.')
    if axis:
        # For a polygon revolved around x, integrate 2πy dA using its exact first moment.
        measure = np.empty(n)
        for i in range(n):
            cell = grid.GetCell(i)
            if cell.GetCellType() not in (5, 9):
                raise ValueError('Axisymmetric reports require triangles or quadrilaterals.')
            xyz = vtk_to_numpy(cell.GetPoints().GetData()).astype(float)
            x, y, z = xyz.T
            if np.any(y < 0) or np.any(z != 0):
                raise ValueError('Use axisymmetric coordinates in the x-y plane with nonnegative radius.')
            x = x - x[0]
            xn, yn = np.roll(x, -1), np.roll(y, -1)
            measure[i] = np.pi / 3 * abs((x * yn - xn * y) @ (y + yn))
    else:
        measure = cell_sizes.sizes(grid, dim)
    if dim == 3:
        measure = _prism_sizes(grid, measure, native_window)
    good = np.isfinite(measure) & (measure > 0)
    if not good.all():
        bad = np.flatnonzero(~good)
        lost = np.abs(measure[bad][np.isfinite(measure[bad])]).sum()
        if (left is None or len(bad) > quality_fields.SHARE * n
                or lost > quality_fields.SHARE * measure[good].sum()):
            raise ValueError('Check for degenerate, inverted or mixed-dimensional cells.')
        left.extend(bad.tolist())
    return measure, ('axisymmetric volume' if axis else 'area' if dim == 2 else 'volume')


_EXTRA_TYPES = {
    'stdDev': 'Standard deviation', 'sumMag': 'Sum of magnitudes',
    'cov': 'Coefficient of variation', 'uniformityIndex': 'Uniformity index',
    'weightedAverage': 'Density-weighted average', 'weightedVolumeAverage': 'Density-weighted volume average',
    'weightedSum': 'Density-weighted sum', 'weightedVolumeIntegral': 'Density-weighted volume integral',
    'minimumLocation': 'Minimum', 'maximumLocation': 'Maximum',
}


EXTREMES = ('minimum', 'maximum', 'minimumLocation', 'maximumLocation', 'minimumMagnitude', 'maximumMagnitude')
POINT_EXTREMES = 'Extremes are the values that the solver wrote at the points of the reported cells.'


def _points_of(grid, ids):
    """Sorted point indices of the cells ``ids``, or of all cells. A point of no cell is left out."""
    if grid.IsA('vtkUnstructuredGrid'):
        cells = grid.GetCells()
        points = vtk_to_numpy(cells.GetConnectivityArray())
        if ids is not None:
            used = np.zeros(grid.GetNumberOfCells(), dtype=bool)
            used[ids] = True
            points = points[np.repeat(used, np.diff(vtk_to_numpy(cells.GetOffsetsArray())))]
        return np.unique(points)
    from vtkmodules.vtkCommonCore import vtkIdList
    row, found = vtkIdList(), set()
    for i in range(grid.GetNumberOfCells()) if ids is None else ids:
        grid.GetCellPoints(int(i), row)
        found.update(row.GetId(k) for k in range(row.GetNumberOfIds()))
    return np.array(sorted(found), dtype=int)


def _value(grid, op, token, sample, measure, ids=None):
    """(value, location) of a report. Extremes of a point field are point values of SU2 with the point as
    their location. Everything else reduces the cell values in ``sample``, see _sample."""
    values, _, cell = sample
    if cell or op not in EXTREMES:
        return _reduce(grid, op, values, measure, ids)
    array, component, _ = fields.resolve_field(grid, token)
    points = _points_of(grid, ids)
    values = _part(vtk_to_numpy(array).astype(float, copy=False), component)[points]
    if len(points):
        points, values = points[~np.isnan(values)], values[~np.isnan(values)]
        if not len(points):
            raise ValueError(pressure_level.NOT_HERE)
    if not len(points):
        return None, [None] * 4 if op.endswith('Location') else []
    data = np.abs(values) if op.endswith('Magnitude') else values
    i = int(np.argmin(data) if op.startswith('minimum') else np.argmax(data))
    point = int(points[i])
    return float(data[i]), [*grid.GetPoint(point), point] if op.endswith('Location') else []


def _reduce(grid, op, values, measure, ids=None):
    filled = ~np.isnan(values)      # only the pressure level has empty values, see _sample
    if not filled.all():
        ids = np.flatnonzero(filled) if ids is None else ids[filled[ids]]
        if not len(ids):
            raise ValueError(pressure_level.NOT_HERE)
    if ids is not None:
        values = values[ids]
        measure = measure[ids]
    if not len(values) and not op.startswith('weighted'):
        value = 0.0 if op in ('sum', 'sumMag', 'volumeIntegral') else None
        return value, [None] * 4 if op.endswith('Location') else []

    if op in EXTREMES:
        data = np.abs(values) if op.endswith('Magnitude') else values
        idx = int(np.argmin(data) if op.startswith('minimum') else np.argmax(data))
        extra = []
        if op.endswith('Location'):
            centres = vtkCellCenters()
            centres.SetInputData(grid)
            centres.Update()
            local_id = int(ids[idx]) if ids is not None else idx
            extra = [*centres.GetOutput().GetPoint(local_id), local_id]
        return float(data[idx]), extra
    if op in ('stdDev', 'cov', 'uniformityIndex'):
        mean = np.average(values, weights=measure)
        if op == 'stdDev':
            return float(np.sqrt(np.average((values - mean)**2, weights=measure))), []
        if mean == 0:
            raise ValueError('This report requires a nonzero volume-weighted mean.')
        delta = np.abs(values - mean)
        if op == 'cov':
            return float(np.sqrt(np.average(delta**2, weights=measure)) / abs(mean)), []
        return float(1 - np.average(delta, weights=measure) / (2 * abs(mean))), []
    if op == 'sumMag':
        return float(np.abs(values).sum()), []
    if op not in ('sum', 'average', 'volumeIntegral', 'volumeAverage', 'weightedSum',
                  'weightedAverage', 'weightedVolumeIntegral', 'weightedVolumeAverage'):
        raise ValueError(f'Unknown volume report type {op!r}.')
    weights = measure if 'volume' in op.lower() else np.ones(len(values))
    if op.startswith('weighted'):
        # Prefer cell density, then the nodal average. A missing or invalid density never implies unity.
        token = 'SU2Cell:Density:' if grid.GetCellData().GetArray('Density') is not None else 'SU2:Density:'
        density, _, _ = _sample(grid, token)
        if ids is not None:
            density = density[ids]
        if not len(values):
            return (0.0 if op in ('weightedSum', 'weightedVolumeIntegral') else None), []
        if np.any(density <= 0):
            raise ValueError('Density weights must be strictly positive.')
        weights = weights * density
    result = np.average(values, weights=weights) if op.lower().endswith('average') else weights @ values
    return float(result), []


def _dimension(grid):
    return grid.GetCell(0).GetCellDimension() if grid.GetNumberOfCells() else 0


def _selection_record(options):
    from su2flow_ui.base.scaffold.derived_scaffold import DerivedScaffold
    from su2flow_ui.services.results_api import _quantity_cells as cells
    ident = cells.selectionId(options)
    record = cells.findRecord(ident)
    if (not isinstance(record, DerivedScaffold) or str(record.uuid) != ident
            or record.operation != 'cellSelection' or record.sourceUuids()):
        raise ValueError('Select an existing saved cell selection with a unique surface ID and no sources.')
    name, _, definition = cells.loadSelection(options)
    if definition.scope.kind not in ('region', 'box', 'cellZone'):
        raise ValueError('This cell selection has no verified members in the mesh. Use a zone, box or verified CGNS section.')
    return name, ident, definition


def _selection_mask(definition, grid, measure, physical_volume, section):
    from su2flow_ui.base.selection import cell_selection_eval as evaluator
    from su2flow_ui.base.selection.zone_map import cellCentres
    scope = np.ones(len(measure), dtype=bool)
    if section is not None:
        scope[:] = False
        scope[section.start:section.stop] = True
    if definition.scope.kind == 'box':
        xyz = cellCentres(grid)
        if not np.isfinite(xyz).all():
            raise ValueError('Invalid cell centre.')
        scope = np.all((xyz >= definition.scope.boxMin) & (xyz <= definition.scope.boxMax), axis=1)
    selected = np.ones_like(scope) if definition.combine == 'all' or not definition.conditions else np.zeros_like(scope)
    for condition in definition.conditions:
        q = condition.quantity
        if q.kind == 'expression':
            raise ValueError('A saved expression cannot be mapped to an array by name.')
        if q.kind == 'cellVolume':
            if not physical_volume:
                raise ValueError('A cellVolume bound requires verified cubic metres. Planar areas cannot be substituted.')
            values = measure
        else:
            if grid.GetPointData().HasArray(q.field) and grid.GetCellData().HasArray(q.field):
                raise ValueError(f'Ambiguous point and cell arrays for {q.field}.')
            values, reason = evaluator._quantityValues(q, grid, measure, definition.pointData, None)
            if values is None:
                raise ValueError(reason)
        if not np.isfinite(values[scope]).all():
            raise ValueError('Non-finite values in the selected scope.')
        hit = evaluator.conditionMask(values, condition)
        if definition.combine == 'all':
            selected &= hit
        else:
            selected |= hit
    return scope, selected & scope


def _check_frame(grid, reference, moving, region, stamp):
    from .volume_solution import same_cells
    coords = vtk_to_numpy(reference.GetPoints().GetData())
    xyz = vtk_to_numpy(grid.GetPoints().GetData())
    if (xyz.shape != coords.shape or not np.isfinite(xyz).all() or not same_cells(grid, reference, moving)
            or (not moving and not np.allclose(xyz, coords, rtol=2e-6, atol=1e-9*np.ptp(coords, axis=0).max()))):
        raise ValueError(f'Frame {stamp} does not match the mesh of {region}.')


def _selection(window, options, over_time, qc):
    from hashlib import sha256
    from core.mesh_tools import grid as original_grid
    from su2flow_ui.base.selection import cell_selection as cs
    from .vtk_compat import mesh_signature
    from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
    from su2flow_ui.services.results_api import _quantity_cells as cells
    if options.get('volumeId') or options.get('displayUnit') or options.get('weightField'):
        raise ValueError('Use only the saved selection in native units, without a separate volume or weight.')
    name, ident, definition = _selection_record(options)
    op = options.get('reportType') or 'volumeAverage'
    if op not in _EXTRA_TYPES:
        op = cells.reportType(options)
    region = quantity_times.region(window, options)
    mesh = window.su2_geometry[1]
    zones = mesh.zones
    if definition.region and definition.region != region:
        raise ValueError('The selected zone differs from the saved zone.')
    if len(zones) == 1:
        if region != DEFAULT_REGION_NAME:
            raise ValueError('Expected the default zone for a single-zone case.')
        zone = zones[0]
    else:
        matches = [z for z in zones if f'zone{z.zone_id}' == region]
        if not definition.region or len(matches) != 1:
            raise ValueError('The saved selection must identify exactly one zone.')
        zone = matches[0]
    section = None
    if definition.scope.kind == 'cellZone':
        from .cgns_sections import resolve
        section = resolve(window, region, definition.scope.zone)
    reference = original_grid(mesh, zone.zone_id)
    moving = bool(getattr(window.su2_solution, 'moving', False))
    axis = run_units.axisymmetric(window, region)
    length = run_units.mesh_unit(window, region)
    si = length == 'm'
    token = fields.field_token(options)
    frames = quantity_times.frames(window, options, overTime=over_time)
    history, evidence = [], []
    for stamp, blocks in frames:
        if region not in blocks:
            raise ValueError(f'Missing zone {region} at time {stamp}.')
        grid = blocks[region]['internalMesh'].dataSet
        _check_frame(grid, reference, moving, region, stamp)
        sizes, basis = _geometry(grid, axis)
        volume = basis != 'area'
        unit = (length or 'mesh units') + ('³' if volume else '²')
        kind = 'volume' if volume else 'area'
        index = 5 if op == 'volumeAverage' else 6
        try:
            scope, mask = _selection_mask(definition, grid, sizes, volume and si, section)
            weights = sizes[mask]
            total, extent = float(weights.sum()), float(sizes[scope].sum())
            count = len(weights)
            status = 'ok' if count else 'empty'
            labels = ['Selected cells', 'Scoped cells', f'Selected {kind}', f'Scoped {kind}', 'Fraction of scope']
            units = ['', '', unit, unit, '%']
            data = [count, int(scope.sum()), total, extent, 100 * total / extent if extent else None]
            if token:
                sample = values, label, cell = _sample(grid, token)
                if not cell and definition.pointData != 'average':
                    raise ValueError('Choose average point values to cells in the saved selection.')
                ids = np.flatnonzero(mask)
                labels += [f'{kind.capitalize()}-weighted average of {label}', f'{kind.capitalize()} integral of {label}']
                units += ['', '']
                with np.errstate(over='raise', invalid='raise', divide='raise'):
                    for base_op in ('volumeAverage', 'volumeIntegral'):
                        data.append(_reduce(grid, base_op, values, sizes, ids)[0])
                    if op not in ('volumeAverage', 'volumeIntegral'):
                        value, extra = _value(grid, op, token, sample, sizes, ids)
                        index = len(data)
                        title = _EXTRA_TYPES.get(op) or cells.TYPE_TEXT[op]
                        if not volume:
                            title = title.replace(' volume ', ' area ')
                        labels.append(f'{title} of {label}')
                        units.append('-' if op in ('cov', 'uniformityIndex') else '')
                        data.append(value)
                        if extra:
                            labels.extend(['Location x', 'Location y', 'Location z', 'Cell' if cell else 'Point'])
                            units.extend([length]*3 + [''])
                            data.extend(extra)
            if any(x is not None and not np.isfinite(x) for x in data):
                raise ValueError('Non-finite selection result.')
        except ValueError as exc:
            raise ValueError(f'{region} at {stamp if stamp is not None else "current frame"} · {exc}') from exc
        time = float(stamp) if stamp is not None else None
        history.append([time, status, '', *data])
        evidence.append(dict(time=stamp, meshSignature=mesh_signature(grid), count=count,
                             cellIdsSha256=sha256(np.flatnonzero(mask).astype('<i8').tobytes()).hexdigest()))
    text = cs.describe(definition)
    rows = [[h + (f' [{u}]' if u else ''), value] for h, u, value in zip(labels, units, data)]
    result = qc.QuantityResult('volume', ['Quantity','Value'], ['', ''], rows, time=time,
                               summary=f'{name} · {text} · whole cells in {region}',
                               notes=[f'Reevaluated on each frame using native {basis} and field units.',
                                      *run_units.axis_note(window, region, _dimension(grid))])
    if not count:
        result.notes.append('No matching cells. Averages and extrema are undefined.')
    if token and pressure_level.blank(label):
        result.notes.append(pressure_level.NOTE)
    if op.startswith('weighted') and token:
        result.notes.append('Density is the weight field.')
    if op in EXTREMES and token and not cell:
        result.notes.append(POINT_EXTREMES)
    if op.endswith('Location') and token:
        result.notes.append('Locations use VTK cell centres and the original zero-based local cell indices.' if cell else
                            'Locations are mesh points with zero-based point indices.')
    result.lastValue = f'{count} cells'
    if token:
        value = data[index]
        result.lastValue = labels[index] + ' = ' + (qc.fmt(value) if value is not None else 'undefined')
        from .quantity_field_units import volume as field_units
        field_units(qc,window,result,grid,token,op,cell,basis,label,(labels,units,index),region)
        if hasattr(result, '_su2_measures'):
            units = [row[2] for row in result._su2_measures]
    result.cellSelection = dict(name=name, id=ident, definition=cs.encode(definition), text=text, region=region,
                                status=status, reason='', meshSignature=evidence[-1]['meshSignature'], frames=evidence)
    result.computedOverTime = over_time or len(history) > 1
    if result.computedOverTime:
        result.seriesHeaders = ['Time','Status','Reason', *labels]
        result.seriesUnits = ['s','','', *units]
        from .quantity_field_units import scaled
        result.series = scaled(result, history)
        result.cellSelectionSeries = [tuple(row[:3]) for row in history]
    return result


def compute(window, options, *, overTime=False):
    """Return the original quantity table and optional timeline for an SU2 region or saved selection."""
    from su2flow_ui.services.results_api import _quantity as qc
    frame = 'Volume'
    try:
        if options.get('over') == 'selection':
            return _selection(window, options, overTime, qc)
        zone_id = options.get('volumeId')
        mode = options.get('over') or ('zone' if zone_id else 'all')
        if mode not in ('all', 'zone') or options.get('selection') or (mode == 'all' and zone_id):
            raise ValueError('Select either all cells, a verified CGNS section or a saved cell selection.')
        if str(options.get('displayUnit') or '').strip() or options.get('weightField'):
            raise ValueError('Use native units and Density for weighted reports.')
        region = quantity_times.region(window, options)
        # The one zone of a mesh has no name on the pages, so none is shown here.
        over = f'{region}: all cells' if region and region != 'region0' else 'All cells'
        ids = None
        if mode == 'zone':
            from .cgns_sections import resolve
            from core.mesh_tools import grid as original_grid
            section = resolve(window, region, zone_id)
            over = f'{region}: {section.name}'
            reference = original_grid(window.su2_geometry[1])
            moving = bool(getattr(window.su2_solution, 'moving', False))
            ids = np.arange(section.start, section.stop)
        token = fields.field_token(options)
        op = options.get('reportType') or 'volumeAverage'
        axis = run_units.axisymmetric(window, region)
        series = []
        previous = None
        left_out = ''
        for stamp, blocks in quantity_times.frames(window, options, overTime=overTime):
            frame = f'{region} at {stamp} s' if stamp is not None else region or 'Volume'
            grid = blocks[region]['internalMesh'].dataSet
            if ids is not None:
                _check_frame(grid, reference, moving, region, stamp)
            with np.errstate(over='raise', invalid='raise', divide='raise'):
                native_window = window if mode == "all" and stamp is None else None
                left = []
                measure, basis = _geometry(grid, axis, native_window, left)
                used = ids
                if left:
                    every = np.arange(grid.GetNumberOfCells()) if ids is None else ids
                    used = np.setdiff1d(every, left)
                    size = np.abs(np.nan_to_num(measure))
                    out = np.intersect1d(every, left)
                    left_out = (quality_fields.left_note(len(out), float(size[out].sum() / (size[used].sum() or 1.)))
                                if len(out) else '')
                sample = _, label, cell = _sample(grid, token)
                if previous is not None and previous != (basis, label, cell):
                    raise ValueError('Inconsistent volume field or mesh dimension across frames.')
                previous = (basis, label, cell)
                value, location = _value(grid, op, token, sample, measure, used)
            if not np.isfinite([value, *location]).all():
                raise ValueError('The result is not finite.')
            time = None if stamp is None else float(stamp)
            if time is not None:
                series.append([time, value])
    except (ValueError, KeyError, AttributeError, TypeError, FloatingPointError, OverflowError, IndexError) as exc:
        raise qc.QuantityRefusal(f'{frame} · {exc}') from exc
    unit = '-' if op in ('cov', 'uniformityIndex') else ''
    headers = ['Over', 'Value']
    units = ['', unit]
    notes = ['Native field and mesh units. Cell measure uses ' + basis + '.',
             'Cell array values.' if cell else POINT_EXTREMES if op in EXTREMES else
             'Point components are averaged over each cell before reduction.',
             *run_units.axis_note(window, region, _dimension(grid))]
    if left_out:
        notes.insert(0, left_out + ': cells with no positive volume are not counted.')
    if ids is not None:
        notes.append(f'CGNS section {section.name} · elements {section.first}–{section.last} · {len(ids)} cells.')
        result_section = dict(id=zone_id, name=section.name, first=section.first, last=section.last, count=len(ids))
    if pressure_level.blank(label.removesuffix(' (cell)')):
        notes.append(pressure_level.NOTE)
    if op.startswith('weighted'):
        notes.append('Density is the weight field.')
    if location:
        headers.extend(['Location x', 'Location y', 'Location z', 'Cell' if cell else 'Point'])
        units.extend(['', '', '', ''])
        notes.append('Locations use VTK parametric cell centres and zero-based local cell indices.' if cell else
                     'Locations are mesh points with zero-based point indices.')
    result = qc.QuantityResult('volume', headers, units, [[over, value, *location]], time=time, notes=notes)
    if ids is not None:
        result.cellSection = result_section
    result.lastValue = f'{label} = {qc.fmt(value)}'
    from .quantity_field_units import volume as field_units
    field_units(qc,window,result,grid,token,op,cell,basis,label,region=region)
    unit = result.units[1]
    result.computedOverTime = len(series) > 1
    if series and (overTime or result.computedOverTime):
        result.seriesHeaders = ['Time', over]
        result.seriesUnits = ['s', unit]
        from .quantity_field_units import scaled
        result.series = scaled(result, series, uniform=True)
    return result
