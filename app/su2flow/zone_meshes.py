"""Reversible shared viewport representation of separate SU2 inputs."""
from hashlib import sha256
from pathlib import Path
import json
import re

from core.source_store import StoredBytes
from core.su2model.package import mesh_file_name
from . import su2_reading
from .staging import portable
from .mesh_replace import parse

TAG=b'% SU2Flow zone files v1 '
BOUNDARY=re.compile(rb'(?im)^[ \t]*(?:NZONE|IZONE)[ \t]*=')


def layout(case):
    scopes=case.zone_scopes()
    if len(scopes)<2:
        raise ValueError('Open a master configuration with at least two linked zones.')
    pairs=[]
    for scope in scopes:
        if case.zone_missing(scope):
            raise ValueError(f'Missing configuration for {scope}.')
        if case.get('MESH_FORMAT',scope).value!='SU2' or 'MESH_FILENAME' not in case.keys(scope):
            raise ValueError(f'{scope} must specify its own SU2 mesh. For a shared mesh use Load Mesh → SU2.')
        filename=portable(mesh_file_name(case.get('MESH_FILENAME',scope).value,'SU2'))
        pairs.append((case.zone_filename(scope),filename))
    if len({p.casefold() for _,p in pairs})!=len(pairs):
        raise ValueError('Expected a distinct mesh file for each zone.')
    return pairs


def combined(raw):
    return isinstance(raw,(bytes,StoredBytes)) and raw.startswith(TAG)


def build(folder,pairs):
    root=Path(folder).resolve(strict=True)
    if not root.is_dir():
        raise ValueError('Choose the folder containing the linked zone meshes.')
    result=[TAG+json.dumps(pairs,ensure_ascii=True,separators=(',',':')).encode('ascii'),
            f'\nNZONE= {len(pairs)}'.encode()]
    for i,(_,name) in enumerate(pairs,1):
        path=root/portable(name)
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            raise ValueError(f'Choose a folder containing {name} inside it.')
        su2_reading.review(path,name=name)
        raw=path.read_bytes()
        if BOUNDARY.search(raw) or combined(raw):
            raise ValueError(f'{name} already contains zone headers. Select a single mesh per zone.')
        result.extend((f'\nIZONE= {i}\n'.encode(),raw))
    raw=b''.join(result)
    mesh,reports=parse(raw)
    if len(mesh.zones)!=len(pairs) or any(z.zone_id!=i for i,z in enumerate(mesh.zones)):
        raise ValueError('The loaded meshes do not match configuration order.')
    return raw,mesh,reports


def unpack(raw,case=None):
    if not combined(raw):
        raise ValueError('Load separate SU2 zone meshes first.')
    header,_,body=raw.partition(b'\n')
    pairs=json.loads(header[len(TAG):])
    if not isinstance(pairs,list) or len(pairs)<2:
        raise ValueError('Invalid zone mesh metadata.')
    if case is not None and pairs!=[list(p) for p in layout(case)]:
        raise ValueError('The configuration names, mesh names or zone order changed. Review the loaded zone meshes.')
    parts=re.split(rb'\nIZONE= ([0-9]+)\n',body)
    if parts[0]!=f'NZONE= {len(pairs)}'.encode() or len(parts)!=2*len(pairs)+1:
        raise ValueError('The embedded mesh has inconsistent zone headers.')
    files={}
    for i,(_,name) in enumerate(pairs):
        name=portable(name)
        data=parts[2*i+2]
        if parts[2*i+1]!=str(i+1).encode() or not data or BOUNDARY.search(data) or name in files:
            raise ValueError('Invalid embedded zone mesh.')
        files[name]=data
    return files


def describe(raw):
    return [dict(zone=f'zone{i}',filename=name,bytes=len(data),sha256=sha256(data).hexdigest())
            for i,(name,data) in enumerate(unpack(raw).items())]


def staged(case,active):
    if combined(active):
        return unpack(active,case)
    return {}

