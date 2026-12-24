"""Validate inlet expressions against the current 8.6.0 inlet records."""
from pathlib import Path
import json
from core.su2model import Case
from core.su2model.document import CfgDocument
from .inlet_driver import PREFIX,LABELS,read,compile_rows,sample,check_constants
from .operating import energy
from .thermal_driver import FUNCTIONS,records

SOLVERS=('EULER','NAVIER_STOKES','RANS','INC_EULER','INC_NAVIER_STOKES','INC_RANS')


def options(case):
    inc=str(case.get('SOLVER').value).startswith('INC_')
    types=case.get('INC_INLET_TYPE').value or ()
    result=[]
    for i,item in enumerate(case.get('MARKER_INLET').value or ()):
        kind=(types[i] if i<len(types) else None) if inc else case.get('INLET_TYPE').value
        if kind not in LABELS or (inc!=(kind in ('VELOCITY_INLET','PRESSURE_INLET'))):
            continue
        result.append(dict(marker=item.marker,kind=kind,labels=list(LABELS[kind]),
                           defaults=list(map(float,item.values)),
                           first_active=not inc or energy(case)[0],
                           direction_active=not case.get('INLET_USE_NORMAL').value))
    return result


def describe(case):
    rows=read(case.document().to_text())
    compile_rows(rows)
    return dict(rows=rows,inlets=options(case),functions=sorted(FUNCTIONS),
                variables=dict(x='m',y='m',z='m',t='s',pi='dimensionless'))


def validate(case,rows,dimension=None):
    bindings=compile_rows(rows)
    if not bindings:
        return bindings
    check_constants(bindings,dimension)
    from .motion_inputs import moves
    def get(key):
        return case.get(key).value
    if case.zone_scopes() or get('SOLVER') not in SOLVERS or get('MATH_PROBLEM')!='DIRECT':
        raise ValueError('Select a single-zone direct flow case.')
    if get('SYSTEM_MEASUREMENTS')!='SI':
        raise ValueError('Inlet formulas require SI settings.')
    if (not get('TIME_DOMAIN') or float(get('TIME_STEP'))<=0 or float(get('UNST_CFL_NUMBER'))!=0
            or get('TIME_MARCHING') not in ('DUAL_TIME_STEPPING-1ST_ORDER','DUAL_TIME_STEPPING-2ND_ORDER')):
        raise ValueError('Use fixed-step dual time stepping with a positive time step.')
    if get('GRID_MOVEMENT')!='NONE' or get('DEFORM_MESH') or moves(case):
        raise ValueError('Inlet formulas currently require a fixed mesh.')
    if get('SPECIFIED_INLET_PROFILE') or get('MARKER_PYTHON_CUSTOM') or records(case.document().to_text()):
        raise ValueError('Review the external inlet profile or Python boundary before adding inlet overrides.')
    from .wrapper import read as wrapper_records
    if wrapper_records(case.document().to_text()):
        raise ValueError('One run uses one formula driver. Clear the Python wrapper formulas first.')
    available=options(case)
    for name,(kind,scalars,direction) in bindings.items():
        matching=[a for a in available if a['marker']==name and a['kind']==kind]
        if len(matching)!=1:
            raise ValueError(f'Review {name}. Expected one matching {kind} inlet.')
        if scalars[0] and not matching[0]['first_active']:
            raise ValueError(f'Enable the energy equation before setting temperature on {name}.')
        if direction and not matching[0]['direction_active']:
            raise ValueError(f'{name} uses the mesh normal. Review INLET_USE_NORMAL.')
        if kind=='PRESSURE_INLET' and get('KIND_INCOMP_SYSTEM')=='PRESSURE_BASED':
            raise ValueError('SU2 8.6.0 does not support a pressure inlet with the pressure-based solver.')
    return bindings


def preview(case,rows,x=0,y=0,z=0,t=0,dimension=2):
    result=[]
    for marker,binding in validate(case,rows).items():
        first,second,direction=sample(binding,x,y,z,t,dimension,marker)
        result.append(dict(marker=marker,labels=list(LABELS[binding[0]]),first=first,second=second,direction=direction))
    return result


def updated(case,rows,dimension=None):
    if case.zone_scopes():
        raise ValueError('Use a single zone for inlet overrides.')
    validate(case,rows,dimension)
    doc=case.document()
    body=''.join(line for line in doc.to_text().splitlines(keepends=True) if not line.startswith(PREFIX))
    header=''.join(PREFIX+json.dumps(row,ensure_ascii=True,separators=(',',':'))+doc.newline for row in rows)
    if header+body==doc.to_text():
        return case
    result=Case(CfgDocument.parse(header+body),table=case.table,path=case.path)
    # This edit changes only comment metadata. Keep numeric lines byte-for-byte.
    result._user_changed=True
    return result


def stage(case,mode,ranks,files,errors,warnings,argv):
    try:
        rows=read(case.document().to_text())
        if not rows:
            return argv
        validate(case,rows)
        if mode=='check':
            warnings.append('Inlet formulas are sampled only in direct runs with pysu2.')
            return argv
        if mode!='direct':
            raise ValueError('Use Direct and the SU2 8.6.0 Python wrapper for inlet formulas.')
        for name in ('inlet_driver.py','thermal_driver.py'):
            if name in files:
                raise ValueError('Reserved formula driver filename.')
            files[name]=Path(__file__).with_name(name).read_bytes()
        warnings.append('Inlet formulas require SU2 8.6.0 pysu2 in SU2_RUN.')
        if ranks>1:
            warnings.append('Several ranks need pysu2 built with MPI, and mpi4py for the same MPI.')
        if int(case.get('MGLEVEL').value or 0):
            # python_wrapper_structure.cpp 143-152 refreshes wall values only.
            warnings.append('Inlet formulas reach the finest grid only. Coarse multigrid levels keep the MARKER_INLET values, '
                            'which can slow convergence. Compare a run with MGLEVEL = 0.')
        return ['python3','-I','inlet_driver.py']
    except (ValueError,TypeError) as exc:
        errors.append(str(exc))
        return argv
