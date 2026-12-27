"""Names offered for the outputs SU2 8.6.0 writes for a case. Manual names remain valid."""
import re

from .operating import energy

OUTPUT_KEYS = ('VOLUME_OUTPUT', 'HISTORY_OUTPUT', 'SCREEN_OUTPUT')
COMPRESSIBLE = ('EULER', 'NAVIER_STOKES', 'RANS')
INCOMPRESSIBLE = ('INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS')
NEMO = ('NEMO_EULER', 'NEMO_NAVIER_STOKES')
DG = ('FEM_EULER', 'FEM_NAVIER_STOKES', 'FEM_RANS', 'FEM_LES')
TURBULENCE = {'SA': ('NU_TILDE',), 'SST': ('TKE', 'DISSIPATION')}

# COutput.cpp 2179-2203 and 1482, CMultizoneOutput.cpp 188: names the history of several zones takes without a zone number.
JOINT = frozenset('''ITER TIME_ITER OUTER_ITER INNER_ITER TIME_DOMAIN CUR_TIME TIME_STEP WALL_TIME ITER_TIME
NONPHYSICAL_POINTS COMBO TURBO_PERF'''.split())
# CFlowOutput.cpp 1834-1854 and CFlowCompOutput.cpp 198: the fields of the AERO_COEFF group.
FORCE_FIELDS = ('REFERENCE_FORCE', 'DRAG', 'LIFT', 'SIDEFORCE', 'MOMENT_X', 'MOMENT_Y', 'MOMENT_Z', 'FORCE_X', 'FORCE_Y',
                'FORCE_Z', 'EFFICIENCY', 'BUFFET')
# The groups of every history class: the fourth argument of AddHistoryOutput in SU2_CFD/src/output. The prefixes come
# from COutput.cpp 1967-2010.
RESIDUAL_GROUPS = ('RMS_RES', 'MAX_RES', 'BGS_RES')
HISTORY_GROUPS = tuple('''ADJOINT_SOLEXTRA AEROELASTIC AERO_COEFF AERO_COEFF_SURF AOA CAUCHY CFL_NUMBER COMBO CP_DIFF CUSTOM
DEFORM EQUIVALENT_AREA FIXED_CL FLAME_THICKNESS FLOW_COEFF FLOW_COEFF_SURF HEAT HEAT_SURF ITER LINSOL NONPHYSICAL_POINTS
ROTATING_FRAME SENSITIVITY SPECIES_COEFF SPECIES_COEFF_SURF STREAMWISE_PERIODIC STRUCT_COEFF TIME_DOMAIN TURBO_PERF
WALL_TIME'''.split())
# A custom output with one of these names would replace the field or select its group.
RESERVED = frozenset(k.casefold() for k in (
    *JOINT, *FORCE_FIELDS, *RESIDUAL_GROUPS, *(p + g for p in ('REL_', 'AVG_') for g in RESIDUAL_GROUPS),
    *(p + g for p in ('', 'TAVG_', 'D_', 'D_TAVG_') for g in HISTORY_GROUPS),
    'PRESSURE', 'TEMPERATURE', 'DENSITY', 'ITERATION'))


def reserved(case, scope):
    """The names, in small letters, that a custom output of this configuration cannot take."""
    return RESERVED | {k.casefold() for k in suggestions(case, scope, 'HISTORY_OUTPUT')}


def family(case, scope):
    """The SU2 output class of a case, as COutputFactory.cpp chooses it. '' has no suggestions."""
    solver = case.get('SOLVER', scope).value
    problem = case.get('MATH_PROBLEM', scope).value
    kinds = {**dict.fromkeys(COMPRESSIBLE, 'compressible'), **dict.fromkeys(INCOMPRESSIBLE, 'incompressible'),
             **dict.fromkeys(NEMO, 'nemo'), **dict.fromkeys(DG, 'dg'), 'HEAT_EQUATION': 'heat', 'ELASTICITY': 'structure'}
    kind = kinds.get(solver, '')
    if problem == 'DIRECT':
        return kind
    if problem == 'DISCRETE_ADJOINT' and kind in ('compressible', 'incompressible', 'heat', 'structure'):
        return 'adjoint ' + kind
    if problem == 'CONTINUOUS_ADJOINT' and kind == 'compressible':
        return 'adjoint ' + kind
    return ''


def axes(case, scope):
    """Z only when the mesh is known to be 3D."""
    return ('X', 'Y', 'Z') if case.mesh_dimension(scope) == 3 else ('X', 'Y')


def turbulence(case, scope):
    if case.get('SOLVER', scope).value not in ('RANS', 'INC_RANS'):
        return ()
    return TURBULENCE.get(case.get('KIND_TURB_MODEL', scope).value, ())


def adjoint_turbulence(case, scope):
    """CAdjFlowOutput.cpp 36. A frozen viscosity has no adjoint turbulence variables."""
    frozen = ('FROZEN_VISC_CONT' if case.get('MATH_PROBLEM', scope).value == 'CONTINUOUS_ADJOINT'
              else 'FROZEN_VISC_DISC')
    return () if case.get(frozen, scope).value else turbulence(case, scope)


def transition(case, scope):
    """The Langtry-Menter equations run beside a turbulence model."""
    return bool(turbulence(case, scope)) and case.get('KIND_TRANS_MODEL', scope).value == 'LM'


def radiation(case, scope):
    return (case.get('SOLVER', scope).value in INCOMPRESSIBLE
            and case.get('RADIATION_MODEL', scope).value not in (None, 'NONE'))


def coupled_heat(case, scope):
    return bool(case.get('WEAKLY_COUPLED_HEAT_EQUATION', scope).value)


def nemo_species(case, scope):
    """CConfig.cpp 1346: one species per GAS_COMPOSITION value."""
    parts = case.get('GAS_COMPOSITION', scope).value
    return tuple(str(i) for i in range(len(parts))) if isinstance(parts, (list, tuple)) else ()


def species_labels(case, scope):
    if case.get('KIND_SCALAR_MODEL', scope).value != 'SPECIES_TRANSPORT':
        return ()
    initial = case.get('SPECIES_INIT', scope).value
    if not isinstance(initial, (list, tuple)) or not 1 <= len(initial) <= 20:
        return ()
    if case.get('FLUID_MODEL', scope).value == 'FLUID_CANTERA':
        names = case.get('CANTERA_SPECIES_NAMES', scope).value
        if names:
            # The final entry is the untransported remainder.
            if (not isinstance(names, (list, tuple)) or len(names) != len(initial) + 1
                    or len(set(names)) != len(names)):
                return ()
            return tuple(name for name in names[:-1] if re.fullmatch(r'[A-Za-z0-9_.+-]+', name))
    return tuple(str(i) for i in range(len(initial)))


def suggestions(case, scope, key):
    if key == 'VOLUME_OUTPUT':
        from .volume_choices import suggestions as volume
        return volume(case, scope)
    # Each zone writes its own fields. The master of a multizone case has another output class.
    if key not in OUTPUT_KEYS or (scope == 'master' and case.zone_scopes()):
        return {}
    solver = case.get('SOLVER', scope).value
    kind = family(case, scope)
    if not kind:
        return {}
    choices = {'ITER': 'Iteration counters', 'INNER_ITER': 'Inner iteration',
               'RMS_RES': 'All active root mean square residuals'}
    if case.zone_scopes():
        choices['BGS_RES'] = 'All block Gauss-Seidel residuals between the zones'
    if kind in ('compressible', 'incompressible', 'nemo'):
        choices.update(MAX_CFL='Maximum CFL number', AVG_CFL='Average CFL number')
    if case.get('TIME_DOMAIN', scope).value:
        choices.update(TIME_ITER='Physical time step', CUR_TIME='Current physical time')
    xyz = axes(case, scope)
    if kind.startswith('adjoint'):
        _adjoint(case, scope, kind, xyz, choices)
        return choices
    if kind == 'structure':
        _structure(case, scope, xyz, choices)
        return _custom(case, scope, choices, FUNCTION_ONLY)
    if kind == 'heat':
        _heat(case, scope, choices)
        choices['LINSOL'] = LINSOL
        return _custom(case, scope, choices, FUNCTION_ONLY)
    only_rms = []
    if kind == 'incompressible':
        variables = ['PRESSURE', *('VELOCITY-' + a for a in xyz)]
        if coupled_heat(case, scope):
            variables.append('TEMPERATURE')
        if radiation(case, scope):
            only_rms.append('RAD_ENERGY')
        if energy(case, scope)[0]:
            variables.append('ENTHALPY')
    elif kind == 'nemo':
        variables = [*('DENSITY_' + i for i in nemo_species(case, scope)), *('MOMENTUM-' + a for a in xyz),
                     'ENERGY', 'ENERGY_VE']
    else:
        variables = ['DENSITY', *('MOMENTUM-' + a for a in xyz), 'ENERGY']
    if kind == 'dg':
        choices['CFL_NUMBER'] = 'CFL number'
    variables.extend(turbulence(case, scope))
    if transition(case, scope):
        variables.extend(('INTERMITTENCY', 'RE_THETA_T'))
    if kind in ('compressible', 'incompressible'):
        variables.extend('SPECIES_' + label for label in species_labels(case, scope))
    _residuals(choices, variables, only_rms)
    if case.get('MARKER_MONITORING', scope).value:
        choices.update(DRAG='Drag coefficient', LIFT='Lift coefficient', MOMENT_Z='Moment coefficient about Z')
        if len(xyz) == 3:
            choices.update(SIDEFORCE='Side force coefficient', MOMENT_X='Moment coefficient about X',
                           MOMENT_Y='Moment coefficient about Y')
    return _custom(case, scope, choices, FUNCTION_ONLY if kind == 'dg' else CUSTOM)


CUSTOM = ('AreaAvg','AreaInt','MassFlowAvg','MassFlowInt','Probe','Function')
FUNCTION_ONLY = ('Function',)       # COutput.cpp 2339: these solvers stop on any other type
LINSOL = 'Iterations and residual of the linear solver'


def _residuals(choices, variables, only_rms=()):
    from .words import variable
    for name in variables:
        choices['RMS_' + name] = 'RMS residual: ' + variable(name)
        choices['MAX_' + name] = 'Maximum residual: ' + variable(name)
    for name in only_rms:
        choices['RMS_' + name] = 'RMS residual: ' + variable(name)


def _heat(case, scope, choices):
    """CHeatOutput.cpp. The structural solver writes the same names with a coupled heat equation."""
    _residuals(choices, ('TEMPERATURE',))
    choices['CFL_NUMBER'] = 'CFL number'
    if case.get('MARKER_MONITORING', scope).value:
        choices.update(TOTAL_HEATFLUX='Total heat flux on the monitored boundaries',
                       AVG_TEMPERATURE='Average temperature on the monitored boundaries')


def _structure(case, scope, xyz, choices):
    """CElasticityOutput.cpp."""
    if case.get('GEOMETRIC_CONDITIONS', scope).value == 'LARGE_DEFORMATIONS':
        choices.update(RMS_UTOL='Displacement increment', RMS_RTOL='Force residual', RMS_ETOL='Energy residual')
    else:
        _residuals(choices, (), ['DISP_' + a for a in xyz])
    choices.update(VMS='Maximum von Mises stress', LOAD_INCREMENT='Load increment in percent', LOAD_RAMP='Load ramp factor',
                   REFERENCE_NODE='Reference node objective', STRESS_PENALTY='Stress penalty function',
                   TOPOL_COMPLIANCE='Structural compliance', LINSOL=LINSOL)
    if case.get('REFERENCE_GEOMETRY', scope).value:
        choices['REFERENCE_GEOMETRY'] = 'Reference geometry objective'
    if case.get('TOPOLOGY_OPTIMIZATION', scope).value:
        choices.update(VOLUME_FRACTION='Volume fraction', TOPOL_DISCRETENESS='Discreteness of the topology')
    if coupled_heat(case, scope):
        _heat(case, scope, choices)


def _adjoint(case, scope, kind, xyz, choices):
    """CAdjFlowCompOutput, CAdjFlowIncOutput, CAdjHeatOutput and CAdjElasticityOutput."""
    def value(key):
        return case.get(key, scope).value
    choices.update(SENSITIVITY='All sensitivities of the objective', LINSOL=LINSOL)
    if kind == 'adjoint structure':
        for a in xyz:
            choices['ADJOINT_DISP_' + a] = 'Root mean square residual of the adjoint displacement along ' + a
        moduli = value('ELASTICITY_MODULUS')
        for i in range(len(moduli) if isinstance(moduli, (list, tuple)) else 0):
            choices[f'SENS_E_{i}'] = f'Sensitivity to elasticity modulus {i}'
            choices[f'SENS_NU_{i}'] = f'Sensitivity to Poisson ratio {i}'
            if value('TIME_DOMAIN') and not value('PSEUDO_STATIC'):
                choices[f'SENS_RHO_{i}'] = f'Sensitivity to material density {i}'
        return
    choices['SENS_GEO'] = 'Sum of the geometric sensitivities on the monitored boundaries'
    if kind == 'adjoint heat':
        _residuals(choices, ('ADJ_TEMPERATURE',))
        return
    choices.update(SENS_PRESS='Sensitivity to the far-field pressure', SENS_TEMP='Sensitivity to the far-field temperature')
    only_rms = []
    if kind == 'adjoint compressible':
        variables = ['DENSITY', *('MOMENTUM-' + a for a in xyz), 'ENERGY']
        choices.update(SENS_AOA='Sensitivity to the angle of attack', SENS_MACH='Sensitivity to the Mach number')
    else:
        variables = ['PRESSURE', *('VELOCITY-' + a for a in xyz)]
        if coupled_heat(case, scope):
            variables.append('TEMPERATURE')
        if energy(case, scope)[0]:
            variables.append('ENTHALPY')
        if radiation(case, scope):
            only_rms.append('ADJ_RAD_ENERGY')
        choices.update(SENS_VEL_IN='Sensitivity to the inlet velocity', SENS_PRESS_OUT='Sensitivity to the outlet pressure')
    variables.extend(adjoint_turbulence(case, scope))
    variables.extend('SPECIES_' + label for label in species_labels(case, scope))
    _residuals(choices, ['ADJ_' + name for name in variables], only_rms)


def _custom(case, scope, choices, types):
    records = case.get('CUSTOM_OUTPUTS', scope).value
    if isinstance(records, (tuple, list)):
        for record in records:
            kind = getattr(record, 'type', None)
            if kind in types:
                choices.setdefault(record.name, 'Custom output · ' + kind)
    return choices


class Names(dict):
    """The offered names. ``also`` are further names SU2 takes, ``lacking`` names that need something first.
    ``single`` and ``heading`` are for the chooser window."""
    also = frozenset()
    lacking = {}
    single = False
    heading = ''


# Offered fields that are no coefficient: SU2 makes no average, derivative or settling value of them.
NO_COEFFICIENT = frozenset("""ITER INNER_ITER TIME_ITER OUTER_ITER CUR_TIME MAX_CFL AVG_CFL CFL_NUMBER LINSOL VMS LOAD_INCREMENT
LOAD_RAMP SENSITIVITY""".split()) | frozenset(RESIDUAL_GROUPS)
RESIDUAL_PREFIXES = ('RMS_', 'MAX_', 'BGS_', 'ADJOINT_DISP_')
# The force fields that suggestions() leaves out.
MORE_FORCES = ('REFERENCE_FORCE', 'FORCE_X', 'FORCE_Y', 'FORCE_Z', 'EFFICIENCY')


def coefficients(names):
    return [n for n in names if n not in NO_COEFFICIENT and not n.startswith(RESIDUAL_PREFIXES)]


def named(case, scope, offered, groups=True):
    """``offered`` with the other names SU2 8.6.0 writes for them (COutput.cpp 1960-2035). ``groups``: the box also
    takes names of groups."""
    from .monitor_options import timed
    result = Names(offered)
    kind = family(case, scope)
    if not kind or not offered:
        return result
    forces, lacking = [], []
    monitoring = case.get('MARKER_MONITORING', scope).value
    if kind == 'heat':
        lacking = [] if monitoring else ['TOTAL_HEATFLUX', 'AVG_TEMPERATURE']
        what = 'heat values'
    elif kind in ('compressible', 'incompressible', 'nemo', 'dg'):
        what = 'force coefficients'
        xyz = axes(case, scope)
        forces = ['DRAG', 'LIFT', 'MOMENT_Z', *(('SIDEFORCE', 'MOMENT_X', 'MOMENT_Y') if len(xyz) == 3 else ()),
                  *(f for f in MORE_FORCES if f != 'FORCE_Z' or len(xyz) == 3)]
        if not monitoring:
            forces, lacking = [], forces
    residuals = [n for n in offered if n.startswith(RESIDUAL_PREFIXES) and n not in NO_COEFFICIENT]
    numbers = [*coefficients(offered), *forces]
    also = {*forces, *('REL_' + n for n in residuals), *('AVG_' + g for g in RESIDUAL_GROUPS)}
    if groups:
        also.update(RESIDUAL_GROUPS, HISTORY_GROUPS, ('REL_' + g for g in RESIDUAL_GROUPS))
    in_time = timed(case, scope)
    derivatives = case.get('DIRECT_DIFF', scope).value not in (None, '', 'NONE', 'NO_DERIVATIVE')

    def forms(name):
        yield name
        yield 'CAUCHY_' + name
        if in_time:
            yield 'TAVG_' + name
        if derivatives:
            yield 'D_' + name
            if in_time:
                yield 'D_TAVG_' + name
    also.update(form for name in numbers for form in forms(name))
    if in_time and groups:
        also.update('TAVG_' + g for g in HISTORY_GROUPS)
    result.also = frozenset(also)
    result.lacking = {form: f'{form} needs a boundary for {what}. Choose one under MARKER_MONITORING.'
                      for name in lacking for form in forms(name)}
    return result


def chart_axis(case, scope, key, fields):
    """What the charts miss without the iteration. An empty list keeps the SU2 default, which has ITER."""
    names = {str(name).strip() for name in fields} - {''}
    transient = case.get('TIME_DOMAIN', scope).value is True
    axis = 'TIME_ITER' if transient else 'INNER_ITER'
    if key != 'HISTORY_OUTPUT' or not names or case.zone_scopes() or names & {'ITER', axis}:
        return []
    return ['Add ITER. Without it the charts count the rows instead of the iterations.']


def overlaps(key, fields, available):
    if key not in ('HISTORY_OUTPUT', 'SCREEN_OUTPUT') or not available:
        return []
    selected = set()
    repeated = []
    groups = {'ITER': ('TIME_ITER', 'OUTER_ITER', 'INNER_ITER')}
    for prefix in ('RMS_', 'MAX_'):
        # The structural adjoint names its root mean square residuals ADJOINT_DISP_X, Y and Z.
        names = (prefix, 'ADJOINT_DISP_') if prefix == 'RMS_' else prefix
        groups[prefix+'RES'] = [k for k in available if k.startswith(names)
                                and k not in ('MAX_CFL', 'RMS_RES')
                                and not available[k].startswith('Custom output')]
    for name in fields:
        if not isinstance(name, str) or not name.strip():
            continue
        name = name.strip()
        for field in groups.get(name, (name,)):
            if field in selected and field not in repeated:
                repeated.append(field)
            selected.add(field)
    if not repeated:
        return []
    return [f"{key} may repeat the history field {repeated[0]}. Choose the group or individual fields once."]
