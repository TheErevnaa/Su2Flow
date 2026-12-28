"""Typed contour options for the original live graphic and its saved definition."""
import asyncio
import math
import re
from uuid import UUID
from . import vortex
from .contour_values import display_patch, stored_state, commit, create_contour


SETTINGS = ("levels", "node_values", "range", "colors", "explicit_levels", "contour_mode", "ticks", "opacity",
            "deformed_factor")


def check_names(patch):
    """Refuse an empty change and name a key that is not a contour setting. Nothing is read or opened."""
    from .desktop_graphic_api import known_keys
    if not isinstance(patch, dict) or not patch:
        raise ValueError("Supply levels, node_values, range, colors, explicit_levels, contour_mode, ticks, opacity or deformed_factor.")
    known_keys(patch, SETTINGS)
    for key, allowed in (("range", ("mode", "clip", "min", "max")), ("colors", ("scheme", "custom", "min", "max"))):
        if isinstance(patch.get(key), dict):
            known_keys([f"{key}.{name}" for name in patch[key]], [f"{key}.{name}" for name in allowed])


def validate(patch, old_range, schemes):
    check_names(patch)
    display_patch(patch)
    factor = patch.get("deformed_factor", 0)
    if type(factor) not in (int, float) or not 0 <= factor <= 1e9:
        raise ValueError("Use a deformed_factor from 0 to 1e9. 0 shows the shape without displacement.")
    if "levels" in patch and (type(patch["levels"]) is not int or not 1 <= patch["levels"] <= 256):
        raise ValueError("Choose 1 through 256 color levels.")
    if "node_values" in patch and type(patch["node_values"]) is not bool:
        raise ValueError("node_values requires a boolean.")
    if "range" in patch:
        options = patch["range"]
        if not isinstance(options, dict) or not options:
            raise ValueError("Supply range mode, min, max or clip.")
        if "mode" in options and options["mode"] not in ("auto", "custom", "all_times", "surfaces"):
            raise ValueError("Choose auto, custom, all_times or surfaces.")
        if "clip" in options and type(options["clip"]) is not bool:
            raise ValueError("clip requires a boolean.")
        for key in ("min", "max"):
            if key in options:
                value = options[key]
                if type(value) not in (int, float) or abs(value) > 1e308 or not math.isfinite(value):
                    raise ValueError(f"Enter a finite number for range.{key}.")
        current = {**old_range, **options}
        if current["mode"] == "custom" or "min" in options or "max" in options:
            try:
                low, high = float(current["min"]), float(current["max"])
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Provide both custom bounds in display units.") from exc
            if not math.isfinite(low) or not math.isfinite(high) or low >= high:
                raise ValueError("The lower contour bound must be smaller than the upper bound.")
    if "colors" in patch:
        colors = patch["colors"]
        if not isinstance(colors, dict) or not colors:
            raise ValueError("Supply a scheme, custom switch or endpoint colors.")
        if "custom" in colors and type(colors["custom"]) is not bool:
            raise ValueError("custom requires a boolean.")
        if "scheme" in colors and colors["scheme"] not in schemes:
            raise ValueError("Choose one of the listed colormap schemes.")
        for key in ("min", "max"):
            if key in colors and not (isinstance(colors[key], str) and re.fullmatch("#[0-9a-fA-F]{6}", colors[key])):
                raise ValueError(f"Use #RRGGBB for colors.{key}.")


async def _reaches(window, sample, uid, source):
    """The surface cuts the volume of a zone that has the array ``source``."""
    from .result_fields import arrays, grids
    fields = [source] if source else []
    zones = list(window.su2_blocks)
    if len(zones) < 2:
        return not (await sample(window, uid, fields=fields))["empty"]
    problem = None
    for zone in zones:
        if source and source not in arrays(grids(window, zone)):
            continue
        try:
            if not (await sample(window, uid, region=zone, fields=fields))["empty"]:
                return True
        except ValueError as error:     # for example a boundary of another zone
            problem = problem or error
            continue
        problem = False
    if problem:
        raise problem
    return False


def creation(name, field, scaffold_ids, settings, schemes):
    if not isinstance(name, str) or not name.strip() or name != name.strip() or any(c in name for c in "/\\\r\n\0"):
        raise ValueError("Use a local graphic name without surrounding spaces or path separators.")
    if not isinstance(field, str) or not field or field != field.strip():
        raise ValueError("Choose a recorded solver field.")
    if not isinstance(scaffold_ids, list) or not scaffold_ids:
        raise ValueError("Select at least one saved surface.")
    try:
        ids = [str(UUID(uid)) for uid in scaffold_ids if isinstance(uid, str)]
    except ValueError as exc:
        raise ValueError("Supply surface UUIDs from results.scaffolds.list.") from exc
    if len(set(ids)) != len(scaffold_ids):
        raise ValueError("Provide a distinct UUID for each selected surface.")
    if settings is not None:
        validate(settings, {"mode":"auto", "min":None, "max":None}, schemes)
        if display_patch(settings)[1].keys() - set(ids):
            raise ValueError("Only selected surface UUIDs may have contour settings.")
    return ids


def commands(window, active):
    from su2flow_ui.services.results_api import results, ResultsApiError
    from su2flow_ui.base.graphic.color_scheme import ColormapScheme

    schemes = [s.name for s in ColormapScheme]

    def get():
        _, graphic = active(window)
        state = results().graphics.get(str(graphic.uuid))
        from su2flow_ui.base.constants import FieldType
        from su2flow_ui.case_io.solver_field import getSolverFieldName
        from .result_fields import SOURCE
        from .scaled_results import shown
        name = getSolverFieldName(graphic.field)
        found = shown(window, name, (graphic.renderOptions or {}).get("region"))
        units = dict(configured_unit=found.unit,
                     unit_basis=found.note or "Settings of the run that wrote this result.",
                     unit_factor=found.factor,
                     field_name=SOURCE.get(name, name),
                     component=graphic.fieldComponent.name.lower() if graphic.field.type == FieldType.VECTOR else None)
        return dict(**units, graphic_id=state.id, etag=state.etag, kind=state.kind, field=state.field_display_name,
                    levels=state.levels, node_values=state.node_values, range=state.range,
                    colors=state.colors, schemes=schemes, **stored_state(graphic))

    async def update(graphic_id, patch, if_match=None):
        from .desktop_graphic_api import opened
        check_names(patch)
        await opened(window, graphic_id)
        view, graphic = active(window)
        if getattr(view, "_su2_flow_busy", False):
            raise ValueError("Wait for the previous graphic change.")
        if if_match is not None and not isinstance(if_match, str):
            raise ValueError("Expected a graphic revision string.")
        validate(patch, get()["range"], schemes)
        if patch.get("deformed_factor"):
            from . import deformed
            if not all(deformed.field_name(c.displayItem.dataSet) for c in view._controls.values()):
                raise ValueError("These surfaces have no displacement field.")
        updated = asyncio.Event()

        async def ready(uid):
            if uid == graphic.uuid:
                updated.set()

        view._su2_flow_busy = True
        graphic.instanceUpdated.asyncConnect(ready)
        try:
            receipt = commit(results().graphics, graphic_id, patch, if_match)
            await asyncio.wait_for(updated.wait(), timeout=15)
            state = get()
            if state["graphic_id"] != graphic_id or state["etag"] != receipt.etag_after:
                raise ValueError("Graphic changed after save. Read current settings.")
            return state
        except ResultsApiError as exc:
            raise ValueError(str(exc)) from exc
        except asyncio.TimeoutError as exc:
            raise ValueError("Saved the change. Refresh the graphic to check rendering.") from exc
        finally:
            graphic.instanceUpdated.disconnect(ready)
            view._su2_flow_busy = False

    async def create(name, field, scaffold_ids, settings=None, component=None):
        from .desktop_tree import _page
        from .desktop_snapshot_context import COORDINATE, source_of
        from .desktop_surfaces import sample
        from .result_fields import drawn
        from su2flow_ui.services.results_api.graphics import _available_fields, _live

        page = _page(window)
        ids = creation(name, field, scaffold_ids, settings, schemes)
        snapshot = getattr(window, "su2_snapshot", None)
        if snapshot is None or getattr(window, "su2_solution", None) is None:
            raise ValueError("Load recorded results first.")
        shown = {key: found for found, key, _ in _available_fields()}
        if drawn(field) not in shown:
            from .pressure_level import FIELD, why
            if field == FIELD and why(window):
                raise ValueError(why(window))
            raise ValueError(f"{field} is not in the loaded result. "
                             "results.graphics.contour.snapshot_status and results.fields list its fields.")
        field, model = drawn(field), shown[drawn(field)]
        source = source_of(window, field)
        if component is not None:
            if component not in ("magnitude", "x", "y", "z"):
                raise ValueError("Choose magnitude, x, y or z as the component.")
            if model.type.value != "vector":
                raise ValueError(f"{model.text} is a scalar and has no component.")
        api = results().graphics
        try:
            if any(entry.name.casefold() == name.casefold() for entry in api.list()):
                raise ValueError("Choose a new graphic name.")
            if field == "p":
                from .graphic_vectors import pressure_alias
                from .result_fields import grids
                for grid in grids(window):
                    pressure_alias(grid)
            elif field == "Q" or field in vortex.NAMES:
                from .desktop_volume import require
                await require(window, None, field)
            for uid in ids:
                if not await _reaches(window, sample, uid, None if source == COORDINATE else source):
                    raise ValueError("Choose a nonempty surface for the latest frame.")
            if _page(window) is not page or window.su2_snapshot is not snapshot:
                raise ValueError("The active results changed. Review the selected surfaces.")
            wanted = field if component is None else dict(name=field, component=component)
            receipt = create_contour(api, wanted, name, ids, settings)
        except ResultsApiError as exc:
            raise ValueError(str(exc)) from exc
        gid = str(receipt.object.id)
        for _ in range(150):
            await asyncio.sleep(0.1)
            if _page(window) is not page or window.su2_snapshot is not snapshot:
                raise ValueError(f"Saved contour {gid}. The active results changed.")
            graphic = _live(UUID(gid))
            if graphic is not None and graphic.polyMesh is not None:
                break
        else:
            raise ValueError(f"Saved contour {gid}. Its mesh is still unavailable.")
        page._viewport.showGraphic(graphic)
        for _ in range(150):
            await asyncio.sleep(0.1)
            view = page._viewport.currentView()
            if getattr(view, "_graphic", None) is graphic and getattr(view, "_controls", None):
                return get()
        raise ValueError(f"Saved contour {gid}. Reopen it in Results.")

    return {"results.graphics.contour.get": get, "results.graphics.contour.set": update,
            "results.graphics.contour.create": create}
