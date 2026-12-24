"""First picture of a large SU2 field, one block of the surface after another.

The first frame of a field uploads its whole surface, which holds the window. Here the
surface is made once by the volume service, cut into blocks, and each frame adds one block.
The original actor stays in the view for picking, bounds and exports. Only inside a render
call the blocks stand in for it. Limits are the FoamFlow 1.1.7 ones.
"""
from contextlib import contextmanager
from functools import wraps
import logging
import weakref

logger = logging.getLogger(__name__)

_immediate = 0
_draws = weakref.WeakSet()


@contextmanager
def immediate():
    """Draw fields at once inside this block, for pictures that are saved directly."""
    global _immediate
    _immediate += 1
    try:
        yield
    finally:
        _immediate -= 1


def draw_everything():
    """Capture hook: the next frame shows the complete field."""
    for draw in list(_draws):
        draw.whole = True


class BlockDraw:
    """The blocks of one overlay actor on one renderer.

    ``again()`` asks for another frame. ``step(shown, total)`` reports each frame and
    ``done()`` the last one. ``detail`` is the reduced drawing of view_detail, or None."""

    def __init__(self, renderer, actor, again=None, step=None, done=None, detail=None):
        self.renderer, self.actor = renderer, actor
        self.again, self.step, self.done, self.detail = again, step, done, detail
        self.mapper = actor.GetMapper()
        self.source = self._identity()
        self.pieces, self.shown, self.whole = None, 0, False
        self._frame = None
        # Before the 1.1.7 first-draw stager (10) and view_detail (5), and after both at the end.
        self._tags = [renderer.AddObserver('StartEvent', self._begin, 11.),
                      renderer.AddObserver('EndEvent', self._finish, -11.)]
        _draws.add(self)

    def _identity(self):
        data = self.mapper.GetInput()
        return data.GetAddressAsString(''), data.GetMTime()

    @property
    def complete(self):
        return self.pieces is not None and self.shown >= len(self.pieces)

    def install(self, blocks, key, cell):
        """Take over the finished blocks. The next frames draw them."""
        from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper
        pieces = []
        for data in blocks:
            mapper = vtkPolyDataMapper()
            mapper.SetInputData(data)
            piece = vtkActor()
            piece.SetMapper(mapper)
            piece.PickableOff()
            piece.VisibilityOff()
            self.renderer.AddActor(piece)
            pieces.append(piece)
        self.pieces, self.key, self.cell = pieces, key, cell

    def _copy_state(self):
        from su2flow_ui.base.render.interaction.interaction_lod import _copyMapperState
        for piece in self.pieces:
            mapper = piece.GetMapper()
            _copyMapperState(mapper, self.mapper)
            if self.cell:
                mapper.SetScalarModeToUseCellFieldData()
            else:
                mapper.SetScalarModeToUsePointFieldData()
            if mapper.GetArrayName() != self.key:
                mapper.SelectColorArray(self.key)
            for name in ('Property', 'BackfaceProperty', 'ShaderProperty', 'UserTransform'):
                value = getattr(self.actor, 'Get' + name)()
                if getattr(piece, 'Get' + name)() is not value and value is not None:
                    getattr(piece, 'Set' + name)(value)
            piece.SetPosition(self.actor.GetPosition())
            piece.SetScale(self.actor.GetScale())
            piece.SetOrientation(self.actor.GetOrientation())
            piece.SetOrigin(self.actor.GetOrigin())

    def _original(self):
        """This frame needs the actor itself."""
        detail = self.detail() if callable(self.detail) else self.detail
        paused = detail is not None and detail.paused
        if self.renderer.GetSelector() is not None or self.actor.GetMapper() is not self.mapper:
            return True
        if (self.whole or paused) and not self.complete:
            return True
        return detail is not None and detail.moving and not paused and detail.standin is not None

    def _begin(self, *_):
        if self._frame is not None or not self.actor.GetVisibility():
            return
        if not self.renderer.HasViewProp(self.actor):
            self.close()
            return
        if self.source != self._identity():
            self.close()                # other data: the actor draws itself
            return
        if self._original():
            return
        self.actor.VisibilityOff()
        drawn = []
        if self.pieces is not None:
            self._copy_state()
            drawn = self.pieces[:self.shown + 1]
            for piece in drawn:
                piece.VisibilityOn()
        self._frame = drawn

    def _finish(self, *_):
        if self.renderer.GetSelector() is None:
            self.whole = False
        if self._frame is None:
            return
        drawn, self._frame = self._frame, None
        for piece in drawn:
            piece.VisibilityOff()
        self.actor.VisibilityOn()
        if self.pieces is None or len(drawn) <= self.shown:
            return
        self.shown = len(drawn)
        if self.step is not None:
            self.step(self.shown, len(self.pieces))
        if self.complete:
            if self.done is not None:
                self.done()
        elif self.again is not None:
            self.again()

    def close(self):
        """Give the actor its own drawing back and drop the blocks."""
        for tag in self._tags:
            self.renderer.RemoveObserver(tag)
        self._tags = []
        if self._frame is not None:
            self._frame = None
            self.actor.VisibilityOn()
        for piece in self.pieces or ():
            self.renderer.RemoveActor(piece)
        self.pieces = None
        _draws.discard(self)


def wanted(data, above=None):
    """The estimate of view_detail and the stager: two triangles per cell, no surface needed."""
    from su2flow_ui.base.render import draw_staging
    limit = draw_staging.STAGE_ABOVE_TRIANGLES if above is None else above
    return draw_staging.triangleCount(data) > limit


def _identity(window):
    """The loaded result. Another time of the same series is not a new load."""
    return (getattr(window, 'su2_geometry', None),
            getattr(window, 'su2_frames', None) or getattr(window, 'su2_solution', None))


def _first(window):
    """Whether this result has not been drawn since it was loaded."""
    now, before = _identity(window), window.__dict__.get('_su2_drawn_result')
    window._su2_drawn_result = now
    return before is None or any(a is not b for a, b in zip(now, before))


async def _surface(window, actor, key, cell, progress, cancel):
    """Blocks in drawing order, from the data process or the worker of this window."""
    import su2_results
    from . import volume_service as service
    data = actor.GetMapper().GetInput()
    region = su2_results.region(window)
    same = data is window.su2_blocks[region]['internalMesh'].dataSet
    params = dict(field=key, cell=cell)
    # DG element values are drawn on a volume that only this window has.
    options = {} if same else dict(grid=data)
    result = await service.run(window, 'su2.surface', params, progress=progress, cancel=cancel,
                               latest='su2.surface', **options)
    return [result.value[name] for name in sorted(result.value, key=int)]


async def draw(window, view, state, key, cell):
    """Build and draw one field. Cancel removes it, a failure draws it in one piece."""
    import asyncio
    from . import volume_service as service
    finished = asyncio.Event()

    def current():
        return getattr(view, '_su2_block_draw', None) is state and bool(state._tags)

    try:
        with service.waiting(window, 'Draw field', f'Drawing {key}…') as (cancel, progress):
            blocks = await _surface(window, state.actor, key, cell, progress, cancel)
            if not current():
                return
            if not blocks:
                state.close()
                view.refresh()
                return
            loop = asyncio.get_running_loop()
            state.again = lambda: loop.call_soon(render)
            state.step = lambda shown, total: progress(shown / total, f'block {shown} of {total}')
            state.done = finished.set

            def render():
                if current() and not cancel.is_set():
                    view.refresh()

            state.install(blocks, key, cell)
            view.refresh()
            waited, shown = 0, 0
            # A hidden view draws no frame. Its blocks then follow when it is shown again.
            while current() and not finished.is_set() and waited < 50:
                if cancel.is_set():
                    raise service.Cancelled()
                try:
                    await asyncio.wait_for(finished.wait(), .1)
                except asyncio.TimeoutError:
                    waited, shown = (waited + 1, shown) if state.shown == shown else (0, state.shown)
                    render()            # rendering may have been held by a worker job
    except service.Cancelled:
        if current():
            import su2_results
            su2_results.show_field(window)
            window._su2_drawn_result = None         # choosing the field again starts in blocks
            window.appendConsole(f'Drawing of {key} cancelled. Choose the field again to draw it.\n')
    except service.Superseded:
        pass
    except Exception:
        logger.warning('The field is drawn in one piece.', exc_info=True)
        if current():
            state.close()
            view.refresh()


def clear(view):
    state = getattr(view, '_su2_block_draw', None)
    if state is not None:
        state.close()
        view._su2_block_draw = None


def install():
    """Wrap the final show_field. Call after desktop_viewport.install."""
    import asyncio
    import su2_results
    from su2flow_ui.base.render import capture_settle
    from . import desktop_images, time_surface
    original = su2_results.show_field
    if getattr(original, '_su2_blocks', False):
        return
    build = su2_results.scalar_actor
    pending = []

    @wraps(build)
    def actor(window, key, cell):
        made = build(window, key, cell)
        if pending and pending[-1] is window:
            begin(window, made[0], key, cell)
        return made

    def begin(window, overlay, key, cell):
        """Hold the actor back before the first render inside show_field."""
        pending[-1] = None
        view = window.renderingView()
        first = _first(window)
        data = overlay.GetMapper().GetInput()
        surface = None if first else time_surface.of(window, data, key, cell)
        if surface is not None:         # another time, read in a worker together with its surface
            state = BlockDraw(view.view().renderer(), overlay,
                              detail=lambda: getattr(view, '_su2_overlay_detail', None))
            state.install([surface], key, cell)
            state.shown = 1
            view._su2_block_draw = state
            return
        if _immediate or not first or not wanted(data):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        from su2flow_ui.core_utils.tasks import spawn
        state = BlockDraw(view.view().renderer(), overlay,
                          detail=lambda: getattr(view, '_su2_overlay_detail', None))
        view._su2_block_draw = state
        loop.call_soon(lambda: spawn(draw(window, view, state, key, cell), name='su2-block-draw')
                       if state._tags else None)

    @wraps(original)
    def show(window, key=None, cell=False):
        clear(window.renderingView())
        pending.append(window)
        try:
            return original(window, key, cell)
        except Exception:
            clear(window.renderingView())
            raise
        finally:
            pending.pop()

    @wraps(desktop_images.show)
    def picture(*args, **kwargs):
        with immediate():
            return images(*args, **kwargs)

    images = desktop_images.show
    show._su2_blocks = True
    su2_results.scalar_actor = actor
    su2_results.show_field = show
    desktop_images.show = picture
    capture_settle.register(draw_everything)
