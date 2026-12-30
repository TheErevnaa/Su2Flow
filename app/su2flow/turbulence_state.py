"""Turbulence of an inlet and of the free stream without the window: what the case holds, and the check before a run."""
from . import boundary_form as form, given_values, turbulence_math as maths
from .turbulence import INTENSITY, NU, RATIO

KEY, TOPIC, STREAM = 'MARKER_INLET_TURBULENT', 'turbulence', 'stream_turbulence'
SOLVER, METHODS = maths.SOLVER, maths.METHODS
KEYS = {'SST': (INTENSITY, RATIO), 'SA': (NU,)}


def model_of(case, scope):
    """SST, SA or None: the finite volume solvers with a turbulence model."""
    model = case.get('KIND_TURB_MODEL', scope).value
    return model if case.get('SOLVER', scope).value in ('RANS', 'INC_RANS') and model in METHODS else None


def reader(case, scope, over=None):
    over = over or {}
    return lambda key: over[key] if key in over else case.get(key, scope).value


def by_density(case, scope):
    from .operating import initialization
    return initialization(case, scope) == 'DENSITY_INIT'


def inches(case, scope):
    return case.get('SYSTEM_MEASUREMENTS', scope).value == 'US'


def bcm(case, scope):
    return 'BCM' in (case.get('SA_OPTIONS', scope).value or ())


def transition(case, scope):
    """CTransLMSolver.cpp 111 and turb_sources.hpp 310 read the intensity of the free stream beside the factor of SA."""
    return case.get('KIND_TRANS_MODEL', scope).value not in (None, 'NONE') or bcm(case, scope)


def number(text):
    try:
        return form.number('', text)
    except ValueError:
        return None


def inlet_flow(case, scope, kind, choice, texts):
    return maths.inlet_flow(reader(case, scope), by_density(case, scope), kind, choice, [number(str(t)) for t in texts],
                            case.mesh_dimension(scope))


def stored_type(session, scope, marker, owner):
    """The type of an incompressible inlet. The window has no box for it when the inlet stands in the list for the whole case."""
    field = next(name for name, (key, _) in form.ALIGNED.items() if key == 'INC_INLET_TYPE')
    return next((str(found[field]) for place in (scope, owner)
                 if (found := form.condition(session, place, marker)[1] or {}).get(field)), None)


def stored_flow(session, scope, marker):
    """The state of an inlet as the case holds it."""
    owner, values = form.condition(session, scope, marker)
    kind = (values or {}).get('kind')
    if kind not in ('inlet', 'supersonic_inlet'):
        return maths.Flow(missing='Set an inlet condition first.')
    row = form.row(session, owner, form.KIND_BY_NAME[kind].key, marker)[1]
    choice = form.aligned(session, owner, kind)
    return inlet_flow(session.case, scope, kind, values.get(choice[0]) if choice else stored_type(session, scope, marker, owner), row[1:])


def stream_flow(case, scope, speed=None, over=None):
    return maths.stream_flow(reader(case, scope, over), by_density(case, scope), speed, case.mesh_dimension(scope))


def label(name, us=False):
    text, *units = maths.VALUES[name]
    unit = units[us]
    return f'{text} ({unit})' if unit else text


def words(model, inputs, us=False):
    """The inputs in one phrase, such as Intensity and hydraulic diameter, 5 % and 0.1 m."""
    title, names = METHODS[model][inputs['method']]
    values = ' and '.join(' '.join(filter(None, (str(inputs[n]), maths.VALUES[n][1+us]))) for n in names)
    return title[0].lower()+title[1:]+(', '+values if values else '')


def numbers_of(model, inputs, flow, us):
    """The numbers of SU2 for remembered or given inputs, as texts."""
    values = {name: float(value) for name, value in inputs.items() if name != 'method'}
    return [maths.text(v) for v in maths.convert(model, inputs['method'], values, flow, us)]


def near(one, two):
    return len(one) == len(two) and all(abs(float(a)-float(b)) <= 1e-6*abs(float(b)) for a, b in zip(one, two))


def remembered(case, scope, marker, topic, model, texts):
    """The inputs behind these numbers, or None. The free stream belongs to the zone, whichever boundary showed it."""
    texts = [str(getattr(t, 'text', t)) for t in texts]
    if not texts:
        return None
    if topic == STREAM:
        found = next((row['inputs'] for _, row in given_values.lines(case, scope)
                      if row['topic'] == STREAM and given_values.same(row['result'], texts)), None)
    else:
        found = given_values.read(case, scope, marker, topic, texts)
    names = METHODS[model].get((found or {}).get('method'), ('', None))[1]
    if names is None or set(found)-{'method'} != set(names) or any(number(str(found[n])) is None for n in names):
        return None                             # another model, or a line that somebody changed
    return found


def checks(session):
    """Numbers that no longer follow from what the user gave, because the flow changed somewhere else."""
    from .inlet_built_state import from_file
    case, found = session.case, []
    for scope in case.zone_scopes() or ['master']:
        model, us = model_of(case, scope), inches(case, scope)
        if model is None:
            continue
        rows = []
        for marker in dict.fromkeys(row['marker'] for place in dict.fromkeys((scope, 'master'))
                                    for _, row in given_values.lines(case, place) if row['topic'] == TOPIC):
            owner, values = form.condition(session, scope, marker)
            if (values or {}).get('kind') not in ('inlet', 'supersonic_inlet') or from_file(case, scope, values['kind']):
                continue
            texts = form.row(session, scope, KEY, marker)[1][1:]
            rows.append((f'Inlet {marker}', remembered(case, owner, marker, TOPIC, model, texts), texts,
                         lambda marker=marker: stored_flow(session, scope, marker)))
        texts = [case.get(key, scope).value for key in KEYS[model]]
        for place in dict.fromkeys((scope, 'master')):
            rows.append(('Free stream', remembered(case, place, '', STREAM, model, texts), texts, lambda: stream_flow(case, scope)))
        for name, inputs, texts, flow in rows:
            if not inputs:
                continue
            try:
                same = near(numbers_of(model, inputs, flow(), us), texts)
            except ValueError:
                same = False
            if not same:
                found.append(('warning', f'{name}: the turbulence was given as {words(model, inputs, us)}. The velocity, density or '
                              'viscosity changed later, so the stored numbers no longer agree with it. Choose this method again '
                              'under Turbulence given as.'))
    return list(dict.fromkeys(found))
