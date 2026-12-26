"""Rebuild the mesh of one frame from a PARAVIEW_MULTIBLOCK index and its files.

SU2 8.6.0 keeps one mesh during a run, so frames with another topology come from another run.
One series shares one mesh. A frame with another mesh is opened as its own case with this mesh.
"""
import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy

from core.su2_quality import FACES

from . import external_multiblock as multiblock
from .mesh_text import SURFACE, VOLUME, WIDTH, Zone, check
from .partitioned_volume import index_xml
from .vtk_compat import cell_types


def boundary_files(path, zones):
    """{zone: {marker: file}} of the blocks that read() chose."""
    found = {}
    for block in index_xml(path, 'vtkMultiBlockDataSet').find('vtkMultiBlockDataSet'):
        name = 'zone' + block.get('name').split()[1]
        parts = {part.get('name'): part for part in block}
        if multiblock._volume(path, parts['Internal'].find('DataSet').get('file')) != zones[name] or name in found:
            continue
        files = found[name] = {}
        for item in parts['Boundary'] if 'Boundary' in parts else ():
            file = multiblock._volume(path, item.get('file'))
            # A marker with fluid loads is listed twice with one file.
            if files.setdefault(item.get('name'), file) != file:
                raise ValueError(f'{name} names two files for boundary {item.get("name")}.')
    return found


def _parts(grid, allowed, ids=None):
    kinds = vtk_to_numpy(cell_types(grid))
    offsets = vtk_to_numpy(grid.GetCells().GetOffsetsArray())
    rows = vtk_to_numpy(grid.GetCells().GetConnectivityArray())
    parts = []
    for kind in np.unique(kinds):
        kind = int(kind)
        which = np.flatnonzero(kinds == kind)
        if kind not in allowed or (np.diff(offsets)[which] != WIDTH[kind]).any():
            raise ValueError(f'VTK element type {kind} is not allowed here.')
        nodes = rows[offsets[which, None] + np.arange(WIDTH[kind])].astype(np.int64)
        parts.append((kind, nodes if ids is None else ids[nodes]))
    return parts


def _keys(parts):
    return [tuple(sorted(row)) for _, rows in parts for row in rows.tolist()]


def _coverage(zone, name):
    """Every outer face belongs to one marker, and every marker face to a cell."""
    count = {}
    for kind, rows in zone.cells:
        for face in FACES[kind]:
            for key in map(tuple, np.sort(rows[:, list(face)], axis=1).tolist()):
                count[key] = count.get(key, 0) + 1
    marked = {}
    for tag, parts in zone.markers.items():
        for key in _keys(parts):
            if key not in count:
                raise ValueError(f'{name} · Boundary {tag} has a face that belongs to no cell.')
            if key in marked:
                raise ValueError(f'{name} · Boundaries {marked[key]} and {tag} share a face.')
            marked[key] = tag
    bare = sum(1 for key, n in count.items() if n == 1 and key not in marked)
    if bare:
        raise ValueError(f'{name} · {bare} outer faces have no boundary. The solver writes only the boundaries of its configuration.')


def _zone(name, volume, files):
    from core.result_data import dataset
    grid = dataset(volume)
    points = vtk_to_numpy(grid.GetPoints().GetData())
    kinds = set(np.unique(vtk_to_numpy(cell_types(grid))).tolist())
    dim = 2 if kinds <= set(VOLUME[2]) else 3
    if dim == 2 and np.any(points[:, 2] != 0):
        raise ValueError(f'{name} · Expected a volume, found a surface.')
    # Files of one frame hold the same numbers, so positions are compared exactly.
    order = np.lexsort(points.T[::-1])
    ranked = points[order]
    if len(points) > 1 and (ranked[1:] == ranked[:-1]).all(axis=1).any():
        raise ValueError(f'{name} · Two mesh points share one position, so the boundaries cannot be matched.')
    lookup = {row.tobytes(): i for i, row in enumerate(np.ascontiguousarray(points) + 0.0)}
    markers = {}
    for tag, file in files.items():
        part = dataset(file)
        xyz = vtk_to_numpy(part.GetPoints().GetData())
        if xyz.dtype != points.dtype:
            raise ValueError(f'{name} · Boundary {tag} has another number precision than the volume.')
        ids = np.array([lookup.get(row.tobytes(), -1) for row in np.ascontiguousarray(xyz) + 0.0], dtype=np.int64)
        if (ids < 0).any():
            raise ValueError(f'{name} · Boundary {tag} has points that are not in the volume.')
        markers[tag] = _parts(part, SURFACE[dim], ids)
    zone = Zone(dim, points[:, :dim].astype(float), _parts(grid, VOLUME[dim]), markers)
    check(zone, name)
    _coverage(zone, name)
    return zone, points.dtype.itemsize == 4


def zones(path):
    """(zones, notes) from a .vtm index."""
    index = multiblock.read(path)
    files = boundary_files(path, index.zones)
    found, notes = [], []
    for name, volume in index.zones.items():
        zone, single = _zone(name, volume, files[name])
        found.append(zone)
        if single:
            notes.append(f'{name} · Coordinates have 32 bits, so thin cells can lose accuracy. '
                         'Use the original mesh for a new run where possible.')
    notes.append('The points are where this frame has them. A moved mesh is not the starting mesh.')
    return found, notes
