"""Value limits of SU2 8.6.0: one table and one checker for forms, API edits, import and run preflight.

HARD: SU2 stops, divides by zero, wraps the number or replaces it without using it. An edit with such a
value is refused at its box and preflight reports an error. ADVISED: the SU2 template documents a range
but the solver accepts other values. That is a warning and never blocks. What can never be right is in
possible_values.py: an edit is refused, an opened file keeps its value and gets a warning.

A limit that depends on another setting applies only while SU2 reads the value. Number syntax, finite
numbers and integer sizes are checked by the generator and are not repeated here. Limits that other
modules already check are listed in ``ELSEWHERE`` with the module that reports them.
"""
import re
from dataclasses import dataclass,fields,is_dataclass
from math import fsum
from typing import Callable
from core.su2model.check import INT_RANGES
from core.su2model.codecs._common import MarkerRecord
from . import ffd_boxes,possible_values
from .config_rules import COMPRESSIBLE,CONFIG,INC,NEMO,_Values,_line
from .design_variables import param_count
from .field_errors import NUMBER,state

HARD,ADVISED='hard','advised'
START=re.compile(r'[+-]?\.?\d')          # the beginning of a number
# SU2 runs in WSL or on Linux, where long has 64 bits. The generator starts from the 32 bits of a Windows build.
INT_RANGES.update({'unsigned long':(0,2**64-1),'long':(-2**63,2**63-1)})
TEMPLATE='config_template.cfg'
FEM=('FEM_EULER','FEM_NAVIER_STOKES','FEM_RANS','FEM_LES')
FVM=(*COMPRESSIBLE,*INC,*NEMO)
VISCOUS=('NAVIER_STOKES','RANS','INC_NAVIER_STOKES','INC_RANS')
IDEAL=('IDEAL_GAS','VW_GAS','PR_GAS')
ACTIVE_DISK=('MARKER_ACTDISK','MARKER_ACTDISK_BEM_CG','MARKER_ACTDISK_BEM_AXIS')
ENGINE=('MARKER_ENGINE_INFLOW','MARKER_ENGINE_EXHAUST')


@dataclass(frozen=True)
class Range:
    """Allowed values of one component (``part``) or of every component (``part=None``)."""
    key: str
    evidence: str                       # 'file lines'
    why: str
    low: float = None
    high: float = None
    open_low: bool = False              # low itself is refused
    open_high: bool = False
    exclude: tuple = ()
    part: object = None                 # None, an index or a tuple of indices
    kind: str = HARD
    when: Callable = None
    condition: str = ''                 # the same condition in words
    modes: tuple = None                 # run types that read the value. Such a limit is reported, no edit is refused
    gradient: str = ''                  # optimizer gradient method that reads it
    quiet: bool = False                 # another module reports it at preflight, so only boxes and edits use it

    def applies(self,get):
        return self.when is None or bool(self.when(get))

    def covers(self,index):
        return self.part is None or index==self.part or (isinstance(self.part,tuple) and index in self.part)

    def accepts(self,value):
        if self.low is not None and (value<=self.low if self.open_low else value<self.low):
            return False
        if self.high is not None and (value>=self.high if self.open_high else value>self.high):
            return False
        return value not in self.exclude

    @property
    def text(self):
        parts=[]
        if self.low is not None and self.high is not None and not (self.open_low or self.open_high):
            parts.append(f'{self.low:g} to {self.high:g}' if self.low!=self.high else f'{self.low:g} only')
        else:
            if self.low is not None:
                parts.append(f"{'>' if self.open_low else '≥'} {self.low:g}")
            if self.high is not None:
                parts.append(f"{'<' if self.open_high else '≤'} {self.high:g}")
        parts.extend(f'not {x:g}' for x in self.exclude)
        return ', '.join(parts)

    @property
    def source(self):
        name,_,lines=self.evidence.partition(' ')
        return lines,name


@dataclass(frozen=True)
class Relation:
    """A rule over several values. ``test`` returns a message or ''. Edits arrive one key at a time
    through the API, so only a relation inside one key (``single``) can refuse an edit."""
    key: str
    evidence: str
    test: Callable
    words: str
    kind: str = HARD
    single: bool = False
    condition: str = ''
    modes: tuple = None                 # run types that read the value. An edit is still refused
    quiet: bool = False

    source=Range.source


@dataclass(frozen=True)
class Finding:
    key: str
    index: int
    kind: str
    text: str
    lines: str
    source: str
    blocks: bool
    quiet: bool = False
    modes: tuple = None
    cell: tuple = None                            # the design variable or marker a row problem is about
    place: int = None                             # the value of this row

    @property
    def message(self):
        return f'{self.text} ({self.source} {self.lines})' if self.source else self.text

    @property
    def line(self):
        return _line(self.key,self.text,self.lines,self.source)


class _Settings(_Values):
    """Effective values of one scope, read once per check."""
    def __init__(self,case,scope):
        super().__init__(case,scope)
        self.read={}

    def __call__(self,key):
        if key not in self.read:
            self.read[key]=super().__call__(key)
        return self.read[key]


def _is(key,*values):
    return lambda get:get(key) in values


def _yes(key):
    return lambda get:get.yes(key)


def _all(*tests):
    return lambda get:all(test(get) for test in tests)


def _markers(*keys):
    return lambda get:any(get.rows(key) for key in keys)


def _iterations(get):
    values=[get.number(k) for k in ('INNER_ITER','ITER') if get.given(k)] or [get.number('ITER')]
    return max((v for v in values if v is not None),default=0)


def _dimension(get):
    try:
        return get.case.mesh_dimension(get.scope)
    except (AttributeError,OSError,ValueError):
        return None


def _plane_stress(get):
    """Linear 2D plane stress. A 3D mesh ignores FORMULATION_ELASTICITY_2D."""
    return (get('FORMULATION_ELASTICITY_2D')=='PLANE_STRESS' and get('GEOMETRIC_CONDITIONS')=='SMALL_DEFORMATIONS'
            and _dimension(get)!=3)


def _wall(*kinds):
    return lambda get:any(getattr(row,'kind',None) in kinds for row in get.rows('MARKER_WALL_FUNCTIONS'))


ZERO='The solver divides by this value.'
NONPHYSICAL='The value has no physical meaning.'
POINT='The optimization driver writes each value into the configuration of its design point. '
P1=_all(_is('SOLVER','INC_EULER','INC_NAVIER_STOKES','INC_RANS'),_is('RADIATION_MODEL','P1'))
HEAT_SOURCE=_all(P1,_yes('HEAT_SOURCE'))
SPECIES=_is('KIND_SCALAR_MODEL','SPECIES_TRANSPORT')
STANDARD_WALLS=_all(_is('SOLVER','RANS','INC_RANS'),_wall('STANDARD_WALL_FUNCTION'))
# CConfig.cpp 5963-5964: a DEFORMING surface sets DEFORM_MESH.
MESH_SOLVER=lambda get:get.yes('DEFORM_MESH') or 'DEFORMING' in get.rows('SURFACE_MOVEMENT')
AEROELASTIC=lambda get:any(kind in ('AEROELASTIC','AEROELASTIC_RIGID_MOTION') for kind in get.rows('SURFACE_MOVEMENT'))
COUNTER='The solver uses it as an iteration counter and divides by it.'
_solver=lambda *names:_is('SOLVER',*names)
_nondim=lambda name:_all(_solver(*INC),_is('INC_NONDIM',name))

RANGES=(
    # Stops in CConfig.cpp.
    Range('REYNOLDS_NUMBER','CConfig.cpp 4635-4638','The solver stops.',low=0,open_low=True,
          when=_all(_is('INIT_OPTION','REYNOLDS'),_solver('NAVIER_STOKES','RANS')),
          condition='INIT_OPTION= REYNOLDS with NAVIER_STOKES or RANS'),
    Range('TIME_STEP','CConfig.cpp 4178','The solver stops unless UNST_CFL_NUMBER sets the step.',low=0,open_low=True,
          when=lambda get:get.yes('TIME_DOMAIN') and get.number('UNST_CFL_NUMBER')==0,
          condition='TIME_DOMAIN= YES and UNST_CFL_NUMBER= 0'),
    Range('HB_PERIOD','CConfig.cpp 4784','The solver stops.',low=0,when=_is('TIME_MARCHING','HARMONIC_BALANCE'),
          condition='TIME_MARCHING= HARMONIC_BALANCE'),
    Range('UPDATE_AOA_ITER_LIMIT','CConfig.cpp 5172','The solver stops.',low=1,when=_yes('FIXED_CL_MODE'),
          condition='FIXED_CL_MODE= YES'),
    Range('CHT_INTERFACE_CONTACT_RESISTANCE','CConfig.cpp 3954-3956','The solver stops.',low=0,
          when=_markers('MARKER_CHT_INTERFACE'),condition='with MARKER_CHT_INTERFACE'),
    Range('TRANSIENT_TERM_REMOVAL_FACTOR','CConfig.cpp 4291','SIMPLEC needs 0. The solver stops.',low=0,high=0,
          when=_all(_solver(*INC),_is('KIND_INCOMP_SYSTEM','PRESSURE_BASED'),_is('KIND_PB_ITER','SIMPLEC')),
          condition='pressure-based solver with KIND_PB_ITER= SIMPLEC'),
    # Numbers SU2 replaces without a stop.
    Range('GILES_EXTRA_RELAXFACTOR','CConfig.cpp 4893','The solver replaces a larger value with 0.5.',high=.5,part=1,
          when=_markers('MARKER_GILES'),condition='with MARKER_GILES'),
    Range('LEVELS_TIME_ACCURATE_LTS','CConfig.cpp 5199-5200','The solver replaces other values with the nearest limit.',
          low=1,high=15,when=_is('TIME_DISCRE_FEM_FLOW','ADER_DG'),condition='TIME_DISCRE_FEM_FLOW= ADER_DG'),
    Range('PREDICTOR_ORDER','CFEASolver.cpp 2600','The solver uses order 0 for any larger value.',high=2,
          when=_solver('ELASTICITY'),condition='SOLVER= ELASTICITY'),
    Range('NUM_NEAREST_NEIGHBORS','CNearestNeighbor.cpp 46','The solver replaces 0 with 1.',low=1,
          when=_is('KIND_INTERPOLATION','NEAREST_NEIGHBOR','WEIGHTED_AVERAGE'),
          condition='KIND_INTERPOLATION= NEAREST_NEIGHBOR or WEIGHTED_AVERAGE'),
    Range('RCM_NUM_SEEDS','CPhysicalGeometry.cpp 4510','The solver replaces 0 with 1.',low=1),
    # Integer division or remainder by zero.
    Range('SCREEN_WRT_FREQ_INNER','CFVMFlowSolverBase.inl 537',COUNTER,low=1,
          when=_all(_solver(*FVM),_is('TIME_DISCRE_FLOW','EULER_IMPLICIT')),
          condition='flow solvers with TIME_DISCRE_FLOW= EULER_IMPLICIT'),
    Range('SCREEN_WRT_FREQ_INNER','CFEM_DG_EulerSolver.cpp 7457',COUNTER,low=1,when=_solver(*FEM),
          condition='FEM flow solvers'),
    Range('OUTPUT_WRT_FREQ','COutput.cpp 2173-2175',COUNTER,low=1),
    Range('BC_EVAL_FREQ','CEulerSolver.cpp 2784',COUNTER,low=1,
          when=_all(_solver(*COMPRESSIBLE),_markers(*ENGINE,*ACTIVE_DISK)),
          condition='compressible solvers with engine or actuator disk boundaries'),
    Range('BEM_FREQ','CEulerSolver.cpp 4473',COUNTER,low=1,
          when=_all(_solver(*COMPRESSIBLE),_is('ACTDISK_TYPE','BLADE_ELEMENT')),condition='ACTDISK_TYPE= BLADE_ELEMENT'),
    Range('OUTLIER_MITIGATION_PARAM','CEulerSolver.cpp 2606,2670',COUNTER,low=1,part=(1,2),
          when=lambda get:get('SOLVER') in COMPRESSIBLE and len(get.rows('OUTLIER_MITIGATION_PARAM'))==4
          and get.rows('OUTLIER_MITIGATION_PARAM')[0]<=_iterations(get),
          condition='compressible solvers when the start iteration is reached'),
    Range('RAMP_MOTION_FRAME_COEFF','CFluidIteration.cpp 316-323',COUNTER,low=1,part=(1,2),
          when=_yes('RAMP_MOTION_FRAME'),condition='RAMP_MOTION_FRAME= YES'),
    Range('RAMP_OUTLET_COEFF','CFluidIteration.cpp 339-344',COUNTER,low=1,part=(1,2),
          when=_yes('RAMP_OUTLET'),condition='RAMP_OUTLET= YES'),
    Range('ROM_SAVE_FREQ','CSolver.cpp 4573',COUNTER,low=1,when=_all(_yes('SAVE_LIBROM'),_yes('TIME_DOMAIN')),
          condition='SAVE_LIBROM= YES in time'),
    # Counts and sizes.
    Range('TIME_INSTANCES','CDriver.cpp 125','The solver creates no solution instance for 0.',low=1,
          when=_is('TIME_MARCHING','HARMONIC_BALANCE'),condition='TIME_MARCHING= HARMONIC_BALANCE'),
    Range('TIME_DOFS_ADER_DG','CConfig.cpp 5230-5240','The solver needs one time point.',low=1,
          when=_is('TIME_DISCRE_FEM_FLOW','ADER_DG'),condition='TIME_DISCRE_FEM_FLOW= ADER_DG'),
    *(Range(key,'fem_geometry_structure.cpp 446','The solver converts the result to an unsigned number.',low=0,
            when=_solver(*FEM),condition='FEM flow solvers')
      for key in ('QUADRATURE_FACTOR_STRAIGHT_FEM','QUADRATURE_FACTOR_CURVED_FEM')),
    Range('QUADRATURE_FACTOR_TIME_ADER_DG','CConfig.cpp 5240','The solver converts the result to an unsigned number.',low=0,
          when=_is('TIME_DISCRE_FEM_FLOW','ADER_DG'),condition='TIME_DISCRE_FEM_FLOW= ADER_DG'),
    Range('FFD_BSPLINE_ORDER','CBSplineBlending.cpp 107','The solver reads outside its array for order 0.',low=1,
          when=_is('FFD_BLENDING','BSPLINE_UNIFORM'),condition='FFD_BLENDING= BSPLINE_UNIFORM'),
    Range('FFD_DEGREE','CFreeFormDefBox.cpp 260-263',ZERO,low=1,part='ij',condition='first two degrees of each box'),
    Range('FFD_DEGREE','CFreeFormDefBox.cpp 264-265',ZERO,low=1,part='k',when=lambda get:_dimension(get)==3,
          condition='third degree of each box with a 3D mesh'),
    Range('DEFORM_NONLINEAR_ITER','CLinearElasticity.cpp 1287',ZERO+' With 0 the mesh is not deformed.',low=1),
    Range('NUMBER_INCREMENTS','CFEAIteration.cpp 175-179','With 0 the solver applies no load step.',low=1,
          when=_all(_solver('ELASTICITY'),_yes('INCREMENTAL_LOAD')),condition='INCREMENTAL_LOAD= YES'),
    Range('GEO_NUMBER_STATIONS','CPhysicalGeometry.cpp 9301,9617','The solver divides by the number of stations minus one.',
          low=2,when=_is('GEO_DESCRIPTION','WING','FUSELAGE','NACELLE'),modes=('optimization',),
          condition='The geometry evaluation for a wing, fuselage or nacelle'),
    # Division by zero, logarithm and square root.
    Range('GAMMA_VALUE','CIdealGas.cpp 34','The solver divides by GAMMA_VALUE minus 1.',exclude=(1,),
          when=_all(_solver(*COMPRESSIBLE),_is('FLUID_MODEL',*IDEAL)),condition='FLUID_MODEL= IDEAL_GAS, VW_GAS or PR_GAS'),
    Range('GAS_CONSTANT','CIdealGas.cpp 38',ZERO,exclude=(0,),
          when=_all(_solver(*COMPRESSIBLE),_is('FLUID_MODEL',*IDEAL)),condition='FLUID_MODEL= IDEAL_GAS, VW_GAS or PR_GAS'),
    Range('CRITICAL_PRESSURE','CVanDerWaalsGas.cpp 31-32',ZERO,exclude=(0,),
          when=_all(_solver(*COMPRESSIBLE),_is('FLUID_MODEL','VW_GAS','PR_GAS')),condition='FLUID_MODEL= VW_GAS or PR_GAS'),
    Range('CRITICAL_TEMPERATURE','CPengRobinson.cpp 44,58','The solver divides by its square root.',low=0,open_low=True,
          when=_all(_solver(*COMPRESSIBLE),_is('FLUID_MODEL','PR_GAS')),condition='FLUID_MODEL= PR_GAS'),
    Range('FREESTREAM_TEMPERATURE','CIdealGas.cpp 57',ZERO,low=0,open_low=True,
          when=_all(_solver(*COMPRESSIBLE),_is('FLUID_MODEL','STANDARD_AIR','IDEAL_GAS'),
                    _is('FREESTREAM_OPTION','TEMPERATURE_FS')),
          condition='ideal gas with FREESTREAM_OPTION= TEMPERATURE_FS'),
    Range('FREESTREAM_TEMPERATURE','CHeatSolver.cpp 93-99',ZERO,exclude=(0,),
          when=_all(_solver('HEAT_EQUATION'),_is('INC_NONDIM','INITIAL_VALUES')),
          condition='HEAT_EQUATION with INC_NONDIM= INITIAL_VALUES'),
    Range('FREESTREAM_DENSITY','CIdealGas.cpp 62',ZERO,low=0,open_low=True,
          when=_all(_solver(*COMPRESSIBLE),_is('FLUID_MODEL','STANDARD_AIR','IDEAL_GAS'),
                    _is('FREESTREAM_OPTION','DENSITY_FS')),condition='ideal gas with FREESTREAM_OPTION= DENSITY_FS'),
    Range('REYNOLDS_LENGTH','CEulerSolver.cpp 980',ZERO,exclude=(0,),
          when=_all(_is('INIT_OPTION','REYNOLDS'),_solver('NAVIER_STOKES','RANS')),
          condition='INIT_OPTION= REYNOLDS with NAVIER_STOKES or RANS'),
    Range('REF_LENGTH','CFVMFlowSolverBase.inl 2149',ZERO,exclude=(0,),when=_solver(*FVM),condition='flow solvers'),
    Range('MOLECULAR_WEIGHT','CIncEulerSolver.cpp 321',ZERO,exclude=(0,),
          when=lambda get:get('SOLVER') in INC and get('FLUID_MODEL') in ('INC_IDEAL_GAS','INC_IDEAL_GAS_POLY','FLUID_MIXTURE'),
          condition='incompressible gas models'),
    Range('BULK_MODULUS','CIncEulerSolver.cpp 471','The solver divides by its square root.',low=0,open_low=True,
          when=_all(_solver(*INC),_is('FLUID_MODEL','CONSTANT_DENSITY')),
          condition='incompressible solver with FLUID_MODEL= CONSTANT_DENSITY'),
    Range('INC_DENSITY_REF','CIncEulerSolver.cpp 438,481',ZERO,exclude=(0,),when=_nondim('REFERENCE_VALUES'),
          condition='INC_NONDIM= REFERENCE_VALUES'),
    Range('INC_VELOCITY_REF','CIncEulerSolver.cpp 439,451',ZERO,exclude=(0,),when=_nondim('REFERENCE_VALUES'),
          condition='INC_NONDIM= REFERENCE_VALUES'),
    Range('INC_TEMPERATURE_REF','CIncEulerSolver.cpp 440,455',ZERO,exclude=(0,),
          when=_all(_solver(*INC,'HEAT_EQUATION'),_is('INC_NONDIM','REFERENCE_VALUES')),
          condition='INC_NONDIM= REFERENCE_VALUES'),
    Range('INC_TEMPERATURE_INIT','CIncEulerSolver.cpp 434,455',ZERO,exclude=(0,),when=_nondim('INITIAL_VALUES'),
          condition='INC_NONDIM= INITIAL_VALUES'),
    Range('SPECIFIC_HEAT_CP','CHeatSolver.cpp 106-107',ZERO,exclude=(0,),when=_solver('HEAT_EQUATION'),
          condition='SOLVER= HEAT_EQUATION'),
    Range('MATERIAL_DENSITY','CHeatSolver.cpp 106-107',ZERO,exclude=(0,),when=_solver('HEAT_EQUATION'),
          condition='SOLVER= HEAT_EQUATION'),
    *(Range(key,'CHeatSolver.cpp 106-107',ZERO,exclude=(0,),
            when=lambda get:get('SOLVER')=='ELASTICITY' and get('WEAKLY_COUPLED_HEAT_EQUATION') is True,
            condition='ELASTICITY with WEAKLY_COUPLED_HEAT_EQUATION= YES') for key in ('SPECIFIC_HEAT_CP','MATERIAL_DENSITY')),
    Range('MU_T_REF','CSutherland.hpp 48',ZERO,exclude=(0,),
          when=lambda get:get('SOLVER') in VISCOUS and get('VISCOSITY_MODEL')=='SUTHERLAND'
          and get('FLUID_MODEL')!='STANDARD_AIR',condition='viscous flow with VISCOSITY_MODEL= SUTHERLAND'),
    Range('PRANDTL_LAM','CConstantPrandtl.hpp 49-51',ZERO,exclude=(0,),
          when=_all(_solver(*VISCOUS),_is('CONDUCTIVITY_MODEL','CONSTANT_PRANDTL')),
          condition='viscous flow with CONDUCTIVITY_MODEL= CONSTANT_PRANDTL'),
    Range('PRANDTL_TURB','viscous_fluxes.hpp 273',ZERO,exclude=(0,),when=_solver('RANS','INC_RANS'),condition='RANS'),
    Range('FREESTREAM_TURB2LAMVISCRATIO','CTurbSSTSolver.cpp 125',ZERO,exclude=(0,),
          when=_all(_solver('RANS','INC_RANS'),_is('KIND_TURB_MODEL','SST')),condition='SST turbulence'),
    Range('CFL_REDUCTION_ADJFLOW','CConfig.cpp 5160',ZERO,exclude=(0,),
          when=_is('MATH_PROBLEM','CONTINUOUS_ADJOINT'),condition='MATH_PROBLEM= CONTINUOUS_ADJOINT'),
    Range('CFL_REDUCTION_ADJTURB','CAdjTurbSolver.cpp 477',ZERO,exclude=(0,),
          when=_all(_is('MATH_PROBLEM','CONTINUOUS_ADJOINT'),_solver('RANS')),condition='continuous adjoint of RANS'),
    Range('CFL_REDUCTION_SPECIES','CSpeciesFlameletSolver.cpp 392',ZERO,exclude=(0,),
          when=_is('KIND_SCALAR_MODEL','FLAMELET'),condition='KIND_SCALAR_MODEL= FLAMELET'),
    Range('HIGHLITE_AREA','CEulerSolver.cpp 3423-3424',ZERO,exclude=(0,),
          when=_all(_solver(*COMPRESSIBLE),_markers(*ENGINE,*ACTIVE_DISK)),
          condition='compressible solvers with engine or actuator disk boundaries'),
    Range('RADIAL_BASIS_FUNCTION_PARAMETER','CRadialBasisFunction.cpp 74',ZERO,exclude=(0,),
          when=lambda get:get('KIND_INTERPOLATION')=='RADIAL_BASIS_FUNCTION' or get('DEFORM_KIND')=='RBF',
          condition='radial basis interpolation or mesh deformation'),
    Range('NEWMARK_BETA','CFEASolver.cpp 1545-1550',ZERO,exclude=(0,),
          when=_all(_solver('ELASTICITY'),_yes('TIME_DOMAIN')),condition='structural solver in time'),
    Range('POISSON_RATIO','CFEAElasticity.hpp 217-218','The solver divides by 1 + value and by 1 - 2 value.',exclude=(-1,.5),
          when=_all(_solver('ELASTICITY'),lambda get:not _plane_stress(get)),condition='SOLVER= ELASTICITY'),
    # The 2D stiffness is E/(1 - value^2) here, so 0.5 (incompressible) is valid.
    Range('POISSON_RATIO','CFEALinearElasticity.cpp 158-164','The solver divides by 1 - value squared.',exclude=(-1,1),
          when=_all(_solver('ELASTICITY'),_plane_stress),condition='linear plane stress'),
    Range('KNOWLES_N','nonlinear_models.cpp 192-194',ZERO,exclude=(0,),
          when=_all(_solver('ELASTICITY'),_is('MATERIAL_MODEL','KNOWLES')),condition='MATERIAL_MODEL= KNOWLES'),
    Range('DEFORM_POISSONS_RATIO','CFEALinearElasticity.cpp 292','The solver divides by 1 + value and by 1 - 2 value.',
          exclude=(-1,.5),when=MESH_SOLVER,condition='DEFORM_MESH= YES or a DEFORMING surface'),
    Range('DEFORM_ELASTICITY_MODULUS','CMeshSolver.cpp 451',ZERO,exclude=(0,),
          when=lambda get:MESH_SOLVER(get) and get('DEFORM_STIFFNESS_TYPE')=='WALL_DISTANCE'
          and bool(get.number('DEFORM_STIFF_LAYER_SIZE')),condition='a deforming mesh with a stiff layer'),
    # Stops with CFL_ADAPT= YES.
    Range('CFL_ADAPT_PARAM','CConfig.cpp 5948-5950','The factor down reduces the CFL number. The solver stops.',high=1,part=0,
          when=_yes('CFL_ADAPT'),condition='CFL_ADAPT= YES'),
    Range('CFL_ADAPT_PARAM','CConfig.cpp 5952-5954','The factor up raises the CFL number. The solver stops.',low=1,part=1,
          when=_yes('CFL_ADAPT'),condition='CFL_ADAPT= YES'),
    # Radiation, species, aeroelastic motion and wall functions.
    Range('HEAT_SOURCE_AXES','CRadSolver.cpp 71','Heat source radii are divisors.',exclude=(0,),part=(0,1),when=HEAT_SOURCE,
          condition='P1 radiation with HEAT_SOURCE= YES'),
    Range('HEAT_SOURCE_AXES','CRadSolver.cpp 71','Heat source radii are divisors.',exclude=(0,),part=2,
          when=lambda get:HEAT_SOURCE(get) and _dimension(get)!=2,condition='P1 radiation with HEAT_SOURCE= YES, not with a 2D mesh'),
    Range('SCHMIDT_NUMBER_LAMINAR','CConstantSchmidt.hpp 49',ZERO,exclude=(0,),
          when=_all(SPECIES,_is('DIFFUSIVITY_MODEL','CONSTANT_SCHMIDT')),condition='species with CONSTANT_SCHMIDT'),
    Range('SCHMIDT_NUMBER_TURBULENT','species_sources.cpp 123',ZERO,exclude=(0,),
          when=_all(SPECIES,_solver('RANS','INC_RANS')),condition='species with turbulence'),
    Range('WALLMODEL_KAPPA','CTurbSSTSolver.cpp 571',ZERO,exclude=(0,),
          when=_all(STANDARD_WALLS,_is('KIND_TURB_MODEL','SST')),condition='wall functions with SST'),
    Range('WALLMODEL_KAPPA','CTurbSSTSolver.cpp 494',ZERO,exclude=(0,),
          when=lambda get:get('SOLVER') in ('RANS','INC_RANS') and get('KIND_TURB_MODEL')=='SST'
          and get('KIND_ROUGHSST_MODEL')=='LIMITER_KNOPP' and bool(get.rows('WALL_ROUGHNESS')),
          condition='rough walls with KIND_ROUGHSST_MODEL= LIMITER_KNOPP'),
    Range('WALLMODEL_KAPPA','wall_model.cpp 372-379','The solver uses its logarithm and divides by it.',low=0,open_low=True,
          when=_wall('LOGARITHMIC_WALL_MODEL'),condition='LOGARITHMIC_WALL_MODEL'),
    # Values the optimization driver writes into the configuration of a design point.
    Range('MULTIPOINT_REYNOLDS_NUMBER','CConfig.cpp 4635-4638',POINT+'The solver stops.',low=0,open_low=True,modes=('optimization',),
          when=_all(_is('INIT_OPTION','REYNOLDS'),_solver('NAVIER_STOKES','RANS')),
          condition='INIT_OPTION= REYNOLDS with NAVIER_STOKES or RANS'),
    Range('MULTIPOINT_FREESTREAM_TEMPERATURE','CIdealGas.cpp 57',POINT+ZERO,low=0,open_low=True,modes=('optimization',),
          when=_all(_solver(*COMPRESSIBLE),_is('FLUID_MODEL','STANDARD_AIR','IDEAL_GAS'),
                    _is('FREESTREAM_OPTION','TEMPERATURE_FS')),condition='ideal gas with FREESTREAM_OPTION= TEMPERATURE_FS'),
    Range('MULTIPOINT_FREESTREAM_PRESSURE','CIdealGas.cpp 57-58',POINT+'It sets the density and the speed of sound.',
          low=0,open_low=True,modes=('optimization',),
          when=lambda get:get('SOLVER') in COMPRESSIBLE and (get('SOLVER')=='EULER' or get('INIT_OPTION')=='TD_CONDITIONS'
          or get('FREESTREAM_OPTION')=='DENSITY_FS'),condition='pressure used as input'),
    Range('MULTIPOINT_OUTLET_VALUE','CEulerSolver.cpp 7539-7548',POINT+NONPHYSICAL,low=0,open_low=True,kind=ADVISED,
          modes=('optimization',),when=_solver(*COMPRESSIBLE),condition='compressible solvers'),
    # Accepted by SU2, with a warning.
    Range('HEAT_SOURCE_AXES','CRadSolver.cpp 71','The solver uses the square, so the sign has no effect.',low=0,kind=ADVISED,
          when=HEAT_SOURCE,condition='P1 radiation with HEAT_SOURCE= YES'),
    Range('SCATTERING_COEFF','radiation.cpp 76',NONPHYSICAL,low=0,kind=ADVISED,when=P1,condition='RADIATION_MODEL= P1'),
    Range('CFL_NUMBER_RAD','CRadP1Solver.cpp 523-530','With 0 the radiation field does not change.',low=0,open_low=True,
          kind=ADVISED,when=P1,condition='RADIATION_MODEL= P1'),
    Range('SPECIES_INIT','CConfig.cpp 6046-6048','The solver prints a warning.',low=0,high=1,kind=ADVISED,when=SPECIES,
          condition='SPECIES_TRANSPORT'),
    Range('DIFFUSIVITY_CONSTANT','CSpeciesSolver.cpp 63-68',NONPHYSICAL,low=0,open_low=True,kind=ADVISED,
          when=_all(SPECIES,_is('DIFFUSIVITY_MODEL','CONSTANT_DIFFUSIVITY')),condition='species with CONSTANT_DIFFUSIVITY'),
    Range('SCHMIDT_NUMBER_LAMINAR','CConstantSchmidt.hpp 49',NONPHYSICAL,low=0,kind=ADVISED,
          when=_all(SPECIES,_is('DIFFUSIVITY_MODEL','CONSTANT_SCHMIDT')),condition='species with CONSTANT_SCHMIDT'),
    Range('SCHMIDT_NUMBER_TURBULENT','species_sources.cpp 123',NONPHYSICAL,low=0,kind=ADVISED,
          when=_all(SPECIES,_solver('RANS','INC_RANS')),condition='species with turbulence'),
    *(Range(key,'CSolver.cpp 2625-2651','The sign has no effect on the motion.',low=0,kind=ADVISED,when=AEROELASTIC,
            condition='aeroelastic motion') for key in ('PLUNGE_NATURAL_FREQUENCY','PITCH_NATURAL_FREQUENCY')),
    Range('WALLMODEL_KAPPA','CNSSolver.cpp 976-984',NONPHYSICAL,low=0,open_low=True,kind=ADVISED,when=STANDARD_WALLS,
          condition='STANDARD_WALL_FUNCTION'),
    Range('WALLMODEL_RELFAC','CNSSolver.cpp 1003-1012','The wall iteration does not move, and the solver uses y+ = 30.',low=0,
          open_low=True,kind=ADVISED,when=STANDARD_WALLS,condition='STANDARD_WALL_FUNCTION'),
    Range('WALLMODEL_MAXITER','CNSSolver.cpp 1005-1012','The wall iteration stops after one step, and the solver uses y+ = 30.',low=1,
          kind=ADVISED,when=STANDARD_WALLS,condition='STANDARD_WALL_FUNCTION'),
    # Reported at preflight by other modules. Here for the boxes and the edits.
    Range('MACH_NUMBER','CFlowOutput.cpp 2103','The equivalent area needs supersonic flow.',low=1,open_low=True,quiet=True,
          when=_all(_solver(*COMPRESSIBLE),_yes('EQUIV_AREA')),condition='EQUIV_AREA= YES'),
    Range('OPT_RELAX_FACTOR','shape_optimization.py 230-235','A shape optimization divides the design bounds by it.',
          exclude=(0,),kind=ADVISED,quiet=True,condition='shape optimization'),
    Range('FIN_DIFF_STEP','gradients.py 963',ZERO,exclude=(0,),modes=('optimization',),gradient='FINDIFF',
          condition='finite difference gradients'),
    # Unusual, but possible.
    *(Range(key,'CConfig.cpp 2827-2833','With 0 the solver calculates nothing.',low=1,kind=ADVISED)
      for key in ('ITER','INNER_ITER','OUTER_ITER','TIME_ITER')),
    Range('LINEAR_SOLVER_ITER','CConfig.cpp 2009','With 0 the linear equations are not solved.',low=1,kind=ADVISED),
    Range('LINEAR_SOLVER_ERROR','CConfig.cpp 2007','The linear solver stops before its first step.',high=1,open_high=True,kind=ADVISED),
    Range('FREESTREAM_TURBULENCEINTENSITY','CConfig.cpp 1552','It is a share: 0.05 stands for 5 %.',high=1,kind=ADVISED),
    Range('OUTPUT_PRECISION','CConfig.cpp 2365-2368','A number holds 17 digits.',high=17,kind=ADVISED),
    *(Range(key,'CConfig.cpp 2035-2047','A factor above 1 can make the run unstable.',high=1,kind=ADVISED)
      for key in ('RELAXATION_FACTOR_PRESSURE','RELAXATION_FACTOR_ADJOINT','RELAXATION_FACTOR_CHT')),
    # Ranges the SU2 template documents. The solver accepts other values.
    Range('TRANSIENT_TERM_REMOVAL_FACTOR',TEMPLATE+' 374','Range in the template.',low=0,high=1,kind=ADVISED),
    Range('ENTROPY_FIX_COEFF',TEMPLATE+' 1907','Range in the template.',low=0,high=1,kind=ADVISED),
    Range('UQ_COMPONENT',TEMPLATE+' 2499','Values in the template.',low=1,high=3,kind=ADVISED),
    Range('UQ_URLX',TEMPLATE+' 2505','Range in the template.',low=0,high=1,kind=ADVISED),
    Range('UQ_DELTA_B',TEMPLATE+' 2508','Range in the template.',low=0,high=1,kind=ADVISED),
)


def _ordered(key,*pairs):
    def test(get):
        values=get.rows(key)
        for a,b,name in pairs:
            if b<len(values) and values[a]>values[b]:
                return f'{name}The minimum {values[a]:g} is larger than the maximum {values[b]:g}.',b
        return ''
    return test


def _pair(low,high):
    def test(get):
        a,b=get.number(low),get.number(high)
        return f'{low} {a:g} is larger than {high} {b:g}.' if None not in (a,b) and a>b else ''
    return test


def _nonzero_sum(key,wanted,option):
    def test(get):
        values=get.rows(key)
        if get('SOLVER') in INC and get(option)==wanted and sum(float(v) for v in values)==0:
            return 'The coefficients add up to 0. The solver treats them as not set and stops.'
        return ''
    return test


def _zero_vector(key,indices,used,text):
    def test(get):
        values=get.rows(key)
        if used(get) and len(values)>max(indices) and not any(values[i] for i in indices):
            return text,indices[0]
        return ''
    return test


def _materials(get):
    keys=('ELASTICITY_MODULUS','POISSON_RATIO','MATERIAL_DENSITY','MATERIAL_THERMAL_EXPANSION_COEFF')
    counts={key:len(get.rows(key)) or 1 for key in keys}
    if len(set(counts.values()))>1:
        return 'One value per material is needed. Found '+', '.join(f'{k} {n}' for k,n in counts.items())+'.'
    return ''


def _moment_origin(get):
    counts=[len(get.rows('REF_ORIGIN_MOMENT_'+axis)) for axis in 'XYZ']
    if len(set(counts))>1:
        return 'REF_ORIGIN_MOMENT_X, _Y and _Z need the same number of values. Found {}, {} and {}.'.format(*counts)
    monitored=len(get.rows('MARKER_MONITORING'))
    if counts[0]>1 and counts[0]!=monitored:
        return f'{counts[0]} moment origins for {monitored} monitored boundaries. Give one origin or one per boundary.'
    return ''


def _contact(get):
    values,rows=get.rows('CHT_INTERFACE_CONTACT_RESISTANCE'),get.rows('MARKER_CHT_INTERFACE')
    if rows and all(isinstance(row,str) for row in rows):
        pairs=len(rows)//2
    else:
        pairs=len(rows)
    if len(values)>1 and len(values)!=pairs:
        return f'{len(values)} contact resistances for {pairs} interfaces. Give one value or one per interface.'
    from .contact_pairs import problem
    return problem(get.case,get.scope,len(values))


def _motion(key,size):
    def test(get):
        markers,values=len(get.rows('MARKER_MOVING')),get.rows(key)
        if markers and values and get.rows('SURFACE_MOVEMENT') and len(values)//size!=markers:
            return f'{len(values)} values for {markers} moving boundaries. The solver needs {size} per boundary.'
        return ''
    return test


def _movement(get):
    kinds,markers=len(get.rows('SURFACE_MOVEMENT')),len(get.rows('MARKER_MOVING'))
    return f'{kinds} movement types for {markers} moving boundaries. The solver needs one per boundary.' if kinds!=markers else ''


def _at_least(key,count,used):
    def test(get):
        values=get.rows(key)
        return f'The solver reads {count} values and found {len(values)}.' if used(get) and len(values)<count else ''
    return test


def _material_index(get):
    index=get.number('FEA_ID_DIRECTDIFF')
    if get('SOLVER')!='ELASTICITY' or index is None:
        return ''
    if get('DIRECT_DIFF') not in ('YOUNG_MODULUS','POISSON_RATIO','STRUCTURAL_DENSITY','STRUCTURAL_DEAD_LOAD'):
        return ''
    count=len(get.rows('ELASTICITY_MODULUS')) or 1
    return f'Material {index:g} does not exist. The first of {count} is 0.' if index>=count else ''


def _record(row):
    return getattr(row,'marker',None),getattr(row,'kind',None),tuple(getattr(row,'values',()) or ())


def _records(key,used,check,custom=False):
    """A rule over each marker of a boundary record. ``check`` returns the reason, with the place of the value if
    it is about one, or ''. ``custom`` leaves out the markers whose values a Python program sets."""
    def test(get):
        found,left=[],set(map(str,get.rows('MARKER_PYTHON_CUSTOM'))) if custom else ()
        for row in get.rows(key) if used(get) else ():
            cell=_record(row)
            reason=check(get,*cell[1:]) if cell[0] not in left else ''
            if reason:
                text,place=reason if isinstance(reason,tuple) else (reason,None)
                found.append(_Row((f'{cell[0]}: {text}',None),cell,place))
        return found
    return test


def _direction(start,name='direction'):
    def check(get,kind,values):
        part=values[start:start+3]
        return f'The {name} is 0 0 0. The solver divides by its length.' if len(part)==3 and not any(part) else ''
    return check


def _positive(*pairs,kinds=None):
    """Absolute temperature, pressure and density: (place, name) of each."""
    def check(get,kind,values):
        for index,name in pairs if kinds is None or kind in kinds else ():
            if len(values)>index and values[index]<=0:
                return (f'{name} is 0. The solver needs a value above 0.' if values[index]==0 else
                        f'{name} {values[index]:g} is negative. The solver needs the absolute value.'),index
        return ''
    return check


def _by_kind(**kinds):
    def check(get,kind,values):
        return _positive(*kinds.get(kind,()))(get,kind,values)
    return check


def _inlet_state(get,kind,values):
    names={'TOTAL_CONDITIONS':((0,'Total temperature'),(1,'Total pressure')),'MASS_FLOW':((0,'Density'),)}
    return _positive(*names.get(get('INLET_TYPE'),()))(get,kind,values)


def _outlet(get,kind,values):
    return (f'Pressure {values[0]:g} is not positive. A subsonic exit then has no valid density. The solver accepts it and ignores it '
            'only while the exit is supersonic.') if values and values[0]<=0 else ''


def _engine_inflow(get,kind,values):
    way=get('ENGINE_INFLOW_TYPE')
    if not values:
        return ''
    if way=='FAN_FACE_PRESSURE':
        return f'Pressure {values[0]:g} is not positive. The solver uses its logarithm and divides by it.' if values[0]<=0 else ''
    if way=='FAN_FACE_MDOT' and get.yes('ENGINE_EXHAUST_TO_INLET'):
        return ''                                 # SU2 takes the exhaust mass flow instead
    return 'The target is 0. The solver divides by it.' if values[0]==0 else ''


def _disk_jump(get,kind,values):
    """SU2 reads the first set below Mach 0.5 and the second set from there on."""
    mach=get.number('MACH_NUMBER')
    start=0 if mach is not None and mach<.5 else 3
    for index,name in ((start,'pressure'),(start+1,'temperature')):
        if len(values)>index and values[index]<0:
            return f'The {name} difference {values[index]:g} is negative. The solver uses 0.'
    return ''


def _turbulent_ratio(get,kind,values):
    return ('The viscosity ratio is 0. The solver divides by it.',1) if len(values)==2 and values[1]==0 else ''


def _turbulent_intensity(get,kind,values):
    return (f'Turbulence intensity {values[0]:g} is above 1. It is a share: 0.05 stands for 5 %.',0) \
        if len(values)==2 and values[0]>1 else ''


def _turbulent_count(get,kind,values):
    need={'SST':2,'SA':1}.get(get('KIND_TURB_MODEL'))
    return f"{len(values)} values. {get('KIND_TURB_MODEL')} needs {need}." if need and len(values)!=need else ''


def _streamwise(get):
    rows=get.rows('MARKER_PERIODIC')
    if get('SOLVER') not in INC or get('KIND_STREAMWISE_PERIODIC') in (None,'NONE') or not rows:
        return ''
    shift=tuple(getattr(rows[0],'values',()))[6:9]
    shift=shift[:2] if _dimension(get)==2 else shift
    return f'{rows[0].marker}: The translation is 0. The solver divides by its length for streamwise periodic flow.' \
        if shift and not any(shift) else ''


def _emissivity(get,kind,values):
    return 'Emissivity 2 makes the solver divide by zero.' if values and values[0]==2 else ''


def _emissivity_range(get,kind,values):
    return f'Emissivity {values[0]:g} is outside 0 to 1. The solver accepts it.' if values and values[0]!=2 and not 0<=values[0]<=1 else ''


def _composition(get,kind,values):
    if any(not 0<=v<=1 for v in values):
        return 'A mass fraction is outside 0 to 1. The solver prints a warning and continues.'
    return 'The mass fractions add up to more than 1. The solver prints a warning and continues.' if fsum(values)>1 else ''


def _species_sum(get):
    values=get.rows('SPECIES_INIT')
    return 'The mass fractions add up to more than 1. The solver prints a warning and continues.' \
        if SPECIES(get) and all(0<=v<=1 for v in values) and fsum(values)>1 else ''


def _extinction(get):
    a,s=get.number('ABSORPTION_COEFF'),get.number('SCATTERING_COEFF')
    return 'Absorption plus scattering is 0. The solver divides by the sum.' \
        if P1(get) and None not in (a,s) and max(a,.001)+s==0 else ''


def _cfl_limits(get):
    values=get.rows('CFL_ADAPT_PARAM')
    if not get.yes('CFL_ADAPT') or len(values)<3:
        return ''
    low,high=values[2],values[3] if len(values)>3 else 100.
    return (f'The minimum {low:g} is larger than the maximum {high:g}'+('' if len(values)>3 else ', the default')+'. The solver stops.',2) \
        if low>high else ''


def _iterations_text(get):
    text=get('OPT_ITERATIONS')
    try:
        int(text)
    except (TypeError,ValueError):
        return f'{text} is no whole number. The optimization driver stops.' if text is not None else ''
    return ''


# Index parameters of the free-form boxes: (first, last) place after the box name, and whether -1 means all.
def _design(get,kind,p):
    """(kind, text, place) of the first problem in the parameters of one design variable, or None."""
    is_polar=get('FFD_COORD_SYSTEM')=='POLAR'
    for place in range(1,min(len(ffd_boxes.AXES.get(kind,''))+1,len(p))):
        every=ffd_boxes.every(kind,place,is_polar)
        if p[place]%1:
            return HARD,f'Index {p[place]:g} is no whole number. The solver cuts the fraction and moves another control point.',place
        if int(p[place])==-1 and not every and kind=='FFD_CONTROL_POINT_2D':
            return HARD,'Index k takes no -1 with FFD_COORD_SYSTEM= POLAR. The solver would move points outside the box. Add one variable for each k.',place
        if int(p[place])<(-1 if every else 0):
            return HARD,f'Index {p[place]:g} does not exist. Use 0 or more'+(', or -1 for all.' if every else '.'),place
    if kind in ('HICKS_HENNE','HICKS_HENNE_CAMBER') and len(p)==(2 if kind=='HICKS_HENNE' else 1):
        if kind=='HICKS_HENNE' and p[0] not in (0,1,2):
            return HARD,f'Surface {p[0]:g} does not exist. Use 0 lower, 1 upper or 2 only one surface.',0
        x=p[-1]
        if x<=0 or x==1:
            return HARD,f'Bump location {x:g} gives no valid bump. The solver uses its logarithm as a divisor. Use a value between 0 and 1.',len(p)-1
        if x>1:
            return ADVISED,f'Bump location {x:g} is behind the trailing edge. The solver accepts it.',len(p)-1
    if kind=='SURFACE_BUMP' and len(p)==3:
        start,end,at=p
        if end<=start:
            return HARD,f'The bump ends at {end:g} and starts at {start:g}. The end must be larger.',1
        if at<start or at==end:
            return HARD,f'Bump location {at:g} gives no valid bump. Use a value from {start:g} to below {end:g}.',2
        if at>end:
            return ADVISED,f'Bump location {at:g} is behind the end {end:g}. The solver accepts it.',2
    if kind=='CST' and len(p)==3:
        if p[0] not in (0,1):
            return HARD,f'Surface {p[0]:g} does not exist. Use 0 lower or 1 upper.',0
        if p[1]<1 or p[1]>p[2]:
            return ADVISED,f'Coefficient {p[1]:g} is outside 1 to {p[2]:g}. The solver prints a warning and continues.',1
    if kind=='NACA_4DIGITS' and len(p)==3 and p[1]==10:
        return ADVISED,'Camber position 10 is the trailing edge. The solver divides by zero for points behind it.',1
    if kind=='PARABOLIC' and p and p[0] in (0,1):
        return HARD,f'Position {p[0]:g} makes the solver divide by zero.',0
    if kind in ('ROTATION','ROTATE_GRID') and len(p)==6 and _dimension(get)==3 and p[:3]==p[3:]:
        return HARD,'Both points of the rotation axis are equal. The solver divides by their distance.',3
    if kind in ('FFD_ROTATION','FFD_CONTROL_SURFACE') and len(p)==7 and p[1:4]==p[4:]:
        return HARD,'Both points of the rotation axis are equal. The solver divides by their distance.',4
    if kind=='FFD_TWIST' and len(p)==8 and p[3]==p[6]:
        return ADVISED,'Both points of the twist axis have the same y. The solver finds no section to twist.',6
    return None


def _boxed(get,kind,p,design=False):
    """The same for the names, degrees and held planes of the FFD boxes the run uses."""
    if not kind.startswith('FFD_'):
        return None
    known='ffd boxes',design
    if known not in get.read:
        planes={axis:get.rows('FFD_FIX_'+axis.upper()) for axis in 'ijk'} if get('FFD_CONTINUITY')=='USER_INPUT' else {}
        get.read[known]=ffd_boxes.sources(get.case,get.scope,design),ffd_boxes.polar(get.case,get.scope),planes
    found,polar,planes=get.read[known]
    problems=[ffd_boxes.variable(boxes,kind,p,polar) or ffd_boxes.held(boxes,kind,p,planes,polar) for boxes in found]
    problems=[problem for problem in problems if problem]
    return min(problems,key=lambda problem:problem[0]!=HARD,default=None)


def design_problem(case,scope,kind,params,design=False):
    """(kind, text, place) of one design variable for a form or list. ``place`` counts in the parameters."""
    get=_Settings(case,scope)
    try:
        problems=[problem for problem in (_design(get,kind,params),_boxed(get,kind,params,design)) if problem]
    except (TypeError,ValueError,OverflowError):
        return None                               # incomplete, reported by the form
    return min(problems,key=lambda problem:problem[0]!=HARD,default=None)


def _designs(key,wanted,test=None):
    """The rule for DV_PARAM with DV_KIND, or for the rows of DEFINITION_DV. One result per row."""
    def problems(get):
        rows=get.rows(key)
        if key=='DV_PARAM':
            if not all(isinstance(row,(tuple,list)) for row in rows):
                return []
            rows=zip(get.rows('DV_KIND'),rows)
        else:
            rows=((row.kind,row.params) for row in rows if hasattr(row,'params'))
        out=[]
        for number,(kind,params) in enumerate(rows,1):
            params=tuple(params)
            try:
                found=test(get,kind,params,key=='DEFINITION_DV') if test else _design(get,kind,params)
            except (TypeError,ValueError,OverflowError):
                continue                          # incomplete row, reported by the generator
            if found and found[0]==wanted:
                out.append(_Row((f'Row {number} {kind}: {found[1]}',None),cell=(kind,params)))
        return out
    return problems


class _Row(tuple):
    """(text, index) with the row it is about, so an edit elsewhere in the list is not refused for it."""
    def __new__(cls,found,cell,place=None):
        made=super().__new__(cls,found)
        made.cell,made.place=cell,place
        return made


def _held_plane(axis):
    def test(get):
        if get('FFD_CONTINUITY')!='USER_INPUT':
            return ''
        polar=ffd_boxes.polar(get.case,get.scope)
        for index,number in enumerate(get.rows('FFD_FIX_'+axis)):
            texts=[ffd_boxes.plane(boxes,axis,number,polar) for boxes in ffd_boxes.sources(get.case,get.scope)] or [
                f'Plane {number:g} is negative. The solver ignores it.' if number<0 else '']
            if all(texts):
                return texts[0],index
        return ''
    return test


def _spline_order(get):
    if get('FFD_BLENDING')!='BSPLINE_UNIFORM' or not ffd_boxes.creates(get.case,get.scope):
        return ''                                 # a mesh with boxes carries its own orders
    for boxes in ffd_boxes.sources(get.case,get.scope):
        for index,text in ffd_boxes.orders(boxes,ffd_boxes.polar(get.case,get.scope),get.rows('FFD_BSPLINE_ORDER')):
            return text,index
    return ''


def _box_count(get):
    count=len(get.rows('FFD_DEFINITION')) if ffd_boxes.creates(get.case,get.scope) else 0
    return f'{count} boxes are set. The solver has room for {ffd_boxes.MAXIMUM}.' if count>ffd_boxes.MAXIMUM else ''


DEFORMING=('deformation','optimization')


def _given_direction(get):
    return get('SOLVER') in FVM and not get.yes('INLET_USE_NORMAL') and not get.yes('SPECIFIED_INLET_PROFILE')


def _given_state(get):
    return get('SOLVER') in (*COMPRESSIBLE,*NEMO) and not get.yes('SPECIFIED_INLET_PROFILE')


RELATIONS=(
    # Values inside boundary records.
    Relation('MARKER_INLET','CEulerSolver.cpp 7234-7245',_records('MARKER_INLET',_given_direction,_direction(2,'flow direction')),
             'flow direction not 0 0 0',single=True,condition='INLET_USE_NORMAL= NO and no inlet profile file'),
    Relation('MARKER_INLET','CEulerSolver.cpp 7324-7336,7384-7415',_records('MARKER_INLET',_given_state,_inlet_state),
             'total temperature, total pressure or density > 0',single=True,condition='compressible and nonequilibrium solvers'),
    Relation('MARKER_SUPERSONIC_INLET','CEulerSolver.cpp 7655',
             _records('MARKER_SUPERSONIC_INLET',_given_state,_positive((0,'Temperature'),(1,'Pressure'))),
             'temperature and pressure > 0',single=True,condition='compressible and nonequilibrium solvers'),
    Relation('MARKER_ENGINE_EXHAUST','CEulerSolver.cpp 8217',
             _records('MARKER_ENGINE_EXHAUST',_solver(*COMPRESSIBLE),_positive((0,'Total temperature'),(1,'Total pressure'))),
             'total temperature and total pressure > 0',single=True,condition='compressible solvers'),
    Relation('MARKER_RIEMANN','CEulerSolver.cpp 5338-5455',
             _records('MARKER_RIEMANN',_solver(*COMPRESSIBLE),_by_kind(
                 TOTAL_CONDITIONS_PT=((0,'Total pressure'),(1,'Total temperature')),
                 STATIC_SUPERSONIC_INFLOW_PT=((0,'Pressure'),(1,'Temperature')),
                 STATIC_SUPERSONIC_INFLOW_PD=((0,'Pressure'),(1,'Density')),DENSITY_VELOCITY=((0,'Density'),),
                 STATIC_PRESSURE=((0,'Static pressure'),))),
             'pressure, temperature and density > 0',single=True,condition='compressible solvers'),
    Relation('MARKER_GILES','CEulerSolver.cpp 6526-6540,6581-6597',
             _records('MARKER_GILES',_solver(*COMPRESSIBLE),_positive(
                 (0,'Total pressure'),(1,'Total temperature'),kinds=('TOTAL_CONDITIONS_PT','TOTAL_CONDITIONS_PT_1D'))),
             'total pressure and total temperature > 0',single=True,condition='TOTAL_CONDITIONS_PT and _1D'),
    Relation('MARKER_GILES','CEulerSolver.cpp 6679-6712',
             _records('MARKER_GILES',_solver(*COMPRESSIBLE),_positive(
                 (0,'Static pressure'),kinds=('STATIC_PRESSURE','STATIC_PRESSURE_1D','RADIAL_EQUILIBRIUM'))),
             'static pressure > 0',single=True,condition='STATIC_PRESSURE, _1D and RADIAL_EQUILIBRIUM'),
    *(Relation(key,line,_records(key,_solver('NAVIER_STOKES','RANS','NEMO_NAVIER_STOKES','FEM_NAVIER_STOKES','FEM_RANS',
                                             'FEM_LES'),_positive((0,'Temperature')),custom=True),
               'temperature > 0',single=True,condition='viscous compressible and nonequilibrium solvers')
      for key,line in (('MARKER_ISOTHERMAL','CNSSolver.cpp 646,743'),
                       ('MARKER_SMOLUCHOWSKI_MAXWELL','CNEMONSSolver.cpp 878,948'))),
    Relation('WALL_ROUGHNESS','CConfig.cpp 10060',
             _records('WALL_ROUGHNESS',lambda get:True,lambda get,kind,values:
                      ('A negative height has no effect. The solver treats the wall as smooth.',0) if values and values[0]<0 else ''),
             'height ≥ 0',single=True),
    Relation('MARKER_LOAD','CFEASolver.cpp 1993-1999',_records('MARKER_LOAD',_solver('ELASTICITY'),_direction(2)),
             'direction not 0 0 0',single=True,condition='SOLVER= ELASTICITY'),
    Relation('MARKER_DISPLACEMENT','CFEASolver.cpp 1723-1729',_records('MARKER_DISPLACEMENT',_solver('ELASTICITY'),_direction(2)),
             'direction not 0 0 0',single=True,condition='SOLVER= ELASTICITY'),
    Relation('MARKER_ENGINE_INFLOW','CEulerSolver.cpp 7873,7909,7978-7988',
             _records('MARKER_ENGINE_INFLOW',_solver(*COMPRESSIBLE),_engine_inflow),
             'Mach number or mass flow not 0, pressure > 0',single=True,condition='compressible solvers, by ENGINE_INFLOW_TYPE'),
    Relation('MARKER_ACTDISK','CEulerSolver.cpp 3764-3769',
             _records('MARKER_ACTDISK',_all(_solver(*COMPRESSIBLE),_is('ACTDISK_TYPE','VARIABLES_JUMP'),
                                            _is('ACTDISK_JUMP','DIFFERENCE')),_disk_jump),
             'pressure and temperature difference ≥ 0',single=True,
             condition='ACTDISK_TYPE= VARIABLES_JUMP with ACTDISK_JUMP= DIFFERENCE'),
    Relation('MARKER_INLET_TURBULENT','CTurbSSTSolver.cpp 645',
             _records('MARKER_INLET_TURBULENT',lambda get:get('SOLVER') in ('RANS','INC_RANS') and get('KIND_TURB_MODEL')=='SST'
                      and not get.yes('SPECIFIED_INLET_PROFILE'),_turbulent_ratio),
             'viscosity ratio not 0',single=True,condition='SST without an inlet profile file'),
    Relation('MARKER_INLET_TURBULENT','CConfig.cpp 1552',
             _records('MARKER_INLET_TURBULENT',lambda get:get('SOLVER') in ('RANS','INC_RANS') and get('KIND_TURB_MODEL')=='SST'
                      and not get.yes('SPECIFIED_INLET_PROFILE'),_turbulent_intensity),
             'intensity ≤ 1',ADVISED,True,condition='SST without an inlet profile file'),
    Relation('MARKER_INLET_TURBULENT','CConfig.cpp 5980-5989',
             _records('MARKER_INLET_TURBULENT',_is('KIND_TURB_MODEL','SST','SA'),_turbulent_count),
             'two values for SST, one for SA',condition='SST or SA'),
    Relation('MARKER_PERIODIC','flow_sources.cpp 763-780',_streamwise,'translation of the first pair not 0',single=True,
             condition='KIND_STREAMWISE_PERIODIC not NONE'),
    Relation('MARKER_EMISSIVITY','CRadP1Solver.cpp 294',_records('MARKER_EMISSIVITY',P1,_emissivity),'not 2',single=True,
             condition='RADIATION_MODEL= P1'),
    Relation('SCATTERING_COEFF','radiation.cpp 42,76',_extinction,'absorption + scattering not 0',single=True,
             condition='RADIATION_MODEL= P1'),
    Relation('CFL_ADAPT_PARAM','CConfig.cpp 5956-5958',_cfl_limits,'minimum ≤ maximum',single=True,condition='CFL_ADAPT= YES'),
    Relation('OPT_ITERATIONS','shape_optimization.py 215',_iterations_text,'whole number',single=True,modes=('optimization',),
             condition='shape optimization'),
    Relation('DV_PARAM','CSurfaceMovement.cpp 1786-1879,2590-2606,2737,2883,2950-2956,3095-3100,3200-3233,3889',_designs('DV_PARAM',HARD),
             'by DV_KIND',single=True,modes=DEFORMING,condition='shape changes'),
    Relation('DEFINITION_DV','CSurfaceMovement.cpp 1786-1879,2590-2606,2737,2883,2950-2956,3095-3100,3200-3233,3889',
             _designs('DEFINITION_DV',HARD),'by kind',single=True,modes=('optimization',),condition='shape optimization'),
    *(Relation(key,'CConfig.cpp '+line,_nonzero_sum(key,model,option),'sum not 0',single=True,quiet=True,condition=model)
      for key,line,model,option in (
          ('MU_POLYCOEFFS','5584-5590','POLYNOMIAL_VISCOSITY','VISCOSITY_MODEL'),
          ('KT_POLYCOEFFS','5593-5599','POLYNOMIAL_CONDUCTIVITY','CONDUCTIVITY_MODEL'))),
    Relation('CP_POLYCOEFFS','CConfig.cpp 5575-5581',_nonzero_sum('CP_POLYCOEFFS','INC_IDEAL_GAS_POLY','FLUID_MODEL'),
             'sum not 0',single=True,condition='FLUID_MODEL= INC_IDEAL_GAS_POLY'),
    Relation('INC_VELOCITY_INIT','CIncEulerSolver.cpp 433,451',
             _zero_vector('INC_VELOCITY_INIT',(0,1,2),_nondim('INITIAL_VALUES'),
                          'All components are 0. The solver divides by the speed. Set a velocity or INC_NONDIM= DIMENSIONAL.'),
             'not all 0',single=True,condition='INC_NONDIM= INITIAL_VALUES'),
    Relation('FLAME_INIT','CSpeciesFlameletSolver.cpp 276',
             _zero_vector('FLAME_INIT',(3,4,5),_is('FLAME_INIT_METHOD','FLAME_FRONT'),
                          'The flame normal is 0. The solver divides by its length.'),
             'normal not 0',single=True,condition='FLAME_INIT_METHOD= FLAME_FRONT'),
    Relation('REFERENCE_NODE_DISPLACEMENT','CFEASolver.cpp 2935',
             _at_least('REFERENCE_NODE_DISPLACEMENT',2,lambda get:'REFERENCE_NODE' in get.rows('OBJECTIVE_FUNCTION')),
             'one value per dimension',single=True,condition='OBJECTIVE_FUNCTION= REFERENCE_NODE'),
    Relation('ELECTRIC_FIELD_DIR','CFEANonlinearElasticity.cpp 71-83',_at_least('ELECTRIC_FIELD_DIR',2,_all(_solver('ELASTICITY'),_yes('DE_EFFECTS'))),
             'one value per dimension',single=True,condition='DE_EFFECTS= YES'),
    Relation('ELASTICITY_MODULUS','CConfig.cpp 5285-5288',_materials,'same count as the other material lists'),
    Relation('REF_ORIGIN_MOMENT_X','CConfig.cpp 4957-5018',_moment_origin,'same count in x, y, z: one, or one per monitored boundary'),
    Relation('CHT_INTERFACE_CONTACT_RESISTANCE','CConfig.cpp 3945-3952, CInterface.cpp 116',_contact,'one, or one per interface'),
    Relation('SURFACE_MOVEMENT','CConfig.cpp 4641',_movement,'one per moving boundary'),
    *(Relation('SURFACE_'+name,'CConfig.cpp '+line,_motion('SURFACE_'+name,3),'three per moving boundary') for name,line in (
        ('MOTION_ORIGIN','4715'),('TRANSLATION_RATE','4722'),('ROTATION_RATE','4729'),('PLUNGING_AMPL','4736'),
        ('PLUNGING_OMEGA','4743'),('PITCHING_AMPL','4750'),('PITCHING_OMEGA','4757'),('PITCHING_PHASE','4764'))),
    Relation('MOVE_MOTION_ORIGIN','CConfig.cpp 4775',_motion('MOVE_MOTION_ORIGIN',1),'one per moving boundary'),
    Relation('FEA_ID_DIRECTDIFF','CFEAElasticity.cpp 91-103',_material_index,'below the number of materials'),
    *(Relation(key,'CSurfaceMovement.cpp 217-225,1006-1052',_designs(key,HARD,_boxed),'existing box, index 0 to degree',
               single=True,modes=modes,quiet=True,condition='FFD kinds, boxes of the mesh or of FFD_SETTING')
      for key,modes in (('DV_PARAM',DEFORMING),('DEFINITION_DV',('optimization',)))),
    Relation('FFD_DEFINITION','CSurfaceMovement.cpp 81,4687',_box_count,'at most 15 boxes',single=True,
             modes=('deformation',),condition='DV_KIND= FFD_SETTING'),
    # SU2 accepts these.
    *(Relation(key,'CSurfaceMovement.cpp 262-268,1777-1784,1922-1930,2684-2686',_designs(key,ADVISED,_boxed),'box level read by the solver, point not held by FFD_FIX',ADVISED,True,
               modes=modes,quiet=True,condition='FFD kinds, boxes of the mesh or of FFD_SETTING')
      for key,modes in (('DV_PARAM',DEFORMING),('DEFINITION_DV',('optimization',)))),
    *(Relation('FFD_FIX_'+axis,'CSurfaceMovement.cpp 1412-1423',_held_plane(axis),'0 to degree',ADVISED,True,modes=DEFORMING,
               quiet=True,condition='FFD_CONTINUITY= USER_INPUT') for axis in 'IJK'),
    Relation('FFD_BSPLINE_ORDER','CBSplineBlending.cpp 47-64,81-88',_spline_order,'at most degree + 1',ADVISED,True,
             modes=('deformation',),quiet=True,condition='DV_KIND= FFD_SETTING with FFD_BLENDING= BSPLINE_UNIFORM'),
    Relation('MARKER_OUTLET','CEulerSolver.cpp 7517-7548',_records('MARKER_OUTLET',_solver(*COMPRESSIBLE,*NEMO),_outlet),
             'pressure > 0',ADVISED,True,condition='compressible and nonequilibrium solvers'),
    Relation('MARKER_EMISSIVITY','CRadP1Solver.cpp 294',_records('MARKER_EMISSIVITY',P1,_emissivity_range),'0 to 1',ADVISED,True,
             condition='RADIATION_MODEL= P1'),
    Relation('SPECIES_INIT','CConfig.cpp 6046-6048',_species_sum,'sum ≤ 1',ADVISED,True,condition='SPECIES_TRANSPORT'),
    Relation('MARKER_INLET_SPECIES','CConfig.cpp 6084-6100',
             _records('MARKER_INLET_SPECIES',lambda get:SPECIES(get) and not get.yes('SPECIFIED_INLET_PROFILE'),_composition),
             '0 to 1, sum ≤ 1',ADVISED,True,condition='SPECIES_TRANSPORT without an inlet profile file'),
    Relation('DV_PARAM','CSurfaceMovement.cpp 2472,2883,3088-3093,3852-3854',_designs('DV_PARAM',ADVISED),'by DV_KIND',ADVISED,True,
             modes=DEFORMING,condition='shape changes'),
    Relation('DEFINITION_DV','CSurfaceMovement.cpp 2472,2883,3088-3093,3852-3854',_designs('DEFINITION_DV',ADVISED),'by kind',
             ADVISED,True,modes=('optimization',),condition='shape optimization'),
    # SU2 accepts these but then clips or selects nothing.
    Relation('TEMPERATURE_LIMITS','CIncNSSolver.cpp 46-47',_ordered('TEMPERATURE_LIMITS',(0,1,'')),'minimum ≤ maximum',
             ADVISED,True),
    Relation('HOLD_GRID_FIXED_COORD','CLinearElasticity.cpp 1244-1245',
             _ordered('HOLD_GRID_FIXED_COORD',(0,3,'x: '),(1,4,'y: '),(2,5,'z: ')),'minimum ≤ maximum',ADVISED,True),
    Relation('SBS_BOX_BOUNDS','CTurbSASolver.cpp 1243',
             _ordered('SBS_BOX_BOUNDS',(0,1,'x: '),(2,3,'y: '),(4,5,'z: ')),'minimum ≤ maximum',ADVISED,True),
    Relation('AITKEN_DYN_MIN_INITIAL','CFEASolver.cpp 2679-2680',_pair('AITKEN_DYN_MIN_INITIAL','AITKEN_DYN_MAX_INITIAL'),
             'minimum ≤ maximum',ADVISED),
    Relation('MIN_ROE_TURKEL_PREC','roe.cpp 452-453',_pair('MIN_ROE_TURKEL_PREC','MAX_ROE_TURKEL_PREC'),
             'minimum ≤ maximum',ADVISED),
)
KEYS=frozenset(rule.key for rule in (*RANGES,*RELATIONS))|possible_values.KEYS


def _part(rule,index,row=None):
    if rule.part=='ij':                       # degrees i and j of each box; k is unused in 2D
        return index in (0,1) if row is None else row in (0,1)
    if rule.part=='k':
        return (index if row is None else row)==2
    return rule.covers(index)


def _entries(get,key):
    """(index, column, value) of each number. The column is the place inside a box or marker row."""
    value=get(key)
    rows=value if isinstance(value,(tuple,list)) else (value,)
    index=0
    for row in rows:
        cells=row if isinstance(row,(tuple,list)) else (row,)
        for column,cell in enumerate(cells):
            if cell is not None and not isinstance(cell,bool):
                try:
                    yield index,column if len(cells)>1 else index,float(cell),getattr(cell,'text',None)
                except (TypeError,ValueError):
                    pass
            index+=1


def _shown(rule,value):
    if rule.kind==HARD:
        return f'{value:g} is outside the allowed range ({rule.text}). {rule.why}'
    if rule.evidence.startswith(TEMPLATE):
        return f'{value:g} is outside the documented range ({rule.text}). The solver accepts it.'
    return f'{value:g} is outside the usual range ({rule.text}). {rule.why} the solver accepts it.'


def _whole(get,key,spec):
    """SU2 reads an integer up to the first character that is no digit: 1.5 becomes 1 and 1e3 becomes 1."""
    if spec is None or spec.value_type not in ('int','int_list','int_array'):
        return
    for index,_,value,text in _entries(get,key):
        if not text:
            continue
        try:
            meant=float(text)
        except ValueError:
            continue
        if meant!=value:
            yield Finding(key,index,HARD,f'{text} is no whole number. The solver reads {value:g}.','73-95,311','option_structure.inl',True)


def check_whole(case,key,scope='master'):
    """Refuse integer text SU2 would cut, before the edit stores only the number SU2 reads."""
    key=key.upper()
    for found in _whole(_Settings(case,scope),key,case.table.get(key)):
        error=ValueError(f'{key} / {_where(case,found,scope)}{found.message}')
        error.key,error.scope,error.index=key,scope,found.index
        raise error


def _numbers(value):
    """The texts of all numbers of one setting."""
    if is_dataclass(value):
        value=tuple(getattr(value,f.name) for f in fields(value))
    if isinstance(value,(tuple,list)):
        for part in value:
            yield from _numbers(part)
    elif isinstance(value,(int,float)) and getattr(value,'text',None):
        yield value.text,value


def _bare(value):
    """Names that SU2 makes of a mistyped value: 300x after a marker is one more marker, and both get 0."""
    rows=value if isinstance(value,(tuple,list)) else ()
    for row,after in zip(rows,rows[1:]):
        if isinstance(row,MarkerRecord) and isinstance(after,MarkerRecord) and not row.values and not after.values \
                and START.match(after.marker) and not START.match(row.marker):
            yield after.marker,row.marker


def check_numbers(case,key,scope='master',before=None):
    """Refuse a new number with text behind it: SU2 reads 6.5*10^6 as 6.5. What the opened file holds may stay.
    True when such text stays, so that the caller keeps it as it was typed."""
    def refuse(text,index=None):
        error=ValueError(f'{key} / {text}')
        error.key,error.scope,error.index=key,scope,index
        raise error
    key=key.upper()
    value=case.get(key,scope).value
    held={text for text,_ in _numbers(before)}
    stays=False
    for index,(text,read) in enumerate(_numbers(value)):
        if not NUMBER.fullmatch(text):
            stays=True
            if text not in held:
                place=_where(case,Finding(key,index,HARD,'','','',True),scope)
                refuse(f'{place}{text} is not one number. The solver would read only {read:g}.',index)
    if key=='DV_PARAM':                   # only the first entry of a design variable may be a name
        held={x for row in before or () for x in row}
        for text in (x for row in value or () for x in row[1:] if isinstance(x,str) and x not in held):
            refuse(f'{text} is not one number.')
    held=set(_bare(before))
    for text,marker in _bare(value):
        if (text,marker) not in held:
            refuse(f'{text} is not one number. The solver would read it as another boundary and use 0 for {marker}.')
    return stays


def _impossible(get,keys):
    """(key, index, text, place, cell) of the numbers that can never be right, see possible_values.py."""
    for key in keys:
        if key in possible_values.BY_KEY:
            for index,_,value,_ in _entries(get,key):
                if text:=possible_values.problem(key,index,value):
                    yield key,index,text,None,value
        elif key in possible_values.RECORDS:
            free=set(map(str,get.rows('MARKER_PYTHON_CUSTOM')))
            for row in get.rows(key):
                cell=_record(row)
                if cell[0] not in free and (found:=possible_values.record_problem(get,key,*cell[1:])):
                    yield key,None,f'{cell[0]}: {found[0]}',found[1],cell


def findings(case,scope='master',keys=None,mode=None,gradient=None):
    """Every violated limit of one scope. ``keys`` limits the scan, ``mode`` skips limits of other runs."""
    get,told=_Settings(case,scope),set()
    for rule in RANGES:
        if (keys is not None and rule.key not in keys) or (mode and rule.modes and mode not in rule.modes):
            continue
        if rule.modes and not mode or rule.gradient and gradient!=rule.gradient or not rule.applies(get):
            continue                              # read by a certain run only, so it needs the run review
        for index,column,value,_ in _entries(get,rule.key):
            if _part(rule,index,column) and not rule.accepts(value):
                yield Finding(rule.key,index,rule.kind,_shown(rule,value),*rule.source,rule.modes is None,rule.quiet,rule.modes)
                told.add(rule.key)
    for rule in RELATIONS:
        if (keys is not None and rule.key not in keys) or (mode and rule.modes and mode not in rule.modes):
            continue
        found=rule.test(get)
        for one in found if isinstance(found,list) else [found] if found else ():
            text,index=one if isinstance(one,tuple) else (one,None)
            yield Finding(rule.key,index,rule.kind,text,*rule.source,rule.single,rule.quiet,rule.modes,getattr(one,'cell',None),
                          getattr(one,'place',None))
            told.add(rule.key)
    for key,index,text,place,cell in _impossible(get,keys if keys is not None else case.keys(scope)):
        if key not in told:
            yield Finding(key,index,ADVISED,text,'','',False,cell=cell if isinstance(cell,tuple) else None,place=place)
    for key in (keys if keys is not None else case.keys(scope)):
        try:
            spec=case.table.get(key)
        except KeyError:
            continue
        yield from _whole(get,key,spec)
        for index,(text,read) in enumerate(_numbers(get(key))):
            if not NUMBER.fullmatch(text):
                yield Finding(key,index,ADVISED,f'{text} is not one number. The solver reads only {read:g}.','73-95,311','option_structure.inl',False)


def _cells(case,key,scope):
    """The design variables or markers of a list, to tell a new row from one that was there before."""
    get=_Settings(case,scope)
    if key=='DV_PARAM':
        return [(kind,tuple(row)) for kind,row in zip(get.rows('DV_KIND'),get.rows(key)) if isinstance(row,(tuple,list))]
    return [(row.kind,tuple(row.params)) if hasattr(row,'params') else _record(row) for row in get.rows(key)]


def _nonzero(value):
    try:
        return float(value)!=0
    except (TypeError,ValueError):
        return True


def _surplus(case,key,scope,before):
    """Refuse a new design variable with more parameters than SU2 reads. One that was there before stays editable.

    SU2 reads nothing after the last one (COptionDVParam). Zeros there do no harm, nor does anything given for
    FFD_SETTING, which has no parameters. Official tutorials have both."""
    held=_cells(before,key,scope) if before is not None and scope in before.scopes() else ()
    cells=_cells(case,key,scope)
    for number,(kind,params) in enumerate(cells,1):
        need=max(1,param_count(kind))             # a kind without parameters keeps one placeholder
        if len(params)>need and (kind,params) not in held and (number<len(cells) or
                kind!='FFD_SETTING' and any(map(_nonzero,params[need:]))):
            error=ValueError(f'{key} / Row {number} {kind}: {len(params)} parameters are given. The solver reads {need}.')
            error.key,error.scope,error.index=key,scope,None
            raise error


def check_edits(case,rows,before=None):
    """Refuse a hard violation in the keys one finished transaction set. Other keys stay a report.

    ``before`` is the case before the edit. A design variable or marker record it already holds is reported,
    not refused, so the rows of a list can be repaired one at a time."""
    targets={}
    for row in rows:
        if isinstance(row.get('key'),str):
            targets.setdefault(row.get('scope') or 'master',set()).add(row['key'].upper())
    for scope,keys in targets.items():
        keys={key for key in keys if case.is_set(key,scope)}      # SU2 defaults are reported, never refused
        for key in ('DV_PARAM','DEFINITION_DV'):
            if key in keys:
                _surplus(case,key,scope,before)
        for found in findings(case,scope,keys):
            if found.kind==HARD and found.blocks:
                if found.cell and before is not None and scope in before.scopes() and \
                        found.cell in _cells(before,found.key,scope):
                    continue
                error=ValueError(f'{found.key} / {_where(case,found,scope)}{found.message}')
                error.key,error.scope,error.index,error.place=found.key,scope,found.index,found.place
                raise error
        held=[(key,index,cell) for key,index,_,_,cell in _impossible(_Settings(before,scope),keys)] \
            if before is not None and scope in before.scopes() else ()
        for key,index,text,place,cell in _impossible(_Settings(case,scope),keys):
            if (key,index,cell) not in held:              # what the opened file holds may stay
                error=ValueError(f"{key} / {_where(case,Finding(key,index,HARD,text,'','',True),scope)}{text}")
                error.key,error.scope,error.index,error.place=key,scope,index,place
                raise error


def _where(case,found,scope='master'):
    if found.index is None:
        return ''
    try:
        value=case.table.get(found.key).value_type
    except KeyError:
        return ''
    if not value.endswith(('list','array')):
        return ''
    from .generator_overlay import tables
    from .value_names import name
    item=tables()[1].item(found.key)
    parts=item.parts or ()
    at=found.index
    if not parts or (at>=len(parts) and not item.repeat):
        return name(case,found.key,scope,at)+': '
    return (f'{at//len(parts)+1} · ' if item.repeat else '')+parts[at%len(parts)].label+': '


def audit(case,scope='master',mode='direct',gradient=None):
    """(errors, notes) of one physical scope for the run review."""
    errors,notes=[],[]
    # Another module reports the quiet ones.
    for found in _shortened(f for f in findings(case,scope,mode=mode,gradient=gradient) if not f.quiet):
        if mode=='deformation' and found.source not in (CONFIG,TEMPLATE,'option_structure.inl') and \
                found.key not in ('DEFORM_NONLINEAR_ITER','FFD_BSPLINE_ORDER','FFD_DEGREE','RCM_NUM_SEEDS',
                                  'RADIAL_BASIS_FUNCTION_PARAMETER','DV_PARAM','FFD_DEFINITION'):
            continue                              # SU2_DEF does not run the solver
        (errors if found.kind==HARD else notes).append(f'{found.key} / {_where(case,found,scope)}{found.text}' if not found.source else _line(found.key,_where(case,found,scope)+found.text,found.lines,found.source))
    return errors,notes


def _shortened(found,limit=6):
    """At most a few rows of one list, then their number."""
    counts={}
    for one in found:
        key=(one.key,one.kind,one.lines,one.source,one.modes)
        counts[key]=counts.get(key,0)+(one.cell is not None)
        if one.cell is None or counts[key]<=limit:
            yield one
    for (key,kind,lines,source,modes),count in counts.items():
        if count>limit:
            yield Finding(key,None,kind,f'{count-limit} more rows have such a problem.',lines,source,False,modes=modes)


def _unchecked(case,scope):
    """One line when the boxes of the design variables are unknown."""
    get=_Settings(case,scope)
    kinds={'DV_PARAM':get.rows('DV_KIND'),'DEFINITION_DV':[getattr(row,'kind','') for row in get.rows('DEFINITION_DV')]}
    key=next((key for key,names in kinds.items() if any(str(name).startswith('FFD_') and name!='FFD_SETTING' for name in names)),'')
    text=ffd_boxes.notice(case,scope,key=='DEFINITION_DV') if key else ''
    return [dict(severity='warning',code='ffd_boxes_unchecked',message=text,key=key,line=None,scope=scope)] if text else []


def issues(case,scope='master'):
    """Diagnostics for import and validation. Nothing is changed."""
    return _unchecked(case,scope)+[dict(severity='error' if f.kind==HARD and not f.modes else 'warning',
                 code='value_range' if f.kind==HARD else 'value_range_advised',
                 message=_where(case,f,scope)+f.message,key=f.key,line=None,scope=scope) for f in _shortened(findings(case,scope))]


def limit_text(case,key,scope='master',index=0,column=None,advised=False):
    """The allowed range of one box while it applies, for its label or help."""
    if key not in KEYS:
        return ''
    get=_Settings(case,scope)
    found=[rule.text for rule in RANGES if rule.key==key and (rule.kind==HARD or advised) and
           _part(rule,index,column) and rule.applies(get)]
    return ', '.join(dict.fromkeys(found))


def guidance(case,key,scope='master'):
    """Help lines for a setting: the active limits and the SU2 source."""
    lines=[]
    get=_Settings(case,scope)
    for rule in RANGES:
        if rule.key==key and rule.applies(get):
            lines.append(f"{'Allowed' if rule.kind==HARD else 'Usual'} {rule.text}. {rule.why} ({rule.evidence})")
    lines.extend(rule.text for rule in possible_values.BY_KEY.get(key,()) if rule.part is None)
    return ''.join('\n'+line for line in dict.fromkeys(lines))


def box_problem(case,key,scope,index,text,integer=False,column=None):
    """(error, warning) for one box while the user types. The text is never changed."""
    try:
        value=float(text)
    except ValueError:
        return '',''                              # field_errors reports the syntax
    if integer and not value.is_integer():
        return '',''
    get=_Settings(case,scope)
    error=warning=''
    for rule in RANGES:
        if rule.key!=key or not _part(rule,index,column) or not rule.applies(get) or rule.accepts(value):
            continue
        if rule.kind==HARD:
            error=error or _shown(rule,value)
        else:
            warning=warning or _shown(rule,value)
    return error or possible_values.problem(key,index,value),warning


class _Draft(_Settings):
    """The case with the numbers of one form that are not applied yet."""
    def __init__(self,case,scope,key,values):
        super().__init__(case,scope)
        self.key,self.values=key,values

    def __call__(self,key):
        return self.values if key==self.key else super().__call__(key)


def _group_problem(case,key,scope,texts):
    """(kind, text, index) of a relation inside the boxes of one complete form, or None."""
    rules=[rule for rule in RELATIONS if rule.key==key and rule.single]
    try:
        get=_Draft(case,scope,key,tuple(float(text) for text in texts)) if rules else None
    except ValueError:
        return None
    for rule in rules:
        found=rule.test(get)
        found=found[0] if isinstance(found,list) and found else found
        if found:
            text,index=found if isinstance(found,tuple) else (found,0)
            return rule.kind,text,index
    return None


def mark_boxes(fields,case,key,scope,integer=False):
    """Add the limits to boxes ``field_errors.mark`` has just checked. Returns the first error."""
    first=''
    group=_group_problem(case,key,scope,[field.text() for field in fields])
    for index,field in enumerate(fields):
        if field.property('su2_error') or not field.text().strip():
            continue
        error,warning=box_problem(case,key,scope,index,field.text().strip(),integer)
        if group and group[2]==index:
            error=error or (group[1] if group[0]==HARD else '')
            warning=warning or (group[1] if group[0]==ADVISED else '')
        if error or warning:
            state(field,error,warning)
        first=first or error
    return first


# Limits reported by other modules: key -> (range, condition, module).
ELSEWHERE={
    **{key:('existing box, index 0 to the degree in the mesh','FFD kinds','config_rules_files') for key in ('DV_PARAM','DEFINITION_DV')},
    **{'FFD_FIX_'+axis:('0 to degree','FFD_CONTINUITY= USER_INPUT','config_rules_files') for axis in 'IJK'},
    'FFD_BSPLINE_ORDER':('whole numbers of 1 or more','FFD_BLENDING= BSPLINE_UNIFORM','design_driver'),
    **{key:('-1 to 1','MUSCL reconstruction active','reconstruction') for key in (
        'MUSCL_KAPPA_FLOW','MUSCL_KAPPA_TURB','MUSCL_KAPPA_HEAT','MUSCL_KAPPA_ADJFLOW','MUSCL_KAPPA_SPECIES')},
    'RAMP_MUSCL_POWER':('> 0','RAMP_MUSCL= YES','startup_aids'),
    'RAMP_MUSCL_COEFF':('frequency and length > 0','RAMP_MUSCL= YES','startup_aids'),
    'ABSORPTION_COEFF':('≥ 0','RADIATION_MODEL= P1','radiation'),
    'AEROELASTIC_ITER':('≥ 1','aeroelastic motion','motion_inputs'),
    'CG_LOCATION':('not 0','aeroelastic motion','motion_inputs'),
    'RADIUS_GYRATION_SQUARED':('> CG_LOCATION squared','aeroelastic motion','motion_inputs'),
    'GUST_WAVELENGTH':('> 0','WIND_GUST= YES','config_rules'),
    'LINEAR_SOLVER_RESTART_FREQUENCY':('1 to 1000, 1 to 200 with FGCRODR','restarted solvers','linear_settings'),
    'LINEAR_SOLVER_ILU_GPU_SWEEPS':('≥ 1','ENABLE_CUDA= YES','config_rules'),
    'ALIGNED_BYTES_MATMUL':('multiple of 64','','config_rules'),
    'MU_POLYCOEFFS':('positive viscosity, sum not 0','POLYNOMIAL_VISCOSITY','transport_review'),
    'KT_POLYCOEFFS':('positive conductivity, sum not 0','POLYNOMIAL_CONDUCTIVITY','transport_review'),
    'MACH_NUMBER':('> 1','EQUIV_AREA= YES','equivalent_inputs'),
    'EA_INT_LIMIT':('start ≤ end, radius not 0','EQUIV_AREA= YES','equivalent_inputs'),
    'OPT_RELAX_FACTOR':('not 0','shape optimization','staging'),
    'OPT_ACCURACY':('> 0 advised','SLSQP','staging'),
    'OPT_GRADIENT_FACTOR':('not 0 advised','shape optimization','design_targets'),
    'MARKER_WALL_FUNCTIONS':('distance > 0, ratio > 0, 2 to 65534 points','FEM wall models','wall_functions'),
    'SPECIES_INIT':('1 to 20 values','SPECIES_TRANSPORT','species'),
    'MARKER_INLET_SPECIES':('as many values as SPECIES_INIT','SPECIES_TRANSPORT','species'),
    'PLUNGE_NATURAL_FREQUENCY':('not 0','aeroelastic motion','motion_inputs'),
    'PITCH_NATURAL_FREQUENCY':('not 0','aeroelastic motion','motion_inputs'),
    'OPT_BOUND_LOWER':('≤ OPT_BOUND_UPPER','shape optimization','staging'),
    'OPT_BOUND_UPPER':('≥ OPT_BOUND_LOWER','shape optimization','staging'),
    **{key:('one value per species','FLUID_MIXTURE','mixture_properties') for key in (
        'MOLECULAR_WEIGHT','SPECIFIC_HEAT_CP','MU_CONSTANT','MU_REF','MU_T_REF','SUTHERLAND_CONSTANT',
        'THERMAL_CONDUCTIVITY_CONSTANT','PRANDTL_LAM','PRANDTL_TURB')},
    'SPECIES_CLIPPING_MIN':('≤ SPECIES_CLIPPING_MAX','SPECIES_CLIPPING= YES','species'),
    'SPECIES_CLIPPING_MAX':('≥ SPECIES_CLIPPING_MIN','SPECIES_CLIPPING= YES','species'),
    'INC_DENSITY_INIT':('> 0','density used as input','operating'),
    'THERMODYNAMIC_PRESSURE':('> 0','pressure used as input','operating'),
    'FREESTREAM_PRESSURE':('> 0','pressure used as input','operating'),
    'GAS_COMPOSITION':('0 to 1, sum 1','NEMO','chemistry_inputs'),
    'INLET_GAS_COMPOSITION':('0 to 1','NEMO','chemistry_inputs'),
    'SUPERCATALYTIC_WALL_COMPOSITION':('0 to 1','NEMO','chemistry_inputs'),
    'MESH_BOX_SIZE':('≥ 1','','numeric_fields'),
    'CONV_CAUCHY_ELEMS':('1 to 1000','','config_rules'),
    'CONV_WINDOW_CAUCHY_ELEMS':('1 to 1000','','config_rules'),
    'SBS_INTENSITY_COEFF':('≥ 0','stochastic backscatter','config_rules'),
    'SBS_LENGTHSCALE_COEFF':('≥ 0','stochastic backscatter','config_rules'),
    'TIME_ITER':('> RESTART_ITER','restart in time','config_rules'),
    'WINDOW_START_ITER':('≥ RESTART_ITER','restart in time','config_rules'),
    'UNST_ADJOINT_ITER':('≥ TIME_ITER','discrete adjoint in time','config_rules'),
    'UNST_CFL_NUMBER':('0 with local time stepping','','config_rules'),
    'OMEGA_HB':('TIME_INSTANCES values','TIME_MARCHING= HARMONIC_BALANCE','config_rules'),
    'TOPOL_OPTIM_KERNEL_PARAM':('one per kernel','','config_rules'),
    'TOPOL_OPTIM_FILTER_RADIUS':('one per kernel','','config_rules'),
    'FLAME_INIT_IGNITION':('> INC_TEMPERATURE_INIT','','config_rules'),
    'SPARK_REACTION_RATES':('one per species','','config_rules'),
}
