"""Explicit contour and colour-map data shared by Qt, rendering and HTTP."""

import math
import re
from uuid import UUID

from . import deformed


def split_values(text):
    return [value for value in re.split(r"[,;\s]+", text.strip()) if value]


def _number(value):
    return (
        type(value) in (float, int)
        and abs(value) <= 1.7976931348623157e308
        and math.isfinite(value)
    )


def encode(key, values):
    """Produce only native display strings. Null clears an optional property."""
    if values is None:
        return None
    if key == "opacity":
        if _number(values) and 0 <= values <= 1:
            return str(values)
        if (
            not isinstance(values, list)
            or len(values) < 2
            or any(
                not isinstance(pair, list)
                or len(pair) != 2
                or not all(_number(x) and 0 <= x <= 1 for x in pair)
                for pair in values
            )
        ):
            raise ValueError(
                "Use a constant opacity or at least two position and opacity pairs from 0 to 1."
            )
        return ",".join(f"{x}:{a}" for x, a in values)
    minimum = 2 if key == "explicit_levels" else 1
    if (
        not isinstance(values, list)
        or len(values) < minimum
        or not all(map(_number, values))
    ):
        raise ValueError(f"Use at least {minimum} finite numbers for {key}.")
    return (" " if key == "explicit_levels" else ",").join(map(str, values))


def decode(key, text):
    if not text or not text.strip():
        return None
    if key == "opacity":
        parts = [x for x in re.split("[,;]", text) if x.strip()]
        if len(parts) == 1 and ":" not in parts[0]:
            values = float(parts[0])
        else:
            values = [list(map(float, x.split(":"))) for x in parts]
    else:
        values = list(map(float, split_values(text)))
    encode(key, values)
    return values


def stored_state(graphic):
    state = {}
    errors = []

    def read(key, text, label):
        try:
            return decode(key, text)
        except (TypeError, ValueError, OverflowError):
            errors.append(f"Review the saved {label} in the graphic editor.")
            return None

    for key in ("ticks", "opacity"):
        state[key] = read(key, graphic.renderOptions.get("colormap." + key), key)
    state["explicit_levels"] = {
        str(uid): read(
            "explicit_levels",
            item.properties.get("contour.levels"),
            "levels on " + str(uid),
        )
        for uid, item in graphic.displayItems.items()
    }
    state["contour_mode"] = {
        str(uid): item.properties.get("contour.mode") or "filled"
        for uid, item in graphic.displayItems.items()
    }
    if errors:
        state["display_warnings"] = errors
    state["deformed_factor"] = deformed.shown_factor(graphic.displayItems.values())
    return state


def shape_edits(patch, ids, edits):
    """deformed_factor applies to every surface of the graphic."""
    if "deformed_factor" in patch:
        for uid in ids:
            edits.setdefault(str(uid), {}).update(deformed.properties(patch["deformed_factor"]))


def display_patch(patch):
    spec = {
        key: value
        for key, value in patch.items()
        if key not in ("opacity", "ticks", "explicit_levels", "contour_mode", "deformed_factor")
    }
    render = {
        "colormap." + key: encode(key, patch[key])
        for key in ("ticks", "opacity")
        if key in patch
    }
    if render:
        spec["render_options"] = render

    edits = {}
    for key, prop in (
        ("explicit_levels", "contour.levels"),
        ("contour_mode", "contour.mode"),
    ):
        if key not in patch:
            continue
        values = patch[key]
        if not isinstance(values, dict) or not values:
            raise ValueError(f"Supply {key} as a nonempty map keyed by surface UUID.")
        for raw, value in values.items():
            try:
                uid = str(UUID(raw)) if isinstance(raw, str) else None
            except ValueError:
                uid = None
            if uid is None or prop in edits.get(uid, {}):
                raise ValueError(f"Use distinct surface UUIDs in {key}.")
            if key == "explicit_levels":
                text = encode(key, value)
            elif value in ("filled", None):
                text = None
            elif value in ("lines", "banded", "both"):
                text = value
            else:
                raise ValueError(
                    "Choose filled, lines, banded or both for each contour mode."
                )
            edits.setdefault(uid, {})[prop] = text
    return spec, edits


def _items(api, graphic, edits, errors):
    items = {str(uid): item for uid, item in graphic.displayItems.items()}
    if edits.keys() - items.keys():
        raise ValueError("Choose a surface belonging to this graphic.")
    for uid, properties in edits.items():
        api._apply_render_options(
            items[uid].properties, properties, "properties", errors
        )


def create_contour(api, field, name, ids, settings):
    spec, edits = display_patch(settings or {})
    shape_edits(settings or {}, ids, edits)
    if edits:
        # Preserve the service's native validation, storage and reportAdded transaction.
        # The request has its own builder. No changes are made to the shared service.
        class ContourBuilder(type(api)):
            def _new_graphic(self, kind, spec, name, scaffold_ids, errors):
                graphic = super()._new_graphic(kind, spec, name, scaffold_ids, errors)
                if not errors:
                    _items(self, graphic, edits, errors)
                return graphic

        api = ContourBuilder(api.api)
    return api.create("contour", dict(field=field, **spec), name=name, scaffold_ids=ids)


def commit(api, graphic_id, patch, if_match):
    spec, edits = display_patch(patch)
    if not edits and "deformed_factor" not in patch:
        return api.set(graphic_id, spec, if_match=if_match)

    def apply(graphic, errors):
        shape_edits(patch, graphic.displayItems, edits)
        if spec:
            api._apply_spec(graphic, spec, errors, creating=False)
        _items(api, graphic, edits, errors)

    return api._mutate("GFX-06", graphic_id, if_match, apply)
