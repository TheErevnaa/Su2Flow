"""Read-only analogue of the Classic streamLine *report* on SU2 nodal fields.

The monitor and viewport have separate seed and rendering controls. The report
fixes the line, forward direction, lifetime and cell subcycles. Each imported
time is integrated independently and tracks never leave the selected region.
"""
from collections import defaultdict
import math

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonCore import reference, vtkIdList, vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData, vtkStaticCellLocator

from . import quantity_field_units, quantity_layer, quantity_point, quantity_times


_KEY = "streamLine"
_LIFETIME = 10000
_SUBCYCLES = 5
_SEEDS = tuple((i / 9, 0., 0.) for i in range(10))
_ERRORS = (ValueError, TypeError, KeyError, AttributeError, IndexError, ArithmeticError)
_COLUMNS = ["seed", "step", "x", "y", "z", "age"]
_MONITOR_ONLY = {"seedType", "seedSampleSet", "start", "end", "nPoints", "points", "centre",
                 "radius", "trackLength", "nSubCycle", "lifeTime", "direction", "writeAge",
                 "outside", "velocity", "U", "ordered", "interpolationScheme"}


def field_choices(dataset):
    choices = [("SU2:Velocity:", "Velocity (vector)")]
    choices.extend((token, label) for token, label in quantity_layer.field_choices(dataset)
                   if token.startswith("SU2:") and token != "SU2:Velocity:")
    return choices


def _settings(window, options):
    from su2flow_ui.services.results_api import _quantity as qc
    if not isinstance(options, dict) or options.get("key") != _KEY:
        raise ValueError("Select the Streamline report.")
    if qc.words(options.get("patches")) or qc.words(options.get("expressionRefs")):
        raise ValueError("Clear boundaries and expression references for the fixed seed line.")
    if options.get("displayUnit"):
        raise ValueError("Streamlines use native units.")
    if options.get("timeMode") not in (None, "", "latest") or any(
            options.get(k) not in (None, "") for k in ("timeValue", "timeFrom", "timeTo")):
        raise ValueError("Streamlines use the latest frame or all recorded times.")
    if _MONITOR_ONLY.intersection(options) or any(
            isinstance(options.get(k), bool) or float(options.get(k, default)) != default
            for k, default in (("layerCount", 1), ("dirX", 1), ("dirY", 0), ("dirZ", 0))):
        raise ValueError("Use the fixed forward report with its original ten seeds and no layer settings.")
    tokens = qc.words(options.get("fields")) or ["SU2:Velocity:"]
    if "p" in tokens:
        raise ValueError("Choose the native Pressure field or clear Fields to sample Velocity.")
    return quantity_times.region(window, options), tokens


def _plan(region, tokens, series):
    mode = "each recorded time" if series else "latest frame"
    return (f"SU2 8.6.0 · {region} · {mode}\nForward Velocity · ten seeds from (0,0,0) to (1,0,0)"
            f"\nFive substeps per cell · 10000 steps maximum · {', '.join(tokens)}")


def preview(window, options):
    from su2flow_ui.services.results_api import _quantity as qc
    try:
        return _plan(*_settings(window, options), qc.flag(options.get("overTime")))
    except _ERRORS as exc:
        return str(exc)


def _velocity(grid, dim):
    data = grid.GetPointData()
    vector = data.GetArray("Velocity")
    made = None
    if vector is None and not data.HasArray("Velocity_x"):
        from .graphic_vectors import velocity_of
        made = velocity_of(grid)
    if made is not None:
        values = np.nan_to_num(made, nan=0.0, posinf=np.inf, neginf=-np.inf)     # no density: a line ends
    elif vector is None:
        # A planar export can include zero padding. Validate any supplied Z
        # exactly as for a packed vector instead of silently projecting it.
        axes = "xyz" if data.HasArray("Velocity_z") else "xyz"[:dim]
        components = [data.GetArray("Velocity_" + k) for k in axes]
        if any(c is None or c.GetNumberOfComponents() != 1
               or c.GetNumberOfTuples() != grid.GetNumberOfPoints() for c in components):
            raise ValueError("Load Velocity. Request PRIMITIVE in VOLUME_OUTPUT.")
        values = np.column_stack([vtk_to_numpy(c) for c in components])
    else:
        values = vtk_to_numpy(vector)
    if (values.ndim != 2 or values.shape[0] != grid.GetNumberOfPoints()
            or values.shape[1] not in (dim, 3) or not np.isfinite(values).all()):
        raise ValueError("Use a finite Velocity vector at every mesh vertex.")
    if values.shape[1] == 2:
        values = np.column_stack((values, np.zeros(len(values))))
    if dim == 2 and np.any(values[:, 2]):
        raise ValueError("A planar mesh requires in-plane Velocity for this report.")
    return values.astype(float, copy=False)


def require_velocity(grid, dim):
    """The refusals of ``_velocity`` without its values. An unchanged grid is walked once."""
    state = grid.GetMTime(), dim
    if getattr(grid, "_velocity_sound", None) != state:
        _velocity(grid, dim)
        grid._velocity_sound = state     # VTK grids cannot be keys


def _samples(grid, tokens, velocity):
    names, sources = [], []
    for token in tokens:
        if token in ("U", "Velocity", "SU2:Velocity:"):
            names.extend(["Velocity X", "Velocity Y", "Velocity Z"])
            sources.append((velocity, None))
        else:
            array, component, label = quantity_point.resolve_field(grid, token)
            if array.GetName().startswith(quantity_layer._EXCLUDED):
                raise ValueError("Choose a volume field without boundary padding or point IDs.")
            names.append(label)
            sources.append((vtk_to_numpy(array), component))
    if len(set(_COLUMNS + names)) != len(_COLUMNS) + len(names):
        raise ValueError("Choose distinct streamline fields and components.")
    return names, sources


def _values(sources, ids, weights):
    samples = []
    for data, part in sources:
        value = weights @ data[ids]
        if part == "MAGNITUDE":
            value = np.linalg.norm(value)
        elif part is not None:
            value = value[part]
        samples.extend(np.atleast_1d(value).tolist())
    if not np.isfinite(samples).all():
        raise ValueError("A selected field contains non-finite track samples.")
    return samples


class _Domain:
    """Walk convex linear cells by clipping each forward ray to its first exit."""
    def __init__(self, grid):
        if not grid.GetNumberOfCells() or not grid.IsA("vtkUnstructuredGrid"):
            raise ValueError("Load a connected volume mesh.")
        self.dim = grid.GetCell(0).GetCellDimension()
        if self.dim not in (2, 3):
            raise ValueError("Use a two- or three-dimensional mesh.")
        for attrs in (grid.GetCellData(), grid.GetPointData()):
            ghost = attrs.GetArray("vtkGhostType")
            if ghost is not None and vtk_to_numpy(ghost).any():
                raise ValueError("Merge duplicate or hidden elements before tracing.")
        self.grid = grid
        self.velocity = _velocity(grid, self.dim)
        self.locator = vtkStaticCellLocator()
        self.locator.SetDataSet(grid)
        self.locator.BuildLocator()
        self.tol = 128 * math.ulp(max(grid.GetLength(), *map(abs, grid.GetBounds())))
        self.geometry = {}

    def _cell(self, index):
        if index in self.geometry:
            return self.geometry[index]
        cell = self.grid.GetCell(index)
        if cell.GetCellType() not in ((5, 9) if self.dim == 2 else (10, 12, 13, 14)):
            raise ValueError("Streamlines require linear triangles, quads, tets, hexes, prisms or pyramids.")
        ids = np.array([cell.GetPointId(i) for i in range(cell.GetNumberOfPoints())])
        points = vtk_to_numpy(cell.GetPoints().GetData()).astype(float)
        if not np.isfinite(points).all() or (self.dim == 2 and np.any(points[:, 2] != 0)):
            raise ValueError("Use finite mesh coordinates and z=0 in 2D.")
        center = points.mean(axis=0)
        origins, normals = [], []
        count = cell.GetNumberOfEdges() if self.dim == 2 else cell.GetNumberOfFaces()
        for i in range(count):
            face = cell.GetEdge(i) if self.dim == 2 else cell.GetFace(i)
            p = vtk_to_numpy(face.GetPoints().GetData()).astype(float)
            normal = np.cross(p[1] - p[0], [0, 0, 1] if self.dim == 2 else p[2] - p[0])
            length = np.linalg.norm(normal)
            if length == 0:
                raise ValueError("A streamline encountered a degenerate cell face.")
            normal /= length
            if normal @ (center - p[0]) > 0:
                normal *= -1
            if (np.max(abs((p - p[0]) @ normal)) > self.tol
                    or np.max((points - p[0]) @ normal) > self.tol
                    or (p[0] - center) @ normal <= self.tol):
                raise ValueError("Streamlines require convex cells with planar faces.")
            origins.append(p[0])
            normals.append(normal)
        self.geometry[index] = ids, np.array(origins), np.array(normals)
        return self.geometry[index]

    def _candidates(self, position, previous):
        if previous is not None:
            yield previous
        bounds = np.column_stack((position - self.tol, position + self.tol)).ravel()
        nearby = vtkIdList()
        self.locator.FindCellsWithinBounds(bounds, nearby)
        for i in range(nearby.GetNumberOfIds()):
            index = nearby.GetId(i)
            if index != previous:
                yield index

    def sample(self, position, previous):
        boundary = None
        for index in self._candidates(position, previous):
            cell = self.grid.GetCell(index)
            distance = reference(0.)
            weights = [0.] * cell.GetNumberOfPoints()
            inside = cell.EvaluatePosition(position, [0.] * 3, reference(0), [0.] * 3, distance, weights)
            if (inside < 0 or not 0 <= float(distance) <= self.tol**2 or min(weights) < -1e-10
                    or max(weights) > 1 + 1e-10 or not math.isclose(sum(weights), 1., abs_tol=1e-10)):
                continue
            ids, origins, normals = self._cell(index)
            if previous is not None and previous != index and not np.intersect1d(
                    ids, self._cell(previous)[0]).size:
                continue
            gap = np.einsum("ij,ij->i", origins - position, normals)
            if min(gap) < -self.tol:
                continue
            weights = np.asarray(weights)
            velocity = weights @ self.velocity[ids]
            speed = math.hypot(*velocity)
            direction = velocity / speed if speed > 1e-15 else np.zeros(3)
            dot = normals @ direction
            forward = dot > 1e-14
            reach = float(np.min(gap[forward] / dot[forward])) if forward.any() else 0.
            sample = index, ids, weights, direction, speed, reach
            if reach > self.tol:
                return sample
            if boundary is None:
                boundary = sample
        return boundary

    def trace(self, index, seed, sources):
        position = np.array(seed)
        previous = None
        age = 0.
        rows = []
        for step in range(_LIFETIME):
            sample = self.sample(position, previous)
            if sample is None:
                if previous is None:
                    return [], "outside"
                raise ValueError("Cannot locate a streamline step inside the mesh.")
            previous, ids, weights, direction, speed, reach = sample
            rows.append([index, step, *position.tolist(), age, *_values(sources, ids, weights)])
            if speed <= 1e-15:
                return rows, "stagnation"
            if reach <= self.tol:
                return rows, "boundary"
            phase = step % _SUBCYCLES
            if phase == 0:
                stride = reach / _SUBCYCLES
            distance = reach if phase == _SUBCYCLES - 1 else min(stride, reach)
            position += distance * direction
            age += distance / speed
            if not np.isfinite(age):
                raise ValueError("Streamline age exceeds the numeric range.")
        return rows, "lifetime"


def availability(window):
    try:
        region = quantity_times.region(window, {})
        _, blocks = quantity_times.frames(window, {"timeMode": "latest"})[0]
        domain = _Domain(blocks[region]["internalMesh"].dataSet)
        for seed in _SEEDS:
            sample = domain.sample(np.array(seed), None)
            if sample is not None and sample[-1] > domain.tol:
                return {}
        raise ValueError("No moving seed on the fixed line from (0,0,0) to (1,0,0).")
    except _ERRORS as exc:
        return {_KEY: str(exc)}


def compute(window, options, *, overTime=False):
    from su2flow_ui.services.results_api import _quantity as qc
    try:
        region, tokens = _settings(window, options)
        if type(overTime) is not bool:
            raise ValueError("Choose a boolean over-time setting.")
        frames = quantity_times.frames(window, {"timeMode": "latest"}, overTime=overTime)
        notes = ["Each frame is integrated independently using native point shape functions.",
                 "Age integrates mesh distance divided by native speed. It is not a fluid-age field.",
                 "Tracks stop at the zone boundary. Periodic and interface crossing are unavailable."]
        series, labels = [], None
        for stamp, blocks in frames:
            domain = _Domain(blocks[region]["internalMesh"].dataSet)
            names, sources = _samples(domain.grid, tokens, domain.velocity)
            if labels is not None and labels != names:
                raise ValueError("Streamline fields changed across frames.")
            labels = names
            rows, stops = [], defaultdict(list)
            for index, seed in enumerate(_SEEDS):
                track, reason = domain.trace(index, seed, sources)
                stops[reason].append(index)
                if len(track) > 1:
                    rows.extend(track)
            if not rows:
                raise ValueError("The fixed line has no moving tracks. Check seed locations and Velocity.")
            time = None if stamp is None else float(stamp)
            notes.append(f"{stamp or 'steady'} · termination by seed ID · " +
                         ", ".join(f"{key} {value}" for key, value in stops.items()))
            if overTime:
                series.extend([[time, *row] for row in rows])
        count = len({row[0] for row in rows})
        result = qc.QuantityResult("functionObject", [*_COLUMNS, *names], [""] * (6 + len(names)), rows,
            time=time, summary=f"{region} · {count} moving tracks · {len(rows)} samples",
            lastValue=f"{count} moving tracks · {len(rows)} samples", notes=notes,
            preview=_plan(region, tokens, overTime))
        result.computedOverTime = overTime
        quantity_field_units.columns(qc, window, result, domain.grid, ["", "", "m", "m", "m", "s"], tokens, region)
        if overTime:
            result.seriesHeaders = ["Time", *result.headers]
            result.seriesUnits = ["s", *result.units]
            result.series = quantity_field_units.scaled(result, series, profile=True)
        return result
    except _ERRORS as exc:
        raise qc.QuantityRefusal(str(exc)) from exc


def polydata(result):
    """Build independent VTK polylines for the displayed frame without file writes."""
    if result.headers[:6] != _COLUMNS or not result.rows:
        raise ValueError("Expected a computed streamline profile.")
    table = np.asarray(result.rows, dtype=float)
    data = vtkPolyData()
    points = vtkPoints()
    points.SetData(numpy_to_vtk(np.ascontiguousarray(table[:, 2:5]), deep=True))
    data.SetPoints(points)
    lines = vtkCellArray()
    for seed in np.unique(table[:, 0]):
        group = np.flatnonzero(table[:, 0] == seed)
        lines.InsertNextCell(len(group))
        for point in group:
            lines.InsertCellPoint(int(point))
    data.SetLines(lines)
    attrs = data.GetPointData()
    for i, name in enumerate(result.headers):
        if i not in (2, 3, 4):
            array = numpy_to_vtk(np.ascontiguousarray(table[:, i]), deep=True)
            array.SetName(name)
            attrs.AddArray(array)
    if all("Velocity " + axis in result.headers for axis in "XYZ"):
        values = table[:, [result.headers.index("Velocity " + axis) for axis in "XYZ"]]
        vectors = numpy_to_vtk(np.ascontiguousarray(values), deep=True)
        vectors.SetName("Velocity")
        attrs.SetVectors(vectors)
    return data
