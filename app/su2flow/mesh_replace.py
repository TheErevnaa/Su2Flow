"""Review replacement SU2 geometry without modifying either input file."""
from base64 import b64decode
from core.source_store import HashedBytes
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from . import fem_mesh, su2_reading
from .job_files import is_mesh_of
from .mesh_setup import assignments
from .run_status import successful_status

def filename(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-zA-Z0-9_+-][a-zA-Z0-9_.+-]*\.su2',value,re.I):
        raise ValueError('Use a simple .su2 filename without directories, spaces or configuration delimiters.')
    return value


class Upload:
    """One ordered, hash-checked upload per authenticated API session."""
    def __init__(self):
        self.cancel()

    def cancel(self):
        self.name=None
        self.data=bytearray()
        return True

    def append(self,name,offset,data):
        name=filename(name)
        if type(offset) is not int or offset<0 or not isinstance(data,str):
            raise ValueError('Expected a byte offset and base64 mesh data.')
        chunk=b64decode(data,validate=True)
        if not chunk or len(chunk)>524288:
            raise ValueError('Send 1 to 524288 mesh bytes per request.')
        if offset==0:
            self.cancel()
            self.name=name
        if self.name!=name or offset!=len(self.data):
            raise ValueError('Resume at the next byte of the same file or restart at zero.')
        self.data.extend(chunk)
        return dict(name=name,received=len(self.data))

    def finish(self,digest):
        raw=HashedBytes(self.data)
        if not self.name or raw.digest!=digest:
            raise ValueError('Mesh upload is missing or incomplete. Check the SHA-256 digest.')
        return self.name,raw


def parse(data,name='The mesh file',notes=None):
    """Mesh and reports. ``notes`` receives the marker names that SU2 reads differently."""
    with TemporaryDirectory() as directory:
        path=Path(directory)/'incoming.su2'
        path.write_bytes(data)
        found=su2_reading.review(path,name=name)
        if notes is not None:
            notes.extend(found)
        try:
            mesh,_,reports=fem_mesh.load(path)
        except (ValueError,IndexError,KeyError) as exc:
            text=su2_reading.broken(path,name)
            if text:
                raise ValueError(text) from exc
            raise
    return mesh,reports


def review(old,new,case):
    if [(z.zone_id,z.ndime) for z in old.zones]!=[(z.zone_id,z.ndime) for z in new.zones]:
        raise ValueError('Replacement requires matching zone IDs and dimensions. Use a new project for a different layout.')
    diff=[]
    for a,b in zip(old.zones,new.zones,strict=True):
        before=set(a.marker_names())
        after=set(b.marker_names())
        diff.append(dict(zone=a.zone_id,added=sorted(after-before),retained=sorted(before&after),
                         removed=sorted(before-after),points=[a.npoints,b.npoints],cells=[a.nelements,b.nelements]))
    return dict(zones=diff,**outstanding(diff,new,case))


def _marker_names(case, scope, key):
    """Read marker positions from the 8.6.0 generator, never from numeric payloads."""
    if not case.table.has(key):
        return set()
    codec=case.table.get(key).codec
    expressions=('CUSTOM_OUTPUTS','DEFINITION_DV')
    if key not in expressions and codec not in (
            'marker_list','marker_pairs','marker_stride','marker_enum_values'):
        return set()
    field=case.get(key,scope)
    if not field.is_set:
        return set()
    records=field.value
    if records is None:
        # Imported invalid values retain raw text and separate codec diagnostics.
        # Keep warning about recognizable targets without inspecting formulas.
        raw=field.raw or ''
        if key=='CUSTOM_OUTPUTS':
            groups=re.findall(r'\b(?:AreaAvg|AreaInt|MassFlowAvg|MassFlowInt)\s*'
                              r'\{[^{}]*\}\s*\[([^\]]*)\]',raw)
        elif key=='DEFINITION_DV':
            groups=re.findall(r'\([^|()]*\|([^|()]*)\|',raw)
        else:
            groups=[raw]
        return {token for text in groups for token in re.split(r'[\s(),;]+',text) if token}
    if key in expressions:
        return {name for rec in records for name in rec.markers}
    if codec=='marker_list':
        return set(records)
    if codec=='marker_pairs':
        # CREATE_COPY names the source marker and the new name to create.
        if key=='MARKER_CREATE_COPY':
            return {src for src,_ in records}
        return {name for pair in records for name in pair if name is not None}
    return {name for rec in records for name in (rec.marker,getattr(rec,'partner',None))
            if name is not None}


def outstanding(diff,new,case):
    removed={name for zone in diff for name in zone['removed']}
    scopes=case.zone_scopes()
    if scopes and len(scopes)!=len(diff):
        raise ValueError('Check the CONFIG_LIST count against the replacement zones.')
    # Keep package-wide warnings for names gone from the entire mesh. Check
    # each zone's effective keys against *its own* removals, so an inherited
    # interface list does not flag partners that belonged only to other zones.
    candidates={'master':removed-set(new.all_marker_names()) if scopes else removed}
    candidates.update((scope,set(zone['removed'])) for scope,zone in zip(scopes,diff))
    refs={}
    for scope,names in candidates.items():
        if not names:
            continue
        for key in dict.fromkeys(case.keys()+case.keys(scope)):
            missing=sorted(names.intersection(_marker_names(case,scope,key)))
            if missing:
                refs[scope+'/'+key]=missing
    unassigned=[]
    if len(new.zones)==1 and not case.zone_scopes():
        unassigned=sorted(set(new.all_marker_names())-set(assignments(case)))
    return dict(removed_references=refs,unassigned=unassigned)


def deformation_metrics(old,new):
    """Compare a single SU2_DEF output with its undeformed mesh."""
    import numpy as np
    from core.su2_quality import measures
    if len(old.zones)!=1 or len(new.zones)!=1:
        raise ValueError('Deformation review requires one zone.')
    a,b=old.zones[0],new.zones[0]
    def connectivity(cells):
        return sorted((c[0],*sorted(c[1:])) for c in cells)
    if (a.ndime!=b.ndime or a.npoints!=b.npoints or
            (a.elements!=b.elements and connectivity(a.elements)!=connectivity(b.elements))):
        raise ValueError('The deformed mesh changed point count or cell connectivity.')
    patches={m.name:m.cells for m in a.markers}
    if set(patches)!=set(b.marker_names()) or len(a.markers)!=len(b.markers):
        raise ValueError('The deformed mesh changed boundaries.')
    pts,_,signed=measures(b)
    if not np.isfinite(signed).all() or np.any(signed<=0):
        raise ValueError('The deformed mesh contains nonpositive or invalid signed cell measures.')
    delta=np.linalg.norm(pts-np.asarray(a.points),axis=1)
    if not np.isfinite(delta).all():
        raise ValueError('Invalid mesh displacement.')
    peaks={}
    for m in b.markers:
        if connectivity(m.cells)!=connectivity(patches[m.name]):
            raise ValueError(f'The deformed mesh changed boundary membership for {m.name}.')
        ids=sorted({i for c in m.cells for i in c[1:]})
        peaks[m.name]=float(delta[ids].max(initial=0))
    return dict(peak=float(delta.max()),peak_point=int(delta.argmax()),
                moved=int((delta>1e-9).sum()),min_measure=float(signed.min()),peak_by_marker=peaks)


def deformation_output(project,source):
    """Read the newest matching completed deformation in the open project."""
    import json
    root=Path(project).resolve()
    base=root/'SU2Runs'
    if base.is_symlink() or base.resolve()!=base:
        raise ValueError('Expected a local project run folder.')
    candidates=[]
    for record in base.glob('*/run-status.json'):
        try:
            folder=record.parent
            manifest=folder/'manifest.json'
            if (folder.resolve()!=folder or record.is_symlink() or manifest.is_symlink()
                    or not record.is_file() or not manifest.is_file()):
                continue
            data=json.loads(manifest.read_text(encoding='utf8'))
            if (data['mode'] not in ('deformation','optimization') or data['version']!='8.6.0'
                    or data['target']!='Linux' or not is_mesh_of(data,source)):
                continue
            if data['mode']=='optimization':        # also when it was stopped: its last finished design
                from .run_results import design_mesh
                mesh=design_mesh(folder)
                if mesh:
                    candidates.append((record.stat().st_mtime_ns,mesh.parent,dict(data,mesh_output=mesh.name),{}))
                continue
            run=json.loads(record.read_text(encoding='utf8'))
            if not successful_status(folder, run):
                continue
            candidates.append((record.stat().st_mtime_ns,folder,data,run))
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            continue
    if not candidates:
        raise ValueError('Complete a deformation run with this project mesh first.')
    _,folder,data,run=max(candidates,key=lambda row:row[:2])
    path=folder/filename(data['mesh_output'])
    if path.is_symlink() or path.resolve().parent!=folder or not path.is_file():
        raise ValueError('Missing or invalid deformation output in '+folder.name)
    raw=HashedBytes(path.read_bytes())
    checked='mesh_output_sha256' in run
    if checked and raw.digest!=run['mesh_output_sha256']:
        raise ValueError('The deformation output changed after the mesh deformation run finished. Run again.')
    return path,raw,checked,data['sha256'].get('case.cfg')

