"""Run a result import off the window thread and apply it only to the case it was read for.

The worker sees a detached copy of the window state. It creates no actors: display items stay
``Pending`` until ``realize`` turns them into ActorInfo on the window thread.
"""
import asyncio
from contextlib import contextmanager
import threading
import weakref

from core import source_store
import su2_results as results
from .frame_series import DecodeContext

CHANGED = 'The SU2 case changed while the files were loading. Nothing was applied.'
_worker = threading.local()


class Pending:
    """Display data of a block whose actor is built later, on the window thread."""
    __slots__ = ('dataSet', 'options')

    def __init__(self, data, options):
        self.dataSet, self.options = data, options


def _defer():
    """Let mesh and result blocks leave their actors pending inside a worker."""
    import su2_mesh
    for module in (results, su2_mesh):
        _defer_in(module)


def _defer_in(module):
    original = module.ActorInfo
    if getattr(original, '_su2_defers', False):
        return

    def actor_info(data, **options):
        cancelled = getattr(_worker, 'cancelled', None)
        if cancelled is None:
            return original(data, **options)
        source_store.check_cancel(cancelled)
        return Pending(data, options)
    actor_info._su2_defers = True
    module.ActorInfo = actor_info


@contextmanager
def deferring(cancelled=lambda: False):
    """Blocks made by this worker thread leave their actors pending. ``realize`` builds them."""
    _worker.cancelled = cancelled
    try:
        yield
    finally:
        del _worker.cancelled


def realize(frames):
    """Build the pending actors of decoded {region: block} frames in place."""
    def actor(item):
        return results.ActorInfo(item.dataSet, **item.options) if isinstance(item, Pending) else item
    for blocks in frames:
        for block in blocks.values():
            block['internalMesh'] = actor(block['internalMesh'])
            for name, item in block['boundary'].items():
                block['boundary'][name] = actor(item)


class Host:
    """The window attributes the readers use, detached from later edits."""

    def __init__(self, window):
        vars(self).update(vars(DecodeContext(window)))     # every setting the readers use
        self.su2_base = getattr(window, 'su2_base', None)
        self.messages = {}
        self._window = weakref.ref(window)

    @property
    def su2_quality_cache(self):
        return getattr(self._window(), 'su2_quality_cache', None)

    def appendConsole(self, text):
        self.messages[text] = None

    def keep(self, frames):
        """A frame store asks its host for quality fields later, but refers to it weakly."""
        frames.host = self


_OBJECTS = ('su2_geometry', 'su2_blocks', 'su2_solution', 'su2_frames', 'su2_raw_mesh',
            'su2_quality_cache', 'su2_document')
_SETTINGS = ('su2_relative', 'su2_corotating')


def state(window):
    """Everything an import depends on or replaces."""
    from .project_store import configs
    document = getattr(window, 'su2_document', None)
    return ([getattr(window, name, None) for name in _OBJECTS], [getattr(window, name, False) for name in _SETTINGS],
            configs(document.session.case) if document is not None else None)


def same(window, before):
    objects, *values = state(window)
    return all(a is b for a, b in zip(objects, before[0])) and values == list(before[1:])


async def in_worker(work, stop, progress):
    """Result of ``work(cancelled, say)`` from a worker thread. Raises Cancelled after Cancel."""
    _defer()
    loop = asyncio.get_running_loop()
    shown = True

    def label(value):
        if shown:
            progress.setLabelText(value)

    def body():
        with deferring(stop.is_set):
            return work(stop.is_set, lambda value: loop.call_soon_threadsafe(label, value))
    try:
        result = await asyncio.to_thread(body)
    except BaseException:
        stop.set()      # an abandoned worker ends at its next check
        raise
    finally:
        shown = False
    source_store.check_cancel(stop.is_set)
    return result


async def reading(work, *args):
    """Result of ``work(*args)`` from a worker thread. Actors stay pending for ``realize``."""
    _defer()

    def body():
        _worker.cancelled = lambda: False
        try:
            return work(*args)
        finally:
            del _worker.cancelled
    return await asyncio.to_thread(body)


async def run(window, title, text, work, stop=None):
    """Result of ``work(host, cancelled, say)`` from a worker thread.

    Raises ``source_store.Cancelled`` after Cancel and ValueError when the case changed.
    The caller publishes the result without awaiting in between.
    """
    from .load_progress import loading
    before = state(window)
    host = Host(window)
    with loading(window, title, text, stop) as (stop, progress):
        result = await in_worker(lambda cancelled, say: work(host, cancelled, say), stop, progress)
    source_store.check_cancel(stop.is_set)
    if not results.active(window) or not same(window, before):
        raise ValueError(CHANGED)
    for message in host.messages:
        window.appendConsole(message)
    return result


def cancelled(window, what):
    window.appendConsole(f'Loading {what} was cancelled. The current result is unchanged.\n')


_SHOWN = ('su2_blocks', 'su2_solution', 'su2_snapshot', 'su2_frames', '_su2_motion_scope',
          'su2_field', 'su2_cell_field')


@contextmanager
def publishing(window, enabled=True):
    """Put the previous result back when showing a new one fails."""
    before = {name: window.__dict__[name] for name in _SHOWN if name in window.__dict__}
    fields = bool(window.su2_fields.actions()) if enabled else False
    try:
        yield
    except BaseException:
        if enabled:
            _restore(window, before, fields)
        raise


def _restore(window, before, fields):
    from . import desktop_series, desktop_zone_results
    from .desktop_motion import bind_patches
    from .project_store import ZoneSnapshot
    for name in _SHOWN:
        window.__dict__.pop(name, None)
    window.__dict__.update(before)
    results.CaseReader()._needsSetup = True
    solution, blocks = before.get('su2_solution'), before['su2_blocks']

    def zones():
        if isinstance(solution, ZoneSnapshot):
            desktop_zone_results.zone_menu(window, solution.selected)
        else:
            window.su2_zone_menu.clear()
            window.su2_zone_menu.menuAction().setVisible(False)
            if fields:
                results.fields(window, blocks[results.region(window)]['internalMesh'].dataSet)
            else:
                results.show_field(window)
                window.su2_fields.clear()
    for step in (lambda: desktop_series.MeshDatasetProvider().replace(blocks),
                 lambda: bind_patches(window, blocks, getattr(solution, 'moving', False)),
                 lambda: desktop_series.time_menu(window), zones,
                 lambda: desktop_series.ResultsService.instance().invalidate('SU2 result restored')):
        try:
            step()
        except Exception as exc:    # noqa: BLE001 - the first error is the one to report
            window.appendConsole(f'Restoring the previous SU2 result · {exc}\n')
