"""Context for the retained Initialization page's dependent start-up aids."""
from math import isfinite

RAMP = frozenset(('KIND_MUSCL_RAMP', 'RAMP_MUSCL_COEFF', 'RAMP_MUSCL_POWER'))
FMG = frozenset(('MG_STARTUP_ITER', 'MG_STARTUP_CONVERGENCE', 'MG_STARTUP_STAGNATION',
                 'MG_STARTUP_STAGNATION_ITER'))
FIELDS = RAMP | FMG


def guidance(key):
    if key in RAMP:
        return ('\nEnable RAMP_MUSCL. Use a nonnegative start iteration, positive update interval, '
                'positive ramp length and positive exponent.')
    if key in FMG:
        text = ('\nSelect FULLMG_CYCLE and MGLEVEL above zero for a fresh multigrid flow run. '
                'Restart and continuous adjoint runs use a V-cycle. TIME_STEPPING disables coarse levels.')
        if key == 'MG_STARTUP_STAGNATION_ITER':
            text += ' Set MG_STARTUP_STAGNATION above zero to enable the iteration count.'
        return text
    return ''


def restrict(case, active):
    """Apply the effective selectors per scope and retain inherited master inputs."""
    enabled = {}
    for scope, keys in active.items():
        def get(key):
            return case.get(key, scope).value

        selected = set(RAMP) if get('RAMP_MUSCL') else set()
        if ('MGCYCLE' in keys and get('MGCYCLE') == 'FULLMG_CYCLE'
                and (get('MGLEVEL') or 0) > 0 and not get('RESTART_SOL')
                and get('TIME_MARCHING') != 'TIME_STEPPING'
                and get('MATH_PROBLEM') != 'CONTINUOUS_ADJOINT'):
            selected.update(FMG)
            if (get('MG_STARTUP_STAGNATION') or 0) <= 0:
                selected.discard('MG_STARTUP_STAGNATION_ITER')
        enabled[scope] = selected
    for scope in case.zone_scopes():
        enabled['master'].update(enabled[scope].difference(case.keys(scope)))
    for scope, keys in active.items():
        keys.difference_update(FIELDS - enabled[scope])


def audit(case, scope):
    """Recheck parsed values after human or API changes without rewriting inputs."""
    errors, notes = [], []
    if not case.get('RAMP_MUSCL', scope).value:
        return errors, notes
    # CConfig::SetPostprocessing excludes a discrete adjoint from its power check.
    if case.get('MATH_PROBLEM', scope).value != 'DISCRETE_ADJOINT':
        power = case.get('RAMP_MUSCL_POWER', scope).value
        if power is None or not isfinite(power) or power <= 0:
            errors.append('Set RAMP_MUSCL_POWER above zero or turn RAMP_MUSCL off.')
    # CFluidIteration updates the ramp even when flow reconstruction is disabled.
    solver = case.get('SOLVER', scope).value
    if solver not in ('EULER', 'NAVIER_STOKES', 'RANS', 'INC_EULER', 'INC_NAVIER_STOKES',
                      'INC_RANS', 'NEMO_EULER', 'NEMO_NAVIER_STOKES'):
        return errors, notes
    schedule = case.get('RAMP_MUSCL_COEFF', scope).value
    if not schedule or len(schedule) != 3 or any(
            not isinstance(v, int) or v < 0 for v in schedule):
        errors.append('Use three nonnegative whole numbers for RAMP_MUSCL_COEFF.')
    else:
        if schedule[1] == 0:
            errors.append('Set the RAMP_MUSCL_COEFF update interval above zero. The solver uses it as a divisor.')
        if schedule[2] == 0:
            errors.append('Set the RAMP_MUSCL_COEFF ramp length above zero. The solver divides by this duration.')
    if not case.get('MUSCL_FLOW', scope).value:
        notes.append('RAMP_MUSCL can report updates while MUSCL_FLOW is off. '
                     'Enable MUSCL reconstruction with a compatible flow scheme to use the ramp.')
    return errors, notes
