"""Cell edges of a large SU2 field are left out while the camera moves and frames are slow.

Edges take most of a frame: 5.8 million triangles on an integrated graphics processor need 20 ms
in colour and 70 ms with edges. The first frames of each drag are drawn in full and timed.
Only if they miss 20 frames a second, the following ones show the same colours without edges.
The change lasts for single render calls. The frame after release, pictures and picking
always have the edges.
"""
import time

#: 20 frames a second. A graphics card that reaches this keeps its edges while turning.
BUDGET = .05
#: The first frame of a field also uploads it, so the faster of two frames decides.
PROBES = 2


class MovingEdges:
    """Follows one overlay actor. ``detail`` is the OverlayDetail of the same view."""

    def __init__(self, renderer, detail, clock=time.perf_counter):
        self.renderer, self.detail, self.clock = renderer, detail, clock
        self.actor = self.hidden = self.start = None
        self.times = []
        # Around the first-draw stager (10), the blocks (11) and view_detail (5).
        self._tags = [renderer.AddObserver('StartEvent', self._begin, 20.),
                      renderer.AddObserver('EndEvent', self._finish, -20.)]

    def detach(self):
        self.clear()
        for tag in self._tags:
            self.renderer.RemoveObserver(tag)
        self._tags = []

    def clear(self):
        self._restore()
        self.actor, self.start, self.times = None, None, []

    def follow(self, actor):
        from su2flow_ui.base.render import draw_staging
        self.clear()
        if draw_staging.triangleCount(actor.GetMapper().GetInput()) > draw_staging.STAGE_ABOVE_TRIANGLES:
            self.actor = actor

    @property
    def slow(self):
        return len(self.times) >= PROBES and min(self.times) > BUDGET

    def _wait(self):
        """The graphics processor works behind the program. Its time counts."""
        self.renderer.GetRenderWindow().WaitForCompletion()

    def _begin(self, *_):
        self._restore()
        self.start = None
        if not self.detail.moving:
            self.times = []             # each drag is timed again
            return
        if (self.actor is None or self.detail.paused or self.detail.standin is not None
                or self.renderer.GetSelector() is not None or not self.renderer.HasViewProp(self.actor)
                or not self.actor.GetVisibility()):
            return
        prop = self.actor.GetProperty()
        if not prop.GetEdgeVisibility() or prop.GetRepresentation() != 2:
            return
        if self.slow:
            prop.EdgeVisibilityOff()
            self.hidden = prop
        elif len(self.times) < PROBES:
            self._wait()
            self.start = self.clock()

    def _finish(self, *_):
        self._restore()
        if self.start is not None:
            self._wait()
            self.times.append(self.clock() - self.start)
            self.start = None

    def _restore(self):
        prop, self.hidden = self.hidden, None
        if prop is not None:
            prop.EdgeVisibilityOn()


def follow(view, actor):
    """Follow the field just drawn on ``view``. Call after view_detail.follow."""
    edges = getattr(view, '_su2_moving_edges', None)
    if edges is None:
        edges = view._su2_moving_edges = MovingEdges(view.view().renderer(), view._su2_overlay_detail)
    edges.follow(actor)


def clear(view):
    edges = getattr(view, '_su2_moving_edges', None)
    if edges is not None:
        edges.clear()
