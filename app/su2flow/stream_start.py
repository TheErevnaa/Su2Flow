"""How new streamlines start: where they are seeded and how they stand out."""


def in_front(mapper) -> None:
    """Draw the lines a little in front of a surface they lie in, seen from either side."""
    mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -4)
    mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(0, -4)


def contour_shown(viewport) -> bool:
    """A surface coloured by a field is in the view."""
    from su2flow_ui.base.graphic.graphic_kind import workspaceKind
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB

    for uid in viewport.activeGraphicUids():
        graphic = GraphicsDB().getVisualReports().get(uid)
        if graphic is None or workspaceKind(graphic) != 'contour' or not viewport.graphicShown(uid):
            continue
        if any(item.visibility and not item.solidColor for item in graphic.displayItems.values()):
            return True
    return False


def line_colour(viewport):
    """One colour that reads on the background when a contour is shown, else None (field colours)."""
    from su2flow_ui.view.results.graphics import legend_layout

    view = viewport.currentView()
    if view is None or not contour_shown(viewport):
        return None
    return legend_layout.textColourFor(view._view.renderer().GetBackground())


def prepare(item, viewport) -> None:
    """One new streamline display item. Other items are left as they are."""
    from PySide6.QtGui import QColor
    from su2flow import planar_view

    if not getattr(item, 'streamlinesOn', False):
        return
    if planar_view.flat_case() and 'seed.type' not in item.properties:
        from su2flow_ui.base.render import seed_defaults
        from su2flow_ui.view.results.workspace.surface_geometry import meshBounds
        bounds = seed_defaults.validBounds(meshBounds())
        if bounds is not None:          # a flat case: a line across the inflow, traced both ways
            item.properties['seed.type'] = 'line'
            item.properties.update(seed_defaults.asProps(seed_defaults.defaultGeometry('line', bounds)))
            item.streamlinesIntegrateForward = item.streamlinesIntegrateBackward = True
    colour = line_colour(viewport)
    if colour is not None:
        item.solidColor = True
        item.color = QColor.fromRgbF(*colour)


def prepare_graphic(graphic, viewport) -> None:
    for item in getattr(graphic, 'displayItems', {}).values():
        try:
            prepare(item, viewport)
        except Exception:               # the graphic is still made, as before
            import logging
            logging.getLogger(__name__).debug('streamlines: start settings skipped', exc_info=True)
