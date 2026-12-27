"""Which SU2 8.6.0 keys each setup page shows directly, by task. The other keys are in More settings
and in the windows of the page. No Qt."""

PAGES={
 'run_conditions':(
  ('Time Control',('ITER','TIME_DISCRE_FEA','TIME_STEP','MAX_DELTA_TIME','UNST_CFL_NUMBER','INNER_ITER','OUTER_ITER','TIME_INSTANCES','HB_PERIOD',
                   'OMEGA_HB','HB_PRECONDITION')),
  ('Start and Stop',('TIME_ITER','MAX_TIME')),
  ('Data Writing',('OUTPUT_WRT_FREQ','OUTPUT_FILES','VOLUME_OUTPUT','MARKER_PLOTTING','WRT_RESTART_OVERWRITE',
                   'WRT_VOLUME_OVERWRITE','WRT_SURFACE_OVERWRITE')),
  ('Data Format',('TABULAR_FORMAT','OUTPUT_PRECISION','VOLUME_OUTPUT_PRECISION'))),
 'reference_values':(
  ('Geometry',('REF_LENGTH','REF_AREA','SEMI_SPAN','REF_ORIGIN_MOMENT_X','REF_ORIGIN_MOMENT_Y','REF_ORIGIN_MOMENT_Z')),
  ('Free Stream',('MACH_NUMBER','AOA','SIDESLIP_ANGLE','FREESTREAM_PRESSURE','FREESTREAM_DENSITY','FREESTREAM_TEMPERATURE',
           'FREESTREAM_VELOCITY')),
  ('Non-Dimensionalization',('REF_DIMENSIONALIZATION','INC_NONDIM','INC_DENSITY_REF','INC_VELOCITY_REF',
           'INC_TEMPERATURE_REF'))),
 'numerical_conditions':(
  ('Pressure-Velocity Coupling',('KIND_PB_ITER','PISO_CORRECTIONS')),
  ('Discretization Schemes',('TIME_DISCRE_FLOW','NUM_METHOD_GRAD','CONV_NUM_METHOD_FLOW','MUSCL_FLOW','SLOPE_LIMITER_FLOW',
    'TIME_DISCRE_FEM_FLOW','NUM_METHOD_FEM_FLOW','RIEMANN_SOLVER_FEM','CONV_NUM_METHOD_TURB','MUSCL_TURB',
    'SLOPE_LIMITER_TURB','CONV_NUM_METHOD_SPECIES','MUSCL_SPECIES','SLOPE_LIMITER_SPECIES',
    'CONV_NUM_METHOD_HEAT','MUSCL_HEAT','SLOPE_LIMITER_HEAT')),
  ('Under-Relaxation and CFL',('CFL_NUMBER','CFL_ADAPT','CFL_ADAPT_PARAM','CFL_REDUCTION_TURB','CFL_REDUCTION_SPECIES',
    'RELAXATION_FACTOR_PRESSURE','USE_AUTOMATIC_RELAXATION_FACTORS','MAX_UPDATE_FLOW','MAX_UPDATE_SA','MAX_UPDATE_SST')),
  ('Limits',('TEMPERATURE_LIMITS',)),
  ('Improve Stability',('VENKAT_LIMITER_COEFF','ENTROPY_FIX_COEFF','JST_SENSOR_COEFF','LAX_SENSOR_COEFF')),
  ('Convergence Criteria',('CONV_FIELD','CONV_RESIDUAL_MINVAL','CONV_STARTITER','CONV_CAUCHY_ELEMS','CONV_CAUCHY_EPS'))),
 'initialization':(
  ('Starting Point',('RESTART_SOL','SOLUTION_FILENAME','READ_BINARY_RESTART','RESTART_ITER')),     # see start_from
  ('Initialization Method',('INIT_OPTION_INC','FLAME_INIT_METHOD')),
  ('Initial Values',('INC_VELOCITY_INIT','INC_TEMPERATURE_INIT','INC_DENSITY_INIT','SPECIES_INIT','FREESTREAM_NU_FACTOR','FREESTREAM_TURBULENCEINTENSITY',
                     'FREESTREAM_TURB2LAMVISCRATIO','FREESTREAM_INTERMITTENCY','P1_INITIALIZATION')),
  ('Section Values',('FLAME_INIT','SPARK_INIT','SPARK_REACTION_RATES'))),
 'zone_conditions':(
  ('Source Terms',('HEAT_SOURCE','HEAT_SOURCE_VAL','HEAT_SOURCE_CENTER','HEAT_SOURCE_AXES','HEAT_SOURCE_ROTATION_Z',
                   'PYTHON_CUSTOM_SOURCE','VORTICITY_CONFINEMENT','CONFINEMENT_PARAM')),
  ('Periodic Flow',('KIND_STREAMWISE_PERIODIC','STREAMWISE_PERIODIC_PRESSURE_DROP','STREAMWISE_PERIODIC_MASSFLOW',
                    'STREAMWISE_PERIODIC_TEMPERATURE','STREAMWISE_PERIODIC_OUTLET_HEAT'))),
 'dynamic_mesh':(
  ('Motion Type',('GRID_MOVEMENT','MACH_MOTION','DEFORM_MESH')),
  ('Zone Motion',('MOTION_ORIGIN','ROTATION_RATE','TRANSLATION_RATE','PITCHING_OMEGA','PITCHING_AMPL','PITCHING_PHASE',
                  'PLUNGING_OMEGA','PLUNGING_AMPL')),
  ('Frame Velocity Ramp',('RAMP_MOTION_FRAME','RAMP_MOTION_FRAME_COEFF')),
  ('Moving Boundaries',('MARKER_MOVING','SURFACE_MOVEMENT','SURFACE_MOTION_ORIGIN','MOVE_MOTION_ORIGIN',
                        'SURFACE_TRANSLATION_RATE','SURFACE_ROTATION_RATE','SURFACE_PITCHING_OMEGA',
                        'SURFACE_PITCHING_AMPL','SURFACE_PITCHING_PHASE','SURFACE_PLUNGING_OMEGA','SURFACE_PLUNGING_AMPL',
                        'MARKER_DEFORM_MESH','MARKER_DEFORM_MESH_SYM_PLANE')),
  ('Mesh Deformation',('DEFORM_STIFFNESS_TYPE','DEFORM_NONLINEAR_ITER','DEFORM_LINEAR_SOLVER',
                       'DEFORM_LINEAR_SOLVER_ERROR','DEFORM_LINEAR_SOLVER_ITER')),
  ('External Surface Positions',('DV_FILENAME',)),
  ('Aeroelastic Section',('FLUTTER_SPEED_INDEX','PLUNGE_NATURAL_FREQUENCY','PITCH_NATURAL_FREQUENCY','AIRFOIL_MASS_RATIO',
                          'CG_LOCATION','RADIUS_GYRATION_SQUARED','AEROELASTIC_ITER')),
  ('Wind Gust',('WIND_GUST','GUST_TYPE','GUST_DIR','GUST_WAVELENGTH','GUST_PERIODS','GUST_AMPL','GUST_BEGIN_TIME',
                'GUST_BEGIN_LOC'))),
 'multi_region_coupling':(
  ('Zones',('MULTIZONE','CONFIG_LIST','MULTIZONE_SOLVER','MULTIZONE_MESH')),
  ('Interfaces',('MARKER_ZONE_INTERFACE','MARKER_CHT_INTERFACE','MARKER_FLUID_INTERFACE','KIND_INTERPOLATION',
                 'CONSERVATIVE_INTERPOLATION')),
  ('Coupling Control',('CHT_COUPLING_METHOD','RELAXATION_FACTOR_CHT','CHT_INTERFACE_CONTACT_RESISTANCE',
                       'BGS_RELAXATION','STAT_RELAX_PARAMETER'))),
 'monitors':(
  # The monitors fill the lists. The lists and the table of boundary_uses are in More settings.
  ('Write Interval of All Monitors',('HISTORY_WRT_FREQ_INNER','HISTORY_WRT_FREQ_OUTER','HISTORY_WRT_FREQ_TIME',
                                     'SCREEN_WRT_FREQ_INNER','SCREEN_WRT_FREQ_OUTER','SCREEN_WRT_FREQ_TIME')),),
 'function_objects':(
  ('User-Defined Outputs',('CUSTOM_OUTPUTS',)),),
 'expressions':(
  ('Custom Objective',('CUSTOM_OBJFUNC',)),),
}

# A setting has one page. The pages that showed it too have a line with its value and a link: (group, page, keys).
PAGE_TITLES={'initialization':'Initialization','run_conditions':'Run Conditions','reference_values':'Reference Values','monitors':'Monitors',
             'dynamic_mesh':'Dynamic Mesh','function_objects':'Custom Outputs'}
LINKS={
 'run_conditions':(('Starting Point','initialization',('RESTART_SOL','RESTART_ITER')),),
 'initialization':(('Initial Values','reference_values',('MACH_NUMBER','FREESTREAM_PRESSURE','FREESTREAM_TEMPERATURE')),),
 'zone_conditions':(('Rotating Frame of the Whole Zone','dynamic_mesh',
                     ('GRID_MOVEMENT','MOTION_ORIGIN','ROTATION_RATE','TRANSLATION_RATE')),),
 'function_objects':(('Write to','monitors',('HISTORY_OUTPUT','SCREEN_OUTPUT','HISTORY_WRT_FREQ_INNER','HISTORY_WRT_FREQ_TIME')),
                     ('Write to','run_conditions',('VOLUME_OUTPUT',))),
 'expressions':(('User-Defined Outputs','function_objects',('CUSTOM_OUTPUTS',)),),
}

# Groups that are open in the column. The others of these pages are folded.
FOLDED={'numerical_conditions':('Pressure-Velocity Coupling','Discretization Schemes','Under-Relaxation and CFL','Limits',
                                'Convergence Criteria'),
        'dynamic_mesh':('Motion Type','Zone Motion','Moving Boundaries','Mesh Deformation'),
        'monitors':()}

# window: (page, title, groups). Each key of the two pages that is not in the column is in exactly one window.
WINDOWS={
 'linear_solvers':('numerical_conditions','Linear Solvers',(
  ('Main System',('LINEAR_SOLVER','LINEAR_SOLVER_ERROR','LINEAR_SOLVER_ITER','LINEAR_SOLVER_RESTART_FREQUENCY',
                  'LINEAR_SOLVER_RESTART_DEFLATION','LINEAR_SOLVER_SMOOTHER_RELAXATION','LINEAR_SOLVER_INNER')),
  ('Preconditioner',('LINEAR_SOLVER_PREC','LINEAR_SOLVER_ILU_FILL_IN','LINEAR_SOLVER_ILU_LEVEL_SCHEDULING',
                     'LINEAR_SOLVER_PREC_THREADS')),
  ('Pressure Correction System',('POISSON_LINEAR_SOLVER','POISSON_LINEAR_SOLVER_PREC','POISSON_LINEAR_SOLVER_ERROR',
                                 'POISSON_LINEAR_SOLVER_ITER')),
  ('PaStiX',('PASTIX_FACTORIZATION_FREQUENCY','PASTIX_FILL_LEVEL','PASTIX_VERBOSITY_LEVEL')))),
 'scheme_overrides':('numerical_conditions','Scheme Overrides',(
  ('Convective Scheme',('CONV_NUM_METHOD_FLOW','TIME_DISCRE_FLOW','ENTROPY_FIX_COEFF','JST_SENSOR_COEFF','LAX_SENSOR_COEFF',
    'CENTRAL_JACOBIAN_FIX_FACTOR','CENTRAL_INC_JACOBIAN_FIX_FACTOR','ROE_KAPPA','MIN_ROE_TURKEL_PREC','MAX_ROE_TURKEL_PREC',
    'USE_ACCURATE_FLUX_JACOBIANS','MSW_ALPHA','USE_VECTORIZATION')),
  ('Low Dissipation and Low Mach',('ROE_LOW_DISSIPATION','LOW_MACH_PREC','LOW_MACH_CORR')),
  ('Reconstruction, Gradients and Limiters',('MUSCL_FLOW','MUSCL_KAPPA_FLOW','SLOPE_LIMITER_FLOW','VENKAT_LIMITER_COEFF',
    'LIMITER_ITER','NUM_METHOD_GRAD','NUM_METHOD_GRAD_RECON')),
  ('Turbulence',('CONV_NUM_METHOD_TURB','MUSCL_TURB','MUSCL_KAPPA_TURB','SLOPE_LIMITER_TURB','TIME_DISCRE_TURB',
                 'USE_ACCURATE_TURB_JACOBIANS')),
  ('Species',('CONV_NUM_METHOD_SPECIES','MUSCL_SPECIES','MUSCL_KAPPA_SPECIES','SLOPE_LIMITER_SPECIES','TIME_DISCRE_SPECIES')),
  ('Heat',('CONV_NUM_METHOD_HEAT','MUSCL_HEAT','MUSCL_KAPPA_HEAT','SLOPE_LIMITER_HEAT','TIME_DISCRE_HEAT')),
  ('Discontinuous Galerkin',('NUM_METHOD_FEM_FLOW','RIEMANN_SOLVER_FEM','TIME_DISCRE_FEM_FLOW','THETA_INTERIOR_PENALTY_DG_FEM',
    'KIND_FEM_DG_SHOCK','USE_LUMPED_MASSMATRIX_DGFEM','COMPUTE_ENTROPY_FLUID_MODEL')))),
 'relaxation_overrides':('numerical_conditions','Relaxation Overrides',(
  ('CFL Number and Time Step',('CFL_NUMBER','CFL_ADAPT','CFL_ADAPT_PARAM','CFL_REDUCTION_TURB','CFL_REDUCTION_SPECIES',
                               'MAX_DELTA_TIME','TIMESTEP_HEAT','RK_ALPHA_COEFF')),
  ('Solution Update Limits',('MAX_UPDATE_FLOW','MAX_UPDATE_SA','MAX_UPDATE_SST','OUTLIER_MITIGATION_PARAM')),
  ('Pressure-Based Algorithm',('KIND_PB_ITER','PISO_CORRECTIONS','USE_AUTOMATIC_RELAXATION_FACTORS',
                               'RELAXATION_FACTOR_PRESSURE','TRANSIENT_TERM_REMOVAL_FACTOR')))),
 'advanced':('numerical_conditions','Advanced',(
  ('Multigrid Levels and Cycle',('MGLEVEL','MGCYCLE','MG_MIN_MESHSIZE','MG_IMPLICIT_LINES','MG_CFL_SCALING')),
  ('Multigrid Smoothing',('MG_PRE_SMOOTH','MG_POST_SMOOTH','MG_CORRECTION_SMOOTH','MG_SMOOTH_COEFF')),
  ('Multigrid Early Exit',('MG_SMOOTH_EARLY_EXIT','MG_SMOOTH_RES_THRESHOLD','MG_SMOOTH_STAGNATION_TOL','MG_SMOOTH_OUTPUT')),
  ('Multigrid Damping',('MG_DAMP_RESTRICTION','MG_DAMP_PROLONGATION')),
  ('Newton-Krylov',('NEWTON_KRYLOV','NEWTON_KRYLOV_IPARAM','NEWTON_KRYLOV_DPARAM')),
  ('Convergence of the Time Average',('WINDOW_START_ITER','WINDOW_FUNCTION','WINDOW_CAUCHY_CRIT','CONV_WINDOW_FIELD','CONV_WINDOW_STARTITER',
                                      'CONV_WINDOW_CAUCHY_ELEMS','CONV_WINDOW_CAUCHY_EPS')),
  ('Quadrature',('QUADRATURE_FACTOR_STRAIGHT_FEM','QUADRATURE_FACTOR_CURVED_FEM')),
  ('ADER-DG',('ADER_PREDICTOR','TIME_DOFS_ADER_DG','QUADRATURE_FACTOR_TIME_ADER_DG','LEVELS_TIME_ACCURATE_LTS')),
  ('Jacobian and Performance',('JACOBIAN_SPATIAL_DISCRETIZATION_ONLY','KIND_MATRIX_COLORING','ALIGNED_BYTES_MATMUL')))),
 'motion_definition':('dynamic_mesh','Motion Definition',(
  *PAGES['dynamic_mesh'][:4],
  ('Deforming Boundaries',('MARKER_DEFORM_MESH_INTERNAL',)),
  ('Mesh Deformation',('DEFORM_KIND','DEFORM_STIFFNESS_TYPE','DEFORM_ELASTICITY_MODULUS','DEFORM_POISSONS_RATIO',
    'DEFORM_STIFF_LAYER_SIZE','DEFORM_COEFF','DEFORM_NONLINEAR_ITER','DEFORM_LIMIT','DEFORM_CONSOLE_OUTPUT')),
  ('Deformation Solver',('DEFORM_LINEAR_SOLVER','DEFORM_LINEAR_SOLVER_PREC','DEFORM_LINEAR_SOLVER_ERROR',
    'DEFORM_LINEAR_SOLVER_ITER','RBF_DATA_REDUCTION','RBF_GREEDY_TOLERANCE')),
  *PAGES['dynamic_mesh'][5:])),
}


def window_of(page,key):
    """The window of a page that has a row for the key, or None."""
    return next((name for name,(owner,_,groups) in WINDOWS.items()
                 if owner==page and any(key in keys for _,keys in groups)),None)
