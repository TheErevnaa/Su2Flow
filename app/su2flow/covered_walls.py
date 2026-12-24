"""Boundary faces that an SU2 field covers are left out while the camera moves.

A field of the SU2 overlay is drawn on the outer surface of the volume. The boundary patches
of the same mesh lie on exactly the same faces, so each frame drew all of them twice and only
the field was seen. While the camera moves, translucent patches, as on the Results page, are hidden inside single render calls.
Between frames, at rest, in pictures and while picking nothing changes. Opaque patches stay:
they have the same depth as the field and show through it in places. Without depth peeling the
samples at the rim of the field would mix with them, so they stay then too.
"""


def _planes(mapper):
    planes = mapper.GetClippingPlanes()
    return {planes.GetItem(i) for i in range(planes.GetNumberOfItems())} if planes else set()


def _placed(actor):
    """Whether the actor is moved, turned or scaled away from its points."""
    matrix = actor.GetMatrix()
    return any(matrix.GetElement(i, j) != (i == j) for i in range(4) for j in range(4))


def opaque(actor):
    """The field hides whatever lies on its faces."""
    prop, mapper = actor.GetProperty(), actor.GetMapper()
    if (prop.GetRepresentation() != 2 or prop.GetOpacity() < 1 or prop.GetFrontfaceCulling() or prop.GetBackfaceCulling()
            or actor.GetForceTranslucent()):
        return False
    table = mapper.GetLookupTable() if mapper.GetScalarVisibility() else None
    return table is None or bool(table.IsOpaque())


def patches(window):
    """Points of the patches that lie on the faces of the drawn volume, by address.

    su2_results.prepare_region compares the coordinates of every patch with those of the volume.
    A moved mesh has new points, so its patches do not match the actors of the first mesh."""
    import su2_results
    blocks = getattr(window, 'su2_blocks', None) or {}
    block = blocks.get(su2_results.region(window))
    if block is None:
        return None, set()
    return block['internalMesh'].dataSet, {info.dataSet.GetPoints().GetAddressAsString('')
                                          for info in block['boundary'].values() if info.dataSet.GetPoints()}


class CoveredWalls:
    """Follows one overlay actor on one renderer. ``detail`` is the OverlayDetail of the same view,
    ``pieces()`` the block drawing of the field, or None. ``full(wall)`` is the own mapper of a
    patch, also while its reduced copy is on screen."""

    def __init__(self, renderer, detail, pieces=lambda: None, full=lambda wall: wall.GetMapper()):
        self.renderer, self.detail, self.pieces, self.full = renderer, detail, pieces, full
        self.actor, self.volume, self.points, self.hidden = None, None, set(), []
        # After the first-draw stager (10) and view_detail (5), which decide how the field is drawn.
        self._tags = [renderer.AddObserver('StartEvent', self._begin, 4.),
                      renderer.AddObserver('EndEvent', self._finish, 4.)]

    def detach(self):
        self.clear()
        for tag in self._tags:
            self.renderer.RemoveObserver(tag)
        self._tags = []

    def clear(self):
        self._finish()
        self.actor, self.volume, self.points = None, None, set()

    def follow(self, window, actor):
        self.clear()
        volume, points = patches(window)
        # The curved elements of a DG field have points of their own.
        if volume is not None and actor.GetMapper().GetInput() is volume:
            self.actor, self.volume, self.points = actor, volume, points

    def _shown(self):
        """The whole field is in this frame."""
        draw = self.pieces()
        if draw is not None and draw.actor is self.actor and draw._frame is not None:
            return draw.complete and len(draw._frame) == len(draw.pieces)
        return bool(self.actor.GetVisibility())

    def _begin(self, *_):
        if (self.actor is None or self.hidden or not self.detail.moving or self.detail.paused
                or not self.renderer.GetUseDepthPeeling()
                or self.renderer.GetSelector() is not None or not self.renderer.HasViewProp(self.actor)
                or self.actor.GetMapper().GetInput() is not self.volume or not self._shown()
                or not opaque(self.actor) or _placed(self.actor)):
            return
        from su2flow_ui.mesh.mesh_model import isMeshPart
        planes = _planes(self.actor.GetMapper())
        actors = self.renderer.GetActors()
        for i in range(actors.GetNumberOfItems()):
            wall = actors.GetItemAsObject(i)
            if not isMeshPart(wall) or not wall.GetVisibility() or wall.GetProperty().GetRepresentation() != 2:
                continue
            if wall.GetProperty().GetOpacity() >= 1:
                continue
            if self._covered(wall, planes):
                wall.VisibilityOff()
                self.hidden.append(wall)

    def _covered(self, wall, planes):
        mapper = self.full(wall)
        data = mapper.GetInput() if mapper is not None else None
        return (data is not None and data.GetPoints() is not None and data.GetNumberOfPolys() == data.GetNumberOfCells()
                and data.GetPoints().GetAddressAsString('') in self.points
                and _planes(mapper) == planes and not _placed(wall))

    def _finish(self, *_):
        walls, self.hidden = self.hidden, []
        for wall in walls:
            wall.VisibilityOn()


def follow(window, view, actor):
    """Follow the field just drawn on ``view``. Call after view_detail.follow."""
    walls = getattr(view, '_su2_covered_walls', None)
    if walls is None:
        reduced = getattr(view, 'interactionDetail', None)
        options = {} if reduced is None else dict(full=reduced.fullMapper)
        walls = view._su2_covered_walls = CoveredWalls(
            view.view().renderer(), view._su2_overlay_detail, lambda: getattr(view, '_su2_block_draw', None), **options)
    walls.follow(window, actor)


def clear(view):
    walls = getattr(view, '_su2_covered_walls', None)
    if walls is not None:
        walls.clear()
