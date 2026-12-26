"""Validate SU2 curve inputs at the original table, file and command boundaries."""

import csv
from functools import wraps
from pathlib import Path
import re

import numpy as np

from su2flow_ui.services.results_api import plots
from .boundary_names import shown

POINTS = "results.plots.curve.points"


def _coordinate(value, row, axis):
    errors = []
    try:
        ok, v = plots._float_value("points", value, errors)
    except OverflowError:
        ok = False
    if not ok:
        raise ValueError(f"Point {row}, {axis}. Enter one finite number.")
    return v


def _rows(points):
    if not isinstance(points, (list, tuple)) or len(points) < 2:
        raise ValueError("Supply at least two curve points.")
    checked = []
    for row, values in enumerate(points, 1):
        if not isinstance(values, (list, tuple)) or len(values) != 3:
            raise ValueError(f"Point {row} requires separate X, Y and Z coordinates.")
        checked.append(tuple(_coordinate(v, row, axis) for axis, v in zip("XYZ", values)))
    if all(p == checked[0] for p in checked):
        raise ValueError("The curve points coincide.")
    return checked


def read_points(path):
    """Read a consistent XY or XYZ file. Never shorten a malformed curve."""
    file = Path(path)
    points = []
    width = None
    header = False
    with file.open(encoding="utf-8-sig") as stream:
        for line_no, line in enumerate(stream, 1):
            text = line.strip()
            if not text or text[0] in "#/%":
                continue
            if text.startswith("(") and text.endswith(")"):
                text = text[1:-1].strip()
            delimiter = "," if "," in text else ";" if ";" in text else None
            try:
                fields = (
                    next(csv.reader([text], delimiter=delimiter, skipinitialspace=True, strict=True))
                    if delimiter
                    else text.split()
                )
                if (
                    not points
                    and not header
                    and fields
                    and all(
                        re.match(r"^[a-zA-Z]", s.strip())
                        and s.strip().casefold() not in {"nan", "inf", "infinity"}
                        for s in fields
                    )
                ):
                    header = True
                    if delimiter and len(fields) >= 2:
                        width = min(3, len(fields))
                    continue
                if len(fields) < 2:
                    raise ValueError("Expected X, Y and optional Z.")
                if width is None:
                    width = min(3, len(fields))
                if min(3, len(fields)) != width:
                    raise ValueError("Use the same XY or XYZ columns on every row.")
                coords = [_coordinate(v, len(points) + 1, axis) for axis, v in zip("XYZ", fields)]
                if len(coords) == 2:
                    coords.append(0.0)
                points.append(tuple(coords))
            except (ValueError, csv.Error) as exc:
                raise ValueError(f"{file.name}, line {line_no}. {exc}") from exc
    return _rows(points)


def install():
    from PySide6.QtWidgets import QStyledItemDelegate, QToolTip
    from su2flow_ui.base.plot import plot_builder, plot_paths
    from su2flow_ui.view.results.plots import plots_page as pp
    from . import plot_pathline

    cls = pp.CurveTab
    init = cls.__init__
    if getattr(init, "su2_curve", False):
        return
    original = plot_paths.curvePoints
    stl = plot_builder.pointsFromStlEdge
    original_control = pp.PlotEditorCommandHost.controlSet

    class CoordinateDelegate(QStyledItemDelegate):
        def helpEvent(self, event, view, option, index):
            if index.isValid() and index.data():
                QToolTip.showText(event.globalPos(), str(index.data()), view)
                return True
            return super().helpEvent(event, view, option, index)

    @wraps(init)
    def setup(tab, *args, **kwargs):
        init(tab, *args, **kwargs)
        header = tab._table.horizontalHeader()
        header.setDefaultSectionSize(70)
        header.setStretchLastSection(True)
        tab._table.setItemDelegate(CoordinateDelegate(tab._table))
        tab._length.setWordWrap(True)
        tab._shape.currentIndexChanged.connect(tab._updateLength)
        tab._n.valueChanged.connect(tab._updateLength)

    def points_text(tab):
        table = tab._table
        rows = []
        for r in range(table.rowCount()):
            values = []
            for c, axis in enumerate("XYZ"):
                item = table.item(r, c)
                v = _coordinate(item.text() if item else "", r + 1, axis)
                values.append(repr(v))
            rows.append(",".join(values))
        return ";".join(rows)

    def length(tab):
        if tab._table.signalsBlocked():
            return  # The original setPoints refreshes again after its last row.
        try:
            value = tab.pathPoints()[1][-1]
            tab._length.setText(f"{value:.10g}")
            tab._length.setToolTip(f"{value:.17g}")
        except ValueError as exc:
            tab._length.setText(shown(exc))
            tab._length.setToolTip(str(exc))

    @wraps(original)
    def curve(points, shape="spline", n=200):
        coords = np.asarray(points, dtype=float)
        if coords.ndim != 2 or coords.shape[1] != 3 or not np.isfinite(coords).all():
            raise ValueError("Supply finite XYZ coordinates for each curve point.")
        if len(coords) < 2 or np.all(coords == coords[0]):
            raise ValueError("Use at least two distinct curve points.")
        with np.errstate(over="ignore", invalid="ignore"):
            if shape == "arc":
                # The classic collinearity threshold assumes unit-scale coordinates.
                offset = coords - coords[0]
                span = np.abs(offset).max()
                sampled, _ = original(offset / span, shape, n)
                sampled = sampled * span + coords[0]
                sampled[[0, -1]] = coords[[0, -1]]
                distances = plot_paths._cumulative(sampled)
            else:
                sampled, distances = original(coords, shape, n)
        if not np.isfinite(sampled).all() or not np.isfinite(distances).all() or distances[-1] <= 0:
            raise ValueError("The curve length is outside the supported numeric range.")
        return sampled, distances

    @wraps(stl)
    def edge(*args, **kwargs):
        return _rows(stl(*args, **kwargs))

    @wraps(original_control)
    def assign(host, control, value, kind=None):
        if control == POINTS:
            try:
                value = [list(row) for row in _rows(value)]
            except ValueError as exc:
                raise pp._plotBad("value", "malformed_cell", str(exc)) from exc
        return original_control(host, control, value, kind)

    setup.su2_curve = True
    cls.__init__ = setup
    cls.pointsText = points_text
    cls._updateLength = length
    pp.PlotEditorCommandHost.controlSet = assign
    plot_builder.pointsFromCsv = read_points
    plot_builder.pointsFromStlEdge = edge
    plot_paths.curvePoints = curve
    _install_probe()
    plot_pathline.install()


def _install_probe():
    """Override VTK's automatic tolerance where 1.1.7 probes a held volume."""
    from su2flow_ui.volume_ops import number_ops

    original = number_ops.probeArrays
    if getattr(original, "su2_strict", False):
        return

    @wraps(original)
    def probe_arrays(grid, pts):
        if not grid.IsA("vtkUnstructuredGrid"):
            return original(grid, pts)

        from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
        from vtkmodules.vtkCommonCore import vtkPoints
        from vtkmodules.vtkCommonDataModel import vtkPolyData
        from vtkmodules.vtkFiltersCore import vtkProbeFilter

        pts = np.ascontiguousarray(np.asarray(pts, dtype=float))
        vertices = vtkPoints()
        vertices.SetData(numpy_to_vtk(pts, deep=True))
        path = vtkPolyData()
        path.SetPoints(vertices)
        probe = vtkProbeFilter()
        # VTK 9.7's automatic tolerance can extrapolate an adjacent cell's field.
        probe.ComputeToleranceOff()
        probe.SetTolerance(0.0)
        probe.SetInputData(path)
        source, key = _probe_source(grid)
        probe.SetSourceData(source)
        probe.Update()
        data = probe.GetOutput().GetPointData()
        valid = vtk_to_numpy(data.GetArray("vtkValidPointMask")).astype(bool)
        if key is not None:
            _check_tetra(grid, pts, data, key, valid)
        _on_the_wall(grid, pts, data, valid)
        names = [data.GetArrayName(i) for i in range(data.GetNumberOfArrays())]
        return valid, [(name, vtk_to_numpy(data.GetArray(i))) for i, name in enumerate(names)
                       if name not in ("vtkValidPointMask", key)]

    probe_arrays.su2_strict = True
    number_ops.probeArrays = probe_arrays


WALL = 1e-6     # of the model size: a point this near lies on the wall


def _on_the_wall(grid, pts, data, valid):
    """A point that round-off left just outside takes the value of the nearest point of the model, nothing beyond."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.util.vtkConstants import VTK_TETRA
    from vtkmodules.vtkCommonCore import reference
    from vtkmodules.vtkCommonDataModel import vtkDataSetAttributes, vtkGenericCell, vtkStaticCellLocator

    near = WALL * grid.GetLength()
    box = np.array(grid.GetBounds()).reshape(3, 2)
    left = np.flatnonzero(~valid & (pts >= box[:, 0] - near).all(axis=1) & (pts <= box[:, 1] + near).all(axis=1))
    if not len(left) or not near > 0:
        return
    locator = vtkStaticCellLocator()
    locator.SetDataSet(grid)
    locator.BuildLocator()
    ghosts = grid.GetCellGhostArray()
    skip = vtkDataSetAttributes.HIDDENCELL | vtkDataSetAttributes.DUPLICATECELL
    cell = vtkGenericCell()
    for i in left:
        spot, index, sub, distance = [0.0] * 3, reference(0), reference(0), reference(0.0)
        if not locator.FindClosestPointWithinRadius(pts[i].tolist(), near, spot, cell, index, sub, distance):
            continue
        index = int(index)
        if ghosts and int(ghosts.GetValue(index)) & skip:
            continue
        weights = [0.0] * cell.GetNumberOfPoints()
        cell.EvaluatePosition(spot, [0.0] * 3, reference(0), [0.0] * 3, reference(0.0), weights)
        weights = np.clip(weights, 0, None)
        if not weights.sum() > 0:
            continue
        weights /= weights.sum()
        ids = [cell.GetPointId(k) for k in range(len(weights))]
        if cell.GetCellType() == VTK_TETRA:     # VTK also takes points a little beyond a tetrahedron
            corners = np.array([cell.GetPoints().GetPoint(k) for k in range(len(weights))])
            if np.linalg.norm(weights @ corners - pts[i]) > near:
                continue
        for k in range(data.GetNumberOfArrays()):
            name = data.GetArrayName(k)
            field = grid.GetPointData().GetArray(name)
            if field is not None:
                vtk_to_numpy(data.GetArray(k))[i] = np.dot(weights, vtk_to_numpy(field)[ids])
            elif (field := grid.GetCellData().GetArray(name)) is not None:
                vtk_to_numpy(data.GetArray(k))[i] = vtk_to_numpy(field)[index]
        valid[i] = True


def _probe_source(grid):
    """Tag sampled cell IDs on a private shallow copy only when tetrahedra occur."""
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    from vtkmodules.util.vtkConstants import VTK_TETRA

    if VTK_TETRA not in vtk_to_numpy(grid.GetDistinctCellTypesArray()):
        return grid, None
    tagged = grid.NewInstance()
    tagged.ShallowCopy(grid)
    key = "_su2_probe_cell"
    while tagged.GetPointData().HasArray(key) or tagged.GetCellData().HasArray(key):
        key += "_"
    ids = numpy_to_vtk(np.arange(grid.GetNumberOfCells(), dtype=np.int64))
    ids.SetName(key)
    tagged.GetCellData().AddArray(ids)
    return tagged, key


def _inside_weights(cell, point):
    """Use VTK shape functions, excluding extrapolation on *linear* tetrahedra."""
    from vtkmodules.vtkCommonCore import reference
    from vtkmodules.util.vtkConstants import VTK_TETRA

    weights = [0.0] * cell.GetNumberOfPoints()
    distance = reference(0.0)
    if cell.EvaluatePosition(point, [0.0] * 3, reference(0), [0.0] * 3, distance, weights) != 1:
        return None
    if cell.GetCellType() == VTK_TETRA and min(weights) < -64 * np.finfo(float).eps:
        return None
    if distance.get() != 0.0:
        return None
    return weights


def _check_tetra(grid, pts, data, key, valid):
    """VTK tetrahedra accept negative barycentric weights even at zero tolerance."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.util.vtkConstants import VTK_TETRA
    from vtkmodules.vtkCommonCore import vtkIdList
    from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator, vtkDataSetAttributes

    cells = vtk_to_numpy(data.GetArray(key))
    locator = None
    candidates = vtkIdList()
    ghosts = grid.GetCellGhostArray()
    skip = vtkDataSetAttributes.HIDDENCELL | vtkDataSetAttributes.DUPLICATECELL
    for i in np.flatnonzero(valid):
        cell_id = int(cells[i])
        if grid.GetCellType(cell_id) != VTK_TETRA:
            continue
        p = pts[i]
        if _inside_weights(grid.GetCell(cell_id), p) is not None:
            continue
        # Usually no rejected samples. Only build a second locator on demand.
        if locator is None:
            locator = vtkStaticCellLocator()
            locator.SetDataSet(grid)
            locator.BuildLocator()
        locator.FindCellsWithinBounds([p[0], p[0], p[1], p[1], p[2], p[2]], candidates)
        valid[i] = False
        for j in range(candidates.GetNumberOfIds()):
            other = candidates.GetId(j)
            if other == cell_id or (ghosts and int(ghosts.GetValue(other)) & skip):
                continue
            cell = grid.GetCell(other)
            weights = _inside_weights(cell, p)
            if weights is None:
                continue
            ids = [cell.GetPointId(k) for k in range(len(weights))]
            for k in range(data.GetNumberOfArrays()):
                name = data.GetArrayName(k)
                if name in (key, "vtkValidPointMask"):
                    continue
                result = vtk_to_numpy(data.GetArray(k))
                field = grid.GetPointData().GetArray(name)
                if field is not None:
                    result[i] = np.dot(weights, vtk_to_numpy(field)[ids])
                elif (field := grid.GetCellData().GetArray(name)) is not None:
                    result[i] = vtk_to_numpy(field)[other]
            valid[i] = True
            break
