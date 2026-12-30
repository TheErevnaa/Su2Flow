"""Settings and choices that SU2 8.6.0 reads for some solvers only.

RULES holds whole settings, CHOICES single values of a list and NOTES settings that SU2 reads but never uses. The window, the
API, config.validate and the preflight use the same rows. To add a finding, add a row. ``visible`` keeps a setting in its place.
"""
from typing import Callable,NamedTuple
from .boundary_support import (COMPRESSIBLE,DG,DG_VISCOUS,FLOW,HEAT,INC,NEMO,SOLID,SOLVERS,VISCOUS,WALLS,Finding,adjoint,
                               blocked as boundary_blocked,findings as boundary_findings,heirs,names,reader,solid_heat,types)

CONFIG='CConfig.cpp'
FINITE_VOLUME=(*COMPRESSIBLE,*INC)


class Rule(NamedTuple):
    keys: tuple
    acts: Callable                  # get -> True where SU2 uses the setting
    needs: str                      # one short line for the help
    text: str                       # what happens when it is set all the same
    lines: str
    source: str
    level: str='warning'
    only: tuple=()                  # report these keys of the group. Empty: all of them.
    visible: tuple=()               # stay in their place, so the user can switch them off there
    when: Callable=lambda get:True  # False: hidden, but a saved value changes nothing worth a message


INLETS=('MARKER_INLET','MARKER_SUPERSONIC_INLET')


def solvers(*allowed):
    return lambda get:get('SOLVER') in allowed


FLEXIBLE=('FGMRES','RESTARTED_FGMRES','FGCRODR','SMOOTHER')


def _linear(get):
    """(solver, iterations, key of the iterations) of the implicit system. The discrete adjoint has its own pair."""
    if get('MATH_PROBLEM')=='DISCRETE_ADJOINT':
        return get('DISCADJ_LIN_SOLVER'),get('DISCADJ_LIN_ITER'),'DISCADJ_LIN_ITER'
    return get('LINEAR_SOLVER'),get('LINEAR_SOLVER_ITER'),'LINEAR_SOLVER_ITER'


def _flux(get):
    return any(any(isinstance(v,(int,float)) and v for v in getattr(row,'values',())) for row in get('MARKER_HEATFLUX') or ())


def _smooth_limiter(get):
    """A limiter that reads VENKAT_LIMITER_COEFF. Without MUSCL SU2 sets the limiter to NONE (CConfig.cpp 3970-4000)."""
    return any(_muscl(get,system) and get('SLOPE_LIMITER_'+system) not in (None,'NONE','BARTH_JESPERSEN','VAN_ALBADA_EDGE')
               for system in ('FLOW','TURB','SPECIES','HEAT'))


def _scalar_heat(get):
    return get('SOLVER') in FLOW and get('WEAKLY_COUPLED_HEAT_EQUATION') is True


MOTION=('ROTATION_RATE','PITCHING_OMEGA','PITCHING_AMPL','PITCHING_PHASE','PLUNGING_OMEGA','PLUNGING_AMPL','TRANSLATION_RATE',
        'MOTION_ORIGIN','RAMP_MOTION_FRAME','RAMP_MOTION_FRAME_COEFF')
GUST=('WIND_GUST','GUST_TYPE','GUST_DIR','GUST_AMPL','GUST_WAVELENGTH','GUST_PERIODS','GUST_BEGIN_TIME','GUST_BEGIN_LOC')
DISK=('ACTDISK_JUMP','ACTDISK_SECONDARY_FLOW','BC_EVAL_FREQ','DNETTHRUST_DBCTHRUST','INITIAL_BCTHRUST','UPDATE_BCTHRUST',
      'DAMP_ENGINE_INFLOW','DAMP_ENGINE_EXHAUST','ENGINE_INFLOW_TYPE','FAN_POLY_EFF','BEM_PROP_BLADE_ANGLE','BEM_PROP_FILENAME',
      'BEM_FREQ','MARKER_ACTDISK_BEM_CG','MARKER_ACTDISK_BEM_AXIS','ENGINE','ENGINE_HALF_MODEL','ENGINE_EXHAUST_TO_INLET',
      'HIGHLITE_AREA')
TURBO=('MIXEDOUT_COEFF','AVERAGE_PROCESS_KIND','PERFORMANCE_AVERAGE_PROCESS_KIND','TURBO_PERF_KIND','SPATIAL_FOURIER',
       'RAMP_OUTLET','RAMP_OUTLET_COEFF','NUM_SPANWISE_SECTIONS','MIXINGPLANE_INTERFACE_KIND','TURBULENT_MIXINGPLANE',
       'AVERAGE_MACH_LIMIT','GILES_EXTRA_RELAXFACTOR')
TRANSPORT=('VISCOSITY_MODEL','MU_CONSTANT','MU_REF','MU_T_REF','SUTHERLAND_CONSTANT','CONDUCTIVITY_MODEL',
           'THERMAL_CONDUCTIVITY_CONSTANT')

RULES=(
    Rule(('BODY_FORCE','BODY_FORCE_VECTOR'),lambda get:get('SOLVER') not in NEMO,'Acts for every flow solver except NEMO.',
         'The NEMO solvers ignore the body force.','754','CNEMOEulerSolver.cpp','error',('BODY_FORCE',)),
    Rule(('FIXED_CL_MODE',),solvers(*COMPRESSIBLE),'Acts for EULER, NAVIER_STOKES and RANS.',
         'Only EULER, NAVIER_STOKES and RANS adjust the angle of attack. The target lift is not reached.',
         '1645, 4768','CEulerSolver.cpp','error'),
    Rule(('GRAVITY_FORCE',),solvers(*COMPRESSIBLE,*SOLID),'Acts for EULER, NAVIER_STOKES, RANS and ELASTICITY. '
         'For incompressible flow use BODY_FORCE or INC_DENSITY_MODEL= BOUSSINESQ.',
         'This solver does not apply gravity to the flow.','2101-2342','CEulerSolver.cpp','error'),
    Rule(('GRID_MOVEMENT',*MOTION),lambda get:get('SOLVER') not in NEMO,'No effect with the NEMO solvers.',
         'The NEMO solvers ignore the grid velocity inside the flow, so this motion has no effect. Set NONE.',
         '480-754','CNEMOEulerSolver.cpp','error',('GRID_MOVEMENT',),
         visible=('GRID_MOVEMENT',)),
    Rule(GUST,solvers(*FINITE_VOLUME),'Acts for the compressible and incompressible finite volume solvers.',
         'This solver ignores the gust. Set NO.','52, 110, 597-608','CFluidIteration.cpp','error',('WIND_GUST',)),
    Rule(('PYTHON_CUSTOM_SOURCE',),lambda get:get('SOLVER') in (*FINITE_VOLUME,*HEAT) or solid_heat(get),
         'Acts for compressible and incompressible finite volume flow and for the heat equation.',
         'This solver ignores the custom source. Set NO.','2342','CEulerSolver.cpp','error'),
    Rule(TRANSPORT,lambda get:get('SOLVER') not in (*NEMO,'EULER','INC_EULER','FEM_EULER') or _scalar_heat(get),
         'Acts for viscous flow and heat. The NEMO solvers use TRANSPORT_COEFF_MODEL instead.',
         'Inviscid flow has no viscosity or conductivity, and the NEMO solvers use TRANSPORT_COEFF_MODEL.','53','CNEMOGas.cpp'),
    Rule(DISK,solvers(*COMPRESSIBLE),'Acts for EULER, NAVIER_STOKES and RANS.',
         'Only EULER, NAVIER_STOKES and RANS have actuator disks and engines.','3583-3967','CEulerSolver.cpp',
         only=tuple(key for key in DISK if key!='BEM_PROP_FILENAME')),       # staging reports the unused disk file
    Rule(('SUBSONIC_ENGINE','SUBSONIC_ENGINE_CYL','SUBSONIC_ENGINE_VALUES'),solvers(*COMPRESSIBLE),
         'Acts for EULER, NAVIER_STOKES and RANS.','Only EULER, NAVIER_STOKES and RANS set this start region.',
         '1482-1566','CEulerSolver.cpp'),
    Rule(('MARKER_TURBOMACHINERY','TURBOMACHINERY_KIND','SPANWISE_KIND','MARKER_MIXINGPLANE_INTERFACE',*TURBO),solvers(*COMPRESSIBLE),
         'Acts for EULER, NAVIER_STOKES and RANS.','Only EULER, NAVIER_STOKES and RANS treat turbomachinery.',
         '5689-6980','CEulerSolver.cpp',only=('MARKER_TURBOMACHINERY','TURBOMACHINERY_KIND','SPANWISE_KIND',
                                              'MARKER_MIXINGPLANE_INTERFACE','RAMP_OUTLET')),
    Rule(('MAX_DELTA_TIME',),lambda get:get('SOLVER') in FLOW or get('RADIATION_MODEL')=='P1',
         'Acts for finite volume flow and P1 radiation.','This solver does not limit the time step with it.',
         '569','CFVMFlowSolverBase.hpp'),
    Rule(('NEWTON_KRYLOV','NEWTON_KRYLOV_IPARAM','NEWTON_KRYLOV_DPARAM'),
         lambda get:get('SOLVER') in FLOW or get('MATH_PROBLEM')=='DISCRETE_ADJOINT',
         'Acts for finite volume flow and the discrete adjoint.','This solver keeps its own iteration.',
         '281-284','CSolverFactory.cpp',only=('NEWTON_KRYLOV',)),
    Rule(('MOLECULAR_WEIGHT',),solvers(*INC),'Acts for incompressible flow. Compressible flow uses GAS_CONSTANT.',
         'Only incompressible flow uses it. Set GAS_CONSTANT instead.','321','CIncEulerSolver.cpp'),
    Rule(('MUSCL_HEAT','MUSCL_KAPPA_HEAT','SLOPE_LIMITER_HEAT'),_scalar_heat,
         'Acts for a flow solver with WEAKLY_COUPLED_HEAT_EQUATION= YES.',
         'It acts only for a flow solver with WEAKLY_COUPLED_HEAT_EQUATION= YES.','9221-9226, 9305',CONFIG),
    Rule(('SENS_SMOOTHING',),lambda get:get('MATH_PROBLEM')=='CONTINUOUS_ADJOINT','Acts for the continuous adjoint.',
         'Only the continuous adjoint smooths its sensitivities.','1362','CMultiGridIntegration.cpp'),
    Rule(('AXISYMMETRIC',),solvers(*FLOW),'Acts for finite volume flow, NEMO included.',
         'This solver ignores it and solves a planar 2D case.','2102','CEulerSolver.cpp','error'),
    Rule(('HYBRID_RANSLES',),lambda get:get('SOLVER') in ('RANS','INC_RANS') and get('KIND_TURB_MODEL')=='SA',
         'Acts with KIND_TURB_MODEL= SA only.','Only the SA model computes the DES length. This run is plain RANS, although '
         'prints the DES name. Set NONE or use SA.','212, 432, 1023','CTurbSASolver.cpp','error',
         when=lambda get:get('SOLVER') in ('RANS','INC_RANS')),
    Rule(('INTEGRATED_HEATFLUX',),lambda get:get('SOLVER') not in DG,'The DG solvers always read a heat flux.',
         'The DG solvers ignore it and read the wall value as a heat flux in W/m², not as W.','270, 5767',
         'CFEM_DG_NSSolver.cpp','error',when=lambda get:_flux(get)),
    Rule(('ENTROPY_FIX_COEFF',),solvers(*COMPRESSIBLE,*DG),'Acts for compressible flow only, not for NEMO.',
         'This solver does not use it.','200, 864','roe.cpp',when=lambda get:False),
    Rule(('MUSCL_ADJFLOW','MUSCL_KAPPA_ADJFLOW','ADJ_LAX_SENSOR_COEFF'),lambda get:get('MATH_PROBLEM')!='DISCRETE_ADJOINT',
         'Acts for the continuous adjoint.','The discrete adjoint ignores it. It follows the flow scheme.',
         '5163-5169','CConfig.cpp'),
    Rule(('ADJ_JST_SENSOR_COEFF',),lambda get:get('MATH_PROBLEM')!='DISCRETE_ADJOINT' or get('INCONSISTENT_DISC') is True,
         'Acts for the continuous adjoint, or with Inconsistent Discretization on.',
         'The discrete adjoint ignores it unless Inconsistent Discretization is on.','5163-5169','CConfig.cpp'),
    Rule(('DRAG_IN_SONICBOOM',),lambda get:get('MATH_PROBLEM')=='CONTINUOUS_ADJOINT','Acts for the continuous adjoint only.',
         'Only the continuous adjoint uses it.','832, 837','CAdjEulerSolver.cpp'),
    Rule(('CONSTANT_LEWIS_NUMBER',),lambda get:get('SOLVER') in FINITE_VOLUME and get('DIFFUSIVITY_MODEL')=='CONSTANT_LEWIS',
         'Acts with DIFFUSIVITY_MODEL= CONSTANT_LEWIS.','It acts only with DIFFUSIVITY_MODEL= CONSTANT_LEWIS.','143-146',
         'CFluidModel.cpp'),
    Rule(('SPECIFIED_INLET_PROFILE','INLET_FILENAME','INLET_INTERPOLATION_FUNCTION','INLET_INTERPOLATION_DATA_TYPE',
          'PRINT_INLET_INTERPOLATED_DATA','INLET_MATCHING_TOLERANCE'),solvers(*FINITE_VOLUME),
         'Acts for compressible and incompressible finite volume flow.',
         'This solver ignores the profile file and uses the uniform values of the inlet. Set NO.','7652; CNEMOEulerSolver.cpp 2169',
         'CFEM_DG_EulerSolver.cpp','error',('SPECIFIED_INLET_PROFILE',),
         when=lambda get:any(names(get(key)) for key in INLETS)),
    Rule(('RAMP_MUSCL','KIND_MUSCL_RAMP','RAMP_MUSCL_COEFF','RAMP_MUSCL_POWER'),solvers(*FLOW),
         'Acts for finite volume flow. The discrete adjoint uses full MUSCL from the first iteration.',
         'This solver does not ramp MUSCL.','259','CFluidIteration.cpp',only=('RAMP_MUSCL',)),
    Rule(('USE_ACCURATE_FLUX_JACOBIANS',),solvers(*COMPRESSIBLE),'Acts for EULER, NAVIER_STOKES and RANS.',
         'This solver has no such switch.','38','ausm_slau.cpp'),
    Rule(('WRT_FORCES_BREAKDOWN',),solvers(*FLOW,*DG),'Acts for flow solvers.','This solver writes no forces file.','2539',
         'CFlowOutput.cpp'),
    Rule(('SCHMIDT_NUMBER_LAMINAR',),lambda get:get('SOLVER') in FINITE_VOLUME and get('DIFFUSIVITY_MODEL')=='CONSTANT_SCHMIDT'
         and get('KIND_SCALAR_MODEL') not in (None,'NONE'),'Acts with a species model and DIFFUSIVITY_MODEL= CONSTANT_SCHMIDT.',
         'It acts only with a species model and DIFFUSIVITY_MODEL= CONSTANT_SCHMIDT.','141','CFluidModel.cpp'),
    Rule(('SAVE_LIBROM',),lambda get:get('SOLVER') not in HEAT,'Not available for HEAT_EQUATION.',
         'The solver looks for a flow solution, which HEAT_EQUATION does not have, and is expected to crash. Set NO.','210-211',
         'CSinglezoneDriver.cpp','error'),
    Rule(('STREAMWISE_PERIODIC_OUTLET_HEAT',),lambda get:get('STREAMWISE_PERIODIC_TEMPERATURE') is not True
         and get('RADIATION_MODEL') in (None,'NONE'),'Acts with STREAMWISE_PERIODIC_TEMPERATURE= NO and without radiation.',
         'The solver ignores it with STREAMWISE_PERIODIC_TEMPERATURE= YES or with radiation.','1876-1881','CDriver.cpp'),
    Rule(('SINE_LOAD','SINE_LOAD_COEFF'),lambda get:not (get('RAMP_LOADING') is True and (get('RAMP_TIME') or 0)>0),
         'Acts with RAMP_LOADING= NO.','The solver ignores the sine load, because RAMP_LOADING= YES comes first.','2124-2155','CFEASolver.cpp',
         only=('SINE_LOAD',),visible=('SINE_LOAD','SINE_LOAD_COEFF')),
    Rule(('MIXING_VISCOSITY_MODEL',),lambda get:get('FLUID_MODEL')=='FLUID_MIXTURE','Acts with FLUID_MODEL= FLUID_MIXTURE.',
         'It acts only with FLUID_MODEL= FLUID_MIXTURE.','51-52','CFluidScalar.cpp'),
    Rule(('USE_PINN',),lambda get:get('INTERPOLATION_METHOD')!='LUT','Acts with INTERPOLATION_METHOD= MLP.',
         'The solver ignores it with INTERPOLATION_METHOD= LUT.','56-58','CDataDrivenFluid.cpp'),
    Rule(('VISUALIZE_CV','REORIENT_ELEMENTS'),lambda get:get('SOLVER') not in DG,'No effect with the DG solvers.',
         'The DG solvers ignore it.','741, 764','CDriver.cpp',only=('VISUALIZE_CV',)),
    Rule(('LINEAR_SOLVER_INNER',),lambda get:get('NEWTON_KRYLOV') is True or _linear(get)[0] in FLEXIBLE
         or get('LINEAR_SOLVER_INNER')=='SMOOTHER',         # CNewtonIntegration.hpp 164-190
         'Acts with FGMRES, RESTARTED_FGMRES, FGCRODR and SMOOTHER as the outer solver, and with NEWTON_KRYLOV= YES.',
         'The solver ignores the inner solver with this outer solver.','1378-1400','CSysSolve.cpp'),
    # Values that belong to one model or scheme. A saved value is harmless, so there is no message for it.
    Rule(('MU_CONSTANT',),lambda get:get('VISCOSITY_MODEL')=='CONSTANT_VISCOSITY' or get('KIND_VERIFICATION_SOLUTION') not in
         (None,'NO_VERIFICATION_SOLUTION'),                                                                     # CMMSNS*Solution.cpp 50
         'Acts with VISCOSITY_MODEL= CONSTANT_VISCOSITY.','Another viscosity model is chosen, so the solver does not use it.','50-55',
         'CFluidModel.cpp',when=lambda get:False),
    Rule(('MU_REF','MU_T_REF','SUTHERLAND_CONSTANT'),lambda get:get('VISCOSITY_MODEL')=='SUTHERLAND','Acts with VISCOSITY_MODEL= SUTHERLAND.',
         'Another viscosity model is chosen, so the solver does not use it.','56-60','CFluidModel.cpp',when=lambda get:False),
    Rule(('MU_POLYCOEFFS',),lambda get:get('VISCOSITY_MODEL')=='POLYNOMIAL_VISCOSITY','Acts with VISCOSITY_MODEL= POLYNOMIAL_VISCOSITY.',
         'Another viscosity model is chosen, so the solver does not use it.','61-62','CFluidModel.cpp',when=lambda get:False),
    Rule(('THERMAL_CONDUCTIVITY_CONSTANT',),lambda get:get('SOLVER') in HEAT or solid_heat(get)
         or get('CONDUCTIVITY_MODEL') in ('CONSTANT_CONDUCTIVITY','COOLPROP'),                              # CHeatSolver.cpp 107
         'Acts for HEAT_EQUATION and with CONDUCTIVITY_MODEL= CONSTANT_CONDUCTIVITY.',
         'Another conductivity model is chosen, so the solver does not use it.','83-97','CFluidModel.cpp',when=lambda get:False),
    Rule(('KT_POLYCOEFFS',),lambda get:get('CONDUCTIVITY_MODEL')=='POLYNOMIAL_CONDUCTIVITY',
         'Acts with CONDUCTIVITY_MODEL= POLYNOMIAL_CONDUCTIVITY.','Another conductivity model is chosen, so the solver does not use it.','110-117',
         'CFluidModel.cpp',when=lambda get:False),
    Rule(('JST_SENSOR_COEFF',),lambda get:get('CONV_NUM_METHOD_FLOW') in ('JST','JST_KE','JST_MAT','LD2'),      # centered.cpp 262
         'Acts with the JST schemes and LD2.','Only the JST schemes and LD2 use it.','216, 296, 422','centered.hpp',when=lambda get:False),
    Rule(('VENKAT_LIMITER_COEFF',),lambda get:get('MATH_PROBLEM')=='CONTINUOUS_ADJOINT' or _smooth_limiter(get),   # CAdjEulerSolver.cpp 1335
         'Acts with MUSCL and a limiter other than NONE, BARTH_JESPERSEN and VAN_ALBADA_EDGE.',
         'No limiter in this case uses it.','186-488','CLimiterDetails.hpp',when=lambda get:False),
)
BY_KEY={key:rule for rule in RULES for key in rule.keys}
# Active in the generator for flow only, although the heat solver reads it as well (CHeatSolver.cpp 339).
def _low_mach(get):
    return get('SOLVER') in COMPRESSIBLE and get('LOW_MACH_PREC') is True and get('TIME_DISCRE_FLOW')=='EULER_IMPLICIT'


def _heat(get):
    return get('SOLVER') in HEAT or solid_heat(get)


ADDED={'PYTHON_CUSTOM_SOURCE':_heat,'CFL_REDUCTION_TURB':_heat,                       # CHeatSolver.cpp 339, 170
       'WEAKLY_COUPLED_HEAT_EQUATION':solvers(*SOLID),                                 # CSolverFactory.cpp 183
       # Read by the heat solver of a coupled ELASTICITY case: CHeatSolver.cpp 86, 106-107, 160, 170, 406-445, 820.
       **dict.fromkeys(('MARKER_ISOTHERMAL','MARKER_HEATFLUX','SPECIFIC_HEAT_CP','THERMAL_CONDUCTIVITY_CONSTANT',
                        'FREESTREAM_TEMPERATURE','TIME_DISCRE_HEAT','TIMESTEP_HEAT','CFL_NUMBER','NUM_METHOD_GRAD'),solid_heat),
       'MARKER_CHT_INTERFACE':lambda get:solid_heat(get) and bool(get.case.zone_scopes()),
       'MAX_ROE_TURKEL_PREC':_low_mach}                                                # CEulerSolver.cpp 2535, 2711

# Settings that are read and never used, or only in part. One short line each, shown with the help.
NOTES={
    'SAVE_LIBROM':'It needs a build with libROM. Runs with several zones ignore it.',
    'RBF_GREEDY_TOLERANCE':'It is the largest allowed error of the surface position, a length in the unit of the mesh.',
    'OPT_LINE_SEARCH_BOUND':'Largest surface movement of an FFD deformation. It acts for FFD only.',
    'OPT_BOUND_UPPER':'It has the unit of DV_VALUE and holds for every design variable: lengths and angles alike.',
    'OPT_BOUND_LOWER':'It has the unit of DV_VALUE and holds for every design variable: lengths and angles alike.',
    'VALUE_OBJFUNC_FILENAME':'Only the geometry evaluation writes it.',
    'RAMP_OUTLET':'It needs a Giles outlet. The solver stops with a pressure outlet in MARKER_RIEMANN.',
    'MATERIAL_DENSITY':'For US enter slug/ft^3: 15.24 for steel. The solver does not convert its default 7854.',
    'MATERIAL_REFERENCE_TEMPERATURE':'For US enter R. The solver does not convert its default 288.15 (518.67 R).',
    'MG_CFL_SCALING':'The solver limits every value to between 1e-6 and 1.',
    'COMPUTE_AVERAGE':'No effect in the solver.',
    'GEO_PLOT_STATIONS':'No effect in the solver.',
    'DV_SENS_FILENAME':'No effect in the solver.',
    'DISTORTION_RACK':'No effect in the solver.',
    'MARKER_DESIGNING':'No effect in the solver.',
    'SPECIAL_OUTPUT':'No effect in the solver.',
    'UPDATE_IH':'No effect in the solver.',
    'USE_VECTORIZATION':'No effect in the solver, which always uses the vectorized scheme where one exists.',
    'REF_VELOCITY':'No effect in the solver. Every flow solver replaces it. Use INC_VELOCITY_REF for incompressible flow.',
    'REF_VISCOSITY':'No effect in the solver. Every flow solver replaces it.',
    'MUSCL_ADJTURB':'The solver accepts Off only.',
    'SLOPE_LIMITER_ADJTURB':'No effect in the solver, because MUSCL_ADJTURB must be NO.',
    'SUBSONIC_ENGINE_VALUES':'NAVIER_STOKES and RANS ignore the pressure.',
    'RAMP_MOTION_FRAME':'The solver ramps only the rotation about z or the translation along y. Other components start at full value.',
    'RAMP_MOTION_FRAME_COEFF':'The solver ramps only the rotation about z or the translation along y.',
    'WALL_ROUGHNESS':'Acts with the SA and SST turbulence models only.',
    'GUST_DIR':'Z_DIR needs a 3D mesh.',
    'NUM_METHOD_GRAD':'Plain least squares is available for the reconstruction only.',
    'REF_AREA':'For a planar 2D case enter the area per unit depth: m in SI, in for US, for example the chord length.',
    'RADIAL_BASIS_FUNCTION_PARAMETER':'It is a length in the unit of the mesh. For US, the mesh deformation run reads inches and the solver feet.',
    'HOLD_GRID_FIXED_COORD':'For US, the mesh deformation run reads inches and the solver feet.',
    'DEFORM_LIMIT':'For US, the mesh deformation run reads inches and the solver feet.',
    'SMOOTHING_EPSILON2':'Its ratio to SMOOTHING_EPSILON1 is a length squared.',
    'MARKER_WALL_SPECIES':'FLUX is a mass flux in kg/(m² s). VALUE is a mass fraction.',
    'MULTIPOINT_OUTLET_VALUE':'Same unit as the value in MARKER_OUTLET.',
    'WRT_RESTART_OVERWRITE':'A run with TIME_DOMAIN= YES needs YES.',
    'WRT_SURFACE_OVERWRITE':'A run with TIME_DOMAIN= YES needs YES.',
    'WRT_VOLUME_OVERWRITE':'A run with TIME_DOMAIN= YES needs YES.',
    'NONLINEAR_FEM_SOLUTION_METHOD':'MODIFIED_NEWTON_RAPHSON keeps the first stiffness, so a large load can give NaN.',
    'MG_PRE_SMOOTH':'The solver always uses 1 on the finest level.',
    'MG_POST_SMOOTH':'The solver always uses 0 on the finest and the coarsest level.',
    'MG_CORRECTION_SMOOTH':'The solver always uses 0 on the coarsest level.',
    'THERMAL_CONDUCTIVITY_CONSTANT':'For US enter lbf/(s R): 0.00321 for air. The US default of the solver (0.01485) is 4.6 times too large.',
    'CRITICAL_DENSITY':'No effect in the solver.',
    'FREESTREAM_INTERMITTENCY':'No effect in the solver, which only prints it.',
    'FREESTREAM_VISCOSITY':'The solver replaces it with the value of the viscosity model.',
    'FREESTREAM_VELOCITY':'The solver replaces it. Set MACH_NUMBER, AOA and SIDESLIP_ANGLE, or INC_VELOCITY_INIT for incompressible flow.',
    'CFL_REDUCTION_TURB':'HEAT_EQUATION multiplies its CFL number by it as well.',
    'INV_DESIGN_CP':'Only the Python scripts use it. A direct run ignores it.',
    'INV_DESIGN_HEATFLUX':'Only the Python scripts use it. A direct run ignores it.',
    'LINEAR_SOLVER':'The discrete adjoint uses DISCADJ_LIN_SOLVER instead.',
    'INLET_MATCHING_TOLERANCE':'It is a distance: m in SI, ft for US.',
    'DV_VALUE':'Most kinds add a length in the unit of the mesh: m in SI, in for US. Rotations are in degrees.',
    'FREESTREAM_PRESSURE':'For US enter psf. The solver does not convert its default 101325 (standard pressure is 2116.2 psf).',
    'FREESTREAM_TEMPERATURE':'For US enter R. The solver does not convert its default 288.15 (standard temperature is 518.67 R).',
    'SPECIFIC_HEAT_CP':'For US enter lbf ft/(slug R): 6008 for air. The solver does not convert its default 1004.703.',
}


def needs(key):
    rule=BY_KEY.get(key)
    return ' '.join(filter(None,(rule.needs if rule else '',NOTES.get(key,''))))


def _muscl(get,system):
    from .reconstruction import _muscl as on
    return on(get.case,get.scope,system)


class _Case:
    def __init__(self,case,scope):
        self.case,self.scope,self.read=case,scope,reader(case,scope)

    def __call__(self,key):
        return self.read(key)

    def given(self,key):
        try:
            return self.case.is_set(key,self.scope)
        except (KeyError,ValueError):
            return False


# ---------------------------------------------------------------- single values
def _gradient(get):
    """Why a case cannot do without gradients."""
    solver=get('SOLVER')
    if solver in (*WALLS,'NEMO_NAVIER_STOKES'):
        return 'The solver computes no gradients, so all viscous and turbulence terms that need them are zero.'
    if solver in HEAT:
        return 'The solver computes no gradients, which the heat equation needs on skewed meshes.'
    if solver in FLOW and (any(_muscl(get,k) for k in ('FLOW','TURB','SPECIES','HEAT'))
                           or get('MATH_PROBLEM')=='CONTINUOUS_ADJOINT' and _muscl(get,'ADJFLOW')):
        return 'The solver computes no gradients, so MUSCL reconstruction does nothing.'
    return ''


def _limiter(system):
    return lambda get:{'VAN_ALBADA_EDGE':'The solver stops with "Unknown limiter type.". This limiter works for SLOPE_LIMITER_FLOW only.'}


def _limits(system):
    def on(get,mode,gradient):
        if system=='ADJFLOW':
            return adjoint(get,mode,gradient) and get('SOLVER') in COMPRESSIBLE and _muscl(get,'ADJFLOW')
        used=dict(TURB=get('SOLVER') in ('RANS','INC_RANS') and get('KIND_TURB_MODEL') not in (None,'NONE'),
                  SPECIES=get('SOLVER') in FLOW and get('KIND_SCALAR_MODEL') not in (None,'NONE'),HEAT=_scalar_heat(get))
        return used[system] and get('MUSCL_'+system) is True
    return on


def _nondim(get):
    if get('SOLVER') in (*COMPRESSIBLE,*NEMO,*DG):
        why='This belongs to INC_NONDIM. With this solver the solver divides by zero and the run gives NaN.'
        refused=dict.fromkeys(('INITIAL_VALUES','REFERENCE_VALUES'),why)
        if get('SOLVER') in NEMO:
            refused.update(dict.fromkeys(('FREESTREAM_PRESS_EQ_ONE','FREESTREAM_VEL_EQ_MACH','FREESTREAM_VEL_EQ_ONE'),
                'With the NEMO solvers the run gives NaN or a flow that never changes. Use DIMENSIONAL.'))
        return refused
    return {}


def _inlet(get):
    refused=dict.fromkeys(('INPUT_FILE','VELOCITY_INLET','PRESSURE_INLET'),'The solver stops with "Unsupported INLET_TYPE.".')
    if get('SOLVER') in DG:
        refused['MASS_FLOW']='The DG solvers always use TOTAL_CONDITIONS.'
    return refused if get('SOLVER') in (*COMPRESSIBLE,*DG) else {}


def _pressure_based(kind,text):
    """A type of an incompressible inlet or outlet that stops the pressure-based solver. boundary_checks reports a stored one."""
    return lambda get:{kind:text} if get('SOLVER') in INC and get('KIND_INCOMP_SYSTEM')=='PRESSURE_BASED' else {}


def _has_inlet(get,mode,gradient):
    return bool(names(get('MARKER_INLET')))


def _turbulent_adjoint(get,mode,gradient):
    return (adjoint(get,mode,gradient) and get('SOLVER')=='RANS' and get('FROZEN_VISC_CONT') is False)


def _flow_adjoint(get,mode,gradient):
    return adjoint(get,mode,gradient) and get('SOLVER') in COMPRESSIBLE


def _always(get,mode,gradient):
    return True


def _others(good,text):
    """Every value except the good ones has the same reason."""
    return lambda get:_Others(good,text)


class _Others(dict):
    def __init__(self,good,text):
        self.good,self.text=good,text

    def of(self,values):
        return {v:self.text for v in values if v not in self.good}


def _model(get,kind):
    fluids={'FLAMELET':'FLUID_FLAMELET','CANTERA':'FLUID_CANTERA'}
    return {v:f'It needs FLUID_MODEL= {fluid}. The solver has no {kind} to use and is expected to crash.'
            for v,fluid in fluids.items() if get('FLUID_MODEL')!=fluid}


def _viscous(get,mode,gradient):
    return get('SOLVER') in (*VISCOUS,'INC_NAVIER_STOKES','INC_RANS')


def _jump(get):
    if get('ACTDISK_TYPE') in ('NET_THRUST','BC_THRUST','DRAG_MINUS_THRUST','MASSFLOW','POWER'):
        return {'DIFFERENCE':'The solver always uses RATIO for this ACTDISK_TYPE.'}
    return {}


def _krylov(get):
    if get('SOLVER') in FLOW:
        return {'CONJUGATE_GRADIENT':'It needs a symmetric matrix, which flow does not have. It can diverge.'}
    return {}


def _scheme(get):
    solver=get('SOLVER')
    if solver in COMPRESSIBLE:
        return dict.fromkeys(('NONE','CDS'),'The solver stops at the first iteration, because the compressible solvers have no such scheme.')
    if solver=='INC_EULER':
        return {'LD2':'The solver crashes, because LD2 needs gradients that INC_EULER does not store. Use JST or an upwind scheme.'}
    return {}


def _low_dissipation(get):
    if get('SOLVER')=='EULER' and get('CONV_NUM_METHOD_FLOW')=='ROE':
        return dict.fromkeys(('FD','NTS','FD_DUCROS','NTS_DUCROS'),'The solver crashes, because EULER has no such field. Use a viscous solver or NONE.')
    return {}


def _adjoint_scheme(get):
    refused=_Others(('LAX-FRIEDRICH','JST','ROE'),'The continuous adjoint accepts LAX-FRIEDRICH, JST and ROE only.')
    if get('CONV_NUM_METHOD_FLOW') not in (None,'NONE','JST','JST_KE','JST_MAT','LAX-FRIEDRICH'):
        refused.good=('ROE',)
        refused.text='With an upwind CONV_NUM_METHOD_FLOW the adjoint gives NaN. Use ROE here, or JST for the flow too.'
    return refused


def _shock(get):
    return {'PERSSON':'The solver crashes, because FEM_EULER has no shock capturing yet.'} if get('SOLVER')=='FEM_EULER' else {}


def _verification(get):
    if get('INC_ENERGY_EQUATION') is True:
        return {'MMS_INC_NS':'The solver stops. Set INC_ENERGY_EQUATION= NO.'}
    return {}


def _has(key):
    return lambda get,mode,gradient:get.given(key)


class Choice(NamedTuple):
    refused: Callable               # get -> {value: reason}
    lines: str
    source: str
    level: str='error'
    when: Callable=_always          # (get, mode, gradient) -> True where a saved value matters
    report: bool=True               # False: another rule already reports it


CHOICES={
    'REF_DIMENSIONALIZATION':Choice(_nondim,'1029-1054','CEulerSolver.cpp'),
    'NUM_METHOD_GRAD':Choice(lambda get:{'NONE':_gradient(get)} if _gradient(get) else {},'105-110','CNSSolver.cpp'),
    'TIME_DISCRE_ADJFLOW':Choice(lambda get:dict.fromkeys(('CLASSICAL_RK4_EXPLICIT','ADER_DG'),
        'The solver never updates the continuous adjoint with this method.'),'493-514','CAdjEulerSolver.hpp',when=_flow_adjoint),
    'TIME_DISCRE_ADJTURB':Choice(_others(('EULER_IMPLICIT',),'The solver updates the turbulent adjoint with EULER_IMPLICIT only.'),
        '187','CAdjTurbSolver.hpp',when=_turbulent_adjoint),
    **{'SLOPE_LIMITER_'+system:Choice(_limiter(system),'66-118','computeLimiters.hpp',when=_limits(system))
       for system in ('TURB','SPECIES','ADJFLOW','HEAT')},
    'INLET_TYPE':Choice(_inlet,'7227, 7352, 7423','CEulerSolver.cpp',when=_has_inlet),
    'INC_INLET_TYPE':Choice(_pressure_based('PRESSURE_INLET','The solver stops, because the pressure-based solver has no pressure inlet.'),
        '2721-2722','CIncEulerSolver.cpp',report=False),
    'INC_OUTLET_TYPE':Choice(_pressure_based('MASS_FLOW_OUTLET','The solver stops, because the pressure-based solver has no mass flow outlet.'),
        '3008-3009','CIncEulerSolver.cpp',report=False),
    'GRID_MOVEMENT':Choice(lambda get:_Others(('NONE',),BY_KEY['GRID_MOVEMENT'].text) if get('SOLVER') in NEMO else {},
        '','',report=False),
    'CONDUCTIVITY_MODEL':Choice(lambda get:_model(get,'conductivity'),'119-124','CFluidModel.cpp',when=_viscous),
    'VISCOSITY_MODEL':Choice(lambda get:_model(get,'viscosity'),'63-68','CFluidModel.cpp',when=_viscous),
    'DIFFUSIVITY_MODEL':Choice(lambda get:_model(get,'diffusivity'),'150-156','CFluidModel.cpp',
        when=lambda get,mode,gradient:_viscous(get,mode,gradient) and get('KIND_SCALAR_MODEL')=='SPECIES_TRANSPORT'),
    'ACTDISK_JUMP':Choice(_jump,'4004-4007',CONFIG,'warning',when=lambda get,mode,gradient:bool(names(get('MARKER_ACTDISK')))),
    'LINEAR_SOLVER':Choice(_krylov,'CG_LinSolver','CSysSolve.cpp','warning',
        when=lambda get,mode,gradient:get('MATH_PROBLEM')!='DISCRETE_ADJOINT'),
    'COMM_LEVEL':Choice(lambda get:{'NONE':'The solver stops, because it is not implemented.'},'5754',CONFIG,report=False),
    'CONV_NUM_METHOD_ADJFLOW':Choice(_adjoint_scheme,'2130, 2157; CAdjEulerSolver.cpp 1038','CDriver.cpp',report=False),
    'CONV_NUM_METHOD_FLOW':Choice(_scheme,'385-387; CFlowVariable.cpp 53','CEulerSolver.cpp',when=_has('CONV_NUM_METHOD_FLOW')),
    'ROE_LOW_DISSIPATION':Choice(_low_dissipation,'1992-1993','CEulerSolver.cpp'),
    'DISCADJ_LIN_PREC':Choice(lambda get:dict.fromkeys(('NONE','IDENTITY','Q_IDENTITY'),
        'The solver stops, because the discrete adjoint has no such preconditioner. Use ILU, JACOBI, LU_SGS or LINELET.'),
        '1594-1619','CSysSolve.cpp',when=lambda get,mode,gradient:get('MATH_PROBLEM')=='DISCRETE_ADJOINT'),
    'KIND_FEM_DG_SHOCK':Choice(_shock,'5881-5884','CFEM_DG_EulerSolver.cpp'),
    'KIND_VERIFICATION_SOLUTION':Choice(_verification,'80-81','CMMSIncNSSolution.cpp',
        when=lambda get,mode,gradient:get('SOLVER') in INC),
    'TIME_MARCHING':Choice(lambda get:{'ROTATIONAL_FRAME':'It does not turn on a rotating frame. Use GRID_MOVEMENT= ROTATING_FRAME.'},
        '4187, 4704',CONFIG,'warning'),
}


def unavailable(case,scope,key):
    """{value: reason} for the values of a list that SU2 cannot use in this case."""
    if key in ('MARKER_GILES','MARKER_RIEMANN'):
        return types(case,scope,key)
    if key not in CHOICES:
        return {}
    if scope=='master' and case.zone_scopes():
        # Master offers what at least one of the zones that read it can use.
        found=[unavailable(case,zone,key) for zone in heirs(case,key)]
        return {v:why for v,why in found[0].items() if all(v in other for other in found)} if found else {}
    refused=CHOICES[key].refused(_Case(case,scope))
    return refused.of(case.table.get(key).enum_values or ()) if isinstance(refused,_Others) else refused


# ---------------------------------------------------------------- whole settings
def _unused(case,scope,key):
    get=_Case(case,scope)
    return get('SOLVER') in SOLVERS and not BY_KEY[key].acts(get)


def blocked(case,scope,key):
    """The rule that hides a setting here. Master keeps what at least one of its zones can use."""
    if key not in BY_KEY or key in BY_KEY[key].visible:
        return None
    if scope=='master' and case.zone_scopes():
        found=heirs(case,key)
        return BY_KEY[key] if found and all(_unused(case,zone,key) for zone in found) else None
    return BY_KEY[key] if _unused(case,scope,key) else None


def restrict(case,active):
    for key,allowed in ADDED.items():
        for scope,keys in active.items():
            zones=heirs(case,key) if scope=='master' and case.zone_scopes() else [scope]
            if any(allowed(_Case(case,zone)) for zone in zones):
                keys.add(key)
    for scope,keys in active.items():
        keys.difference_update([key for key in BY_KEY if key in keys and blocked(case,scope,key)])


def why(case,scope,key):
    """The reason a marker list or a setting is hidden, for the window and the API. Empty when it is not."""
    found=boundary_blocked(case,scope,key) or blocked(case,scope,key)
    return found.text if found else ''


NEMO_START=('SOLVER','NEMO_NAVIER_STOKES','INIT_OPTION','TD_CONDITIONS')


def new_case_defaults(before,draft,changed):
    """A case that was never saved gets the only start SU2 accepts when its solver becomes NEMO_NAVIER_STOKES.

    The line is written in the same edit, so it is visible and one undo takes both back. Opened cases stay as they are.
    """
    key,solver,start,value=NEMO_START
    if draft.path is not None or key not in changed:
        return
    old,new=(case.get(key).value for case in (before,draft))
    if new==solver and old!=solver and not draft.is_set(start):
        draft.set(start,value)
        draft.su2flow_start=True
    elif old==solver and new!=solver and getattr(draft,'su2flow_start',False):
        if start not in changed and draft.is_set(start) and draft.get(start).value==value:
            draft.unset(start)
        draft.su2flow_start=False


def _same(value,default):
    return value==default or value in (None,False,'NONE') or (isinstance(value,(tuple,list)) and not names(value))


def _notable(case,scope,key):
    """The value differs from what SU2 uses anyway."""
    held=case.get(key,scope)
    return held.is_set and not held.read_only and not _same(held.value,held.default)


def _units(get):
    """SU2 does not convert these two defaults for US (CConfig.cpp 4334; CHeatSolver.cpp 106-112)."""
    if get('SYSTEM_MEASUREMENTS')!='US':
        return
    solver=get('SOLVER')
    constant=solver in (*VISCOUS,*DG_VISCOUS) and get('CONDUCTIVITY_MODEL')=='CONSTANT_CONDUCTIVITY'
    if (constant or solver in HEAT) and not get.given('THERMAL_CONDUCTIVITY_CONSTANT'):
        yield Finding('THERMAL_CONDUCTIVITY_CONSTANT','Not set. The US default of the solver is 0.01485, but the solver reads lbf/(s R), so it '
                      'is 4.6 times too large for air. Enter 0.00321 for air (0.0257 W/(m K)).','4334',CONFIG,'warning')
    if solver in HEAT and not get.given('SPECIFIC_HEAT_CP'):
        yield Finding('SPECIFIC_HEAT_CP','Not set. The solver does not convert its default 1004.703 J/(kg K) for US. '
                      'Enter 6008 lbf ft/(slug R) for the same value.','106-112','CHeatSolver.cpp','warning')


def _us_material(get):
    if get('SYSTEM_MEASUREMENTS')!='US':
        return
    solver=get('SOLVER')
    if solver in (*HEAT,*SOLID) and not get.given('MATERIAL_DENSITY'):
        yield Finding('MATERIAL_DENSITY','Not set. The solver does not convert its default 7854 for US, so the material is 515 times too dense. '
                      'Enter 15.24 slug/ft^3 for the same density (steel).','5277',CONFIG,'warning')
    expands=any(isinstance(v,(int,float)) and v for v in get('MATERIAL_THERMAL_EXPANSION_COEFF') or ())
    if solver in SOLID and expands and not get.given('MATERIAL_REFERENCE_TEMPERATURE'):
        yield Finding('MATERIAL_REFERENCE_TEMPERATURE','Not set. The solver does not convert its default 288.15 for US, so the run uses 288.15 R '
                      '(160 K). Enter 518.67 R for the same temperature.','2701',CONFIG,'warning')


def _step_limit(get):
    solver=get('SOLVER')
    if solver not in FLOW or not get.given('MAX_DELTA_TIME') or get('MAX_DELTA_TIME')==1e6:
        return
    key='INC_NONDIM' if solver in INC else 'REF_DIMENSIONALIZATION'
    if get(key) not in (None,'DIMENSIONAL') and not (solver in INC and _reference_ones(get)):
        yield Finding('MAX_DELTA_TIME',f'The solver does not scale this limit, so it is in seconds only with {key}= DIMENSIONAL. '
                      'Otherwise multiply the seconds by the reference velocity.','569','CFVMFlowSolverBase.hpp','warning')


def _outlet_ramp(get):
    if get('RAMP_OUTLET') is True and get('SOLVER') in COMPRESSIBLE and get('MATH_PROBLEM')=='DIRECT':
        for row in get('MARKER_RIEMANN') or ():
            if getattr(row,'kind',None) in ('STATIC_PRESSURE','RADIAL_EQUILIBRIUM'):
                yield Finding('RAMP_OUTLET',f'The solver stops, because it cannot ramp the pressure of {row.marker} in MARKER_RIEMANN. '
                              'Use MARKER_GILES or set NO.','352-356','CFluidIteration.cpp')
                return


def _librom(get):
    if get('SAVE_LIBROM') is True and get('SOLVER') not in HEAT:
        if get('MULTIZONE') is True:
            yield Finding('SAVE_LIBROM','Runs with several zones ignore it.','210','CSinglezoneDriver.cpp','warning')
        else:
            yield Finding('SAVE_LIBROM','It needs a build with libROM. Any other build stops at the first output.','4564','CSolver.cpp','warning')


def _us_state(get):
    """CConfig.cpp 1460-1464 has SI defaults, which the solvers read in psf and R."""
    solver=get('SOLVER')
    if get('SYSTEM_MEASUREMENTS')!='US' or solver not in (*COMPRESSIBLE,*NEMO,*DG):
        return
    reynolds=solver in (*VISCOUS,*DG_VISCOUS) and get('INIT_OPTION')=='REYNOLDS'
    if not reynolds and not get.given('FREESTREAM_PRESSURE'):
        yield Finding('FREESTREAM_PRESSURE','Not set. The solver does not convert its default 101325 for US, so the run uses 101325 psf, '
                      '48 times standard pressure. Enter 2116.2 psf for standard pressure.','1460',CONFIG,'warning')
    if not get.given('FREESTREAM_TEMPERATURE') and get('FREESTREAM_OPTION')!='DENSITY_FS':
        yield Finding('FREESTREAM_TEMPERATURE','Not set. The solver does not convert its default 288.15 for US, so the run uses 288.15 R '
                      '(160 K). Enter 518.67 R for the standard temperature.','1464',CONFIG,'warning')


def _reference_ones(get):
    if get('INC_NONDIM')=='REFERENCE_VALUES':
        keys=('INC_DENSITY_REF','INC_VELOCITY_REF','INC_TEMPERATURE_REF')
    else:
        keys=('INC_DENSITY_INIT','INC_TEMPERATURE_INIT')
        speed=[v for v in get('INC_VELOCITY_INIT') or () if isinstance(v,(int,float))]
        if abs(sum(v*v for v in speed)-1)>1e-9:
            return False
    return all(get(k)==1 for k in keys)


def _incompressible_scales(get):
    if get('SOLVER') not in INC or get('INC_NONDIM') in (None,'DIMENSIONAL') or _reference_ones(get):
        return
    if get('RADIATION_MODEL')=='P1':
        yield Finding('INC_NONDIM','P1 radiation works in SI only, so its exchange with the flow has the wrong scale. '
                      'Set INC_NONDIM= DIMENSIONAL.','179-185','CRadP1Solver.cpp')
    if get('HEAT_SOURCE') is True and get('HEAT_SOURCE_VAL'):
        yield Finding('HEAT_SOURCE_VAL','The solver does not scale the heat source. Set INC_NONDIM= DIMENSIONAL.','1899',
                      'CIncEulerSolver.cpp')


def _wall_scales(get):
    if get('REF_DIMENSIONALIZATION') in (None,'DIMENSIONAL','INITIAL_VALUES','REFERENCE_VALUES'):
        return
    if get('SOLVER') in DG_VISCOUS and _flux(get):
        yield Finding('MARKER_HEATFLUX','The DG solvers do not scale the wall heat flux. Set REF_DIMENSIONALIZATION= DIMENSIONAL.',
                      '270, 5767','CFEM_DG_NSSolver.cpp')
    if get('SOLVER')=='NEMO_NAVIER_STOKES' and names(get('MARKER_ISOTHERMAL')):
        yield Finding('MARKER_ISOTHERMAL','The NEMO solvers do not scale the wall temperature. Set REF_DIMENSIONALIZATION= DIMENSIONAL.',
                      '554, 814, 878','CNEMONSSolver.cpp')


def _nemo_start(get):
    if get('SOLVER')=='NEMO_NAVIER_STOKES' and get('INIT_OPTION')!='TD_CONDITIONS':
        yield Finding('INIT_OPTION','The solver stops, because NEMO_NAVIER_STOKES starts from pressure and temperatures only. '
                      'Set INIT_OPTION= TD_CONDITIONS.','1098-1112','CNEMOEulerSolver.cpp')


def _coolprop(get):
    if get('CONDUCTIVITY_MODEL')!='COOLPROP' or not _viscous(get,'',''):
        return
    if get('SOLVER') in ('RANS','INC_RANS') and get('TURBULENT_CONDUCTIVITY_MODEL')=='CONSTANT_PRANDTL_TURB':
        yield Finding('CONDUCTIVITY_MODEL','With a turbulent Prandtl number the solver uses THERMAL_CONDUCTIVITY_CONSTANT, not CoolProp. '
                      'Set that value, or TURBULENT_CONDUCTIVITY_MODEL= NONE.','92-97','CFluidModel.cpp','warning')
    elif get('FLUID_MODEL')!='COOLPROP':
        yield Finding('CONDUCTIVITY_MODEL','COOLPROP needs a build with CoolProp. The installed build is not checked here.',
                      '99','CFluidModel.cpp','warning')


def _implicit(get):
    solver=get('SOLVER')
    if get('MATH_PROBLEM')=='DISCRETE_ADJOINT' and solver not in DG:
        return True
    key='TIME_DISCRE_FLOW' if solver in FLOW else 'TIME_DISCRE_HEAT' if solver in HEAT else ''
    return solver in SOLID or bool(key) and get(key)=='EULER_IMPLICIT'


def _subspace(get):
    if not _implicit(get):
        return
    solver,count,key=_linear(get)
    if not isinstance(count,int):
        return
    if solver=='FGMRES' and count>1000:
        yield Finding(key,'FGMRES takes at most 1000. The solver stops at the first linear solve. Use a lower value or RESTARTED_FGMRES.',
                      '440','CSysSolve.cpp')
    # linear_settings.audit covers the direct finite volume flow solvers.
    covered=get('SOLVER') in FINITE_VOLUME and get('MATH_PROBLEM')=='DIRECT' and get('NEWTON_KRYLOV') is not True
    size=get('LINEAR_SOLVER_RESTART_FREQUENCY')
    if solver=='FGCRODR' and not covered and isinstance(size,int) and min(size,count)>200:
        yield Finding('LINEAR_SOLVER_RESTART_FREQUENCY',f'FGCRODR takes at most 200. The smaller of this and {key} is '
                      f'{min(size,count)}. The solver stops at the first linear solve.','665-679','CSysSolve.cpp')


def _motion_ramp(get):
    if get('RAMP_MOTION_FRAME') is not True or get('SOLVER') in NEMO:
        return
    key,axis=dict(ROTATING_FRAME=('ROTATION_RATE',2),STEADY_TRANSLATION=('TRANSLATION_RATE',1)).get(get('GRID_MOVEMENT'),(None,0))
    if not key:
        return
    rates=get(key) or ()
    if any(float(v) for i,v in enumerate(rates) if i!=axis and isinstance(v,(int,float))):
        yield Finding('RAMP_MOTION_FRAME',f'The solver ramps only the {"XYZ"[axis]} component of {key}. The others start at full value.',
                      '4843-4857',CONFIG,'warning')


def _roughness(get):
    if names(get('WALL_ROUGHNESS')) and get('SOLVER') in (*FLOW,*DG) and not (
            get('SOLVER') in ('RANS','INC_RANS') and get('KIND_TURB_MODEL') in ('SA','SST')):
        yield Finding('WALL_ROUGHNESS','Only the SA and SST turbulence models use the roughness. It has no effect here.',
                      '278, 545','CTurbSASolver.cpp','warning')


def _dg_limits(get):
    if get('SOLVER') not in DG:
        return
    if names(get('MARKER_ANALYZE')):
        yield Finding('MARKER_ANALYZE','The solver stops, because the DG solvers cannot analyze a surface. Clear this list.','257-258',
                      'CFlowCompFEMOutput.cpp')
    if get('GRID_MOVEMENT') in ('ROTATING_FRAME','STEADY_TRANSLATION'):
        yield Finding('GRID_MOVEMENT','The solver crashes with the DG solvers. Use NONE.','3565; CGeometry.cpp 4033','CPhysicalGeometry.cpp')


def _sutherland(get):
    keys=('MU_REF','MU_T_REF','SUTHERLAND_CONSTANT')
    missing=[k for k in keys if not get.given(k)]
    if get('SOLVER') in (*VISCOUS,*DG_VISCOUS,'INC_NAVIER_STOKES','INC_RANS') and get('VISCOSITY_MODEL')=='SUTHERLAND' and 0<len(missing)<3:
        yield Finding(missing[0],f'Set {" and ".join(missing)} too. The solver fills in its defaults only when all three Sutherland values are '
                      'missing, and crashes otherwise.','4329-4333',CONFIG)


def _plane_objective(get):
    wrong=[k for k in names(get('OBJECTIVE_FUNCTION')) if k in ('SIDEFORCE','MOMENT_X','MOMENT_Y','FORCE_Z','THRUST','FIGURE_OF_MERIT')]
    if wrong and get('SOLVER') in COMPRESSIBLE and get('MATH_PROBLEM')=='CONTINUOUS_ADJOINT' and get.case.mesh_dimension(get.scope)==2:
        yield Finding('OBJECTIVE_FUNCTION',f'The solver stops, because the continuous adjoint has no {wrong[0]} in 2D. Choose another objective.',
                      '764-862','CAdjEulerSolver.cpp')


def _reference_objective(get):
    if (get('SOLVER') in SOLID and 'REFERENCE_GEOMETRY' in names(get('OBJECTIVE_FUNCTION')) and get('REFERENCE_GEOMETRY') is not True
            and get('MATH_PROBLEM')=='DISCRETE_ADJOINT'):
        yield Finding('OBJECTIVE_FUNCTION','REFERENCE_GEOMETRY needs REFERENCE_GEOMETRY= YES and its file. The solver crashes without them.','480-484',
                      'CFEASolver.cpp')


def _adjoint_pair(get):
    scheme=get('CONV_NUM_METHOD_ADJFLOW')
    if get('SOLVER') in COMPRESSIBLE and get('MATH_PROBLEM')=='CONTINUOUS_ADJOINT' and scheme in ('JST','LAX-FRIEDRICH'):
        reason=_adjoint_scheme(get).of((scheme,)).get(scheme)
        if reason:
            yield Finding('CONV_NUM_METHOD_ADJFLOW',f'{scheme} / {reason}','1038','CAdjEulerSolver.cpp')


def _missing_partner(get):
    solver,fluid=get('SOLVER'),get('FLUID_MODEL')
    if fluid=='FLUID_FLAMELET' and solver in INC and get('KIND_SCALAR_MODEL')!='FLAMELET':
        yield Finding('KIND_SCALAR_MODEL','FLUID_MODEL= FLUID_FLAMELET needs KIND_SCALAR_MODEL= FLAMELET. The solver crashes without it.','45-71',
                      'CFluidFlamelet.cpp')
    if solver in INC and get('INC_DENSITY_MODEL')=='FLAMELET' and fluid in (None,'STANDARD_AIR','IDEAL_GAS'):
        yield Finding('INC_DENSITY_MODEL',f'FLAMELET needs FLUID_MODEL= FLUID_FLAMELET. The solver stops with {fluid}.','355-377','CIncEulerSolver.cpp')
    if solver in COMPRESSIBLE and fluid=='DATADRIVEN_FLUID' and not get.given('FILENAMES_INTERPOLATOR'):
        yield Finding('FILENAMES_INTERPOLATOR','DATADRIVEN_FLUID needs at least one file. The solver crashes without it.','48-62','CDataDrivenFluid.cpp')
    if get('VISCOSITY_MODEL')=='COOLPROP' and fluid!='COOLPROP' and _viscous(get,'',''):
        yield Finding('VISCOSITY_MODEL','COOLPROP needs a build with CoolProp. The installed build is not checked here.',
                      '54-55','CFluidModel.cpp','warning')
    if solver in NEMO and not get.given('GAS_COMPOSITION'):
        yield Finding('GAS_COMPOSITION','Give one mass fraction per species. The solver has no default and crashes without them.','56-59',
                      'CSU2TCLib.cpp')
    if solver in DG and get('NUM_METHOD_FEM_FLOW')=='NONE' and get.given('NUM_METHOD_FEM_FLOW'):
        yield Finding('NUM_METHOD_FEM_FLOW','The solver crashes with NONE. Use DG.','599','CDriver.cpp')


def _inlet_interpolation(get):
    if (get('SOLVER') in FINITE_VOLUME and get('SPECIFIED_INLET_PROFILE') is True and any(names(get(key)) for key in INLETS)
            and get('INLET_INTERPOLATION_FUNCTION') not in (None,'NONE') and get.case.mesh_dimension(get.scope)==2):
        yield Finding('INLET_INTERPOLATION_FUNCTION','In 2D, the solver takes the radius as the temperature and the temperature as the '
                      'pressure, so the run gives NaN. Set NONE and give the coordinates of the inlet points.','157-190','C1DInterpolation.cpp')


def _solution_mesh(get):
    shape={'RINGLEB':'the Ringleb channel','MMS_NS_TWO_HALF_CIRCLES':'the region between two half circles',
           'MMS_NS_TWO_HALF_SPHERES':'the region between two half spheres'}.get(get('KIND_VERIFICATION_SOLUTION'))
    if shape and get('SOLVER') in (*COMPRESSIBLE,*DG):
        yield Finding('KIND_VERIFICATION_SOLUTION',f'This solution belongs to a mesh of {shape}. On another mesh the run can give NaN.',
                      '4397-4412','CSolver.cpp','warning')


CHECKS=(_inlet_interpolation,_solution_mesh,_dg_limits,_sutherland,_plane_objective,_adjoint_pair,_missing_partner,_reference_objective,_units,_us_material,_us_state,_step_limit,_outlet_ramp,_librom,_incompressible_scales,_wall_scales,_nemo_start,_coolprop,_subspace,_motion_ramp,_roughness)


def findings(case,scope,mode='direct',gradient=''):
    """Messages for the settings and choices that are set in this physical scope."""
    get=_Case(case,scope)
    if mode=='deformation' or get('SOLVER') not in SOLVERS:
        return []
    found=boundary_findings(case,scope,mode,gradient)
    for rule in RULES:
        if rule.acts(get) or not rule.when(get):
            continue
        for key in rule.only or rule.keys:
            if not _notable(case,scope,key):
                continue
            # A value in Master can belong to another zone.
            shared=scope!='master' and key not in case.keys(scope) and any(not _unused(case,z,key) for z in heirs(case,key))
            if not shared:
                level='warning' if key=='GRAVITY_FORCE' and get('SOLVER') in (*INC,*HEAT) else rule.level
                if not (key=='GRAVITY_FORCE' and get('SOLVER') in INC):         # operating.audit reports that one
                    found.append(Finding(key,rule.text,rule.lines,rule.source,level))
    for key,choice in CHOICES.items():
        if not choice.report or not choice.when(get,mode,gradient) or (key in BY_KEY and not BY_KEY[key].acts(get)):
            continue
        value=get(key)
        reason=unavailable(case,scope,key).get(value) if isinstance(value,str) and get.given(key) else None
        if reason:
            level='warning' if key=='NUM_METHOD_GRAD' and get('SOLVER') in HEAT else choice.level
            found.append(Finding(key,f'{value} / {reason}',choice.lines,choice.source,level))
    for check in CHECKS:
        found.extend(check(get))
    return found


def audit(case,scope,mode='direct',gradient=''):
    """(errors, warnings) for the preflight."""
    errors,notes=[],[]
    for row in findings(case,scope,mode,gradient):
        where=f' ({row.source} {row.lines})' if row.source else ''
        (errors if row.level=='error' else notes).append(f'{row.key} / {row.text}{where}')
    return errors,notes


def issues(case):
    """The same messages for config.validate, once for each physical scope."""
    out=[]
    for scope in case.zone_scopes() or ['master']:
        for row in findings(case,scope):
            out.append(dict(severity=row.level,code='solver_support',message=row.text,key=row.key,line=None,scope=scope))
        if case.get('SOLVER',scope).value in INC and case.get('GRAVITY_FORCE',scope).value is True:
            out.append(dict(severity='warning',code='solver_support',message=BY_KEY['GRAVITY_FORCE'].text+' '+
                            BY_KEY['GRAVITY_FORCE'].needs,key='GRAVITY_FORCE',line=None,scope=scope))
    return out
