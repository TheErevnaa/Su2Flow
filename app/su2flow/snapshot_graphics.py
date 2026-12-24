"""New graphics of a single steady solution where FoamFlow 1.1.7 asks for a time.

``desktop_snapshot_context`` makes untimed contours and vectors. This module
adds pathlines, the plain graphic, the vortex, oil-flow and mesh-quality
graphics, and the Surface Editor's Use it menu. The
graphic keeps the time ``snapshot`` and the digest of its source. No physical
time is invented.
"""
from functools import wraps

from . import desktop_snapshot_context as snapshots


def pathlines(quick, window, fields):
    """The unsaved pathlines graphic, or ValueError with the reason."""
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    snapshots._velocity_context(window)
    velocity = [f for f in fields if getSolverFieldName(f) == "U"]
    if not velocity:
        raise ValueError("Pathlines need the SU2 Velocity field.")
    graphic = quick("pathlines", [snapshots.MARKER], velocity)
    graphic.renderOptions[snapshots.SOURCE] = snapshots.identity(window)
    return graphic


def untimed():
    """([time mark], options) for a graphic of the loaded steady solution, else ([], {})."""
    from su2flow_ui.app import app
    if not snapshots.standalone(app.window):
        return [], {}
    return [snapshots.MARKER], {snapshots.SOURCE: snapshots.identity(app.window)}


def new_graphic(preset):
    """An unsaved graphic of the loaded solution. ``custom`` starts as a plain contour."""
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from su2flow_ui.view.results.workspace import quick_graphic
    graphic = quick_graphic.newQuickGraphic("contour" if preset == "custom" else preset, [],
                                            quick_graphic._availableFields())
    if preset == "custom":
        graphic.name = GraphicsDB().getNewGraphicName("graphic")
    return graphic


def add_surface(graphic, uid):
    from su2flow_ui.base.graphic.display_item import DisplayItem
    item = DisplayItem(scaffoldUuid=uid)
    graphic.displayItems[uid] = item
    item.instanceUpdated.asyncConnect(graphic._displayItemUpdated)


def install():
    from su2flow_ui.app import app
    from su2flow_ui.view.results.graphics.graphic_dialog import GraphicDialog
    from su2flow_ui.view.results.workspace import quick_graphic, results_workspace_page as pages
    from su2flow_ui.view.results.workspace.surface_editor import SurfaceEditor

    Page = pages.ResultsWorkspacePage
    quick, new, draw = quick_graphic.newQuickGraphic, Page._newGraphic, SurfaceEditor.drawOn
    if getattr(quick, "_su2_untimed", False):
        return

    @wraps(quick)
    def make(preset, times, fields):
        if preset != "pathlines" or times or not snapshots.standalone(app.window):
            return quick(preset, times, fields)
        return pathlines(quick, app.window, fields)

    def show(page, graphic, preset, creating):
        """The tabbed editor, or the dialog in the Classic shell, as the base does."""
        times = [snapshots.MARKER]
        if not pages.isClassicShell():
            return page._createInEditor(graphic, preset, times)
        dialog = GraphicDialog(page, graphic, times)
        if creating:
            dialog.creating = True
        dialog.accepted.connect(lambda: page._startTask(page._commitGraphicCreated(graphic, preset)))
        page._showModeless(dialog)
        return dialog

    async def create(page, preset="custom"):
        if (preset not in ("custom", "pathlines") or not snapshots.standalone(app.window)
                or not page._userSurfaceCount()):
            return await new(page, preset)
        try:
            graphic = new_graphic(preset)
        except ValueError as exc:
            return quick_graphic._warn(page, str(exc))
        show(page, graphic, preset, True)

    @wraps(draw)
    def draw_on(editor, preset):
        page = editor._workspace()
        if (page is None or editor._scaffold is None or editor._isNew
                or not snapshots.standalone(app.window)):
            return draw(editor, preset)
        try:
            graphic = new_graphic(preset)
        except ValueError as exc:
            editor._setError(str(exc))
            return None
        add_surface(graphic, editor._scaffold.uuid)
        return show(page, graphic, preset, False)

    make._su2_untimed = True
    quick_graphic.newQuickGraphic = make
    Page._newGraphic = create
    SurfaceEditor.drawOn = draw_on
