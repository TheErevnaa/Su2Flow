"""Map a solution with another point or cell order onto the project mesh.

Every project point and cell must be matched exactly once. Nothing is interpolated.
"""
import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy

from core.su2_quality import FACES

from .volume_layout import FLIPS
from .vtk_compat import cell_types

ID_FIELDS = ('GlobalPointIds', 'GlobalNodeID', 'PointID')
CHANGED = ('The frame has a different mesh from the project ({}). SU2Flow does not map results across a '
           'topology change. Load the mesh written with this frame.')


def ghosts(data):
    """Points or cells that a parallel writer marks as copies or hidden."""
    array = data.GetArray('vtkGhostType')
    count = data.GetNumberOfTuples()
    if array is None:
        return np.zeros(count, dtype=bool)
    return (vtk_to_numpy(array).astype(np.uint8) & 3) != 0


def point_ids(coords, points, ids=None, moving=False):
    """Project point index of every source point."""
    count = len(coords)
    if ids is not None:
        ids = np.asarray(ids)
        whole = ids.astype(np.int64)
        if not np.array_equal(ids, whole) or whole.min() < 0 or whole.max() >= count:
            raise ValueError(CHANGED.format('point IDs outside the mesh'))
    if moving:
        if ids is None:
            raise ValueError('Moving partitioned frames need GlobalPointIds or PointID. '
                             'Coordinates cannot identify a moved point.')
        return whole
    tol = max(float(np.ptp(coords, axis=0).max()), 1e-300) * 2e-6
    if ids is None:
        from scipy.spatial import cKDTree
        tree = cKDTree(coords)
        near, found = tree.query(points, k=min(2, count))
        near, found = near.reshape(len(points), -1), found.reshape(len(points), -1)
        scale = tol + 2e-6 * np.linalg.norm(points, axis=1)
        if (near[:, 0] > scale).any():
            raise ValueError(CHANGED.format(f'{int((near[:, 0] > scale).sum())} points have no match'))
        exact = near[:, 0] == 0
        if near.shape[1] > 1:
            # Coincident or nearly coincident project points cannot be told apart.
            clash = np.where(exact, near[:, 1] == 0, near[:, 1] <= 4 * np.maximum(near[:, 0], 1e-7 * scale))
            if clash.any():
                raise ValueError(f'{int(clash.sum())} coordinates match several mesh points. '
                                 'Export GlobalPointIds or PointID with the solution.')
        return found[:, 0]
    if not np.allclose(points, coords[whole], rtol=2e-6, atol=tol):
        raise ValueError(CHANGED.format('coordinates disagree with the point IDs'))
    return whole


def _edges(kind, rows):
    pairs = sorted({tuple(sorted((a, b))) for face in FACES[kind] for a, b in zip(face, face[1:] + face[:1])})
    edges = np.sort(rows[:, np.array(pairs)], axis=2)
    code = edges[..., 0].astype(np.int64) * (int(rows.max()) + 1) + edges[..., 1]
    return np.sort(code, axis=1)


def _rows(grid):
    cells = grid.GetCells()
    return (vtk_to_numpy(cell_types(grid)), vtk_to_numpy(cells.GetOffsetsArray()),
            vtk_to_numpy(cells.GetConnectivityArray()))


def _unique_order(rows):
    order = np.lexsort(rows.T[::-1])
    ranked = rows[order]
    if len(rows) > 1 and (ranked[1:] == ranked[:-1]).all(axis=1).any():
        raise ValueError('Repeated cells prevent a unique result mapping.')
    return order, ranked


def cell_ids(base, types, offsets, connectivity):
    """Source cell index for every project cell."""
    kinds, starts, ids = _rows(base)
    if len(types) != len(kinds):
        raise ValueError(CHANGED.format(f'{len(types)} cells, mesh {len(kinds)}'))
    result = np.full(len(kinds), -1, dtype=np.int64)
    for kind in np.unique(np.r_[kinds, types]):
        kind = int(kind)
        ours, theirs = np.flatnonzero(kinds == kind), np.flatnonzero(types == kind)
        if len(ours) != len(theirs) or kind not in FLIPS:
            raise ValueError(CHANGED.format(f'{len(theirs)} cells of VTK type {kind}, mesh {len(ours)}'))
        width = np.arange(len(FLIPS[kind]))
        if (np.diff(offsets)[theirs] != len(width)).any():
            raise ValueError('Invalid cell width in the solution.')
        a, b = ids[starts[ours, None] + width], connectivity[offsets[theirs, None] + width]
        (left, x), (right, y) = _unique_order(np.sort(a, axis=1)), _unique_order(np.sort(b, axis=1))
        if not np.array_equal(x, y):
            raise ValueError(CHANGED.format('cells join different points'))
        a, b = a[left], b[right]
        other = np.flatnonzero((a != b).any(axis=1))
        if len(other) and not np.array_equal(_edges(kind, a[other]), _edges(kind, b[other])):
            raise ValueError(CHANGED.format('cells with the same points have different edges'))
        result[ours[left]] = theirs[right]
    return result


def _agree(name, values, first, owner):
    """Copies of a shared point must hold one value."""
    kept = values[first][owner]
    if values.dtype.kind not in 'fiu':
        raise ValueError(f'Unsupported data type for field {name}.')
    if np.array_equal(kept, values):
        return
    size = float(np.abs(values).max())
    if not np.allclose(kept, values, rtol=2e-6, atol=2e-6 * size, equal_nan=False):
        raise ValueError(f'Partitions disagree on shared values of {name}.')


def _copy(array, name, rows, target):
    data = numpy_to_vtk(np.ascontiguousarray(vtk_to_numpy(array)[rows]), deep=True)
    data.SetName(name)
    for c in range(array.GetNumberOfComponents()):
        if array.GetComponentName(c):
            data.SetComponentName(c, array.GetComponentName(c))
    target.AddArray(data)


def _fields(data, count):
    found = {}
    for i in range(data.GetNumberOfArrays()):
        array = data.GetArray(i)
        if array is None or not array.GetName() or array.GetNumberOfTuples() != count or array.GetName() in found:
            raise ValueError('Invalid or incomplete volume field.')
        if array.GetName() not in ('vtkGhostType', *ID_FIELDS):
            found[array.GetName()] = array
    return found


def remap(source, base, moving=False):
    """source on the project numbering: base cells, and source coordinates only when moving."""
    from vtkmodules.vtkCommonCore import vtkPoints
    coords = vtk_to_numpy(base.GetPoints().GetData())
    points = vtk_to_numpy(source.GetPoints().GetData())
    if not np.isfinite(points).all():
        raise ValueError('Nonfinite volume coordinates.')
    pdata, cdata = source.GetPointData(), source.GetCellData()
    keep = np.flatnonzero(~ghosts(pdata)) if pdata.HasArray('vtkGhostType') else np.arange(len(points))
    cells = np.flatnonzero(~ghosts(cdata)) if cdata.HasArray('vtkGhostType') else np.arange(source.GetNumberOfCells())
    ids = next((pdata.GetArray(name) for name in ID_FIELDS if pdata.HasArray(name)), None)
    if not len(keep) or not len(cells):
        raise ValueError('The solution holds no owned points or cells.')
    everywhere = point_ids(coords, points, None if ids is None else vtk_to_numpy(ids), moving)
    mapped = everywhere[keep]
    found, first, owner = np.unique(mapped, return_index=True, return_inverse=True)
    if len(found) != len(coords):
        raise ValueError(CHANGED.format(f'{len(found)} matched points, mesh {len(coords)}'))
    types, offsets, connectivity = _rows(source)
    counts = np.diff(offsets)[cells]
    starts = np.r_[0, np.cumsum(counts)]
    pick = np.repeat(offsets[cells] - starts[:-1], counts) + np.arange(starts[-1])
    order = cells[cell_ids(base, types[cells], starts, everywhere[connectivity[pick]])]

    result = base.NewInstance()
    result.CopyStructure(base)
    arrays = _fields(pdata, len(points))
    if not arrays:
        raise ValueError('Expected point fields in the SU2 volume.')
    for name, array in arrays.items():
        _agree(name, vtk_to_numpy(array)[keep], first, owner)
        _copy(array, name, keep[first], result.GetPointData())
    for name, array in _fields(cdata, source.GetNumberOfCells()).items():
        _copy(array, name, order, result.GetCellData())
    if moving:
        _agree('coordinates', points[keep], first, owner)
        moved = vtkPoints()
        moved.SetData(numpy_to_vtk(np.ascontiguousarray(points[keep[first]]), deep=True))
        result.SetPoints(moved)
    return result
