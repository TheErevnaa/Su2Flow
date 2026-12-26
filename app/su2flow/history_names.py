"""The history fields SU2 8.6.0 registers, by solver. A formula that reads another name stops SU2 at the start."""
import re

from . import output_choices as choices

COMMON = '''TIME_ITER OUTER_ITER INNER_ITER CUR_TIME TIME_STEP ITER_TIME WALL_TIME NONPHYSICAL_POINTS'''
LINSOL = 'LINSOL_ITER LINSOL_RESIDUAL'
CFL = 'MIN_CFL MAX_CFL AVG_CFL'
# CFlowOutput.cpp 50-133 and 1834-1887. PER_SURFACE needs the index of the surface, as in SURFACE_MACH[0].
ANALYZED = '''SURFACE_MASSFLOW SURFACE_MACH SURFACE_STATIC_TEMPERATURE SURFACE_STATIC_PRESSURE AVG_DENSITY AVG_ENTHALPY
AVG_NORMALVEL SURFACE_UNIFORMITY SURFACE_SECONDARY SURFACE_MOM_DISTORTION SURFACE_SECOND_OVER_UNIFORM
SURFACE_TOTAL_TEMPERATURE SURFACE_TOTAL_PRESSURE'''
AERO = '''REFERENCE_FORCE DRAG LIFT SIDEFORCE MOMENT_X MOMENT_Y MOMENT_Z FORCE_X FORCE_Y FORCE_Z EFFICIENCY AOA COMBO
FIGURE_OF_MERIT THRUST TORQUE'''
PER_SURFACE = set(ANALYZED.split()) | set('''SURFACE_SPECIES_VARIANCE DRAG_ON_SURFACE LIFT_ON_SURFACE SIDEFORCE_ON_SURFACE
EFFICIENCY_ON_SURFACE TOTAL_HEATFLUX_ON_SURFACE MAXIMUM_HEATFLUX_ON_SURFACE PLUNGE PITCH'''.split())
HEAT = 'TOTAL_HEATFLUX MAXIMUM_HEATFLUX'
FIXED_CL = 'DELTA_CL PREV_AOA CHANGE_IN_AOA CL_DRIVER_COMMAND'
DEFORM = 'DEFORM_MIN_VOLUME DEFORM_MAX_VOLUME DEFORM_ITER DEFORM_RESIDUAL'
FLOW = {'': f'{ANALYZED} {AERO} {LINSOL} {CFL}', 'two surfaces': 'SURFACE_PRESSURE_DROP', 'deforming': DEFORM,
        'turbulence': 'LINSOL_ITER_TURB LINSOL_RESIDUAL_TURB', 'transition': 'LINSOL_ITER_TRANS LINSOL_RESIDUAL_TRANS',
        'species': 'LINSOL_ITER_SPECIES LINSOL_RESIDUAL_SPECIES SURFACE_SPECIES_VARIANCE',
        'flamelet': 'LINSOL_ITER_FLAMELET LINSOL_RESIDUAL_FLAMELET THICKNESS'}
STRUCTURE = {'': f'{LINSOL} VMS LOAD_RAMP LOAD_INCREMENT REFERENCE_NODE TOPOL_COMPLIANCE STRESS_PENALTY COMBO',
             'large deformations': 'RMS_UTOL RMS_RTOL RMS_ETOL', 'small deformations': 'RMS_DISP_X RMS_DISP_Y RMS_DISP_Z',
             'zones': 'BGS_DISP_X BGS_DISP_Y BGS_DISP_Z', 'reference geometry': 'REFERENCE_GEOMETRY',
             'topology': 'VOLUME_FRACTION TOPOL_DISCRETENESS',
             'coupled heat': 'LINSOL_ITER_HEAT LINSOL_RESIDUAL_HEAT TOTAL_HEATFLUX AVG_TEMPERATURE CFL_NUMBER'}
TIMES = 'MIN_DELTA_TIME MAX_DELTA_TIME'
FIELDS = {
    'compressible': {**FLOW, '': f"{FLOW['']} {TIMES} INVERSE_DESIGN_PRESSURE EQUIVALENT_AREA", 'fixed lift': FIXED_CL,
                     'viscous': f'{HEAT} BUFFET',
                     'turbomachinery': '''EntropyGeneration EulerianWork TotalStaticEfficiency TotalTotalEfficiency
                     PressureRatioTS PressureRatioTT KineticEnergyLoss_Stage TotPressureLoss_Stage'''},
    'incompressible': {**FLOW, '': f"{FLOW['']} {TIMES} LINSOL_POISSON_ITER LINSOL_POISSON_RESIDUAL",
                       'heat': f'{HEAT} AVG_TEMPERATURE', 'periodic': 'STREAMWISE_MASSFLOW STREAMWISE_DP STREAMWISE_HEAT'},
    'nemo': {**FLOW, '': f"{FLOW['']} INVERSE_DESIGN_PRESSURE", 'fixed lift': FIXED_CL, 'viscous': HEAT},
    'dg': {'': f'{ANALYZED} {AERO} CFL_NUMBER', 'two surfaces': 'SURFACE_PRESSURE_DROP'},
    'heat': {'': f'{LINSOL} TOTAL_HEATFLUX AVG_TEMPERATURE CFL_NUMBER COMBO'},
    'structure': STRUCTURE,
    'adjoint compressible': {'': f'{LINSOL} SENS_GEO SENS_AOA SENS_MACH SENS_PRESS SENS_TEMP'},
    'adjoint incompressible': {'': f'{LINSOL} SENS_GEO SENS_PRESS SENS_TEMP SENS_VEL_IN SENS_PRESS_OUT',
                               'periodic': 'ADJOINT_SOLEXTRA'},
    'adjoint heat': {'': f'{LINSOL} SENS_GEO', 'deforming': 'DEFORM_ITER DEFORM_RESIDUAL'},
    'adjoint structure': {'': f'{LINSOL} ADJOINT_DISP_X ADJOINT_DISP_Y ADJOINT_DISP_Z',
                          'zones': 'BGS_ADJ_DISP_X BGS_ADJ_DISP_Y BGS_ADJ_DISP_Z',
                          'coupled heat': 'LINSOL_ITER_HEAT LINSOL_RESIDUAL_HEAT'}}
# Variables with RMS_, MAX_ and BGS_ residuals.
RESIDUALS = {'compressible': {'': 'DENSITY ENERGY'}, 'dg': {'': 'DENSITY ENERGY'}, 'heat': {'': 'TEMPERATURE'},
             'nemo': {'': 'ENERGY ENERGY_VE'}, 'structure': {'coupled heat': 'TEMPERATURE'},
             'incompressible': {'': 'PRESSURE', 'coupled heat': 'TEMPERATURE', 'energy': 'ENTHALPY', 'radiation': 'RAD_ENERGY'}}
SCALARS = {'one equation': 'NU_TILDE', 'two equations': 'TKE DISSIPATION', 'transition': 'INTERMITTENCY RE_THETA_T'}
TURBO = re.compile('(?:(?:Entropy|Pressure|TotalPressure|TotalTemperature|Temperature|Density|NormalVelocity|TangentialVelocity|'
                   'MassFlow|Mach|AbsFlowAngle|RelFlowAngle)(?:In|Out)|TotalEntahalpyIn|TotalEnthalpyOut|KineticEnergyLoss|'
                   r'TotPressureLoss)_\d+')
RESIDUAL = re.compile('(RMS|MAX|BGS)_(ADJ_)?(.+)')
NEEDS = {'two surfaces': 'two surfaces in MARKER_ANALYZE', 'deforming': 'DEFORM_MESH= YES', 'turbulence': 'a turbulence model',
         'one equation': 'the SA turbulence model', 'two equations': 'the SST turbulence model',
         'transition': 'the LM transition model', 'species': 'species transport', 'flamelet': 'a flamelet model',
         'zones': 'several zones', 'fixed lift': 'FIXED_CL_MODE= YES', 'viscous': 'a viscous solver', 'heat': 'an energy equation',
         'energy': 'the energy equation', 'coupled heat': 'the coupled heat equation', 'radiation': 'a radiation model',
         'turbomachinery': 'MARKER_TURBOMACHINERY', 'periodic': 'streamwise periodic flow', 'time': 'TIME_DOMAIN= YES',
         'large deformations': 'GEOMETRIC_CONDITIONS= LARGE_DEFORMATIONS',
         'small deformations': 'GEOMETRIC_CONDITIONS= SMALL_DEFORMATIONS', 'reference geometry': 'REFERENCE_GEOMETRY= YES',
         'topology': 'TOPOLOGY_OPTIMIZATION= YES', 'derivative': 'DIRECT_DIFF',
         'adjoint': 'an adjoint run', 'primal': 'a direct run'}
KINDS = {**dict.fromkeys(choices.COMPRESSIBLE, 'compressible'), **dict.fromkeys(choices.INCOMPRESSIBLE, 'incompressible'),
         **dict.fromkeys(choices.NEMO, 'nemo'), **dict.fromkeys(choices.DG, 'dg'), 'HEAT_EQUATION': 'heat', 'ELASTICITY': 'structure'}


def conditions(case, scope):
    """What this configuration switches on, in the words of NEEDS."""
    def value(key):
        return case.get(key, scope).value

    def used(key):
        return value(key) not in (None, False, '', 'NONE', (), [])
    model = choices.turbulence(case, scope)
    warm = value('SOLVER') in choices.INCOMPRESSIBLE and bool(choices.energy(case, scope)[0])
    coupled = choices.coupled_heat(case, scope)
    surfaces = value('MARKER_ANALYZE')
    large = value('GEOMETRIC_CONDITIONS') == 'LARGE_DEFORMATIONS'
    problem = value('MATH_PROBLEM')
    found = {'two surfaces': isinstance(surfaces, (list, tuple)) and len(surfaces) > 1, 'deforming': used('DEFORM_MESH'),
             'turbulence': bool(model), 'one equation': model == ('NU_TILDE',), 'two equations': len(model) == 2,
             'transition': choices.transition(case, scope), 'species': value('KIND_SCALAR_MODEL') == 'SPECIES_TRANSPORT',
             'flamelet': value('KIND_SCALAR_MODEL') == 'FLAMELET', 'zones': bool(case.zone_scopes()),
             'fixed lift': used('FIXED_CL_MODE'), 'viscous': not str(value('SOLVER')).endswith('EULER'),
             'heat': warm or coupled, 'energy': warm, 'coupled heat': coupled, 'radiation': choices.radiation(case, scope),
             'turbomachinery': used('MARKER_TURBOMACHINERY'), 'periodic': used('KIND_STREAMWISE_PERIODIC'),
             'time': used('TIME_DOMAIN'), 'large deformations': large, 'small deformations': not large,
             'reference geometry': used('REFERENCE_GEOMETRY'), 'topology': used('TOPOLOGY_OPTIMIZATION'),
             'derivative': used('DIRECT_DIFF'), 'adjoint': problem != 'DIRECT',
             'primal': problem != 'CONTINUOUS_ADJOINT'}
    return {name for name, on in found.items() if on}


def _listed(groups, name):
    return next(({need} - {''} for need, names in groups.items() if name in names.split()), None)


def _residual(kind, name, flamelet):
    prefix, adjoint, variable = RESIDUAL.fullmatch(name).groups()
    if prefix == 'BGS' and kind == 'dg' or adjoint and kind not in ('compressible', 'incompressible', 'heat'):
        return None
    if prefix == 'MAX' and variable == 'RAD_ENERGY':
        return None
    needs = _listed(RESIDUALS.get(kind, {}), variable)
    if kind == 'nemo' and re.fullmatch(r'DENSITY_\d+', variable):
        needs = set()
    if needs is None and kind in ('compressible', 'incompressible', 'nemo'):
        needs = _listed({k: v for k, v in SCALARS.items() if not adjoint or k != 'transition'}, variable)
        if needs is None and re.fullmatch(r'SPECIES_\w+', variable):
            needs = {'species'}
        if needs is None and flamelet:       # names of the table
            needs = set()
        # CFlowOutput.cpp 1157: only the scalars wait for a second zone.
        if needs is not None and prefix == 'BGS':
            needs = needs | {'zones'}
    if needs is None:
        return None
    return needs | {'adjoint' if adjoint else 'primal'}


def _needs(kind, name, flamelet):
    if name in COMMON.split() or name in ('AVG_RMS_RES', 'AVG_MAX_RES', 'AVG_BGS_RES'):
        return set()
    direct, adjoint = (_listed(FIELDS.get(group, {}), name) for group in (kind, 'adjoint ' + kind))
    if direct is not None:
        return direct if adjoint is not None else direct | {'primal'}
    if adjoint is not None:
        return adjoint | {'adjoint'}
    if RESIDUAL.fullmatch(name):
        return _residual(kind, name, flamelet)
    if kind in ('compressible', 'incompressible', 'nemo') and re.fullmatch(r'SURFACE_SPECIES_\w+', name):
        return {'species'}
    if kind == 'compressible' and TURBO.fullmatch(name):
        return {'turbomachinery'}
    if kind == 'structure' and re.fullmatch(r'SENS_(E|NU|RHO|RHO_DL|EFIELD)_\d+', name):
        return {'adjoint'}
    return None


def needs(solver, name, index=None, custom=(), flamelet=False):
    """What SU2 needs to write this field, or None for a name SU2 does not have with this solver."""
    kind = KINDS.get(solver)
    if index is not None:
        if kind not in ('compressible', 'incompressible', 'nemo', 'dg'):
            return None
        if name in ('PLUNGE', 'PITCH'):
            return {'primal'} if kind in ('compressible', 'nemo') else None
        if name not in PER_SURFACE and not name.startswith('SURFACE_SPECIES_'):
            return None
        # The value on one surface needs what the total needs.
        return _needs(kind, name.removesuffix('_ON_SURFACE'), False)
    if name in custom:
        return set()
    own = _needs(kind, name, flamelet)
    if own is not None:
        return own
    # COutput.cpp 1960-2035: fields SU2 derives from another one.
    for prefix, need in (('D_TAVG_', {'derivative', 'time'}), ('TAVG_', {'time'}), ('D_', {'derivative'}), ('REL_', set()),
                         ('CAUCHY_', set())):
        if name.startswith(prefix):
            own = needs(solver, name[len(prefix):], None, custom, flamelet)
            return None if own is None else own | need
    return None


def problem(solver, name, index=None, custom=(), flamelet=False):
    """The reason SU2 cannot read this name, in words, or ''."""
    if needs(solver, name, index, custom, flamelet) is not None:
        return ''
    shown = name if index is None else f'{name}[{index}]'
    text = f'reads {shown}, and the solver has no history field with this name for {solver}.'
    if index is None and needs(solver, name, 0) is not None:
        return text + f' Add the number of the surface, for example {name}[0].'
    if index is not None and needs(solver, name, None, custom, flamelet) is not None:
        return text + f' Use {name} without an index.'
    if needs(solver, name.upper(), index, custom, flamelet) is not None:
        return text + f' Names are case sensitive. Use {name.upper()}.'
    if re.fullmatch(r'(RMS|MAX|BGS)_(ADJ_)?(MOMENTUM|VELOCITY|STOCH_VAR)|MOMENT|FORCE', name):
        return text + ' the solver reads a hyphen as a minus sign, so a field with a hyphen in its name cannot be used in a formula.'
    return text


def unmet(solver, name, active, index=None, custom=(), flamelet=False):
    """What the field still needs here, in words."""
    return [NEEDS[k] for k in sorted((needs(solver, name, index, custom, flamelet) or set()) - set(active))]
