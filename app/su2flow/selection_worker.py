"""Select cells through the depth of a saved graphic, and write them, without holding the window.

Both run on the VTK worker. Each selection has its own handle, so a file always holds the cells that
were selected when it was asked for. Only the newest selection is shown. A cancelled file is removed.
Visible-only selections read the depth image of the window and stay where they are.
"""
import asyncio
from functools import wraps
from pathlib import Path
import threading

from su2flow_ui.volume_ops import client, job


def _local(ref):
    """The volume is in this process and a window loop with a worker runs."""
    from su2flow_core import vtk_threads
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return vtk_threads.vtkThreadLock is not None and ref is not None and not client.isRemote(ref)


def write(grid, ids, path):
    """The cells of one selection to a file. Returns their number, or None when it could not be written."""
    from vtkmodules.vtkIOXML import vtkXMLUnstructuredGridWriter
    from su2flow_ui.volume_ops import _pick
    path, now = Path(path), job.current()
    cells = _pick.extractCells(grid, ids)
    now.checkpoint()
    writer = vtkXMLUnstructuredGridWriter()
    writer.SetFileName(str(path))
    writer.SetInputData(cells)
    writer.AddObserver('ProgressEvent', lambda *_: now.cancelled and writer.AbortExecuteOn())
    try:
        good = bool(writer.Write()) and not writer.GetErrorCode()
        now.checkpoint()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    if not good or not path.is_file() or not path.stat().st_size:
        path.unlink(missing_ok=True)
        return None
    return int(cells.GetNumberOfCells())


async def to_file(fn, *args):
    """``fn(*args)`` on the worker. A cancelled caller goes on only after the worker has let go of the file."""
    from .volume_service import _on_worker
    stop = threading.Event()
    task = asyncio.ensure_future(_on_worker(fn, args, None, stop.is_set))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        stop.set()
        await asyncio.wait([task])
        if not task.cancelled():
            task.exception()            # read, so that nothing is reported about it
        raise


async def select(tools, polygon):
    """The newest selection of these tools, or the one that is there when a newer request came."""
    from su2flow_ui.view.results.graphics.viewport_interaction import VolumeSelection
    from su2flow_ui import volume_ops
    ref, params = tools._volumeRef(), tools._frustumParams()
    tools._su2_serial = serial = getattr(tools, '_su2_serial', 0)+1
    params['handle'] += f':{serial}'
    params['polygon'] = [[float(x), float(y)] for x, y in polygon]
    kept = False
    try:
        result = await volume_ops.request('select.frustum', params, ref)
        if serial == tools._su2_serial and getattr(tools._volumeRef(), 'key', None) == ref.key:
            kept = True
            tools._su2_selection = None
            return tools._setSelection(VolumeSelection(ref, params['handle'], result))
        return tools.selection
    finally:
        if not kept and volume_ops.isHeld(ref):
            from su2flow_ui.core_utils import tasks
            # Behind the selection in the queue of the worker, so nothing is left there.
            tasks.spawn(volume_ops.request('select.release', {'handle': params['handle']}, ref),
                        owner=tasks.PROJECT, name='release selection', report=False)


async def export(tools, path):
    chosen = tools.selection
    return await to_file(write, client.viewOf(chosen.ref).internal(), chosen.ids, path)


def install(cls):
    from su2flow_ui.core_utils import tasks
    from su2flow_ui.view.results.graphics.graphic_view import GraphicViewsProvider
    from su2flow_ui.view.results.graphics.viewport_interaction import VolumeSelection
    if getattr(cls, '_su2_worker', False):
        return
    cls._su2_worker = True

    direct, clear = cls._selectVolume, cls.clearSelection

    @wraps(direct)
    def select_volume(self, polygon):
        if not _local(self._volumeRef()):
            return direct(self, polygon)

        async def run():
            try:
                await select(self, polygon)
            except LookupError:         # the graphic was read again or closed
                pass
        self._tell(self.tr('Selecting cells…'))
        tasks.spawn(run(), owner=self, name='select cells')
        return self.selection
    cls._selectVolume = select_volume

    @wraps(clear)
    def clear_selection(self):
        self._su2_serial = getattr(self, '_su2_serial', 0)+1        # a running selection must not come back
        return clear(self)
    cls.clearSelection = clear_selection

    waits = cls.selectPolygonAsync

    @wraps(waits)
    async def polygon_async(self, polygon, visibleOnly=None):
        from su2flow_ui.view.results.graphics.viewport_interaction import TOOL_SELECT_POLYGON, TOOL_SELECT_RECT
        visible = self.selectVisibleOnly if visibleOnly is None else bool(visibleOnly)
        if visible or not _local(self._volumeRef()):
            return await waits(self, polygon, visibleOnly)
        if self._tool in (TOOL_SELECT_RECT, TOOL_SELECT_POLYGON):
            self.cancelTool()
        return await select(self, polygon)
    cls.selectPolygonAsync = polygon_async

    writes = cls._extractVolumeSelection

    @wraps(writes)
    def extract_volume(self, path):
        if not _local(self.selection.ref):
            return writes(self, path)

        async def run():
            text = self.tr('Could not write {}')
            try:
                if await export(self, path) is not None:
                    text = self.tr('Selection written to {}')
            except LookupError:
                pass
            self._tell(text.format(path))
        self._tell(self.tr('Writing {}…').format(path))
        tasks.spawn(run(), owner=tasks.PROJECT, name='extract selection')
        return None
    cls._extractVolumeSelection = extract_volume

    api_select, api_extract = GraphicViewsProvider.selectCells, GraphicViewsProvider.extractSelection

    @wraps(api_select)
    def cells_select(self, polygon, visible_only=None, graphic=None):
        _view, tools = self._tools(graphic)
        visible = tools.selectVisibleOnly if visible_only is None else bool(visible_only)
        if visible or not _local(tools._volumeRef()):
            return api_select(self, polygon, visible_only, graphic)

        async def answer():
            await tools.selectPolygonAsync([tuple(float(v) for v in p) for p in polygon], False)
            return self.selection(graphic)
        return answer()
    GraphicViewsProvider.selectCells = cells_select

    @wraps(api_extract)
    def selection_extract(self, path, graphic=None):
        from su2flow_ui.commands.errors import ExecutionFailed
        _view, tools = self._tools(graphic)
        chosen = tools.selection
        if not isinstance(chosen, VolumeSelection) or not _local(chosen.ref):
            return api_extract(self, path, graphic)

        async def answer():
            cells = await export(tools, path)
            if cells is None:
                raise ExecutionFailed(f'Could not write {path}', reason='not_written')
            return {'path': str(path), 'cells': cells}
        return answer()
    GraphicViewsProvider.extractSelection = selection_extract
