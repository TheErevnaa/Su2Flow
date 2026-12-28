"""Run and process-count commands of the original shell for local SU2 8.6.0 jobs."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile

from su2flow_ui.coredb.project import Project

from .boundary_names import shown
from . import transient_restart
from .launch_options import CONTRACT as LAUNCH, validate as validate_launch
from .run_status import ordinary_run_file

STOP_WAIT = 7.0         # run.force_stop. The runner lets a steady run write its files without a limit
KILL_WAIT = 1.0
END_WAIT = 5.0
# Answered while desktop edits are pending: they read, or they stop a run.
DIRECT = frozenset({'jobs.list', 'run.force_stop', 'run.kill', 'run.has_restart_time',
                    'parallel.environment.get', 'parallel.environment.check', 'parallel.environment.set',
                    'monitoring.divergence.get', 'monitoring.metrics.get', 'monitoring.solve.wait',
                    'monitoring.watch.get', 'monitoring.watch.start', 'monitoring.watch.stop',
                    'case.delete_results.plan', 'case.delete_results',
                    'case_tools.time_dirs.plan', 'case_tools.time_dirs.clean',
                    'case_tools.post_processing.plan', 'case_tools.post_processing.clean'})
STOPS = frozenset({'run.force_stop', 'run.kill'})

CONFIRM = dict(type='boolean', nullable=False, required_for_action=True)


def described(result, description, **arguments):
    """Attach the argument and result descriptions that the catalogue reads."""
    def attach(fn):
        fn._su2_contract = arguments
        fn._su2_result = dict(type=result, description=description)
        return fn
    return attach


def confirmed(value, action):
    if value is not True:
        raise ValueError(f'Set confirm=true to {action}.')


# ------------------------------------------------------------------ process count
def project_ranks(mode='direct'):
    """The stored process count for a solver run. A configuration check uses one rank."""
    return max(1, int(Project.instance().np)) if mode != 'check' and Project.loaded() else 1


def environment():
    from su2flow_ui.coredb.app_settings import AppSettings, coreLimitLabel
    if not Project.loaded():
        raise ValueError('Open a project first.')
    project = Project.instance()
    return dict(np=int(project.np), mode='serial' if project.np == 1 else 'local_mpi',
                project_np=int(project.storedNp), max_cores=AppSettings.getMaxCores(),
                max_cores_note=coreLimitLabel(), decomposition='The solver partitions the mesh with ParMETIS at the start.')


def checked_count(np):
    from su2flow_ui.commands.parallel.rules import ParallelInputError, process_count
    if type(np) is not int:
        raise ValueError('np must be a whole number.')
    try:
        return process_count(np)
    except ParallelInputError as exc:
        raise ValueError(str(exc)) from exc


def store_count(window, np):
    from su2flow_core.mpi import ParallelEnvironment, ParallelType
    count = checked_count(np)
    if window.su2_job.active:
        raise ValueError('A run is active. Change the process count after it ends.')
    environment()       # refuses without a project
    Project.instance().setParallelEnvironment(ParallelEnvironment(count, ParallelType.LOCAL_MACHINE, ''))
    return environment()


async def ready_for(count):
    """Refuse a process count that SU2 or mpirun cannot start here. Returns what was found."""
    from .solver_build import preflight
    problem, found = await asyncio.to_thread(preflight, count)
    if problem:
        raise ValueError(problem)
    return found


async def apply_dialog(window):
    """Parallel > Environment > Apply."""
    dialog = window._dialog
    try:
        count = checked_count(dialog.processCount())
        dialog.showMessage('Checking SU2 and mpirun…')
        found = await ready_for(count)
        count = store_count(window, count)['np']
    except ValueError as exc:
        from PySide6.QtWidgets import QMessageBox
        dialog.showMessage(shown(exc))
        QMessageBox.warning(dialog, 'Parallel environment', shown(exc))
        return
    dialog.showMessage(f"Stored. The solver runs use {count} {'process' if count == 1 else 'MPI processes'}. {found}".strip())


# ------------------------------------------------------------------ runs of the open project
def runs_folder():
    if not Project.loaded():
        raise ValueError('Open a project first.')
    root = Path(Project.instance().path).resolve()
    base = root/'SU2Runs'
    if base.is_symlink() or base.resolve() != base:
        raise ValueError('The SU2Runs folder is redirected. Review it first.')
    return base


def run_folder(name):
    """One real run folder of the open project, by its folder name."""
    if (not isinstance(name, str) or not name or name in ('.', '..') or any(c in name for c in '/\\:')):
        raise ValueError('Supply the folder name of a run in SU2Runs.')
    base = runs_folder()
    folder = base/name
    if not folder.is_dir() or folder.is_symlink() or folder.resolve() != folder:
        raise ValueError(f'No run folder named {name} in this project.')
    return folder


def read_record(path, limit=8*1024*1024):
    """A small ordinary JSON object of a run, or None."""
    info = ordinary_run_file(path)
    if info is None or info.st_size > limit:
        return None
    try:
        data = json.loads(path.read_text(encoding='utf8'))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def idle(window):
    from .desktop_api import project_busy
    if reason := project_busy(window):
        raise ValueError(reason)
    if window.su2_job.active:
        raise ValueError('A run is already active.')
    if getattr(window, 'su2_transform_busy', False):
        raise ValueError('Finish the current mesh edit first.')


class PreparedRun:
    """A staged folder that was never started, in the shape Job.start expects from freeze."""
    def __init__(self, folder, launch=None):
        self.folder = folder
        self.report = read_record(folder/'manifest.json')
        report = self.report or {}
        if (report.get('version') != '8.6.0' or report.get('target') != 'Linux' or not report.get('mode')
                or not isinstance(report.get('sha256'), dict) or 'case.cfg' not in report['sha256']):
            raise ValueError('That folder has no complete run manifest.')
        self.mesh = report.get('mesh', '')
        self.restart = report.get('restart', '')
        self.unused()
        self.launch = None if launch is None else validate_launch(launch, report.get('ranks'))
        if self.launch is not None:     # the recorded options are replaced, {} takes the default launch
            report.pop('launch', None)
            report.update({'launch': self.launch} if self.launch else {})

    def unused(self):
        import os
        for name in ('run-status.json', 'console.log', 'cancel.request'):
            if os.path.lexists(self.folder/name):
                raise ValueError('That run was already started. Generate a new run folder.')

    def stage(self):
        """Runs in a worker right before the launch, in place of writing a new folder."""
        from .run_su2 import verify
        self.unused()
        runner = self.folder/'run_su2.py'
        if ordinary_run_file(runner) is None or runner.read_bytes() != Path(__file__).with_name(
                'run_su2.py').read_bytes():
            raise ValueError('The run script of that folder differs from this SU2Flow. Generate a new run folder.')
        verify(self.folder, self.report)
        if self.launch is not None:
            draft = self.folder/'manifest.json.new'
            draft.write_text(json.dumps(self.report, indent=2), encoding='utf8')
            draft.replace(self.folder/'manifest.json')
        return self.folder


def frozen(window, ranks=None, mode='direct', remember=True, launch=None):
    """The files Start would write for the current document. The rules are those of Job.start."""
    import su2_results
    from .job_files import freeze
    from .mesh_choice import for_run
    session = window.su2_document.current()
    case = session.case
    source = Path(case.path).resolve().parent if case.path else None
    raw = None
    from .input_folder import note
    note(window, case)
    if su2_results.active(window):
        path = window.su2_geometry[2]
        if source is None and path.is_file():
            source = path.parent
        raw = for_run(window, case, source)
    return freeze(session, Project.instance().path, source, raw, None, mode=mode, remember=remember,
                  ranks=project_ranks() if ranks is None else ranks, launch=launch)


# ------------------------------------------------------------------ forced stop
def kill_command(argv, platform=None):
    """The process that runs the helper beside the runner: the same distribution and folder."""
    if (platform or sys.platform) != 'win32':
        return [sys.executable, '-I', '-']
    if len(argv) < 7 or argv[0] != 'wsl.exe' or argv[1] != '--distribution' or argv[3] != '--cd' or argv[5] != '--exec':
        raise ValueError('The run was not started by this window.')
    return [*argv[:6], 'python3', '-I', '-']


def end_group(argv, folder, *identity):
    """Worker thread. Returns the helper's report. identity names the solver of a run that an earlier window started."""
    return ask_helper([*kill_command(argv), *map(str, identity)], folder)


def ask_helper(argv, folder, seconds=20):
    """Worker thread. One answer of run_control_kill.py from inside the given folder."""
    from .local_runtime import hidden, su2_wsl
    with Path(__file__).with_name('run_control_kill.py').open('rb') as script, TemporaryFile() as output:
        try:
            with su2_wsl():
                subprocess.run(argv, cwd=folder, stdin=script, stdout=output,
                               stderr=subprocess.DEVNULL, timeout=seconds, **hidden())
        except subprocess.TimeoutExpired:
            return dict(killed=False, reason='no_answer')
        output.seek(0)
        try:
            return dict(json.loads(output.read().decode('utf8')))
        except (ValueError, TypeError):
            return dict(killed=False, reason='no_answer')


REASONS = {'no_solver': 'No solver process of this run was found.',
           'ambiguous': 'More than one solver was found for this run folder, so none was ended.',
           'another': 'The solver of this run is no longer the process that was found. None was ended.',
           'not_permitted': 'The system refused to end the solver.',
           'no_answer': 'The helper gave no answer. The solver state is unknown.'}


async def force_stop(window, wait):
    job = window.su2_job
    task = job.task
    if not job.active or job._solver_ended():
        raise ValueError('No solver of this window is running.')

    def running():
        return window.su2_job is job and job.task is task and job.active and not job._solver_ended()

    async def until(seconds):
        end = asyncio.get_running_loop().time()+seconds
        while running() and asyncio.get_running_loop().time() < end:
            await asyncio.sleep(.05)
        return not running()

    job.stop()              # the normal cancel request always comes first
    result = dict(killed=False, reason='', remaining=0)
    ended = await until(wait)
    process, folder = job.process, job.folder
    if not ended:
        if process is None or folder is None:
            result['reason'] = 'The solver has not started. The cancel request stands.'
        else:
            result.update(await asyncio.to_thread(end_group, process.args, folder, *getattr(process, 'identity', ())))
            result['reason'] = REASONS.get(result['reason'], result['reason'])
            if result['killed']:
                job.log('Forced stop. The solver was ended. The restart file can be damaged.')
            ended = await until(END_WAIT)
    return dict(ended=ended, **result, status=job.status())


# ------------------------------------------------------------------ plans
def restart_facts(window):
    """What Continue would use, from the records that Continue itself checks again."""
    job = window.su2_job
    checkpoint, problem = transient_restart.checkpoint_hint(job.series_last)
    case = window.su2_document.session.case
    transient = bool(case.get('TIME_DOMAIN').value)
    from .zone_restart import last_run, time_hint
    if case.zone_scopes():
        from .zone_restart import hint
        saved, problem = time_hint(case, last_run(job, case)) if transient else hint(case, job.zone_last)
        return bool(saved), dict(steps=saved) if transient and saved else None, problem
    if transient and last_run(job, case):
        steps, problem = time_hint(case, last_run(job, case))
        return bool(steps), dict(steps=steps) if steps else None, problem
    if transient:
        problem = job.checkpoint_problem or problem
        return bool(checkpoint) and not problem, checkpoint, problem
    return bool(job.last and job.last.is_file()), None, ''


def fresh_plan(window):
    """Facts a client needs before run.start. It writes nothing."""
    base = runs_folder()
    count = sum(1 for p in base.iterdir() if p.is_dir() and not p.is_symlink()) if base.is_dir() else 0
    case = window.su2_document.session.case
    return dict(project_saved=not Project.instance().isTempProject, pending_edits=bool(window.su2_document.pending),
                active=window.su2_job.active, ranks=project_ranks(), time_domain=bool(case.get('TIME_DOMAIN').value),
                restart_solution=bool(case.get('RESTART_SOL').value), existing_runs=count, overwrites=[])


def continue_plan(window):
    available, checkpoint, problem = restart_facts(window)
    job = window.su2_job
    case = window.su2_document.session.case
    transient = bool(case.get('TIME_DOMAIN').value)
    out = dict(restart_available=available, problem=problem, time_domain=transient, active=job.active,
               project_saved=not Project.instance().isTempProject,
               pending_edits=bool(window.su2_document.pending), ranks=project_ranks(), source=None,
               completed_steps=None, time_iter=None, increase_time_iter=False, api_can_continue=False)
    if available:
        from .zone_restart import last_run
        folder = ((transient and last_run(job, case)) or (job.zone_last if case.zone_scopes() else job.series_last))[0] if (
            transient or case.zone_scopes()) else (
            job.restart_folder or job.last.parent)
        out['source'] = folder.name
        out['api_can_continue'] = not (transient or job.active or out['pending_edits'])
    if transient:
        out['time_iter'] = int(case.get('TIME_ITER').value)
        if checkpoint:
            out['completed_steps'] = checkpoint['steps']
            out['increase_time_iter'] = out['time_iter'] <= checkpoint['steps']
        out['api_can_continue'] = (available and not job.active and not out['pending_edits']
                                   and not out['increase_time_iter'])
    return out


def jobs(window):
    """Requests of this API session, oldest first. Results stay with their own job id."""
    api = window.su2_api
    if api is None:
        return []
    if hasattr(api, 'list_jobs'):
        return api.list_jobs()
    with api.lock:
        rows = [(jid, job['operation'], job['future'], bool(job.get('cancelled'))) for jid, job in api.jobs.items()]
    out = []
    for jid, operation, future, cancelled in rows:
        if cancelled or future.cancelled():
            state = 'cancelled'
        elif not future.done():
            state = 'running' if future.running() else 'queued'
        else:
            state = 'failed' if future.exception() else 'completed'
        out.append(dict(id=jid, operation=operation, status=state))
    return out


def commands(window):
    np = dict(type='integer', nullable=False, schema=dict(minimum=1),
              description='Solver processes. 1 is serial. The solver partitions the mesh itself.')

    @described('object', 'Stored process count, core limit and who partitions the mesh.')
    def get():
        return environment()

    @described('object', 'The process count that would be stored.', np=np)
    def check(np):
        count = checked_count(np)
        return dict(np=count, mode='serial' if count == 1 else 'local_mpi')

    @described('object', 'The stored settings.', np=np)
    async def set_(np):
        await ready_for(checked_count(np))
        return store_count(window, np)

    @described('array', 'Requests of this API session with id, operation and status.')
    def jobs_list():
        return jobs(window)

    stopped = ('ended is true when the solver has ended. killed is true when a forced signal was sent. remaining '
               'counts MPI processes of this run that were still seen afterwards.')

    @described('object', stopped, confirm=dict(CONFIRM, description=(
        'Set true to end the active run. It asks first, waits 7 seconds and then ends the solver, also while '
        'writes. The restart file can then be damaged. run.cancel lets finish its files.')))
    async def force(confirm=False):
        confirmed(confirm, 'end the active run by force')
        return await force_stop(window, STOP_WAIT)

    @described('object', stopped, confirm=dict(CONFIRM, description=(
        'Set true to end the active run at once. It asks first and waits only 1 second. The restart file can be '
        'damaged.')))
    async def kill(confirm=False):
        confirmed(confirm, 'end the active run at once')
        return await force_stop(window, KILL_WAIT)

    @described('boolean', 'True when Continue has a restart to use. Continue checks the files again.')
    def has_restart():
        return restart_facts(window)[0]

    @described('object', 'Facts before run.start. A run always gets a new folder, so overwrites is empty.')
    def fresh():
        return fresh_plan(window)

    @described('object', 'Restart source, problem and whether run.continue would accept the case as it is.')
    def cont():
        return continue_plan(window)

    ranks = dict(type='integer', nullable=True, schema=dict(minimum=1),
                 description='MPI ranks. Omit to use the stored process count.')

    @described('object', 'Folder name, file names and warnings of the prepared run. No solver is started.', ranks=ranks, launch=LAUNCH,
               confirm=dict(CONFIRM, description='Set true to write a new run folder in SU2Runs.'))
    async def generate(ranks=None, confirm=False, launch=None):
        confirmed(confirm, 'write a new run folder')
        idle(window)
        files = frozen(window, ranks, launch=launch)
        folder = await asyncio.to_thread(files.stage)
        Project.fileDB()._modifiedAfterSaved = True
        report = files.report
        return dict(run=folder.name, mode=report['mode'], ranks=report['ranks'], argv=report['argv'],
                    files=sorted([*report['sha256'], 'manifest.json']), warnings=list(report['warnings']))

    @described('object', 'Run status, as run.status returns it.',
               run=dict(type='string', nullable=False, description='Folder name from workflow.generate. Not yet started.'),
               launch=dict(LAUNCH, description=LAUNCH['description']+' Omit to use the options of workflow.generate.'),
               confirm=dict(CONFIRM, description='Set true to start the solver with the files as they are in that folder.'))
    def existing(run, confirm=False, launch=None):
        confirmed(confirm, 'start a local run')
        idle(window)
        folder = run_folder(run)
        prepared = PreparedRun(folder, launch)
        from .model import Session
        session = Session()
        session.open(folder/'case.cfg')
        window.su2_job.start(session=session, source=folder, prepared=prepared)
        return window.su2_job.status()

    out = {'parallel.environment.get': get, 'parallel.environment.check': check, 'parallel.environment.set': set_,
           'jobs.list': jobs_list, 'run.force_stop': force, 'run.kill': kill, 'run.has_restart_time': has_restart,
           'run.fresh.plan': fresh, 'run.continue.plan': cont, 'workflow.generate': generate,
           'run.existing_case': existing}
    from . import monitoring_su2, run_cleanup
    out.update(monitoring_su2.commands(window))
    out.update(run_cleanup.commands(window))
    return out


def install(cls):
    """Point the existing Parallel and Case Tools entries at SU2 runs. Call before the window is built."""
    import qasync
    from . import run_cleanup
    cls._updateParallelEnvironment = qasync.asyncSlot()(apply_dialog)
    cls._cleanTimeDirs = qasync.asyncSlot()(lambda window: run_cleanup.ask(window, 'time_dirs'))
    cls._cleanPostProcessing = qasync.asyncSlot()(lambda window: run_cleanup.ask(window, 'post_processing'))
