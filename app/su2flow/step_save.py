"""Keep the newest time steps of a run in time, so that a stop loses no finished step.

SU2 8.6.0 cannot save in the middle of a run in time. Its answer to a stop request (COutput.cpp 1041) ends the inner
iterations of every later step after one, and it goes on. It saves only the steps of OUTPUT_WRT_FREQ
(CFlowOutput::WriteVolumeOutput, CFlowOutput.cpp 4112). With an interval above 1, SU2Flow therefore writes the restart
file of every step in the configuration of the run, and run_su2.py removes those that the interval does not ask for,
except the newest. The project keeps the interval that the user entered, and every other output file keeps it too.
A run without inner iterations (TIME_STEPPING) is left alone: its steps are short, and saving each would slow it down.
"""
from copy import deepcopy

ORDERS = {'DUAL_TIME_STEPPING-1ST_ORDER': 1, 'DUAL_TIME_STEPPING-2ND_ORDER': 2}
RESTARTS = ('RESTART', 'RESTART_ASCII', 'CSV')


def intervals(case, scope='master'):
    """The interval of each output file, as SU2 fills the list up (CConfig.cpp 3744-3771)."""
    count = len(case.get('OUTPUT_FILES', scope).value or ())
    given = [int(n) for n in case.get('OUTPUT_WRT_FREQ', scope).value or ()] if case.is_set('OUTPUT_WRT_FREQ', scope) else []
    given = given or [1]
    return (given+[given[-1]]*count)[:count]


def order_of(case, scope):
    """How many saved steps a zone needs to go on: one for a structure (CDriver.cpp 1167), else those of its scheme."""
    solver = case.get('SOLVER', scope).value
    if case.get('MATH_PROBLEM', scope).value != 'DIRECT' or str(solver).startswith('FEM_'):
        return None
    return 1 if solver == 'ELASTICITY' else ORDERS.get(case.get('TIME_MARCHING', scope).value)


def orders(case):
    """{scope: saved steps} of a run in time, or None. Several zones have their schemes in their own configurations."""
    if not case.get('TIME_DOMAIN').value:
        return None
    out = {scope: order_of(case, scope) for scope in case.zone_scopes() or ('master',)}
    return None if None in out.values() else out


def plan(case):
    """(interval of the restart files, order, {scope: new list of intervals}) or None when nothing has to change."""
    levels = orders(case)
    if not levels:
        return None
    new, found = {}, set()
    for scope in case.zone_scopes() or ('master',):
        steps = intervals(case, scope)
        places = [i for i, name in enumerate(case.get('OUTPUT_FILES', scope).value or ()) if name in RESTARTS]
        found |= {steps[i] for i in places} or {1}
        new[scope] = [1 if i in places else n for i, n in enumerate(steps)]
    if len(found) != 1 or min(found) < 2:       # run_su2.thin keeps one interval for all of them
        return None
    return found.pop(), max(levels.values()), new


def add(session, configs, report):
    """Change the configuration of a direct run, and tell run_su2.py what to keep. Returns the session it was made from."""
    found = plan(session.case) if report['mode'] == 'direct' else None
    if not found:
        return session
    from .model import Session
    from .staging import portable
    every, order, steps = found
    copy = Session()
    copy.replace(deepcopy(session.case, {id(session.case.table): session.case.table}))
    try:
        copy.apply_fields([dict(key='OUTPUT_WRT_FREQ', value='( '+', '.join(map(str, row))+' )', scope=scope, raw=True)
                           for scope, row in steps.items()])
    except ValueError as exc:       # the text of the configuration cannot be changed safely
        report['warnings'].append(f'Stop loses the time steps after the last saved one in this run. {exc}')
        return session
    for scope in steps:
        configs['case.cfg' if scope == 'master' else portable(copy.case.zone_filename(scope))] = copy.case.to_bytes(scope)
    report['step_save'] = dict(every=every, order=order, steps=int(session.case.get('TIME_ITER').value))
    from .aeroelastic_restart import STEPS, used
    if any(used(session.case, scope) for scope in steps):
        report['step_save']['newest'] = STEPS
    return copy


def note(report):
    """The line of the run log."""
    kept = report.get('step_save')
    return (f"The restart file is saved every {kept['every']} time steps, as entered. This run also keeps the newest "
            'time steps, so that Stop loses no finished step.') if kept else ''


def ends_with_a_step(case):
    """Whether every zone writes a restart file in every time step, so that a stop can wait for the running step."""
    if not orders(case):
        return False
    for scope in case.zone_scopes() or ('master',):
        outputs = list(case.get('OUTPUT_FILES', scope).value or ())
        steps = intervals(case, scope)
        if not any(name in RESTARTS and steps[i] == 1 for i, name in enumerate(outputs)):
            return False
    return True
