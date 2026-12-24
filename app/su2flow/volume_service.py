"""One door to the SU2 volume operations: worker thread or separate data process.

``run`` picks the process only when it is switched on and holds the same data. It is off
by default, and every other request runs on the FoamFlow VTK worker of this window.
``work`` runs a reader function on that worker with the same progress, Cancel and stale check.

A single VTK ``Update()`` holds the Python lock. On the worker thread the window can still
pause during one such call, and Cancel takes effect after it. The separate process has no pause.
"""
import asyncio
from collections.abc import Mapping
import logging
import threading

from su2flow_ui.volume_ops import job as jobs

logger = logging.getLogger(__name__)


class Cancelled(ValueError):
    """The user stopped the calculation."""

    def __init__(self, message='Cancelled. No result was stored.'):
        super().__init__(message)


class Stale(ValueError):
    """The data changed while the calculation ran."""

    def __init__(self, message='The SU2 data or settings changed during the calculation. Compute again.'):
        super().__init__(message)


class Superseded(Stale):
    def __init__(self):
        super().__init__('A newer request replaced this one.')


# ---- what a result belongs to
_ALWAYS = ('su2_geometry', 'su2_frames', 'su2_raw_mesh', 'su2_quality_cache', 'su2_document')
_CURRENT = ('su2_solution', 'su2_blocks')


def state(window, current=True):
    """Identity of the data and settings a result depends on.

    ``current=False``: the request names its own time, so another selected frame is fine."""
    names = _ALWAYS + (_CURRENT if current or not getattr(window, 'su2_frames', None) else ())
    session = getattr(getattr(window, 'su2_document', None), 'session', None)
    settings = [getattr(window, 'su2_relative', False), getattr(window, 'su2_corotating', False)]
    if session is not None:
        from .project_store import configs
        try:
            settings.append(configs(session.case))
        except (AttributeError, TypeError):     # a document without configuration text
            settings.append(None)
    return [getattr(window, name, None) for name in names], settings, current


def same(window, before):
    objects, settings, current = before
    now, values, _ = state(window, current)
    return len(now) == len(objects) and all(a is b for a, b in zip(now, objects)) and values == settings


def _claim(window, group):
    """Serial check of the newest request of a group."""
    if not group:
        return lambda: False
    serials = window.__dict__.setdefault('_su2_service_serials', {})
    serial = serials[group] = serials.get(group, 0) + 1
    return lambda: serials.get(group) != serial


# ---- the worker thread
class LocalView:
    """The part of a FoamFlow volume view an operation uses. Shares the arrays, not the object."""

    def __init__(self, grid):
        self._grid = grid.NewInstance()
        self._grid.ShallowCopy(grid)

    def internal(self):
        return self._grid


def operation(kind):
    from . import volume_service_ops        # registers the SU2 operations
    from su2flow_ui.volume_ops import registry
    return registry.lookup(kind)


def run_here(grid, kind, params):
    """The operation on this thread, inside the job that is already running, if any."""
    from su2flow_ui.volume_ops.client import checkParams
    return operation(kind)(LocalView(grid), checkParams(dict(params)))


async def _on_worker(fn, args, progress, stopped, on_worker=None):
    if on_worker is None:
        from .held_volume import on_worker
    loop = asyncio.get_running_loop()
    finished = False

    def tell(fraction, text):
        if not finished:
            progress(fraction, text)

    send = None if progress is None else lambda f, t: loop.call_soon_threadsafe(tell, f, t)
    abandoned = threading.Event()
    task = jobs.Job(None, send, lambda: abandoned.is_set() or stopped())

    def body():
        from su2flow_ui.base.gui_thread_gc import postponed
        with jobs.running(task), postponed():
            task.checkpoint()
            result = fn(*args)
            task.checkpoint()
            return result
    try:
        return await on_worker(body)
    except asyncio.CancelledError:
        abandoned.set()
        raise
    finally:
        finished = True


async def work(window, fn, *args, current=True, progress=None, cancel=None, latest=None):
    """``fn(*args)`` on the worker. Refuses a cancelled, replaced or outdated result.

    ``fn`` may call ``job.current()`` for progress and checkpoints. ``cancel`` is a
    ``threading.Event``. ``latest`` names a group in which only the newest request counts."""
    cancel = threading.Event() if cancel is None else cancel
    before, replaced = state(window, current), _claim(window, latest)
    try:
        result = await _on_worker(fn, args, progress, lambda: cancel.is_set() or replaced())
    except jobs.OpCancelled:
        raise (Cancelled() if cancel.is_set() else Superseded()) from None
    if cancel.is_set():
        raise Cancelled()
    if replaced():
        raise Superseded()
    if not same(window, before):
        raise Stale()
    return result


async def beside(fn, *args, progress=None, cancel=None):
    """``fn(*args)`` on a thread of its own, so a long mesh check leaves the VTK worker to the drawing.

    For functions that call no VTK filter. The caller checks that its data did not change."""
    cancel = threading.Event() if cancel is None else cancel
    try:
        result = await _on_worker(fn, args, progress, cancel.is_set, asyncio.to_thread)
    except jobs.OpCancelled:
        raise Cancelled() from None
    if cancel.is_set():
        raise Cancelled()
    return result


# ---- the separate process
def _server(case=None):
    """(client, case, descriptor) when the SU2 data process is on and knows the open case."""
    from su2flow_ui.volume_ops import client as volumes
    if not volumes.serverActive():
        return None
    from .data_service_client import Su2DataServerClient
    server = volumes._dataServer()
    if not isinstance(server, Su2DataServerClient):
        return None
    if case is None:
        from .data_service_window import _case
        case = _case()
    descriptor = server.descriptor(case) if case is not None else None
    return (server, case, descriptor) if descriptor else None


def _fits(meta, grid, arrays):
    """The held volume has the same size and the arrays the operation reads."""
    if meta.nPoints != grid.GetNumberOfPoints() or meta.nCells != grid.GetNumberOfCells():
        return False
    for cell, name in arrays:
        array = (grid.GetCellData() if cell else grid.GetPointData()).GetArray(name)
        held = (meta.cellFields if cell else meta.pointFields).get(name)
        size = array.GetNumberOfComponents() if array is not None else None
        # A planar vector is held with a zero third component.
        if size is None or held != size and not (size == 2 and held == 3 and not cell):
            return False
    return True


async def _remote(served, grid, kind, params, region, stamp, progress, cancel, replaced):
    """The answer of the data process, or None when it does not hold this volume."""
    from su2flow_ui.volume_ops import client as volumes
    from .volume_service_ops import needed
    server, case, descriptor = served
    ref = await volumes.holdTime(str(case), float(stamp or 0.), region=region, timeName=str(stamp or '0'))
    try:
        if not _fits(ref.meta, grid, needed(grid, kind, params)):
            return None
        task = asyncio.ensure_future(volumes.request(kind, params, ref, progress))
        try:
            while not task.done():
                await asyncio.wait((task,), timeout=.05)
                if not task.done() and (cancel.is_set() or replaced()):
                    task.cancel()               # the client sends a soft cancel
                    await asyncio.wait((task,))
                    raise Cancelled() if cancel.is_set() else Superseded()
        except asyncio.CancelledError:
            task.cancel()
            raise
        result = task.result()
        now = server.descriptor(case)
        source = (result.info.get('su2') or {}).get('revision', descriptor['revision'])
        if now is None or now['revision'] != descriptor['revision'] or source != descriptor['revision']:
            raise Stale()
        return result
    finally:
        volumes.release(ref)


def _place(window, region, time):
    """(zone name of the data process, time key or None, volume in this window)."""
    from . import quantity_times
    name = quantity_times.region(window, {'region': region})
    options = {'timeMode': time} if time in ('current', 'latest') else {'timeMode': 'time', 'timeValue': time}
    stamp, blocks = quantity_times.frames(window, options)[0]
    if name not in blocks:
        raise ValueError('Region unavailable at the requested time.')
    return ('' if len(window.su2_blocks) == 1 else name), stamp, blocks[name]['internalMesh'].dataSet


async def run(window, kind, params, *, region='', time='current', grid=None, case=None,
              progress=None, cancel=None, latest=None):
    """Result of one SU2 operation on a zone at a time, from the worker or the data process.

    ``grid``: work on this volume of the window instead, always on the worker."""
    cancel = threading.Event() if cancel is None else cancel
    current = time == 'current'
    served = _server(case) if grid is None else None
    where = None
    if grid is None:
        where, stamp, grid = _place(window, region, time)
    if served is not None:
        from su2flow_ui.services.data_server.client import DataServerError
        from su2flow_ui.volume_ops.serving import VOLUME_ERROR
        from .data_service_client import StaleReply
        before, replaced = state(window, current), _claim(window, latest)
        try:
            result = await _remote(served, grid, kind, params, where, stamp, progress, cancel, replaced)
        except StaleReply as exc:
            raise Stale() from exc
        except DataServerError as exc:
            if exc.kind == VOLUME_ERROR:        # the operation itself refused
                raise ValueError(str(exc).removeprefix('ValueError: ')) from exc
            logger.warning('The data process did not answer. The window calculates instead. %s', exc)
            result = None
        if result is not None:
            if replaced():
                raise Superseded()
            if not same(window, before):
                raise Stale()
            return result
    return await work(window, run_here, grid, kind, params, current=current,
                      progress=progress, cancel=cancel, latest=latest)


async def on_block(window, block, kind, params, **options):
    """Run on the volume behind a graphic block, held here or by the data process."""
    from su2flow_ui.volume_ops import client as volumes
    ref = volumes.refOf(block)
    if ref is not None and volumes.isRemote(ref):
        operation(kind)
        before = state(window, False)
        result = await volumes.request(kind, params, ref, options.get('progress'))
        if not same(window, before):
            raise Stale()
        return result
    from su2flow_core.mesh_blocks import collectInternalMesh
    from .desktop_volume import volume_block
    mesh = await collectInternalMesh(volume_block(window, block))
    return await work(window, run_here, mesh, kind, params, current=False, **options)


# ---- progress and Cancel in the window
class waiting:
    """``with waiting(parent, title, text) as (cancel, progress)``: a dialog after 500 ms.

    Without a real window, as in scripts, the block runs without a dialog."""

    def __init__(self, parent, title, text):
        self.parent, self.title, self.text = parent, title, text
        self.cancel, self.dialog = threading.Event(), None

    def progress(self, fraction, text):
        from shiboken6 import isValid
        if self.dialog is not None and isValid(self.dialog):
            self.dialog.setLabelText(f'{self.text}\n{text}' if text else self.text)

    def __enter__(self):
        from PySide6.QtWidgets import QWidget
        if isinstance(self.parent, QWidget):
            from widgets.progress_dialog import ProgressDialog
            self.dialog = ProgressDialog(self.parent, self.title, cancelable=True, openDelay=500)
            self.dialog.setLabelText(self.text)
            self.dialog.cancelClicked.connect(self.cancel.set)
            self.dialog.open()
        return self.cancel, self.progress

    def __exit__(self, *_):
        from shiboken6 import isValid
        dialog, self.dialog = self.dialog, None
        if dialog is not None and isValid(dialog):      # it goes with a parent that was closed meanwhile
            dialog.close()
            dialog.deleteLater()


# ---- whole reports
class _Steps(Mapping):
    """The zones of one frame. Reading them is a checkpoint and tells which time is computed."""

    def __init__(self, blocks, stamp):
        self._blocks, self._stamp = blocks, stamp

    def _step(self):
        j = jobs.current()
        j.checkpoint()
        j.progress(0., f'time {self._stamp}')

    def __getitem__(self, key):
        self._step()
        return self._blocks[key]

    def __iter__(self):
        return iter(self._blocks)

    def __len__(self):
        return len(self._blocks)


class _Frames(Mapping):
    def __init__(self, frames):
        self._frames = frames

    def __getitem__(self, key):
        return _Steps(self._frames[key], key)

    def items(self):
        return [(key, _Steps(value, key)) for key, value in self._frames.items()]

    def __iter__(self):
        return iter(self._frames)

    def __len__(self):
        return len(self._frames)

    def __getattr__(self, name):
        return getattr(self._frames, name)


class Frozen:
    """The window as a report saw it at the start. A later load does not mix into the result."""

    def __init__(self, window):
        held = {k: v for k, v in vars(window).items() if k.startswith('su2_')}
        if held.get('su2_frames'):
            held['su2_frames'] = _Frames(held['su2_frames'])
        self.__dict__.update(held, _window=window)

    def __getattr__(self, name):
        return getattr(self.__dict__['_window'], name)


REPORTS = ('point', 'volume', 'surface', 'flux')


async def report(window, kind, options, over_time):
    """``desktop_quantities.evaluate`` off the window thread for the reports that read volumes."""
    from . import desktop_quantities as quantities
    if kind not in REPORTS or not isinstance(options, dict):
        return quantities.evaluate(window, kind, options, over_time)
    quantities.context(window)
    current = options.get('timeMode', 'latest') == 'current'
    from su2flow_ui.services.results_api import _quantity as qc
    try:
        with waiting(window, 'Quantity report', 'Computing the report…') as (cancel, progress):
            return await work(window, quantities.evaluate, Frozen(window), kind, dict(options), over_time,
                              current=current, progress=progress, cancel=cancel)
    except (Cancelled, Stale) as exc:
        raise qc.QuantityRefusal(str(exc)) from exc


def launch(make, inline, failed):
    """Start ``make()`` from a button. Without an event loop ``inline()`` runs at once."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return inline()

    async def body():
        try:
            await make()
        except Exception as exc:        # shown at the button that started it
            failed(exc)
    from su2flow_ui.core_utils.tasks import spawn
    return spawn(body(), name='su2-volume-service')
