"""Embed immutable SU2 inputs in the native project's atomic HDF5 save image."""
import io
from typing import NamedTuple


class ZoneSnapshot(NamedTuple):
    selected: str
    sources: tuple
    frames: tuple = ()
    time: str | None = None
    moving: bool = False



from .series import Series,timeline
import json
from time import sleep
from hashlib import sha256
import h5py
from core.source_store import CHUNK,HashedBytes,StoredBytes,check_cancel,digest_of,keep,receive
import numpy as np
from core.su2model.case import Case, Scope
from core.su2model.document import CfgDocument

ROOT='su2flow_v1'
STEP=1<<20      # bytes written to a dataset at once

def configs(case):
    return tuple((case.document(s).to_bytes(),case._scope(s).missing) for s in case.scopes())

def rebuild(records):
    # No filesystem resolution of CONFIG_LIST entries on project open.
    case=Case(CfgDocument.from_bytes(records[0][0],scope='master'))
    names=case._config_list()
    if len(names)!=len(records)-1:
        raise ValueError('Embedded zone count differs from CONFIG_LIST')
    for i,(name,(raw,missing)) in enumerate(zip(names,records[1:])):
        sid=f'zone:{i}'
        case._scopes[sid]=Scope(sid,CfgDocument.from_bytes(raw,scope=sid),
                                case._scope('master'),filename=name,missing=missing)
    return case

def append(path,records,mesh,solution,field,cgns=None):
    """Write the SU2 data into the HDF5 file ``path``. For a worker: the window waits for no step of it."""
    with h5py.File(path,'a') as db:
        write_group(db,records,mesh,solution,field,cgns)
        db.flush()      # a full disk is an error here, not in the close


def embed(image,records,mesh,solution,field,cgns=None):
    stream=io.BytesIO(image)
    with h5py.File(stream,'a') as db:
        write_group(db,records,mesh,solution,field,cgns)
    return stream.getvalue()


def write_group(db,records,mesh,solution,field,cgns=None):
    if ROOT in db:
        del db[ROOT]
    group=db.create_group(ROOT)
    def put(key,data):
        raw=np.frombuffer(data,dtype='u1')
        if len(raw)<=STEP:
            ds=group.create_dataset(key,data=raw,compression='lzf')
        else:       # HDF5 keeps the interpreter lock while it compresses, so in short steps on whole chunks
            ds=group.create_dataset(key,shape=raw.shape,dtype='u1',compression='lzf')
            step=max(1,STEP//ds.chunks[0])*ds.chunks[0]
            for start in range(0,len(raw),step):
                ds[start:start+step]=raw[start:start+step]
                sleep(0)
        # A private file could have been damaged on disk, so it is hashed again before it is saved.
        ds.attrs['sha256']=data.verify().digest if isinstance(data,StoredBytes) else digest_of(data)
    for i,(raw,_) in enumerate(records):
        put(f'cfg{i}',raw)
    if mesh is not None:
        put('mesh',mesh)
    if cgns is not None:
        if not mesh or not mesh.startswith(b'% SU2Flow CGNS source SHA256 '+digest_of(cgns).encode()+b'\n'):
            raise ValueError('CGNS source does not match the saved mesh.')
        put('cgns_source',cgns)
    series=zones=None
    if isinstance(solution,ZoneSnapshot):
        def store_zones(prefix,entries):
            files=[]
            for i,(name,suffix,raw) in enumerate(entries):
                put(f'{prefix}{i}',raw)
                files.append((name,suffix))
            return files
        zones=dict(selected=solution.selected,moving=solution.moving)
        if solution.frames:
            zones['time']=solution.time
            zones['frames']=[(t,store_zones(f'zone_frame{j}_',entries))
                             for j,(t,entries) in enumerate(solution.frames)]
        else:
            zones['files']=store_zones('zone_result',solution.sources)
    elif isinstance(solution,Series):
        series=dict(selected=solution.selected,frames=[],moving=solution.moving)
        for i,(time,suffix,raw) in enumerate(solution.frames):
            put(f'frame{i}',raw)
            series['frames'].append((time,suffix))
    elif solution:
        put('solution',solution[1])
    put('manifest',json.dumps(dict(missing=[m for _,m in records],mesh=mesh is not None,
        cgns=cgns is not None,zones=zones,series=series,suffix=solution[0] if solution and not series and not zones else None,field=field)).encode())

def embedded(path):
    """Whether a project file holds SU2 data. Reads no dataset."""
    with h5py.File(path,'r') as db:
        return ROOT in db

def _pieces(ds,cancelled):
    """The dataset in bounded reads that end on its compression chunks."""
    size=ds.shape[0]
    row=ds.chunks[0] if ds.chunks else CHUNK
    step=max(1,CHUNK//row)*row
    for start in range(0,size,step):
        check_cancel(cancelled)
        yield ds[start:start+step]

def read(path,*,with_cgns=False,cancelled=None,say=None,staged=False):
    """The saved SU2 project, or None. Every dataset is checked against its SHA-256.

    ``staged`` keeps the mesh and solutions in private files, so saved frames are never
    all in memory. ``cancelled`` and ``say`` serve a worker thread."""
    with h5py.File(path,'r') as db:
        if ROOT not in db:
            return None
        if not isinstance(db.get(ROOT,getlink=True),h5py.HardLink):
            raise ValueError('Invalid SU2 project link')
        group=db[ROOT]
        def get(key,suffix=None):
            check_cancel(cancelled)
            if not isinstance(group.get(key,getlink=True),h5py.HardLink):
                raise ValueError(f'Missing embedded SU2 data for {key}')
            ds=group[key]
            if ds.dtype!='u1' or ds.ndim!=1 or ds.is_virtual or ds.external:
                raise ValueError(f'Invalid SU2 dataset {key}')
            size,expected=ds.shape[0],ds.attrs['sha256']
            if staged and suffix and size:
                if say:
                    say(f'Reading saved data · {key} · {size/1024**2:.1f} MB…')
                try:
                    return receive(_pieces(ds,cancelled),key+suffix,size,expected,cancelled)
                except ValueError as exc:
                    raise ValueError(f'SU2 checksum failed for {key}') from exc
            raw,value,start=np.empty(size,dtype='u1'),sha256(),0
            for part in _pieces(ds,cancelled):
                value.update(part)
                raw[start:start+len(part)]=part
                start+=len(part)
            if value.hexdigest()!=expected:
                raise ValueError(f'SU2 checksum failed for {key}')
            return HashedBytes(raw,expected)
        meta=json.loads(get('manifest'))
        suffix=meta['suffix']
        if suffix is not None and (suffix not in ('.csv','.dat','.vtk','.vtu','.cgns') or not meta['mesh']):
            raise ValueError('Invalid embedded solution')
        records=[(get(f'cfg{i}'),m) for i,m in enumerate(meta['missing'])]
        solution=(suffix,get('solution',suffix)) if suffix else None
        series=meta.get('series')
        zones=meta.get('zones')
        if zones is not None:
            if not meta['mesh'] or suffix or series is not None:
                raise ValueError('Conflicting embedded zone solutions')
            moving=zones.get('moving',False)
            if type(moving) is not bool:
                raise ValueError('Invalid embedded mesh motion setting')
            def zone_files(prefix,entries):
                sources=[]
                for i,(name,ext) in enumerate(entries):
                    if name!=f'zone{i}' or ext not in ('.csv','.dat','.vtk','.vtu'):
                        raise ValueError('Invalid embedded zone file')
                    sources.append((name,ext,get(f'{prefix}{i}',ext)))
                if len(sources)<2 or zones['selected'] not in {s[0] for s in sources}:
                    raise ValueError('Invalid embedded zone selection')
                return tuple(sources)
            if 'frames' in zones:
                ordered=timeline((t,zone_files(f'zone_frame{j}_',entries))
                                 for j,(t,entries) in enumerate(zones['frames']))
                if ('files' in zones or zones['time'] not in dict(ordered)
                        or len({len(entries) for _,entries in ordered})!=1):
                    raise ValueError('Invalid embedded zone timeline')
                solution=ZoneSnapshot(zones['selected'],(),tuple(ordered),zones['time'],moving)
            else:
                solution=ZoneSnapshot(zones['selected'],zone_files('zone_result',zones['files']),moving=moving)
        if series is not None:
            frames=[]
            for i,(time,ext) in enumerate(series['frames']):
                if ext not in ('.csv','.dat','.vtk','.vtu','.cgns') or not meta['mesh'] or suffix:
                    raise ValueError('Invalid embedded series')
                frames.append((time,(ext,get(f'frame{i}',ext))))
            ordered=timeline(frames)
            if series['selected'] not in dict(ordered):
                raise ValueError('Unknown selected frame')
            moving=series.get('moving',False)
            if type(moving) is not bool or (moving and any(ext not in ('.vtk','.vtu') for _,(ext,_) in ordered)):
                raise ValueError('Invalid embedded moving series')
            solution=Series(series['selected'],tuple((t,*data) for t,data in ordered),moving)
        mesh=get('mesh','.su2') if meta['mesh'] else None
        if isinstance(mesh,StoredBytes):    # the parser reads the file, the project keeps the bytes
            mesh=keep(mesh)
        result=rebuild(records),mesh,solution,meta['field']
        source=binding=None
        if meta.get('cgns'):
            from .cgns_sections import verify
            source=get('cgns_source')
            binding=verify(source,result[1])
            if binding is None:
                raise ValueError('Expected named volume sections in the embedded CGNS source.')
        return (*result,source,binding) if with_cgns else result
