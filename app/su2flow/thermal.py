"""Bind checked formula records to SU2 8.6.0 thermal wall markers."""
from pathlib import Path
import json
from core.su2model import Case
from core.su2model.document import CfgDocument
from .thermal_driver import PREFIX,UNITS,FUNCTIONS,prepare,records,evaluate,number


def options(case):
    return [dict(marker=item.marker,key=key,unit=unit) for key,unit in UNITS.items()
            for item in case.get(key).value or ()]


def read(case):
    return records(case.document().to_text())


def describe(case):
    return dict(rows=read(case),walls=options(case),functions=sorted(FUNCTIONS),
                variables=dict(x='m',y='m',z='m',t='s',pi='dimensionless'))


def validate(case,rows):
    bindings=prepare(rows)
    if not rows:
        return bindings
    from .motion_inputs import moves
    def get(k):
        return case.get(k).value
    if case.zone_scopes() or get('SOLVER')!='HEAT_EQUATION' or get('MATH_PROBLEM')!='DIRECT':
        raise ValueError('Select a single-zone direct heat equation case.')
    if get('SYSTEM_MEASUREMENTS')!='SI' or get('INC_NONDIM')!='DIMENSIONAL':
        raise ValueError('Thermal formulas require SI and dimensional heat settings.')
    if (not get('TIME_DOMAIN') or float(get('TIME_STEP'))<=0 or float(get('UNST_CFL_NUMBER'))!=0 or
            get('TIME_MARCHING') not in ('DUAL_TIME_STEPPING-1ST_ORDER','DUAL_TIME_STEPPING-2ND_ORDER')):
        raise ValueError('Use unsteady dual time stepping with a positive fixed time step.')
    if get('GRID_MOVEMENT')!='NONE' or get('DEFORM_MESH') or moves(case):
        raise ValueError('Thermal formulas currently require a fixed mesh.')
    from .wrapper import read as wrapper_records
    if wrapper_records(case.document().to_text()):
        raise ValueError('One run uses one formula driver. Clear the Python wrapper formulas first.')
    walls=options(case)
    for marker,(key,fn) in bindings.items():
        if [w['key'] for w in walls if w['marker']==marker]!=[key]:
            raise ValueError(f'{marker} needs exactly one matching {key} assignment.')
    return bindings


def sample(case,rows,x,y,z,t):
    bindings=validate(case,rows)
    x,y,z,t=map(number,(x,y,z,t))
    if t<0:
        raise ValueError('Sample time must be nonnegative.')
    return [dict(marker=m,key=k,value=evaluate(k,f,x,y,z,t),unit=UNITS[k])
            for m,(k,f) in bindings.items()]


def updated(case,rows):
    if case.zone_scopes():
        raise ValueError('Thermal formulas currently support a single zone.')
    active=validate(case,rows)
    previous=prepare(read(case))
    if not rows and not previous:
        return case
    external=[m for m in case.get('MARKER_PYTHON_CUSTOM').value or () if m not in previous]
    if external and rows:
        raise ValueError('Review external Python boundaries first. '+', '.join(external))
    doc=case.document()
    body=''.join(line for line in doc.to_text().splitlines(keepends=True) if not line.startswith(PREFIX))
    header=''.join(PREFIX+json.dumps(row,ensure_ascii=True,separators=(',',':'))+doc.newline for row in rows)
    result=Case(CfgDocument.parse(header+body),table=case.table,path=case.path)
    if active or external:
        result.set('MARKER_PYTHON_CUSTOM',tuple(external)+tuple(active))
    elif result.is_set('MARKER_PYTHON_CUSTOM'):
        result.unset('MARKER_PYTHON_CUSTOM')
    return result


def stage(case,mode,ranks,files,errors,warnings,argv):
    from . import wrapper
    try:
        delegated=wrapper.owns(case,mode,ranks)
    except (ValueError,TypeError) as exc:
        errors.append(f'Check the saved wrapper formulas. {exc}')
        return argv
    if delegated:
        # One driver runs the whole case, including adjoint replay of heat flux.
        return wrapper.stage(case,mode,ranks,files,errors,warnings,argv)
    try:
        rows=read(case)
        custom=case.get('MARKER_PYTHON_CUSTOM').value or ()
        if not rows:
            if custom:
                warnings.append('External Python boundaries require a user driver. SU2_CFD does not supply their formulas.')
            return argv
        bindings=validate(case,rows)
        if tuple(bindings)!=tuple(custom):
            raise ValueError('Review thermal formulas and MARKER_PYTHON_CUSTOM together before running.')
        if mode=='check':
            warnings.append('Configuration check only. Formula sampling requires a direct run with pysu2.')
            return argv
        if mode!='direct':
            raise ValueError('Thermal formulas require a Direct run with SU2 8.6.0 pysu2.')
        if 'thermal_driver.py' in files:
            raise ValueError('Reserved thermal driver filename.')
        files['thermal_driver.py']=Path(__file__).with_name('thermal_driver.py').read_bytes()
        warnings.append('Thermal formulas require the SU2 8.6.0 pysu2 module in SU2_RUN.')
        return ['python3','-I','thermal_driver.py']
    except (ValueError,TypeError) as exc:
        errors.append(str(exc))
        return argv
