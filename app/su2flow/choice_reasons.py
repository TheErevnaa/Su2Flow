"""The choices of a list that do not fit the case, each with the reason. The lists show them in grey."""
from .plain_names import name

NEEDS = {'is_incompressible': 'needs incompressible flow', 'is_comp_fv': 'needs compressible flow',
         'is_nemo': 'needs a non-equilibrium solver', 'is_viscous': 'needs viscous flow',
         'is_fem_dg': 'needs the finite element flow solver'}
OWN = {('DIFFUSIVITY_MODEL', 'FLAMELET'): 'needs the flamelet fluid model',
       ('DIFFUSIVITY_MODEL', 'CANTERA'): 'needs the Cantera fluid model'}


def _lower(text):
    return text[:1].lower() + text[1:]


def reason(predicate, definitions):
    """Plain words for one condition under which the generator offers a value."""
    if 'ref' in predicate:
        return NEEDS.get(predicate['ref'])
    for how in ('any', 'all'):
        if how in predicate:
            parts = [reason(part, definitions) for part in predicate[how]]
            if not all(parts):
                return None
            return (' or ' if how == 'any' else ' and ').join(dict.fromkeys(parts))
    if 'eq' in predicate:
        key, value = predicate['eq']
        return 'needs ' + _lower(name(key, value))
    if 'ne' in predicate:
        key, value = predicate['ne']
        if key == 'GEOMETRIC_CONDITIONS':
            return 'needs small deformations'
        return 'not with ' + _lower(name(key, value))
    inner = predicate.get('not', {}).get('in')
    if inner:
        key, values = inner
        return 'not with ' + ' or '.join(_lower(name(key, v)) for v in values)
    return None


def unfit(session, key, scope, offered):
    """{value: reason} for the values of ``key`` that the list does not offer, in the order of SU2."""
    spec = session.schema.get(key)
    if spec.type != 'enum':
        return {}
    from .boundary_names import shown
    from .operating import unavailable
    blocked = unavailable(session.case, scope, key) or {}
    found = {}
    for value in spec.allowed_values or ():
        if value in offered or value in (spec.values_hidden or ()):
            continue
        why = OWN.get((key, value))
        if not why and value in blocked:
            why = shown(blocked[value])
        if not why:
            why = reason((spec.values_when or {}).get(value, {}), session.nav.definitions)
        found[value] = why or 'does not fit the other settings'
    return found
