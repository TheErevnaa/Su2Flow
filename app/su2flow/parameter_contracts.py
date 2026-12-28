"""Describe verified desktop arguments separately from legacy signature metadata."""

from copy import deepcopy


def provider_contracts(command, parameters):
    """Reuse descriptors only for directly bound commands with matching signatures."""
    declared = {p["name"]: p for p in command.describe()["params"]}
    if declared.keys() != parameters.keys():
        return {}
    for name, binding in parameters.items():
        spec = declared[name]
        if spec["required"] != binding["required"] or (
            not binding["required"] and spec.get("default") != binding["default"]
        ):
            return {}
    result = {}
    for name, spec in declared.items():
        item = {k: deepcopy(spec[k]) for k in ("type", "nullable", "schema", "choices", "description")
                if k in spec and spec[k] not in ("", [], None)}
        if item.get("type") == "any" and not item.get("schema"):
            continue
        result[name] = item
    return result


def adapter_contracts(op, parameters):
    """Only describe known inputs. A command name alone does not imply parity."""
    result = {}

    def add(names, kind, **constraints):
        for key in names.split():
            if key in parameters:
                item = parameters[key]
                result[key] = dict(type=kind, nullable=not item["required"] and item["default"] is None)
                result[key].update(constraints)

    if op.startswith("results.cell_selections."):
        add("id", "string")
        add("id_or_definition", "any", description="Saved selection ID or structured selection definition.")
        add("time times", "any", description="Imported SU2 time or current or latest. Reports also support all or a list.")
        add("include_ids all_times", "boolean")
        add("fields", "array")
        add("report", "object")
        add("precision", "integer", schema={"minimum":1,"maximum":17})
    elif op in ("docks.charts.export", "docks.viewer.export"):
        add("index offset", "integer", schema={"minimum": 0})
        add("limit", "integer", schema={"minimum": 1, "maximum": 1048576})
        add("if_match", "string")
    elif op == "results.plots.get":
        add("id", "string", description="Saved plot UUID returned by results.plots.list.")
    elif op.startswith("workspace.plot_editor."):
        add("from_line", "integer", description="Zero-based first line. Negative offsets count back from the end.")
        add("max_lines", "integer", schema={"minimum": 1, "maximum": 5000})
        add("controls", "boolean")
        add("plot", "string", description="ID of the active saved plot.")
        add("kind", "string", description="Current plot kind. Does not change the active editor.")
        add("control", "string", description="Use workspace.plot_editor.state with controls enabled.")
        add("value", "any", schema={"oneOf":[{"type":t} for t in ("string","boolean","number","array")]},
            description="Supply XYZ as three numbers, curve points as XYZ rows and times as a numeric list.")
    elif op.startswith("workspace.animations."):
        add("item id name", "string")
        add("values", "object", description="Recipe settings in the active Animations page. No folder paths.")
        add("kind", "string", choices=["time", "orbit", "camera", "sweep"])
        add("confirm", "boolean")
    elif op == "results.units.set":
        add("show_scaled", "boolean")
    elif op == "results.scenes.repeats.set":
        from .desktop_scene_repeats import describe
        return describe(op, parameters)
    elif op == "results.scenes.annotations.set":
        from .scene_annotations import describe
        return describe()
    elif op in ("results.graphics.contour.select_snapshot", "results.graphics.flow.select_snapshot",
                "results.graphics.flow.create_snapshot_vectors"):
        from .desktop_snapshot_context import describe
        return describe(op, parameters)
    elif op == "results.scenes.export3d":
        from .desktop_scene_3d import describe
        return describe(op, parameters)
    elif op in ("results.scenes.shot", "results.scenes.montage"):
        from .desktop_scene_export import describe
        return describe(op, parameters)
    elif op in ("results.scenes.camera_path", "results.scenes.sweep"):
        from .desktop_scene_tools import describe
        return describe(op, parameters)
    elif op.startswith(("workspace.scene.", "results.scenes.")):
        add("scene name graphic view", "string")
        add("tab", "string", choices=["saved","tools","shot"])
        add("graphics", "array", schema={"items":{"type":"string"},"minItems":1,"uniqueItems":True})
        add("members", "array", schema={"items":{"type":"object","required":["graphic"],
            "properties":{"graphic":{"type":"string"},"visible":{"type":"boolean"},
                          "opacity":{"type":"number","minimum":0,"maximum":1}},
            "additionalProperties":False}})
        add("index", "integer", schema={"minimum":0})
        add("opacity", "number", schema={"minimum":0,"maximum":1})
        add("visible confirm", "boolean")
    elif op.startswith("results.graphics.") and op != "results.graphics.probe":
        add("graphic_id scaffold_id if_match name", "string")
        add("field", "string", description="A field of the loaded SU2 result by its SU2 output name, such as "
            "Temperature or Skin_Friction_Coefficient.")
        add("patch settings", "object", description="Consult the active graphic and available fields.")
        add("scaffold_ids", "array", schema={"items":{"type":"string"},"minItems":1,"uniqueItems":True})
        add("component", "string", choices=["magnitude","x","y","z"],
            description="Vector fields only. Magnitude is used when it is absent.")
    elif op.startswith("images."):
        add("fmt preset item field colour", "string")
        add("time", "number", description="A recorded time in seconds.")
        add("frames", "string", choices=["current", "all", "range"])
        add("width height", "integer", nullable=True, nullable_pair=["width","height"],
            schema={"minimum":16,"maximum":8192},
            description="Pixels. Set both dimensions to null to use the original Images form.")
        add("values", "object")
        add("ids", "array", schema={"items":{"type":"string"}})
    elif op.startswith("reports.quantity."):
        add("kind id if_match name format corner policy", "string")
        add("confirm", "boolean")
        add("options", "object", description="Resolve kind-specific options using reports.quantity.schema.")
        add("over_time", "boolean")
        add("size", "integer")
    elif op.startswith(("mesh.", "viewport.")):
        from .mesh_contracts import describe
        return describe(op, parameters)
    elif op.startswith(("materials.", "inlet.", "thermal.", "wrapper.")) or op == "expressions.objective":
        from .material_contracts import describe
        return describe(op, parameters)
    elif op.startswith("results."):
        from .result_contracts import describe
        return describe(op, parameters)
    elif op.startswith(("config.", "fields.", "objects.", "zones.", "history.", "plan.")):
        add("key scope kind filename name", "string")
        add("raw confirm redo", "boolean")
        add("index", "integer", schema={"minimum":0})
        add("limit", "integer", schema={"minimum":1, "maximum":1024})
        add("order", "array", schema={"items":{"type":"string"}})
        add("rows", "array", description="Component rows in the order returned by fields.components.")
        add("steps", "array", schema={"items":{"type":"object"}})
        if op == "plan.apply":
            add("check", "boolean")
        if op == "fields.apply":
            add("fields", "array", schema={"minItems":1,"items":{"type":"object","required":["key"]}})
        elif op == "objects.put":
            add("fields", "object")
        elif op == "fields.set" and "key" in parameters:
            add("value", "any", schema={"oneOf":[{"type":t} for t in ("number","string","boolean","array","object")]},
                description="Use fields.get for the key's format. Raw mode takes SU2 text.")
    elif op == "design.variables.series":
        add("kind", "string")
        add("side", "string", choices=["solver","optimizer","both"])
        add("values", "object")
        add("markers", "array", schema={"items":{"type":"string"}})
        add("scale value", "number")
        add("scope", "string")
    elif op == "design.variables.import":
        add("text scope", "string")
    elif op.startswith("design.boxes."):
        add("marker scope", "string")
        add("margin", "number")
        add("planar", "boolean")
    elif op.startswith("design."):
        add("kind scope", "string")
        add("side", "string", choices=["solver","optimizer"])
        add("params", "array", description="Components in design variable order.")
    elif op == "expressions.check":
        from .expressions import KEYS
        add("key", "string", choices=sorted(KEYS))
        add("value", "string")
        add("dimension", "integer", choices=[2,3])
        add("markers blocking", "array", schema={"items":{"type":"string"}})
    elif op == "monitors.pressure":
        add("apply", "boolean")
        add("stride", "integer", schema={"minimum":1})
        add("probes", "array", schema={"minItems":1,"items":{"type":"object",
            "required":["name","coordinates"],"additionalProperties":False,
            "properties":{"name":{"type":"string","pattern":"^[A-Za-z_][A-Za-z0-9_]*$"},
                          "coordinates":{"type":"array","minItems":2,"maxItems":3,"items":{"type":"number"}}}}},
            description="Supply one finite coordinate per mesh dimension.")
    elif op == "package.preflight":
        from .staging import MODES, GRADIENTS, OPTIMIZERS
        add("ranks", "integer", schema={"minimum":1})
        add("extras", "array", schema={"items":{"type":"string"}})
        add("mode", "string", choices=list(MODES))
        add("optimizer", "string", choices=list(OPTIMIZERS))
        add("gradient", "string", choices=list(GRADIENTS))
        from .adjoint_start import HELP
        add("start_from", "string", description=HELP)
    elif op.startswith("reports.case."):
        add("author format notes organisation paper title", "string")
        add("images sections", "array", schema={"items":{"type":"string"}})
        add("copy_to", "string", nullable=True, description="Also copy the report to this file inside the saved "
            "project folder, relative to it or absolute. An existing file is not replaced.")
    elif op.startswith("run."):
        if op == "run.start":
            from .staging import MODES, GRADIENTS, OPTIMIZERS
            add("mode", "string", choices=list(MODES))
            add("ranks", "integer", schema={"minimum":1},
                description="MPI ranks. Omit to use the process count stored in the project.")
            from .launch_options import CONTRACT
            add("launch", CONTRACT["type"], schema=CONTRACT["schema"], description=CONTRACT["description"])
            add("gradient", "string", choices=list(GRADIENTS))
            add("optimizer", "string", choices=list(OPTIMIZERS))
            add("extras", "array", schema={"items":{"type":"string"}})
            from .adjoint_start import HELP
            add("start_from", "string", description=HELP)
        add("confirm show custom_pressure_units last_per_step", "boolean")
        add("name field marker time detrend window output", "string")
        add("pressure fields", "array", schema={"minItems":1,"items":{"type":"string"}})
        add("sample_rate pressure_scale reference_pressure overlap time_from time_to length_m velocity_m_s percentile", "number")
        if op in ("run.fft", "run.acoustics"):
            add("sample_rate", "number", schema={"exclusiveMinimum":0}, description=(
                "Hertz. Supply either a time column or a manual rate. "
                "The rate must match recorded physical seconds." if op == "run.acoustics" else
                "Hertz. Use a time column or a manual rate that agrees with recorded Cur_Time. "
                "Manual times start at zero. For nonuniform records use the time column."))
        if op == "run.acoustics":
            from .upstream86.aeroacoustics import WINDOWS
            add("window", "string", choices=list(WINDOWS))
            add("detrend", "string", choices=["none","mean","linear"])
            add("pressure_scale reference_pressure", "number", schema={"exclusiveMinimum":0})
            add("segment_length", "integer", schema={"minimum":2}, description="At most the available samples after skipping startup. Window energy must be positive.")
            add("overlap", "number", schema={"minimum":0,"exclusiveMaximum":1})
        if op == "run.fft":
            add("window", "string", choices=["none","hann"])
            add("output", "string", choices=["hz","period","St"])
            add("length_m velocity_m_s", "number", schema={"exclusiveMinimum":0},
                description="Required only for Strouhal output.")
        add("skip_samples offset", "integer", schema={"minimum":0})
        add("limit", "integer", schema={"minimum":1,"maximum":5000})
        if op == "run.comparison":
            add("baseline target", "integer", description="Evaluation ID from this project history.")
        elif op == "run.stations":
            add("baseline", "string")
    elif op == "workspace.tree.select":
        add("category key", "string")
    return result


def catalogue(operations, signatures):
    from su2flow_ui.commands import default_registry
    registry = default_registry().operations
    result = {}
    for op, fn in operations.items():
        params = signatures[op]
        if not params:
            continue
        own = getattr(fn, "_su2_contract", None)
        if own is not None:
            if own.keys() != params.keys():
                raise ValueError(f"{op}: the argument contract does not match its signature.")
            result[op] = deepcopy(own)
            continue
        if getattr(fn, "_su2_provider_id", None) == op and op in registry:
            specs = provider_contracts(registry[op], params)
        else:
            specs = adapter_contracts(op, params)
        if specs:
            # A desktop guard can narrow the classic command even when its signature matches.
            if op in ("results.scaffolds.remove", "results.cell_selections.remove"):
                specs["policy"].update(choices=["refuse"], description="Clear all references before removal.")
                specs["if_match"].update(nullable=False, required_for_action=True,
                                          description="Supply the current surface etag.")
            if op in ("workspace.object.open", "workspace.tree.new"):
                specs["category"].update(choices=["graphics"], description="Local graphics only.")
            if op == "workspace.tree.new":
                specs["key"].update(choices=["mesh"], description="Create a mesh display.")
            if "confirm" in specs and op != "results.scenes.montage":
                specs["confirm"].update(required_for_action=True, description="Set true to proceed.")
            result[op] = specs
    return result
