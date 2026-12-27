"""Independent FoamMesh standalone and committed project handoff reader."""
import base64
import hashlib
import json
from math import isfinite
from pathlib import Path
import re
import struct
from tempfile import SpooledTemporaryFile
from zipfile import ZipFile,BadZipFile
from zlib import crc32
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from .mesh_content import KEYS

# Apply Windows rules to archive entries even when the reader runs on Linux.
try:
    from ntpath import isreserved as _windows_reserved
except ImportError:  # Python 3.11 and 3.12 predate ntpath.isreserved.
    from pathlib import PureWindowsPath

    def _windows_reserved(part):
        return PureWindowsPath(part).is_reserved()

AGAIN='In FoamMesh, open the Export page and press Open in SU2Flow again.'
EMPTY=('No SU2 mesh has been handed over in this FoamMesh project yet, or it was meshed again since. '
       'In FoamMesh, make the mesh for SU2, open the Export page and press Open in SU2Flow.')
OPENFOAM=('This FoamMesh project holds an OpenFOAM mesh. SU2 cannot read it. In FoamMesh, choose Gmsh and the target '
          'solver SU2, make the mesh again, open the Export page and press Open in SU2Flow.')
DAMAGE='This FoamMesh file is damaged or incomplete. '+AGAIN
NAME=('SU2 cannot use the mesh name {}. In FoamMesh, give the model a name with only the letters A to Z, digits '
      'and _ . + -, then press Open in SU2Flow again.')
GRADES=('good','fair','poor')
STOPPED='mesh_check_did_not_finish'
HEADER=struct.Struct('<8sHHI8sI')

class HandoffError(ValueError):
    pass

def require(valid,message=DAMAGE):
    if not valid:
        raise HandoffError(message)

def metadata(raw):
    """Do not let JSON last-key-wins or nonfinite values select setup data."""
    def unique(pairs):
        result={}
        for key,value in pairs:
            require(key not in result,'The description in this FoamMesh file has a duplicate field. '+AGAIN)
            result[key]=value
        return result
    def finite(token):
        value=float(token)
        require(isfinite(value),'The description in this FoamMesh file has a nonfinite number. '+AGAIN)
        return value
    try:
        return json.loads(raw,object_pairs_hook=unique,parse_constant=finite,parse_float=finite)
    except RecursionError:
        raise HandoffError(DAMAGE) from None

def safe(name):
    require(isinstance(name,str) and all(c not in name for c in ('\\',':','\0','<','>','"','|','?','*'))
            and all(ord(c)>=32 for c in name)
            and all(part and not part.endswith(('.',' ')) and not _windows_reserved(part)
                    for part in name.split('/')),'Unsafe name inside this FoamMesh file. '+AGAIN)
    return name

def header(file,offset):
    file.seek(offset)
    raw=file.read(HEADER.size)
    require(len(raw)==HEADER.size)
    magic,kind,flags,key,nonce,size=HEADER.unpack(raw)
    require(magic==b'FOAMMESH' and kind in (1,2),'This is not a FoamMesh project. Choose the .foammesh file that FoamMesh saved.')
    require(KEYS,'This copy of SU2Flow has no FoamMesh key and cannot open this file. Export the mesh from FoamMesh as .su2.')
    require(key in KEYS,'This file comes from a newer FoamMesh. Update SU2Flow to read it.')
    return raw,kind,flags,key,nonce,size

def unpack(file,offset,length,prefix):
    raw,kind,_,key,nonce,size=header(file,offset)
    require(kind==1 and 1024<=size<=64*1024**2,'Invalid FoamMesh stream or chunk size.')
    cipher=AESGCM(KEYS[key])
    remaining=length-len(raw)
    with SpooledTemporaryFile(max_size=16*1024**2) as stream:
        i=0
        while remaining:
            count=min(remaining,size+16)
            require(count>16 and i<2**32)
            part=file.read(count)
            require(len(part)==count)
            remaining-=count
            index=i.to_bytes(4,'big')
            stream.write(cipher.decrypt(nonce+index,part,raw+index+bytes([int(remaining==0)])))
            i+=1
        with ZipFile(stream) as archive:
            result={}
            seen=set()
            for item in archive.infolist():
                path=safe(item.orig_filename)
                require(path.casefold() not in seen and path==item.filename)
                seen.add(path.casefold())
                if not path.startswith(prefix):
                    continue
                name=path[len(prefix):]
                if name in ('directory.json','handoff.json','provenance.json','quality/checkMesh.json'):
                    require(item.file_size<=16*1024**2,'FoamMesh metadata is too large.')
                elif name.startswith('su2/') and name.lower().endswith('.su2'):
                    require(item.file_size<=2**31-1,'This mesh exceeds the in-memory import limit.')
                    require(not any(n.startswith('su2/') for n in result),'Expected a single SU2 mesh.')
                else:
                    continue
                result[name]=archive.read(item)
            return result

def entries(file):
    length=file.seek(0,2)
    raw,kind,flags,key,_,_=header(file,0)
    if kind==1:
        return unpack(file,0,length,'')
    require(flags&4 and struct.unpack_from('<QI',raw,16)==(28,64))
    commits=[]
    for _ in range(2):
        slot=file.read(32)
        require(len(slot)==32)
        generation,start,size,crc=struct.unpack_from('<QQII',slot)
        if generation and start and size and crc32(slot[:20])==crc:
            commits.append((generation,start,size))
    require(commits)
    generation,start,size=max(commits)
    require(start>=92 and size<=16*1024**2 and start+size<=length)
    directory=metadata(unpack(file,start,size,'')['directory.json'])
    require(all(type(directory[k]) is int for k in
                ('schemaVersion','flags','key_id','generation','directory_offset')))
    require(directory['schema']=='foammesh.project' and directory['schemaVersion']==1 and
            directory['flags']==flags and directory['key_id']==key and
            directory['generation']==generation and directory['directory_offset']==start)
    occupied=[(start,start+size)]
    handoff=None
    for name,record in directory['parts'].items():
        if record is None:
            continue
        a,n=record['offset'],record['length']
        require(type(a) is int and type(n) is int and a>=92 and n>28 and a+n<=length)
        require(all(a>=end or a+n<=begin for begin,end in occupied))
        occupied.append((a,a+n))
        if name=='handoff':
            require(header(file,a)[0]==base64.b64decode(record['header'],validate=True))
            handoff=(a,n)
    require(handoff,EMPTY)
    return unpack(file,*handoff,'foammesh/handoff/')

def read_entries(path):
    path=Path(path)
    require(path.suffix.lower() in ('.foammesh','.foamesh'),'Select a saved FoamMesh project.')
    try:
        with path.open('rb') as file:
            return entries(file)
    except HandoffError:
        raise
    except (InvalidTag,BadZipFile,KeyError,ValueError,IndexError,TypeError,AttributeError,RuntimeError,OverflowError,struct.error):
        raise HandoffError(DAMAGE) from None

def grade(manifest):
    """FoamMesh's word for the mesh and its reason, or None. It never decides whether a mesh loads."""
    details=manifest.get('meshDetails')
    check=details.get('checkMesh') if isinstance(details,dict) else None
    check=check if isinstance(check,dict) else {}
    word,text=check.get('level'),check.get('levelLine')
    if word not in GRADES:
        words={v for v in (manifest.get('validation') or {}).values() if isinstance(v,str) and v in GRADES}
        if len(words)!=1:
            return None
        word,text=words.pop(),''
    return dict(level=word,text=text if isinstance(text,str) else '')

def refuse_failed(validation):
    failures=validation.get('failures')
    codes=[row.get('code') if isinstance(row,dict) else row for row in failures] if isinstance(failures,list) else []
    require(not codes or any(code!=STOPPED for code in codes),
            'The mesh check in FoamMesh did not finish, so it is not known whether this mesh is good. '
            'Check the mesh again in FoamMesh, then press Open in SU2Flow again.')
    require(validation['status']=='passed' and not failures,
            'FoamMesh found faults in this mesh. Correct the mesh in FoamMesh, then press Open in SU2Flow again.')

def decode(files):
    require('handoff.json' in files,EMPTY)
    manifest=metadata(files['handoff.json'])
    require(manifest.get('target')!='openfoam',OPENFOAM)
    require(manifest.get('schema')=='foammesh-handoff' and manifest.get('schemaVersion')==2,
            'This SU2Flow cannot read this version of the FoamMesh file. Update both programs, then press Open in SU2Flow again.')
    mesh=manifest['mesh']
    require(manifest.get('target')=='su2' and mesh.get('root')=='su2' and manifest.get('route')=='gmsh',
            'SU2Flow needs a Gmsh mesh for SU2. In FoamMesh, choose Gmsh and the target solver SU2, make the mesh again and press Open in SU2Flow.')
    require(len(mesh['files'])==1 and len(manifest['regions'])==1,'SU2Flow needs one mesh with one zone in the FoamMesh file. '+AGAIN)
    name,meta=next(iter(mesh['files'].items()))
    require(re.fullmatch(r'[A-Za-z0-9_.+-]+\.su2',name,re.I),NAME.format(name))
    safe(name)
    raw=files['su2/'+name]
    require(type(meta['bytes']) is int and len(raw)==meta['bytes'] and hashlib.sha256(raw).hexdigest()==meta['sha256'],
            'The SU2 mesh does not match the size or SHA-256 in its description. '+AGAIN)
    provenance=metadata(files['provenance.json'])
    require(provenance['caseId'] and mesh['revision'] and
            provenance.get('meshRevision',mesh['revision'])==mesh['revision'])
    refuse_failed(manifest['validation'])
    return dict(manifest=manifest,provenance=provenance,filename=name,raw=raw,
                quality=metadata(files.get('quality/checkMesh.json',b'{}')))

def read(path):
    try:
        return decode(read_entries(path))
    except HandoffError:
        raise
    except (TypeError,AttributeError,KeyError,ValueError,IndexError):
        raise HandoffError(DAMAGE) from None

def topology(document,path):
    from core.mesh_tools import load
    mesh,_,reports=load(path)
    require(len(mesh.zones)==1,'SU2Flow needs one zone in the FoamMesh mesh. '+AGAIN)
    zone=mesh.zones[0]
    m=document['manifest']
    counts=m['regions'][0]['counts']
    require(type(counts['points']) is int and type(counts['cells']) is int and
            (counts['points'],counts['cells'])==(zone.npoints,zone.nelements),'The mesh does not have the point and cell counts of its description. '+AGAIN)
    patches=m['patches']
    require(len(patches)==len(zone.markers) and all(type(patch['nFaces']) is int for patch in patches) and
            {patch['name']:patch['nFaces'] for patch in patches}=={marker.name:len(marker.cells) for marker in zone.markers},
            'The boundary names or face counts of the mesh differ from its description. '+AGAIN)
    return mesh,reports
