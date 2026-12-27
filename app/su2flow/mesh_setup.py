"""FoamMesh schema 2 to the pinned SU2 configuration model."""
from collections import defaultdict
from math import atan2,degrees,hypot,isfinite
import re
from .boundary_names import label
from .mesh_scale import INCHES,computed,us

def frame_review(setup):
    if (setup.get('frame') or {}).get('handedness') == 'left':
        return ('Left-handed FoamMesh frame. Review the axes and set flow angles '
                'and signed rotation by hand on the pages Reference Values and Dynamic Mesh.')
    return ''

def vector(value):
    if not isinstance(value,(list,tuple)) or len(value)!=3 or not all(type(x) in (int,float) and isfinite(x) for x in value):
        raise ValueError('Expected a finite three-component vector in setup data.')
    return tuple(map(float,value))

def fmt(number):
    number=float(number)
    if not isfinite(number):
        raise ValueError('Nonfinite FoamMesh setup value.')
    return format(number,'.15g')

def scalar(value,field):
    if type(value) not in (int,float) or not isfinite(value):
        raise ValueError(f'Expected a finite number for FoamMesh {field}.')
    return value

def group(items):
    return '( '+', '.join(map(str,items))+' )'

def carried_purposes(manifest):
    """Purposes FoamMesh stores on its surfaces, for exported patches that carry none themselves.

    Only recorded purposes count. Two surfaces that disagree about one patch give nothing.
    """
    found={}
    for surface in manifest.get('surfaces') or []:
        if not isinstance(surface,dict) or not surface.get('purpose'):
            continue
        for entry in surface.get('exportedPatches') or []:
            name=entry.get('patch') if isinstance(entry,dict) else entry
            if isinstance(name,str):
                found.setdefault(name,set()).add(str(surface['purpose']))
    return {name:next(iter(kinds)) for name,kinds in found.items() if len(kinds)==1}


def carried_notes(manifest,zone=None):
    """Recorded values that have no SU2 8.6.0 key of the same meaning. Shown, never converted."""
    notes=[]
    number=lambda v:type(v) in (int,float) and isfinite(v)
    unit=(manifest.get('mesh') or {}).get('lengthUnit')
    if unit not in (None,'m'):
        notes.append(f'The mesh coordinates are recorded in {unit}. The solver does not convert them. '
                     'Scale the mesh to metres or use matching units for every value.')
    setup=manifest.get('setup') or {}
    for row in setup.get('surfaces') or []:
        # A failed check means the surface is no patch of this mesh.
        if (row.get('check') or {}).get('status')!='passed' or not number(row.get('hydraulicDiameter')):
            continue
        notes.append(f"{row.get('surfaceName')} · hydraulic diameter {fmt(row['hydraulicDiameter'])}. "
                     'The solver has no such setting. Use it when you choose inlet turbulence values.')
    for row in setup.get('regions') or []:
        name=row.get('regionName') or row.get('region')
        if row.get('material'):
            notes.append(f"{name} · material {row['material']}. Choose its properties in Materials.")
        if number(row.get('density')):
            notes.append(f"{name} · density {fmt(row['density'])}, recorded without a unit. "
                         'Check the unit before entering a material density.')
    for row in setup.get('jumpSurfaces') or []:
        if number(row.get('thickness')) and row['thickness']>0:
            notes.append(f"{row.get('name') or 'Jump surface'} · thickness {fmt(row['thickness'])}. "
                         'The solver has no jump thickness.')
    ratio=((setup.get('domain') or {}).get('body') or {}).get('blockageRatio')
    if number(ratio) and ratio>0:
        notes.append(f'Blockage ratio {fmt(ratio)}. The solver applies no blockage correction.')
    return notes


def transfer(document,case,zone=None):
    m=document['manifest']
    setup=m.get('setup') or {}
    domain=setup.get('domain') or {}
    body=domain.get('body') or {}
    result={'MESH_FILENAME':document['filename'],'MESH_FORMAT':'SU2'}
    notes=[]
    groups=defaultdict(list)
    patches={p['name']:p for p in m['patches']}
    unusable=[k for k in patches if not re.fullmatch(r'[A-Za-z0-9_.:+-]+',k)]
    if unusable:
        raise ValueError(f"The solver cannot use these boundary names: {', '.join(unusable)}. In FoamMesh, rename the surfaces "
                         'with only the letters A to Z, digits and _ . : + -, then press Open in SU2Flow again.')
    def walls(values):
        names=[v.get('patch') if isinstance(v,dict) else v for v in values or []]
        return list(dict.fromkeys(n for n in names if n in patches))
    def add_vector(key,value):
        result[key]=group(map(fmt,vector(value)))
    def pair(relation):
        block=relation.get('jumpSurface') or {}
        names=[]
        for side in ('owner','neighbour'):
            entries=relation.get(side) or []
            if isinstance(entries,dict):
                entries=[entries]
            if len(entries)>1:
                return [None,None]
            marker=entries[0].get('solverName') if entries else None
            patch=block.get(side+'Patch')
            if patch and marker and patch!=marker:
                return [None,None]
            names.append(patch or marker)
        return names
    from collections import Counter
    from .periodic import check
    uses=Counter(n for r in m.get('relations') or [] for n in pair(r))
    paired=set()
    for relation in m.get('relations') or []:
        names=pair(relation)
        label=relation.get('name') or relation.get('kind')
        if not all(name in patches for name in names) or names[0]==names[1]:
            for side in ('owner','neighbour'):
                entries=relation.get(side) or []
                if isinstance(entries,dict):
                    entries=[entries]
                paired.update(entry.get('solverName') for entry in entries)
                paired.add((relation.get('jumpSurface') or {}).get(side+'Patch'))
            notes.append(f'{label} needs two distinct mesh boundaries. Review all sides manually.')
            continue
        if relation.get('kind')=='jump' or relation.get('jumpKind'):
            paired.update(names)
            label=' / '.join(names)
            status=relation.get('verification')
            if isinstance(status,dict):
                status=status.get('status')
            if status!='verified' or any(uses[n]>1 for n in names):
                reason=relation.get('verificationReason') or 'Require a verified, unambiguous pair.'
            elif zone is None:
                reason='Check the two boundaries against the extracted mesh.'
            else:
                from .periodic import check_jump
                reason,_=check_jump(zone,*names)
            if reason:
                notes.append(f'{label} · review jump geometry. {reason}')
            elif (relation.get('jumpKind') or (relation.get('jumpSurface') or {}).get('kind'))=='fan':
                notes.append(f'{label} · matching fan surfaces. Confirm direction and pressure and temperature for MARKER_ACTDISK in boundary settings.')
            else:
                notes.append(f'{label} · no automatic model for this jump. Review its physical conditions.')
            continue
        if relation.get('kind')!='periodic':
            notes.append(f'{label} needs manual coupling settings.')
            continue
        paired.update(names)
        label=' / '.join(names)
        if any(uses[n]>1 for n in names):
            notes.append(f'{label} has overlapping coupling assignments.')
            continue
        verdict=relation.get('verification',relation.get('status'))
        if isinstance(verdict,dict):
            verdict=verdict.get('status')
        if verdict!='verified':
            notes.append(f'{label} periodic pair needs verification before coupling.')
            paired.update(names)
            continue
        transform=relation.get('transform') or {}
        mode=transform.get('transform')
        if mode in ('rotation','rotational') and any(transform.get(key) is None for key in
                ('rotationCentre','rotationAxis','rotationAngleDegrees')):
            notes.append(f'{label} requires a rotation centre, axis and angle.')
            continue
        if mode in ('translation','translational') and transform.get('translation') is None:
            notes.append(f'{label} requires a translation vector.')
            continue
        zero=[0,0,0]
        centre=vector(transform.get('rotationCentre') or zero)
        shift=vector(transform.get('translation') or zero)
        angles=zero
        if transform.get('transform') in ('rotation','rotational'):
            axis=vector(transform['rotationAxis'])
            if sum(abs(x)>1e-10 for x in axis)!=1 or abs(hypot(*axis)-1)>1e-8:
                # Common/include/option_structure.inl 1751-1775 negates each angle for the way back,
                # which undoes a rotation only when it is about one coordinate axis.
                notes.append(f'{label} turns about an axis that is not X, Y or Z. The solver cannot return from it by '
                             'negating the angles. Rotate the mesh so that the axis follows a coordinate axis.')
                paired.update(names)
                continue
            angle=scalar(transform['rotationAngleDegrees'],'rotationAngleDegrees')
            angles=[v*angle for v in axis]
        elif transform.get('transform') not in ('translation','translational'):
            notes.append(f'{label} needs an explicit periodic transform.')
            paired.update(names)
            continue
        if us(case):    # SU2 applies the pair to the mesh in feet and does not convert these values
            centre,shift=([v/INCHES for v in values] for values in (centre,shift))
        tokens=list(map(fmt,(*centre,*angles,*shift)))
        if zone is not None:
            reason,stats=check(computed(zone,case,'master'),*names,tuple(map(float,tokens)))
            if reason:
                notes.append(f'{label} needs manual review. {reason}')
                continue
            notes.append(f"{label} matched {stats['points_per_side']} points per side in both directions.")
        groups['MARKER_PERIODIC'].extend(names+tokens)
        paired.update(names)
    solver=case.get('SOLVER','master').raw or ''
    roles={}
    recorded=carried_purposes(m)
    for name,p in patches.items():
        if name in paired:
            continue
        purpose=re.sub('[ _-]','',str(p.get('purpose') or recorded.get(name) or '').lower())
        key={'symmetry':'MARKER_SYM','symmetryplane':'MARKER_SYM','farfield':'MARKER_FAR',
             'inlet':'MARKER_INLET','outlet':'MARKER_OUTLET','wall':'MARKER_EULER' if solver in ('EULER','INC_EULER') else 'MARKER_HEATFLUX'}.get(purpose)
        roles[name]=key or ''
        if key in ('MARKER_INLET','MARKER_OUTLET','MARKER_HEATFLUX'):
            notes.append(f'{name} · {key} needs physical values.')
        elif key:
            groups[key].append(name)
        elif purpose:
            notes.append(f'{name} · choose a boundary condition.')
        else:
            # A name says nothing certain, and the two sides of a baffle can be set apart.
            other=p.get('basedOn') if p.get('side')=='second' else None
            notes.append(f'{name} · '+(f'second side of {other} · ' if other else '')
                         +'no purpose set in FoamMesh. Choose a boundary condition.')
    for src,dst in [('extentAlongFlow','REF_LENGTH'),('projectedArea','REF_AREA')]:
        value=body.get(src)
        if value is not None and scalar(value,src)>0:
            result[dst]=fmt(value)
    if body.get('centre') is not None:
        for component,v in zip('XYZ',vector(body['centre'])):
            result['REF_ORIGIN_MOMENT_'+component]=fmt(v)
    monitored=walls(body.get('walls') or domain.get('walls'))
    if monitored:
        for key in ('MARKER_MONITORING','MARKER_PLOTTING'):
            groups[key]=monitored
    flow=domain.get('flowAxis')
    up=(setup.get('frame') or {}).get('up')
    review=frame_review(setup)
    if review:
        notes.append(review)
    if flow is not None:
        x,y,z=vector(flow)
        if not hypot(x,y,z):
            raise ValueError('The FoamMesh flow axis must be nonzero.')
        if not review and zone is not None and zone.ndime==2:
            # SU2 takes the 2D direction from AOA in the X-Y plane and never reads SIDESLIP_ANGLE there.
            if hypot(x,y)<=1e-9*hypot(x,y,z):
                notes.append('The FoamMesh flow axis points out of the plane of this 2D mesh. Set the angle of attack yourself.')
            else:
                result['AOA']=fmt(degrees(atan2(y,x)))
                if abs(z)>1e-9*hypot(x,y,z):
                    notes.append('The FoamMesh flow axis has a Z part. The angle of attack of this 2D mesh uses only X and Y.')
        elif not review and up is not None and vector(up)==(0.,0.,1.):
            result.update(AOA=fmt(degrees(atan2(z,x))),SIDESLIP_ANGLE=fmt(degrees(atan2(y,hypot(x,z)))))
        elif not review:
            notes.append('Verify the flow coordinate frame before specifying angles. Automatic conversion requires Z up.')
    parts=setup.get('rotatingParts') or []
    if len(parts)==1:
        part=parts[0]
        if part.get('origin') is not None:
            origin=vector(part['origin'])
            if us(case):    # SU2 reads this origin in feet and the mesh in inches (CConfig.cpp 5354-5368 does not list it)
                origin=[v/INCHES for v in origin]
            add_vector('MOTION_ORIGIN',list(origin))
        moving=walls(part.get('walls'))
        if moving and not review:
            notes.append('Proposed moving walls · '+', '.join(moving)+'. Choose moving walls to apply surface motion.')
        if not review:
            notes.append(f"Rotation axis {part.get('axis')} · specify signed speed and select a motion model.")
    elif parts:
        notes.append('Multiple rotating parts require manual single-zone motion setup.')
    notes.extend(carried_notes(m,zone))
    result.update({k:group(v) for k,v in groups.items() if v})
    return result,roles,notes

WIDTHS={'MARKER_HEATFLUX':2,'MARKER_ISOTHERMAL':2,'MARKER_INLET':6,'MARKER_OUTLET':2,
        'MARKER_SYM':1,'MARKER_EULER':1,'MARKER_FAR':1}


def tokens_for(case,key):
    existing=case.get(key,'master').raw if case.is_set(key,'master') else ''
    return [x.strip() for x in (existing or '').strip(' ()').split(',') if x.strip() and x.strip()!='NONE']


PRIMARY=set(WIDTHS) | {
    'MARKER_PERIODIC','MARKER_ACTDISK','MARKER_CHT_INTERFACE','MARKER_CUSTOM',
    'MARKER_ENGINE_EXHAUST','MARKER_ENGINE_INFLOW','MARKER_FLUID_INTERFACE',
    'MARKER_GILES','MARKER_HEATTRANSFER','MARKER_INTERNAL','MARKER_NEARFIELD',
    'MARKER_PRESSURE','MARKER_RIEMANN','MARKER_SMOLUCHOWSKI_MAXWELL',
    'MARKER_SUPERSONIC_INLET','MARKER_SUPERSONIC_OUTLET','MARKER_ZONE_INTERFACE',
}


def assignments(case,scope='master'):
    result=defaultdict(list)
    for key in dict.fromkeys(case.keys()+case.keys(scope)):
        if key not in PRIMARY:
            continue
        for item in case.get(key,scope).value or ():
            name=getattr(item,'marker',item)
            if isinstance(name,str):
                result[name].append(key)
            partner=getattr(item,'partner',None)
            if partner:
                result[partner].append(key)
    return result


def cleared_roles(previous,case,roles):
    current=assignments(case)
    previous=previous or {}
    known=set(previous.get('cleared',[]))
    for key,width in WIDTHS.items():
        raw=previous.get('written',{}).get(key,'')
        known.update(v.strip() for v in raw.strip(' ()').split(',')[::width])
    return sorted((known & set(roles))-set(current))


USES={'MARKER_MONITORING':'the forces','MARKER_PLOTTING':'the surface output'}


def imported_uses(previous,values=None):
    """{list setting: the walls that any import so far put there}."""
    previous=previous or {}
    found={}
    for key in USES:
        names=list(previous.get('uses',{}).get(key,()))
        for raw in (previous.get('written',{}).get(key,''),(values or {}).get(key,'')):
            names.extend(v.strip() for v in raw.strip(' ()').split(',') if v.strip())
        found[key]=list(dict.fromkeys(names))
    return found


def revision_changes(previous,document,case):
    old={p['name'] for p in previous['manifest']['patches']}
    new={p['name'] for p in document['manifest']['patches']}
    removed=old-new
    refs={}
    for key in case.keys():
        if key.startswith('MARKER_'):
            hits=sorted(removed.intersection(tokens_for(case,key)))
            if hits:
                refs[key]=hits
    return dict(case_id=document['provenance']['caseId'],
                before=previous['manifest']['mesh']['revision'],
                after=document['manifest']['mesh']['revision'],
                added=sorted(new-old),retained=sorted(new & old),removed=sorted(removed),
                removed_references=refs)


def edits(document,case,previous=None,zone=None):
    values,roles,notes=transfer(document,case,zone)
    previous=previous or {}
    current=assignments(case)
    cleared=set(cleared_roles(previous,case,roles))
    for name,suggested in roles.items():
        if name in cleared:
            roles[name]=''
            notes.append(f'{name} · kept the cleared boundary assignment.')
            continue
        prior=previous.get('roles',{}).get(name)
        active=current.get(name,[])
        # A suggestion of the last import that the case never took is no choice of the user.
        keep=active[0] if active else '' if suggested else prior
        if keep:
            roles[name]=keep if keep in WIDTHS else ''
            if suggested and suggested!=keep:
                notes.append(f'{name} · kept {keep} instead of incoming {suggested}.')
    if previous.get('manifest'):
        review=revision_changes(previous,document,case)
        for name in review['removed']:
            notes.append(f'{name} is absent from this revision. Review old boundary assignments.')
        for key,names in review['removed_references'].items():
            notes.append(f"{label(key)} still names {', '.join(names)}, which the new export does not have. Review it before running.")
    before=imported_uses(previous)
    for key in list(values):
        if key in ('MESH_FILENAME','MESH_FORMAT'):
            continue
        if key in USES and not case.is_set(key,'master'):
            offered=[v.strip() for v in values[key].strip(' ()').split(',')]
            removed=[name for name in offered if name in before[key]]
            if removed:
                notes.append(f"{', '.join(removed)} · left out of {USES[key]}, as you removed it after the last import.")
                offered=[name for name in offered if name not in removed]
                if not offered:
                    del values[key]
                    continue
                values[key]=group(offered)
        if key in WIDTHS:
            proposed=[v.strip() for v in values[key].strip(' ()').split(',')]
            fresh=[name for name in proposed if not current.get(name) and roles[name]==key]
            if fresh:
                values[key]=group(tokens_for(case,key)+fresh)
            else:
                del values[key]
            continue
        if key=='MARKER_PERIODIC':
            fields=[v.strip() for v in values[key].strip(' ()').split(',')]
            if any(current.get(n) for i in range(0,len(fields),11) for n in fields[i:i+2]):
                notes.append('Kept existing boundary assignments. Review incoming periodic pairs manually.')
                del values[key]
                continue
        if case.is_set(key,'master'):
            raw=case.get(key,'master').raw
            if raw!=previous.get('written',{}).get(key) or key.startswith('MARKER_'):
                notes.append(f'Kept existing {key}.')
                del values[key]
    return values,roles,notes
