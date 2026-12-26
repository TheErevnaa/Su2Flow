"""Manual fixed planes in SU2 8.6.0 CSurfaceMovement."""
FIELDS = frozenset(('FFD_FIX_I', 'FFD_FIX_J', 'FFD_FIX_K'))


def guidance(key):
    if key not in FIELDS:
        return ''
    return ('\nChoose USER_INPUT continuity in an active design. Enter one whole number '
            f'per box from 0 through the {key[-1]} degree. A larger index skips that plane '
            'for the box. The solver ignores negative indices.')


def limit(case, key, scope='master'):
    """Highest plane of the boxes the run uses, or the word degree while they are unknown."""
    from .ffd_boxes import plane_limit, polar, sources
    known = [plane_limit(boxes, key[-1], polar(case, scope)) for boxes in sources(case, scope)]
    return max(known) if known else 'degree'


def restrict(case, active):
    from .applicability import restrict as restrict_unconditional
    restrict_unconditional(case, active)
    # CSurfaceMovement.cpp uses these indices only in the USER_INPUT branch.
    enabled = {scope: set() for scope in active}
    for scope, keys in active.items():
        if ('FFD_CONTINUITY' in keys
                and case.get('FFD_CONTINUITY', scope).value == 'USER_INPUT'):
            enabled[scope].update(FIELDS)
    for zone in case.zone_scopes():
        enabled['master'].update(enabled[zone].difference(case.keys(zone)))
    for scope, keys in active.items():
        keys.difference_update(FIELDS - enabled[scope])
