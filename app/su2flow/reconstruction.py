"""Numerical Conditions contexts for SU2 8.6.0 finite-volume updates and MUSCL."""
from core.su2model.codecs.rules import CENTERED_SCHEMES

GRAD = 'NUM_METHOD_GRAD_RECON'
LIMIT = 'MAX_UPDATE_FLOW'
FIELDS = frozenset((GRAD, LIMIT))
COMPRESSIBLE = ('EULER', 'NAVIER_STOKES', 'RANS', 'NEMO_EULER', 'NEMO_NAVIER_STOKES')
FLOW = COMPRESSIBLE + ('INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS')
SYSTEMS = ('FLOW', 'ADJFLOW', 'TURB', 'SPECIES', 'HEAT')


def guidance(key):
    if key == GRAD:
        return ('\nEnable MUSCL reconstruction with a compatible scheme. NONE reuses NUM_METHOD_GRAD. '
                'For centered flow use NONE or match NUM_METHOD_GRAD.')
    if key == LIMIT:
        return ('\nUse implicit compressible finite-volume flow. A nonpositive update fraction '
                'can freeze density and energy updates.')
    if key.startswith('MUSCL_KAPPA_'):
        return '\nUse a coefficient from -1 through 1 when the corresponding MUSCL option is enabled.'
    return ''


def _muscl(case, scope, system):
    # CConfig switches off the implicit YES default for centered schemes.
    # An explicit YES is already diagnosed by the generator's rule_numerics.
    if system in ('FLOW', 'ADJFLOW'):
        if case.get('CONV_NUM_METHOD_' + system, scope).value in CENTERED_SCHEMES:
            return False
    return bool(case.get('MUSCL_' + system, scope).value)


def _selected(case, scope):
    def get(key):
        return case.get(key, scope).value

    solver = get('SOLVER')
    selected = set()
    if (solver in COMPRESSIBLE and get('MATH_PROBLEM') != 'CONTINUOUS_ADJOINT'
            and (get('TIME_DISCRE_FLOW') == 'EULER_IMPLICIT' or get('NEWTON_KRYLOV'))):
        selected.add(LIMIT)
    if solver in FLOW or solver == 'HEAT_EQUATION':
        enabled = any(_muscl(case, scope, k) for k in ('TURB', 'SPECIES', 'HEAT'))
        if solver in FLOW:
            enabled |= _muscl(case, scope, 'FLOW')
            if get('MATH_PROBLEM') == 'CONTINUOUS_ADJOINT' or case.is_set('MUSCL_ADJFLOW', scope):
                enabled |= _muscl(case, scope, 'ADJFLOW')
            # Keep a conflicting stored gradient correctable even when centered.
            if (get('CONV_NUM_METHOD_FLOW') in CENTERED_SCHEMES
                    and get(GRAD) not in ('NONE', get('NUM_METHOD_GRAD'))
                    and _muscl(case, scope, 'ADJFLOW')):
                enabled = True
        if enabled:
            selected.add(GRAD)
    return selected


def restrict(case, active):
    selected = {scope: _selected(case, scope) for scope in active}
    for zone in case.zone_scopes():
        selected['master'].update(selected[zone].difference(case.keys(zone)))
    for scope, keys in active.items():
        keys.difference_update(FIELDS - selected[scope])


def audit(case, scope):
    errors, notes = [], []
    # CConfig checks each enabled switch, including defaults, independently
    # of the physical system that will later use the reconstruction.
    for system in SYSTEMS:
        key = 'MUSCL_KAPPA_' + system
        value = case.get(key, scope).value
        if _muscl(case, scope, system) and value is not None and not -1 <= value <= 1:
            errors.append(f'{key} must be between -1 and 1 inclusive while MUSCL_{system} is enabled.')
    limit = case.get(LIMIT, scope).value
    if LIMIT in _selected(case, scope) and limit is not None and limit <= 0:
        notes.append('A nonpositive MAX_UPDATE_FLOW can cancel implicit flow updates. '
                     'Use a positive fraction unless a frozen update is intentional.')
    return errors, notes

