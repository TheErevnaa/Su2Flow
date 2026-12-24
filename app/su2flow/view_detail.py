"""Reduced drawing of the SU2 scalar overlay while the camera moves.

FoamFlow 1.1.7 reduces only boundary parts coloured by cells. The SU2 overlay is
one mapper on the volume, coloured by point values. A reduced copy replaces its
mapper inside single render calls, so picking, calculations and exports always
find the full data on the actor. Thresholds and clustering are the 1.1.7 ones.
"""
import logging

logger = logging.getLogger(__name__)


def reduced(data, key, cell, edges, bounds):
    """Worker job: a clustered surface with the field on cells, or None when not needed."""
    from vtkmodules.vtkFiltersCore import vtkPointDataToCellData
    from vtkmodules.vtkFiltersGeometry import vtkDataSetSurfaceFilter
    from su2flow_ui.base.render import draw_staging
    from su2flow_ui.base.render.interaction import interaction_lod
    surface = vtkDataSetSurfaceFilter()
    surface.SetInputData(data)
    surface.Update()
    out = surface.GetOutput()
    if not draw_staging.lodWanted(draw_staging.triangleCount(out), edges):
        return None
    if not cell:
        average = vtkPointDataToCellData()
        average.ProcessAllArraysOff()
        average.AddPointDataArray(key)
        average.SetInputData(out)
        average.Update()
        out = average.GetOutput()
    return interaction_lod.reduce(out, interaction_lod.TARGET_TRIANGLES, bounds)


class OverlayDetail:
    def __init__(self, renderer, interactor, spawn=None):
        self.renderer = renderer
        self.spawn = spawn or self._spawn
        self.moving = self.paused = False
        self.actor = self.full = self.standin = None
        self.source = None
        self.token = 0
        self._observers = [
            (interactor, interactor.AddObserver('StartInteractionEvent', lambda *_: self._move(True), 1.)),
            (interactor, interactor.AddObserver('EndInteractionEvent', lambda *_: self._move(False), 1.)),
            (renderer, renderer.AddObserver('StartEvent', self._begin, 5.)),
            (renderer, renderer.AddObserver('EndEvent', self._finish, -5.))]

    def detach(self):
        self.clear()
        for owner, tag in self._observers:
            owner.RemoveObserver(tag)
        self._observers = []

    def clear(self):
        self._finish()
        self.token += 1
        self.actor = self.standin = self.source = None

    def _move(self, on):
        self.moving = on

    @staticmethod
    def _identity(data):
        return data.GetAddressAsString(''), data.GetMTime()

    def follow(self, actor, key, cell):
        """Watch a new overlay. Large ones get a reduced copy, made on the VTK worker."""
        from su2flow_ui.base.render import draw_staging
        self.clear()
        data = actor.GetMapper().GetInput()
        edges = draw_staging.edgesShown(actor)
        if not draw_staging.lodWanted(draw_staging.triangleCount(data), edges):
            return
        self.actor, self.source = actor, self._identity(data)
        bounds = data.GetBounds()       # fills the shared bounds cache before the worker reads
        view = data.NewInstance()
        view.ShallowCopy(data)
        self.spawn(self._build(self.token, (view, key, cell, edges, bounds), key))

    @staticmethod
    def _spawn(work):
        from su2flow_ui.core_utils.tasks import spawn
        try:
            return spawn(work, name='su2-overlay-detail', report=False)
        except RuntimeError:            # no event loop: draw in full
            work.close()

    async def _build(self, token, args, key):
        from su2flow_core.vtk_threads import vtk_run_in_thread
        try:
            data = await vtk_run_in_thread(reduced, *args)
        except Exception:               # the overlay is then drawn in full
            logger.warning('The reduced SU2 overlay was not built.', exc_info=True)
            return
        if token == self.token and data is not None and data.GetNumberOfCells():
            self._install(data, key)

    def _install(self, data, key):
        from vtkmodules.vtkRenderingCore import vtkPolyDataMapper
        mapper = vtkPolyDataMapper()
        mapper.SetInputData(data)
        self.standin = mapper, key

    def _begin(self, *_):
        if not self.moving or self.paused or self.standin is None or self.full is not None:
            return
        full = self.actor.GetMapper()
        if self._identity(full.GetInput()) != self.source:
            return
        from su2flow_ui.base.render.interaction.interaction_lod import _copyMapperState
        mapper, key = self.standin
        _copyMapperState(mapper, full)
        mapper.SetScalarModeToUseCellFieldData()
        mapper.SelectColorArray(key)
        self.full = full
        self.actor.SetMapper(mapper)

    def _finish(self, *_):
        if self.full is not None:
            self.actor.SetMapper(self.full)
            self.full = None


def follow(view, actor, key, cell):
    """The overlay detail of one canvas, made on first use."""
    detail = getattr(view, '_su2_overlay_detail', None)
    if detail is None:
        widget = view.view()
        detail = view._su2_overlay_detail = OverlayDetail(widget.renderer(), widget.interactor())
    detail.follow(actor, key, cell)


def clear(view):
    detail = getattr(view, '_su2_overlay_detail', None)
    if detail is not None:
        detail.clear()


class full_detail:
    """Draw everything while an image is taken, even during a drag."""

    def __init__(self, view):
        self.detail = getattr(view, '_su2_overlay_detail', None)

    def __enter__(self):
        if self.detail is not None:
            self.detail.paused = True

    def __exit__(self, *_):
        if self.detail is not None:
            self.detail.paused = False
