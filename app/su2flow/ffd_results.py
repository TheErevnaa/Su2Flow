"""Join scalar and Cartesian SU2_DOT gradients to explicit planar or spatial FFD control-point records."""
from pathlib import Path
import hashlib
import json
import math
import re
from core.su2model.case import Case
from .run_tables import read
from .ffd_gradients import preview_fields


def solver_config(root,name):
    folder=(Path(root)/name).parent
    for file in (('config_GEO.cfg',) if folder.name=='GEOMETRY' else ('config_DOT_AD.cfg','config_DOT.cfg','config_GEO.cfg')):
        candidate=folder/file
        if candidate.is_file() and not candidate.is_symlink() and candidate.resolve().is_relative_to(Path(root).resolve()):
            return candidate
    raise ValueError('No matching gradient projection configuration found for this gradient.')


def settings(path):
    # Parse only the literal solver records. Do not follow CONFIG_LIST or pickle inputs.
    case=Case.new()
    wanted={'DV_KIND','DV_PARAM','MESH_FILENAME'}
    with path.open(encoding='utf-8-sig') as stream:
        for line in stream:
            key,sep,raw=line.partition('%')[0].partition('=')
            key=key.strip().upper()
            if sep and key in wanted:
                if case.is_set(key):
                    raise ValueError('Repeated '+key+' in the gradient projection configuration.')
                case.set_raw(key,raw.strip())
    if any(not case.is_set(k) for k in wanted):
        raise ValueError('Expected DV_KIND, DV_PARAM and MESH_FILENAME in the solver configuration.')
    return case.get('DV_KIND').value,case.get('DV_PARAM').value,case.get('MESH_FILENAME').value


def controls(mesh, *, planar=False):
    dimension=None
    index={}
    tag=None
    with mesh.open(encoding='utf-8-sig') as stream:
        for line in stream:
            if planar and line.lstrip().startswith('NDIME'):
                if dimension is not None:
                    raise ValueError('Ambiguous mesh dimension.')
                dimension=int(line.partition('%')[0].partition('=')[2])
            if not line.lstrip().startswith('FFD_'):
                continue
            key,_,raw=line.partition('%')[0].partition('=')
            if key.strip()=='FFD_TAG':
                tag=raw.strip()
            elif key.strip()=='FFD_CONTROL_POINTS' and tag:
                for _ in range(int(raw)):
                    fields=next(stream,'').partition('%')[0].split()
                    if len(fields)!=6:
                        raise ValueError('Incomplete FFD control point record.')
                    key=(tag,*map(int,fields[:3]))
                    xyz=list(map(float,fields[3:]))
                    if key in index or not all(map(math.isfinite,xyz)):
                        raise ValueError('Repeated or invalid FFD control point.')
                    index[key]=xyz
    if not planar:
        return index
    if dimension!=2:
        raise ValueError('Planar controls require an NDIME=2 mesh.')
    # SetFFDCPChange_2D applies a single Cartesian control to both k layers.
    # Project onto XY only when both source points agree on that location.
    projected={}
    for tag,i,j,k in index:
        lower=index.get((tag,i,j,0))
        upper=index.get((tag,i,j,1))
        if (k not in (0,1) or lower is None or upper is None or lower[2]==upper[2]
                or lower[:2]!=upper[:2]):
            raise ValueError(f'Expected two aligned Cartesian FFD layers at {tag} ({i}, {j}).')
        if k==0:
            projected[tag,i,j]=[*lower[:2],0.]
    return projected


def _component_rows(data, axis, params, dimension):
    """Preserve raw row positions and variable IDs when selecting a subset."""
    for source,entry in enumerate(data.ffd_components):
        if entry['axis']!=axis:
            continue
        index=entry['design_variable']-1
        if not 0<=index<len(params):
            raise ValueError('The projection configuration changed. Refresh the table.')
        record=params[index]
        if (record[0]!=entry['box'] or list(map(float,record[1:1+dimension]))!=entry['indices']
                or list(map(float,record[1+dimension:]))!=entry['direction']):
            raise ValueError('The control point definition changed. Refresh the table.')
        yield source,index,entry['variable'],data['GRADIENT'][source]


def _shared_input(root, mesh):
    """A nested design may borrow only the run's original input mesh."""
    manifest = root / 'manifest.json'
    try:
        if manifest.is_symlink():
            return False
        if manifest.exists():
            if not manifest.is_file() or manifest.stat().st_size > 8 * 1024 * 1024:
                return False
            info = json.loads(manifest.read_text(encoding='utf-8-sig'))
            if 'mesh' in info:
                if info['mesh'] != mesh.name:
                    return False
            else:
                inputs = info['inputs']
                if not isinstance(inputs, dict):
                    return False
                masters = [name for name, roles in inputs.items()
                           if isinstance(roles, list) and 'master mesh' in roles]
                if masters != [mesh.name]:
                    return False
            expected = info['sha256'][mesh.name]
            digest = hashlib.sha256()
            with mesh.open('rb') as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(block)
            return digest.hexdigest() == expected
        case = root / 'case.cfg'
        if case.is_symlink() or not case.is_file() or case.stat().st_size > 1024 * 1024:
            return False
        inputs = []
        with case.open(encoding='utf-8-sig') as stream:
            for line in stream:
                key, sep, value = line.partition('%')[0].partition('=')
                if sep and key.strip() == 'MESH_FILENAME':
                    inputs.append(value.strip())
        return inputs == [mesh.name]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return False


def load(root,name,field='GRADIENT'):
    data=read(root,name)
    variable='DESIGN_VARIABLE' if 'DESIGN_VARIABLE' in data else 'VARIABLE'
    if variable not in data or not isinstance(field,str) or field==variable:
        raise ValueError('Choose a gradient column from the gradient projection or the geometry evaluation.')
    root=Path(root).resolve()
    config=solver_config(root,name)
    if (config.name=='config_GEO.cfg')!=(variable=='DESIGN_VARIABLE'):
        raise ValueError('The gradient convention does not match the solver configuration.')
    kinds,params,mesh_name=settings(config)
    planar=set(kinds)=={'FFD_CONTROL_POINT_2D'}
    if not planar and set(kinds)!={'FFD_CONTROL_POINT'}:
        raise ValueError('This preview requires one family of explicit FFD control points.')
    dimension=2 if planar else 3
    fields=preview_fields(data)
    mapped=planar or (variable=='VARIABLE' and field!='GRADIENT')
    axis=None
    if fields and field not in fields:
        raise ValueError('Choose '+', '.join(fields)+' for this projection.')
    if mapped:
        if field not in fields:
            raise ValueError('Expected verified Cartesian control points for this component.')
        if field not in ('GRADIENT_AMPLITUDE','GRADIENT'):
            axis=field[-1]
        selected=list(_component_rows(data,axis,params,dimension))
        if (not selected or len(kinds)!=len(params)
                or {e['design_variable'] for e in data.ffd_components}!=set(range(1,len(params)+1))):
            raise ValueError('The projection does not match the design variables.')
    else:
        if field not in data:
            raise ValueError('Choose a scalar gradient column from the gradient projection or the geometry evaluation.')
        selected=[(i,n,n,v) for i,(n,v) in enumerate(zip(data[variable],data[field],strict=True))]
        if len(kinds)!=len(params) or len(kinds)!=len(selected):
            raise ValueError('Expected one scalar gradient per control point.')
    if not isinstance(mesh_name,str) or not re.fullmatch(r'[a-zA-Z0-9_.+-]+\.su2',mesh_name,re.I):
        raise ValueError('Expected a local mesh filename.')
    for folder in dict.fromkeys((config.parent,config.parent.parent,root)):
        mesh=folder/mesh_name
        try:
            if (folder.is_relative_to(root) and not mesh.is_symlink() and mesh.is_file()
                    and mesh.resolve(strict=True).is_relative_to(root) and mesh.stat().st_size):
                if (folder==root and config.parent.parent.name.startswith('DSN_')
                        and config.parent.parent.parent.name=='DESIGNS'
                        and root!=config.parent.parent and not _shared_input(root, mesh)):
                    raise ValueError(f'Cannot verify {mesh_name} as the shared input. '
                                     'Restore the matching mesh in the design folder.')
                break
        except OSError:
            continue
    else:
        raise ValueError(f'The design mesh named by the gradient projection is unavailable. Expected {mesh_name}.')
    points=controls(mesh, planar=planar)
    cells=[]
    rows=[]
    lookup={}
    seen=set()
    locations=set()
    for i,(source,number,raw_id,value) in enumerate(selected):
        if not math.isfinite(number) or number!=int(number) or not 0<=number<len(params) or number in seen:
            raise ValueError('Gradient variable IDs must be distinct and zero-based.')
        seen.add(number)
        p=params[int(number)]
        if len(p)!=1+2*dimension:
            raise ValueError('Expected a box tag, lattice indices and a control direction.')
        tag=p[0]
        ijk=list(map(float,p[1:1+dimension]))
        direction=list(map(float,p[1+dimension:]))
        if planar:
            direction.append(0.)
        if axis:
            direction=[float(axis==key) for key in 'XYZ']
        if (not all(math.isfinite(x) and x.is_integer() and x>=0 for x in ijk)
                or not all(map(math.isfinite,direction)) or not any(direction) or not math.isfinite(value)):
            raise ValueError('Expected explicit indices, a nonzero direction and a finite gradient.')
        key=(tag,*map(int,ijk))
        if key not in points or key in lookup:
            raise ValueError(f'Unmatched or ambiguous control point {key}.')
        if mapped and tuple(points[key]) in locations:
            raise ValueError('Multiple controls occupy the same location. Use the raw gradient table.')
        locations.add(tuple(points[key]))
        lookup[key]=i
        rows.append(dict(variable=int(raw_id),box=tag,ijk=list(key[1:]),xyz=points[key],
                         direction=direction,gradient=float(value)))
        if planar:
            rows[-1]['source_ijk']=[[*key[1:],k] for k in (0,1)]
        if mapped:
            rows[-1].update(csv_row=source, design_variable=int(number)+1, axis=axis)
    for key,i in lookup.items():
        for coordinate in range(1,dimension+1):
            neighbour=list(key)
            neighbour[coordinate]+=1
            if tuple(neighbour) in lookup:
                cells.append((i,lookup[tuple(neighbour)]))
    result=dict(table=name,field=field,mesh=mesh.relative_to(root).as_posix(),rows=rows,edges=cells)
    if planar:
        result['dimension']=2
    if mapped and len(rows)==1:
        box=rows[0]['box']
        coordinates=[xyz for key,xyz in points.items() if key[0]==box]
        extent=math.hypot(*(max(a)-min(a) for a in zip(*coordinates)))
        if not math.isfinite(extent) or extent<=0:
            raise ValueError('Cannot size the control point from a degenerate FFD box.')
        result['lattice_extent']=extent
    return result

