"""Numbers that can never be right, whatever solver or model is chosen: a temperature below 0 K, a length of 0, a share of 2.

value_ranges.py holds the limits of the SU2 code and refuses only what stops a run. This table refuses what has no meaning, at the
box and wherever a value is stored. An opened file keeps such a value and gets a note. Every number of SU2 8.6.0 has a row here,
a limit in value_ranges.py or a place in ``ANY``. tests/test_value_ranges.py asks for it.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Possible:
    key: str
    low: float = None
    high: float = None
    above: bool = False                 # low itself is not possible
    special: tuple = ()                 # (value, what SU2 makes of it)
    part: tuple = None                  # places in a list, None for all

    def accepts(self, value):
        return any(value == number for number, _ in self.special) or (
            self.low is None or (value > self.low if self.above else value >= self.low)) and (self.high is None or value <= self.high)

    @property
    def text(self):
        """The allowed values as a sentence for the line at the box."""
        words = ''
        if self.low is not None and self.high is not None:
            words = f'a value above {self.low:g} up to {self.high:g}' if self.above else f'a value from {self.low:g} to {self.high:g}'
        elif self.low is not None:
            words = f'a value above {self.low:g}' if self.above else f'{self.low:g} or more'
        elif self.high is not None:
            words = f'{self.high:g} or less'
        return f'Use {words}'+''.join(f', or {number:g} {means}' for number, means in self.special)+'.'


def _rows(names, *limits, **more):
    return tuple(Possible(name, *limits, **more) for name in names.split())


ABOVE = (0, None, True)
LIMITS = (
    # Temperatures in K, pressures, densities and lengths.
    *_rows('''FREESTREAM_TEMPERATURE FREESTREAM_TEMPERATURE_VE INC_TEMPERATURE_INIT INC_TEMPERATURE_REF CRITICAL_TEMPERATURE
        CANTERA_SPARK_TEMPERATURE MU_T_REF MATERIAL_REFERENCE_TEMPERATURE FREESTREAM_PRESSURE THERMODYNAMIC_PRESSURE
        CRITICAL_PRESSURE CRITICAL_DENSITY INC_DENSITY_INIT INC_DENSITY_REF INC_VELOCITY_REF REYNOLDS_LENGTH REF_LENGTH HIGHLITE_AREA
        MESH_BOX_LENGTH''', *ABOVE),
    *_rows('INLET_TEMPERATURE_VE CANTERA_DC_MIN_TEMP TEMPERATURE_LIMITS SUTHERLAND_CONSTANT MATERIAL_DENSITY', 0),
    *_rows('FREESTREAM_DENSITY FREESTREAM_VISCOSITY REF_VELOCITY', *ABOVE, special=((-1, 'if the solver calculates it'),)),
    *_rows('REF_AREA SEMI_SPAN HROUGHNESS DEFORM_STIFF_LAYER_SIZE TOPOL_OPTIM_FILTER_RADIUS GUST_WAVELENGTH', 0),
    # Materials.
    *_rows('GAMMA_VALUE', 1, None, True),
    *_rows('''GAS_CONSTANT MOLECULAR_WEIGHT SPECIFIC_HEAT_CP PRANDTL_LAM PRANDTL_TURB BULK_MODULUS ELASTICITY_MODULUS
        DEFORM_ELASTICITY_MODULUS SCHMIDT_NUMBER_LAMINAR SCHMIDT_NUMBER_TURBULENT CONSTANT_LEWIS_NUMBER KNOWLES_N
        AIRFOIL_MASS_RATIO REF_VISCOSITY''', *ABOVE),
    *_rows('MU_CONSTANT MU_REF THERMAL_CONDUCTIVITY_CONSTANT DIFFUSIVITY_CONSTANT ABSORPTION_COEFF SCATTERING_COEFF', 0),
    *_rows('POISSON_RATIO DEFORM_POISSONS_RATIO', -1, .5, True),
    *_rows('CATALYTIC_EFFICIENCY FREESTREAM_INTERMITTENCY GAS_COMPOSITION INLET_GAS_COMPOSITION SUPERCATALYTIC_WALL_COMPOSITION '
           'TOPOL_OPTIM_SIMP_MINSTIFF', 0, 1),
    *_rows('FAN_POLY_EFF', 0, 1, True),
    # Flow state and turbulence.
    *_rows('''MACH_NUMBER MACH_MOTION REYNOLDS_NUMBER FREESTREAM_TURBULENCEINTENSITY FREESTREAM_TURB2LAMVISCRATIO FREESTREAM_NU_FACTOR
        ENGINE_NU_FACTOR LOWER_LIMIT_K_FACTOR LOWER_LIMIT_OMEGA_FACTOR DES_CONST SBS_INTENSITY_COEFF SBS_LENGTHSCALE_COEFF
        SBS_TIMESCALE_COEFF SBS_FD_LOWER_THRESHOLD SBS_RELAXATION_FACTOR CONFINEMENT_PARAM STREAMWISE_PERIODIC_MASSFLOW
        FLUTTER_SPEED_INDEX RADIUS_GYRATION_SQUARED WALLMODEL_MINYPLUS WALLMODEL_RELFAC GUST_PERIODS FLAME_INIT_IGNITION''', 0),
    *_rows('WALLMODEL_KAPPA', *ABOVE),
    *_rows('FLAME_INIT', *ABOVE, part=(6, 7)),
    *_rows('SPARK_INIT', 0, part=(3,)),
    # Time.
    *_rows('TIME_STEP MAX_TIME UNST_CFL_NUMBER RAMP_TIME', 0),
    *_rows('MAX_DELTA_TIME', *ABOVE),
    *_rows('HB_PERIOD', *ABOVE, special=((-1, 'if it is not used'),)),
    # Methods.
    *_rows('CFL_NUMBER', *ABOVE),
    *_rows('''CFL_NUMBER_RAD CFL_REDUCTION_ADJFLOW CFL_REDUCTION_ADJTURB CFL_REDUCTION_SPECIES CFL_REDUCTION_TURB CFL_ADAPT_PARAM
        MG_CFL_SCALING VENKAT_LIMITER_COEFF ADJ_SHARP_LIMITER_COEFF REF_SHARP_EDGES JST_SENSOR_COEFF ADJ_JST_SENSOR_COEFF
        LAX_SENSOR_COEFF ADJ_LAX_SENSOR_COEFF ROE_KAPPA ENTROPY_FIX_COEFF MSW_ALPHA MIN_ROE_TURKEL_PREC MAX_ROE_TURKEL_PREC
        BETA_FACTOR CENTRAL_JACOBIAN_FIX_FACTOR CENTRAL_INC_JACOBIAN_FIX_FACTOR MAX_UPDATE_FLOW MAX_UPDATE_SA MAX_UPDATE_SST
        LIMIT_ADJFLOW MG_DAMP_RESTRICTION MG_DAMP_PROLONGATION MG_SMOOTH_COEFF MG_SMOOTH_RES_THRESHOLD MG_SMOOTH_STAGNATION_TOL
        MG_STARTUP_STAGNATION RAMP_MUSCL_POWER DAMP_ENGINE_INFLOW DAMP_ENGINE_EXHAUST INC_INLET_DAMPING INC_OUTLET_DAMPING
        RELAXATION_FACTOR_ADJOINT RELAXATION_FACTOR_CHT RELAXATION_FACTOR_PRESSURE DATADRIVEN_NEWTON_RELAXATION
        LINEAR_SOLVER_SMOOTHER_RELAXATION STAT_RELAX_PARAMETER GILES_EXTRA_RELAXFACTOR MIXEDOUT_COEFF RK_ALPHA_COEFF
        QUADRATURE_FACTOR_STRAIGHT_FEM QUADRATURE_FACTOR_CURVED_FEM QUADRATURE_FACTOR_TIME_ADER_DG NEWMARK_BETA NEWMARK_GAMMA
        TIME_INT_STRUCT_COEFFS TOPOL_OPTIM_SIMP_EXPONENT TOPOL_OPTIM_PROJECTION_PARAM SMOOTHING_EPSILON1 SMOOTHING_EPSILON2
        DEFORM_COEFF DEFORM_LIMIT PARMETIS_TOLERANCE''', 0),
    *_rows('NEWTON_KRYLOV_DPARAM', 0, part=(1, 3, 4)),
    # Tolerances.
    *_rows('''LINEAR_SOLVER_ERROR DEFORM_LINEAR_SOLVER_ERROR GRAD_LINEAR_SOLVER_ERROR POISSON_LINEAR_SOLVER_ERROR CONV_CAUCHY_EPS
        CONV_WINDOW_CAUCHY_EPS FFD_TOLERANCE INLET_MATCHING_TOLERANCE RADIAL_BASIS_FUNCTION_PRUNE_TOLERANCE RBF_GREEDY_TOLERANCE
        AVERAGE_MACH_LIMIT''', 0),
    # Counts. SU2 has room for 10 multigrid levels (CMultiGridIntegration.hpp 322).
    *_rows('MGLEVEL', 0, 10),
    *_rows('OUTPUT_PRECISION NUM_SPANWISE_SECTIONS PASTIX_FACTORIZATION_FREQUENCY CONV_CAUCHY_ELEMS CONV_WINDOW_CAUCHY_ELEMS '
           'MESH_BOX_SIZE', 1),
    *_rows('''INNER_ITER OUTER_ITER ITER TIME_ITER RESTART_ITER LINEAR_SOLVER_ITER DEFORM_LINEAR_SOLVER_ITER GRAD_LINEAR_SOLVER_ITER
        POISSON_LINEAR_SOLVER_ITER HISTORY_WRT_FREQ_INNER HISTORY_WRT_FREQ_OUTER HISTORY_WRT_FREQ_TIME SCREEN_WRT_FREQ_OUTER
        SCREEN_WRT_FREQ_TIME CONV_STARTITER CONV_WINDOW_STARTITER LIMITER_ITER WINDOW_START_ITER UNST_ADJOINT_ITER
        LINEAR_SOLVER_ILU_FILL_IN LINEAR_SOLVER_PREC_THREADS LINEAR_SOLVER_RESTART_DEFLATION EXT_ITER_OFFSET ITER_AVERAGE_OBJ
        EDGE_COLORING_GROUP_SIZE FFD_ITERATIONS FFD_INTPREV_ITER FFD_INTPREV_DEPTH CONVEXITY_CHECK_ITER CONVEXITY_CHECK_DEPTH
        ITER_DCL_DALPHA MAX_BASIS_DIM MESH_BOX_POLY_SOL_FEM MG_MIN_MESHSIZE MG_STARTUP_ITER MG_STARTUP_STAGNATION_ITER MG_PRE_SMOOTH
        MG_POST_SMOOTH MG_CORRECTION_SMOOTH PARMETIS_EDGE_WEIGHT PARMETIS_POINT_WEIGHT PASTIX_FILL_LEVEL PASTIX_VERBOSITY_LEVEL
        PISO_CORRECTIONS QUASI_NEWTON_NUM_SAMPLES RAMP_FSI_ITER REFERENCE_NODE SBS_MAX_ITER_SMOOTH TOPOL_OPTIM_SEARCH_LIMIT
        UPDATE_BCTHRUST UPDATE_IH NEWTON_KRYLOV_IPARAM''', 0),
)
BY_KEY = {}
for _rule in LIMITS:
    BY_KEY.setdefault(_rule.key, []).append(_rule)

# Numbers with a sign or a meaning that the user alone knows: angles, positions, forces, speeds, weights and polynomials.
ANY = frozenset('''ACENTRIC_FACTOR ACTDISK_SECONDARY_FLOW AITKEN_DYN_MAX_INITIAL AITKEN_DYN_MIN_INITIAL AOA BEM_PROP_BLADE_ANGLE
    BODY_FORCE_VECTOR BUFFET_K BUFFET_LAMBDA CONV_RESIDUAL_MINVAL CP_POLYCOEFFS DCD_DCL_VALUE DCL_DALPHA DCMX_DCL_VALUE DCMY_DCL_VALUE
    DCMZ_DCL_VALUE DISTORTION_RACK DNETTHRUST_DBCTHRUST DRAG_IN_SONICBOOM EA_SCALE_FACTOR ELECTRIC_FIELD_CONST ELECTRIC_FIELD_DIR
    ELECTRIC_FIELD_MOD EXTRA_HEAT_ZONE_OUTPUT FFD_AXIS FIX_AZIMUTHAL_LINE FREESTREAM_VELOCITY GEO_BOUNDS GEO_LOCATION_STATIONS
    GEO_NACELLE_LOCATION GEO_WATERLINE_LOCATION GUST_AMPL GUST_BEGIN_LOC GUST_BEGIN_TIME HEAT_SOURCE_CENTER HEAT_SOURCE_ROTATION_Z
    HEAT_SOURCE_VAL HOLD_GRID_FIXED_COORD MESH_BOX_OFFSET INCREMENTAL_CRITERIA INC_VELOCITY_INIT INITIAL_BCTHRUST KNOWLES_B LES_FILTER_WIDTH
    MATERIAL_THERMAL_EXPANSION_COEFF MG_STARTUP_CONVERGENCE MOTION_ORIGIN OBJECTIVE_WEIGHT OMEGA_HB OPT_LINE_SEARCH_BOUND
    PITCHING_AMPL PITCHING_OMEGA PITCHING_PHASE PLUNGING_AMPL PLUNGING_OMEGA REFERENCE_GEOMETRY_PENALTY REFERENCE_NODE_DISPLACEMENT
    REFERENCE_NODE_PENALTY REF_ORIGIN_MOMENT_Y REF_ORIGIN_MOMENT_Z ROTATION_RATE SBS_BOX_BOUNDS SIDESLIP_ANGLE SINE_LOAD_COEFF
    SPARK_REACTION_RATES STREAMWISE_PERIODIC_OUTLET_HEAT STREAMWISE_PERIODIC_PRESSURE_DROP STRESS_PENALTY_PARAM SUBSONIC_ENGINE_CYL
    SUBSONIC_ENGINE_VALUES TARGET_CL THERMAL_EXPANSION_COEFF THETA_INTERIOR_PENALTY_DG_FEM TOPOL_OPTIM_KERNEL_PARAM TOTAL_DV_PENALTY
    TRANSLATION_RATE TURB_FIXED_VALUES_DOMAIN VISUALIZE_CV WALLMODEL_B SPECIES_CLIPPING_MIN SPECIES_CLIPPING_MAX'''.split())

TEMPERATURE, SHARE, AMOUNT = ABOVE, (0, 1), (0,)


def _record_places(get, key, kind, count):
    """(place, name, limits) of the values of one marker that have a limit of their own."""
    incompressible = str(get('SOLVER')).startswith('INC_')
    if key in ('MARKER_ISOTHERMAL', 'MARKER_SMOLUCHOWSKI_MAXWELL'):
        return (0, 'Temperature', TEMPERATURE),
    if key == 'MARKER_INLET':
        if get('INLET_TYPE') == 'MASS_FLOW' and not incompressible:
            return (0, 'Density', TEMPERATURE),
        if incompressible:              # 0 stands for no temperature. SU2 reads it only with heat or a gas of variable density
            used = get.yes('INC_ENERGY_EQUATION') or str(get('FLUID_MODEL')).startswith('INC_IDEAL_GAS')
            return (0, 'Temperature', TEMPERATURE if used else AMOUNT),
        return (0, 'Total temperature', TEMPERATURE),
    if key == 'MARKER_SUPERSONIC_INLET':
        return (0, 'Temperature', TEMPERATURE), (1, 'Pressure', TEMPERATURE)
    if key == 'MARKER_HEATTRANSFER':
        return (0, 'Heat transfer coefficient', AMOUNT), (1, 'Reservoir temperature', TEMPERATURE)
    if key == 'MARKER_ENGINE_EXHAUST':
        return (0, 'Total temperature', TEMPERATURE), (1, 'Total pressure', TEMPERATURE)
    if key == 'WALL_ROUGHNESS':
        return (0, 'Height', AMOUNT),
    if key == 'MARKER_EMISSIVITY':
        return (0, 'Emissivity', SHARE),
    if key == 'MARKER_INLET_TURBULENT':
        return tuple((place, 'Value '+str(place+1), AMOUNT) for place in range(count))
    if key == 'MARKER_INLET_SPECIES' and get('KIND_SCALAR_MODEL') == 'SPECIES_TRANSPORT':
        return tuple((place, 'Mass fraction '+str(place+1), AMOUNT) for place in range(count))
    return ()


RECORDS = ('MARKER_ISOTHERMAL', 'MARKER_INLET', 'MARKER_SUPERSONIC_INLET', 'MARKER_HEATTRANSFER', 'MARKER_SMOLUCHOWSKI_MAXWELL',
           'MARKER_ENGINE_EXHAUST', 'WALL_ROUGHNESS', 'MARKER_EMISSIVITY', 'MARKER_INLET_TURBULENT', 'MARKER_INLET_SPECIES')
KEYS = frozenset(BY_KEY) | frozenset(RECORDS)


def problem(key, place, value):
    """Why this number of a setting can never be right, or ''."""
    for rule in BY_KEY.get(key, ()):
        if (rule.part is None or place in rule.part) and not rule.accepts(value):
            return f'{value:g} is not possible here. {rule.text}'
    return ''


def record_problem(get, key, kind, values):
    """(text, place) of the first value of one marker that can never be right, or None."""
    for place, name, limits in _record_places(get, key, kind, len(values)):
        if place < len(values) and not (rule := Possible(key, *limits)).accepts(values[place]):
            return f'{name} {values[place]:g} is not possible. {rule.text}', place
    return None

