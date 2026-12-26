"""Package checks across zones: mesh formats, interface geometry and restart names (SU2 8.6.0)."""
from io import TextIOWrapper

import numpy as np

from core.multizone_mesh import MultiZoneMesh
from . import mesh_preflight

TRANSIENT=('EULER','NAVIER_STOKES','RANS','INC_EULER','INC_NAVIER_STOKES','INC_RANS')
EXTENT=0.01   # of the interface diagonal
MEASURE=0.05


def audit_formats(case):
    """CConfig.cpp 3653-3672 and 10731: one shared mesh, or one mesh for every zone."""
    zones=case.zone_scopes()
    if not zones:
        return []
    errors=[]
    shared=case.get('MULTIZONE_MESH').value is not False
    for scope in zones:
        own=case.get('MULTIZONE_MESH',scope).value is not False
        if own!=shared:
            errors.append(f'{scope} / MULTIZONE_MESH must be the same in every configuration.')
    formats={scope:case.get('MESH_FORMAT',scope).value for scope in zones}
    if shared and len({*formats.values(),case.get('MESH_FORMAT').value})>1:
        listed=', '.join(f'{scope} {value}' for scope,value in formats.items())
        errors.append('MESH_FORMAT / One shared mesh has one format. Found '+listed+
                      f" and master {case.get('MESH_FORMAT').value}. For one mesh file per zone set MULTIZONE_MESH= NO.")
    return errors


LEVELS={'DUAL_TIME_STEPPING-1ST_ORDER':1,'TIME_STEPPING':1,'DUAL_TIME_STEPPING-2ND_ORDER':2}


def _solution(case,scope,key='SOLUTION_FILENAME'):
    """Stem and extension from CConfig::GetFilename (9004-9073), or None when they are not known."""
    from .output_names import restart_stem
    def get(key):
        return case.get(key,scope).value
    zones=case.zone_scopes()
    stem=get(key)
    if not stem or get('TIME_MARCHING')=='HARMONIC_BALANCE':
        return None
    stem=restart_stem(stem)
    if zones and case.get('MULTIZONE_ADAPT_FILENAME',scope).value is not False:
        stem+=f'_{zones.index(scope)}'
    return stem,'.dat' if get('READ_BINARY_RESTART') else '.csv'


def primal_names(case,scope):
    """Solution files that a discrete adjoint replays, or None when they are not known."""
    def get(key):
        return case.get(key,scope).value
    known=_solution(case,scope)
    if known is None:
        return None
    stem,ext=known
    if not get('TIME_DOMAIN'):
        return [stem+ext]
    first,count=int(get('UNST_ADJOINT_ITER') or 0),int(get('TIME_ITER') or 0)
    if count<1 or first<count:   # CConfig.cpp 5809
        raise ValueError('UNST_ADJOINT_ITER must be at least TIME_ITER for an unsteady adjoint.')
    # Steps run backwards. Earlier levels start the time scheme.
    start=max(0,first-count-LEVELS.get(get('TIME_MARCHING'),0))
    return [f'{stem}_{step:05d}{ext}' for step in range(start,first)]


def old_geometry(case,scope):
    """CFVMFlowSolverBase.inl 1022: SU2 also reads the last node positions, and only from CSV files."""
    def get(key):
        return case.get(key,scope).value
    kind=get('GRID_MOVEMENT') or 'NONE'
    surface=[k for k in get('SURFACE_MOVEMENT') or () if k!='NONE']
    return (str(get('TIME_MARCHING')).startswith('DUAL_TIME_STEPPING') and not get('DEFORM_MESH')
            and kind!='RIGID_MOTION' and (kind!='NONE' or bool(surface)))


def restart_names(case,scope):
    """Exact restart names, or None when they are not known."""
    def get(key):
        return case.get(key,scope).value
    known=_solution(case,scope)
    if known is None:
        return None
    stem,ext=known
    if not get('TIME_DOMAIN'):
        return [stem+ext]
    levels=LEVELS.get(get('TIME_MARCHING'))
    if levels is None or get('SOLVER') not in TRANSIENT:
        return None
    start=int(get('RESTART_ITER'))
    if start<levels:
        raise ValueError(f'RESTART_ITER must be at least {levels} for {get("TIME_MARCHING")}. '
                         'The solver reads that many earlier time levels.')
    kinds=(ext,'.csv') if ext!='.csv' and old_geometry(case,scope) else (ext,)
    return [f'{stem}_{start-level:05d}{e}' for level in range(levels,0,-1) for e in kinds]


def snapshot(case):
    spec=mesh_preflight.snapshot(case)
    zones=case.zone_scopes()
    if 'skip' not in spec or not zones or case.get('MULTIZONE_MESH').value is not False:
        return spec
    # Separate files: the native SU2 zones can still be checked.
    other={s:case.get('MESH_FORMAT',s).value for s in zones if case.get('MESH_FORMAT',s).value!='SU2'}
    native={s:mesh_preflight.zone_spec(case,s) for s in zones if s not in other}
    return dict(spec,mixed=dict(zones=native,other=other)) if native else spec


def attach(report,spec,open_input):
    mesh_preflight.attach(report,spec,open_input)
    if 'mixed' in spec:
        _mixed(report,spec['mixed'],open_input)
    check=report.get('boundary_check',{})
    rows=[row for row in check.get('interfaces',()) if row.get('distinct_zones')]
    if not rows or 'zones' not in spec:
        return
    try:
        notes=_interfaces(rows,spec['zones'],open_input)
    except (ValueError,IndexError,KeyError,OverflowError) as exc:
        notes=[f'Interface geometry check unavailable · {exc}']
    check['limits']='Boundary ownership, extents and size at the start. Coupling physics is unverified.'
    if notes:
        check['state']='review'
        check['warnings'].extend(notes)
        report['warnings'].extend(notes)


def _mixed(report,spec,open_input):
    before=report['boundary_check']['warnings']
    try:
        result=mesh_preflight.inspect_zones(dict(zones=spec['zones'],interfaces=[]),report['sha256'],open_input)
    except (mesh_preflight.TransitionMeshError,mesh_preflight.NativeFEMError,mesh_preflight.su2_reading.MeshTextError):
        raise
    except (ValueError,IndexError,KeyError,OverflowError) as exc:
        result=dict(state='unavailable',warnings=[f'Boundary check unavailable · {exc}'],limits='')
    result['warnings'].extend(f'{scope} · {fmt} mesh. Its boundaries and interfaces were not checked.'
                              for scope,fmt in spec['other'].items())
    if result['state']!='unavailable':
        result['state']='review'
    result['partial']=True
    report['warnings']=[text for text in report['warnings'] if text not in before]+result['warnings']
    report['boundary_check']=result


def _measure(points,cells):
    total=0.
    for cell in cells:
        corner=points[list(cell[1:])]
        if len(corner)==2:
            total+=float(np.linalg.norm(corner[1]-corner[0]))
        elif len(corner)>2:
            fan=np.cross(corner[1:-1]-corner[0],corner[2:]-corner[0])
            total+=.5*float(np.linalg.norm(fan.sum(axis=0)))
    return total


def _surface(zone,name):
    marker=next(m for m in zone.markers if m.name==name)
    nodes=sorted({int(i) for cell in marker.cells for i in cell[1:]})
    if not nodes:
        raise ValueError(f'{name} is empty.')
    points=np.asarray(zone.points,dtype=float)
    if nodes[0]<0 or nodes[-1]>=len(points):
        raise ValueError(f'{name} references a missing node.')
    part=points[nodes]
    return dict(dim=zone.ndime,low=part.min(axis=0),high=part.max(axis=0),size=_measure(points,marker.cells))


def _interfaces(rows,zones,open_input):
    wanted={}
    for row in rows:
        for name,owners in ((row['owner'],row['owner_zones']),(row['partner'],row['partner_zones'])):
            wanted.setdefault(owners[0],set()).add(name)
    files={}
    for scope,settings in zones.items():
        files.setdefault(settings['mesh'],[]).append(scope)
    found={}
    for name,scopes in files.items():
        if not set(scopes)&set(wanted):
            continue
        with open_input(name) as raw,TextIOWrapper(raw,encoding='utf-8-sig') as stream:
            meshes=MultiZoneMesh.parse(stream.readlines()).zones
        for scope,zone in zip(scopes,meshes):
            for marker in wanted.get(scope,()):
                found[marker]=_surface(zone,marker)
    notes=[]
    for row in rows:
        a,b=found[row['owner']],found[row['partner']]
        title=f"Interface {row['owner']} / {row['partner']}"
        if a['dim']!=b['dim']:
            notes.append(f"{title} joins a {a['dim']}D zone and a {b['dim']}D zone.")
            continue
        scale=max(float(np.linalg.norm(s['high']-s['low'])) for s in (a,b))
        gap=float(max(np.abs(a['low']-b['low']).max(),np.abs(a['high']-b['high']).max()))
        largest=max(a['size'],b['size'])
        difference=abs(a['size']-b['size'])/largest if largest else 0.
        row['geometry']=dict(extent_difference=gap,size=[a['size'],b['size']])
        if gap>EXTENT*scale:
            notes.append(f'{title} · the extents differ by {gap:.4g} mesh units. Check position, scale and units of both zones.')
        elif difference>MEASURE:
            notes.append(f"{title} · the surface sizes differ by {100*difference:.1f} %. Check that both sides cover the same surface.")
    return notes
