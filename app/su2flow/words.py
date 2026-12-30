"""General CFD words for the names that the window shows. The SU2 names stay in files, the API and the tips."""
import re

# Labels of settings whose generator label uses a word of SU2. generator_overlay reads them.
LABELS = {
    'AOA': 'Flow Angle from the X Axis',
    'SIDESLIP_ANGLE': 'Flow Angle towards Y',
    'MATH_PROBLEM': 'Analysis Type',
    'MARKER_CHT_INTERFACE': 'Coupled Wall (conjugate heat transfer)',
    'CHT_COUPLING_METHOD': 'Heat Transfer Coupling Method',
    'RELAXATION_FACTOR_CHT': 'Heat Transfer Coupling Relaxation',
    'MUSCL_FLOW': 'Second-Order Flow (MUSCL)',
    'MUSCL_TURB': 'Second-Order Turbulence (MUSCL)',
    'MUSCL_SPECIES': 'Second-Order Species (MUSCL)',
    'MUSCL_HEAT': 'Second-Order Heat (MUSCL)',
    'CONV_RESIDUAL_MINVAL': 'Residual Target (log10)',
    'CONV_CAUCHY_ELEMS': 'Iterations to Compare',
    'CONV_CAUCHY_EPS': 'Allowed Change',
    'MARKER_ANALYZE': 'Boundaries for Flow Averages',
    'RESTART_ITER': 'Continue from Time Step',
    'UNST_CFL_NUMBER': 'CFL Number That Sets the Time Step',
    'OPT_OBJECTIVE': 'Objective for the Optimization',
    'OBJECTIVE_FUNCTION': 'Objective for a Single Adjoint Run',
    'DEFINITION_DV': 'Design Variables for the Optimization',
    'DV_KIND': 'Shape Change for a Single Deformation Run',
    'SOLVER': 'Physics',
    'KIND_INCOMP_SYSTEM': 'Incompressible Solver Type',
    'WEAKLY_COUPLED_HEAT_EQUATION': 'Solve Temperature Without Effect on the Flow',
    'SPECIES_CLIPPING': 'Limit Species Values',
    'CONTROLLING_VARIABLE_NAMES': 'Flamelet Table Variables (progress, enthalpy)',
    'FLAME_ENTHALPY_BC': 'Wall Enthalpy Taken From',
    'VT_RESIDUAL_LIMITING': 'Limit Vibrational Energy Exchange',
    'FREESTREAM_TEMPERATURE_VE': 'Freestream Vibrational-Electronic Temperature',
    'INLET_TEMPERATURE_VE': 'Inlet Vibrational-Electronic Temperature',
    'PSEUDO_STATIC': 'Quasi-Static Analysis (no inertia)',
    'FILENAMES_INTERPOLATOR': 'Table or Network Files',
    'PYTHON_CUSTOM_SOURCE': 'Source Term from a Python Script',
    'MARKER_SPECIES_STRONG_BC': 'Boundaries with Fixed Species Values',
    'MARKER_EULER': 'Slip Wall (inviscid)',
    'MARKER_SMOLUCHOWSKI_MAXWELL': 'Slip Wall for Rarefied Gas (Smoluchowski-Maxwell)',
    'MARKER_NEARFIELD': 'Near-Field Pressure Surface',
    'MARKER_RIEMANN': 'Characteristic Inlet or Outlet (Riemann)',
    'MARKER_GILES': 'Non-Reflecting Inlet or Outlet (Giles)',
    'MARKER_FLUID_LOAD': 'Fluid-Structure Load Surface',
    'MARKER_CREATE_COPY': 'Boundary with Heat and Structure Conditions (copy)',
    'MARKER_ACTDISK_BEM_CG': 'Blade Element Disk Centre',
    'MARKER_ACTDISK_BEM_AXIS': 'Blade Element Disk Axis',
    'BEM_FREQ': 'Blade Element Update Interval',
    'ACTDISK_SU2_DEF': 'Actuator Disk in Mesh Deformation Runs',
    'BC_EVAL_FREQ': 'Engine and Disk Update Interval',
    'INITIAL_BCTHRUST': 'Initial Thrust',
    'UPDATE_BCTHRUST': 'Number of Thrust Updates',
    'DNETTHRUST_DBCTHRUST': 'Net Thrust Change per Disk Thrust Change',
    'MULTIZONE': 'Several Zones',
    'CONFIG_LIST': 'Zone Settings Files',
    'MULTIZONE_SOLVER': 'Order of the Zone Solutions',
    'BGS_RELAXATION': 'Coupling Relaxation Method',
    'STAT_RELAX_PARAMETER': 'Coupling Relaxation Factor',
    'INIT_OPTION': 'Freestream Given By',
    'REYNOLDS_LENGTH': 'Reynolds Number Reference Length',
    'BETA_FACTOR': 'Low-Speed Preconditioning Factor',
    'REF_DIMENSIONALIZATION': 'Scaling of the Variables',
    'INC_NONDIM': 'Scaling of the Variables',
    'FREESTREAM_NU_FACTOR': 'Freestream Turbulent Viscosity Ratio (Spalart-Allmaras)',
    'FIXED_CL_MODE': 'Hold a Target Lift Coefficient',
    'DCL_DALPHA': 'Lift Slope for the Angle Update',
    'UPDATE_AOA_ITER_LIMIT': 'Iterations between Angle of Attack Updates',
    'EVAL_DOF_DCX': 'Compute Objective Change with Lift',
    'MUSCL_KAPPA_FLOW': 'Upwind to Central Blending, Flow',
    'MUSCL_KAPPA_TURB': 'Upwind to Central Blending, Turbulence',
    'MUSCL_KAPPA_SPECIES': 'Upwind to Central Blending, Species',
    'MUSCL_KAPPA_HEAT': 'Upwind to Central Blending, Heat',
    'NUM_METHOD_FEM_FLOW': 'Discontinuous Galerkin Method',
    'TIME_DISCRE_FEM_FLOW': 'Discontinuous Galerkin Time Scheme',
    'MAX_UPDATE_FLOW': 'Largest Flow Change per Iteration',
    'MAX_UPDATE_SA': 'Largest Turbulence Change per Iteration (Spalart-Allmaras)',
    'MAX_UPDATE_SST': 'Largest Turbulence Change per Iteration (SST)',
    'CONV_FIELD': 'Quantities Checked for Convergence',
    'WINDOW_CAUCHY_CRIT': 'Stop When the Time Average Is Steady',
    'CONV_WINDOW_FIELD': 'Averaged Quantities Checked for Convergence',
    'CONV_WINDOW_STARTITER': 'First Time Step Checked',
    'CONV_WINDOW_CAUCHY_ELEMS': 'Time Steps to Compare',
    'CONV_WINDOW_CAUCHY_EPS': 'Allowed Change of the Average',
    'SCREEN_OUTPUT': 'Values Shown in the Console',
    'HISTORY_OUTPUT': 'Values in the History File',
    'VOLUME_OUTPUT': 'Fields in the Result Files',
    'MARKER_MONITORING': 'Boundaries for Force Coefficients',
    'MARKER_ANALYZE_AVERAGE': 'Averaging: by Area or by Mass Flow',
    'MARKER_PLOTTING': 'Boundaries in the Surface Files',
    'DISCARD_INFILES': 'Ignore the Angle of Attack in the Solution File',
    'SOLUTION_FILENAME': 'Result File to Start From',
    'SPECIES_INIT': 'Initial Species Values',
    'P1_INITIALIZATION': 'Initial Radiation',
    'MAX_DELTA_TIME': 'Largest Time Step of a Cell',
    'TIME_INSTANCES': 'Number of Times per Period (harmonic balance)',
    'INNER_ITER': 'Inner Iterations',
    'OUTER_ITER': 'Zone Coupling Iterations',
    'AUTO_DIFF': 'Automatic Differentiation (set by the program)',
    'DIRECT_DIFF': 'Derivative with Respect To',
    'INCONSISTENT_DISC': 'Use the Adjoint Scheme for the Derivatives',
    'HOLD_GRID_FIXED': 'Deform Only Inside a Box',
    'TOTAL_DV_PENALTY': 'Penalty on the Sum of Design Variables',
    'REORIENT_ELEMENTS': 'Repair Inverted Cells',
    'MESH_BOX_POLY_SOL_FEM': 'Polynomial Degree',
    'TURB_FIXED_VALUES': 'Hold Freestream Turbulence Upstream',
    'TURB_FIXED_VALUES_DOMAIN': 'Upstream Region Ends At',
    'ENFORCE_LES': 'Use LES Everywhere',
    'WALLMODEL_B': 'Log-Law Constant (B)',
    'UQ_PERMUTE': 'Swap Eigenvectors',
    'USER_SCALAR_NAMES': 'Additional Transported Scalars',
    'SUPERCATALYTIC_WALL': 'Fully Catalytic Wall (fixed composition)',
    'FEA_ADVANCED_MODE': 'Properties per Element (experimental)',
    'MIXEDOUT_COEFF': 'Mixed-Out Average: Iteration Settings',
    'SPATIAL_FOURIER': 'Non-Reflecting Boundary',
    'GILES_EXTRA_RELAXFACTOR': 'Relaxation near Hub and Shroud',
    'USE_PINN': 'Physics-Informed Neural Network',
    'MARKER_PYTHON_CUSTOM': 'Boundary Values from a Python Script',
    'MARKER_CUSTOM': 'User-Defined Boundary',
    'MARKER_INTERNAL': 'Interior Surface',
    'ENGINE_NU_FACTOR': 'Turbulence Variable Factor at Engine Boundaries',
    'HIGHLITE_AREA': 'Inlet Highlight Area',
    'MULTIZONE_MESH': 'One Mesh File for All Zones',
    'MULTIZONE_RESIDUAL': 'Keep the Zone Coupling Residual',
    'AITKEN_DYN_MAX_INITIAL': 'Largest First Relaxation Factor (Aitken)',
    'AITKEN_DYN_MIN_INITIAL': 'Smallest First Relaxation Factor (Aitken)',
    'ITER_DCL_DALPHA': 'Iterations to Find the Lift Slope',
    'CENTRAL_JACOBIAN_FIX_FACTOR': 'Implicit Stability Factor, Central Schemes',
    'CENTRAL_INC_JACOBIAN_FIX_FACTOR': 'Implicit Stability Factor, Central Schemes (incompressible)',
    'MIN_ROE_TURKEL_PREC': 'Smallest Low-Speed Preconditioning Value',
    'MAX_ROE_TURKEL_PREC': 'Largest Low-Speed Preconditioning Value',
    'MSW_ALPHA': 'Modified Steger-Warming Blending',
    'CONV_NUM_METHOD_FLOW': 'Convective Flux Scheme',
    'CFL_REDUCTION_TURB': 'Turbulence CFL Factor',
    'CFL_REDUCTION_SPECIES': 'Species CFL Factor',
    'OUTLIER_MITIGATION_PARAM': 'Treat Points with Extreme Temperature',
    'NEWTON_KRYLOV_IPARAM': 'Newton-Krylov Settings (whole numbers)',
    'NEWTON_KRYLOV_DPARAM': 'Newton-Krylov Settings (numbers)',
    'TRANSIENT_TERM_REMOVAL_FACTOR': 'Time Term Factor in the Pressure Equation',
    'LINEAR_SOLVER_RESTART_DEFLATION': 'Vectors Kept at a Restart',
    'CUSTOM_OUTPUTS': 'User-Defined Outputs',
    'RESTART_SOL': 'Continue from a Saved Result',
    'READ_BINARY_RESTART': 'Restart File Is Binary',
    'EXT_ITER_OFFSET': 'First Iteration Number',
    'INIT_OPTION_INC': 'Start State Given By',
    'MG_STARTUP_ITER': 'Start-Up Iterations per Mesh Level',
    'MG_STARTUP_CONVERGENCE': 'Start-Up Residual Drop per Mesh Level',
    'MG_STARTUP_STAGNATION': 'Start-Up Stagnation Ratio',
    'MG_STARTUP_STAGNATION_ITER': 'Start-Up Stagnation Iterations',
    'VOLUME_OUTPUT_PRECISION': 'Number Precision in the Result Files',
    'WRT_FORCES_BREAKDOWN': 'Write Force Report per Boundary',
    'SAVE_LIBROM': 'Save Data for a Reduced Order Model',
    'EXTRA_OUTPUT': 'Experimental Output',
    'VISUALIZE_CV': 'Show the Control Volume of Node',
    'RCM_NUM_SEEDS': 'Node Ordering Start Points',
    'OPT_CONSTRAINT': 'Constraints',
    'DV_VALUE_NEW': 'Current Design Values (written by the run)',
    'DV_VALUE_OLD': 'Previous Design Values (written by the run)',
    'PREACC': 'Save Memory in the Adjoint',
    'WRT_AD_STATISTICS': 'Print Adjoint Memory Use',
    'CHECK_TAPE_TYPE': 'Part of the Solver to Check',
    'FFD_FIX_I': 'Fixed Control Point Planes, i',
    'TOPOL_OPTIM_SIMP_EXPONENT': 'Material Penalty Exponent (SIMP)',
    'DIRICHLET_SURFACE_BOUNDARY': 'Keep the Edge of the Surface Fixed',
    'BUFFET_K': 'Buffet Sensor Sharpness',
    'BUFFET_LAMBDA': 'Buffet Sensor Offset',
    'DEFORM_COEFF': 'Stiffness Coefficient of the Mesh',
    'CONSOLE': 'Amount of Console Text',
}
# Titles of groups.
TITLES = {
    'Marker Roles': 'Boundaries with extra functions', 'Copied Marker': 'Copied Boundary', 'Wall-function markers': 'Wall functions',
    'Boundary Roles': 'Boundaries with extra functions', 'CHT Interface Coupling': 'Conjugate Heat Transfer Coupling',
    'CHT Interface': 'Coupled Wall (conjugate heat transfer)', 'FEM DG Discretization': 'Discontinuous Galerkin Scheme',
    'Fixed-CL Driver': 'Target Lift', 'Fixed-CL Mode': 'Target Lift', 'Fixed-CL Settings': 'Target Lift Settings',
    'Tape Debug': 'Adjoint Memory Check', 'RBF Data Reduction': 'Fewer Points for the Radial Basis Functions',
    'libROM Snapshots': 'Data for a Reduced Order Model',
}
# Residual names of the history file and of the output lists.
_VARIABLES = {
    'P': 'Pressure', 'U': 'X velocity', 'V': 'Y velocity', 'W': 'Z velocity', 'Rho': 'Density', 'RhoU': 'X momentum',
    'RhoV': 'Y momentum', 'RhoW': 'Z momentum', 'RhoE': 'Energy', 'T': 'Temperature', 'h': 'Enthalpy',
    'k': 'Turbulent kinetic energy', 'w': 'Specific dissipation rate', 'nu': 'Spalart-Allmaras variable',
    'MOMENTUM-X': 'X momentum', 'MOMENTUM-Y': 'Y momentum', 'MOMENTUM-Z': 'Z momentum', 'RHO_ENERGY': 'Energy',
    'VELOCITY-X': 'X velocity', 'VELOCITY-Y': 'Y velocity', 'VELOCITY-Z': 'Z velocity', 'TKE': 'Turbulent kinetic energy',
    'DISSIPATION': 'Specific dissipation rate', 'NU_TILDE': 'Spalart-Allmaras variable', 'RAD_ENERGY': 'Radiation energy',
    'E_Rad': 'Radiation energy', 'DISP_X': 'X displacement', 'DISP_Y': 'Y displacement', 'DISP_Z': 'Z displacement',
}
_KINDS = {'rms': '{}', 'bgs': '{}, zone coupling', 'max': '{}, maximum', 'avg': '{}, linear solver'}


def variable(name):
    """'MOMENTUM-X' or 'ADJ_ENTHALPY' as words."""
    if name in _VARIABLES:
        return _VARIABLES[name]
    if name.startswith('ADJ_'):
        return 'Adjoint ' + variable(name[4:])[:1].lower() + variable(name[4:])[1:]
    words = name.replace('_', ' ').replace('-', ' ')
    return words[:1] + words[1:].lower()


def residual(column):
    """'rms[P]' as the chart names it: 'Pressure'. Another column stays."""
    found = re.fullmatch(r'(rms|bgs|max|avg)\[([^\]]+)\]', column)
    if not found:
        return column
    return _KINDS[found[1]].format(_VARIABLES.get(found[2], found[2]))


ON_OFF = (
    (re.compile(r'\b([Ss]et(?: it)?) (YES|NO)\b'), lambda m: f"{m[1]} {'on' if m[2] == 'YES' else 'off'}"),
    (re.compile(r'\b((?:is|to|with|With) |[A-Z0-9]+_[A-Z0-9_]+ )(YES|NO)\b'),
     lambda m: m[1] + ('on' if m[2] == 'YES' else 'off')),
    (re.compile(r'\(YES by default\)'), lambda m: '(on by default)'),
    (re.compile(r'\(NO by default\)'), lambda m: '(off by default)'),
    (re.compile(r'\b(?:[Tt]he )?Master\b'), lambda m: 'Whole case'),
    (re.compile(r'\bmaster(?= · )'), lambda m: 'Whole case'),
    (re.compile(r'\bzone:(\d+)\b(?!/)'), lambda m: f'Zone {int(m[1]) + 1}'),
    (re.compile(r'improper (?:option )?value for type su2double: '), lambda m: 'Enter a number, not '),
    (re.compile(r'improper (?:option )?value for type unsigned (?:long|short|int|integer):? ?'), lambda m: 'Enter a whole number, 0 or more, not '),
    (re.compile(r'improper (?:option )?value for type (?:long|short|int|integer):? ?'), lambda m: 'Enter a whole number, not '),
    (re.compile(r'\bunsigned (?:long|short|int|integer) 0 to \d+'), lambda m: 'a whole number, 0 or more'),
    (re.compile(r'\bCSL-\d+(?: failed)?:? ?'), lambda m: ''),
)


def plain(text):
    """YES, NO and check codes of a message as words."""
    for pattern, word in ON_OFF:
        text = pattern.sub(word, text)
    return text


# Words of a hint. The texts of the generator stay as they are; these replace them on the way to the screen.
_HINT = [(re.compile(pattern), word) for pattern, word in (
    (r'DEFORM_KIND = RBF', 'deformation method: radial basis functions'),
    (r'LINEAR_SOLVER= SMOOTHER', 'linear solver: Smoother'), (r'SMOOTH_ON_SURFACE= YES', 'smoothing on the surface: On'),
    (r'the RESTART and RESTART_ASCII outputs', 'the restart file outputs'),
    (r'MULTIPOINT_ objectives and constraints \(e\.g\. MULTIPOINT_DRAG\)', 'multipoint objectives and constraints (for example multipoint drag)'),
    (r'see SU2 TestCases/', 'see the test case '),
    (r"SU2's Python (scripts|optimizer)", r'the Python \1'),
    (r"SU2's design scripts", 'the design scripts'),
    (r"SU2's Python wrapper", 'the Python wrapper'),
    (r"SU2's ", "the solver's "),
    (r'\bSU2_DEF\b', 'the mesh deformation run'), (r'\bSU2_DOT\b', 'the gradient projection'),
    (r'\bSU2_GEO\b', 'the geometry evaluation'), (r'\bSU2_CFD -d\b', 'The solver'), (r'\bSU2_CFD\b', 'the solver'),
    (r'\bSU2 v?8\.6(\.0)?\b', 'SU2 8.6.0'),
    (r'\bSU2\b(?! 8\.6\.0| ASCII| binary| restart| native| mesh|, SU2B| \(binary)(?= [a-z(\d])', 'the solver'),
    (r'\bthe SU2 library\b', 'the built-in library'),
    (r'\bYES: ', 'On: '), (r'\bNO: ', 'Off: '), (r'\(YES\)', '(on)'), (r'\(NO\)', '(off)'),
    (r'\bNO(?= solves| appends| writes| in )', 'Off'), (r'\bif NO\b', 'if off'), (r'\bneeds YES\b', 'needs it on'),
    (r'\bdefault YES\b', 'on by default'), (r'\baccepts NO only\b', 'accepts off only'), (r'\bmust be NO\b', 'must be off'),
)]


_TWICE = re.compile(r'\b([Tt]he) the\b')        # a name of SU2 can have its own article in front


def hint(text):
    lines = text.split('\n')
    for at, line in enumerate(lines):
        if not line.startswith(('SU2 name: ', 'SU2 names: ')):     # this line keeps the SU2 names
            for pattern, word in _HINT:
                line = pattern.sub(word, line)
            lines[at] = line
    text = _TWICE.sub(r'\1', '\n'.join(lines))
    return text[:1].upper() + text[1:]
