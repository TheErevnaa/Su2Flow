"""SU2 8.6.0 consumers of nearfield and buffet monitoring settings."""

AREA = frozenset(('EA_INT_LIMIT', 'EA_SCALE_FACTOR', 'FIX_AZIMUTHAL_LINE'))
BUFFET = frozenset(('BUFFET_K', 'BUFFET_LAMBDA'))
FIELDS = AREA | BUFFET
VISCOUS = ('NAVIER_STOKES', 'RANS')


def guidance(key):
    if key in AREA:
        return ('\nEnable EQUIV_AREA with EULER, NAVIER_STOKES or RANS. '
                'The azimuth correction is for a 3D nearfield cylinder.')
    if key in BUFFET:
        return '\nThe buffet sensor uses NAVIER_STOKES or RANS with monitored viscous walls.'
    return ''


def restrict(case, active):
    """A master input remains useful when at least one zone inherits it."""
    selected = {scope: set() for scope in active}
    for scope, enabled in selected.items():
        solver = case.get('SOLVER', scope).value
        # CNSSolver::Buffet_Monitoring is independent of the design objective.
        if solver in VISCOUS:
            enabled.update(BUFFET)
        # Only CFlowCompOutput calls SetNearfieldInverseDesign. Drag weighting
        # in CAdjEulerSolver has a different condition and stays independent.
        if (solver == 'EULER' or solver in VISCOUS) and case.get('EQUIV_AREA', scope).value:
            enabled.update(AREA)
    for zone in case.zone_scopes():
        selected['master'].update(selected[zone].difference(case.keys(zone)))
    for scope, keys in active.items():
        keys.difference_update(FIELDS - selected[scope])

