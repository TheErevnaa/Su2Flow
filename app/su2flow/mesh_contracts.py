"""Parameter metadata for SU2 mesh and viewport adapters. Original delegates keep their contracts."""


def describe(op, params):
    result = {}

    def add(names, kind, *, nullable=False, **extra):
        for name in names.split():
            if name in params:
                result[name] = dict(type=kind, nullable=nullable, **extra)

    if op in ("mesh.cgns.upload", "mesh.replace.upload"):
        ext = ".cgns" if op == "mesh.cgns.upload" else ".su2"
        add("name", "string", description=f"Local {ext} filename without a directory.")
        add("offset", "integer", schema={"minimum": 0},
            description="Next byte offset. Zero restarts the upload.")
        add("data", "string", description="Base64 chunk of 1 through 524288 decoded bytes.")
    elif op == "mesh.export":
        add("offset", "integer", schema={"minimum": 0}, description="Byte offset in the selected mesh.")
        add("limit", "integer", schema={"minimum": 1, "maximum": 1048576})
        add("zone", "string", nullable=True, description="Zone name, or null for the complete mesh.")
    elif op in ("mesh.motion.apply", "mesh.motion.preview"):
        add("model", "string", choices=["ROTATING_FRAME", "RIGID_MOTION", "MOVING_WALL"])
        add("unit", "string", choices=["rad/s", "rpm"])
        add("speed", "number", schema={"not": {"const": 0}},
            description="Signed nonzero angular speed in the selected unit.")
    elif op in ("mesh.fan.apply", "mesh.fan.preview"):
        add("mode", "string", choices=["RATIO", "DIFFERENCE"])
        add("direction", "string", choices=["along", "against"],
            description="Flow relative to the exported fan normal.")
        for key, speed in (("low", "below Mach 0.5"), ("high", "at or above Mach 0.5")):
            add(key, "array", schema={"minItems": 2, "maxItems": 2,
                "items": {"type": "number", "minimum": 0}},
                description=f"Pressure then temperature {speed}. Ratios must be positive. Differences may be zero.")
    elif op == "mesh.nearest_point":
        add("coordinates", "array", schema={"minItems": 3, "maxItems": 3, "items": {"type": "number"}},
            description="Finite X, Y and Z in mesh coordinates.")
    elif op in ("mesh.measure", "viewport.measure"):
        schema = {"minItems": 2, "items": {"type": "integer", "minimum": 0}}
        description = "Ordered zero-based point IDs on the original mesh in the selected zone, independent of solution time."
        if op == "viewport.measure":
            schema["maxItems"] = 3
            description = ("Ordered zero-based point IDs from viewport.surface_point. Moving rulers follow the selected time. "
                           "During a sensitivity "
                           "or FFD preview, IDs refer to the preview. Use mesh.measure for the underlying mesh. "
                           "Two for distance or three for angle with the vertex second. Adjacent points must differ.")
            add("kind", "string", choices=["distance", "angle"])
        add("points", "array", schema=schema, description=description)
    elif op in ("mesh.orientation", "mesh.quality"):
        add("region", "string")
        if op == "mesh.orientation":
            add("marker", "string", nullable=True, description="Boundary marker. Omit when selecting cells.")
            add("highlight", "boolean", nullable=True, description="True selects, false clears, null leaves highlighting unchanged.")
            add("cells", "string", nullable=True, choices=["flip", "inconsistent", "flat"],
                description="Cell test. Omit when selecting a marker.")
        else:
            add("non_orth", "number", schema={"minimum": 1, "maximum": 180}, description="Angle in degrees.")
            add("skew", "number", schema={"minimum": 0.1, "maximum": 100})
    elif op == "mesh.quality_fields":
        fields = ["nonOrthoAngle", "skewness", "aspectRatio", "cellVolume", "cellDeterminant", "faceWeight"]
        add("fields", "array", nullable=True, schema={"minItems": 1, "items": {"type": "string", "enum": fields}})
    elif op == "mesh.record_quality":
        add("apply", "boolean")
    elif op in ("mesh.transform.preview", "mesh.transform.apply"):
        kinds = ["scale", "translate", "rotate"]
        if op == "mesh.transform.apply":
            kinds.append("undo")
            add("confirm", "boolean")
        add("kind", "string", choices=kinds)
        add("values", "object", description="Scale or translate with x, y and z. Rotate with XYZ origin and axis arrays and angle in degrees. Scale factors must be positive and the axis nonzero.")
    elif op == "viewport.snapshot":
        add("scale", "integer", schema={"minimum": 1, "maximum": 8})
        add("quality", "integer", schema={"minimum": 1, "maximum": 100}, description="Original JPEG quality option. Managed snapshots use PNG.")
        add("dpi samples", "integer", schema={"minimum": 0}, description="Zero selects the default.")
        add("transparent white_paper include_legend include_annotations", "boolean")
        add("copy_to", "string", nullable=True, description="Also copy the picture to this .png file inside "
            "the saved project folder, relative to it or absolute. An existing file is not replaced.")
    elif op == "viewport.snapshot.read":
        add("id", "string", description="ID from the latest readable viewport.snapshot in this document and API session. PNGs up to 32 MiB are cached.")
        add("offset", "integer", schema={"minimum": 0}, description="Byte offset in the captured PNG.")
        add("limit", "integer", schema={"minimum": 1, "maximum": 1048576},
            description="Maximum bytes before base64 encoding. The response includes total and sha256.")
    elif op == "viewport.surface_point":
        add("x y", "integer", schema={"minimum": 0}, description="Viewport pixel measured from the bottom left.")
    elif op == "viewport.inspect":
        add("kind", "string", choices=["point", "cell"])
        add("index", "integer", schema={"minimum": 0})
        add("highlight", "boolean")
        add("centre", "boolean", description="Requires highlighting when true.")
    elif op in ("viewport.measure_zone_points", "viewport.annotate_zone_points"):
        add("points", "array", schema={"minItems": 2, "items": {"oneOf": [
            {"type": "integer", "minimum": 0},
            {"type": "object", "required": ["zone", "point"], "additionalProperties": False,
             "properties": {"zone": {"type": "string"}, "point": {"type": "integer", "minimum": 0}}}]}},
            description="Zero-based point IDs. Use {zone, point} entries when there is more than one zone. "
                        "Annotations take two points for distance or three for angle, vertex second.")
        add("kind", "string", choices=["distance", "angle"])
    elif op == "viewport.select_zone_cells":
        add("vertices", "array", schema={"minItems": 3, "items": {"type": "array", "minItems": 2,
            "maxItems": 2, "items": {"type": "number"}}}, description="Finite viewport pixel pairs from the bottom left.")
        add("visible_only add", "boolean")
        add("zones", "array", nullable=True, schema={"minItems": 1, "uniqueItems": True, "items": {"type": "string"}},
            description="Zone names, or null for every zone. Leave null with visible_only.")
    elif op == "viewport.select_polygon":
        add("vertices", "array", schema={"minItems": 3, "items": {"type": "array", "minItems": 2,
            "maxItems": 2, "items": {"type": "number"}}}, description="Finite viewport pixel pairs.")
        add("visible_only add", "boolean")

    if op == "mesh.replace.apply":
        keys = ["surface", "region", "marker", "replacement"]
        add("surface_markers", "array", nullable=True, description=(
            "One explicit same-zone replacement for every missing Results marker from preview."),
            schema={"items": {"type": "object", "required": keys, "additionalProperties": False,
                              "properties": {k: {"type": "string"} for k in keys}}})
    if op in ("mesh.cgns.apply", "mesh.replace.preview", "mesh.replace.apply",
              "mesh.transform.apply", "mesh.transform.undo"):
        for name in ("source", "target", "configuration"):
            add(name, "string", schema={"pattern": "^[0-9a-f]{64}$"},
                description=f"SHA-256 of the {name}. Use the current upload or preview digest.")
    return result
