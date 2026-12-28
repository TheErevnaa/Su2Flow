"""A run of this project that goes on although no window of this session started it.

SU2Flow can end while SU2 goes on, and the project can be open in a second window. When a project
opens, its unfinished run folders are compared with the live processes of this computer. The solver is
taken only with its process number, start time, system start and run folder. Stop and Force Stop then
work as for a run of this window, and the run is checked against all four again before a signal.
"""
import asyncio
import time
from datetime import datetime
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from su2flow_ui.coredb.project import Project

from .boundary_names import shown
from . import run_control, run_fate
from .local_runtime import distribution, distribution_running
from .run_progress import Progress
from .run_status import ordinary_run_file, time_reports

POLL = .5               # run-status.json and console.log
LOOK = 10.              # the process itself
UNKNOWN = 3             # answers in a row that must be missing before the run counts as lost
TAIL = 256*1024


def unfinished(base):
    """Run folders that were started and have no final record. Reads names only."""
    if not base.is_dir() or base.is_symlink() or base.resolve() != base:
        return []
    found = []
    for folder in base.iterdir():
        if folder.is_dir() and not folder.is_symlink() and (folder/'console.log').is_file() \
                and (folder/'run_su2.py').is_file() and not (folder/'run-status.json').exists():
            found.append(folder.name)
    return found


def _started_distribution(distro):
    """A stopped distribution has no processes. This listing starts none."""
    return distribution_running(distro) is True


def base_command(folder, platform=None):
    """The beginning of every helper call for one folder, in the form of local_runtime.command."""
    if (platform or sys.platform) != 'win32':
        return ['python3']
    from .local_runtime import _translate_wsl_path
    folder, distro = Path(folder), distribution()
    drive = len(folder.drive) == 2 and folder.drive[1] == ':'
    return ['wsl.exe', '--distribution', distro, '--cd', str(folder) if drive else _translate_wsl_path(folder, distro),
            '--exec', 'python3']


def search(base):
    """Worker thread. The live runs of one SU2Runs folder."""
    names = set(unfinished(base))
    if not names or sys.platform == 'win32' and not _started_distribution(distribution()):
        return []
    answer = run_control.ask_helper([*run_control.kill_command(base_command(base)), 'find'], base, 10)
    return [row for row in answer.get('runs', []) if row.get('run') in names]


class Solver:
    """What the run controls read of a process. It never starts or ends one."""
    def __init__(self, folder, row):
        self.args = base_command(folder)
        self.pid, self.runner = int(row['pid']), bool(row['runner'])
        self.identity = (self.pid, int(row['start']), str(row['boot']))
        self.folder, self.ended = folder, False

    def poll(self):
        return 0 if self.ended else None

    def alive(self):
        """Worker thread. True, False, or None without an answer. A stopped distribution stays stopped."""
        if self.args[0] == 'wsl.exe' and distribution_running(self.args[2]) is False:
            return False
        argv = [*run_control.kill_command(self.args), *map(str, self.identity), 'look']
        return run_control.ask_helper(argv, self.folder, 10).get('alive')


def _new_lines(stream, rest):
    data = rest+stream.read(TAIL)
    text, mark, rest = data.rpartition(b'\n')
    return (text+mark).decode('utf8', 'replace'), rest


async def _follow(job, solver):
    """Show the run until it ends. The same end as for a run of this window, except its result messages."""
    from . import desktop_residuals
    folder, loop = job.folder, asyncio.get_running_loop()
    status, log = folder/'run-status.json', folder/'console.log'
    look, chart, missing, rest = loop.time()+LOOK, 0., 0, b''
    check = None
    start = max(0, log.stat().st_size-TAIL)
    try:
        with log.open('rb') as stream:
            stream.seek(start)
            if start:
                stream.readline()
            while True:
                ended = solver.ended or status.is_file()
                text, rest = _new_lines(stream, rest)
                if text:
                    job.progress.feed(text.splitlines())
                    job.log(text)
                    job.update_progress()
                    if not ended:
                        await asyncio.sleep(0)
                if ended and not text:
                    break
                now = loop.time()
                if now-chart >= 2.:
                    chart = now
                    await desktop_residuals.refresh(job)
                if check is None and now >= look and not ended:
                    check = asyncio.ensure_future(asyncio.to_thread(solver.alive))
                elif check is not None and check.done():
                    alive, check, look = check.result(), None, loop.time()+LOOK
                    missing = missing+1 if alive is None else 0
                    if alive is False:
                        for _ in range(20):         # the runner writes its record after the solver has ended
                            if status.is_file() or not solver.runner:
                                break
                            await asyncio.sleep(POLL)
                        solver.ended = True
                    elif missing >= UNKNOWN:
                        job.log('The state of the running solver is unknown. The system gave no answer.')
                        missing = 0
                await asyncio.sleep(POLL)
        record = run_control.read_record(status) or {}
        job.code = record.get('exit_code') if type(record.get('exit_code')) is int else None
        job.limits, job._time_reports = record.get('limits', []), time_reports(record)
        job.wall_reports, job.optimizer = record.get('wall_reports', {}), record.get('optimizer', {})
        interrupted = False
        if not record:
            job.log('The solver has ended without a final record. Its results are not used.')
            fate = await asyncio.to_thread(run_fate.look, folder)
            interrupted = run_fate.record(job, folder, 1, fate, job.cancel) == run_fate.CODE
        job.phase = ('Cancelled' if record.get('cancelled') or not record and job.cancel else
                     'Finished' if job.code == 0 else 'Interrupted' if interrupted else 'Failed')
        job.log(f'Run · {job.phase} · exit {job.code}')
    except Exception as exc:  # noqa: BLE001 - shown to the user
        job.phase = 'Failed'
        job.log(f'The running calculation can no longer be followed · {exc}')
    finally:
        job.process = None


def take(job, row):
    """Make the live run the run of this window."""
    folder = run_control.run_folder(row['run'])
    report = run_control.read_record(folder/'manifest.json')
    if report is None or not isinstance(report.get('mode'), str) or not isinstance(report.get('sha256'), dict):
        raise ValueError('its record cannot be read')
    if ordinary_run_file(folder/'console.log') is None:
        raise ValueError('its console log is redirected')
    solver = Solver(folder, row)
    job._review = job.recovered_console = None
    job.files = SimpleNamespace(report=report, mesh=report.get('mesh', ''))
    job.folder, job.process, job.left_run = folder, solver, True
    job.code, job.cancel = None, (folder/'cancel.request').exists()
    job.phase = 'Stopping' if job.cancel else 'Running'
    job.started = datetime.fromtimestamp(row['started']).isoformat(timespec='seconds')
    job.clock, job.clock_end = time.monotonic() - max(0.0, time.time() - row['started']), None
    job.progress = Progress()
    console = job.window.consoleView()
    console._cancelReads()
    job.log(f'The run {folder.name} of this project is still going on (process {solver.pid}, started {job.started}). '
            'SU2Flow follows it again. Stop and Force Stop are in Solution > Run.')
    if not solver.runner:
        job.log('The run script has ended, so this solver does not answer Stop. Force Stop ends it. '
                'Its results will have no final record.')
    window, project = job.window, Project.instance()
    job.task = asyncio.ensure_future(_follow(job, solver))

    def done(task):
        if window.su2_job is not job or task.cancelled() or not Project.loaded() or Project.instance() is not project:
            return
        job.left_run = False
        job.clock_end = time.monotonic()
        job.refresh()
        phase, code = job.phase, job.code
        job.discover()                          # a finished run is offered as after opening the project
        job.phase, job.code = phase, code
        job.refresh()
        from .run_result_card import ended
        ended(job)
        job.tell()
    job.task.add_done_callback(done)
    job.refresh()
    job.tell()
    if job.cancel:
        from .desktop_force_stop import watch
        watch(window, window)
    return job.task


async def look(window):
    """After opening: find a live run of this project and follow it."""
    job = window.su2_job
    if not Project.loaded() or job.active:
        return
    project = Project.instance()
    base = Path(project.path).resolve()/'SU2Runs'
    try:
        rows = await asyncio.to_thread(search, base)
    except (OSError, ValueError) as exc:
        window.appendConsole(shown(f'Unfinished runs of this project could not be checked · {exc}'))
        return
    host = getattr(window, '_windowCommandHost', None)
    while rows and host is not None and host.loading():
        await asyncio.sleep(.1)
    opening = getattr(window.consoleView(), '_loadTask', None)
    if rows and opening is not None and opening is not asyncio.current_task() and not opening.done():
        await asyncio.wait([opening], timeout=30)   # it clears the console first
    if window.su2_job is not job or not Project.loaded() or Project.instance() is not project:
        return
    for row in rows:
        try:
            if not row.get('pid'):
                raise ValueError('more than one solver was found in its folder')
            if job.active:
                raise ValueError('another run is active in this window')
            take(job, row)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            window.appendConsole(shown(f"The run {row['run']} is still going on. SU2Flow does not control it · {exc}"))
