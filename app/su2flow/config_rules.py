"""Option combinations that stop SU2 8.6.0 and that the generator's own rules do not report.

Every message names the SU2 source line. A rule repeats the SU2 condition exactly. When a value
cannot be read the rule stays silent, because the field itself is reported elsewhere.
"""
from .boundary_support import SUPPORT

INC=('INC_EULER','INC_NAVIER_STOKES','INC_RANS')
NEMO=('NEMO_EULER','NEMO_NAVIER_STOKES')
COMPRESSIBLE=('EULER','NAVIER_STOKES','RANS')
FLUID=(*COMPRESSIBLE,*INC,*NEMO,'FEM_EULER','FEM_NAVIER_STOKES','FEM_LES','FEM_RANS')
CENTERED=('JST','JST_KE','JST_MAT','LAX-FRIEDRICH','LD2','CDS')
NEMO_SCHEMES=('LAX-FRIEDRICH','ROE','AUSM','AUSMPLUSUP2','AUSMPLUSM','MSW')
TCLIB_GASES=('N2','AIR-5','AIR-7','ARGON')
MAX_SPECIES=20      # option_structure.hpp 107
CONFIG='CConfig.cpp'
DRIVER='CDriver.cpp'


class _Values:
    """Effective values of one scope."""
    def __init__(self,case,scope):
        self.case,self.scope=case,scope

    def __call__(self,key):
        try:
            return self.case.get(key,self.scope).value
        except (KeyError,ValueError):
            return None

    def given(self,key):
        return self.case.is_set(key,self.scope)

    def yes(self,key):
        return self(key) is True

    def number(self,key):
        value=self(key)
        try:
            return None if value is None or isinstance(value,(bool,str)) else float(value)
        except (TypeError,ValueError):
            return None

    def rows(self,key):
        value=self(key)
        return tuple(value) if isinstance(value,(tuple,list)) else ()


def _line(key,text,lines,source=CONFIG):
    return f'{key} / {text} ({source} {lines})'


def _general(get,add,note,mode):
    number,rows=get.number,get.rows
    if get('FLUID_MODEL')=='COOLPROP' and get('REF_DIMENSIONALIZATION') not in (None,'DIMENSIONAL'):
        add('REF_DIMENSIONALIZATION','CoolProp needs DIMENSIONAL.','3794-3796')
    if get.yes('TIME_DOMAIN'):
        if get('SOLVER') in (*COMPRESSIBLE,*INC,*NEMO,'HEAT_EQUATION') and get('TIME_MARCHING') in (None,'NO','STEADY'):
            note('TIME_MARCHING','The solver treats every time step as a steady state, so TIME_STEP has no effect on the solution. '
                 'Choose dual time stepping for a time-accurate run.','7655-7657')
        restart=number('RESTART_ITER') if get.yes('RESTART_SOL') else 0
        total=number('TIME_ITER')
        if get.yes('RESTART_SOL') and None not in (restart,total) and total<=restart:
            add('TIME_ITER',f'{total:g} must be larger than RESTART_ITER ({restart:g}).','4164')
        window=number('WINDOW_START_ITER')
        if get.given('WINDOW_START_ITER') and None not in (window,restart) and window<restart:
            add('WINDOW_START_ITER',f'{window:g} must be at least RESTART_ITER ({restart:g}).','4168-4171')
        elif get.given('WINDOW_START_ITER') and None not in (window,total) and window>=total:
            note('WINDOW_START_ITER',f'{window:g} is not below TIME_ITER ({total:g}), so no time step is averaged.','4168-4171')
    centers,axes=rows('MARKER_ACTDISK_BEM_CG'),rows('MARKER_ACTDISK_BEM_AXIS')
    if centers and axes:
        names=[[(getattr(r,'marker',None),getattr(r,'partner',None)) for r in part] for part in (centers,axes)]
        if names[0]!=names[1]:
            add('MARKER_ACTDISK_BEM_AXIS','List the same boundary pairs in the same order as MARKER_ACTDISK_BEM_CG.','4009-4031')
    if number('LINEAR_SOLVER_ILU_GPU_SWEEPS')==0:
        add('LINEAR_SOLVER_ILU_GPU_SWEEPS','Use at least 1.','4248-4251')
    alignment=number('ALIGNED_BYTES_MATMUL')
    if alignment is not None and alignment%64:
        add('ALIGNED_BYTES_MATMUL','Use a multiple of 64.','5188-5190')
    if (get('TIME_DISCRE_FEM_FLOW')=='ADER_DG' and (number('LEVELS_TIME_ACCURATE_LTS') or 0)>1
            and number('UNST_CFL_NUMBER')==0):
        add('UNST_CFL_NUMBER','Time accurate local time stepping needs an unsteady CFL number.','5216-5225')
    if get('COMM_LEVEL')=='NONE':
        add('COMM_LEVEL','NONE is not implemented. Use FULL or MINIMAL.','5754')
    solver=get('SOLVER')
    if solver in (*INC,*NEMO) or get.yes('AXISYMMETRIC'):
        why='incompressible, NEMO and axisymmetric cases.'
        if get.yes('VORTICITY_CONFINEMENT'):
            add('VORTICITY_CONFINEMENT','Not supported for '+why,'5540-5548')
        if get.yes('ACTDISK_DOUBLE_SURFACE'):
            add('ACTDISK_DOUBLE_SURFACE','Not supported for '+why,'5552-5560')
    if get('TIME_MARCHING')=='HARMONIC_BALANCE' and get.given('OMEGA_HB'):
        count,instances=len(rows('OMEGA_HB')),number('TIME_INSTANCES')
        if instances is not None and count!=instances:
            add('OMEGA_HB',f'{count} frequencies for {instances:g} TIME_INSTANCES. The counts must match.','4793-4795')
    kernels=len(rows('TOPOL_OPTIM_FILTER_KERNEL')) or int(get.yes('TOPOLOGY_OPTIMIZATION'))
    if kernels:
        for key,lines in (('TOPOL_OPTIM_KERNEL_PARAM','5715-5717'),('TOPOL_OPTIM_FILTER_RADIUS','5734-5736')):
            count=len(rows(key))
            if count not in (0,1,kernels):
                add(key,f'{count} values for {kernels} filter kernels. Give one value, or one per kernel.',lines)


def _turbomachinery(get,add,zones):
    if not get.rows('MARKER_TURBOMACHINERY'):
        return
    # Both lists store their length in the same variable, and an unset list resets it to zero.
    counts=[len(get.rows(key)) for key in ('TURBOMACHINERY_KIND','TURBO_PERF_KIND')]
    if 0 in counts:
        add('TURBO_PERF_KIND','Set TURBOMACHINERY_KIND and TURBO_PERF_KIND, one value per zone. '
            'The solver counts both together.','1795-1798, 4600')
    elif all(count//zones!=1 for count in counts):
        add('TURBO_PERF_KIND',f'Give one value for each of the {zones} zones.','4600')


def _gas_models(get,add):
    fluid,solver=get('FLUID_MODEL'),get('SOLVER')
    if fluid=='MUTATIONPP' and get('TRANSPORT_COEFF_MODEL')=='SUTHERLAND':
        add('TRANSPORT_COEFF_MODEL','Mutation++ needs WILKE, GUPTA-YOS or CHAPMANN-ENSKOG.','4573-4576')
    if fluid=='MUTATIONPP' and solver in (*COMPRESSIBLE,*INC,*NEMO) and get('TIME_DISCRE_FLOW')=='EULER_IMPLICIT':
        add('TIME_DISCRE_FLOW','Mutation++ needs an explicit scheme such as EULER_EXPLICIT.','7711-7712')
    if fluid=='SU2_NONEQ':
        gas=get('GAS_MODEL')
        if gas=='AIR-7' and get.rows('CATALYTIC_WALL'):
            add('CATALYTIC_WALL','Catalytic walls are not available for AIR-7.','4578-4580')
        if solver in NEMO and gas is not None and gas not in TCLIB_GASES:
            add('GAS_MODEL',f'{gas} is not in the gas library. Use {", ".join(TCLIB_GASES)}.','6912-6922')
    if solver in INC and fluid=='DATADRIVEN_FLUID' and get('INC_DENSITY_MODEL')=='FLAMELET':
        add('FLUID_MODEL','DATADRIVEN_FLUID is for compressible flow only.','5571-5573')
    if solver in NEMO:
        scheme=get('CONV_NUM_METHOD_FLOW')
        if scheme is not None and scheme not in NEMO_SCHEMES:
            add('CONV_NUM_METHOD_FLOW',f'{scheme} is not available for NEMO. Use {", ".join(NEMO_SCHEMES)}.',
                '1900-1963',DRIVER)


def _species(get,add):
    fluid,model=get('FLUID_MODEL'),get('KIND_SCALAR_MODEL')
    count=len(get.rows('SPECIES_INIT'))
    names=get.rows('CANTERA_SPECIES_NAMES')
    if fluid in ('FLUID_MIXTURE','FLUID_CANTERA') and len(set(names))!=len(names):
        where=('4354-4360',) if fluid=='FLUID_MIXTURE' else ('106-107','CFluidCantera.cpp')
        add('CANTERA_SPECIES_NAMES','A species appears more than once.',*where)
    if get.yes('CANTERA_COMBUSTION'):
        if fluid!='FLUID_CANTERA':
            add('CANTERA_COMBUSTION','Needs FLUID_MODEL= FLUID_CANTERA.','4445-4449')
        elif get('FLAME_INIT_METHOD')!='SPARK':
            add('CANTERA_COMBUSTION','Needs FLAME_INIT_METHOD= SPARK.','4452-4456')

    def needs(rules,name):
        for key,wanted,lines in rules:
            value=get(key)
            if value not in wanted:
                add(key,f'{name} needs {" or ".join(wanted)}.',lines)
    if fluid=='FLUID_CANTERA':
        if names and len(names)!=count+1:
            add('CANTERA_SPECIES_NAMES',f'{len(names)} names for {count} SPECIES_INIT values. '
                'Give one name more than SPECIES_INIT, or none.','4474-4479')
        needs((('KIND_SCALAR_MODEL',('SPECIES_TRANSPORT',),'4490-4493'),
               ('INC_NONDIM',('DIMENSIONAL',),'4495-4500'),
               ('CONDUCTIVITY_MODEL',('CANTERA',),'4502-4505'),
               ('VISCOSITY_MODEL',('CANTERA',),'4507-4510'),
               ('DIFFUSIVITY_MODEL',('CANTERA',),'4512-4515')),'FLUID_CANTERA')
    if model in ('SPECIES_TRANSPORT','FLAMELET') and count>MAX_SPECIES:
        add('SPECIES_INIT',f'{count} equations. The solver supports at most {MAX_SPECIES} unless it is recompiled.','6071-6080')
    if model!='FLAMELET':
        return
    needs((('FLUID_MODEL',('FLUID_FLAMELET',),'4521-4524'),
           ('INC_DENSITY_MODEL',('VARIABLE','FLAMELET'),'4526-4529'),
           ('CONDUCTIVITY_MODEL',('FLAMELET',),'4531-4534'),
           ('DIFFUSIVITY_MODEL',('FLAMELET',),'4536-4539'),
           ('VISCOSITY_MODEL',('FLAMELET',),'4541-4544')),'The flamelet model')
    if get.yes('WEAKLY_COUPLED_HEAT_EQUATION'):
        add('WEAKLY_COUPLED_HEAT_EQUATION','Not compatible with the flamelet model in the same zone.','4546-4549')
    users=len(get.rows('USER_SCALAR_NAMES'))
    # The names and their sources share one counter, and an unset list resets it to zero.
    controls=[len(get.rows(key)) for key in ('CONTROLLING_VARIABLE_NAMES','CONTROLLING_VARIABLE_SOURCE_NAMES')]
    wanted=count-users
    if (0 in controls and wanted!=0) or (0 not in controls and all(n!=wanted for n in controls)):
        add('CONTROLLING_VARIABLE_NAMES',f'SPECIES_INIT has {count} values and there are {users} user scalars, so '
            f'CONTROLLING_VARIABLE_NAMES and CONTROLLING_VARIABLE_SOURCE_NAMES each need {wanted} entries.',
            '2400-2403, 6107')
    if get('FLAME_INIT_METHOD')=='SPARK':
        for key,lines in (('SPARK_INIT','6115'),('SPARK_REACTION_RATES','6119')):
            if not get.given(key):
                add(key,'Set this for FLAME_INIT_METHOD= SPARK.',lines)
        if get.given('SPARK_REACTION_RATES') and len(get.rows('SPARK_REACTION_RATES'))<count:
            add('SPARK_REACTION_RATES',f'Give at least {count} values, one per scalar.','6122-6125')
    flame,initial=get.number('FLAME_INIT_IGNITION'),get.number('INC_TEMPERATURE_INIT')
    if None not in (flame,initial) and flame<=initial:
        add('FLAME_INIT_IGNITION',f'{flame:g} must be higher than INC_TEMPERATURE_INIT ({initial:g}).','6128-6130')


def _solver_run(get,add,note,mode,gradient):
    """Checks made only by SU2_CFD and SU2_CFD_AD."""
    number,solver,problem=get.number,get('SOLVER'),get('MATH_PROBLEM')
    for key,low,high in (('CONV_CAUCHY_ELEMS','7931','154'),('CONV_WINDOW_CAUCHY_ELEMS','7940','157')):
        value=number(key)
        if value is None:
            continue
        if value<1 and (key=='CONV_CAUCHY_ELEMS' or get.yes('WINDOW_CAUCHY_CRIT')):
            add(key,'Use at least 1.',low)
        elif value>1000:
            add(key,'Use at most 1000.',high,'COutput.cpp')
    if solver in ('RANS','INC_RANS') and get('HYBRID_RANSLES') not in (None,'NONE') and get.yes('STOCHASTIC_BACKSCATTER'):
        if (number('SBS_INTENSITY_COEFF') or 0)<0:
            add('SBS_INTENSITY_COEFF','Must not be negative.','6863')
        if (number('SBS_MAX_ITER_SMOOTH') or 0)>0 and (number('SBS_LENGTHSCALE_COEFF') or 0)<0:
            add('SBS_LENGTHSCALE_COEFF','Must not be negative.','6872')
    scheme=get('CONV_NUM_METHOD_FLOW')
    if (scheme=='LD2' and solver in INC and (problem!='DISCRETE_ADJOINT' or mode=='optimization')
            and get('INC_DENSITY_MODEL') in ('VARIABLE','FLAMELET')):
        add('CONV_NUM_METHOD_FLOW','LD2 needs constant density. Use INC_DENSITY_MODEL= CONSTANT or another scheme.','7482')
    if solver in COMPRESSIBLE and scheme in CENTERED and get.yes('LOW_MACH_CORR'):
        add('LOW_MACH_CORR','Not supported with centered schemes. Set NO or use an upwind scheme.',
            '377-378, 1818','CEulerSolver.cpp')
    if get('DIRECT_DIFF') not in (None,'NONE'):
        add('DIRECT_DIFF','Needs another build of the solver (SU2_CFD_DIRECTDIFF), which SU2Flow does not start. Use NONE.','5400-5406')
    if (mode=='check' and problem=='DISCRETE_ADJOINT' and get.yes('TIME_DOMAIN')
            and (number('UNST_ADJOINT_ITER') or 0)<(number('TIME_ITER') or 0)):
        add('UNST_ADJOINT_ITER','Must be at least TIME_ITER.','5809')
    if solver in FLUID and get.yes('WIND_GUST') and get('GUST_TYPE')!='VORTEX' and (number('GUST_WAVELENGTH') or 0)<=0:
        target=note if mode=='check' else add
        target('GUST_WAVELENGTH','Must be positive for a wind gust.','516-517','CFluidIteration.cpp')
    continuous=problem=='CONTINUOUS_ADJOINT' and mode!='optimization'
    if mode=='optimization' and gradient=='CONTINUOUS_ADJOINT':
        continuous=True
    if continuous and solver in COMPRESSIBLE:
        _continuous(get,add,mode,solver)


def _continuous(get,add,mode,solver):
    scheme=get('CONV_NUM_METHOD_ADJFLOW')
    if scheme in (None,'NONE'):
        add('CONV_NUM_METHOD_ADJFLOW','The continuous adjoint needs a scheme.','2117',DRIVER)
    elif scheme not in ('LAX-FRIEDRICH','JST','ROE'):
        add('CONV_NUM_METHOD_ADJFLOW',f'{scheme} is not available. Use LAX-FRIEDRICH, JST or ROE.','2130, 2157',DRIVER)
    if solver!='RANS' or get('FROZEN_VISC_CONT') is not False:
        return
    if get('KIND_TURB_MODEL')!='SA':
        add('KIND_TURB_MODEL','The continuous adjoint without frozen viscosity needs SA.','2225-2226',DRIVER)
    scheme=get('CONV_NUM_METHOD_ADJTURB')
    if scheme in (None,'NONE'):
        add('CONV_NUM_METHOD_ADJTURB','The turbulent continuous adjoint needs a scheme.','2231',DRIVER)
    elif scheme in CENTERED:
        add('CONV_NUM_METHOD_ADJTURB','Use an upwind scheme.','2238',DRIVER)
    if mode!='optimization' and get.yes('RESTART_SOL'):
        add('RESTART_SOL','No restart exists for this adjoint without frozen viscosity. Set NO.','1193-1197',DRIVER)


def audit(case,scope='master',mode='direct',gradient='DISCRETE_ADJOINT'):
    """Errors and notes for one physical scope."""
    errors,notes=[],[]
    get=_Values(case,scope)

    def add(key,text,lines,source=CONFIG):
        errors.append(_line(key,text,lines,source))

    def note(key,text,lines,source=CONFIG):
        notes.append(_line(key,text,lines,source))
    _general(get,add,note,mode)
    _turbomachinery(get,add,max(1,len(case.zone_scopes())))
    _gas_models(get,add)
    _species(get,add)
    if mode!='deformation':
        _solver_run(get,add,note,mode,gradient)
        discrete=gradient=='DISCRETE_ADJOINT' if mode=='optimization' else get('MATH_PROBLEM')=='DISCRETE_ADJOINT'
        if discrete and not case.zone_scopes() and get('SOLVER') in (*NEMO,'FEM_LES'):      # audit_zones has the others
            add('SOLVER','No discrete adjoint exists for this solver.','5820-5860')
        from .motion_inputs import audit as audit_motion
        audit_motion(get,add,note,mode,single=not case.zone_scopes())
        from .motion_inputs import still_beside_moving
        if still_beside_moving(case,scope):
            note('GRID_MOVEMENT','A neighbouring zone moves, but this one has NONE. The solver then never renews its interface weights here, '
                 'so the flow through the interface is less exact, and a continued run differs a little from one without a stop. '
                 'Set RIGID_MOTION and leave its rates at zero.','102-123, 281','CMultizoneDriver.cpp')
    from .value_ranges import audit as audit_ranges
    range_errors,range_notes=audit_ranges(case,scope,mode,gradient)
    from .setting_support import audit as audit_support
    support_errors,support_notes=audit_support(case,scope,mode,gradient)
    return errors+range_errors+support_errors,notes+range_notes+support_notes


def _library(get):
    return {'COOLPROP':'CoolProp','FLUID_CANTERA':'Cantera','MUTATIONPP':'Mutation++'}.get(get('FLUID_MODEL'))


def _build_note(what,library,lines=None):
    return (f'{what} need a build with {library}. The installed build is not checked here.'
            +(f' ({CONFIG} {lines})' if lines else ''))


def chemistry(case,scope='master'):
    """The gas model and species rules of ``audit`` alone, for the chemistry review."""
    errors=[]
    get=_Values(case,scope)

    def add(key,text,lines,source=CONFIG):
        errors.append(_line(key,text,lines,source))
    _gas_models(get,add)
    _species(get,add)
    library=_library(get)
    return errors,[_build_note(f"FLUID_MODEL / {get('FLUID_MODEL')}",library)] if library else []


def audit_run(case,mode,ranks,exe):
    """Rank and program limits. ``exe`` is the first SU2 program that reads the configuration."""
    errors,notes=[],[]
    cuda=auto=False
    builds={}
    for scope in case.zone_scopes() or ['master']:
        get=_Values(case,scope)
        cuda=cuda or get.yes('ENABLE_CUDA')
        auto=auto or get.yes('AUTO_DIFF')
        files=set(get.rows('OUTPUT_FILES'))
        if files&{'TECPLOT','SURFACE_TECPLOT'}:
            builds['OUTPUT_FILES / Binary Tecplot files']=('TecIO','3774-3781')
        if files&{'CGNS','SURFACE_CGNS'}:
            builds['OUTPUT_FILES / CGNS files']=('CGNS','3784-3791')
        library=_library(get)
        if library:
            builds[f"FLUID_MODEL / {get('FLUID_MODEL')}"]=(library,None)
    if cuda:
        if ranks>1:
            errors.append(_line('ENABLE_CUDA','Use one MPI rank. The solver exchanges halo values on the host only.','3711-3716'))
        if exe=='SU2_CFD_AD' or mode=='adjoint':
            errors.append(_line('ENABLE_CUDA','Not available in the solver. Set NO for an adjoint run.','3720-3726'))
        else:
            builds['ENABLE_CUDA / GPU kernels']=('CUDA','3727-3731')
    if auto and exe!='SU2_CFD_AD':
        errors.append(_line('AUTO_DIFF',f'{exe} is built without algorithmic differentiation. Set NO.','5436-5441'))
    for what,(library,lines) in builds.items():
        notes.append(_build_note(what,library,lines))
    return errors,notes


def _names(get,keys):
    found=set()
    for key in keys:
        for row in get.rows(key):
            if isinstance(row,str):
                found.add(row)
            else:
                found.update(x for x in (getattr(row,'marker',None),getattr(row,'partner',None)) if x)
    return found


def several_zones(case):
    """MULTIZONE= YES, or MULTIPHYSICS, for which SU2 sets it itself (CConfig.cpp 3638-3639)."""
    master=_Values(case,'master')
    return master.yes('MULTIZONE') or master('SOLVER')=='MULTIPHYSICS'


def _said(value):
    """A value as a person writes it, not as the program holds it."""
    if value is None:
        return 'no value'
    if isinstance(value,bool):
        return 'YES' if value else 'NO'
    if isinstance(value,int):
        return f'{int(value)}'
    if isinstance(value,float):
        return f'{float(value):g}'
    return str(value)


def audit_zones(case,mode='direct'):
    """CConfig::SetMultizone and the driver's interface setup."""
    zones=case.zone_scopes()
    if not zones or mode=='deformation':
        return []
    errors=[]
    master=_Values(case,'master')
    if not several_zones(case):              # CDriver.cpp 571-575
        return []
    values={scope:_Values(case,scope) for scope in zones}
    first=values[zones[0]]                   # SU2 compares the zones with each other, not with the master.
    unsteady=first.yes('TIME_DOMAIN')

    def differs(key,lines):
        for scope,get in values.items():
            if get(key)!=first(key):
                errors.append(f'{scope} / '+_line(key,'Must be the same in every zone. '
                              f'Zone 1 ({case.zone_filename(zones[0])}) has {_said(first(key))}.',lines))
    differs('TIME_DOMAIN','10711')
    if unsteady:                     # A steady case resets both (CConfig.cpp 4180-4183).
        differs('TIME_ITER','10714')
        differs('TIME_STEP','10720')
    differs('OUTER_ITER','10717')
    if master.yes('MULTIZONE'):      # without the line every zone takes it from the driver (CConfig.cpp 182)
        differs('MULTIZONE','10727')
    for scope,get in values.items():
        if get.number('UNST_CFL_NUMBER'):
            errors.append(f'{scope} / '+_line('UNST_CFL_NUMBER','Must be 0 with several zones. Set TIME_STEP.','10723'))
        if get('MATH_PROBLEM')=='DISCRETE_ADJOINT' and get('SOLVER') in (*NEMO,'FEM_EULER','FEM_NAVIER_STOKES','FEM_LES'):
            errors.append(f'{scope} / '+_line('SOLVER','No multizone discrete adjoint exists for this solver.',
                                               '113-115','CDiscAdjMultizoneDriver.cpp'))
    for scope,get in {'master':master,**values}.items():
        if get.yes('WINDOW_CAUCHY_CRIT'):
            errors.append(f'{scope} / '+_line('WINDOW_CAUCHY_CRIT','Must be NO with several zones.','10733-10739'))
            break
    block='PARAVIEW_MULTIBLOCK'
    wanted=block in master.rows('OUTPUT_FILES')
    for scope,get in values.items():
        if (block in get.rows('OUTPUT_FILES'))!=wanted:
            errors.append(f'{scope} / '+_line('OUTPUT_FILES','PARAVIEW_MULTIBLOCK must be set in the master. Remove '
                                               'OUTPUT_FILES from the zone files.','10755-10758'))
    errors.extend(_moving_interfaces(master,values))
    return errors


def _moving_interfaces(master,values):
    pairs=master.rows('MARKER_ZONE_INTERFACE')
    if pairs and all(isinstance(row,str) for row in pairs):
        pairs=tuple(zip(pairs[::2],pairs[1::2]))
    links=set()
    for row in pairs:
        ends=row if isinstance(row,(tuple,list)) else (getattr(row,'marker',None),getattr(row,'partner',None))
        if len(ends)==2:
            links.update((tuple(ends),tuple(ends)[::-1]))
    errors=[]
    dg=('FEM_EULER','FEM_NAVIER_STOKES','FEM_LES','FEM_RANS')
    for scope,get in values.items():
        if get('SOLVER') in dg and _names(get,SUPPORT)&{end for pair in links for end in pair}:
            errors.append(f'{scope} / '+_line('MARKER_ZONE_INTERFACE','The solver cannot couple a DG zone with another zone and is expected to '
                                               'crash. Use a finite volume solver or remove the interface.','2549-2558',DRIVER))
    for solid,get in values.items():
        if get('SOLVER')!='ELASTICITY':
            continue
        loads=_names(get,('MARKER_FLUID_LOAD',))
        for scope,other in values.items():
            if other('SOLVER') in dg or other('SOLVER') not in (*FLUID,'HEAT_EQUATION') or other('DEFORM_MESH') is not False:
                continue
            walls=_names(other,('MARKER_HEATFLUX','MARKER_ISOTHERMAL','MARKER_HEATTRANSFER','MARKER_EULER',
                                'MARKER_CHT_INTERFACE','MARKER_FLUID_INTERFACE','MARKER_DEFORM_MESH'))
            if any((a,b) in links for a in loads for b in walls):
                errors.append(f'{scope} / '+_line('DEFORM_MESH','A structural zone moves this zone. Set YES and list the '
                                                   'interface in MARKER_DEFORM_MESH.','2497-2500',DRIVER))
    return errors
