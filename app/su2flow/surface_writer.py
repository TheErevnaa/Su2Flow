"""Write sampled SU2 geometry without assigning units or guessing missing fields."""
import csv
import re
import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkFiltersCore import vtkCellCenters, vtkPointDataToCellData
from vtkmodules.vtkIOLegacy import vtkDataSetWriter


def _samples(ds, fields, point):
    if not ds.GetNumberOfPoints() or not ds.GetNumberOfCells():
        raise ValueError('No samples on this surface.')
    data = ds.GetPointData()
    mask = data.GetArray('vtkValidPointMask')
    if mask is not None and not np.all(vtk_to_numpy(mask)):
        raise ValueError('Surface contains probes outside the mesh. Review its position.')
    available = {data.GetArrayName(i):data.GetArray(i) for i in range(data.GetNumberOfArrays())}
    names = fields or [k for k,a in available.items() if k and a is not None
                       and a.GetNumberOfComponents() in (1,3) and not k.startswith('vtk')
                       and k not in ('Normals','TCoords','isoScalar','isoClipScalar')]
    if not names:
        raise ValueError('No sampled scalar or vector fields. Review VOLUME_OUTPUT.')
    result = ds.NewInstance()
    result.CopyStructure(ds)
    for name in names:
        array = available.get(name)
        if array is None or array.GetNumberOfComponents() not in (1,3):
            raise ValueError(f'No scalar or vector {name} on this surface. Review VOLUME_OUTPUT.')
        if not np.isfinite(vtk_to_numpy(array)).all():
            raise ValueError(f'Non-finite samples of {name}.')
        result.GetPointData().AddArray(array)
    locations = result
    if not point:
        convert = vtkPointDataToCellData()
        convert.SetInputData(result)
        convert.PassPointDataOff()
        convert.Update()
        result = convert.GetOutput()
        centres = vtkCellCenters()
        centres.SetInputData(result)
        centres.Update()
        locations = centres.GetOutput()
    values = result.GetPointData() if point else result.GetCellData()
    arrays = {name:vtk_to_numpy(values.GetArray(name)) for name in names}
    return result, vtk_to_numpy(locations.GetPoints().GetData()), arrays


def _table(path, xyz, arrays, fmt):
    titles = ['x','y','z']
    cols = [xyz]
    for name, values in arrays.items():
        if values.ndim == 1:
            titles.append(name)
            cols.append(values[:,None])
        else:
            titles.extend(name+'_'+s if name+'_'+s not in arrays else f'{name}[{s}]' for s in 'xyz')
            cols.append(values)
    # Vector and component arrays can coexist in SU2 restart data.
    # Keep the exact scalar headers where possible and never shadow x, y or z.
    used = set(titles[:3])
    for i in range(3, len(titles)):
        base = titles[i]
        title = base
        counter = 2
        while title in used:
            title = f'{base}_{counter}'
            counter += 1
        used.add(title)
        titles[i] = title
    matrix = np.column_stack(cols)
    if fmt == 'csv':
        with path.open('x',encoding='utf8',newline='') as f:
            writer = csv.writer(f)
            writer.writerow(titles)
            writer.writerows(matrix)
    else:
        np.savetxt(path,matrix,header=' '.join(titles),fmt='%.17g',delimiter='\t' if fmt=='gnuplot' else ' ')
    return titles


def _gold(folder, ds, arrays, point):
    """Single-part ASCII EnSight Gold. Keep original node and sample ordering."""
    xyz = vtk_to_numpy(ds.GetPoints().GetData())
    types = {1:'point',3:'bar2',5:'tria3',9:'quad4',7:'nsided'}
    groups = {}
    for i in range(ds.GetNumberOfCells()):
        cell = ds.GetCell(i)
        kind = cell.GetCellType()
        ids = [cell.GetPointId(j)+1 for j in range(cell.GetNumberOfPoints())]
        if kind == 4:
            for a,b in zip(ids,ids[1:]):
                groups.setdefault('bar2',[]).append((i,[a,b]))
        elif kind == 2:
            for a in ids:
                groups.setdefault('point',[]).append((i,[a]))
        elif kind in types:
            groups.setdefault(types[kind],[]).append((i,ids))
        else:
            raise ValueError(f'Use VTK for surface cell type {kind}.')
    with (folder/'mesh.geo').open('x',encoding='ascii') as out:
        out.write('SU2Flow\nSurface\nnode id assign\nelement id assign\npart\n         1\nSurface\ncoordinates\n')
        out.write(f'{len(xyz):10d}\n')
        np.savetxt(out,xyz.T.ravel(),fmt='%12.5e')
        for label, cells in groups.items():
            out.write(f'{label}\n{len(cells):10d}\n')
            if label=='nsided':
                for _,ids in cells:
                    out.write(f'{len(ids):10d}\n')
            for _,ids in cells:
                out.write(''.join(f'{x:10d}' for x in ids)+'\n')
    path = folder/'surface.case'
    with path.open('x',encoding='ascii') as case:
        case.write('FORMAT\ntype: ensight gold\n\nGEOMETRY\nmodel: mesh.geo\n\nVARIABLE\n')
        for i,(name,data) in enumerate(arrays.items()):
            if not re.fullmatch(r'[A-Za-z0-9_]+',name):
                raise ValueError(f'Use CSV or VTK to preserve the field name {name}.')
            kind = 'scalar' if data.ndim == 1 else 'vector'
            assoc = 'node' if point else 'element'
            case.write(f'{kind} per {assoc}: {name} f{i}.var\n')
            with (folder/f'f{i}.var').open('x',encoding='ascii') as f:
                f.write(f'{name}\npart\n         1\n')
                if point:
                    f.write('coordinates\n')
                    np.savetxt(f,data.T.ravel(),fmt='%12.5e')
                else:
                    for label,cells in groups.items():
                        f.write(label+'\n')
                        np.savetxt(f,data[[j for j,_ in cells]].T.ravel(),fmt='%12.5e')
    return path


def write(folder, ds, request):
    point = request['interpolate']
    mesh, xyz, arrays = _samples(ds,request['fields'],point)
    fmt = request['format']
    path = folder/('surface.'+fmt)
    columns = None
    if fmt == 'vtk':
        writer = vtkDataSetWriter()
        writer.SetFileName(str(path))
        writer.SetInputData(mesh)
        writer.SetFileTypeToBinary()
        if writer.Write()!=1 or writer.GetErrorCode():
            raise ValueError('VTK could not write the surface.')
    elif fmt == 'ensight':
        path = _gold(folder,mesh,arrays,point)
    elif fmt in ('csv','gnuplot','raw'):
        columns = _table(path,xyz,arrays,fmt)
    else:
        raise ValueError('Unsupported output format.')
    return dict(file=path.name,fields=list(arrays),columns=columns,samples=len(xyz),association='point' if point else 'cell')
