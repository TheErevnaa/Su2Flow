"""Single-isobar transport conversions from FoamFlow to SU2 8.6 SI fields."""
from functools import lru_cache
import json
from math import isfinite
from zipfile import ZipFile
import numpy as np
from numpy.polynomial import Polynomial
from . import library_corrections, library_notes, library_points, material_units
from .materials import LIBRARY

MODELS={'CONSTANT_VISCOSITY':('MU_CONSTANT',),
        'CONSTANT_CONDUCTIVITY':('THERMAL_CONDUCTIVITY_CONSTANT',),
        'SUTHERLAND':('MU_REF','MU_T_REF','SUTHERLAND_CONSTANT'),
        'POLYNOMIAL_VISCOSITY':('MU_POLYCOEFFS',),
        'POLYNOMIAL_CONDUCTIVITY':('KT_POLYCOEFFS',)}


@lru_cache(maxsize=1)
def sources():
    result={}
    for p in sorted((LIBRARY/'fluids').rglob('*.json')):
        data=library_corrections.record(json.loads(p.read_text(encoding='utf8')))
        path=p.with_suffix('.models.npz')
        bars=(data.get('derived') or {}).get('isobars',[])
        if not bars or not path.is_file() or data['source']['tool']!='CoolProp':
            continue
        with ZipFile(path) as z:
            names=set(z.namelist())
        for bar in bars:
            pressure,phase=int(bar['p']),bar['phase']
            if pressure!=bar['p'] or phase not in ('gas','liquid','supercritical'):
                continue
            prefix=f'isobar/{pressure}/{phase}/'
            if prefix+'T.npy' not in names:
                continue
            fields=[k for k in ('mu','kappa') if prefix+k+'.npy' in names]
            if not fields:
                continue
            model=(data.get('models') or {}).get('gas.sutherland')
            if phase!='gas' or not model or model.get('p')!=pressure:
                model=None
            key=(data['id'],phase,pressure)
            result[key]=(path,prefix,dict(material=data['id'],name=data['name'],pressure=pressure,
                phase=phase,interval=bar['T_range'],properties=fields,source=p.relative_to(LIBRARY).as_posix(),
                stored=model and model['T_range']),model)
    return result


def valid_spans(x,y):
    mask=np.isfinite(y)&(y>0)
    breaks=np.flatnonzero(np.diff(np.r_[False,mask,False]))
    return [[float(x[a]),float(x[b-1])] for a,b in breaks.reshape(-1,2) if b-a>=6]


@lru_cache(maxsize=1)
def usable():
    entries=[]
    for key,(_,_,row,_) in sources().items():
        ranges={prop:valid_spans(*samples(*key,prop)[:2]) for prop in row['properties']}
        ranges={prop:spans for prop,spans in ranges.items() if spans}
        if ranges:
            entries.append(dict(row,properties=list(ranges),ranges=ranges))
    return entries


def catalogue(query='',model=None):
    if model is not None and model not in MODELS:
        raise ValueError('Unknown transport model')
    from copy import deepcopy
    rows=[]
    for row in usable():
        if query.casefold() not in (row['material']+' '+row['name']).casefold():
            continue
        if model=='SUTHERLAND' and row['phase']!='gas':
            continue
        if model and ('kappa' if model.endswith('_CONDUCTIVITY') else 'mu') not in row['properties']:
            continue
        if model:
            prop='kappa' if model.endswith('_CONDUCTIVITY') else 'mu'
            for interval in row['ranges'][prop]:
                stored=None
                if model=='SUTHERLAND' and row['stored']:
                    low=max(interval[0],row['stored'][0])
                    high=min(interval[1],row['stored'][1])
                    if low<high:
                        stored=[low,high]
                rows.append(deepcopy(dict(row,interval=interval,stored=stored)))
        else:
            rows.append(deepcopy(row))
    return rows


@lru_cache(maxsize=32)
def samples(material,phase,pressure,prop,raw=False):
    """`raw` keeps the bad points, as versions before library_points did."""
    item=sources().get((material,phase,pressure))
    if not item or prop not in item[2]['properties']:
        raise ValueError('Select an available material, phase, property and pressure in Pa')
    path,prefix,row,stored=item
    with np.load(path,allow_pickle=False) as data:
        kept={k:data[prefix+k] for k in {'T','h','cp','rho','mu',prop} if prefix+k in data.files}
    if not raw:
        kept=library_corrections.withhold(library_points.clean(kept),material,phase,pressure)
    x,y=kept['T'],kept[prop]
    if x.ndim!=1 or x.shape!=y.shape or not np.all(np.diff(x)>0) or not np.isfinite(x).all():
        raise ValueError('Invalid temperature axis')
    return x,y,row,stored


@lru_cache(maxsize=16)
def _library_record(source):
    # The path comes from sources(), never from a preview request.
    return library_corrections.record(json.loads((LIBRARY/source).read_text(encoding='utf8')))


def _polynomial_origin(row, prop):
    data=_library_record(row['source'])
    path=row['phase']+'.polynomial'
    fit=(data.get('models') or {}).get(path)
    version=data['source'].get('version','')
    source=f'CoolProp {version}'.strip()
    note=f'{source} samples refitted in K, powers 0 to 4.'
    origin=dict(method='isobar_refit', source=source, temperature='K',
                powers=list(range(5)), stored_coefficients_used=False)
    if isinstance(fit,dict) and fit.get('p')==row['pressure']:
        coeffs=fit.get(prop+'Coeffs')
        if isinstance(coeffs,list):
            order=max((i for i,c in enumerate(coeffs) if c),default=0)
            origin['alternative']=dict(model=path,slots=len(coeffs),degree=order,
                                       meets_tolerance=fit.get('meets_tolerance'))
            if order>4:
                note+=f' The stored degree {order} fit cannot be copied into five terms.'
            if fit.get('meets_tolerance') is False:
                note+=' The unused library fit failed its own tolerance.'
    return origin,note


def preview(material,phase,pressure,model,minimum,maximum,stored=False,temperature=None):
    """A constant is taken at `temperature`, or at the middle of the interval when it is not given."""
    return _preview(material,phase,pressure,model,minimum,maximum,stored,temperature=temperature)


def _preview(material,phase,pressure,model,minimum,maximum,stored=False,raw=False,temperature=None):
    if model not in MODELS or type(stored)!=bool:
        raise ValueError('Select a transport model and a boolean stored flag')
    if not all(type(v) in (int,float) and isfinite(v) and v>0 for v in (pressure,minimum,maximum)):
        raise ValueError('Use positive finite temperatures in K and pressure in Pa')
    if temperature is not None and (not model.startswith('CONSTANT_') or type(temperature) not in (int,float)
                                    or not minimum<=temperature<=maximum):
        raise ValueError('Only a constant is taken at one temperature, which lies inside the interval')
    prop='kappa' if model.endswith('_CONDUCTIVITY') else 'mu'
    x,y,row,original=samples(material,phase,pressure,prop,raw)
    if not x[0]<=minimum<maximum<=x[-1]:
        raise ValueError(f'Use an increasing interval within {x[0]:.8g}–{x[-1]:.8g} K')
    if model=='SUTHERLAND' and phase!='gas':
        raise ValueError('Sutherland requires gas data')
    if not any(a<=minimum<maximum<=b for a,b in valid_spans(x,y)):
        raise ValueError(' '.join(filter(None,('Select one continuous interval of valid property data.',
            library_corrections.reason(material,phase,pressure,(prop,),minimum,maximum)))))
    points=x[(x>=minimum)&(x<=maximum)]
    if len(points)<6 and not model.startswith('CONSTANT_'):
        raise ValueError('Include at least six source temperatures')
    t=np.unique(np.concatenate([points,np.linspace(minimum,maximum,513)]))
    ref=np.interp(t,x,y)
    if not np.isfinite(ref).all() or min(ref)<=0:
        raise ValueError('Missing or nonpositive transport data within this interval')
    if stored:
        if model!='SUTHERLAND' or not original:
            raise ValueError('No stored Sutherland model for this isobar')
        a,b=original['T_range']
        if not a<=minimum<maximum<=b:
            raise ValueError(f'Stored fit is valid from {a:g} to {b:g} K')
        scale,shift=original['As'],original['Ts']
    elif model=='SUTHERLAND':
        # T^1.5 / mu = T / As + Ts / As. Fit relative residuals.
        z=t**1.5/ref
        offset,slope=Polynomial.fit(t,z,1,w=1/z).convert().coef
        if slope<=0:
            raise ValueError('Nonpositive inverse Sutherland scale')
        scale,shift=1/float(slope),float(offset/slope)
    if model=='SUTHERLAND':
        if not (isfinite(scale) and scale>0 and isfinite(shift) and shift>=0):
            raise ValueError('The selected data do not yield a physical Sutherland fit')
        tref=(minimum+maximum)/2
        mu=scale*tref**1.5/(tref+shift)
        fields=dict(MU_REF=str(mu),MU_T_REF=str(tref),SUTHERLAND_CONSTANT=str(shift))
        pred=mu*(t/tref)**1.5*(tref+shift)/(t+shift)
    elif model.startswith('CONSTANT_'):
        midpoint=(minimum+maximum)/2 if temperature is None else temperature
        value=float(np.interp(midpoint,x,y))
        fields={MODELS[model][0]:str(value)}
        pred=np.full_like(t,value)
    else:
        fit=Polynomial.fit(t,ref,4,w=1/ref).convert()
        coeff=np.pad(fit.coef,(0,5-len(fit.coef)))
        fields={MODELS[model][0]:'( '+', '.join(format(v,'.17g') for v in coeff)+' )'}
        pred=fit(t)
        for root in fit.deriv().roots():
            if np.isreal(root) and minimum<root.real<maximum and fit(root.real)<=0:
                raise ValueError('Polynomial becomes nonpositive between samples')
    if not np.isfinite(pred).all() or min(pred)<=0:
        raise ValueError('Invalid transport prediction')
    error=abs(pred-ref)/ref
    i=int(error.argmax())
    idx=np.unique(np.append(np.linspace(0,len(t)-1,41,dtype=int),i))
    result=dict(material=material,model=model,phase=phase,pressure=pressure,source=row['source'],
        interval=[minimum,maximum],stored=stored,fields=fields,unit='Pa s' if prop=='mu' else 'W/(m K)',
        samples=len(t),source_points=len(points),max_sample_relative_error=float(error[i]),
        worst_temperature=float(t[i]),curve=[[float(t[j]),float(ref[j]),float(pred[j])] for j in idx],
        limitation=(f'Constant evaluated at {midpoint:g} K. ' if model.startswith('CONSTANT_') else '')+
                   'One phase and pressure. Error sampled against interpolated CoolProp data. The solver does not enforce the temperature interval. Only the displayed transport fields change.')
    if model.startswith('CONSTANT_'):
        result['temperature']=midpoint
    if model.startswith('POLYNOMIAL_'):
        result['provenance'],note=_polynomial_origin(row,prop)
        result['limitation']=note+' Error uses interpolated samples at one phase and pressure. The solver can extrapolate beyond this range.'
    warnings=library_notes.notes(material,phase,pressure,{'T':x,prop:y},(prop,),minimum,maximum)
    if warnings:
        result['limitation']=' '.join([*warnings,result['limitation']])
    return result


def applicable(session,scope,model):
    case=session.case
    get=lambda k:case.get(k,scope).value
    inc=get('SOLVER') in ('INC_NAVIER_STOKES','INC_RANS')
    if model not in MODELS or inc and get('SYSTEM_MEASUREMENTS')!='SI':
        return False
    if not inc and (get('SOLVER') not in ('NAVIER_STOKES','RANS') or model.startswith('POLYNOMIAL_')):
        return False
    from .fluid_models import effective
    fluid=effective(case,scope)
    if fluid=='FLUID_MIXTURE':
        return False
    if inc and model=='SUTHERLAND' and (fluid not in ('INC_IDEAL_GAS','INC_IDEAL_GAS_POLY')
                                      or get('INC_DENSITY_MODEL')!='VARIABLE'):
        return False
    selector='CONDUCTIVITY_MODEL' if model.endswith('_CONDUCTIVITY') else 'VISCOSITY_MODEL'
    return get(selector)==model and set(MODELS[model])<=session.active[scope]


def apply(session,material,phase,pressure,model,minimum,maximum,tolerance,stored=False,scope='master',confirm=False,temperature=None,accept=False):
    if confirm is not True or type(tolerance) not in (int,float) or not 0<=tolerance<1:
        raise ValueError('Confirm the transfer and set a relative tolerance from zero to below one')
    if not applicable(session,scope,model):
        raise ValueError('Choose a compatible viscous flow case and the matching transport model')
    result=preview(material,phase,pressure,model,minimum,maximum,stored,temperature)
    if accept and result['max_sample_relative_error']>tolerance:
        from .fluid_models import accepted
        tolerance=accepted(result['max_sample_relative_error'])
    if result['max_sample_relative_error']>tolerance:
        raise ValueError('The sampled error exceeds the selected tolerance')
    case=session.case
    initial=material_units.state(case,scope)
    if initial is None or not minimum<=float(initial)<=maximum:
        raise ValueError('Initial or freestream temperature is outside the reviewed interval')
    if not model.startswith('POLYNOMIAL_'):
        for k in MODELS[model]:
            v=case.get(k,scope).value
            if isinstance(v,(tuple,list)) and len(v)>1:
                raise ValueError('Review species-specific transport entries before importing')
    fields=[dict(key=k,value=v if v.startswith('(') else str(material_units.to_case(case,scope,k,v)),raw=True,scope=scope)
            for k,v in result['fields'].items()]
    from .material_review import write_values
    from .transport_review import _prefix,remember
    write_values(session,scope,fields,_prefix(MODELS[model][0]),lambda draft: remember(draft,scope,result,tolerance))
    return result

