"""A saved graphic belongs to a mesh and a field. It shows the newest result of that mesh.

``desktop_snapshot_context`` marks a graphic of one steady solution with the digest of mesh and result.
Here the mark moves on when another result of the same mesh is loaded, and the graphics are read again.
Exported images keep the digest of the result they show.
"""
import asyncio
import logging

from core.source_store import StoredBytes, digest_of

MESH = "su2.mesh"           # stored beside the digest of the result
DELAY = .4                  # seconds: after the page has read the graphics on the screen

log = logging.getLogger(__name__)


def mesh_identity(window):
    """Digest of the loaded mesh, or None."""
    mesh = getattr(window, "su2_raw_mesh", None)
    if not isinstance(mesh, (bytes, StoredBytes)) or not mesh:
        return None
    cached = getattr(window.su2_snapshot, "_su2_mesh_digest", None)
    if cached is None or cached[0] is not mesh:
        cached = window.su2_snapshot._su2_mesh_digest = mesh, digest_of(mesh)
    return cached[1]


def _loaded(window):
    """(mark, time) of the loaded result: a digest without a time, or None with the selected time of a series."""
    import su2_results
    from . import desktop_snapshot_context as snapshots
    if snapshots.standalone(window):
        return snapshots.identity(window), snapshots.MARKER
    if (su2_results.active(window) and getattr(window, "su2_frames", None)
            and getattr(window, "su2_snapshot", None) is not None):
        from .desktop_series import times
        return None, times(window)["selected"]
    return None


def follow(graphic, window):
    """Move the marked ``graphic`` to the loaded result when that has its mesh. True when it has times now."""
    from .desktop_snapshot_context import SOURCE
    found, options = _loaded(window), graphic.renderOptions
    if found is None:
        return False
    source, time = found
    mesh, known = mesh_identity(window), options.get(MESH)
    if source is not None and options.get(SOURCE) == source:
        if known is None:           # stored with the next change of the graphic
            options[MESH] = mesh
        return False
    if known not in (None, mesh):
        return False
    options[MESH] = mesh
    if source is None:
        options.pop(SOURCE, None)
    else:
        options[SOURCE] = source
    graphic.time = time
    _store(graphic)
    if known is None:
        window.appendConsole(f"{graphic.name} was saved by an older version without a note of its mesh. "
                             "It shows the loaded result now.\n")
    return source is None


def _store(graphic):
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    if GraphicsDB().getVisualReports().get(graphic.uuid) is graphic:
        graphic.saveToCoreDB()


def _current(graphic, window):
    return getattr(graphic, "_su2_read", None) is getattr(window, "su2_snapshot", None)


async def read_again(graphic):
    """Read ``graphic``. A result that is replaced during the read is read once more. False when it cannot be drawn."""
    from .desktop_snapshot_context import SnapshotError, refusal
    for last in (False, True):
        try:
            await graphic.updatePolyMesh()
            return True
        except SnapshotError:
            if refusal(graphic) is not None:
                return False
            if last:
                raise


async def redraw(window):
    """Read every graphic that still holds an earlier result. The ones on the screen come last, the page reads them."""
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    snapshot = window.su2_snapshot
    await asyncio.sleep(DELAY)
    shown = set(_shown(window))
    for graphic in sorted(GraphicsDB().getVisualReports().values(), key=lambda g: g.uuid in shown):
        if window.su2_snapshot is not snapshot:
            return                  # a newer result has its own turn
        if (not graphic.getScaffolds() or _current(graphic, window)
                or GraphicsDB().getVisualReports().get(graphic.uuid) is not graphic or _problem(graphic) is not None):
            continue
        try:
            await read_again(graphic)
        except Exception:  # noqa: BLE001 - one graphic must not stop the others
            graphic.notRefreshed = True
            log.exception("graphic %s could not be read from the new result", graphic.uuid)
            from su2flow_ui.view.results.graphics import results_notice
            results_notice.tell(f"{graphic.name} could not be read from the new result. It shows the earlier one.")


def _problem(graphic):
    """Why ``graphic`` cannot be drawn. Loading a result never fails because of one graphic."""
    from .desktop_snapshot_context import refusal
    try:
        return refusal(graphic)
    except Exception:  # noqa: BLE001
        log.exception("graphic %s could not be checked", graphic.uuid)
        return "This graphic cannot be drawn from the loaded result."


def _shown(window):
    from su2flow_ui.view.results.workspace.graphics_viewport_host import GraphicsViewportHost
    return [uid for host in window.findChildren(GraphicsViewportHost) for uid in host.activeGraphicUids()]


def changed(window):
    """Another result is loaded: move the graphics to it, clear what it cannot draw, read the rest again."""
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from su2flow_ui.view.results.graphics import results_notice
    from su2flow_ui.view.results.workspace.graphics_viewport_host import GraphicsViewportHost
    from .desktop_snapshot_context import tagged
    problems = {uid: _problem(graphic) for uid, graphic in list(GraphicsDB().getVisualReports().items()) if tagged(graphic)}
    for host in window.findChildren(GraphicsViewportHost):
        current = getattr(host.currentView(), "_graphic", None)
        if tagged(current) and current.uuid not in problems:
            problems[current.uuid] = _problem(current)       # shown but not stored
        for uid in reversed(host.activeGraphicUids()):      # what lies over the first one goes first
            if not problems.get(uid):
                continue
            graphic = GraphicsDB().getVisualReports().get(uid, current)
            if current is not None and uid == current.uuid:
                host.clear()
            else:
                host.removeOverlay(uid)
            results_notice.tell(f"{graphic.name}: {problems[uid]}", host)
    if getattr(window, "su2_solution", None) is None or not GraphicsDB().getVisualReports():
        return
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return                      # no event loop, for example in a test
    from su2flow_ui.core_utils.tasks import spawn
    spawn(redraw(window), name="su2-graphics")


def install():
    """Remember which result a graphic was read from."""
    from su2flow_ui.app import app
    from su2flow_ui.base.graphic.graphic import Graphic
    update = Graphic.updatePolyMesh
    if getattr(update, "_su2_result", False):
        return

    async def update_mesh(graphic):
        snapshot = getattr(app.window, "su2_snapshot", None)
        await update(graphic)
        graphic._su2_read = snapshot

    update_mesh._su2_result = True
    Graphic.updatePolyMesh = update_mesh
