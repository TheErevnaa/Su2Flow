"""Fixed liquid density and Cp from one installed CoolProp isobar."""
from functools import lru_cache
import json
import math
import numpy as np
from .materials import LIBRARY
from . import fluid_models
from .material_review import review_lines,write_review,write_values

PREFIX = b'% SU2Flow liquid v1 '
FIELDS = ('INC_DENSITY_INIT', 'SPECIFIC_HEAT_CP')
STALE = 'The liquid review no longer matches the two constants or source table. Review Materials.'


@lru_cache(maxsize=1)
def _index():
    rows = {}
    for path in sorted((LIBRARY/'fluids'/'pure').rglob('*.json')):
        info = json.loads(path.read_text(encoding='utf8'))
        archive = path.with_suffix('.models.npz')
        if info['source']['tool'] != 'CoolProp' or not archive.is_file():
            continue
        for bar in (info.get('derived') or {}).get('isobars', []):
            pressure = int(bar['p'])
            if bar['phase'] == 'liquid' and pressure == bar['p'] and pressure > 0:
                rows[info['id'], pressure] = archive
    return rows


@lru_cache(maxsize=32)
def _data(material, pressure):
    if not isinstance(material, str) or type(pressure) is not int or (material,pressure) not in _index():
        raise ValueError('Choose an installed liquid and its listed pressure in Pa.')
    archive = _index()[material, pressure]
    prefix = f'isobar/{pressure}/liquid/'
    with np.load(archive, allow_pickle=False) as data:
        t, rho, cp, h = (data[prefix+key] for key in ('T','rho','cp','h'))
    if (t.ndim != 1 or h.shape != t.shape or t.shape != rho.shape or cp.shape != t.shape or not np.isfinite(t).all()
            or not np.all(t>0) or not np.all(np.diff(t)>0)):
        raise ValueError('Invalid liquid temperature axis.')
    mask = np.isfinite(rho) & np.isfinite(cp) & (rho>0) & (cp>0)
    # Review filter, independent of SU2. A pressure-line enthalpy slope
    # should agree with the mean endpoint Cp over each interpolation edge.
    with np.errstate(invalid='ignore', divide='ignore', over='ignore'):
        slope = np.diff(h)/np.diff(t)
        discrepancy = abs(slope/(.5*(cp[1:]+cp[:-1]))-1)
    edges = mask[:-1] & mask[1:] & (discrepancy<=.01)
    boundaries = np.flatnonzero(np.diff(np.r_[False,edges,False]))
    return [(t[a:b+1],rho[a:b+1],cp[a:b+1]) for a,b in boundaries.reshape(-1,2)]


@lru_cache(maxsize=1)
def _rows():
    rows = []
    for material,pressure in _index():
        for t,_,_ in _data(material,pressure):
            rows.append((material,pressure,float(t[0]),float(t[-1])))
    return rows


def catalogue(query=''):
    return [dict(material=m,pressure=p,minimum=a,maximum=b) for m,p,a,b in _rows()
            if query.casefold() in m.casefold()]


def compatible(case,scope):
    get = lambda key: case.get(key,scope).value
    cp = get('SPECIFIC_HEAT_CP')
    return (get('SOLVER') in fluid_models.INCOMPRESSIBLE and get('SYSTEM_MEASUREMENTS')=='SI'
            and get('INC_DENSITY_MODEL')=='CONSTANT' and len(cp or ())==1)


def written(case,scope):
    """SU2 reads INC_DENSITY_INIT also without the energy equation, but then no heat capacity (CIncEulerSolver.cpp 294, 331)."""
    return fluid_models.written(case,scope,'CONSTANT_DENSITY')


def _positive(x):
    return type(x) in (float,int) and math.isfinite(x) and x>0


def _fit(material,pressure,minimum,maximum,temperature):
    if not all(_positive(x) for x in (minimum,maximum,temperature)) or not minimum<maximum:
        raise ValueError('Use an increasing interval in kelvin.')
    if not minimum<=temperature<=maximum:
        raise ValueError('Include INC_TEMPERATURE_INIT in the reviewed interval.')
    for t,rho,cp in _data(material,pressure):
        if t[0]<=minimum and maximum<=t[-1]:
            break
    else:
        raise ValueError('Stay inside one continuous liquid interval with valid density and Cp.')
    grid = np.unique(np.r_[minimum,t[(t>minimum)&(t<maximum)],temperature,maximum])
    values={}
    for key,source,unit in zip(FIELDS,(rho,cp),('kg/m³','J/(kg K)')):
        # Relative error against a positive linear segment reaches its maximum at an endpoint.
        ref = np.interp(grid,t,source)
        value = float(np.interp(temperature,t,source))
        errors = abs(value/ref-1)
        worst = int(errors.argmax())
        values[key] = dict(value=value,unit=unit,error=float(errors[worst]),worst=float(grid[worst]))
    return values


def preview(session,material,pressure,minimum,maximum,scope='master'):
    if scope not in session.active or not set(written(session.case,scope))<=session.active[scope] or not compatible(session.case,scope):
        raise ValueError('Use SI incompressible flow with constant density and one Cp.')
    temp = float(session.case.get('INC_TEMPERATURE_INIT',scope).value or 0)
    values = {k:v for k,v in _fit(material,pressure,minimum,maximum,temp).items() if k in written(session.case,scope)}
    return dict(material=material,pressure=pressure,temperature=temp,interval=[minimum,maximum],
                properties=values,max_error=max(row['error'] for row in values.values()),
                source=_index()[material,pressure].relative_to(LIBRARY).as_posix())


def apply(session,material,pressure,minimum,maximum,tolerance,scope='master',confirm=False,accept=False):
    if confirm is not True or type(tolerance) not in (int,float) or not 0<=tolerance<1:
        raise ValueError('Confirm this transfer and choose a fractional tolerance below one.')
    result = preview(session,material,pressure,minimum,maximum,scope)
    if accept and result['max_error']>tolerance:
        tolerance = fluid_models.accepted(result['max_error'])
    if result['max_error']>tolerance:
        raise ValueError('The constant-property error exceeds the reviewed tolerance.')
    fields = [dict(key=k,value=str(info['value']),raw=True,scope=scope)
              for k,info in result['properties'].items()]
    review = [material,pressure,minimum,maximum,result['temperature'],tolerance]
    write_values(session,scope,fields,PREFIX,lambda case:write_review(case,scope,PREFIX,review))
    return result


def saved(case,scope):
    origin = case.get(FIELDS[0],scope).inherited_from or scope
    lines = review_lines(case.document(origin),PREFIX)
    if not lines:
        return None,''
    try:
        if len(lines)!=1 or len(lines[0])>512:
            return None,STALE
        m,p,a,b,t,tol = json.loads(lines[0])
        if type(tol) not in (float,int) or not 0<=tol<math.inf:
            return None,STALE
        fit = _fit(m,p,a,b,t)
        cp, = case.get(FIELDS[1],scope).value
        for key,value in zip(written(case,scope),(case.get(FIELDS[0],scope).value,cp)):
            if not math.isclose(float(value),fit[key]['value'],rel_tol=1e-12) or fit[key]['error']>tol:
                return None,STALE
        return dict(material=m,pressure=p,minimum=a,maximum=b,temperature=t,tolerance=tol),''
    except (ValueError,KeyError,TypeError,ArithmeticError,OSError,RecursionError):
        return None,STALE


def audit(case,scope):
    if case.get('SOLVER',scope).value not in fluid_models.INCOMPRESSIBLE:
        return [],[]
    review,note=saved(case,scope)
    if not review:
        return [],[note] if note else []
    if not compatible(case,scope):
        return [],['The saved liquid transfer used a constant-density SI case. Review Materials.']
    t=case.get('INC_TEMPERATURE_INIT',scope).value
    if t is None or not review['minimum']<=float(t)<=review['maximum']:
        return ['INC_TEMPERATURE_INIT is outside the reviewed liquid range. Review Materials.'],[]
    return [],[]

