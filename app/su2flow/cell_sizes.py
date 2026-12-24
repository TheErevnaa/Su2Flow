"""Cell sizes and cell averages with the numbers of vtkCellSizeFilter and vtkPointDataToCellData.

Each filter holds the window for its whole run, and the size filter needs 20 microseconds for a cell.
The arrays are read here in slices with a checkpoint between, so the window answers and Cancel works.
The arithmetic follows VTK step by step. Cells and arrays it does not know go to the filters."""
import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkIdList
from vtkmodules.vtkCommonDataModel import (vtkCellArray, vtkHexahedron, vtkPolyData, vtkPyramid, vtkUnstructuredGrid,
                                           vtkWedge)
from vtkmodules.vtkFiltersCore import vtkPointDataToCellData
from vtkmodules.vtkFiltersVerdict import vtkCellSizeFilter

from core.mesh_faces import job
from .vtk_compat import cell_types

NODES = {5: 3, 9: 4, 10: 4, 12: 8, 13: 6, 14: 5}
SLICE = 32768


def _run(algorithm):
    """One filter run. Cancel takes effect before and after it."""
    j = job()
    j.checkpoint()
    j.watch(algorithm)
    algorithm.Update()
    j.checkpoint()


def filtered(grid, dim):
    size = vtkCellSizeFilter()
    scratch = grid.NewInstance()
    scratch.CopyStructure(grid)
    size.SetInputData(scratch)
    size.SetComputeArea(dim == 2)
    size.SetComputeVolume(dim == 3)
    size.SetComputeLength(False)
    size.SetComputeVertexCount(False)
    _run(size)
    return vtk_to_numpy(size.GetOutput().GetCellData().GetArray('Area' if dim == 2 else 'Volume'))


def _tetrahedra():
    """The tetrahedra VTK splits each kind of cell into."""
    parts = {10: np.arange(4)[None]}
    for kind, cell in ((12, vtkHexahedron), (13, vtkWedge), (14, vtkPyramid)):
        split = vtkIdList()
        cell().TriangulateLocalIds(1, split)
        parts[kind] = np.array([split.GetId(i) for i in range(split.GetNumberOfIds())]).reshape(-1, 4)
    return parts


def _volume(points, tetrahedra):
    total = np.zeros(len(points))
    for a, b, c, d in tetrahedra:
        origin = points[:, a]
        u, v, w = points[:, b]-origin, points[:, c]-origin, points[:, d]-origin
        total += ((u[:, 1]*v[:, 2]-u[:, 2]*v[:, 1])*w[:, 0] + (u[:, 2]*v[:, 0]-u[:, 0]*v[:, 2])*w[:, 1]
                  + (u[:, 0]*v[:, 1]-u[:, 1]*v[:, 0])*w[:, 2])/6
    return total


def _area(points):
    """Triangles, and quadrilaterals by their four corners, in a plane of constant z."""
    x, y = points[:, :, 0], points[:, :, 1]
    if points.shape[1] == 3:
        return .5*np.abs((x[:, 1]-x[:, 0])*(y[:, 2]-y[:, 0]) - (y[:, 1]-y[:, 0])*(x[:, 2]-x[:, 0]))

    def corner(i):
        h, j = (i-1) % 4, (i+1) % 4
        return (x[:, i]-x[:, h])*(y[:, j]-y[:, i]) - (y[:, i]-y[:, h])*(x[:, j]-x[:, i])
    return .25*np.abs(corner(0)+corner(1)+corner(2)+corner(3))


def _kinds(grid):
    """Per kind of cell the cells in slices with their node IDs. The checkpoint comes with each slice."""
    types = vtk_to_numpy(cell_types(grid))
    offsets = vtk_to_numpy(grid.GetCells().GetOffsetsArray())
    nodes = vtk_to_numpy(grid.GetCells().GetConnectivityArray())
    done = 0
    for kind in np.unique(types).tolist():
        if kind not in NODES:
            continue
        cells = np.flatnonzero(types == kind)
        for start in range(0, len(cells), SLICE):
            job().checkpoint()
            ids = cells[start:start+SLICE]
            yield kind, ids, nodes[offsets[ids, None] + np.arange(NODES[kind])]
            done += len(ids)
            job().progress(done/len(types), f'{done:,} of {len(types):,} cells')


def sizes(grid, dim):
    """The cell areas (2D) or signed volumes (3D) of vtkCellSizeFilter."""
    types = vtk_to_numpy(cell_types(grid)) if grid.IsA('vtkUnstructuredGrid') else np.array([42])
    known = np.isin(types, (5, 9) if dim == 2 else (10, 12, 13, 14))
    if not known.any() or (types == 42).any():          # a polyhedron needs its faces
        return filtered(grid, dim)
    xyz = vtk_to_numpy(grid.GetPoints().GetData())
    if dim == 2 and (xyz[:, 2] != xyz[0, 2]).any():
        return filtered(grid, dim)
    parts = _tetrahedra()
    result = np.empty(len(types))
    for kind, ids, nodes in _kinds(grid):
        if known[ids[0]]:
            points = xyz[nodes].astype(float)
            result[ids] = _area(points) if dim == 2 else _volume(points, parts[kind])
    others = np.flatnonzero(~known)
    if len(others):
        offsets = vtk_to_numpy(grid.GetCells().GetOffsetsArray())
        nodes = vtk_to_numpy(grid.GetCells().GetConnectivityArray())
        counts = offsets[others+1]-offsets[others]
        begin = np.r_[0, np.cumsum(counts)].astype(np.int64)
        chosen = nodes[np.repeat(offsets[others]-begin[:-1], counts)+np.arange(begin[-1])].astype(np.int64)
        cells = vtkCellArray()
        cells.SetData(numpy_to_vtkIdTypeArray(begin, deep=True), numpy_to_vtkIdTypeArray(chosen, deep=True))
        part = vtkUnstructuredGrid()
        part.SetPoints(grid.GetPoints())
        part.SetCells(numpy_to_vtk(types[others], deep=True), cells)
        result[others] = filtered(part, dim)
    return result


def averages(grid, names):
    """The named point arrays as cell means, and the named cell arrays as they are, in a data set without cells."""
    result = vtkPolyData()
    slow = grid.NewInstance()
    slow.CopyStructure(grid)
    fast = []
    plain = grid.IsA('vtkUnstructuredGrid') and np.isin(vtk_to_numpy(cell_types(grid)), list(NODES)).all()
    for name in dict.fromkeys(names):
        array = grid.GetPointData().GetArray(name)
        if array is None:
            array = grid.GetCellData().GetArray(name)
            if array is not None:
                result.GetCellData().AddArray(array)
        elif plain and array.GetDataType() in (10, 11):      # float, double
            fast.append((name, vtk_to_numpy(array)))
        else:
            slow.GetPointData().AddArray(array)
    if fast:
        means = [np.empty((grid.GetNumberOfCells(), *values.shape[1:]), values.dtype) for _, values in fast]
        for _, ids, nodes in _kinds(grid):
            for (_, values), mean in zip(fast, means):
                total = values[nodes[:, 0]].astype(float)
                for column in nodes.T[1:]:
                    total += values[column]
                mean[ids] = total/nodes.shape[1]
        for (name, _), mean in zip(fast, means):
            array = numpy_to_vtk(mean, deep=False)      # the array keeps the numbers alive
            array.SetName(name)
            result.GetCellData().AddArray(array)
    if slow.GetPointData().GetNumberOfArrays():
        average = vtkPointDataToCellData()
        average.SetInputData(slow)
        average.PassPointDataOff()
        _run(average)
        data = average.GetOutput().GetCellData()
        for i in range(data.GetNumberOfArrays()):
            result.GetCellData().AddArray(data.GetArray(i))
    return result
