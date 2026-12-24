"""P1 source geometry as evaluated by SU2 8.6.0 CRadSolver.cpp."""
import math

from .mesh_scale import computed

CENTER='HEAT_SOURCE_CENTER'
AXES='HEAT_SOURCE_AXES'
POWER='HEAT_SOURCE_VAL'
ANGLE='HEAT_SOURCE_ROTATION_Z'
KEYS=(POWER,ANGLE,CENTER,AXES)
LIMIT='SU2 8.6.0 uses zero for the rotated point Z coordinate. In 3D the source does not follow mesh Z.'


def number(key,value):
    try:
        v=float(value)
    except (ValueError,TypeError):
        raise ValueError(f'{key} needs one number per box.') from None
    if not math.isfinite(v):
        raise ValueError(f'{key} requires a finite number.')
    return v


def parameters(case,scope="master",validate=True):
    result={}
    for key in KEYS:
        value=case.get(key,scope).value
        if key in (CENTER,AXES):
            if not isinstance(value,(tuple,list)) or len(value)!=3:
                raise ValueError(f'{key} needs three components.')
            result[key]=[number(key,v) if validate else float(v) for v in value]
        else:
            result[key]=number(key,value) if validate else float(value)
    return result


def audit(case,scope='master'):
    from .operating import energy
    if not case.get('HEAT_SOURCE',scope).value:
        return [],[]
    if case.get('RADIATION_MODEL',scope).value!='P1':
        return [],['HEAT_SOURCE is inactive without P1 radiation.']
    notes=[LIMIT]
    if not energy(case,scope)[0]:
        notes.append('HEAT_SOURCE requires energy for temperature coupling.')
    try:
        values=parameters(case,scope)
    except ValueError as exc:
        return [str(exc)],notes
    if values[POWER]==0:
        notes.append('HEAT_SOURCE_VAL is zero. The source adds no heat.')
    return [],notes


def coverage(zone,values):
    import numpy as np
    cx,cy,cz=values[CENTER]
    a,b,c=values[AXES]
    angle=math.radians(values[ANGLE])
    u,v=math.cos(angle),math.sin(angle)
    inside=0
    # Keep temporary arrays bounded. Repeat SU2's center translation and subtraction.
    for start in range(0,len(zone.points),65536):
        coords=np.asarray(zone.points[start:start+65536],dtype=float)
        x,y=coords[:,0]-cx,coords[:,1]-cy
        dx=cx+x*u+y*v-cx
        dy=cy-x*v+y*u-cy
        with np.errstate(over='ignore',invalid='ignore',divide='ignore'):
            check=dx**2/a**2+dy**2/b**2
            if zone.ndime==3:
                check+=cz**2/c**2
        if not np.isfinite(check).all():
            raise ValueError('Check heat source radii and coordinates for numerical overflow.')
        inside+=int(np.count_nonzero(check<=1))
    return dict(dimension=zone.ndime,inside=inside,total=len(zone.points),
                limitation=LIMIT if zone.ndime==3 else None)


def loaded_zone(window):
    geometry=getattr(window,'su2_geometry',None)
    if geometry and len(geometry[1].zones)==1:
        return geometry[1].zones[0]


def preview(window,case):
    zone=loaded_zone(window)
    if zone is None or case.zone_scopes():
        raise ValueError('Load a single-zone SU2 mesh and configuration for heat source coverage.')
    errors,warnings=audit(case)
    if errors:
        raise ValueError(errors[0])
    values=parameters(case)
    if zone.ndime==2 and LIMIT in warnings:
        warnings.remove(LIMIT)
    return dict(coverage(computed(zone,case),values),parameters=values,warnings=warnings,
                enabled=bool(case.get('HEAT_SOURCE').value),
                radiation=case.get('RADIATION_MODEL').value)

