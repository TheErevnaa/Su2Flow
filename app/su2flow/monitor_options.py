"""Three options that every monitor can have: a time average, stopping the run, and an average over the last iterations.

SU2 8.6.0, COutput.cpp: 1990-1999 (TAVG_<name>, in a time-dependent run, for each coefficient), 936-1040 (the run stops
when every name of CONV_FIELD has settled: a residual below CONV_RESIDUAL_MINVAL, a coefficient by CONV_CAUCHY_EPS over
CONV_CAUCHY_ELEMS iterations; any other value never settles), 1981-1991 and 2016-2026 (CONV_WINDOW_FIELD, the same for the
time averages of a time-dependent run, with WINDOW_CAUCHY_CRIT). The third option is not SU2's: the program draws it.
"""
from . import plot_choice
from .output_choices import COMPRESSIBLE, INCOMPRESSIBLE, NEMO, family

OPTIONS = ('time_average', 'stop', 'average_over')
TIME = 'TAVG_'
STEADY, WINDOW = 'CONV_FIELD', 'CONV_WINDOW_FIELD'


def timed(case, scope):
    return bool(case.get('TIME_DOMAIN', scope).value or case.get('TIME_DOMAIN', 'master').value)


def stop_key(case, scope):
    return WINDOW if timed(case, scope) else STEADY


def listed(case, scope, key):
    held = case.get(key, scope)
    return [str(k) for k in held.value or ()] if held.is_set and isinstance(held.value, (tuple, list)) else []


def default(case, scope):
    """The names that SU2 checks when CONV_FIELD is not set."""
    solver = case.get('SOLVER', scope).value
    if solver in INCOMPRESSIBLE:            # CFlowIncOutput.cpp 99-103
        return ['RMS_VELOCITY-X' if str(case.get('KIND_INCOMP_SYSTEM', scope).value or '') == 'PRESSURE_BASED' else 'RMS_PRESSURE']
    if solver in NEMO:
        return ['RMS_DENSITY_0']
    if solver in COMPRESSIBLE or str(solver).startswith('FEM_'):
        return ['RMS_DENSITY']
    if solver == 'HEAT_EQUATION':
        return ['RMS_TEMPERATURE']
    if solver == 'ELASTICITY':              # CElasticityOutput.cpp 94-97
        return ['RMS_UTOL' if case.get('GEOMETRIC_CONDITIONS', scope).value == 'LARGE_DEFORMATIONS' else 'RMS_DISP_X']
    return []


def names(kind, values, shown=()):
    """The history names of a monitor that settle and have a time average."""
    from .monitor_kinds import KINDS, settles
    return [v for v in values if settles(kind, v)] if kind in KINDS else list(shown)


def state(case, scope, ident, own_names, off=None):
    """What the three options are for a monitor with these names."""
    entries = [k for _, k in off['history']] if off else listed(case, scope, 'HISTORY_OUTPUT') \
        if 'HISTORY_OUTPUT' in case.keys(scope) else []
    key = stop_key(case, scope)
    held = {k.removeprefix(TIME) for k in listed(case, scope, key)} if key == STEADY or \
        case.get('WINDOW_CAUCHY_CRIT', scope).value else set()
    return dict(time_average=any(TIME+n in entries for n in own_names), stop=[n for n in own_names if n in held],
                average_over=plot_choice.average(case, scope, ident))


def refusal(case, scope, option, kind, own_names=('x',)):
    """Why an option is not possible here, in words, or ''."""
    from .monitor_kinds import zoned
    if option == 'average_over':
        return ''
    if family(case, scope).startswith('adjoint'):
        return 'An adjoint run does not calculate this value.'
    if not own_names:
        return 'The solver writes these values for information only. They have no time average and cannot stop a run.'
    if option == 'time_average':
        return '' if timed(case, scope) else 'A steady run has no time average. Use Average over the last iterations.'
    return ('With several zones the solver checks the residuals of the whole case. A single value cannot stop the run.'
            if zoned(case, scope) else '')


def words(case, scope, more=()):
    """When the run stops, in one sentence, with the limits that are in force."""
    key = stop_key(case, scope)
    held = [k.removeprefix(TIME) for k in listed(case, scope, key)] or (default(case, scope) if key == STEADY else [])
    held = list(dict.fromkeys([*held, *more]))
    if not held:
        return ''
    size, count = ('CONV_CAUCHY_EPS', 'CONV_CAUCHY_ELEMS') if key == STEADY else \
        ('CONV_WINDOW_CAUCHY_EPS', 'CONV_WINDOW_CAUCHY_ELEMS')
    from .output_choices import suggestions
    from .monitor_kinds import KINDS, offered
    plain = {**suggestions(case, scope, 'HISTORY_OUTPUT'), **{v.name: v.words for k in KINDS for v in offered(case, scope, k)}}
    try:
        limit = f"{float(case.get(size, scope).value):g} over {int(case.get(count, scope).value)} " \
                f"{'iterations' if key == STEADY else 'time steps'}"
    except (TypeError, ValueError):
        limit = 'the limit of the case'
    text = 'The run stops when all of these have settled: '+', '.join(plain.get(k, k) for k in held)+'.'
    return text+f" A value has settled when it changes by less than {limit}. The limits are on the page Numerical Conditions."


def check(case, scope, kind, own_names, spec):
    """The given options with their types proved."""
    given = {k: spec.get(k) for k in OPTIONS}
    if given['time_average'] is not None and type(given['time_average']) is not bool:
        raise ValueError('time_average is true or false.')
    count = given['average_over']
    if count is not None and (type(count) is not int or count < 0 or count == 1 or count > 1000000):
        raise ValueError('average_over is a number of iterations from 2, or 0 for none.')
    stop = given['stop']
    if stop is not None:
        if stop is True:
            stop = given['stop'] = own_names[:1]
        elif stop is False:
            stop = given['stop'] = []
        if not isinstance(stop, list) or any(n not in own_names for n in stop) or len(set(stop)) != len(stop):
            raise ValueError('stop is a list of the values of this monitor that settle: '+(', '.join(own_names) or 'none')+'.')
    for name in ('time_average', 'stop'):
        if given[name] and (why := refusal(case, scope, name, kind, own_names)):
            raise ValueError(why)
    return given


def averages(entries, before, now, on):
    """The history list with the time averages of a monitor. ``before`` and ``now`` are its names, on may be None."""
    old, wanted = {TIME+n for n in (*before, *now)}, [TIME+n for n in now]
    was = any(k in old for k in entries)
    on = was if on is None else on
    if on and [k for k in entries if k in old] == wanted or not on and not was:
        return entries
    at = next((i for i, k in enumerate(entries) if k in old), len(entries))
    left = [k for k in entries[:at] if k not in old]
    return [*left, *(wanted if on else ()), *(k for k in entries[at:] if k not in old)]


def stop_fields(case, scope, before, now, wanted, renamed=None):
    """The edits of the stop lists. ``wanted`` None keeps the choice, with a new name where the monitor has one."""
    fields, renamed = [], renamed or {}
    for key, front in ((STEADY, ''), (WINDOW, TIME)):
        held = listed(case, scope, key) if key in case.keys(scope) else []
        mine = [front+n for n in (*before, *now)]
        if wanted is None or key != stop_key(case, scope):
            keep = {front+renamed.get(n, n) for n in before if renamed.get(n, n) in now}
            new = [front+renamed.get(k.removeprefix(front), k.removeprefix(front)) if k in mine else k for k in held]
            new = [k for k in new if k not in {front+renamed.get(n, n) for n in before} or k in keep]
        else:
            base = held or listed(case, scope, key) or (default(case, scope) if key == STEADY and wanted else [])
            new = [k for k in base if k not in mine]+[front+n for n in wanted]
        new = list(dict.fromkeys(new))
        if new == held:
            continue
        if not new or key == STEADY and new == default(case, scope):
            fields.append(dict(scope=scope, key=key, unset=True))
        else:
            fields.append(dict(scope=scope, key=key, value='( '+', '.join(new)+' )', raw=True))
        if key == WINDOW and bool(new) != bool(case.get('WINDOW_CAUCHY_CRIT', scope).value):
            fields.append(dict(scope=scope, key='WINDOW_CAUCHY_CRIT', value='YES' if new else 'NO', raw=True))
    return fields
