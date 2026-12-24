"""Read exported SU2 datasets without invoking a solver."""
from pathlib import Path
import numpy as np


def columns(path):
    """Read SU2 comma-separated data, including one optional trailing delimiter."""
    import csv
    with Path(path).open(encoding='utf-8-sig',newline='') as stream:
        def lines():
            for line in stream:
                s=line.strip()
                if not s or s.startswith('%') or s.upper().startswith(('TITLE=', 'TITLE ', 'ZONE ', 'ZONE=')):
                    continue
                if s.upper().startswith('VARIABLES'):
                    s=s[9:].lstrip(' =')
                    if not s:
                        continue
                yield s
        records=csv.reader(lines(),skipinitialspace=True)
        header=None
        rows=[]
        for row in records:
            if not row or not any(x.strip() for x in row) or row[0].lstrip().startswith('%'):
                continue
            if header is None:
                header=[k.strip() for k in row]
                if header[-1]=='':
                    header.pop()
                if not all(header) or len(set(header))!=len(header):
                    raise ValueError('Empty or ambiguous column headers')
                continue
            if len(row)==len(header)+1 and not row[-1].strip():
                row.pop()
            if len(row)!=len(header):
                raise ValueError(f'Row {records.line_num} has {len(row)} entries for {len(header)} columns')
            rows.append(row)
    if not rows:
        raise ValueError('No results found')
    def parse(token):
        try:
            return float(token) if '_' not in token else np.nan
        except ValueError:
            return np.nan

    data={}
    for index,key in enumerate(header):
        values=np.fromiter((parse(row[index]) for row in rows),dtype=float,count=len(rows))
        valid=np.isfinite(values)
        if valid.any():
            values[~valid]=np.nan
            data[key]=values
    if not data:
        raise ValueError('No numeric results found')
    return data


def spectrum(time, pressure):
    """Single-sided RMS amplitudes per FFT bin, time in s and pressure in Pa."""
    t, p = np.asarray(time, float), np.asarray(pressure, float)
    if len(t) < 4 or t.shape != p.shape or not np.isfinite([t, p]).all():
        raise ValueError("Select at least four finite time and pressure samples.")
    dt = np.diff(t)
    if dt[0] <= 0 or not np.allclose(dt, dt[0], rtol=1e-5, atol=0):
        raise ValueError("Time in seconds must increase with a uniform step.")
    rms = np.abs(np.fft.rfft(p - p.mean())) / len(t)
    rms[1:] *= np.sqrt(2)
    if len(t) % 2 == 0:
        rms[-1] /= np.sqrt(2)
    return np.fft.rfftfreq(len(t), dt[0])[1:], rms[1:]


def dataset(path):
    import vtk
    readers = {'.vtu': vtk.vtkXMLUnstructuredGridReader, '.vtp': vtk.vtkXMLPolyDataReader,
               '.vtk': vtk.vtkDataSetReader, '.pvtu': vtk.vtkXMLPUnstructuredGridReader,
               '.vtm': vtk.vtkXMLMultiBlockDataReader, '.pvtp': vtk.vtkXMLPPolyDataReader}
    reader = readers[Path(path).suffix.lower()]()
    reader.SetFileName(str(path))
    if isinstance(reader, vtk.vtkDataSetReader):
        # SU2 PARAVIEW_ASCII declares each property in its own legacy block.
        reader.ReadAllScalarsOn()
        reader.ReadAllVectorsOn()
        reader.ReadAllTensorsOn()
        reader.ReadAllNormalsOn()
        reader.ReadAllColorScalarsOn()
        reader.ReadAllFieldsOn()
        reader.ReadAllTCoordsOn()
    reader.Update()
    output = reader.GetOutput()
    if isinstance(output, vtk.vtkCompositeDataSet):
        surface = vtk.vtkCompositeDataGeometryFilter()
        surface.SetInputData(output)
        surface.Update()
        output = surface.GetOutput()
    if not output or not output.GetNumberOfPoints() or reader.GetErrorCode():
        raise ValueError("Cannot read a non-empty VTK dataset from this file.")
    return output



#: SU2 restart identifier 535532 in either byte order
RESTART_MAGIC=((535532).to_bytes(4,'little'),(535532).to_bytes(4,'big'))


def restart_header(head,size):
    """(byte order, points, value bytes, field names) after checking the length against the file size."""
    import struct
    if len(head)<20:
        raise ValueError('Truncated SU2 restart header')
    endian={RESTART_MAGIC[0]:'<',RESTART_MAGIC[1]:'>'}.get(bytes(head[:4]))
    if not endian:
        raise ValueError('File is not an SU2 binary restart')
    _,width,count,precision,reserved=struct.unpack(endian+'5i',head[:20])
    remaining=size-20-33*width
    if width<=0 or width>65535 or count<=0:
        raise ValueError('Invalid SU2 field or point count')
    if (precision,reserved)==(1,8) and remaining==8*width*count+76:
        # Earlier RAE2822 tutorial files have trailing restart metadata.
        precision=8
    elif reserved or precision not in (0,4,8) or remaining!=(precision or 8)*width*count:
        raise ValueError('Unsupported or truncated SU2 restart layout')
    names=[head[20+33*i:53+33*i].split(b'\0',1)[0].decode('utf8').strip(' "') for i in range(width)]
    if not all(names) or len(set(names))!=width:
        raise ValueError('Missing or ambiguous restart field names')
    return endian,count,precision or 8,names


def restart_columns(path):
    """Read SU2_CFD v8.6.0 CSU2BinaryFileWriter output, including precision 0.

    A private staged copy is mapped, so only the pages a caller touches are read.
    Any other file is read once, because its owner can still change it.
    """
    from core import source_store
    path=Path(path)
    raw=source_store.lookup(path)
    if raw is not None:
        endian,count,size,names=restart_header(raw[:20+33*65535],len(raw))
        width=len(names)
        values=np.frombuffer(raw,endian+f'f{size}',width*count,20+33*width).reshape(count,width)
    else:
        with path.open('rb') as stream:
            endian,count,size,names=restart_header(stream.read(20+33*65535),path.stat().st_size)
            width=len(names)
            stream.seek(20+33*width)
            values=np.fromfile(stream,endian+f'f{size}',width*count).reshape(count,width)
    return {k:values[:,i] for i,k in enumerate(names)}


def attach_fields(grid,columns,dimension):
    """Align a complete SU2 point solution with a verified mesh. Never guess a permutation."""
    from vtk.util.numpy_support import vtk_to_numpy,numpy_to_vtk
    count=grid.GetNumberOfPoints()
    keys=list('xyz'[:dimension])
    if any(k not in columns for k in keys):
        raise ValueError('A spatial solution requires mesh coordinates. Open histories in Plots.')
    if any(len(a)!=count for a in columns.values()):
        raise ValueError('Mesh point count differs from the solution')
    order=slice(None)
    if 'PointID' in columns:
        ids=columns['PointID']
        order=np.argsort(ids)
        if not np.array_equal(ids[order],np.arange(count)):
            raise ValueError('PointID must contain every zero-based mesh index exactly once')
    xyz=np.column_stack([columns[k][order] for k in keys])
    reference=vtk_to_numpy(grid.GetPoints().GetData())[:,:dimension]
    tol=2e-6 if xyz.dtype.itemsize==4 else 1e-9
    if not np.allclose(reference,xyz,rtol=tol,atol=tol*max(np.ptp(reference,axis=0).max(),1e-12)):
        raise ValueError('Coordinates differ from the active mesh. Load the matching mesh or deformed grid.')
    output=grid.NewInstance()
    output.ShallowCopy(grid)
    fields={k:a[order] for k,a in columns.items() if k not in keys and k!='PointID'}
    if not fields:
        raise ValueError('No solution fields')
    vectors={}
    for name in fields:
        if name.endswith('_x'):
            vectors[name[:-2]]=[name[:-1]+k for k in keys]
        if 'X-Momentum' in name:
            vectors[name.replace('X-Momentum','Momentum')]=[name.replace('X-Momentum',k.upper()+'-Momentum') for k in keys]
    for name,parts in vectors.items():
        if name not in fields and all(k in fields for k in parts):
            fields[name]=np.column_stack([fields[k] for k in parts])
    for name,values in fields.items():
        values=np.ascontiguousarray(values,dtype=values.dtype.newbyteorder('='))
        arr=numpy_to_vtk(values,deep=True)
        arr.SetName(name)
        if values.ndim==2:
            for i,k in enumerate(keys):
                arr.SetComponentName(i,k.upper())
        output.GetPointData().AddArray(arr)
    return output


def read_solution(path,grid=None,dimension=None):
    ext=Path(path).suffix.lower()
    if ext in ('.csv','.dat'):
        if grid is None:
            raise ValueError('Load a matching SU2 mesh before opening a point solution')
        data=restart_columns(path) if ext=='.dat' else columns(path)
        if ext=='.csv' and 'PointID' not in data:
            raise ValueError('Expected PointID for an SU2 point CSV. Use Plots for histories.')
        return attach_fields(grid,data,dimension)
    return dataset(path)


def numbered_files(path):
    """Only pair files in the same directory with exactly the same stem prefix."""
    import re
    start=Path(path).resolve(strict=True)
    match=re.fullmatch(r'(.+?)(\d+)',start.stem)
    if not match:
        raise ValueError('Choose a file with a numeric suffix such as restart_flow_00497.dat')
    pattern=re.compile(re.escape(match[1])+r'(\d+)'+re.escape(start.suffix))
    items={}
    for f in start.parent.iterdir():
        m=pattern.fullmatch(f.name)
        if m and f.is_file() and not f.is_symlink() and f.resolve().parent==start.parent:
            step=int(m[1])
            if step in items:
                raise ValueError(f'Ambiguous time index {step}')
            items[step]=f
    if not items:
        raise ValueError('No result frames found')
    return sorted(items.items())



def gradients(path,scale=1.0):
    """SU2_PY read_gradients format: header followed by one derivative per line."""
    if not np.isfinite(scale):
        raise ValueError('Gradient scaling must be finite')
    values=[]
    with Path(path).open(encoding='utf-8-sig') as stream:
        title=stream.readline().strip()
        for line in stream:
            if line.strip():
                values.append(float(line.strip())*scale)
    if not title or not values or not np.isfinite(values).all():
        raise ValueError('Expected a heading followed by finite gradients')
    return dict(title=title,values=values,norm=float(np.linalg.norm(values)),
                largest_index=int(np.argmax(np.abs(values))))


def comparisons(data,objective,baseline=0,direction='min',constraints=None,tolerance=0.0):
    """Compare design evaluations in raw output units. No inference of objective signs."""
    if 'EVALUATION' not in data or objective not in data or objective=='EVALUATION':
        raise ValueError('Select an objective in a project history with EVALUATION')
    if direction not in ('min','max') or tolerance<0 or not np.isfinite(tolerance):
        raise ValueError('Check the objective direction and nonnegative absolute tolerance')
    ids=data['EVALUATION']
    values=data[objective]
    if not np.isfinite(ids).all() or len(set(ids))!=len(ids):
        raise ValueError('Expected one distinct finite evaluation ID per row')
    if type(baseline) is not int or not 0<=baseline<len(ids) or not np.isfinite(values[baseline]):
        raise ValueError('Choose an existing baseline with a finite value')
    ref=float(values[baseline])
    tests=[]
    for rule in constraints or []:
        name,op,target=rule['name'],rule['op'],float(rule['value'])
        if name not in data or op not in ('<','>','=') or not np.isfinite(target):
            raise ValueError(f'Cannot evaluate constraint {name} {op} {target}')
        delta=data[name]-target
        violation={'<':delta,'>':-delta,'=':np.abs(delta)}[op]
        tests.append((name,violation))
    rows=[]
    for i,v in enumerate(values):
        failed=[name for name,amount in tests if not np.isfinite(amount[i]) or amount[i]>tolerance]
        ok=bool(np.isfinite(v))
        rows.append(dict(evaluation=float(ids[i]),value=float(v) if ok else None,
                         delta=float(v-ref) if ok else None,
                         percent=float(100*(v-ref)/abs(ref)) if ok and ref else None,
                         feasible=ok and not failed,failed=failed))
    eligible=[i for i,row in enumerate(rows) if row['feasible']]
    best=(min if direction=='min' else max)(eligible,key=lambda i:values[i],default=None)
    return dict(objective=objective,baseline=baseline,direction=direction,tolerance=tolerance,
                best=best,rows=rows,checked_constraints=len(tests))

