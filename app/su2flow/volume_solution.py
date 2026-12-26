"""Attach a serial VTK solution only when SU2 point and cell IDs agree."""
from pathlib import Path
import numpy as np
from vtk.util.numpy_support import vtk_to_numpy
from core.result_data import dataset
from .vtk_compat import cell_types


def topology(grid):
    cells = grid.GetCells()
    return (vtk_to_numpy(cell_types(grid)),
            vtk_to_numpy(cells.GetOffsetsArray()),
            vtk_to_numpy(cells.GetConnectivityArray()))


def same_cells(source,grid,moving):
    types,offsets,ids=topology(grid)
    other,starts,points=topology(source)
    if not np.array_equal(types,other) or not np.array_equal(offsets,starts):
        return False
    if np.array_equal(ids,points):
        return True
    if not moving:
        return False
    # SU2 reorients planar elements on input. Preserve cell IDs and edge adjacency.
    for kind in np.unique(types):
        which=np.flatnonzero(types==kind)
        width={5:3,9:4}.get(int(kind))
        if width is None:
            for i in which:
                if not np.array_equal(ids[offsets[i]:offsets[i+1]],points[offsets[i]:offsets[i+1]]):
                    return False
            continue
        if not np.all(offsets[which+1]-offsets[which]==width):
            return False
        indexes=offsets[which,None]+np.arange(width)
        a,b=ids[indexes],points[indexes]
        same=np.zeros(len(which),dtype=bool)
        for order in (a,a[:,::-1]):
            for shift in range(width):
                same|=np.all(np.roll(order,shift,axis=1)==b,axis=1)
        if not same.all():
            return False
    return True


def move_points(result,coords,points):
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtk.util.numpy_support import numpy_to_vtk
    arrays=result.GetPointData()
    displacement=arrays.GetArray('Displacement')
    moved=points.astype(float)
    # Structural SU2 writes the reference geometry plus nodal displacement.
    if displacement is not None:
        delta=vtk_to_numpy(displacement)
        if delta.ndim!=2 or delta.shape[1] not in (2,3) or not np.isfinite(delta).all():
            raise ValueError('Invalid structural displacement vector.')
        if np.array_equal(coords.astype(points.dtype),points):
            moved=coords.astype(float)
            moved[:,:delta.shape[1]]+=delta
    if not np.isfinite(moved).all():
        raise ValueError('Invalid moving mesh coordinates.')
    vtk_points=vtkPoints()
    vtk_points.SetData(numpy_to_vtk(moved,deep=True))
    result.SetPoints(vtk_points)
    def add(key,values):
        if not arrays.HasArray(key):
            data=numpy_to_vtk(np.ascontiguousarray(values),deep=True)
            data.SetName(key)
            arrays.AddArray(data)
    for key in ('Velocity','Displacement'):
        field=arrays.GetArray(key)
        if field is not None and field.GetNumberOfComponents() in (2,3):
            for axis,row in zip('xyz',vtk_to_numpy(field).T):
                add(key+'_'+axis,row)
    add('Mesh displacement magnitude',np.linalg.norm(moved-coords,axis=1))


def _displaced(source,coords,points):
    """True when a structural volume holds the mesh points plus their displacement. Its values belong to the mesh points."""
    from .zone_multiblock import check_displacement
    if source.GetPointData().GetArray('Displacement') is None or len(coords)!=len(points) or np.array_equal(
            coords.astype(points.dtype),points):
        return False
    reference=source.NewInstance()
    reference.ShallowCopy(source)
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtk.util.numpy_support import numpy_to_vtk
    base=vtkPoints()
    base.SetData(numpy_to_vtk(np.ascontiguousarray(coords),deep=True))
    reference.SetPoints(base)
    try:
        check_displacement(reference,source)
    except ValueError:
        return False
    return True


def attached(path, grid, moving=False):
    if Path(path).suffix.lower() not in ('.vtk', '.vtu'):
        raise ValueError('Expected a serial VTK volume.')
    source = dataset(path)
    if not source.IsA('vtkUnstructuredGrid'):
        raise ValueError('Expected an unstructured volume.')
    from .external_volume import _topology
    _topology(source,grid)
    coords = vtk_to_numpy(grid.GetPoints().GetData())
    points = vtk_to_numpy(source.GetPoints().GetData())
    if not np.isfinite(points).all():
        raise ValueError('Nonfinite volume coordinates.')
    if not moving and _displaced(source,coords,points):
        from vtkmodules.vtkCommonCore import vtkPoints
        from vtk.util.numpy_support import numpy_to_vtk
        points=coords.astype(points.dtype)
        still=vtkPoints()
        still.SetData(numpy_to_vtk(points,deep=True))
        source.SetPoints(still)
    if not moving and not np.allclose(points, coords, rtol=2e-6, atol=1e-9*np.ptp(coords, axis=0).max()):
        raise ValueError('Volume point coordinates or order differ from the project mesh.')
    if not same_cells(source,grid,moving):
        from .volume_layout import vtk_grouped
        from .rank_order import vtk_ranked
        if not (vtk_grouped(path,source,grid,coords,points,moving=moving)
                or vtk_ranked(path,source,grid,coords,points,moving=moving)):
            from .remap_volume import ID_FIELDS,remap
            fields=source.GetPointData()
            # Refuse what cannot be proved: moved points without IDs, and cell values beside regrouped cells.
            if source.GetCellData().GetNumberOfArrays() or (moving and not any(map(fields.HasArray,ID_FIELDS))):
                raise ValueError('Volume connectivity or cell order differs from the project mesh.')
            result=remap(source,grid,moving)
            if moving:
                move_points(result,coords,vtk_to_numpy(result.GetPoints().GetData()))
            return result
    result = grid.NewInstance()
    result.CopyStructure(grid)
    if not source.GetPointData().GetNumberOfArrays():
        raise ValueError('Expected point fields in the volume.')
    for fields, target, count in (
            (source.GetPointData(), result.GetPointData(), grid.GetNumberOfPoints()),
            (source.GetCellData(), result.GetCellData(), grid.GetNumberOfCells())):
        for i in range(fields.GetNumberOfArrays()):
            array = fields.GetArray(i)
            if array is None or not array.GetName() or array.GetNumberOfTuples() != count:
                raise ValueError('Invalid or incomplete volume field.')
        target.ShallowCopy(fields)
    if moving:
        move_points(result,coords,points)
    return result

