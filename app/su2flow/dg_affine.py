"""Match complete SU2 DG restart blocks on affine elements."""

import numpy as np
from su2flow.late_imports import cKDTree

TYPES = "SU2 affine DG subcell types"
IDS = "SU2 affine DG subcell nodes"


def lattice(kind, p):
    """Reference coordinates and SU2's linear display subcells in row order."""
    coords = []
    cells = []
    for j in range(p + 1):
        length = p + 1 - j if kind == 5 else p + 1
        start = len(coords)
        coords.extend((i / p, j / p) for i in range(length))
        if j == p:
            break
        for i in range(start, start + length - 1):
            top = i + length
            if kind == 9:
                cells.append((i, i + 1, top + 1, top))
            else:
                cells.append((i, i + 1, top))
                if i < start + length - 2:
                    cells.append((top, i + 1, top + 1))
    return np.asarray(coords), np.asarray(cells)


def extract(zone, columns, corners):
    from .dg_results import PREFIX, _summary
    from .dg_tensor import XYZ, SAMPLES

    dim = zone.ndime
    xy = np.column_stack([columns[k] for k in "xyz"[:dim]])
    for key, values in columns.items():
        if len(values) != len(xy) or not np.isfinite(values).all():
            raise ValueError("Incomplete or nonfinite DG data for " + key)
    points = np.asarray(zone.points, dtype=float)[:, :dim]
    kinds = {e[0] for e in zone.elements}
    if dim == 3 and kinds and kinds.issubset({10, 12, 13, 14}):
        from .dg_volume import groups as reference, basis
    elif dim == 2 and kinds and kinds.issubset({5, 9}):

        def reference(kind, p):
            coords, split = lattice(kind, p)
            return coords, [(kind, split)]

    else:
        raise ValueError("Expected 2D triangles or quads, or tetrahedra, hexes, prisms and pyramids.")
    degrees = getattr(zone, "su2_fem_degrees", None)
    if degrees is not None:
        # Element IDs follow the native mesh. Restart blocks can be reordered,
        # so match each solution degree by its mesh corners, never by stream index.
        assigned = {tuple(sorted(e[1:])): p for e, p in zip(zone.elements, degrees, strict=True)}
        layouts = {(e[0], p) for e, p in zip(zone.elements, degrees, strict=True)}
        templates = {(k, p): reference(k, p) for k, p in sorted(layouts)}
    else:
        counts = {kind: sum(e[0] == kind for e in zone.elements) for kind in kinds}
        for degree in range(2, 6):
            templates = {(k, degree): reference(k, degree) for k in kinds}
            if sum(counts[k] * len(templates[k, degree][0]) for k in kinds) == len(xy):
                break
        else:
            raise ValueError("Expected linear corner data or a uniform DG degree from 2 through 5.")
    tol = max(np.ptp(points, axis=0).max(), 1e-12) * 1.0e-9
    distances, ids = cKDTree(points).query(xy, k=2)
    if np.any(distances[:, 1] <= tol):
        raise ValueError("Ambiguous DG vertex coordinates.")
    is_corner = distances[:, 0] <= tol
    remaining = {tuple(sorted(e[1:])): e for e in zone.elements}
    if len(remaining) != len(zone.elements):
        raise ValueError("Duplicate DG cells.")
    start = 0
    ends = []
    cells = []
    types = []
    while start < len(xy):
        matches = []
        for (kind, degree), (coords, subs) in templates.items():
            stop = start + len(coords)
            if stop > len(xy):
                continue
            hits = ids[start:stop, 0][is_corner[start:stop]]
            key = tuple(sorted(hits))
            cell = remaining.get(key)
            if cell is None or cell[0] != kind or (degrees is not None and assigned[key] != degree):
                continue
            vertices = points[list(cell[1:])]
            if dim == 3:
                matrix = basis(kind, vertices, tol * degree)
            else:
                a = vertices[1] - vertices[0]
                b = vertices[-1] - vertices[0]
                cross = a[0] * b[1] - a[1] * b[0]
                if cross <= tol * degree * max(np.linalg.norm(a), np.linalg.norm(b)):
                    continue
                if kind == 9 and np.linalg.norm(vertices[0] + a + b - vertices[2]) > tol:
                    continue
                matrix = np.stack((a, b))
            # Expected positions are used only for matching. The actual display
            # points and scalar values are taken unchanged from the restart.
            expected = vertices[0] + coords @ matrix
            distance, nearest = cKDTree(xy[start:stop]).query(expected, k=2)
            if (
                np.any(distance[:, 0] > tol)
                or np.any(distance[:, 1] <= tol)
                or len(np.unique(nearest[:, 0])) != len(coords)
            ):
                continue
            matches.append((key, kind, stop, nearest[:, 0] + start, subs))
        if len(matches) != 1:
            raise ValueError("Missing, ambiguous or non-affine DG element samples.")
        key, kind, stop, order, subs = matches[0]
        remaining.pop(key)
        ends.extend((np.flatnonzero(is_corner[start:stop]) + start).tolist())
        if corners is not None:
            for shape, split in subs:
                cells.append(order[split].ravel())
                types.extend([shape] * len(split))
        start = stop
    if remaining:
        raise ValueError("Missing DG elements.")
    selected = {k: np.asarray(v)[ends] for k, v in columns.items()}
    summary = _summary(zone, selected, corners=corners)
    if corners is not None:
        corners[XYZ] = xy if dim == 3 else np.column_stack([xy, np.zeros(len(xy))])
        corners[TYPES] = np.asarray(types, dtype=np.uint8)
        corners[IDS] = np.concatenate(cells).astype(np.int64, copy=False)
        for key, values in columns.items():
            if PREFIX + key in corners:
                corners[SAMPLES + PREFIX + key] = np.asarray(values)
    return summary


def display_cells(data, count):
    from vtk.util.numpy_support import vtk_to_numpy, numpy_to_vtkIdTypeArray
    from vtkmodules.vtkCommonDataModel import vtkCellArray

    kinds = data.GetFieldData().GetArray(TYPES)
    tags = vtk_to_numpy(kinds)
    ids = vtk_to_numpy(data.GetFieldData().GetArray(IDS))
    sizes = np.zeros(256, dtype=np.int64)
    sizes[[5, 9, 10, 12, 13, 14]] = 3, 4, 4, 8, 6, 5
    offsets = np.r_[0, np.cumsum(sizes[tags], dtype=np.int64)]
    if (
        not np.isin(tags, [5, 9, 10, 12, 13, 14]).all()
        or offsets[-1] != len(ids)
        or np.any(ids < 0)
        or np.any(ids >= count)
    ):
        raise ValueError("Invalid DG subdivision connectivity.")
    split = vtkCellArray()
    split.SetData(numpy_to_vtkIdTypeArray(offsets, deep=True), numpy_to_vtkIdTypeArray(ids, deep=True))
    return kinds, split
