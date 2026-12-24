"""Structured SU2 8.6 RECTANGLE/BOX DG samples and native volume subdivisions."""

import numpy as np

XYZ = "SU2 tensor DG coordinates"
SAMPLES = "SU2 tensor DG field "


def side(count, cells, dim):
    for n in (3, 4, 5, 6):
        if count == cells * n**dim:
            return n
    raise ValueError("Expected linear corner data or a rectangular DG layout of degree 2 through 5.")


def corner_offsets(n, dim):
    a = (n - 1) * np.array([0, 1, n + 1, n], dtype=np.int64)
    return a if dim == 2 else np.r_[a, a + n * n * (n - 1)]


def extract(zone, columns, corners):
    from .dg_results import _summary, PREFIX

    dim = zone.ndime
    count = len(zone.elements)
    if getattr(zone, "su2_fem_degrees", None) or (dim == 2 and any(cell[0] == 5 for cell in zone.elements)) or (
        dim == 3 and count and any(cell[0] != 12 for cell in zone.elements)
    ):
        from .dg_affine import extract as affine

        return affine(zone, columns, corners)
    xyz = np.column_stack([columns[k] for k in "xyz"[:dim]])
    n = side(len(xyz), count, dim)
    if not count or any(cell[0] != (9 if dim == 2 else 12) for cell in zone.elements):
        raise ValueError("Higher-order display needs volume cells of a supported shape.")
    if not np.isfinite(xyz).all():
        raise ValueError("Nonfinite DG coordinates.")
    width = n**dim
    blocks = xyz.reshape(count, width, dim)
    lower = blocks.min(axis=1, keepdims=True)
    span = blocks.max(axis=1, keepdims=True) - lower
    # Require resolvable cells and all tensor locations exactly once, without
    # snapping interior points to a neighboring element or inferring values.
    tol = max(float(np.max(np.ptp(xyz, axis=0))), 1e-12) * 1e-9
    if np.any(span <= 2 * (n - 1) * tol):
        raise ValueError("Ambiguous DG grid spacing.")
    offsets = (blocks - lower) / span * (n - 1)
    indices = np.rint(offsets).astype(np.int64)
    if np.any(np.abs(offsets - indices) * span / (n - 1) > tol):
        from .dg_affine import extract as affine

        return affine(zone, columns, corners)
    local = indices @ (n ** np.arange(dim))
    if not np.all(np.sort(local, axis=1) == np.arange(width)):
        raise ValueError("Missing or duplicate DG tensor samples.")
    order = np.argsort(local, axis=1) + np.arange(count)[:, None] * width
    ends = order[:, corner_offsets(n, dim)].ravel()
    for key, values in columns.items():
        if len(values) != len(xyz) or not np.isfinite(values).all():
            raise ValueError("Incomplete or nonfinite DG data for " + key)
    # Reuse the same element-by-element connectivity checks and corner order
    # as linear data for all shared vertex summaries and element probes.
    selected = {k: np.asarray(v)[ends] for k, v in columns.items()}
    summary = _summary(zone, selected, corners=corners)
    if corners is not None:
        coords = np.zeros((len(xyz), 3))
        coords[:, :dim] = xyz[order.ravel()]
        corners[XYZ] = coords
        for key, values in columns.items():
            if PREFIX + key in corners:
                corners[SAMPLES + PREFIX + key] = np.asarray(values)[order.ravel()]
    return summary


def grid(data, key):
    from . import dg_affine
    from vtk.util.numpy_support import numpy_to_vtkIdTypeArray
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkCommonDataModel import vtkCellArray

    cells = data.GetNumberOfCells()
    kind = data.GetCellType(0)
    xyz = data.GetFieldData().GetArray(XYZ)
    values = data.GetFieldData().GetArray(SAMPLES + key)
    if (
        values is None
        or values.GetNumberOfTuples() != xyz.GetNumberOfTuples()
        or xyz.GetNumberOfComponents() != 3
    ):
        raise ValueError("Incomplete DG tensor field.")
    if data.GetFieldData().HasArray(dg_affine.TYPES):
        kind, split = dg_affine.display_cells(data, xyz.GetNumberOfTuples())
    else:
        dim = {9: 2, 12: 3}[kind]
        n = side(xyz.GetNumberOfTuples(), cells, dim)
        strides = n ** np.arange(dim)
        starts = np.indices((n - 1,) * dim).reshape(dim, -1)[::-1].T @ strides
        starts = (np.arange(cells)[:, None] * n**dim + starts).ravel()
        ids = starts[:, None] + corner_offsets(n, dim) // (n - 1)
        split = vtkCellArray()
        split.SetData(
            numpy_to_vtkIdTypeArray(np.arange(0, ids.size + 1, 2**dim, dtype=np.int64), deep=True),
            numpy_to_vtkIdTypeArray(ids.astype(np.int64, copy=False).ravel(), deep=True),
        )
    points = vtkPoints()
    points.SetData(xyz)
    result = data.NewInstance()
    result.SetPoints(points)
    result.SetCells(kind, split)
    array = values.NewInstance()
    array.ShallowCopy(values)
    array.SetName(key)
    result.GetPointData().AddArray(array)
    return result
