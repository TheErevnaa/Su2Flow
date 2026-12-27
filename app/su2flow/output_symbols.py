"""SU2 8.6.0 primitive and history symbol checks for structured custom outputs."""
import ast
import re
from .expressions import NAME
from .history_names import conditions,problem,unmet

FLOW={'EULER','NAVIER_STOKES','RANS','INC_EULER','INC_NAVIER_STOKES','INC_RANS',
      'NEMO_EULER','NEMO_NAVIER_STOKES'}
SIMPLE={'FEM_EULER','FEM_NAVIER_STOKES','FEM_LES','HEAT_EQUATION','ELASTICITY'}
BASE={'PRESSURE','DENSITY','TEMPERATURE','ENTHALPY','VELOCITY_X','VELOCITY_Y',
      'LAMINAR_VISCOSITY','EDDY_VISCOSITY','SOUND_SPEED'}
KNOWN=BASE|{'THERMAL_CONDUCTIVITY','CP_TOTAL','TEMPERATURE_VE','VELOCITY_Z'}
INDEXED={'TURB','RAD','SPECIES','SCALAR'}


def contexts(case,scope,dimension=None):
    scopes=case.zone_scopes() if scope=='master' else ()
    selected=[s for s in scopes if 'CUSTOM_OUTPUTS' not in case.keys(s)] if scopes else [scope]
    result=[]
    for target in selected:
        def value(key):
            return case.get(key,target).value
        solver=value('SOLVER')
        if solver not in FLOW|SIMPLE:
            continue
        names=set()
        if solver in FLOW:
            names.update(BASE)
            names.update({'TEMPERATURE_VE'} if solver.startswith('NEMO') else {'THERMAL_CONDUCTIVITY','CP_TOTAL'})
            if dimension==3:
                names.add('VELOCITY_Z')
        scalar=value('KIND_SCALAR_MODEL')
        initial=value('SPECIES_INIT') if scalar=='SPECIES_TRANSPORT' else None
        name=('' if not case.zone_scopes() else 'Whole case' if target=='master' else case.zone_filename(target))
        result.append(dict(scope=target,name=name,solver=solver,primitives=sorted(names),
                           math_problem=value('MATH_PROBLEM'),
                           dimension=dimension,adjoint=value('MATH_PROBLEM')!='DIRECT',
                           turbulence=value('KIND_TURB_MODEL'),radiation=value('RADIATION_MODEL'),
                           scalar=scalar,scalar_count=len(initial) if initial else None,
                           active=sorted(conditions(case,target))))
    return result


def symbols(expr,macros):
    # Syntax was checked by expressions.audit. Track dependencies without
    # constructing an expanded formula or evaluating any user expression.
    names=set()
    def substitute(match):
        names.update(macros[match.group(1)])
        return '0'
    tree=ast.parse(re.sub(r'\$('+NAME+')',substitute,expr),mode='eval')
    skip=set()
    for node in ast.walk(tree):
        if isinstance(node,ast.Call):
            skip.add(node.func)
        elif isinstance(node,ast.Subscript):
            names.add((node.value.id,node.slice.value))
            skip.add(node.value)
    names.update((node.id,None) for node in ast.walk(tree) if isinstance(node,ast.Name) and node not in skip)
    return names


def _pairs(*names):
    return {prefix+name: phase for name in names for prefix, phase in (('RMS_', 'primal'), ('RMS_ADJ_', 'adjoint'))}


# Residuals registered by the paired 8.6.0 output classes (COutputFactory.cpp):
# CFlowCompOutput / CAdjFlowCompOutput, CFlowIncOutput / CAdjFlowIncOutput and
# CHeatOutput / CAdjHeatOutput. Other solvers keep the general phase warning.
_COMPRESSIBLE = ('EULER', 'NAVIER_STOKES', 'RANS')
# CFlowOutput.cpp:1032-1047 and CAdjFlowOutput.cpp:45-51. CElasticityOutput.cpp:165-171 has no adjoint pair.
_TURBULENT = _pairs('NU_TILDE', 'TKE', 'DISSIPATION')
_INCOMPRESSIBLE = _pairs('PRESSURE', 'ENTHALPY', 'TEMPERATURE', 'RAD_ENERGY')
_PHASES = {**dict.fromkeys(_COMPRESSIBLE, _pairs('DENSITY', 'ENERGY')),
           **dict.fromkeys(('INC_EULER', 'INC_NAVIER_STOKES'), _INCOMPRESSIBLE),
           'RANS': {**_pairs('DENSITY', 'ENERGY'), **_TURBULENT}, 'INC_RANS': {**_INCOMPRESSIBLE, **_TURBULENT},
           'ELASTICITY': dict.fromkeys(('RMS_UTOL', 'RMS_RTOL', 'RMS_ETOL', 'RMS_DISP_X', 'RMS_DISP_Y', 'RMS_DISP_Z'), 'primal'),
           'HEAT_EQUATION': _pairs('TEMPERATURE')}


def _phase_dependencies(rows, references, phases):
    """Propagate the verified residuals of each pass through custom Functions.

    The solver registers all output names before lookup. A custom name can
    collide with a built-in. Macros only define $names, never history columns.
    A worklist handles later definitions and cycles without recursion.
    """
    outputs={row[0].strip() for row in rows if row[1].strip()!='Macro'}
    required={}
    consumers={}
    pending=[]
    for row,refs in zip(rows,references):
        name,op=(v.strip() for v in row[:2])
        if op!='Function':
            continue
        required[name]=set()
        for key,index in refs:
            if index is not None:
                continue
            if key in outputs:
                consumers.setdefault(key,set()).add(name)
            elif key in phases:
                pending.append((name,key))
    while pending:
        name,key=pending.pop()
        if key not in required[name]:
            required[name].add(key)
            pending.extend((other,key) for other in consumers.get(name,()))
    return required


def _phase_note(prefix,name,required,refs,phases):
    keys=required[name]
    primal,adjoint=(sorted(k for k in keys if phases[k]==p) for p in ('primal','adjoint'))
    if primal and adjoint:
        raise ValueError(f"{prefix} needs both primal {', '.join(primal)} and adjoint {', '.join(adjoint)}. "
                         'The solver cannot evaluate both in one pass. Save separate Functions and '
                         'combine their histories after export.')
    if not keys:
        return ''
    key=', '.join(primal or adjoint)
    phase='primal' if primal else 'adjoint'
    other='adjoint' if phase=='primal' else 'primal'
    dependencies=sorted(k for k,index in refs if index is None and key in required.get(k,()))
    if dependencies:
        return (f'{prefix} depends on {dependencies[0]}, which needs {key} in the {phase} pass. '
                f'In the {other} pass the solver can substitute zero for a skipped output. '
                'Do not use that result.')
    return (f'{prefix} needs {key} in the {phase} pass. The solver can write zero for this '
            f'Function in the {other} pass when it skips the calculation.')


def _history(prefix,op,profile,refs,custom):
    """Refuse a name SU2 looks for in vain. Returns notes for names that need another setting."""
    notes=[]
    solver,flamelet=profile['solver'],profile.get('scalar')=='FLAMELET'
    for key,index in sorted(refs,key=str):
        if solver in FLOW and op=='Function' and key not in custom and (key in KNOWN or key in INDEXED):
            raise ValueError(f'{prefix} needs history values. Use Probe or a surface operation for {key}.')
        text=problem(solver,key,index,custom,flamelet)
        if text and op=='Function' and profile.get('math_problem')=='DISCRETE_ADJOINT':
            notes.append(f'{prefix} {text} the solver ignores this Function and writes zero.')
        elif text:
            raise ValueError(f'{prefix} {text}')
        elif 'active' in profile:
            missing=unmet(solver,key,profile['active'],index,custom,flamelet)
            if missing:
                notes.append(f"{prefix} reads {key}. The solver writes this field only with {' and '.join(missing)}.")
    return notes


def _where(profile):
    """' in zone / SOLVER', with the zone as the zone list names it. Nothing for a case with one zone."""
    name=profile.get('name',profile['scope'])
    return f" in {name} / {profile['solver']}" if name else ''


def objective_notes(case,scope):
    """CUSTOM_OBJFUNC reads history fields too. COutput.cpp stops on a name it does not have."""
    refs=symbols(str(case.get('CUSTOM_OBJFUNC',scope).value or '0').strip(" '\""),{})
    records=case.get('CUSTOM_OUTPUTS',scope).value
    custom={r.name for r in records if r.type!='Macro'} if isinstance(records,(list,tuple)) else set()
    notes=[]
    for profile in contexts(case,scope):
        try:
            notes+=_history('The objective formula'+_where(profile),'',profile,refs,custom)
        except ValueError as exc:
            notes.append(str(exc))
    return notes


def check(rows,profiles):
    warnings=[]
    custom={row[0].strip() for row in rows if row[1].strip()!='Macro'}
    macros={}
    probes=set()
    references=[]
    for row in rows:
        name,op,expr=(v.strip() for v in row[:3])
        refs=symbols(expr,macros)
        references.append(refs)
        if op=='Macro':
            macros[name]=refs
        elif op=='Probe':
            probes.add(name)
    required={}
    for i,(row,refs) in enumerate(zip(rows,references),1):
        name,op,expr=(v.strip() for v in row[:3])
        if op=='Macro':
            continue
        if op=='Function' and any(k in probes for k,_ in refs) and not probes.intersection(re.findall(NAME,expr)):
            warnings.append(f'{name} uses a probe through a macro. The value can lag by one inner iteration.')
        for profile in profiles:
            solver=profile['solver']
            prefix=f"Output {i} ({name})"+_where(profile)
            if profile['adjoint']:
                warnings.append(f'{prefix} needs separate primal and adjoint history checks.')
                phases=_PHASES.get(solver)
                if phases and profile['math_problem']=='DISCRETE_ADJOINT':
                    if name in phases:
                        warnings.append(f'{prefix} shares a built-in residual name. Rename the custom '
                                        'output to distinguish its values from solver history.')
                    if op=='Function':
                        if solver not in required:
                            required[solver]=_phase_dependencies(rows,references,phases)
                        note=_phase_note(prefix,name,required[solver],refs,phases)
                        if note:
                            warnings.append(note)
                if op=='Function':
                    if (solver in _COMPRESSIBLE and profile['math_problem']=='CONTINUOUS_ADJOINT'
                            and ('RMS_DENSITY',None) in refs
                            and not any(r[0].strip()=='RMS_DENSITY' and r[1].strip()=='Function' for r in rows)):
                        raise ValueError(f'{prefix} cannot read primal RMS_DENSITY in continuous adjoint history. '
                                         'Use RMS_ADJ_DENSITY for the adjoint density residual.')
                    warnings+=_history(prefix,op,profile,refs,custom)
                    continue
                if profile['math_problem']=='CONTINUOUS_ADJOINT':
                    raise ValueError(f'{prefix} accepts only Function records in continuous adjoint output.')
                # Discrete adjoint output skips probes and surfaces. The primal
                # pass still looks up their indexed solver components.
            if solver in SIMPLE:
                if op!='Function':
                    raise ValueError(f'{prefix} accepts only Function records using history values.')
                warnings+=_history(prefix,op,profile,refs,custom)
                continue
            for key,index in sorted(refs,key=str):
                primitive=key in KNOWN or re.fullmatch(r'DENSITY_\d+',key)
                if not primitive and key not in INDEXED:
                    # SU2 8.6.0 parses these prefixes before history lookup.
                    for symbol in INDEXED:
                        if key.startswith(symbol):
                            raise ValueError(f'{prefix} reserves the {symbol} prefix. '
                                             f'Use {symbol}[0] or another active index instead of {key}.')
                    warnings+=_history(prefix,op,profile,{(key,index)},custom)
                    continue
                if key=='VELOCITY_Z' and profile['dimension'] is None and op!='Probe':
                    warnings.append(f'{prefix} needs a 3D mesh for VELOCITY_Z.')
                if key=='VELOCITY_Z' and (profile['dimension']==2 or (op=='Probe' and len(row)==5)):
                    raise ValueError(f'{prefix} cannot use VELOCITY_Z in 2D.')
                if op=='Function':
                    raise ValueError(f'{prefix} needs history values. Use Probe or a surface operation for {key}.')
                if primitive:
                    if index is not None:
                        raise ValueError(f'{prefix} expects a named primitive without an index for {key}.')
                    if key.startswith('DENSITY_') and solver.startswith('NEMO'):
                        warnings.append(f'{prefix} needs a species count check for {key}.')
                    elif key not in profile['primitives'] and key!='VELOCITY_Z':
                        raise ValueError(f'{prefix} has no primitive named {key}.')
                    if key=='SOUND_SPEED' and solver.startswith('INC_'):
                        warnings.append(f'{prefix} maps SOUND_SPEED to the incompressible beta variable.')
                else:
                    if index is None:
                        raise ValueError(f'{prefix} requires a component index for {key}.')
                    if key=='TURB':
                        # CConfig rejects these combinations before its later solver conversion.
                        if solver in ('NAVIER_STOKES','INC_NAVIER_STOKES'):
                            target='INC_RANS' if solver=='INC_NAVIER_STOKES' else 'RANS'
                            raise ValueError(f'{prefix} cannot use TURB[{index}]. Choose {target} '
                                             'with an active turbulence model, or remove the turbulence reference.')
                        count={'SA':1,'SST':2}.get(profile['turbulence'],0) if solver in ('RANS','INC_RANS') else 0
                        if index>=count:
                            raise ValueError(f'{prefix} has no active TURB[{index}] component.')
                    elif key=='RAD':
                        if profile['radiation']!='P1' or index!=0:
                            raise ValueError(f'{prefix} has no active RAD[{index}] component.')
                    elif profile['scalar']=='NONE':
                        raise ValueError(f'{prefix} needs an active scalar model for {key}[{index}].')
                    elif profile.get('scalar_count'):
                        count=profile['scalar_count']
                        if index>=count:
                            raise ValueError(f'{prefix} cannot use {key}[{index}]. SPECIES_INIT defines '
                                             f'{count} transported component(s), indexed 0 through {count-1}.')
                    else:
                        warnings.append(f'{prefix} needs a scalar count check for {key}[{index}].')
    return list(dict.fromkeys(warnings))

