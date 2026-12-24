"""Expose the 8.6.0 correction and repeated-sweep controls in their active context."""

LIMITS = {'MG_SMOOTH_RES_THRESHOLD', 'MG_SMOOTH_STAGNATION_TOL'}
FIELDS = LIMITS | {'MG_SMOOTH_EARLY_EXIT', 'MG_SMOOTH_OUTPUT', 'MG_SMOOTH_COEFF'}


def guidance(key):
    if key not in FIELDS:
        return ''
    hint = '\nRequires a positive MGLEVEL. TIME_STEPPING and continuous adjoint with MG_ADJFLOW=NO disable multigrid.'
    if key in LIMITS:
        hint += ' Enable MG_SMOOTH_EARLY_EXIT. The stopping test needs more than one smoothing pass.'
    return hint


def restrict(case, active):
    def enabled(scope):
        def get(key):
            return case.get(key, scope).value

        levels = get('MGLEVEL')
        if (not isinstance(levels, int) or levels <= 0
                or get('TIME_MARCHING') == 'TIME_STEPPING'
                or (get('MATH_PROBLEM') == 'CONTINUOUS_ADJOINT' and get('MG_ADJFLOW') is False)
                or (str(get('SOLVER')).startswith('INC_') and get('KIND_INCOMP_SYSTEM') == 'PRESSURE_BASED')):
            return set()
        return set(FIELDS) if get('MG_SMOOTH_EARLY_EXIT') else FIELDS - LIMITS

    selected = {scope: enabled(scope) for scope in active}
    for zone in case.zone_scopes():
        selected['master'].update(selected[zone].difference(case.keys(zone)))
    for scope, keys in active.items():
        keys.difference_update(FIELDS - selected[scope])
