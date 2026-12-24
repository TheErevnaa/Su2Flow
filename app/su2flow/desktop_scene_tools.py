"""Bridge the original Scenes Tools page to the active SU2 viewport."""

import asyncio
from functools import wraps
from weakref import WeakSet

CAMERA = "results.scenes.camera_path"
SWEEP = "results.scenes.sweep"
_pages = WeakSet()


def _checked_after_edit(checked, before, after):
    """Retain exact names and transfer a unique pose only on a clear rename."""
    keep = checked - (before.keys() - after.keys())
    removed = before.keys() - after.keys()
    added = after.keys() - before.keys()
    for name in removed & checked:
        matches = [key for key in added if after[key] == before[name]]
        if len(matches) == 1 and sum(before[k] == before[name] for k in removed) == 1:
            keep.add(matches[0])
    return keep


def sync_named_views(page):
    """Refresh only the key-view row, leaving other unsaved Tools edits intact."""
    graphic = getattr(page._quietView(), "_graphic", None)
    if graphic is None:
        return
    previous = getattr(page, "_su2NamedViews", None)
    named = page._namedViews()
    if previous is None or previous[0] != graphic.uuid or list(previous[1]) != list(named):
        page._rebuildKeyViews(graphic)
    else:
        # A saved pose can be replaced while the list of labels stays the same.
        page._su2NamedViews = (graphic.uuid, named)


def _saved(event):
    data = event["data"]
    if not data.get("ok") or data.get("op") not in ("viewport.named_view.save", "results.graphic_edit.save"):
        return
    from shiboken6 import isValid
    for page in tuple(_pages):
        if isValid(page) and page.isVisible() and page.currentTab() == "tools":
            sync_named_views(page)


def _report_replaced():
    from su2flow_ui.view.shell.viewport_tools import ViewportCommandHost as Host
    save = Host.saveNamedView
    if getattr(save, '_su2_replaced', False):
        return

    def named(self, name):
        known = name in self.namedViews()
        return dict(save(self, name), replaced=known)
    named._su2_replaced = True
    Host.saveNamedView = named


def install():
    """Watch the existing graphic save events without polling or new controls."""
    _report_replaced()
    import su2_results
    from su2flow_ui.commands.events import publisher
    from su2flow_ui.view.results.workspace.scenes_page import ScenesPage
    from . import desktop_scene_export, desktop_scene_media

    from . import desktop_scene_macros
    desktop_scene_macros.install()
    desktop_scene_export.install()
    desktop_scene_media.install()
    from . import scene_su2_state
    scene_su2_state.install()
    rebuild = ScenesPage._rebuildKeyViews
    if getattr(rebuild, "_su2NamedViews", False):
        return

    @wraps(rebuild)
    def rebuild_views(page, graphic):
        if graphic is None or not su2_results.active(page.window()):
            _pages.discard(page)
            page._su2NamedViews = None
            return rebuild(page, graphic)
        previous = getattr(page, "_su2NamedViews", None)
        checked = {name for name, box in page._keyViewBoxes.items() if box.isChecked()}
        rebuild(page, graphic)
        named = page._namedViews()
        if previous is not None and previous[0] == graphic.uuid:
            checked = _checked_after_edit(checked, previous[1], named)
            for name, box in page._keyViewBoxes.items():
                box.setChecked(name in checked)
        page._su2NamedViews = (graphic.uuid, named)
        _pages.add(page)

    rebuild_views._su2NamedViews = True
    ScenesPage._rebuildKeyViews = rebuild_views
    publisher().subscribe(_saved, topics=("operation.finished",))


def describe(op, params):
    if op == CAMERA:
        specs = {
            "mode": dict(type="string", choices=["preview", "save"]),
            "views": dict(type="array", schema={"minItems": 2, "uniqueItems": True,
                "items": {"type": "string"}},
                description="Select key views in the page's row order. Null uses the checked views."),
            "duration": dict(type="number", schema={"minimum": 0.1, "maximum": 3600, "multipleOf": 0.1},
                             description="Seconds, in tenths."),
            "fps": dict(type="integer", schema={"minimum": 1, "maximum": 120}),
        }
    elif op == SWEEP:
        specs = {
            "axis": dict(type="string", choices=["X", "Y", "Z"]),
            "steps": dict(type="integer", schema={"minimum": 2, "maximum": 10000}),
        }
    else:
        return {}
    return {key: dict(specs[key], nullable=not arg["required"] and arg["default"] is None)
            for key, arg in params.items() if key in specs}


def _validate_camera(mode, views, duration, fps):
    if mode not in ("preview", "save"):
        raise ValueError("Choose preview or save.")
    if views is not None and (not isinstance(views, list) or len(views) < 2 or
                              any(not isinstance(v, str) or not v for v in views) or
                              len(views) != len(set(views))):
        raise ValueError("Select at least two distinct key-view names.")
    if duration is not None and (type(duration) not in (int, float) or
                                 not 0.1 <= duration <= 3600 or round(duration, 1) != duration):
        raise ValueError("Duration must be 0.1 to 3600 seconds in tenths.")
    if fps is not None and (type(fps) is not int or not 1 <= fps <= 120):
        raise ValueError("Frame rate must be a whole number from 1 to 120.")


def _validate_sweep(axis, steps):
    if axis not in ("X", "Y", "Z"):
        raise ValueError("Select the X, Y or Z axis.")
    if type(steps) is not int or not 2 <= steps <= 10000:
        raise ValueError("Enter 2 to 10000 steps.")


def _require_idle(page, run_sweep):
    preview = page._cameraPreview
    if preview is not None and preview.isActive():
        raise ValueError("Wait for the current camera preview to finish.")
    # The original provider returns only 'started'. Its page schedules runSweep
    # directly on the desktop loop, including for sweeps begun via the UI.
    # The task stays live through the final plane restoration and refresh.
    if any(getattr(task.get_coro(), "cr_code", None) is run_sweep.__code__
           for task in asyncio.all_tasks()):
        raise ValueError("Wait for the current sweep to restore the clip plane.")


def _run(window, op, **args):
    from su2flow_ui.commands import session, CommandError
    from su2flow_ui.commands.shell import host
    from su2flow_ui.view.results.graphics import scene_tools
    import su2_results

    provider = host.attached("results_scenes")
    if provider is None or not su2_results.active(window):
        raise ValueError("Open Results → Scenes with a loaded SU2 mesh.")
    try:
        page = provider.page()
        if page.window() is not window or not page.isVisibleTo(window):
            raise ValueError("Open Results → Scenes in the current window.")
        view = page._quietView()
        if getattr(view, "_graphic", None) is None:
            raise ValueError("Show a graphic in the current viewport.")
        _require_idle(page, scene_tools.runSweep)
        if op == CAMERA:
            _validate_camera(**args)
            sync_named_views(page)
            boxes = page._keyViewBoxes
            names = args["views"]
            if names is None:
                names = [name for name, box in boxes.items() if box.isChecked()]
            if len(names) < 2 or any(name not in boxes for name in names):
                raise ValueError("Select at least two available key views from results.scenes.state.")
        else:
            _validate_sweep(**args)
            if not scene_tools.planeClipControls(view):
                raise ValueError("Add a plane clip on the graphic's Display tab before sweeping.")
        result = session().call(op, args)
        if op == CAMERA and args["mode"] == "save" and result.get("recipe"):
            animations = page._workspace.shownPage()
            recipe = animations.currentRecipe()
            result["recipe_id"] = recipe.id
            result["recipe_fps"] = recipe.fps
            if recipe.fps != result["fps"]:
                result["warning"] = (
                    f"Camera preview uses {result['fps']} fps. The Animations recipe starts "
                    f"at {recipe.fps:g} fps. Set its frame rate separately before rendering."
                )
        return result
    except CommandError as exc:
        raise ValueError(str(exc)) from exc


def commands(window):
    def camera_path(mode, views=None, duration=None, fps=None):
        return _run(window, CAMERA, mode=mode, views=views, duration=duration, fps=fps)

    def sweep(axis="X", steps=60):
        return _run(window, SWEEP, axis=axis, steps=steps)

    return {CAMERA: camera_path, SWEEP: sweep}
