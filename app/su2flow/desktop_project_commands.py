"""Project, case, terminal and settings commands that act on the SU2 project.

``project.path`` is the project folder and ``case.root`` its SU2Runs folder. The two other case paths name the
configuration and the folder of the current run, the places SU2 itself uses.
"""
import asyncio
from pathlib import Path
import re
import shutil
import subprocess
import sys

from core import source_store
from .desktop_classic_api import Route, _route, project_switch

RUNS = 'SU2Runs'
TITLE = 'Save Copy'
# The working copy, its transaction backups, and the project file with its .tmp, .bak, .corrupt and .recovery copies.
DATABASE = re.compile(r'configuration(\.tmp|\.bak[0-9]+|\.h5(\..+)?)?', re.I)
TERMINALS = (('gnome-terminal', '--working-directory={}'), ('konsole', '--workdir', '{}'),
             ('xfce4-terminal', '--working-directory={}'), ('xterm',))


# ------------------------------------------------------------------ paths
def project_path():
    from su2flow_ui.coredb.project import Project
    if not Project.loaded():
        raise ValueError('No project is open.')
    return Path(Project.instance().path).resolve()


def run_folder(window):
    """The folder of the active run, else of the run whose result the project uses. None without one."""
    job = window.su2_job
    base = project_path() / RUNS
    found = [job.folder, job.restart_folder, job.last.parent if job.last else None]
    found += [item[0] for item in (job.series_last, job.zone_last, job.volume_last, getattr(job, 'time_last', None)) if item]
    for folder in (*found, job.recovered_console):
        if folder is not None and Path(folder).is_dir() and Path(folder).resolve().parent == base:
            return Path(folder).resolve()
    return None


def _run(window):
    folder = run_folder(window)
    if folder is None:
        raise ValueError('This project has no run folder for its mesh yet.')
    return folder


def _paths(window):
    def path():
        return str(project_path())

    def root():
        folder = project_path() / RUNS
        if not folder.is_dir():
            raise ValueError('This project has no SU2Runs folder yet. The first run creates it.')
        return str(folder)

    def case_file():
        file = _run(window) / 'case.cfg'
        if not file.is_file():
            raise ValueError('The current run folder has no case.cfg.')
        return str(file)

    def outputs():
        return str(_run(window))
    return {'project.path': (path, 'Absolute path of the open project folder.'),
            'case.root': (root, 'Absolute path of the SU2Runs folder, which holds one folder for each run.'),
            'case.config_file_path': (case_file, 'Absolute path of case.cfg in the current run folder.'),
            'case.post_processing_path': (outputs, 'Absolute path of the current run folder, where the solver writes '
                                                   'its history and output files.')}


# ------------------------------------------------------------------ copy
def copy_target(window, path):
    """The folder of a new copy, or ValueError. Everything the window would show as a box is refused here."""
    from su2flow_ui.coredb.project import saveAsTargetError
    from su2flow_ui.core_utils.project_path_check import projectPathError
    project_switch(window, {'path': path})
    if window.su2_document.pending:
        raise ValueError('Apply or revert pending desktop edits first.')
    source, target = project_path(), Path(path)
    if problem := getattr(window._project.fileDB(), 'su2_error', None):
        raise ValueError(problem)
    if problem := saveAsTargetError(source, target) or projectPathError(target):
        raise ValueError(problem)
    if target.exists() or target.is_symlink():
        raise ValueError('That folder exists. Choose a new folder for the copy.')
    if not target.parent.is_dir():
        raise ValueError('The folder that should hold the copy does not exist.')
    return target


def copy_files(source, target, include_runs, cancelled, say):
    """Copy every project file except the configuration, which the caller writes."""
    from su2flow_ui.coredb.temp_project import TEMP_ONLY_NAMES
    source = Path(source).resolve()

    def skipped(folder, names):
        here = Path(folder).resolve()
        source_store.check_cancel(cancelled)
        out = set()
        for name in names:
            if here == source and (name in TEMP_ONLY_NAMES or DATABASE.fullmatch(name)
                                   or name == RUNS and not include_runs):
                out.add(name)
            elif (here / name).is_symlink() or (here / name).resolve() != here / name:
                raise ValueError(f'{(here / name).relative_to(source)} is a link. A copy could not hold its content.')
        return out

    def copy(old, new):
        source_store.check_cancel(cancelled)
        say(f'Copying {Path(old).name}')
        return shutil.copy2(old, new)
    shutil.copytree(source, target, ignore=skipped, copy_function=copy, dirs_exist_ok=True)


async def write_copy(window, target, include_runs):
    """Write the project as it is now to ``target``. The open project, its run and its unsaved mark stay."""
    from su2flow_ui.coredb import coredb
    from su2flow_ui.base.event_bus import EventBus
    from . import input_folder, save_as_files
    from .import_worker import in_worker
    from .load_progress import loading
    project, db = window._project, window._project.fileDB()
    await project.waitForBackgroundSaves()
    if window._project is not project or window.su2_job.active:
        raise ValueError('The project changed. Nothing was copied.')
    source = Path(project.path).resolve()
    inputs, _ = save_as_files.place(window)
    left_out = bool(inputs) and not include_runs and inputs.is_relative_to(source / RUNS)
    target.mkdir()
    try:
        with coredb.CoreDB():
            EventBus().onSaving.emit()
        # The snapshot embeds the whole SU2 project. It is not a save of the open project.
        with input_folder.by_path(window, left_out):
            job = db._snapshot(target / db.FILE_NAME)

        def work(cancelled, say):
            copy_files(source, target, include_runs, cancelled, say)
            if not include_runs:
                save_as_files.without_batch_state(target)
            source_store.check_cancel(cancelled)
            say('Writing the project file')
            db._writeImage(job)
        with loading(window, TITLE, 'Copying the project…') as (stop, progress):
            await in_worker(work, stop, progress)
        source_store.check_cancel(stop.is_set)
    except BaseException:
        # Only the folder created above. A worker that was abandoned ends at its next check.
        await asyncio.to_thread(shutil.rmtree, target, True)
        raise
    save_as_files.tell(window, source, inputs, left_out)


def _save_copy(window):
    async def save_copy(path, include_runs=False, confirm=False):
        if confirm is not True:
            raise ValueError('Set confirm to true to proceed.')
        if type(include_runs) is not bool:
            raise ValueError('include_runs must be true or false.')
        from su2flow_ui.commands.errors import CommandError
        host = window._windowCommandHost
        try:
            host._idle(window)
            host._noSolver(window)
        except CommandError as exc:
            raise ValueError(str(exc)) from exc
        target = copy_target(window, path)

        async def run():
            from su2flow_ui.view.main_window.main_window import recordOpenedProject
            if not await window._saveCurrentPage():
                return 'failed', 'page_not_saved'
            try:
                await write_copy(window, target, include_runs)
            except source_store.Cancelled:
                return 'failed', 'cancelled'
            recordOpenedProject(target)
            return 'saved', ''
        return host._start('save_copy', run(), str(target))
    save_copy._su2_contract = dict(
        path=dict(type='string', nullable=False,
                  description='Absolute path of the new project folder. It must not exist and its parent must.'),
        include_runs=dict(type='boolean', nullable=False,
                          description='Also copy SU2Runs. Without it the copy keeps its mesh, settings and loaded '
                                      'result, but cannot continue a transient run.'),
        confirm=dict(type='boolean', nullable=False, required_for_action=True,
                     description='Set true to write the copy. The window stays in the open project.'))
    return save_copy


# ------------------------------------------------------------------ terminal
def terminal_command(folder, which=shutil.which):
    """(argv, Popen options) of a plain terminal in ``folder``: the SU2 distribution on Windows, else the desktop's."""
    from . import local_runtime
    folder = Path(folder)
    if sys.platform == 'win32':
        distro = local_runtime.distribution()
        drive = len(folder.drive) == 2 and folder.drive[1] == ':'
        place = str(folder) if drive else local_runtime._translate_wsl_path(folder, distro)
        return ['wsl.exe', '--distribution', distro, '--cd', place], dict(creationflags=subprocess.CREATE_NEW_CONSOLE)
    for name, *options in TERMINALS:
        if program := which(name):
            return [program, *(o.replace('{}', str(folder)) for o in options)], dict(start_new_session=True)
    raise ValueError('No terminal was found. Install gnome-terminal, konsole, xfce4-terminal or xterm.')


async def open_terminal(folder):
    """Open a terminal in ``folder`` with the SU2 environment."""
    from .local_runtime import su2_wsl

    def start():
        argv, options = terminal_command(folder)
        with su2_wsl():
            subprocess.Popen(argv, cwd=folder, **options)
    try:
        await asyncio.to_thread(start)
    except OSError as exc:
        raise ValueError(f'The terminal could not be started. {exc}') from exc


def _terminal(window):
    async def terminal(confirm=False):
        if confirm is not True:
            raise ValueError('Set confirm to true to proceed.')
        folder = run_folder(window) or project_path()
        await open_terminal(folder)
        return dict(path=str(folder), started=True)
    terminal._su2_contract = dict(confirm=dict(
        type='boolean', nullable=False, required_for_action=True,
        description='Set true to open a terminal window in the current run folder, or in the project folder '
                    'without a run.'))
    return terminal


def install():
    """The Terminal button opens the SU2 terminal."""
    from su2flow_ui.view.main_window import main_window

    async def button(_case_root):
        from su2flow_ui.app import app
        await open_terminal(run_folder(app.window) or project_path())
    main_window.openTerminal = button


# ------------------------------------------------------------------ registered commands that work unchanged
def quit_ready(window, values):
    """The window answers these with a message box and stays open."""
    if window.su2_job.active and not getattr(window.su2_job, 'left_run', False):
        raise ValueError('A run is active. Cancel it or wait for it to finish.')
    from .desktop_api import project_busy
    if reason := project_busy(window):
        raise ValueError(reason)
    if getattr(window, 'su2_transform_busy', False):
        raise ValueError('Wait for the active operation to finish.')


ROUTES = {
    'app.quit': Route('window', omit=('force',), check=quit_ready, notes=dict(
        discard_unsaved='Drop unsaved changes. Without it a changed project refuses to close.',
        confirm='Set true to close SU2Flow. This also ends the API.')),
    'app_settings.recent_projects.list': Route('window'),
    'app_settings.recent_projects.clear': Route('window', confirm=True, notes=dict(
        confirm='Set true to empty the Open Recent list. No project is deleted.')),
}
# Answered without the pending-edit check. window.project.save_copy goes through it.
DIRECT = frozenset({*ROUTES, 'project.path', 'case.root', 'case.config_file_path', 'case.post_processing_path',
                    'window.terminal.open'})


class WindowOnly(ValueError):
    """The command belongs to the person at the window."""


def refuse_window_only(op):
    """Every listener refuses these. The window calls its own commands and does not come here."""
    from su2flow_ui.commands.person_only import reason
    why = reason(op)
    if why:
        raise WindowOnly(why)


def commands(window):
    from su2flow_ui.commands import default_registry
    from .result_contracts import result_contract
    declared = default_registry().operations
    out = {op: _route(window, declared[op], route) for op, route in ROUTES.items()}
    for op, (call, text) in _paths(window).items():
        call._su2_contract = {}
        call._su2_result = dict(type='string', description=text)
        out[op] = call
    for op, call in (('window.project.save_copy', _save_copy(window)), ('window.terminal.open', _terminal(window))):
        call._su2_result = result_contract(declared[op])
        out[op] = call
    return out
