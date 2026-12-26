"""Handbook solids for the SU2 8.6.0 solid heat equation and the elasticity solver."""
from functools import lru_cache
import json
from math import isfinite
from bisect import bisect_left
from .library_corrections import record
from .materials import LIBRARY
from . import material_units

KEYS={'rho':'MATERIAL_DENSITY','cp':'SPECIFIC_HEAT_CP','kappa':'THERMAL_CONDUCTIVITY_CONSTANT'}
UNITS={'rho':'kg/m³','cp':'J/(kg K)','kappa':'W/(m K)'}
# One entry per material in each list (CConfig.cpp 2693-2699, 5285-5289).
MECHANICAL={'E':'ELASTICITY_MODULUS','nu':'POISSON_RATIO','rho':'MATERIAL_DENSITY'}
EXPANSION={'alphav':'MATERIAL_THERMAL_EXPANSION_COEFF'}
STRUCTURAL=(*MECHANICAL.values(),*EXPANSION.values())
MECHANICAL_UNITS={'E':'Pa','nu':'','rho':'kg/m³'}
PROPERTIES=('thermal','structural')


def positive(x):
    return type(x) in (float,int) and isfinite(x) and x>0


@lru_cache(maxsize=1)
def incomplete():
    """Solids with heat capacity and conductivity whose source gives no density. The user supplies it."""
    index=json.loads((LIBRARY/'index.json').read_text(encoding='utf8'))
    available={}
    for entry in index['materials']:
        if entry['category']!='solid' or entry['id'] in records():
            continue
        data=record(json.loads((LIBRARY/entry['file']).read_text(encoding='utf8')))
        constants,functions=data['constants'],data['functions']
        if constants.get('rho') is not None and not positive(constants['rho']):
            continue
        tables={k:functions.get(k+'_table') or functions.get(k) for k in ('cp','kappa')}
        if all(isinstance(f,dict) and _table(f) for f in tables.values()):
            low=max(f['values'][0][0] for f in tables.values())
            high=min(f['values'][-1][0] for f in tables.values())
            if low<=high:
                available[entry['id']]=(dict(data,functions=tables),(low,high))
        elif all(positive(constants.get(k)) for k in ('cp','kappa')):
            available[entry['id']]=(dict(data,functions={}),None)
    return available


def _table(f):
    points=f.get('values') or []
    return (f.get('form')=='table' and len(points)>1 and all(positive(x) and positive(y) for x,y in points)
            and all(a[0]<b[0] for a,b in zip(points,points[1:])))


def missing(material):
    """What the library lacks for the heat equation, or an empty text. Values that the user can supply do not count."""
    if material in records() or material in incomplete():
        return ''
    entry=next((e for e in json.loads((LIBRARY/'index.json').read_text(encoding='utf8'))['materials'] if e['id']==material),None)
    if entry is None or entry['category']!='solid':
        return 'This is not a solid.'
    data=record(json.loads((LIBRARY/entry['file']).read_text(encoding='utf8')))
    names=dict(cp='heat capacity',kappa='thermal conductivity')
    lacks=[text for k,text in names.items() if not positive(data['constants'].get(k)) and not _table(data['functions'].get(k+'_table') or {})
           and not _table(data['functions'].get(k) or {})]
    return ('The library has no '+' and no '.join(lacks)+' for this solid.' if lacks
            else 'Heat capacity and conductivity share no temperature in the library.')


@lru_cache(maxsize=1)
def records():
    index=json.loads((LIBRARY/'index.json').read_text(encoding='utf8'))
    available={}
    for entry in index['materials']:
        if entry['category']!='solid' or entry['flags'].get('source_tool')!='ht':
            continue
        path=(LIBRARY/entry['file']).resolve()
        if not path.is_relative_to((LIBRARY/'solids').resolve()):
            raise ValueError('Invalid solid library path')
        data=record(json.loads(path.read_text(encoding='utf8')))
        if data['id']!=entry['id'] or data['category']!='solid' or data['source']['tool']!='ht':
            raise ValueError('Solid library index mismatch')
        functions=data['functions']
        if not positive(data['constants'].get('rho')):
            continue
        if functions:
            if set(functions)!={'cp','kappa'}:
                continue
            for f in functions.values():
                points=f.get('values',[])
                if (f.get('form')!='table' or f.get('interp')!='linear' or len(points)<2
                    or not all(positive(x) and positive(y) for x,y in points)
                    or any(a[0]>=b[0] for a,b in zip(points,points[1:]))
                    or f['T_range']!=[points[0][0],points[-1][0]]):
                    break
            else:
                low=max(f['T_range'][0] for f in functions.values())
                high=min(f['T_range'][1] for f in functions.values())
                if low<=high:
                    available[data['id']]=(data,(low,high))
        elif all(positive(data['constants'].get(key)) for key in KEYS):
            available[data['id']]=(data,None)
    return available


def usable(prop,x):
    """CFEAElasticity.hpp 217-225 divides by 1+nu and 1-2nu. Expansion may have either sign."""
    if type(x) not in (float,int) or not isfinite(x):
        return False
    return -1<x<.5 if prop=='nu' else True if prop=='alphav' else x>0


@lru_cache(maxsize=1)
def structural_records():
    """Solids with a density and cited values of E and nu at one room temperature."""
    data=json.loads((LIBRARY/'mechanical_room_temperature.json').read_text(encoding='utf8'))
    index={e['id']:e for e in json.loads((LIBRARY/'index.json').read_text(encoding='utf8'))['materials']}
    available={}
    for key,row in data['entries'].items():
        entry=index.get(key)
        if entry is None or entry['category']!='solid':
            continue
        path=(LIBRARY/entry['file']).resolve()
        if not path.is_relative_to((LIBRARY/'solids').resolve()):
            raise ValueError('Invalid solid library path')
        solid=record(json.loads(path.read_text(encoding='utf8')))
        values=dict(E=row['E'],nu=row['nu'],rho=solid['constants'].get('rho'))
        if all(usable(k,v) for k,v in values.items()):
            available[key]=(solid,values,row['citation'],data['T_K'])
    return available


def _kind(properties):
    if properties not in PROPERTIES:
        raise ValueError('Choose thermal or structural properties')
    return properties


def catalogue(query='',properties='thermal'):
    if _kind(properties)=='structural':
        return [dict(id=key,name=row[0]['name'],interval=None) for key,row in structural_records().items()
                if query.casefold() in (key+' '+row[0]['name']).casefold()]
    return [dict(id=key,name=d['name'],interval=bounds) for key,(d,bounds) in records().items()
            if query.casefold() in (key+' '+d['name']).casefold()]


def interpolate(points,t):
    i=bisect_left(points,t,key=lambda p:p[0])
    x,y=points[i]
    if x==t:
        return y
    a,b=points[i-1]
    return b+(y-b)*(t-a)/(x-a)


def _structural(material,temperature):
    if material not in structural_records():
        raise ValueError('Choose a library solid with a density, a modulus of elasticity and a Poisson ratio')
    if temperature is not None:
        raise ValueError('The library gives these values at room temperature only')
    data,values,citation,at=structural_records()[material]
    return dict(material=material,name=data['name'],temperature=None,interval=None,
                fields={key:values[k] for k,key in MECHANICAL.items()},
                units={key:MECHANICAL_UNITS[k] for k,key in MECHANICAL.items()},
                diffusivity=None,source=citation,license=data['source']['licence'],
                cautions=list(data.get('quality',{}).get('cautions',[])),
                limitation=f'Modulus and Poisson ratio at {at:g} K. The density has no stated temperature. '
                           'The solver uses fixed values throughout the case. The library has no thermal expansion for this '
                           'solid, so MATERIAL_THERMAL_EXPANSION_COEFF is not changed.')


def preview(material,temperature=None,properties='thermal',density=None):
    """`density` in kg/m³ is given by the user, and only for a solid whose source has none."""
    if _kind(properties)=='structural':
        return _structural(material,temperature)
    if material not in records() and material not in incomplete():
        raise ValueError('Choose a supported handbook solid')
    data,bounds=records().get(material) or incomplete()[material]
    given=not positive(data['constants'].get('rho'))
    if given and not positive(density):
        raise ValueError('The library has no density for this solid. Enter it in kg/m³.')
    if not given and density is not None:
        raise ValueError('The library supplies the density of this solid. Leave it empty.')
    if bounds:
        if not positive(temperature) or not bounds[0]<=temperature<=bounds[1]:
            raise ValueError(f'Choose a temperature from {bounds[0]:g} to {bounds[1]:g} K')
        limit='Linear interpolation at one temperature. The solver uses fixed values throughout the case.'
    else:
        if temperature is not None:
            raise ValueError('The handbook does not specify a temperature range for this constant')
        limit='Handbook design constants. No temperature range is specified.'
    if given:
        limit='The density is your value. The library has none for this solid. '+limit
        data=dict(data,constants=dict(data['constants'],rho=float(density)))
    values={k:interpolate(data['functions'][k]['values'],temperature) if k in data['functions']
            else data['constants'][k] for k in KEYS}
    fields={key:values[k] for k,key in KEYS.items()}
    return dict(material=material,name=data['name'],temperature=temperature,interval=bounds,
                fields=fields,units={key:UNITS[k] for k,key in KEYS.items()},
                diffusivity=values['kappa']/(values['rho']*values['cp']),
                source=data['source']['url'],license=data['source']['licence'],
                cautions=list(data.get('quality',{}).get('cautions',[])),limitation=limit)


def applicable(session,scope):
    case=session.case
    return (case.get('SOLVER',scope).value=='HEAT_EQUATION'
            and set(KEYS.values())<=session.active[scope])


def structural(session,scope):
    """The elasticity solver runs here."""
    case=session.case
    return (case.get('SOLVER',scope).value=='ELASTICITY'
            and set(STRUCTURAL)<=session.active[scope])


def several(case,scope):
    """Why one library entry cannot be placed in the material lists, or an empty text."""
    counts={}
    for key in STRUCTURAL:
        value=case.get(key,scope).value
        counts[key]=len(value) if isinstance(value,(tuple,list)) else 1
    key=max(counts,key=counts.get)
    if counts[key]<=1:
        return ''
    return (f'This case has {counts[key]} structural materials in {key}. One library entry supplies one material, and it '
            'is not clear which one to replace. Enter the values in the boxes of that material.')


def apply(session,material,temperature=None,scope='master',confirm=False,density=None):
    if confirm is not True:
        raise ValueError('Review and confirm the three solid properties')
    mechanical=structural(session,scope)
    if not mechanical and not applicable(session,scope):
        raise ValueError('Choose a HEAT_EQUATION or ELASTICITY case or solid zone')
    if mechanical and several(session.case,scope):
        raise ValueError(several(session.case,scope))
    result=preview(material,temperature,'structural' if mechanical else 'thermal',density)
    for key in result['fields']:
        existing=session.case.get(key,scope).value
        if isinstance(existing,(tuple,list)) and len(existing)>1:
            raise ValueError('Review multiple entries in '+key+' before importing one solid')
    from .material_review import write_values
    write_values(session,scope,[dict(key=k,value=str(material_units.to_case(session.case,scope,k,v)),scope=scope,raw=True)
                                for k,v in result['fields'].items()])
    return result

