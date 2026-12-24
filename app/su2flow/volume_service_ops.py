"""SU2 operations on one held volume: cuts, streamlines, integrals, probes and ranges.

Each function has the FoamFlow 1.1.7 shape ``fn(view, params) -> Result`` with plain
parameters, so the same code runs on the worker thread of the window and in the separate
data process. Never import Qt here. The numbers come from the kernels the SU2 reports use.

A single VTK ``Update()`` cannot be stopped from outside. Long work is split into steps
with a checkpoint between them, where Cancel takes effect.
"""
import math

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy

from su2flow_ui.volume_ops import job
from su2flow_ui.volume_ops.registry import volume_op
from su2flow_ui.volume_ops.result import Result

from .volume_service_paths import limit_paths

MAX_POINTS = 1_000_000
DIRECTIONS = {'forward': 0, 'backward': 1, 'both': 2}


# ---- checked parameters
def _number(value, text):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f'{text} must be a finite number.')
    return float(value)


def _vector(value, text):
    if not isinstance(value, (list, tuple, np.ndarray)) or len(value) != 3:
        raise ValueError(f'{text} needs three numbers.')
    return [_number(float(v) if isinstance(v, np.generic) else v, text) for v in value]


def _points(value, text='Points'):
    try:
        xyz = np.asarray(value, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{text} need X, Y and Z.') from exc
    if xyz.ndim != 2 or xyz.shape[1] != 3 or not len(xyz) or not np.isfinite(xyz).all():
        raise ValueError(f'{text} need finite X, Y and Z.')
    if len(xyz) > MAX_POINTS:
        raise ValueError(f'{text} exceed the limit of {MAX_POINTS}.')
    return xyz


def _grid(view):
    grid = view.internal()
    if grid is None or not grid.GetNumberOfCells():
        raise ValueError('The volume has no cells.')
    return grid


def _plane(params):
    from vtkmodules.vtkCommonDataModel import vtkPlane
    normal = _vector(params.get('normal'), 'Normal')
    size = math.hypot(*normal)
    if not size:
        raise ValueError('The normal must not be zero.')
    plane = vtkPlane()
    plane.SetOrigin(_vector(params.get('origin'), 'Origin'))
    plane.SetNormal([v / size for v in normal])
    return plane


def _colour(grid, params):
    """A copy of ``grid`` with the chosen point scalar, and the name of that scalar."""
    from .quantity_point import resolve_field
    array, part, _ = resolve_field(grid, params.get('token'))
    if part is None:
        return grid, array.GetName()
    values = vtk_to_numpy(array)
    values = np.linalg.norm(values, axis=1) if part == 'MAGNITUDE' else values[:, part]
    scalar = numpy_to_vtk(np.ascontiguousarray(values), deep=True)
    scalar.SetName('_su2flow_scalar')
    copy = grid.NewInstance()
    copy.ShallowCopy(grid)
    copy.GetPointData().AddArray(scalar)
    return copy, scalar.GetName()


def _run(algorithm):
    j = job.current()
    j.checkpoint()
    j.watch(algorithm)
    algorithm.Update()
    j.checkpoint()
    out = algorithm.GetOutput()
    out.GetPointData().RemoveArray('_su2flow_scalar')
    return out


def _geometry(poly, reason):
    return Result('polydata', poly, None if poly.GetNumberOfPoints() else reason)


# ---- cuts
@volume_op('su2.slice')
def slice_(view, params):
    """Plane cut. Parameters: origin, normal."""
    from vtkmodules.vtkFiltersCore import vtkCutter
    cutter = vtkCutter()
    cutter.SetInputData(_grid(view))
    cutter.SetCutFunction(_plane(params))
    return _geometry(_run(cutter), 'The plane does not cross the volume.')


@volume_op('su2.clip')
def clip(view, params):
    """The cells on one side of a plane (origin, normal) or of a point value (token, value).

    ``keep`` is 'above' or 'below': the side the normal points to, or the larger values."""
    from vtkmodules.vtkFiltersCore import vtkRemoveUnusedPoints
    from vtkmodules.vtkFiltersGeneral import vtkClipDataSet
    keep = params.get('keep', 'above')
    if keep not in ('above', 'below'):
        raise ValueError('Keep above or below.')
    grid = _grid(view)
    clipper = vtkClipDataSet()
    if params.get('token'):
        grid, name = _colour(grid, params)
        clipper.SetInputArrayToProcess(0, 0, 0, 0, name)
        clipper.SetValue(_number(params.get('value'), 'Value'))
    else:
        clipper.SetClipFunction(_plane(params))
        clipper.SetValue(0.)
    clipper.SetInputData(grid)
    clipper.SetInsideOut(keep == 'below')
    # The clipper keeps points of the other side, which would widen bounds and ranges.
    used = vtkRemoveUnusedPoints()
    used.GenerateOriginalPointIdsOff()
    used.SetInputData(_run(clipper))
    out = _run(used)
    empty = not out.GetNumberOfCells()
    return Result('blocks', {} if empty else {'clip': out}, 'No cells on the chosen side.' if empty else None)


@volume_op('su2.iso')
def iso(view, params):
    """Isosurface of a point field. Parameters: token, values."""
    from vtkmodules.vtkFiltersCore import vtkAppendPolyData, vtkContourFilter
    values = params.get('values')
    if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= 1024:
        raise ValueError('Enter 1 to 1024 isovalues.')
    values = [_number(v, 'Isovalue') for v in values]
    grid, name = _colour(_grid(view), params)
    j = job.current()
    parts = []
    for i, value in enumerate(values):
        contour = vtkContourFilter()
        contour.SetInputData(grid)
        contour.SetInputArrayToProcess(0, 0, 0, 0, name)
        contour.SetValue(0, value)
        parts.append(_run(contour))
        j.progress((i + 1) / len(values), f'isovalue {i + 1} of {len(values)}')
    if len(parts) == 1:
        out = parts[0]
    else:
        append = vtkAppendPolyData()
        for part in parts:
            append.AddInputData(part)
        out = _run(append)
    return _geometry(out, 'No cell contains these values.')


@volume_op('su2.surface')
def surface(view, params):
    """Outer surface with one coloured array, in blocks of about ``block`` triangles.

    Parameters: field, cell, block."""
    from vtkmodules.vtkFiltersGeometry import vtkDataSetSurfaceFilter
    from su2flow_ui.base.render import draw_staging
    grid, name, cell = _grid(view), params.get('field'), bool(params.get('cell'))
    source = grid.NewInstance()
    source.CopyStructure(grid)
    for kind in ('GetCellData', 'GetPointData'):
        ghost = getattr(grid, kind)().GetArray('vtkGhostType')
        if ghost is not None:
            getattr(source, kind)().AddArray(ghost)
    array = (grid.GetCellData() if cell else grid.GetPointData()).GetArray(name)
    if array is None:
        raise ValueError(f'No SU2 field named {name}.')
    (source.GetCellData() if cell else source.GetPointData()).AddArray(array)
    filter_ = vtkDataSetSurfaceFilter()
    filter_.SetInputData(source)
    out = _run(filter_)
    size = params.get('block') or draw_staging.BLOCK_TRIANGLES
    ranges = draw_staging.blockRanges(out, size)
    if len(ranges) <= 1:
        return Result('blocks', {'0': out} if out.GetNumberOfCells() else {})
    j, blocks = job.current(), {}
    for i, (first, end) in enumerate(ranges):
        j.checkpoint()
        blocks[str(i)] = draw_staging.extractBlock(out, first, end)
        j.progress((i + 1) / len(ranges), f'block {i + 1} of {len(ranges)}')
    return Result('blocks', blocks)


# ---- streamlines
def seed_points(seeds):
    """The valid points of a seed surface as an array of X, Y, Z."""
    if seeds is None or not seeds.GetNumberOfPoints():
        raise ValueError('The selected seed surface has no points.')
    xyz = vtk_to_numpy(seeds.GetPoints().GetData())
    mask = seeds.GetPointData().GetArray('vtkValidPointMask')
    if mask is not None:
        flags = vtk_to_numpy(mask)
        if flags.shape != (len(xyz),) or not np.all((flags == 0) | (flags == 1)):
            raise ValueError('Invalid seed point mask.')
        xyz = xyz[flags == 1]
        if not len(xyz):
            raise ValueError('All seed points are outside the selected region.')
    return xyz


def stream(mesh, seeds, name, direction, maximum, limit):
    """FoamFlow's stream tracer settings with a cell search that suits mixed SU2 elements."""
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkCommonDataModel import vtkDataObject, vtkPolyData
    from vtkmodules.vtkFiltersFlowPaths import vtkStreamTracer
    from .data_service_dataset import for_display
    mesh = for_display(mesh)
    array = mesh.GetPointData().GetArray(name)
    if array is None or array.GetNumberOfComponents() != 3:
        raise ValueError(f'{name} is not an available vector in the requested SU2 frame.')
    chosen = np.asarray(seeds)[::math.ceil(len(seeds) / limit)]
    points = vtkPoints()
    points.SetDataTypeToDouble()
    points.SetData(numpy_to_vtk(np.ascontiguousarray(chosen, dtype=float), deep=True))
    source = vtkPolyData()
    source.SetPoints(points)
    tracer = vtkStreamTracer()
    tracer.SetInputData(mesh)
    tracer.SetSourceData(source)
    tracer.SetInputArrayToProcess(0, 0, 0, vtkDataObject.FIELD_ASSOCIATION_POINTS, name)
    if hasattr(tracer, 'SetCellLocatorToStaticCellLocator'):
        tracer.SetCellLocatorToStaticCellLocator()
    else:
        tracer.SetInterpolatorTypeToCellLocator()
    tracer.SetIntegratorTypeToRungeKutta45()
    tracer.SetMaximumPropagation(maximum or 4 * mesh.GetLength())
    tracer.SetIntegrationStepUnit(vtkStreamTracer.CELL_LENGTH_UNIT)
    tracer.SetInitialIntegrationStep(0.2)
    tracer.SetMinimumIntegrationStep(0.01)
    tracer.SetMaximumIntegrationStep(0.5)
    tracer.SetMaximumNumberOfSteps(20000)
    tracer.SetIntegrationDirection(DIRECTIONS[direction])
    return limit_paths(_run(tracer), maximum, _line)


def _line(i, count):
    j = job.current()
    j.checkpoint()
    j.progress(i / count, f'line {i + 1} of {count}')


@volume_op('su2.stream')
def stream_(view, params):
    """Streamlines. Parameters: field, seeds, direction, maxLength (0 is automatic), maxSeeds."""
    direction = params.get('direction', 'both')
    if direction not in DIRECTIONS:
        raise ValueError('Choose forward, backward or both.')
    length = _number(params.get('maxLength', 0), 'Length')
    limit = params.get('maxSeeds', MAX_POINTS)
    if length < 0 or type(limit) is not int or not 1 <= limit <= MAX_POINTS:
        raise ValueError(f'Enter a nonnegative length and a seed limit from 1 to {MAX_POINTS}.')
    lines = stream(_grid(view), _points(params.get('seeds'), 'Seeds'), params.get('field'), direction, length, limit)
    return Result('polydata', lines, None if lines.GetNumberOfLines() else 'No line starts at these points.')


@volume_op('su2.seeds')
def seeds(view, params):
    """Seed points and whether each lies in a cell.

    Parameters: points, or start, end and count for evenly spaced points on a line."""
    from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator
    if params.get('points') is not None:
        xyz = _points(params['points'], 'Seeds')
    else:
        count = params.get('count')
        if type(count) is not int or not 2 <= count <= MAX_POINTS:
            raise ValueError(f'Enter a whole number of seeds from 2 to {MAX_POINTS}.')
        xyz = np.linspace(_vector(params.get('start'), 'Start'), _vector(params.get('end'), 'End'), count)
    locator = vtkStaticCellLocator()
    locator.SetDataSet(_grid(view))
    locator.BuildLocator()
    j = job.current()
    inside = np.zeros(len(xyz), dtype=bool)
    for i, point in enumerate(xyz.tolist()):
        if not i % 2000:
            j.checkpoint()
            j.progress(i / len(xyz), f'seed {i + 1} of {len(xyz)}')
        inside[i] = locator.FindCell(point) >= 0
    return Result('numbers', dict(points=xyz, inside=inside),
                  None if inside.any() else 'All seed points are outside the selected region.')


# ---- numbers
@volume_op('su2.integral')
def integral(view, params):
    """A volume report value over all cells, or over ``cells`` first to stop.

    Parameters: token, operation, axisymmetric, cells. Prisms whose order cannot be verified
    from the volume alone are refused, as in a series report."""
    from . import quantity_volume as volume
    grid, j = _grid(view), job.current()
    ids = params.get('cells')
    if ids is not None:
        if (len(ids) != 2 or any(type(v) is not int for v in ids)
                or not 0 <= ids[0] < ids[1] <= grid.GetNumberOfCells()):
            raise ValueError('Choose a cell range inside the volume.')
        ids = np.arange(*ids)
    with np.errstate(over='raise', invalid='raise', divide='raise'):
        try:
            j.checkpoint()
            measure, basis = volume._geometry(grid, bool(params.get('axisymmetric')))
            j.progress(.5, basis)
            j.checkpoint()
            sample = _, label, cell = volume._sample(grid, params.get('token'))
            j.checkpoint()
            value, location = volume._value(grid, params.get('operation'), params.get('token'), sample, measure, ids)
        except FloatingPointError as exc:
            raise ValueError(f'The result is outside the numeric range. {exc}') from exc
    if value is None or not np.isfinite([value, *location]).all():
        raise ValueError('The SU2 result is not finite.')
    return Result('numbers', dict(value=value, location=list(location), basis=basis, label=label,
                                  association='cell' if cell else 'point'))


@volume_op('su2.probe')
def probe(view, params):
    """Interpolated values at points. Parameters: points, tokens. A point outside is refused."""
    from . import quantity_point as fields
    grid, j = _grid(view), job.current()
    xyz, tokens = _points(params.get('points')), params.get('tokens')
    if not isinstance(tokens, (list, tuple)) or not tokens:
        raise ValueError('Select at least one SU2 point field.')
    rows, positions, labels = [], [], []
    for i, point in enumerate(xyz.tolist()):
        j.checkpoint()
        position, weights = fields._weights(grid, point)
        row = fields._sample(grid, tokens, weights)
        labels = [label for label, _ in row]
        rows.append([value for _, value in row])
        positions.append(list(position))
        j.progress((i + 1) / len(xyz), f'point {i + 1} of {len(xyz)}')
    return Result('numbers', dict(labels=labels, values=rows, points=positions))


@volume_op('su2.nearest')
def nearest(view, params):
    """The mesh point closest to ``point``: its index, coordinates and distance."""
    from .probes import nearest as find
    job.current().checkpoint()
    return Result('numbers', find(_grid(view), _vector(params.get('point'), 'Point')))


@volume_op('su2.range')
def range_(view, params):
    """Finite minimum and maximum with their first index. Parameters: token, cell."""
    from .quantity_point import resolve_field
    cell = bool(params.get('cell'))
    array, part, label = resolve_field(_grid(view), params.get('token'), cell=cell)
    values = vtk_to_numpy(array)
    j, low, high = job.current(), None, None
    step = 5_000_000
    for start in range(0, len(values), step):
        j.checkpoint()
        chunk = values[start:start + step]
        if part == 'MAGNITUDE':
            chunk = np.linalg.norm(chunk, axis=1)
        elif part is not None:
            chunk = chunk[:, part]
        good = np.flatnonzero(np.isfinite(chunk))
        if len(good):
            a, b = good[np.argmin(chunk[good])], good[np.argmax(chunk[good])]
            if low is None or chunk[a] < low[0]:
                low = float(chunk[a]), int(start + a)
            if high is None or chunk[b] > high[0]:
                high = float(chunk[b]), int(start + b)
        j.progress(min(1., (start + step) / len(values)), label)
    if low is None:
        return Result('numbers', {}, f'{label} has no finite values.')
    return Result('numbers', dict(min=low[0], max=high[0], minimum_index=low[1], maximum_index=high[1], label=label))


# ---- what an operation reads
def needed(grid, kind, params):
    """``[(cell, name)]`` of the arrays ``kind`` reads, to compare a volume held elsewhere."""
    from .quantity_point import _field_parts
    if kind == 'su2.stream':
        return [(False, params.get('field'))]
    if kind == 'su2.surface':
        return [(bool(params.get('cell')), params.get('field'))]
    tokens = params.get('tokens') or ([params['token']] if params.get('token') else [])
    result = []
    for token in tokens:
        cell = bool(params.get('cell')) or str(token).startswith(('SU2Cell:', 'su2:cell:'))
        result.append((cell, _field_parts(grid, token, cell=cell)[0]))
    if kind == 'su2.integral' and str(params.get('operation')).startswith('weighted'):
        # The report prefers cell density. Both holders must make the same choice.
        result.append((grid.GetCellData().GetArray('Density') is not None, 'Density'))
    return result


def _keep_precision():
    """Held reads keep double coordinates. The 1.1.7 copy narrows them to 32 bits:
    vtkPoints.DeepCopy stays in the type of the new, single-precision object."""
    from su2flow_ui.volume_ops import serving
    original = serving._detachLeaf
    if getattr(original, '_su2_exact', False):
        return

    def detach(leaf):
        out = original(leaf)
        points = getattr(leaf, 'GetPoints', lambda: None)()
        if points is not None and points.GetDataType() != out.GetPoints().GetDataType():
            from vtkmodules.vtkCommonCore import vtkPoints
            own = vtkPoints()
            own.SetDataType(points.GetDataType())
            own.DeepCopy(points)
            out.SetPoints(own)
        return out

    detach._su2_exact = True
    serving._detachLeaf = detach


_keep_precision()
