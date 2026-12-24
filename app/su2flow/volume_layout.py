"""Verify type-grouped SU2 8.6.0 volume connectivity, preserving project IDs."""

import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy

from .cell_orientation import TESTS
from .vtk_compat import cell_types

# Change_Orientation() in Common/{src,include}/geometry/primal_grid.
FLIPS = {
    5: (2, 1, 0),
    9: (0, 3, 2, 1),
    10: (1, 0, 2, 3),
    12: (0, 3, 2, 1, 4, 7, 6, 5),
    13: (1, 0, 2, 4, 3, 5),
    14: (0, 3, 2, 1, 4),
}
VTK_ORDER = (5, 9, 10, 12, 13, 14)
CGNS_ORDER = (5, 9, 10, 14, 13, 12)


def _rows_match(kind, rows, original, points):
    changed = np.any(rows != original, axis=1)
    if not changed.any():
        return True
    old = original[changed]
    if not np.array_equal(old[:, FLIPS[kind]], rows[changed]):
        return False
    # Only accept this change if SU2 would classify every test as reversed.
    vertices = points[old]
    for test in TESTS[kind][1]:
        origin = vertices[:, test[0]]
        a = vertices[:, test[1]] - origin
        b = vertices[:, test[2]] - origin
        cross = np.cross(a, b)
        sign = (
            cross[:, 2]
            if len(test) == 3
            else np.einsum("ij,ij->i", cross, vertices[:, test[3]] - origin)
        )
        if not np.all(sign < 0):
            return False
    return True


def grouped(grid, sections, order):
    """Require each cell once in original relative order within each type."""
    types = vtk_to_numpy(cell_types(grid))
    cells = grid.GetCells()
    offsets = vtk_to_numpy(cells.GetOffsetsArray())
    ids = vtk_to_numpy(cells.GetConnectivityArray())
    coords = vtk_to_numpy(grid.GetPoints().GetData())
    counts = {k: int((types == k).sum()) for k in order}
    if sum(counts.values()) != len(types):
        return False
    cursor = 0
    prior = None
    for kind, rows in sections:
        if kind not in counts or not len(rows):
            return False
        if prior != kind:
            if prior is not None and (counts[prior] or order.index(kind) <= order.index(prior)):
                return False
            group = np.flatnonzero(types == kind)
            prior = kind
            cursor = 0
        width = len(FLIPS[kind])
        idx = group[cursor : cursor + len(rows)]
        if rows.shape != (len(idx), width) or np.any(offsets[idx + 1] - offsets[idx] != width):
            return False
        for start in range(0, len(rows), 32768):
            batch = idx[start : start + 32768]
            expected = ids[offsets[batch, None] + np.arange(width)]
            if not _rows_match(kind, rows[start : start + 32768], expected, coords):
                return False
        counts[kind] -= len(rows)
        cursor += len(rows)
    return not any(counts.values())


def vtk_numbered(path, source, coords, points, *, moving=False):
    """An SU2 nodal volume whose points are in project order, as far as its own data can tell."""
    if source.GetCellData().GetNumberOfArrays() or not np.isfinite(points).all():
        return False
    with open(path, "rb") as stream:
        first = stream.readline(256).rstrip()
        if first.startswith(b"# vtk DataFile Version "):
            if stream.readline(128).rstrip() != b"vtk output":
                return False
            encoding = stream.readline(128).rstrip()
            if encoding not in (b"ASCII", b"BINARY"):
                return False
        elif first.startswith(
            b'<VTKFile type="UnstructuredGrid" version="1.0" byte_order='
        ) and first.endswith(b'header_type="UInt64">'):
            encoding = b"BINARY"
        else:
            return False
    if moving:
        # SU2 groups cells by type. Moving coordinates cannot serve as a
        # static reference, but every cell must still match its original IDs.
        velocity = source.GetPointData().GetArray("Grid_Velocity")
        if (velocity is None or velocity.GetNumberOfComponents() not in (2, 3)
                or velocity.GetNumberOfTuples() != len(coords)
                or not np.isfinite(vtk_to_numpy(velocity)).all()):
            return False
    elif encoding == b"ASCII":
        if any(float(format(x, ".6e")) != v for x, v in zip(coords.flat, points.flat)):
            return False
    elif not np.array_equal(coords.astype(points.dtype), points):
        return False
    return True


def vtk_grouped(path, source, grid, coords, points, *, moving=False):
    """Verify a type-grouped nodal volume without importing its cell numbering."""
    if not vtk_numbered(path, source, coords, points, moving=moving):
        return False
    if len(np.unique(points, axis=0)) != len(points):
        return False
    types = vtk_to_numpy(cell_types(source))
    cells = source.GetCells()
    offsets = vtk_to_numpy(cells.GetOffsetsArray())
    ids = vtk_to_numpy(cells.GetConnectivityArray())
    sections = []
    for k in VTK_ORDER:
        count = int((types == k).sum())
        if not count:
            continue
        start = sum(len(rows) for _, rows in sections)
        end = start + count
        width = len(FLIPS[k])
        if np.any(types[start:end] != k) or np.any(np.diff(offsets[start : end + 1]) != width):
            return False
        sections.append((k, ids[offsets[start] : offsets[end]].reshape(-1, width)))
    return grouped(grid, sections, VTK_ORDER)
