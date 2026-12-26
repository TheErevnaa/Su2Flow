"""Project the 8.6 method selector without changing imported tokens or defaults."""
from core.su2model.navigation import value_status
from .field_values import displayed_scheme
from .operating import initialization, unavailable, TABULATED


def selection(session, key, scope, value):
    spec = session.schema.get(key)
    case = session.case
    raw = value.raw or ''
    token = value.value if isinstance(value.value, str) else raw
    display = displayed_scheme(key, token)
    invalid = next((d.message for d in value.diagnostics if d.severity == 'error'), None)
    invalid = invalid or unavailable(case,scope,key).get(display)
    resolved = None
    reason = ''
    if key in ('FLUID_MODEL', 'INIT_OPTION_INC') and case.get('SOLVER', scope).value in (
            'INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS'):
        density = case.get('INC_DENSITY_MODEL', scope).value
        if key == 'FLUID_MODEL' and density in ('CONSTANT', 'BOUSSINESQ'):
            resolved = 'CONSTANT_DENSITY'
            reason = f'The solver uses CONSTANT_DENSITY with INC_DENSITY_MODEL = {density}.'
        elif key == 'INIT_OPTION_INC' and density == 'FLAMELET':
            return dict(kind='inactive', display=display if value.is_set else '',
                        reason=TABULATED, effective=None, selectable=False)
        elif key == 'INIT_OPTION_INC' and not value.is_set:
            resolved = initialization(case, scope)
            reason = f'The solver defaults to {resolved} for the current fluid model.'
    if invalid:
        resolved, reason = None, ''
    elif display != raw and not resolved:
        reason = f'The solver uses {display}. The configuration keeps {raw} until you change the method.'
        resolved = display
    elif resolved and not value.is_set:
        display = resolved
    status = value_status(spec, display, case, scope, session.nav.definitions)
    kind = 'offered'
    if not display:
        kind = 'unset'
    elif invalid or not status.offered:
        if value.is_set:
            kind = 'retained'
            detail = (invalid or status.reason).rstrip('.')
            message = f'Kept from the file. {detail}. Choose an available option to replace it.'
        else:
            kind = 'unset'
            message = 'Choose an option. The solver has no usable default here.' + (f' {invalid}' if invalid else '')
            display = ''
        reason = ' '.join(filter(None, [reason, message]))
    elif resolved:
        kind = 'resolved'
    return dict(kind=kind, display=display, reason=reason,
                effective=resolved, selectable=kind in ('offered', 'resolved'))

