"""The outer surface of the shown field at another time, made in the worker that reads the time.

The scalar on the canvas is a mapper on the whole volume. VTK extracts the outer surface again for
every new volume, which holds the window during the first picture of each time. The cells of a series
do not change, so their surface is extracted once and each time only adds its coordinates and values.
The actor keeps the volume for picking, bounds and exports. Inside a render call the surface stands
in for it (block_draw.BlockDraw).
"""
from collections import OrderedDict
from threading import Lock

KEEP = 4            # surfaces of the zones shown last
_faces = OrderedDict()
_lock = Lock()


def _outer(grid):
    """(cells, surface without fields, volume point of each surface point, volume cell of each face)."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkFiltersGeometry import vtkDataSetSurfaceFilter
    cells = grid.GetCells()
    key = cells.__this__, cells.GetMTime(), grid.GetNumberOfPoints()
    with _lock:
        if key in _faces:
            _faces.move_to_end(key)
            return _faces[key]
        bare = grid.NewInstance()
        bare.CopyStructure(grid)
        outer = vtkDataSetSurfaceFilter()
        outer.SetInputData(bare)
        outer.PassThroughPointIdsOn()
        outer.PassThroughCellIdsOn()
        outer.Update()
        found = outer.GetOutput()
        points = found.GetPointData().GetArray(outer.GetOriginalPointIdsName())
        faces = found.GetCellData().GetArray(outer.GetOriginalCellIdsName())
        if points is None or faces is None:
            return None
        surface = found.NewInstance()
        surface.CopyStructure(found)
        # The cells are kept too: their address is part of the key.
        _faces[key] = cells, surface, vtk_to_numpy(points).copy(), vtk_to_numpy(faces).copy()
        while len(_faces) > KEEP:
            _faces.popitem(last=False)
        return _faces[key]


def make(grid, name, cell=False):
    """The surface of ``grid`` with one scalar, equal to what the surface filter gives. None when it cannot be."""
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    from vtkmodules.vtkCommonCore import vtkPoints
    if not grid.IsA('vtkUnstructuredGrid') or not grid.GetNumberOfCells():
        return None
    for owner in (grid.GetPointData(), grid.GetCellData()):
        if owner.HasArray('vtkGhostType'):
            return None
    array = (grid.GetCellData() if cell else grid.GetPointData()).GetArray(name)
    outer = _outer(grid) if array is not None and array.GetNumberOfComponents() == 1 else None
    if outer is None:
        return None
    _, shape, points, faces = outer
    out = shape.NewInstance()
    out.SetVerts(shape.GetVerts())
    out.SetLines(shape.GetLines())
    out.SetPolys(shape.GetPolys())
    out.SetStrips(shape.GetStrips())
    place = vtkPoints()
    place.SetData(numpy_to_vtk(vtk_to_numpy(grid.GetPoints().GetData())[points], deep=True))
    out.SetPoints(place)
    values = numpy_to_vtk(vtk_to_numpy(array)[faces if cell else points], deep=True)
    values.SetName(name)
    (out.GetCellData() if cell else out.GetPointData()).AddArray(values)
    return out


def _shown(window):
    """(region, field, cell) of the scalar on the canvas, or None."""
    import su2_results
    cell = getattr(window, 'su2_cell_field', None)
    name = cell or getattr(window, 'su2_field', None)
    return (su2_results.region(window), name, bool(cell)) if name and getattr(window, 'su2_props', None) else None


def preparing(window):
    """(ready(blocks), prepare(blocks)) for the scalar on the canvas now. ``prepare`` runs in a worker."""
    shown = _shown(window)
    if shown is None:
        return (lambda blocks: True), (lambda blocks: None)
    region, name, cell = shown
    token = ('surface', *shown)

    def prepare(blocks):
        from .block_draw import wanted
        grid = blocks[region]['internalMesh'].dataSet
        # A small volume is drawn directly. The entry says that this was looked at.
        made = make(grid, name, cell) if wanted(grid) else None
        for old in [k for k in blocks.derived if isinstance(k, tuple) and k[0] == 'surface' and k != token]:
            blocks.derived.pop(old, None)
        blocks.derived[token] = made
    return (lambda blocks: token in blocks.derived), prepare


def of(window, data, name, cell):
    """The prepared surface for the volume ``data`` that is shown now, or None."""
    import su2_results
    region = su2_results.region(window)
    blocks = getattr(window, 'su2_blocks', None) or {}
    if region not in blocks or blocks[region]['internalMesh'].dataSet is not data:
        return None
    return getattr(blocks, 'derived', {}).get(('surface', region, name, bool(cell)))
