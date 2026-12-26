"""Directional, piecewise-constant cut-layer profiles over the full SU2 region.

Original contract: classic/su2flow_ui/openfoam/function_objects/cut_layer_average.py
and OpenFOAM-13 cutLayerAverage.C (calcWeights, read, write). This implementation
integrates fractional cell measures with projected simplex distributions.
"""
from urllib.parse import unquote

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkFiltersGeneral import vtkDataSetTriangleFilter

from . import quantity_field_units, quantity_point, quantity_times, quantity_volume as volume, run_units

_KEY = "cutLayerAverage"
_EXCLUDED = ("Heat_Flux", "Skin_Friction", "Y_Plus", "Surface_Sensitivity", "PointID",
             "vtk", "_su2flow_", "MeanSkinFriction", "Mean_Skin_Friction", "Mean_Heat_Flux", "Mean_Y_Plus")
_ERRORS = (ValueError, TypeError, KeyError, AttributeError, IndexError, ArithmeticError)


def field_choices(dataset):
    return [(token, label) for token, label in volume.field_choices(dataset)
            if not unquote(token.split(":")[1]).startswith(_EXCLUDED)]


def availability(window):
    try:
        region = quantity_times.region(window, {})
        _, blocks = quantity_times.frames(window, {"timeMode": "latest"})[0]
        grid = blocks[region]["internalMesh"].dataSet
        if not grid.GetNumberOfCells() or not field_choices(grid):
            raise ValueError("Load a volume mesh and at least one interior field.")
    except _ERRORS as exc:
        return {_KEY: str(exc)}
    return {}


def _settings(window, options):
    from su2flow_ui.services.results_api import _quantity as qc

    if not isinstance(options, dict) or options.get("key") != _KEY:
        raise ValueError("Select Cut Layer Average.")
    if qc.words(options.get("patches")) or qc.words(options.get("expressionRefs")):
        raise ValueError("Cut layers use the full zone. Clear boundaries and expression references.")
    if options.get("displayUnit"):
        raise ValueError("Use native units for layer profiles.")
    if options.get("timeMode") not in (None, "", "latest") or any(
            options.get(k) not in (None, "") for k in ("timeValue", "timeFrom", "timeTo")):
        raise ValueError("Choose the latest frame or all recorded times for layer profiles.")
    fields = qc.words(options.get("fields"))
    if not fields or len(set(fields)) != len(fields):
        raise ValueError("Select distinct fields.")
    raw = options.get("layerCount", 1)
    if type(raw) not in (str, int) or not str(raw).isdecimal() or not 1 <= int(raw) <= 10000:
        raise ValueError("Choose a whole layer count between 1 and 10000.")
    components = [options.get("dir" + k, default) for k, default in zip("XYZ", (1, 0, 0))]
    if options.get("direction") or any(isinstance(x, bool) for x in components):
        raise ValueError("Enter a numeric direction using dirX, dirY and dirZ.")
    direction = np.array([float(x) for x in components])
    if not np.isfinite(direction).all() or not np.any(direction):
        raise ValueError("Use a finite nonzero layer direction.")
    direction /= np.abs(direction).max()
    direction /= np.linalg.norm(direction)
    return quantity_times.region(window, options), direction, int(raw), fields


def _plan(region, direction, count, fields, series):
    mode = "all recorded times" if series else "latest frame"
    return (f"SU2 8.6.0 · {region} · {mode}\n{count} layers along {direction.tolist()}\n"
            f"Fractional cell measures · two spacing refinements · {', '.join(fields)}")


def preview(window, options):
    from su2flow_ui.services.results_api import _quantity as qc
    try:
        return _plan(*_settings(window, options), qc.flag(options.get("overTime")))
    except _ERRORS as exc:
        return str(exc)


def _cdf(knots, x):
    """Fraction of each simplex below x along its sorted projected vertices.

    Successive linear blends of vertex steps give the cumulative distribution
    of a uniform barycentric point. Equal projections need no perturbation.
    """
    values = (knots <= x[:, None]).astype(float)
    for span in range(1, knots.shape[1]):
        low = knots[:, :-span]
        width = knots[:, span:] - low
        t = np.divide(x[:, None] - low, width, out=np.zeros_like(width), where=width > 0)
        t = np.clip(t, 0, 1)
        values = t * values[:, :-1] + (1 - t) * values[:, 1:]
    return values[:, 0]


def _pieces(grid, direction, axis):
    dim = grid.GetCell(0).GetCellDimension() if grid.GetNumberOfCells() else 0
    if dim == 2 and direction[2] != 0:
        raise ValueError("A 2D layer direction must lie in the x-y plane.")
    ghost = grid.GetPointData().GetArray("vtkGhostType")
    if ghost is not None and vtk_to_numpy(ghost).any():
        raise ValueError("Merge hidden or duplicate point data before reporting.")
    measure, basis = volume._geometry(grid, axis)
    scratch = grid.NewInstance()
    scratch.CopyStructure(grid)
    ids = numpy_to_vtk(np.arange(len(measure), dtype=np.int64), deep=True)
    ids.SetName("parent")
    scratch.GetCellData().AddArray(ids)
    split = vtkDataSetTriangleFilter()
    split.SetInputData(scratch)
    split.Update()
    pieces = split.GetOutput()
    parent = vtk_to_numpy(pieces.GetCellData().GetArray("parent"))
    cells = pieces.GetCells()
    if not np.all(np.diff(vtk_to_numpy(cells.GetOffsetsArray())) == dim + 1):
        raise ValueError("Expected triangles or tetrahedra after subdivision.")
    indices = vtk_to_numpy(cells.GetConnectivityArray()).reshape(-1, dim + 1)
    xyz = vtk_to_numpy(pieces.GetPoints().GetData())[indices].astype(float)
    if not np.isfinite(xyz).all():
        raise ValueError("Use finite mesh coordinates.")
    edges = xyz[:, 1:] - xyz[:, :1]
    if dim == 2:
        size = np.linalg.norm(np.cross(edges[:, 0], edges[:, 1]), axis=1) / 2
    else:
        size = np.abs(np.linalg.det(edges)) / 6
    center = xyz.mean(axis=1)
    radius = None
    if axis:
        radius = xyz[:, :, 1]
        size *= 2 * np.pi * radius.mean(axis=1)
        # First moment of position with the same radial weight as volume.
        weighted = np.einsum("ij,ijk->ik", radius, xyz) / radius.sum(axis=1)[:, None]
        center = (xyz.sum(axis=1) + weighted) / 4
    totals = np.bincount(parent, size, minlength=len(measure))
    if np.any(size <= 0) or not np.allclose(totals, measure, rtol=1e-6, atol=0):
        raise ValueError("Cannot verify volume conservation for the subdivided cells.")
    centers = np.column_stack([np.bincount(parent, size * x) / totals for x in center.T])
    return parent, size, totals, centers, xyz @ direction, radius, basis


def _integrate(bounds, projected, radius, size, values):
    """Accumulate only intersecting simplex/layer pairs, in bounded batches."""
    out = np.zeros((len(bounds) - 1, values.shape[1]))
    start = np.searchsorted(bounds, projected.min(axis=1), side="right") - 1
    stop = np.searchsorted(bounds, projected.max(axis=1), side="left")
    ends = np.cumsum(stop - start)
    for base in range(0, int(ends[-1]), 65536):
        offset = np.arange(base, min(base + 65536, int(ends[-1])))
        ids = np.searchsorted(ends, offset, side="right")
        layer = stop[ids] + offset - ends[ids]
        knots = projected[ids]
        left, right = bounds[layer], bounds[layer + 1]

        def fraction(coordinates):
            ordered = np.sort(coordinates, axis=1)
            return _cdf(ordered, right) - _cdf(ordered, left)

        if radius is None:
            part = fraction(knots)
        else:
            # Weighting by barycentric coordinate i duplicates vertex i in
            # the projected distribution. Radius is linear on each triangle.
            r = radius[ids]
            part = sum(r[:, i] * fraction(np.column_stack((knots, knots[:, i])))
                       for i in range(3)) / r.sum(axis=1)
        weights = size[ids] * np.clip(part, 0, 1)
        for column in range(values.shape[1]):
            out[:, column] += np.bincount(layer, weights * values[ids, column], minlength=len(out))
    return out


def _profile(grid, direction, count, tokens, axis):
    parent, size, totals, centers, projection, radius, basis = _pieces(grid, direction, axis)
    low, high = projection.min(), projection.max()
    if not np.isfinite(projection).all() or np.any(np.ptp(projection, axis=1) == 0):
        raise ValueError("The selected direction has no finite extent in one or more cells.")
    names = ["distance", "x", "y", "z", "thickness"]
    data = [np.ones(len(totals)), *centers.T]
    for token in tokens:
        cell = token.startswith(("SU2Cell:", "su2:cell:"))
        array = quantity_point.resolve_field(grid, token, cell=cell)[0]
        if array.GetName().startswith(_EXCLUDED):
            raise ValueError("Choose an interior field without boundary padding or IDs.")
        values, name, _ = volume._sample(grid, token)
        if np.isnan(values).any():      # only the pressure level has empty values
            raise ValueError("The level is empty where p'p' is zero. Choose p'p' for layer averages.")
        names.append(name + (" (cell)" if cell else ""))
        data.append(values)
    if len(set(names)) != len(names):
        raise ValueError("Choose distinct fields and components with unambiguous names.")
    bounds = np.linspace(low, high, count + 1)
    # Balance fractional counts of original cells, not tessellation elements.
    for _ in range(2):
        counts = _integrate(bounds, projection, radius, size, (1 / totals[parent])[:, None])
        cumulative = np.r_[0., np.cumsum(counts[:, 0])]
        bounds[1:-1] = np.interp(np.linspace(0, cumulative[-1], count + 1)[1:-1],
                                  cumulative, bounds)
    result = _integrate(bounds, projection, radius, size, np.column_stack(data)[parent])
    if np.any(result[:, 0] <= 0) or not np.all(np.diff(bounds) > 0):
        raise ValueError("An empty layer has no mean. Change the layer count or direction.")
    if not np.isclose(result[:, 0].sum(), totals.sum(), rtol=1e-9, atol=0):
        raise ValueError("Layer measures do not cover the selected zone.")
    result[:, 1:] /= result[:, :1]
    result[:, 0] = (bounds[1:] + bounds[:-1]) / 2
    if not np.isfinite(result).all():
        raise ValueError("Non-finite cut-layer profile.")
    return names, np.insert(result, 4, np.diff(bounds), axis=1).tolist(), basis


def compute(window, options, *, overTime=False):
    from su2flow_ui.services.results_api import _quantity as qc

    try:
        region, direction, count, tokens = _settings(window, options)
        if type(overTime) is not bool:
            raise ValueError("Choose a boolean over-time setting.")
        frames = quantity_times.frames(window, {"timeMode": "latest"}, overTime=overTime)
        axis = run_units.axisymmetric(window, region)
        series, labels = [], None
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            for stamp, blocks in frames:
                grid = blocks[region]["internalMesh"].dataSet
                headers, rows, basis = _profile(grid, direction, count, tokens, axis)
                if labels is not None and labels != headers:
                    raise ValueError("The cut-layer fields changed across frames.")
                labels = headers
                time = None if stamp is None else float(stamp)
                if overTime:
                    series.extend([[time, *row] for row in rows])
        result = qc.QuantityResult("functionObject", headers, [""] * len(headers), rows,
            time=time, summary=f"{region} · {count} layers · {basis}",
            lastValue=f"{count} layers · {headers[5]} at last layer = {qc.fmt(rows[-1][5])}",
            notes=["Native coordinates. Distance is the signed midpoint along the unit direction.",
                   "Coordinates and fields use fractional cell measures. Nodal arrays are averaged "
                   "to cells before reduction. Layer spacing is refined twice.",
                   *run_units.axis_note(window, region, volume._dimension(grid))],
            preview=_plan(region, direction, count, tokens, overTime))
        result.computedOverTime = overTime
        quantity_field_units.columns(qc, window, result, grid, ["m"] * 5, tokens, region)
        if overTime:
            result.seriesHeaders = ["Time", *headers]
            result.seriesUnits = ["s", *result.units]
            result.series = quantity_field_units.scaled(result, series, profile=True)
        return result
    except _ERRORS as exc:
        raise qc.QuantityRefusal(str(exc)) from exc
