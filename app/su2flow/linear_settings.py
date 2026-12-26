"""SU2 8.6.0 shared linear solver parameters in Numerical Conditions."""

FREQUENCY = 'LINEAR_SOLVER_RESTART_FREQUENCY'
DEFLATION = 'LINEAR_SOLVER_RESTART_DEFLATION'
RELAXATION = 'LINEAR_SOLVER_SMOOTHER_RELAXATION'
FILL = 'PASTIX_FILL_LEVEL'
PASTIX = frozenset(('PASTIX_FACTORIZATION_FREQUENCY', 'PASTIX_VERBOSITY_LEVEL'))
FIELDS = PASTIX | {FREQUENCY, DEFLATION, RELAXATION, FILL}
DIRECT_FACTORS = ('PASTIX_LU', 'PASTIX_LDLT')
RESTART_LIMITS = {'RESTARTED_FGMRES': 1000, 'FGCRODR': 200}


def guidance(key):
    if key == FREQUENCY:
        return ('\nSelect RESTARTED_FGMRES or FGCRODR. The solver caps the restart interval at the '
                'iteration budget. The resulting size must be 1–1000 or 1–200 respectively.')
    if key == DEFLATION:
        return ('\nSelect FGCRODR or Newton–Krylov deflation. The solver keeps at most one fewer '
                'vector than the effective restart size.')
    if key == RELAXATION:
        return '\nSelect SMOOTHER as the linear solver or inner solver.'
    if key == FILL:
        return '\nSelect PASTIX_ILU as a preconditioner. The solver build must include PaStiX.'
    if key in PASTIX:
        return '\nSelect a PaStiX solver or preconditioner. The solver build must include PaStiX.'
    return ''


def _selected(case, scope):
    """Union across systems sharing the same Krylov, smoother and PaStiX options."""
    def get(key):
        return case.get(key, scope).value

    selected = set()
    # A user may prepare the direct and gradient systems in one file.
    pairs = [('LINEAR_SOLVER', 'LINEAR_SOLVER_PREC'),
             ('DEFORM_LINEAR_SOLVER', 'DEFORM_LINEAR_SOLVER_PREC'),
             ('GRAD_LINEAR_SOLVER', 'GRAD_LINEAR_SOLVER_PREC')]
    if (get('MATH_PROBLEM') == 'DISCRETE_ADJOINT' or get('GRADIENT_METHOD') == 'DISCRETE_ADJOINT'
            or case.is_set('DISCADJ_LIN_SOLVER', scope) or case.is_set('DISCADJ_LIN_PREC', scope)):
        pairs.append(('DISCADJ_LIN_SOLVER', 'DISCADJ_LIN_PREC'))
    if get('KIND_INCOMP_SYSTEM') == 'PRESSURE_BASED' and str(get('SOLVER')).startswith('INC_'):
        pairs.append(('POISSON_LINEAR_SOLVER', 'POISSON_LINEAR_SOLVER_PREC'))
    for solver_key, prec_key in pairs:
        solver = get(solver_key)
        prec = get(prec_key)
        if solver in RESTART_LIMITS:
            selected.add(FREQUENCY)
        if solver == 'FGCRODR':
            selected.add(DEFLATION)
        if solver == 'SMOOTHER':
            selected.add(RELAXATION)
        if solver in DIRECT_FACTORS:
            selected.update(PASTIX)
        elif prec in (*DIRECT_FACTORS, 'PASTIX_ILU'):
            selected.update(PASTIX)
            if prec == 'PASTIX_ILU':
                selected.add(FILL)
    if get('LINEAR_SOLVER_INNER') == 'SMOOTHER':
        selected.add(RELAXATION)
    if get('NEWTON_KRYLOV'):
        params = get('NEWTON_KRYLOV_IPARAM') or ()
        if len(params) > 3 and params[3] > 0:
            selected.update((FREQUENCY, DEFLATION))
        # Multizone discrete adjoints supply their own subspace size.
        if case.zone_scopes() and get('MATH_PROBLEM') == 'DISCRETE_ADJOINT':
            selected.add(DEFLATION)
    return selected


def restrict(case, active):
    selected = {scope: _selected(case, scope) for scope in active}
    for zone in case.zone_scopes():
        selected['master'].update(selected[zone].difference(case.keys(zone)))
    for scope, keys in active.items():
        keys.difference_update(FIELDS - selected[scope])


def audit(case, scope):
    """Check the known implicit primary solve only. Other systems use different budgets."""
    def get(key):
        return case.get(key, scope).value

    errors, notes = [], []
    if _selected(case, scope) & PASTIX:
        notes.append('PaStiX requires a compatible SU2 build. The tested WSL 8.6.0 binary lacks '
                     'HAVE_PASTIX. Verify your executable or choose a different linear solver and preconditioner.')
    solver = get('LINEAR_SOLVER')
    if (solver not in RESTART_LIMITS or get('MATH_PROBLEM') != 'DIRECT' or get('NEWTON_KRYLOV')
            or get('TIME_DISCRE_FLOW') != 'EULER_IMPLICIT' or get('KIND_INCOMP_SYSTEM') == 'PRESSURE_BASED'
            or get('SOLVER') not in ('EULER', 'NAVIER_STOKES', 'RANS', 'INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS')):
        return errors, notes
    budget, frequency = get('LINEAR_SOLVER_ITER'), get(FREQUENCY)
    if not isinstance(budget, int) or not isinstance(frequency, int):
        return errors, notes  # malformed input is reported by the typed parser
    size = int(min(budget, frequency))
    limit = RESTART_LIMITS[solver]
    if not 1 <= size <= limit:
        errors.append(f'{solver} needs an effective restart size from 1 to {limit}. '
                      f'The smaller of {FREQUENCY} and LINEAR_SOLVER_ITER is {size}.')
    elif solver == 'FGCRODR':
        requested = get(DEFLATION)
        if isinstance(requested, int):
            effective = min(requested, size - 1)
            if requested > effective:
                notes.append(f'The solver caps {DEFLATION} at {effective} for restart size {size}.')
            if (get('SOLVER') == 'EULER' and budget == 5 and size == 3 and effective == 2
                    and get('LINEAR_SOLVER_PREC') == 'JACOBI' and get('LINEAR_SOLVER_INNER') == 'NONE'):
                notes.append('The tested Euler case stopped abnormally with FGCRODR, '
                             'Jacobi, 5 iterations, restart 3 and 2 effective deflation vectors. '
                             'One deflation vector succeeded in that case.')
    return errors, notes
