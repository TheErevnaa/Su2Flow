"""Desktop contract metadata for material transfers and Python boundary formulas."""


def _rows(inlet):
    from .inlet_driver import LABELS
    from .thermal_driver import UNITS

    def formula(description):
        return dict(type="string", minLength=1, maxLength=512, description=description)

    fields = {"marker": dict(type="string", minLength=1)}
    item = dict(type="object", properties=fields, additionalProperties=False)
    if inlet:
        item["required"] = ["marker", "kind"]
        item["anyOf"] = [{"required": [key]} for key in ("first", "second", "direction")]
        fields.update(
            kind=dict(type="string", enum=list(LABELS)),
            first=formula("First quantity named by inlet.formulas. Use a positive value."),
            second=formula("Second quantity named by inlet.formulas. Speed must be nonnegative."),
            direction=dict(type="array", minItems=3, maxItems=3,
                           items=formula("Direction component."),
                           description="Nonzero XYZ vector, normalized by the driver. Use zero Z in 2D."),
        )
    else:
        item["required"] = ["marker", "key", "formula"]
        fields.update(key=dict(type="string", enum=list(UNITS)),
                      formula=formula("Heat flux in W/m² or positive wall temperature in K."))
    return dict(items=item, uniqueItems=True)


_MATERIAL_OPS = {
    "materials.list", "materials.properties", "materials.preview", "materials.apply",
    "materials.solids.list", "materials.solids.preview", "materials.solids.apply",
    "materials.liquid.list", "materials.liquid.preview", "materials.liquid.apply", "materials.liquid.review",
    "materials.transport.list", "materials.transport.preview", "materials.transport.apply", "materials.transport.review",
}


def describe(op, params):
    from . import material_ops_contracts
    if op.startswith(material_ops_contracts.PREFIXES):
        return material_ops_contracts.describe(op, params)
    result = {}

    def add(name, kind, description, *, nullable=False, **extra):
        if name in params:
            result[name] = dict(type=kind, nullable=nullable, description=description, **extra)

    if op in ("inlet.preview", "inlet.apply", "thermal.preview", "thermal.apply"):
        family = op.split(".")[0]
        inlet = family == "inlet"
        add("rows", "array",
            f"One rule per marker from {family}.formulas. An empty list clears overrides on apply. "
            "Use one-line ASCII expressions with x, y, z, t, pi, arithmetic and listed functions. "
            "Limit each expression to 128 syntax nodes. Runs require Direct and pysu2. Several ranks need an MPI build.",
            schema=_rows(inlet))
        for axis in "xyz":
            extra = " Use zero in 2D." if inlet and axis == "z" else ""
            add(axis, "number", f"Sample {axis.upper()} coordinate in metres." + extra)
        add("t", "number", "Sample time in seconds.", schema={"minimum": 0})
        if inlet:
            add("dimension", "integer", "Mesh dimension.", choices=[2, 3], nullable=op == "inlet.apply")
    elif op in _MATERIAL_OPS:
        from .transport import MODELS
        source = op.rsplit(".", 1)[0]
        add("query", "string", "Case-insensitive library search.")
        add("material", "string", f"Material ID from {source}.list.")
        add("scope", "string", "Existing configuration scope, such as master.")
        add("model", "string", "Transport model. Sutherland requires a gas.",
            choices=list(MODELS), nullable=op == "materials.transport.list")
        add("properties", "string", "thermal for the heat equation: density, Cp and conductivity. structural for the "
            "elasticity solver: modulus of elasticity, Poisson ratio and density.", choices=["thermal", "structural"])
        add("stored", "boolean", "Use the stored Sutherland fit within its published interval.")
        add("phase", "string", "Phase on the selected isobar.", choices=["gas", "liquid", "supercritical"])
        add("pressure", "integer" if source == "materials.liquid" else "number",
            "Exact library isobar pressure in Pa.", schema={"exclusiveMinimum": 0})
        for key, end in (("minimum", "Lower"), ("maximum", "Upper")):
            add(key, "number", f"{end} temperature in K. Use an increasing interval within the source data.",
                schema={"exclusiveMinimum": 0})
        add("temperature", "number", "Temperature in K at which the value is taken. Use null for a constant solid and for structural values, or for the middle of the interval of a transport constant.",
            nullable=True, schema={"exclusiveMinimum": 0})
        add("density", "number", "Density in kg/m3 of a solid whose library entry has none. Null for all others.",
            nullable=True, schema={"exclusiveMinimum": 0})
        add("tolerance", "number", "Maximum relative fit error as a fraction.",
            schema={"minimum": 0, "exclusiveMaximum": 1})
        add("confirm", "boolean", "Set true after reviewing the transfer to apply it.")
    return result
