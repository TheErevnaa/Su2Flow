"""Native SU2 topology checks and VTK conversion. No solver invocation."""
from copy import deepcopy
from pathlib import Path
import numpy as np
from core import load_trace, mesh_arrays
from core.mesh_arrays import CellTable, PointTable
from core.multizone_mesh import parse_su2_file, _SU2_NODES



def _invalid(cells, allowed, count):
    """Index of the first cell with invalid connectivity, or None."""
    wrong = ~np.isin(cells.types, allowed)
    sizes = cells.sizes
    for kind in allowed:
        which = np.flatnonzero(cells.types == kind)
        width = _SU2_NODES[kind]
        short = sizes[which] != width
        wrong[which[short]] = True
        which = which[~short]
        for start in range(0, len(which), 262144):
            part = which[start:start + 262144]
            ids = np.sort(cells.connectivity[cells.offsets[part, None] + np.arange(width)], axis=1)
            wrong[part] |= ((ids[:, 0] < 0) | (ids[:, -1] >= count) | np.any(ids[:, 1:] == ids[:, :-1], axis=1))
    first = np.flatnonzero(wrong)
    return int(first[0]) if len(first) else None


def _token(mesh):
    """Identity of the immutable tables behind a mesh, or None when a list could still change."""
    rows = [mesh.nzone]
    for zone in mesh.zones:
        tables = [zone.points, zone.elements, *(m.cells for m in zone.markers)]
        if not isinstance(zone.points, PointTable) or not all(isinstance(t, CellTable) for t in tables[1:]):
            return None
        rows.append((zone.zone_id, zone.ndime, tuple(zone.marker_names()), tables))
    return rows


def _same_token(a, b):
    return (a is not None and b is not None and len(a) == len(b) and a[0] == b[0] and all(
        x[:3] == y[:3] and len(x[3]) == len(y[3]) and all(p is q for p, q in zip(x[3], y[3]))
        for x, y in zip(a[1:], b[1:])))


def forget(mesh):
    """Drop the verified report, so the next check traverses the mesh again."""
    mesh.__dict__.pop('_su2_verified', None)


def check(mesh, cancelled=None):
    """Verify connectivity. The report of an unchanged array-backed mesh is reused."""
    token = _token(mesh)
    saved = mesh.__dict__.get('_su2_verified')
    if saved and _same_token(saved[0], token):
        return deepcopy(saved[1])
    with load_trace.stage('topology', zones=len(mesh.zones)):
        reports = _check(mesh, cancelled) if cancelled else _check(mesh)
    if token is not None:
        mesh.__dict__['_su2_verified'] = (token, deepcopy(reports))
    return reports


def _coincident(points):
    """Number of points minus number of distinct positions, for finite coordinates.

    Equal to ``len(points) - len(np.unique(points, axis=0))``, which holds the interpreter lock for seconds.
    Equal rows get equal keys, so only rows with a repeated key have to be compared."""
    keys = np.zeros(len(points), dtype=np.uint64)
    for column in points.T:
        keys ^= (column + 0.0).view(np.uint64)      # -0.0 and 0.0 are one position
        keys *= np.uint64(0x9E3779B97F4A7C15)
        keys ^= keys >> np.uint64(29)
        keys *= np.uint64(0xBF58476D1CE4E5B9)
        keys ^= keys >> np.uint64(32)
    ranked = np.sort(keys)
    same = ranked[1:] == ranked[:-1]
    if not same.any():
        return 0
    order = np.argsort(keys)
    some = np.zeros(len(keys), dtype=bool)
    some[1:] = same
    some[:-1] |= same
    rows, ranked = points[order[some]], ranked[some]
    if not (rows[1:] == rows[:-1]).all(axis=1)[ranked[1:] == ranked[:-1]].all():
        rows = rows[np.lexsort(rows.T[::-1])]       # different positions share a key
    return int(np.count_nonzero((rows[1:] == rows[:-1]).all(axis=1)))


def _check(mesh, cancelled=None):
    from core.source_store import check_cancel
    reports = []
    for zone in mesh.zones:
        check_cancel(cancelled)
        if zone.ndime not in (2, 3) or not zone.points or not zone.elements:
            raise ValueError("Expected a nonempty 2D or 3D mesh")
        points = zone.points.array if isinstance(zone.points, PointTable) else np.asarray(zone.points)
        if not np.isfinite(points).all():
            raise ValueError("Nonfinite coordinates")
        names = zone.marker_names()
        if len(set(names)) != len(names) or any(not n for n in names):
            raise ValueError("Duplicate or empty marker names")
        used = np.zeros(len(points), dtype=bool)
        for group, cells, allowed in [
                ('interior', zone.elements, (5, 9) if zone.ndime == 2 else (10, 12, 13, 14)),
                *((m.name, m.cells, (3,) if zone.ndime == 2 else (5, 9)) for m in zone.markers)]:
            check_cancel(cancelled)
            table = mesh_arrays.cells(cells)
            if isinstance(table, CellTable):
                bad = _invalid(table, allowed, len(points))
            else:   # node IDs beyond 64 bits
                bad = next((i for i, (kind, *ids) in enumerate(cells)
                            if (kind not in allowed or len(ids) != _SU2_NODES[kind] or min(ids) < 0
                                or max(ids) >= len(points) or len(set(ids)) != len(ids))), None)
            if bad is not None:
                raise ValueError(f"Zone {zone.zone_id}, {group}, cell {bad} has invalid connectivity")
            if group == 'interior':
                used[table.connectivity] = True
        check_cancel(cancelled)
        reports.append(dict(zone=zone.zone_id, dimension=zone.ndime, points=zone.npoints,
                            cells=zone.nelements, markers=names, coincident_points=_coincident(points), unused_points=int(len(points)-np.count_nonzero(used)),
                            bounds=[points.min(axis=0).tolist(), points.max(axis=0).tolist()]))
    return reports


def load(path, cancelled=None, known=None):
    mesh = parse_su2_file(Path(path), cancelled, known)
    reports = check(mesh, cancelled)
    markers = set()
    for zone in mesh.zones:
        for name in zone.marker_names():
            markers.add(name)
    return mesh, markers, reports


def marker_points(marker):
    """Sorted original point IDs of a marker. Reused from the marker map when available."""
    if isinstance(marker.cells, CellTable):
        return marker.cells.compact()[0]
    return np.asarray(sorted({n for cell in marker.cells for n in cell[1:]}), dtype=np.int64)


def grid(mesh, zone=None, marker=None, selections=None):
    parts = []
    for z in mesh.zones:
        if zone is not None and z.zone_id != zone:
            continue
        include_volume=marker is None
        if selections is not None:
            include_volume=(None,None) in selections or (z.zone_id,None) in selections
            groups=[z.elements] if include_volume else []
            groups.extend(m.cells for m in z.markers if (z.zone_id,m.name) in selections)
        else:
            groups = [z.elements] if marker is None else [next(
                (m.cells for m in z.markers if m.name == marker), [])]
        groups=[g for g in groups if g]
        if groups:
            parts.append(_part(z, CellTable.join(map(mesh_arrays.table, groups)), include_volume))
    if not parts:
        raise ValueError("No cells for the requested zone or marker")
    if len(parts) == 1:
        return parts[0]
    import vtk
    merge = vtk.vtkAppendFilter()
    for part in parts:
        merge.AddInputData(part)
    merge.Update()
    return merge.GetOutput()


def _filled(array, values):
    """``array`` with a copy of ``values``. numpy copies, so other threads go on meanwhile."""
    from vtk.util.numpy_support import vtk_to_numpy
    values = np.ascontiguousarray(values)
    array.SetNumberOfComponents(1 if values.ndim == 1 else values.shape[1])
    array.SetNumberOfTuples(len(values))
    if len(values):
        np.copyto(vtk_to_numpy(array), values, casting='no')
    return array


def _part(zone, cells, include_volume):
    """One unstructured grid from arrays. Boundary-only grids hold just the referenced points."""
    coords = zone.points.array if isinstance(zone.points, PointTable) else np.asarray(zone.points, dtype=float)
    ids = cells.connectivity
    if not include_volume:
        used, ids = cells.compact()
        coords = coords[used]
    return unstructured(coords, cells, ids)


def unstructured(coords, cells, ids):
    """A VTK grid with its own copy of coordinates, cell types and the given point numbers of the cells."""
    from vtkmodules.vtkCommonCore import vtkDoubleArray, vtkIdTypeArray, vtkPoints, vtkUnsignedCharArray
    from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkUnstructuredGrid
    points = vtkPoints()
    points.SetData(_filled(vtkDoubleArray(), coords))
    storage = vtkCellArray()
    storage.SetData(_filled(vtkIdTypeArray(), cells.offsets), _filled(vtkIdTypeArray(), ids))
    part = vtkUnstructuredGrid()
    part.SetPoints(points)
    part.SetCells(_filled(vtkUnsignedCharArray(), cells.types.astype(np.uint8)), storage)
    return part


def quality(data):
    import vtk
    from vtk.util.numpy_support import vtk_to_numpy
    sizes = vtk.vtkCellSizeFilter()
    sizes.SetInputData(data)
    sizes.Update()
    out = sizes.GetOutput().GetCellData()
    dims = np.array([data.GetCell(i).GetCellDimension() for i in range(data.GetNumberOfCells())])
    result = {}
    for dim, name in enumerate(['VertexCount','Length','Area','Volume']):
        if dim and (dims == dim).any():
            values = vtk_to_numpy(out.GetArray(name))[dims == dim]
            result[name] = dict(min=float(values.min()), max=float(values.max()),
                                nonpositive=int(np.count_nonzero(values <= 0)))
    hexes=np.flatnonzero([data.GetCellType(i)==12 for i in range(data.GetNumberOfCells())])
    if len(hexes):
        result['hexahedra']=hex_diagnostics(data,hexes,vtk_to_numpy(out.GetArray('Volume')))
    return result


def hex_diagnostics(data,indices,vtk_volumes):
    """Integrate det J for trilinear hexes at eight Gauss points. Sample corners separately."""
    from vtk.util.numpy_support import vtk_to_numpy
    corners=np.array([[-1,-1,-1],[1,-1,-1],[1,1,-1],[-1,1,-1],
                      [-1,-1,1],[1,-1,1],[1,1,1],[-1,1,1]],float)
    sample=np.vstack([corners/np.sqrt(3),corners])
    factors=1+sample[:,None,:]*corners
    grad=np.empty((16,8,3))
    for i in range(3):
        grad[:,:,i]=corners[:,i]*factors[:,:,(i+1)%3]*factors[:,:,(i+2)%3]/8
    cells=data.GetCells()
    offsets=vtk_to_numpy(cells.GetOffsetsArray())
    conn=vtk_to_numpy(cells.GetConnectivityArray())
    xyz=vtk_to_numpy(data.GetPoints().GetData())
    bad=dict(nonpositive_volume=[],nonpositive_sample=[],mixed_sign=[],vtk_sign_disagreement=[])
    minimum=float('inf')
    for start in range(0,len(indices),4096):
        ids=indices[start:start+4096]
        points=xyz[conn[offsets[ids,None]+np.arange(8)]]
        jac=np.einsum('bni,snj->bsij',points-points[:,:1],grad)
        det=np.linalg.det(jac)
        volume=det[:,:8].sum(axis=1)
        minimum=min(minimum,float(volume.min()))
        lo,hi=det.min(axis=1),det.max(axis=1)
        bad['nonpositive_volume'].extend(ids[volume<=0].tolist())
        bad['nonpositive_sample'].extend(ids[lo<=0].tolist())
        bad['mixed_sign'].extend(ids[(lo<0)&(hi>0)].tolist())
        bad['vtk_sign_disagreement'].extend(ids[(volume<=0)!=(vtk_volumes[ids]<=0)].tolist())
    return dict(count=len(indices),min_signed_volume=minimum,
                **{key:len(rows) for key,rows in bad.items()},
                first_cell_ids={key:rows[:25] for key,rows in bad.items()})

