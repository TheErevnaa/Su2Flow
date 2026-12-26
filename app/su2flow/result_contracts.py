"""Parameter and result metadata for desktop commands, without loading the desktop."""

from copy import deepcopy


def describe(op, params):
    specs = {}

    def add(names, kind, **options):
        for name in names.split():
            if name in params:
                binding = params[name]
                specs[name] = dict(type=kind, nullable=not binding["required"] and
                                   binding["default"] is None, **deepcopy(options))

    xyz = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
    seconds = {"oneOf": [{"type": "number"}, {"type": "string",
                "description": "Finite numeric time in seconds."}]}
    strings = {"items": {"type": "string"}}
    if op == "results.graphics.probe":
        add("point", "array", schema=xyz, description="Three XYZ coordinates in mesh units.")
        add("field", "any", schema={"oneOf":[{"type":"string","minLength":1},
            {"type":"object","required":["name"],"additionalProperties":False,
             "properties":{"name":{"type":"string","minLength":1},
                           "component":{"enum":["magnitude","x","y","z",None]},
                           "region":{"type":"string"}}}]}, description="SU2 field name or structured vector selector.")
        add("time", "any", schema={"oneOf":[{"type":"number"},{"type":"string"}]},
            description="Latest, current or a numeric time in seconds. Use lowercase latest or current.")
        add("region", "string", description="Loaded region name. Empty uses the current region.")
        add("rctx", "any", schema={"type":"null"}, description="Omit over HTTP. Samples the loaded SU2 mesh.")
    elif op == "results.load_latest":
        add("replace", "boolean", description="Set true to replace a time series from other files.")
    elif op in ("results.probe", "results.element_samples", "results.fft", "results.pressure_spectrum"):
        add("point", "integer", schema={"minimum": 0}, description="Zero-based mesh point ID.")
        add("element", "integer", schema={"minimum": 0}, description="Incident DG element ID, from zero.")
        add("field", "string", description="Scalar field name.")
        if op == "results.fft":
            add("window", "string", choices=["hann", "none"])
            add("output", "string", choices=["hz", "period", "St"])
            add("time_from time_to", "number", description="Time in seconds.")
            add("length_m velocity_m_s", "number", schema={"exclusiveMinimum": 0},
                description="Both length and speed are required only for Strouhal output.")
        if op == "results.pressure_spectrum":
            add("pa_per_unit reference_pa", "number", schema={"exclusiveMinimum": 0})
    elif op in ("results.select_time", "results.histogram", "results.scatter",
                "results.path", "results.wall"):
        add("time", "any", schema=seconds)
        if op == "results.histogram":
            add("field", "string")
            add("bins", "integer", schema={"minimum": 1, "maximum": 10000})
            add("weight", "string", choices=["measure", "count"])
        elif op == "results.scatter":
            add("x y", "string", description="Available SU2 quantity.")
        elif op in ("results.path", "results.wall"):
            add("fields", "array", schema=strings, description="Series quantities in display order.")
            add("time_from time_to", "any", schema=seconds, description="For statistics only.")
            add("stat", "string", choices=["off", "mean", "rms", "both"])
            add("times", "any", schema={"oneOf": [{"const": "all"},
                {"type": "array", "minItems": 1, "items": seconds}]},
                description="Use instead of time. Statistics require two distinct times.")
            if op == "results.path":
                add("points", "array", schema={"items": xyz, "minItems": 2})
                add("shape", "string", choices=["poly", "arc", "spline"])
                add("samples", "integer", schema={"minimum": 2, "maximum": 100000})
            else:
                add("patch", "string", description="SU2 marker name.")
                add("axis", "string", choices=["s", "sL", "theta", "x", "xc"])
                add("direction", "string", choices=["top", "bottom"])
                add("normal", "integer", choices=[0, 1, 2], description="Cut axis X, Y or Z. Use Z for 2D.")
                add("start", "any", schema={"oneOf": [{"enum": ["front", "rear"]}, xyz]})
                add("origin", "array", schema=xyz, description="XYZ cut point. Z must be zero for 2D.")
    elif op in ("results.show_field", "results.show_cell_field"):
        add("key", "string", description="Available field name or null to clear.")
    elif op == "results.relative_velocity":
        add("enabled", "boolean", description="Add or remove Velocity minus Grid_Velocity on every loaded frame.")
    elif op == "results.corotating_view":
        add("enabled", "boolean", description="Show every loaded frame on the unmoved mesh with vectors in its axes. "
            "Needs rigid mesh motion.")
    elif op == "results.select_zone":
        add("zone", "string", description="Loaded zone name.")
    elif op == "results.load_series":
        add("moving", "boolean", description="Use moving single-zone geometry from serial VTK or VTU volumes.")
        add("time", "any", schema=seconds)
        add("frames", "array", schema={"minItems": 1, "items": {"type": "object",
            "properties": {"time": seconds, "file": {"type": "string",
                "description": "Local filename in the finished run folder."}},
            "required": ["time", "file"], "additionalProperties": False}})
    elif op in ("results.load_zones", "results.load_zone_series"):
        files = {"type": "object", "additionalProperties": {"type": "string"},
                 "description": "One local run filename per zone, keyed by zone0, zone1 and so on."}
        add("files", "object", schema=files)
        add("selected", "string", description="Zone to display.")
        add("moving", "boolean")
        add("time", "any", schema=seconds)
        add("frames", "array", schema={"minItems": 1, "items": {"type": "object",
            "properties": {"time": seconds, "files": files}, "required": ["time", "files"],
            "additionalProperties": False}})
    elif op == "results.experiment.import":
        add("name", "string", description="CSV listed in the current SU2 run.")
        add("x y", "string", description="Choose distinct numeric column names.")
    elif op in ("results.scaffolds.output.get", "results.scaffolds.output.set",
                "results.scaffolds.output.remove"):
        from .surface_output import FORMATS
        add("id", "string", description="Saved surface UUID.")
        add("fields", "array", schema={**strings, "uniqueItems": True})
        add("format", "string", choices=list(FORMATS))
        add("writeControl", "string", choices=["timeStep", "writeTime"])
        add("writeInterval", "integer", schema={"minimum": 1, "maximum": 1000000})
        add("interpolate", "boolean")
    elif op == "results.scaffolds.export":
        add("id", "string", description="Saved surface UUID.")
        add("region", "string", description="Volume region. Omit for a saved boundary group.")
        add("format", "string", choices=["csv", "vtk", "legacy", "stl", "ensight"])
        add("time", "any", schema=seconds,
            description="Use current, latest, all or one imported time in seconds.")
    elif op in ("results.scaffolds.sample", "results.scaffolds.snap_point"):
        add("region", "string")
        add("time", "any", schema=seconds,
            description="Use latest, current or an imported numeric time in seconds.")
        if op == "results.scaffolds.sample":
            add("id", "string", description="Surface UUID.")
            name = {"type": "string", "minLength": 1}
            add("fields", "array", schema={"items": {"oneOf": [name, {
                "type": "object", "required": ["name"], "additionalProperties": False,
                "properties": {"name": name, "component": {"enum": ["x", "y", "z", "magnitude", None]}}
            }]}})
        else:
            add("point", "array", schema=xyz)
            add("target", "string", choices=["node", "cell_centre", "patch_face"])
            add("patch", "string", description="Exact SU2 marker for patch_face. Required for min and max.")
            add("which", "string", choices=["nearest", "min", "max"])
            add("field", "string", description="Select a face field for min or max. Vectors use magnitude.")
    return specs


def result_contract(op):
    """Result type and description of an original FoamFlow command."""
    if op.result_schema:
        return deepcopy(op.result_schema)
    out = {"type": op.result} if op.result in ("object", "array", "string", "boolean", "number",
                                               "integer", "null") else {}
    text = " ".join((op.description or "").split())
    at = text.rfind("Result")
    out["description"] = text[at:] if at >= 0 else text
    return out


def provided(fn):
    """What an original command declares, for a route that passes its answer on."""
    name = getattr(fn, "_su2_provider_id", None)
    if name is None:
        return None
    from su2flow_ui.commands import default_registry
    op = default_registry().operations.get(name)
    return result_contract(op) if op is not None else None


def results(operations):
    """Result schemas of the operations that declare one."""
    from .command_results import RESULTS as answers
    from .material_results import RESULTS
    found = {op: getattr(fn, "_su2_result", None) or RESULTS.get(op) or provided(fn) or answers.get(op)
             for op, fn in operations.items()}
    return {op: deepcopy(schema) for op, schema in found.items() if schema is not None}
