"""Wire types for reports.quantity.*. The reader checks actual data availability.

Validate a request before merging defaults or applying a patch. Existing desktop
records may include local path preferences and previous results. They can be
passed back to a read-only calculation, never set through the write API.
"""
from copy import deepcopy
import math

_KINDS = ("point", "volume", "surface", "flux", "force", "collateral", "functionObject")
_LOCAL = {"autoSave", "autoSaveMode", "autoSavePath", "lastValue", "lastTime", "su2Source", "su2Run"}
_SAVED_ONLY = {"title", "includeInCaseReport"}
_TIMES = {"timeValue", "timeFrom", "timeTo"}


def schema(kind, report_types=()):
    """Return JSON-compatible option maps. Live report types take precedence."""
    from su2flow_ui.services.results_api import reports

    if kind not in _KINDS:
        raise ValueError("Unsupported report kind. Choose " + ", ".join(_KINDS))
    options = {}
    for spec in reports._schema(kind):
        item = dict(type=spec.type, default=spec.default)
        if spec.enum:
            item["enum"] = list(spec.enum)
        if spec.unit:
            item["unit"] = spec.unit
        if spec.required_when:
            item["required_when"] = spec.required_when
        if spec.type in ("ids", "tokens"):
            item["accepts"] = ["token string", "array of strings"]
        options[spec.name] = item
    options["lastTime"] = dict(type="text")
    options["exportPrecision"].update(minimum=1, maximum=17)
    options["exportFormat"]["enum"] = ["csv", "md", "txt"]
    options["region"] = dict(type="text", default="")
    if kind not in ("collateral", "functionObject"):
        for key in _TIMES:
            options[key].update(type="number", unit="s")
    if kind in ("surface", "volume"):
        report = options["reportType"]
        live = [v if isinstance(v, str) else v[0] for v in report_types]
        if live:
            report["enum"] = list(dict.fromkeys(live))
        else:
            report.setdefault("enum", []).append("stdDev")
            if kind == "surface":
                report["enum"].append("heatTransferRate")
    if kind == "surface":
        options["surfaces"]["items"] = ["boundary:<escaped marker>", "scaffold:<uuid>"]
        options["region"]["required_when"] = "sampled surface in a multizone case"
        options["field"]["required_when"] = "field reduction without fieldCodeName"
    elif kind == "volume":
        options["volumeId"]["source"] = "cell_sections"
        options["selection"].update(source="selections", token="scaffold:<uuid>")
        options["field"]["required_when"] = "no fieldCodeName and over != selection"
    elif kind == "point":
        options["field"]["required_when"] = "no fields or fieldCodeName"
        options["fields"]["required_when"] = "no field or fieldCodeName"
        for key in "xyz":
            options[key]["unit"] = "mesh coordinates"
    elif kind == "force":
        for key in ("AoA", "AoS"):
            options[key].update(minimum=-90, maximum=90)
        options["rotatingZone"]["required_when"] = "desktop helper only"
    elif kind == "flux":
        options["field"].update(type="enum", enum=[
            "auto", "mass", "volume", "massFlowRate", "volumeFlowRate"
        ])
    elif kind == "functionObject":
        from .quantity_function import NAMES, UNAVAILABLE
        options["key"].update(enum=list(NAMES), unavailable=dict(UNAVAILABLE))
        options["fields"].update(default="", required_when="fieldMinMax, cutLayerAverage or turbulenceFields", source="fields")
        options["layerCount"].update(minimum=1, maximum=10000, applies_to="cutLayerAverage")
        for key in ("dirX", "dirY", "dirZ"):
            options[key].update(applies_to="cutLayerAverage")
        options["preview"] = dict(type="bool", default=True)
        options["referenceTemperature"] = dict(type="number", default="", unit="K",
                                               required_when="heatTransferCoeff", applies_to="heatTransferCoeff")
    elif kind == "collateral":
        from .quantity_collateral import NAMES, UNAVAILABLE
        options["fields"].update(enum=list(NAMES), unavailable=dict(UNAVAILABLE))
        # New definitions inherit overTime=False from the desktop export defaults.
        options["overTime"]["enum"] = [False]
        options["displayUnit"]["enum"] = [""]

    local = _LOCAL | ({"rotatingZone", "region"} if kind == "force" else set())
    options["su2Source"] = dict(type="text")
    options["su2Run"] = dict(type="text")
    saved = {k: v for k, v in options.items() if k not in local}
    adhoc = deepcopy({k: v for k, v in saved.items() if k not in _SAVED_ONLY})
    if "timeMode" in adhoc:
        adhoc["timeMode"]["enum"] = ["latest", "current", "time", "range"]
    return dict(ad_hoc=adhoc, saved=saved, read_only={k: v for k, v in options.items() if k in local})


def _tokens(key, value, saved):
    if isinstance(value, str):
        return value.replace(",", " ").split()
    if not isinstance(value, (list, tuple)) or any(
        not isinstance(v, str) or not v.strip() for v in value
    ):
        raise ValueError(f"{key} requires a token string or a list of nonempty strings.")
    if saved and any("," in v or any(c.isspace() for c in v) for v in value):
        raise ValueError(f"Use escaped tokens for {key} so the saved list can be read back.")
    return value


def _check(key, value, spec, saved):
    from su2flow_ui.services.results_api import reports

    kind = spec["type"]
    choices = spec.get("enum")
    if kind in ("tokens", "ids"):
        tokens = _tokens(key, value, saved)
        if choices:
            for token in tokens:
                if token not in choices:
                    raise ValueError(spec.get("unavailable", {}).get(
                        token, f"Unknown {key} token {token!r}."
                    ))
        return
    if kind == "bool":
        if type(value) not in (str, bool, int) or str(value).strip().lower() not in reports.BOOL_TEXT:
            raise ValueError(f"{key} must be true or false.")
        value = reports.qc.flag(value)
    elif kind == "int":
        if type(value) not in (str, int) or not str(value).isdecimal():
            raise ValueError(f"{key} requires a whole number.")
        value = int(value)
    elif kind == "number":
        if value == "" and spec.get("default") == "":
            return  # Inactive selectors and optional vector components.
        try:
            if type(value) not in (str, int, float):
                raise ValueError
            value = float(value)
            if not math.isfinite(value):
                raise ValueError
        except (ValueError, OverflowError):
            raise ValueError(f"{key} must be a finite number.") from None
    elif not isinstance(value, str):
        raise ValueError(f"{key} must be text.")
    if "minimum" in spec and not spec["minimum"] <= value <= spec["maximum"]:
        raise ValueError(f"{key} must be between {spec['minimum']} and {spec['maximum']}.")
    if choices and value not in choices:
        if value == "" and spec.get("default") == "":
            return
        raise ValueError(f"{key} must be one of {choices!r}.")


def validate(kind, options, *, saved=False, patch=False, report_types=()):
    """Validate request keys and wire values without changing the caller's data.

    Readback metadata is inert on compute/export. Patches can remove writable
    options with null. The complete merged definition goes to the SU2 reader
    for cross-option, field, marker, frame and reference checks.
    """
    if not isinstance(options, dict):
        raise ValueError("Supply a report options object.")
    if patch and not saved:
        raise ValueError("Only saved report definitions accept a patch.")
    contract = schema(kind, report_types)
    writable = contract["saved" if saved else "ad_hoc"]
    readback = set() if saved else contract["read_only"].keys() | _SAVED_ONLY
    invalid = [str(k) for k in options if k not in writable and k not in readback]
    if invalid:
        raise ValueError("Unsupported report options: " + ", ".join(sorted(invalid)))
    for key, value in options.items():
        if key in readback or (patch and value is None):
            continue
        if kind == "flux" and key == "field" and value in ("phi", "automatic"):
            continue  # The automatic choice as older projects saved it.
        _check(key, value, writable[key], saved)
    return dict(options)
