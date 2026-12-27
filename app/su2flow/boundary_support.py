"""Which SU2 8.6.0 solver applies which boundary marker.

CIntegration.cpp 85-197 and CStructuralIntegration.cpp 107-160 call one virtual function for each marker type. A solver
that does not override the function runs the empty one of CSolver.hpp 994-1291, so nothing acts on the surface and SU2 does
not say so. The discontinuous Galerkin (DG) solver has its own list and stops for any other type (CFEM_DG_EulerSolver.cpp
6297-6347). SUPPORT is the whole table. To add a marker, add a row there.
"""
from typing import NamedTuple

from .plain_names import name as plain_name

EULER,VISCOUS='EULER',('NAVIER_STOKES','RANS')
COMPRESSIBLE=(EULER,*VISCOUS)
INC_VISCOUS=('INC_NAVIER_STOKES','INC_RANS')
INC=('INC_EULER',*INC_VISCOUS)
NEMO_VISCOUS=('NEMO_NAVIER_STOKES',)
NEMO=('NEMO_EULER',*NEMO_VISCOUS)
DG_VISCOUS=('FEM_NAVIER_STOKES','FEM_LES','FEM_RANS')
DG=('FEM_EULER',*DG_VISCOUS)
HEAT=('HEAT_EQUATION',)
SOLID=('ELASTICITY',)
FLOW=(*COMPRESSIBLE,*INC,*NEMO)
SOLVERS=(*FLOW,*DG,*HEAT,*SOLID)
WALLS=(*VISCOUS,*INC_VISCOUS)
ENGINES=('MARKER_ACTDISK','MARKER_ENGINE_INFLOW','MARKER_ENGINE_EXHAUST')

# Marker: the solvers that apply it.
SUPPORT={
    'MARKER_EULER':(*FLOW,*DG,*HEAT),
    'MARKER_FAR':(*FLOW,*DG,*HEAT),
    'MARKER_SYM':(*FLOW,*DG,*HEAT,*SOLID),
    'MARKER_PERIODIC':(*FLOW,*DG,*HEAT),
    'MARKER_INLET':(*COMPRESSIBLE,*INC,*DG,*HEAT),
    'MARKER_OUTLET':(*FLOW,*DG,*HEAT),
    'MARKER_SUPERSONIC_INLET':(*COMPRESSIBLE,*NEMO),
    'MARKER_SUPERSONIC_OUTLET':(*COMPRESSIBLE,*NEMO,*DG),
    'MARKER_RIEMANN':(*COMPRESSIBLE,*DG),
    'MARKER_GILES':COMPRESSIBLE,
    **dict.fromkeys(ENGINES,COMPRESSIBLE),
    'MARKER_ISOTHERMAL':(*WALLS,*NEMO_VISCOUS,*DG_VISCOUS,*HEAT),
    'MARKER_HEATFLUX':(*WALLS,*NEMO_VISCOUS,*DG_VISCOUS,*HEAT),
    'MARKER_HEATTRANSFER':WALLS,
    'MARKER_SMOLUCHOWSKI_MAXWELL':NEMO_VISCOUS,
    'MARKER_CHT_INTERFACE':(*WALLS,*HEAT),
    'MARKER_FLUID_INTERFACE':(*FLOW,*HEAT),
    'MARKER_INTERNAL':(*FLOW,*HEAT,*SOLID),       # No condition by design.
    'MARKER_NEARFIELD':COMPRESSIBLE,
    'MARKER_CUSTOM':(*COMPRESSIBLE,*INC,*DG),
    **dict.fromkeys(('MARKER_CLAMPED','MARKER_PRESSURE','MARKER_LOAD','MARKER_DISPLACEMENT','MARKER_DAMPER'),SOLID),
    'MARKER_NORMAL_DISPL':(),                     # Read by CConfig only.
}
NAMES={'MARKER_ACTDISK':'actuator disk','MARKER_ENGINE_INFLOW':'engine inflow','MARKER_ENGINE_EXHAUST':'engine exhaust'}
# (marker, solvers): advice in place of the list of solvers.
ADVICE=(
    ('MARKER_NORMAL_DISPL',SOLVERS,'Use MARKER_DISPLACEMENT with the ELASTICITY solver.'),
    ('MARKER_INLET',NEMO,'Use MARKER_SUPERSONIC_INLET or MARKER_FAR.'),
    ('MARKER_SUPERSONIC_INLET',DG,'Use MARKER_RIEMANN to set the inlet state, or MARKER_FAR.'),
    ('MARKER_HEATTRANSFER',(*NEMO_VISCOUS,*DG_VISCOUS,*HEAT),'Use MARKER_HEATFLUX or MARKER_ISOTHERMAL.'),
    *((key,SOLID,'Set WEAKLY_COUPLED_HEAT_EQUATION= YES to solve the temperature as well.')
      for key in ('MARKER_ISOTHERMAL','MARKER_HEATFLUX','MARKER_CHT_INTERFACE')),
    ('MARKER_ISOTHERMAL',('EULER','INC_EULER','NEMO_EULER','FEM_EULER'),'Use MARKER_EULER, or a viscous solver.'),
    ('MARKER_HEATFLUX',('EULER','INC_EULER','NEMO_EULER','FEM_EULER'),'Use MARKER_EULER, or a viscous solver.'),
)
DISPATCH=('85-197','CIntegration.cpp')


class Finding(NamedTuple):
    """``offered`` tells whether the type stays in the lists. ``level`` is error or warning."""
    key: str
    text: str
    lines: str
    source: str
    level: str='error'
    offered: bool=False


def reader(case,scope):
    def get(key):
        try:
            return case.get(key,scope).value
        except (KeyError,ValueError):
            return None
    return get


def names(value):
    """The marker names of a list value. NONE stands for an empty list."""
    found=[]
    for row in value if isinstance(value,(tuple,list)) else ():
        parts=row if isinstance(row,(tuple,list)) else (getattr(row,'marker',row),getattr(row,'partner',None))
        found+=[str(p) for p in parts if p is not None]
    return [n for n in found if n.upper()!='NONE']


def solver_name(value):
    """The solver as the page General names it."""
    return plain_name('SOLVER',value)


def _advice(key,solver):
    for name,solvers,text in ADVICE:
        if name==key and solver in solvers:
            return text
    allowed=[solver_name(s) for s in SUPPORT[key]]
    if len(allowed)==1:
        return f'It needs the solver {allowed[0]}.'
    # Semicolons, as some solver names hold a comma.
    return 'It needs one of these solvers: '+'; '.join(allowed[:-1])+'; or '+allowed[-1]+'.'


def solid_heat(get):
    """ELASTICITY that also runs the heat solver on its mesh (CFEAIteration.cpp 68-102, CSolverFactory.cpp 181-186)."""
    return get('SOLVER') in SOLID and get('WEAKLY_COUPLED_HEAT_EQUATION') is True


THERMAL=('MARKER_ISOTHERMAL','MARKER_HEATFLUX','MARKER_CHT_INTERFACE')


def _solver_rule(get,key):
    solver=get('SOLVER')
    if key not in SUPPORT or solver not in SOLVERS or solver in SUPPORT[key] or key in THERMAL and solid_heat(get):
        return None
    advice=_advice(key,solver)
    solver_text=solver_name(solver)
    if key=='MARKER_NORMAL_DISPL':
        return Finding(key,'The solver never applies this displacement. '+advice,'107-160','CStructuralIntegration.cpp')
    if key=='MARKER_INLET' and solver in NEMO:
        return Finding(key,f'The solver stops, because {solver_text} has no working inlet. '+advice,'BC_Inlet','CNEMOEulerSolver.cpp')
    if solver in DG:
        if key=='MARKER_SUPERSONIC_INLET':
            return Finding(key,f'{solver_text} ignores the values entered here and applies the free stream. '+advice,
                           '6310-6314','CFEM_DG_EulerSolver.cpp')
        return Finding(key,f'The solver stops, because {solver_text} does not have this condition. '+advice,'6297-6347','CFEM_DG_EulerSolver.cpp')
    if key=='MARKER_NEARFIELD':
        return Finding(key,f'{solver_text} applies no condition here. The boundary only suits a surface inside the mesh. '+advice,
                       *DISPATCH,'warning')
    if solver in SOLID:                 # the surface moves freely, which SU2 solves without a stop
        return Finding(key,f'{solver_text} does not apply this condition, so the surface stays free. '+advice,'107-160',
                       'CStructuralIntegration.cpp','warning')
    source=DISPATCH
    return Finding(key,f'{solver_text} does not apply this condition, so nothing acts on the surface. '+advice,*source)


def _turbulent(get):
    return get('SOLVER') in ('RANS','INC_RANS') and get('KIND_TURB_MODEL') not in (None,'NONE')


def _engine_sst(get,key,continuous):
    if _turbulent(get) and get('KIND_TURB_MODEL')=='SST':
        return Finding(key,'The SST model has no condition at this surface, so the turbulence there is wrong. Use SA.',
                       '100-115','CIntegration.cpp','warning')


def _engine_scalars(get,key,continuous):
    extra=[name for name,on in (('the transition model',_turbulent(get) and get('KIND_TRANS_MODEL') not in (None,'NONE')),
                                ('the species model',get('KIND_SCALAR_MODEL') not in (None,'NONE'))) if on]
    if extra:
        return Finding(key,'Only the flow is treated at this surface. The solver applies no condition for '+' and '.join(extra)+'.',
                       '100-115','CIntegration.cpp','warning',True)


def _transfer_turbulence(get,key,continuous):
    if _turbulent(get):
        return Finding(key,'The turbulence model gets no wall condition here, so the turbulence near the wall is wrong. '
                       'Use MARKER_HEATFLUX or MARKER_ISOTHERMAL.','159','CIntegration.cpp','warning')


def _transfer_scalars(get,key,continuous):
    extra=[name for name,on in (('the coupled heat equation',get('WEAKLY_COUPLED_HEAT_EQUATION') is True),
                                ('the flamelet enthalpy',get('KIND_SCALAR_MODEL')=='FLAMELET'),
                                ('the P1 radiation model',get('RADIATION_MODEL')=='P1')) if on]
    if extra:
        return Finding(key,'The solver applies no heat transfer wall for '+' and '.join(extra)+'. Use MARKER_HEATFLUX or MARKER_ISOTHERMAL.',
                       '159','CIntegration.cpp','warning',True)


def _continuous(get,key,continuous):
    if continuous and get('SOLVER') in COMPRESSIBLE:
        return Finding(key,'The continuous adjoint applies no condition here, so its sensitivities can be wrong. '
                       'Use the discrete adjoint.','and CAdjNSSolver.hpp','CAdjEulerSolver.hpp','warning',True)


def _nearfield(get,key,continuous):
    if get('SOLVER') in COMPRESSIBLE and get('EQUIV_AREA') is not True:
        return Finding(key,'The solver applies no condition here. It only reads the pressure for EQUIV_AREA= YES, '
                       'on a surface inside the mesh.','2045-2174','CFlowOutput.cpp','warning',True)


def _custom(get,key,continuous):
    if get('KIND_VERIFICATION_SOLUTION') in (None,'NO_VERIFICATION_SOLUTION','NONE'):
        return Finding(key,'The solver stops here unless KIND_VERIFICATION_SOLUTION is set.','1555-1558','CFVMFlowSolverBase.inl')


def _solid_only(get,key,continuous):
    if get('SOLVER') in HEAT:           # these four return at once without a flow solver
        lines='518-522' if key=='MARKER_FLUID_INTERFACE' else {'MARKER_INLET':'452-455','MARKER_OUTLET':'480-483'}.get(key,'500-503')
        return Finding(key,'HEAT_EQUATION applies no condition here, so the surface is insulated. Use MARKER_ISOTHERMAL, or '
                       'MARKER_HEATFLUX with 0 for an insulated surface.',lines,'CHeatSolver.cpp','warning',True)


# Rules for a marker that the flow solver does apply. The first match counts.
MORE={
    **dict.fromkeys(('MARKER_INLET','MARKER_OUTLET','MARKER_FAR'),(_solid_only,)),
    **{key:(_engine_sst,_engine_scalars) for key in ENGINES},
    'MARKER_HEATTRANSFER':(_transfer_turbulence,_transfer_scalars,_continuous),
    'MARKER_NEARFIELD':(_nearfield,),
    'MARKER_CUSTOM':(_custom,),
    **dict.fromkeys(('MARKER_RIEMANN','MARKER_GILES','MARKER_PERIODIC'),(_continuous,)),
    'MARKER_FLUID_INTERFACE':(_solid_only,_continuous),
}


def adjoint(get,mode='direct',gradient=''):
    return gradient=='CONTINUOUS_ADJOINT' if mode=='optimization' else get('MATH_PROBLEM')=='CONTINUOUS_ADJOINT'


def finding(case,scope,key,mode='direct',gradient=''):
    """What SU2 does with this marker type in this scope, or None when it simply applies it."""
    get=reader(case,scope)
    found=_solver_rule(get,key)
    if found or get('SOLVER') not in SOLVERS:
        return found
    for rule in MORE.get(key,()):
        found=rule(get,key,adjoint(get,mode,gradient))
        if found:
            return found
    return None


def heirs(case,key):
    """The zones that read this list from Master."""
    return [z for z in case.zone_scopes() if key not in case.keys(z)]


def blocked(case,scope,key):
    """The reason a type is not offered. Master offers what at least one of its zones can use."""
    if scope=='master' and case.zone_scopes():
        found=[blocked(case,zone,key) for zone in heirs(case,key)]
        return found[0] if found and all(found) else None
    found=finding(case,scope,key)
    return found if found and not found.offered else None


def restrict(case,active):
    for scope,keys in active.items():
        keys.difference_update([key for key in SUPPORT if key in keys and blocked(case,scope,key)])


RIEMANN=('TOTAL_CONDITIONS_PT','STATIC_SUPERSONIC_INFLOW_PT','STATIC_SUPERSONIC_INFLOW_PD','DENSITY_VELOCITY','STATIC_PRESSURE')
RIEMANN_TURBO=('TOTAL_CONDITIONS_PT','MIXING_IN','MIXING_OUT','STATIC_PRESSURE','RADIAL_EQUILIBRIUM')
GILES=('TOTAL_CONDITIONS_PT','TOTAL_CONDITIONS_PT_1D','MIXING_IN','MIXING_IN_1D','MIXING_OUT','MIXING_OUT_1D','STATIC_PRESSURE',
       'STATIC_PRESSURE_1D','RADIAL_EQUILIBRIUM','MASS_FLOW_OUTLET')
GILES_NO_TURBULENCE=('MIXING_IN_1D','MIXING_OUT_1D','MASS_FLOW_OUTLET')


def types(case,scope,key):
    """{type: reason} for the Riemann and Giles types that stop SU2 in this case."""
    get=reader(case,scope)
    if key=='MARKER_GILES':
        good,why=GILES,'The solver stops with "Invalid Giles input!".'
    elif key!='MARKER_RIEMANN':
        return {}
    elif names(get('MARKER_TURBOMACHINERY')) and get('SOLVER') not in DG:
        good,why=RIEMANN_TURBO,'The solver stops, because this type does not work with MARKER_TURBOMACHINERY.'
    else:
        good,why=RIEMANN,('The solver stops with "Invalid Riemann input!".' if get('SOLVER') in DG else
                          'The solver stops, because this type needs MARKER_TURBOMACHINERY or does not exist for MARKER_RIEMANN.')
    fields=case.table.get(key).enum_values or ()
    return {v:why for v in fields if v not in good}


def _type_findings(case,scope,key,value):
    refused=types(case,scope,key)
    get=reader(case,scope)
    for row in value or ():
        kind=str(getattr(row,'kind',''))
        if kind in refused:
            lines,source=('6980','CEulerSolver.cpp') if key=='MARKER_GILES' else (
                ('7825-8100','CFEM_DG_EulerSolver.cpp') if get('SOLVER') in DG else ('5336-5458, 5689-5941','CEulerSolver.cpp'))
            yield Finding(key,f'{row.marker} uses {kind}. {refused[kind]} Choose another type.',lines,source)
        elif key=='MARKER_GILES' and kind.startswith('MIXING_') and not case.zone_scopes():
            yield Finding(key,f'{row.marker} uses {kind}. It takes the state from the next zone, so the solver crashes with one zone. '
                          'Choose another type.','5804-5807','CEulerSolver.cpp')
        elif key=='MARKER_GILES' and kind in GILES_NO_TURBULENCE and _turbulent(get):
            yield Finding(key,f'{row.marker} uses {kind}, for which the turbulence model has no condition.','70-97',
                          'CTurbSolver.cpp','warning',True)


def findings(case,scope,mode='direct',gradient=''):
    """Messages for the marker lists that are set in this physical scope."""
    if mode=='deformation':
        return []
    found=[]
    for key in SUPPORT:
        try:
            value=case.get(key,scope)
        except (KeyError,ValueError):
            continue
        if not value.is_set or value.read_only or not names(value.value):
            continue
        if key=='MARKER_SMOLUCHOWSKI_MAXWELL':
            continue                            # wall_heat_conditions.audit
        # A shared Master list can hold markers of another zone.
        if scope!='master' and key not in case.keys(scope) and any(
                finding(case,z,key) is None or finding(case,z,key).offered for z in heirs(case,key) if z!=scope):
            if finding(case,scope,key,mode,gradient):
                continue
        problem=finding(case,scope,key,mode,gradient)
        if problem:
            found.append(problem)
        if not problem or problem.offered:
            found.extend(_type_findings(case,scope,key,value.value))
    from .silent_heat import texts
    found.extend(Finding(key,text,'5495-5497','CConfig.cpp','warning',True) for key,text in texts(case,scope))
    return found
