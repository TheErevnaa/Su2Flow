"""Continue a steady run with several zones from the restart file that every zone has saved.

SU2 8.6.0 gives each zone its own file, SOLUTION_FILENAME with the number of the zone (CConfig::GetFilename,
CConfig.cpp 9004-9013), and loads it for each zone on its own (CDriver::RestartSolver). A zone takes a value from the
main configuration only where it has none itself, so the names are set in every zone.
"""
from copy import deepcopy
import json
from pathlib import Path

INPUT = 'su2_previous'
SAME = ('SOLVER', 'KIND_TURB_MODEL', 'KIND_TRANS_MODEL', 'KIND_SCALAR_MODEL', 'INC_ENERGY_EQUATION')


def saved(folder, report):
    """The restart file of each zone, in the order of the zones. ValueError says which one is missing."""
    from .job_files import is_output
    from .output_names import restart_stem
    from .run_times import complete
    names = report.get('zone_restarts')
    if report.get('mode') != 'direct' or report.get('time_domain') or report.get('time_frames') or not isinstance(names, list) or len(names) < 2:
        raise ValueError('The last run has no restart files of several steady zones.')
    numbered = report.get('zone_numbered') or [True]*len(names)
    out = []
    for i, name in enumerate(names):
        stem = restart_stem(name)+(f'_{i}' if numbered[i] else '')
        found = [folder/(stem+ext) for ext in ('.dat', '.csv')]
        found = [path for path in found if is_output(folder, report, path)]
        if len(found) != 1:
            raise ValueError(f'Zone {i+1} of the last run has no restart file {stem}.dat or {stem}.csv. '
                             'Add RESTART to its output files.' if not found else
                             f'Zone {i+1} of the last run has two restart files, {stem}.dat and {stem}.csv.')
        if not complete(found[0]):
            raise ValueError(f'The restart file {found[0].name} of the last run is not complete.')
        out.append(found[0])
    if len(set(out)) != len(out):
        raise ValueError('Zones of the last run share one restart file. Set MULTIZONE_ADAPT_FILENAME= YES.')
    return out


def hint(case, found):
    """(files, problem) for the button and the plan. ``found`` is the last run with zones: folder, record, results."""
    if not found:
        return None, ''
    try:
        files = saved(*found[:2])
        if len(files) != len(case.zone_scopes()):
            raise ValueError('The number of zones changed after the last run.')
        return files, ''
    except (ValueError, OSError) as exc:
        return None, str(exc)


def continuation(session, project, raw, found):
    """A copy of the session that starts from the saved files, and those files under the names that SU2 opens."""
    from .job_files import matching_zones
    from .model import Session
    from .package_checks import restart_names
    from .run_volumes import run_case
    case = session.case
    files, problem = hint(case, found)
    if not files:
        raise ValueError(problem or 'No restart files of a run with zones in this project session.')
    folder, report = found[:2]
    base = Path(project).resolve()/'SU2Runs'
    if folder.is_symlink() or base.is_symlink() or folder.resolve().parent != base:
        raise ValueError('Continue requires a run of this project.')
    if raw is None or not matching_zones(report, raw):
        raise ValueError('Continue requires the same loaded mesh.')
    before, zones = run_case(folder, report), case.zone_scopes()
    if len(before.zone_scopes()) != len(zones):
        raise ValueError('The number of zones changed after the last run.')
    for i, (old, new) in enumerate(zip(before.zone_scopes(), zones)):
        for key in SAME:
            if before.get(key, old).value != case.get(key, new).value:
                raise ValueError(f'{key} of zone {i+1} changed after the last run. Its saved file does not fit. '
                                 'Start a fresh run.')
    clone = Session()
    clone.replace(deepcopy(case, {id(case.table): case.table}))
    rows = []
    for i, (scope, path) in enumerate(zip(zones, files)):
        alone = case.get('MULTIZONE_ADAPT_FILENAME', scope).value is False
        rows += [dict(key=key, value=value, scope=scope, raw=True) for key, value in (
            ('RESTART_SOL', 'YES'), ('SOLUTION_FILENAME', INPUT+(f'_zone{i}' if alone else '')),
            ('READ_BINARY_RESTART', 'YES' if path.suffix == '.dat' else 'NO'))]
    clone.apply_fields(rows)
    inputs = {}
    for scope, path in zip(clone.case.zone_scopes(), files):
        name, = restart_names(clone.case, scope)
        inputs[name] = path
    return clone, inputs


# ------------------------------------------------------------------ runs in time
# SU2 reads one saved step for a first-order scheme and two for a second-order one, in flow zones and in heat zones
# (CDriver::RestartSolver, CFVMFlowSolverBase.inl 960, CHeatSolver.cpp 959-964). A structure reads one, with its
# displacement, velocity and acceleration. Moving meshes also need motion_restart.py. A single zone goes on in the same
# way when transient_restart.py has no checkpoint for it: moving meshes, structures, heat, moving frames and walls.
FLOW = ('EULER', 'NAVIER_STOKES', 'RANS', 'INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS')
CONTEXT = ('TIME_ITER', 'MAX_TIME', 'RESTART_ITER', 'RESTART_SOL', 'SOLUTION_FILENAME', 'READ_BINARY_RESTART',
           'OUTPUT_WRT_FREQ', 'HISTORY_OUTPUT', 'WINDOW_START_ITER')


def scopes_of(case):
    return case.zone_scopes() or ('master',)


def levels(case):
    """What the record of a run in time needs, or None when nothing of it can be kept for later.

    With ``refused`` a stop still keeps the last step, but the run cannot go on. The text says why."""
    from .motion_restart import refusal
    from .staging import portable
    from .step_save import orders
    found, scopes = orders(case), scopes_of(case)
    get = lambda key, scope: case.get(key, scope).value
    if (not found or not float(case.get('TIME_STEP').value or 0) > 0 or get('FIXED_CL_MODE', 'master')
            or any(get('SOLVER', s) not in (*FLOW, 'HEAT_EQUATION', 'ELASTICITY') or 'RESTART' not in (get('OUTPUT_FILES', s) or ())
                   or len(scopes) > 1 and get('MULTIZONE_ADAPT_FILENAME', s) is False for s in scopes)):
        return None
    out = dict(order=max(found.values()), levels=list(found.values()),
               restarts=[portable(get('RESTART_FILENAME', s) or 'restart') for s in scopes])
    if not case.zone_scopes():
        out['single'] = True
    problem = next((text for s in scopes if (text := refusal(case, s))), '')
    if float(case.get('UNST_CFL_NUMBER').value or 0):
        problem = 'SU2 calculates the time step of this run from UNST_CFL_NUMBER. Continue needs a fixed TIME_STEP.'
    return dict(out, refused=problem) if problem else out


def saved_steps(folder, report):
    """(number of steps, {zone: [files, oldest first]}) of the newest time that every zone has saved as a whole."""
    from .job_files import is_output
    from .output_names import restart_stem
    from .run_times import complete
    spec = report.get('zone_steps')
    if not isinstance(spec, dict) or spec.get('order') not in (1, 2) or report.get('mode') != 'direct':
        raise ValueError('A run in time can be continued with a fixed time step, dual time stepping in every flow and heat zone '
                         'and RESTART among the output files. Runs of older versions of SU2Flow with moving parts have no '
                         'record for it.')
    if report.get('aeroelastic') and _unset(folder):
        raise ValueError('That run did not get the pitch and plunge of the run before it, so its results cannot be continued.')
    names, found = spec['restarts'], []
    counts = spec.get('levels') or [spec['order']]*len(names)
    for i, name in enumerate(names):
        base = folder/(restart_stem(name)+('' if spec.get('single') else f'_{i}'))
        rows = {}
        for path in base.parent.glob(base.name.replace('[', '[[]')+'_*.dat'):
            number = path.stem[len(base.name)+1:]
            if number.isdigit() and len(number) >= 5 and is_output(folder, report, path):
                rows[int(number)] = path
        found.append(rows)
    for last in sorted(set.intersection(*(set(rows) for rows in found)), reverse=True)[:4]:
        wanted = [[last-k for k in range(count-1, -1, -1)] for count in counts]
        if all(n in rows and complete(rows[n]) for rows, steps in zip(found, wanted) for n in steps):
            return last+1, {i: [rows[n] for n in steps] for i, (rows, steps) in enumerate(zip(found, wanted))}
    raise ValueError('SU2 had not written enough time steps to continue.')


def _unset(folder):
    try:
        status = json.loads((folder/'run-status.json').read_text(encoding='utf8'))
        return (status.get('diagnostic') or {}).get('code') == 'aeroelastic_state'
    except (OSError, ValueError, AttributeError):
        return False


def _older(folder, report, index):
    """{step: file} of the whole restart files of one zone."""
    from .job_files import is_output
    from .output_names import restart_stem
    from .run_times import complete
    spec = report['zone_steps']
    base = folder/(restart_stem(spec['restarts'][index])+('' if spec.get('single') else f'_{index}'))
    found = {path.stem[len(base.name)+1:]: path for path in base.parent.glob(base.name.replace('[', '[[]')+'_*.dat')}
    return {int(n): path for n, path in found.items() if n.isdigit() and len(n) >= 5 and is_output(folder, report, path) and complete(path)}


def stopped_whole(folder, report):
    """Time steps of a stopped run that its files hold as a whole, or None."""
    try:
        return saved_steps(folder, report)[0] if report.get('zone_steps') else None
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        return None


def time_hint(case, found):
    """(steps, problem) for the button and the plan."""
    if not found:
        return None, ''
    try:
        spec = found[1].get('zone_steps') or {}
        if len(spec.get('restarts', scopes_of(case))) != len(scopes_of(case)):
            raise ValueError('The number of zones changed after the last run.')
        if spec.get('refused'):
            raise ValueError(spec['refused'])
        return saved_steps(*found[:2])[0], ''
    except (ValueError, OSError) as exc:
        return None, str(exc)


def last_run(job, case):
    """The run that Continue uses in time, or None for a single zone that transient_restart.py continues."""
    found = getattr(job, 'time_last', None)
    if case.zone_scopes():
        return found or job.zone_last
    series = job.series_last
    if job.checkpoint_problem or series and 'checkpoint_spec' in series[1]:
        return None
    return found or (series if series and 'motion_series' in series[1] else None)


def _settings(texts, also=()):
    """The lines of each configuration without comments and without what a continuation may change."""
    from .motion_restart import CENTRES
    out = []
    for text in texts:
        rows = [line.strip() for line in text.lstrip('\ufeff').splitlines()]
        out.append([row for row in rows if row and not row.startswith('%')
                    and row.partition('=')[0].strip().upper() not in (*CONTEXT, *CENTRES, *also)])
    return out


def _differences(case):
    """What SU2 itself does not take up again exactly."""
    from .motion_inputs import still_beside_moving
    from .step_save import orders
    zones, out = case.zone_scopes(), []
    kinds = {case.get('SOLVER', s).value for s in zones}
    if 'ELASTICITY' in kinds and any(orders(case)[s] == 2 and case.get('DEFORM_MESH', s).value for s in zones):
        out.append('SU2 does not read the older cell volumes of a fluid-structure run (CMeshSolver.cpp 839). With the second-order time '
                   'scheme the continued run can differ slightly from one without a stop. The first-order scheme has no difference.')
    if any(still_beside_moving(case, s) for s in zones):
        out.append('A zone at rest touches a moving zone. SU2 takes the interface weights of that zone anew at the start only, so the '
                   'continued run differs a little from one without a stop. RIGID_MOTION with zero rates in that zone avoids it.')
    return out


def _meshes(raw, count):
    """The outline of the mesh of each zone. Zones in one file have the same dimension."""
    from .motion_restart import outline
    from .zone_meshes import combined, unpack
    if combined(raw):
        return [outline(data) for data in unpack(raw).values()]
    return [outline(raw)]*count


def time_continuation(session, project, raw, found, source, params):
    """The frozen input of a run that goes on from the last whole time step of every zone."""
    from core.source_store import digest_of
    from . import aeroelastic_restart
    from .job_files import freeze, is_mesh_of, matching_zones
    from .zone_meshes import combined, unpack
    from .motion_restart import centres, moved, positions
    from .package_checks import old_geometry
    from .model import Session
    from .run_volumes import run_case
    case = session.case
    steps, problem = time_hint(case, found)
    if not steps:
        raise ValueError(problem or 'No saved run in time in this project session.')
    folder, report = found[:2]
    base = Path(project).resolve()/'SU2Runs'
    if folder.is_symlink() or base.is_symlink() or folder.resolve().parent != base:
        raise ValueError('Continue requires a run of this project.')
    if raw is None or not (matching_zones(report, raw) if case.zone_scopes() else is_mesh_of(report, digest_of(raw))):
        raise ValueError('Continue requires the same loaded mesh.')
    if case.get('RESTART_SOL').value or any(case.get('RESTART_SOL', s).value for s in case.zone_scopes()):
        raise ValueError('This case already starts from a file. Set RESTART_SOL= NO to continue the last run.')
    total = int(case.get('TIME_ITER').value)
    if total <= steps:
        raise ValueError(f'Increase TIME_ITER to a total greater than {steps} before continuing.')
    if float(case.get('MAX_TIME').value) < (total-1)*float(case.get('TIME_STEP').value):
        raise ValueError('Increase MAX_TIME to cover the last requested physical step.')
    if case.is_set('WINDOW_START_ITER') and int(case.get('WINDOW_START_ITER').value) < steps:
        raise ValueError(f'Set WINDOW_START_ITER to {steps} or more to continue.')
    before = run_case(folder, report)   # refuses a configuration that was changed in the run folder
    zones, scopes, inputs, rows = case.zone_scopes(), scopes_of(case), {}, []
    # A run that was itself continued began with moved centres. What the user had set is in its record.
    own = [centres(case, scope) for scope in scopes]
    past = report.get('zone_continuation', {}).get('centres') or [centres(before, scope) for scope in scopes_of(before)]
    if own != past:
        raise ValueError('MOTION_ORIGIN, REF_ORIGIN_MOMENT or a SURFACE_ value of the motion changed after the last run. '
                         'Set the old values to continue.')
    begin = int(before.get('RESTART_ITER').value) if before.get('RESTART_SOL', scopes_of(before)[0]).value else 0
    for scope, old, (dimension, order) in zip(scopes, scopes_of(before), _meshes(raw, len(scopes))):
        rows += [dict(key=key, value=value, scope=scope, raw=True)
                 for key, value in moved(before, old, begin, steps, dimension, order, surfaces=not zones).items()]
    sections, states, rates = {}, [], ()
    for i, scope in enumerate(scopes):
        if aeroelastic_restart.used(case, scope):
            mesh = list(unpack(raw).values())[i] if combined(raw) else raw
            past = report.get('zone_continuation', {}).get('sections', {}).get(str(i), [])
            row = aeroelastic_restart.series(case, scope, mesh, _older(folder, report, i), steps, begin, past)
            sections[str(i)] = row
            states.append(aeroelastic_restart.state(case, scope, row))
            texts = aeroelastic_restart.axes_text(case, scope, row[-1])
            if aeroelastic_restart.first_order(case, scope):
                texts.update(aeroelastic_restart.velocity_text(case, scope, row))
                rates = aeroelastic_restart.RATES
            rows += [dict(key=key, value=value, scope=scope, raw=True) for key, value in texts.items()]
    # The one-core build of SU2 loses the names of the grid velocities in a binary file and starts them at zero
    # (CSolver.cpp 3196). An aeroelastic surface moves only after some iterations, so it needs them. Text keeps them.
    text = {scope for scope in scopes if params.get('ranks', 1) == 1 and aeroelastic_restart.used(case, scope)}
    rows += [dict(key='READ_BINARY_RESTART', value='NO', scope=scope, raw=True) for scope in text]
    clone = Session()
    clone.replace(deepcopy(case, {id(case.table): case.table}))
    clone.apply_fields([dict(key=key, value=value, scope=scope, raw=True) for scope in dict.fromkeys(('master', *zones))
                        for key, value in (('RESTART_SOL', 'YES'), ('RESTART_ITER', str(steps)),
                                           ('SOLUTION_FILENAME', INPUT), ('READ_BINARY_RESTART', 'YES'))]+rows)
    for i, paths in saved_steps(folder, report)[1].items():
        tables = case.get('SOLVER', scopes[i]).value in FLOW and old_geometry(case, scopes[i])
        for number, path in zip(range(steps-len(paths), steps), paths):
            name = f'{INPUT}_{number:05d}' if not zones else f'{INPUT}_{i}_{number:05d}'
            inputs[name+'.dat'] = path
            if tables:
                inputs[name+'.csv'] = positions(path, scopes[i] in text)
            if scopes[i] in text:
                del inputs[name+'.dat']
    files = freeze(clone, project, source, raw, inputs, **dict(params, extras=list(inputs)))
    names = report.get('configs') or ['case.cfg']
    if set(names)-set(files.configs) or (_settings([(folder/name).read_text(encoding='utf8') for name in names], rates)
                                         != _settings([files.configs[name].decode('utf8') for name in names], rates)):
        raise ValueError('The setup changed after the last run. Keep the solver, time step and physics to continue.')
    files.report['warnings'] += _differences(case)
    files.report['zone_continuation'] = dict(source=folder.name, restart_iter=steps, centres=own)
    if states:
        files.report['aeroelastic'] = states
        files.report['zone_continuation']['sections'] = sections
    return files

