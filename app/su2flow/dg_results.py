"""Verified vertex summaries for linear discontinuous Galerkin restart data."""
import numpy as np


PREFIX='DG element '


def corner_order(zone,ids):
    """Match whole sample groups, allowing reordered cells and local corners."""
    remaining={}
    widths=set()
    offset=0
    for cell in zone.elements:
        nodes=cell[1:]
        key=tuple(sorted(nodes))
        if key in remaining or len(set(key))!=len(nodes):
            raise ValueError('Ambiguous DG mesh connectivity.')
        remaining[key]=(offset,nodes)
        widths.add(len(nodes))
        offset+=len(nodes)
    order=np.empty(len(ids),dtype=np.int64)
    start=0
    while start<len(ids):
        matches=[]
        for width in widths:
            if start+width<=len(ids):
                key=tuple(sorted(ids[start:start+width]))
                if key in remaining:
                    matches.append(key)
        if len(matches)!=1:
            raise ValueError('DG restart connectivity differs from the mesh or is ambiguous.')
        offset,nodes=remaining.pop(matches[0])
        index={int(node):start+i for i,node in enumerate(ids[start:start+len(nodes)])}
        order[offset:offset+len(nodes)]=[index[node] for node in nodes]
        start+=len(nodes)
    if remaining:
        raise ValueError('Missing DG element connectivity.')
    return order


def vertex_fields(zone,columns,*,corners=None):
    if getattr(zone,'su2_fem',None) and len(columns.get('x',()))!=zone.su2_fem['dofs']:
        raise ValueError('DG restart sample count differs from the high-order solution degree.')
    if hasattr(zone, 'su2_fem_curved'):
        from .dg_curved_general import extract
        return extract(zone, columns, corners)
    if hasattr(zone, 'su2_fem_lattice'):
        from .dg_curved import extract
        return extract(zone, columns, corners)
    if getattr(zone,'su2_fem_degrees',None):
        # Uniform P1 has as many samples as corners and still needs its element samples.
        from .dg_affine import extract
        return extract(zone,columns,corners)
    return _summary(zone,columns,corners=corners)


def _summary(zone,columns,*,corners=None):
    from scipy.spatial import cKDTree
    keys=list('xyz'[:zone.ndime])
    if not all(k in columns for k in keys):
        raise ValueError('DG restart needs coordinates.')
    points=np.asarray(zone.points,dtype=float)[:,:zone.ndime]
    xyz=np.column_stack([columns[k] for k in keys])
    sizes={5:3,9:4} if zone.ndime==2 else {10:4,12:8,13:6,14:5}
    if any(sizes.get(cell[0])!=len(cell)-1 for cell in zone.elements):
        raise ValueError('Expected linear DG elements.')
    if len(xyz)!=sum(len(cell)-1 for cell in zone.elements):
        from .dg_tensor import extract
        return extract(zone,columns,corners)
    distances,indices=cKDTree(points).query(xyz,k=2)
    tol=max(np.ptp(points,axis=0).max(),1.e-12)*1.e-9
    if np.any(distances[:,0]>tol) or np.any(distances[:,1]<=tol):
        raise ValueError('Unmatched or ambiguous DG vertex coordinates.')
    ids=indices[:,0]
    order=corner_order(zone,ids)
    counts=np.bincount(ids,minlength=len(points))
    if not np.all(counts):
        raise ValueError('DG restart does not cover every mesh vertex.')
    out={k:points[:,i] for i,k in enumerate(keys)}
    for name,v in columns.items():
        if name in keys or name=='PointID':
            continue
        if len(v)!=len(ids) or not np.isfinite(v).all():
            raise ValueError('Incomplete or nonfinite DG data for '+name)
        if corners is not None:
            corners[PREFIX+name]=v[order]
        out['DG mean '+name]=np.bincount(ids,weights=v)/counts
        lo=np.full(len(points),np.inf)
        hi=np.full(len(points),-np.inf)
        np.minimum.at(lo,ids,v)
        np.maximum.at(hi,ids,v)
        out['DG range '+name]=hi-lo
    return out


def attach(data,corners,zone):
    from vtk.util.numpy_support import numpy_to_vtk,vtk_to_numpy
    cells=data.GetCells()
    indices=vtk_to_numpy(cells.GetConnectivityArray())
    offsets=vtk_to_numpy(cells.GetOffsetsArray())
    if (not np.array_equal(np.diff(offsets),[len(e)-1 for e in zone.elements])
            or not np.array_equal(indices,np.fromiter((i for e in zone.elements for i in e[1:]),dtype=np.int64))):
        raise ValueError('Viewport connectivity differs from DG corner order.')
    for name,values in corners.items():
        array=numpy_to_vtk(values,deep=True)
        array.SetName(name)
        data.GetFieldData().AddArray(array)


def names(data):
    arrays=data.GetFieldData()
    return [key for i in range(arrays.GetNumberOfArrays())
            if (key:=arrays.GetArrayName(i)) and key.startswith(PREFIX)]


def element_grid(data,key):
    """Use distinct VTK points on either side of shared faces."""
    from . import dg_tensor
    if data.GetFieldData().HasArray(dg_tensor.XYZ):
        return dg_tensor.grid(data,key)
    from vtk.util.numpy_support import vtk_to_numpy,numpy_to_vtk,numpy_to_vtkIdTypeArray
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkCommonDataModel import vtkCellArray
    cells=data.GetCells()
    ids=vtk_to_numpy(cells.GetConnectivityArray())
    values=data.GetFieldData().GetArray(key)
    if values is None or len(ids)!=values.GetNumberOfTuples():
        raise ValueError('DG field does not match the displayed cell corners.')
    points=vtkPoints()
    points.SetData(numpy_to_vtk(vtk_to_numpy(data.GetPoints().GetData())[ids],deep=True))
    split=vtkCellArray()
    split.SetData(cells.GetOffsetsArray(),numpy_to_vtkIdTypeArray(np.arange(len(ids),dtype=np.int64),deep=True))
    grid=data.NewInstance()
    grid.SetPoints(points)
    from .vtk_compat import cell_types
    types=cell_types(data)
    grid.SetCells(types,split)
    grid.GetPointData().AddArray(values)
    return grid


def cell_corners(cells, element):
    """Read integer point IDs even with VTK's generic vtkDataArray storage."""
    from vtkmodules.vtkCommonCore import vtkIdList
    ids = vtkIdList()
    cells.GetCellAtId(element, ids)
    return tuple(ids.GetId(i) for i in range(ids.GetNumberOfIds()))


def samples(grid,point,field):
    """All element-side values at a shared vertex, indexed by original cell ID."""
    from vtkmodules.vtkCommonCore import vtkIdList
    if type(point) is not int or not 0<=point<grid.GetNumberOfPoints():
        raise ValueError('Choose a zero-based point ID on the current mesh.')
    if not isinstance(field,str) or field not in names(grid):
        raise ValueError('Select a DG element field on the loaded solution.')
    array=grid.GetFieldData().GetArray(field)
    adjacent=vtkIdList()
    grid.GetPointCells(point,adjacent)
    cells=grid.GetCells()
    if (array is None or array.GetNumberOfComponents()!=1
            or array.GetNumberOfTuples()!=cells.GetNumberOfConnectivityIds()):
        raise ValueError(f'Expected one scalar {field} sample per element corner.')
    rows=[]
    for i in range(adjacent.GetNumberOfIds()):
        element=adjacent.GetId(i)
        start=cells.GetOffset(element)
        for corner,node in enumerate(cell_corners(cells,element)):
            if node==point:
                rows.append(dict(element=element,corner=corner,value=array.GetTuple1(start+corner)))
                break
        else:
            raise ValueError('Inconsistent DG point connectivity.')
    return sorted(rows,key=lambda r:r['element'])

