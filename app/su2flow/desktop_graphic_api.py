"""Narrow, authenticated access to active Results flow display items."""

import asyncio
import math
from uuid import UUID
import re

FLAGS = {
    "solid_color": "solidColor",
    "vectors_on": "vectorsOn",
    "streamlines_on": "streamlinesOn",
    "integrate_forward": "streamlinesIntegrateForward",
    "integrate_backward": "streamlinesIntegrateBackward",
}
CHOICES = {
    "clip.shape": ("plane", "box", "sphere"),
    "pulse.mode": ("off", "continuous", "single"),
    "vector.style": ("arrow", "cone", "line", "sphere"),
    "vector.sampling": ("stride", "uniform", "random", "volume"),
    "seed.type": ("scaffold", "point", "line", "circle", "planeGrid", "sphereCloud"),
    "stream.style": ("line", "ribbon", "tube"),
    "stream.linePattern": ("solid", "dashed", "dotted"),
    "stream.integrator": ("rk2", "rk4", "rk45"),
    "stream.unsteady": ("steady", "pathlines", "streaklines"),
    "stream.colorMode": ("field", "tof", "seedId"),
}
COUNTS = {
    "tube.sides": (3, 64),
    "seed.count": (1, 4096),
    "seed.nx": (2, 64),
    "seed.ny": (2, 64),
    "vector.stride": (1, 1000000),
    "vector.randomSeed": (0, 2147483647),
    "stream.unsteady.steps": (1, 4096),
    "stream.arrowSpacing": (1, 100000),
}
TRIPLES = {"clip.origin", "clip.normal", "vector.planeNormal", "seed.p1", "seed.p2", "seed.normal"}
SWITCHES = {"clip.invert", "clip.crinkle", "clip.widget", "clip.cap", "ribbon.twist", "stream.arrows", "seed.preview", "vector.inPlane", "vector.tangential"}
RANGES = {"clip.radius": (0, 1e9), "tube.radius": (0, 1e9), "pulse.speed": (0.001, 100), "pulse.width": (0.001, 1)}
NUMBERS = {
    *RANGES,
    "stream.unsteady.release",
    "stream.terminalSpeed",
    "seed.radius",
    "vector.clampMin",
    "vector.clampMax",
}
ARRAYS = {"vector.colorField", "tube.radiusByArray"}
KEYS = ARRAYS | CHOICES.keys() | COUNTS.keys() | TRIPLES | SWITCHES | NUMBERS | {"vector.box", "clip.bounds", "clip.capColor"}


def _finite(value):
    return type(value) in (float, int) and abs(value) <= 1e30 and math.isfinite(value)


def _option(key, value):
    if key not in KEYS:
        raise ValueError(f"Unsupported flow property {key}.")
    if value is None:
        return None
    if key in ARRAYS and isinstance(value, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        return value
    if key == "clip.capColor" and isinstance(value, str) and re.fullmatch(r"#[a-fA-F0-9]{6}", value):
        return value
    if key in CHOICES and value in CHOICES[key]:
        return value
    if key in SWITCHES and type(value) is bool:
        return "true" if value else "false"
    if key in TRIPLES and isinstance(value, list) and len(value) == 3 and all(map(_finite, value)):
        if key not in {"seed.normal", "vector.planeNormal", "clip.normal"} or any(value):
            return ",".join(map(str, value))
    if key in {"vector.box", "clip.bounds"} and isinstance(value, list) and len(value) == 6 and all(map(_finite, value)):
        if key == "clip.bounds":
            if all(a <= b for a, b in zip(value[::2], value[1::2])):
                return ",".join(map(str, value))
            raise ValueError("Use ordered minimum and maximum pairs for X, Y and Z.")
        lo, hi = value[:3], value[3:]
        if lo != hi and all(a <= b for a, b in zip(lo, hi)):
            return ",".join(map(str, value))
    if key in COUNTS and type(value) is int and COUNTS[key][0] <= value <= COUNTS[key][1]:
        return str(value)
    if key in RANGES:
        lo, hi = RANGES[key]
        if _finite(value) and lo <= value <= hi:
            return str(value)
        raise ValueError(f"Use {key} from {lo} to {hi}.")
    if key in NUMBERS and _finite(value):
        if key == "stream.unsteady.release" or value > 0 or value == 0 and key != "seed.radius":
            return str(value)
    raise ValueError(f"Invalid value for {key}.")


PATCH = (*FLAGS, "max_sample_points", "properties")


def _patch(item, patch, start, end):
    if not isinstance(patch, dict) or not patch:
        raise ValueError("Provide a supported flow item patch.")
    known_keys(patch, PATCH)
    for key in FLAGS.keys() & patch.keys():
        if type(patch[key]) is not bool:
            raise ValueError(f"{key} requires a boolean.")
    if not (
        patch.get("integrate_forward", item.streamlinesIntegrateForward)
        or patch.get("integrate_backward", item.streamlinesIntegrateBackward)
    ):
        raise ValueError("Choose at least one integration direction.")
    maximum = patch.get("max_sample_points", item.maxNumberOfSamplePoints)
    if type(maximum) is not int or not 1 <= maximum <= 100000:
        raise ValueError("Use 1 to 100000 sample points.")
    props = patch.get("properties", {})
    if not isinstance(props, dict):
        raise ValueError("Provide flow properties as an object.")
    changes = {key: _option(key, value) for key, value in props.items()}
    final = {k: v for k, v in {**item.properties, **changes}.items() if v is not None}
    low = float(final.get("vector.clampMin") or 0)
    high = float(final.get("vector.clampMax") or 0)
    if high and low >= high:
        raise ValueError("Maximum vector length must exceed minimum.")
    kind = final.get("seed.type", "scaffold")
    n = int(final.get("seed.count") or (maximum if kind == "scaffold" else 20))
    if kind == "point":
        n = 1
    elif kind == "planeGrid":
        n = int(final.get("seed.nx") or 10) * int(final.get("seed.ny") or 10)
    elif kind == "line":
        p1 = tuple(map(float, (final.get("seed.p1") or "0,0,0").split(",")))
        p2 = tuple(map(float, (final.get("seed.p2") or "1,0,0").split(",")))
        if n < 2 or p1 == p2:
            raise ValueError("Provide distinct line endpoints and at least two seeds.")
    elif kind == "circle" and n < 3:
        raise ValueError("Use at least three circle seeds.")
    mode = final.get("stream.unsteady", "steady")
    if start is None and (mode != "steady" or any(key.startswith("stream.unsteady.") and changes[key] is not None for key in changes)):
        raise ValueError("Time-dependent integration requires a recorded series.")
    if mode != "steady" and patch.get("streamlines_on", item.streamlinesOn):
        release = float(final.get("stream.unsteady.release") or start)
        if not start <= release < end:
            raise ValueError("Release must be within the series before the graphic time.")
        steps = int(final.get("stream.unsteady.steps") or 50)
        if steps * n * (steps if mode == "streaklines" else 1) > 2000000:
            raise ValueError("Reduce time steps or seed count for this request.")
    return {**patch, "properties": changes}


def _read(key, value):
    if value in ("", None):
        return None
    if key in COUNTS:
        return int(value)
    if key in SWITCHES:
        return str(value).lower() == "true"
    if key in TRIPLES or key in {"vector.box", "clip.bounds"}:
        return list(map(float, value.replace(",", " ").split()))
    if key in NUMBERS:
        return float(value)
    return value


def _check_fields(changes, props, item, volume):
    from .graphic_volume import point_fields

    for key in ARRAYS:
        name = changes.get(key)
        if not name or (key == "vector.colorField" and name == "fixed"):
            continue
        whole = key == "tube.radiusByArray" or props.get("vector.sampling") == "volume"
        if (volume if whole else point_fields(item.dataSet)).get(name) not in (1, 3):
            raise ValueError(f"Choose a point scalar or vector on this dataset for {key}.")


def _graphic(window):
    from .desktop_tree import _page
    from su2flow_ui.services.results_api.graphics import _live

    view = _page(window)._viewport.currentView()
    graphic = getattr(view, "_graphic", None)
    if not graphic or _live(graphic.uuid) is not graphic or not getattr(view, "_controls", None):
        raise ValueError("Open a saved Results graphic in this workspace.")
    return view, graphic


def known_keys(given, allowed):
    """Name the first key that is not a setting."""
    unknown = sorted(str(key) for key in set(given) - set(allowed))
    if unknown:
        raise ValueError(f"{unknown[0]} is not a setting that can be changed here. Use {', '.join(allowed)}.")


async def opened(window, graphic_id, controls=True):
    """Show the graphic named by ``graphic_id`` before it is changed, as a click on its row does.

    Opening another graphic leaves an open graphic editor and its unsaved entries as they are."""
    from su2flow_ui.commands import execute
    from su2flow_ui.services.results_api.graphics import _live
    from .desktop_surfaces import message_of
    from .desktop_tree import _page

    page = _page(window)
    view = page._viewport.currentView()
    shown = getattr(view, "_graphic", None)
    if shown is not None and str(shown.uuid) == graphic_id and _live(shown.uuid) is shown:
        return
    try:
        wanted = _live(UUID(str(graphic_id)))
    except ValueError:
        wanted = None
    if wanted is None:
        raise ValueError(f"No graphic has the ID {graphic_id}. Use results.graphics.list.")
    if getattr(view, "_su2_flow_busy", False):
        raise ValueError("The view is busy with a graphic change. Try again when it has finished.")
    reply = execute("workspace.object.open", {"category": "graphics", "id": graphic_id})
    if not reply["ok"]:
        raise ValueError(message_of(reply["error"]))
    for _ in range(150):
        view = page._viewport.currentView()
        if getattr(view, "_graphic", None) is wanted and (not controls or getattr(view, "_controls", None)):
            return
        await asyncio.sleep(0.1)
    raise ValueError(f"{wanted.name} could not be shown. Open it in Results to see why.")


def _active(window):
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    view, graphic = _graphic(window)
    if getSolverFieldName(graphic.vectorField) != "U":
        raise ValueError("Select Velocity in the graphic.")
    return view, graphic


def _item(control):
    item = control.displayItem
    actors = {}
    for key, actor in (("vectors", control._vectorActor), ("streamlines", control._streamActor)):
        data = actor.GetMapper().GetInput() if actor else None
        actors[key] = dict(
            visible=bool(actor and actor.GetVisibility()),
            points=data.GetNumberOfPoints() if data else 0,
            cells=data.GetNumberOfCells() if data else 0,
        )
    return dict(
        scaffold_id=str(item.scaffoldUuid),
        item_type=item.itemType,
        **{key: getattr(item, name) for key, name in FLAGS.items()},
        max_sample_points=item.maxNumberOfSamplePoints,
        properties={key: _read(key, value) for key, value in item.properties.items() if key in KEYS},
        actors=actors,
        status=getattr(control.streamStatus, "text", ""),
    )


def commands(window):
    from su2flow_ui.services.results_api import results, ResultsApiError

    def get():
        view, graphic = _active(window)
        from .desktop_snapshot_context import match
        snapshot = match(graphic)
        return dict(
            graphic_id=str(graphic.uuid),
            etag=results().graphics.get(str(graphic.uuid)).etag,
            time=None if snapshot else graphic.time,
            field="Velocity",
            items=[_item(c) for c in view._controls.values()],
            **(dict(mode="snapshot", source=snapshot.source) if snapshot else {}),
        )

    async def set_flow(graphic_id, scaffold_id, patch, if_match=None):
        if isinstance(patch, dict):
            known_keys(patch, PATCH)
        await opened(window, graphic_id)
        view, graphic = _active(window)
        if getattr(view, "_su2_flow_busy", False):
            raise ValueError("Wait for the previous flow change.")
        control = next(
            (c for c in view._controls.values() if str(c.displayItem.scaffoldUuid) == scaffold_id), None
        )
        if not control or control.displayItem.itemType not in (
            "mesh",
            "scaffold",
            "vectors",
            "pathlines",
            "contour",
        ):
            raise ValueError("Choose a flow surface in this graphic.")
        item = control.displayItem
        from .desktop_snapshot_context import match
        if match(graphic):
            update = _patch(item, patch, None, None)
        else:
            times = sorted(window.su2_snapshot.frames)
            update = _patch(item, patch, times[0], float(graphic.time))
        from .graphic_vectors import MISSING, _run_case, unsteady_problem

        props = {**item.properties, **update["properties"]}
        if update["properties"].get("vector.colorField") not in (None, "fixed") and patch.get("solid_color", item.solidColor):
            raise ValueError("Set solid_color to false to color vectors by field.")
        from .graphic_volume import point_fields

        volume = point_fields(graphic)
        _check_fields(update["properties"], props, item, volume)
        if patch.get("vectors_on", item.vectorsOn):
            if "U" not in (volume if props.get("vector.sampling") == "volume" else point_fields(item.dataSet)):
                raise ValueError(MISSING)
        if patch.get("streamlines_on", item.streamlinesOn):
            if "U" not in volume:
                raise ValueError(MISSING)
            if props.get("stream.unsteady") in ("pathlines", "streaklines"):
                reason = unsteady_problem(_run_case(window))
                if reason:
                    raise ValueError(reason)
        if if_match is not None and not isinstance(if_match, str):
            raise ValueError("Expected a graphic revision string.")
        updated = asyncio.Event()

        async def ready(uid):
            if uid == graphic.uuid:
                updated.set()

        view._su2_flow_busy = True
        graphic.instanceUpdated.asyncConnect(ready)
        try:
            receipt = results().graphics.set_display_item(
                graphic_id, scaffold_id, update, if_match=if_match
            )
            await asyncio.wait_for(updated.wait(), timeout=15)
            state = get()
            if state["graphic_id"] != graphic_id or state["etag"] != receipt.etag_after:
                raise ValueError("The active graphic changed after save. Read its current settings.")
            return state
        except ResultsApiError as exc:
            raise ValueError(str(exc)) from exc
        except asyncio.TimeoutError as exc:
            raise ValueError("Saved the change. Refresh the graphic to check rendering.") from exc
        finally:
            graphic.instanceUpdated.disconnect(ready)
            view._su2_flow_busy = False

    from .desktop_contour_api import commands as contour
    from .desktop_scaled import commands as scaled
    return {"results.graphics.flow.get": get, "results.graphics.flow.set": set_flow,
            **contour(window, _graphic), **scaled(window)}
