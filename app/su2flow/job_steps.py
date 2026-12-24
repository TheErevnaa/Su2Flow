"""Cancellation, state reports and readable errors for the commands of local_api."""
import asyncio
from contextvars import ContextVar
from threading import Lock

from .command_feedback import diagnostics

ACTIVE = ContextVar('su2flow_job_step', default=None)

# Tables and reports read from the run folder. They touch no widget and change nothing.
FILE_READS = frozenset({'run.tables', 'run.table', 'run.comparison', 'run.stations', 'run.acoustics'})
# Safe to abandon at any await: they only read, or prepare a review that a later command applies.
INTERRUPTIBLE = FILE_READS | {
    'run.convergence', 'monitoring.solve.wait', 'monitoring.divergence.get', 'monitoring.metrics.get',
    'mesh.replace.preview', 'mesh.replace.deformation', 'mesh.quality', 'mesh.info', 'mesh.quality_zones',
    'mesh.interfaces', 'mesh.periodic',
    'results.histogram', 'results.scatter', 'results.wall', 'results.path',
    'results.cell_selections.evaluate', 'results.cell_selections.report',
    # Stopped before the selection changes, and an unfinished file is removed.
    'results.graphic_view.cells_select', 'results.graphic_view.selection_extract'}


class NotFound(KeyError):
    """A KeyError prints its text in quotes. This one is a sentence."""
    def __str__(self):
        return str(self.args[0]) if self.args else 'Not found.'


class Step:
    """One started command. HTTP threads may ask it to stop; only the Qt thread cancels its task."""
    def __init__(self, operation):
        self.lock = Lock()
        self.interruptible = operation in INTERRUPTIBLE
        self.began = self.entered = False
        self.cancelled = self.closed = False
        self.task = None

    def begin(self):
        """The command itself starts now. Raises when it was cancelled while it waited."""
        with self.lock:
            if self.cancelled:
                raise asyncio.CancelledError
            self.began = True

    def wait(self):
        """The command waits for its turn and has not started."""
        with self.lock:
            self.began = False

    @property
    def cancellable(self):
        return not self.closed and (self.interruptible or not self.began)

    def attach(self, task):
        with self.lock:
            self.task = task
            if self.cancelled:
                task.get_loop().call_soon(self._interrupt)

    def cancel(self):
        with self.lock:
            if self.cancelled or not self.cancellable:
                return self.cancelled
            self.cancelled = True
            if self.task is not None:
                try:
                    self.task.get_loop().call_soon_threadsafe(self._interrupt)
                except RuntimeError:        # the loop has closed
                    pass
            return True

    def _interrupt(self):
        with self.lock:
            task = self.task
            if task is None or task.done():
                return
            if self.entered:
                task.cancel()
                return
        # A task cancelled before its first step would never answer the request.
        task.get_loop().call_soon(self._interrupt)

    def close(self):
        with self.lock:
            self.closed = True
            self.task = None
            return self.cancelled


# ------------------------------------------------------------------ what a failed command left behind
def _get(owner, name):
    try:
        return getattr(owner, name, None)
    except RuntimeError:                    # a closed Qt window
        return None


def snapshot(commands, operation=None):
    """References to the parts a command can change. Read on the Qt thread."""
    if operation in INTERRUPTIBLE:
        return dict(reads=True)             # these can wait for hours: keep no old mesh alive
    window, session = _get(commands, 'w'), _get(commands, 'session')
    job = _get(window, 'su2_job')
    return dict(
        project=_get(window, 'su2_document'),
        document=_get(session, 'case'),
        mesh=tuple(_get(window, name) for name in ('su2_raw_mesh', 'su2_geometry', 'su2_blocks')),
        solution=_get(window, 'su2_solution'),
        run=(str(_get(job, 'folder')), bool(_get(job, 'active'))),
        undo=len(_get(session, 'undo_stack') or ()))


def _same(name, a, b):
    if name == 'run':
        return a == b
    return all(x is y for x, y in zip(a, b)) if name == 'mesh' else a is b


def report(before, commands):
    """Which parts differ from the start of a failed or cancelled command. None when it never started."""
    if before is None:
        return None
    if before.get('reads'):
        return dict(changed=[], undo_steps=0, note='This command changes no project data.')
    now = snapshot(commands)
    changed = [name for name in ('project', 'document', 'mesh', 'solution', 'run')
               if not _same(name, before[name], now[name])]
    steps = now['undo']-before['undo'] if 'document' in changed and 'project' not in changed else 0
    before.clear()          # the error keeps this frame: do not keep the old mesh with it
    if not changed:
        note = ('Project, configuration, mesh, loaded solution and run are as they were before this command. '
                'Written files are not compared.')
        return dict(changed=[], undo_steps=0, note=note)
    note = f"Changed while this command ran: {', '.join(changed)}. Check them before you go on."
    if steps > 0:
        note += f' history.undo takes back the configuration, {steps} step{"s" if steps > 1 else ""}.'
    return dict(changed=changed, undo_steps=max(0, steps), note=note)


# ------------------------------------------------------------------ errors
def text(exc):
    if type(exc) is KeyError and len(exc.args) == 1:
        name = str(exc.args[0])
        return name if ' ' in name else f'Unknown name: {name}'
    return str(exc) or type(exc).__name__


def explain(exc, params=None):
    rows = diagnostics(exc, params)
    for row in rows:
        if row.get('message') == str(exc):
            row['message'] = text(exc)
    return rows
