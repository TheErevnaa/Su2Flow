"""Argument contracts for the operations in material_ops."""

PREFIXES = ("materials.fluid.", "materials.solution.", "materials.mixture.", "materials.compatibility", "wrapper.", "expressions.objective")


def describe(op, params):
    from . import solution_ops
    if op.startswith(solution_ops.PREFIX):
        return solution_ops.describe(op, params)
    from .fluid_models import FIELDS
    from .wrapper_driver import DOMAIN, KINDS
    result = {}

    def add(name, kind, description, *, nullable=False, **extra):
        if name in params:
            result[name] = dict(type=kind, nullable=nullable, description=description, **extra)

    positive = {"exclusiveMinimum": 0}
    if op.startswith("wrapper."):
        add("rows", "array",
            "Rules for targets from wrapper.formulas. An empty list clears them on apply. Give one formula per "
            "component, in the listed order. Runs require pysu2, or pysu2ad for adjoint replay. Several ranks need MPI builds.",
            schema=dict(uniqueItems=True, items=dict(
                type="object", required=["kind", "target", "formulas"], additionalProperties=False,
                properties=dict(kind=dict(type="string", enum=list(KINDS)),
                                target=dict(type="string", minLength=1, description=f"Marker name, or {DOMAIN} for sources, frame rates, far-field angles and heat source position."),
                                formulas=dict(type="array", minItems=1, maxItems=20,
                                              items=dict(type="string", minLength=1, maxLength=512))))))
        for axis in "xyz":
            add(axis, "number", f"Sample {axis.upper()} coordinate in metres.")
        add("t", "number", "Sample time in seconds.", schema={"minimum": 0})
        add("dimension", "integer", "Mesh dimension.", choices=[2, 3])
        return result
    add("query", "string", "Case-insensitive library search.")
    add("scope", "string", "Existing configuration scope, such as master.")
    add("material", "string", "Material ID from materials.fluid.list.")
    add("model", "string", "SU2 model that receives the constants.", choices=list(FIELDS),
        nullable=op == "materials.fluid.list")
    add("phase", "string", "Phase on the selected isobar.", choices=["gas", "liquid", "supercritical"])
    add("pressure", "integer", "Exact library isobar pressure in Pa.", schema=positive)
    for key, end in (("minimum", "Lower"), ("maximum", "Upper")):
        add(key, "number", f"{end} temperature in K. Stay within the source data.", schema=positive)
    add("temperature", "number", "Temperature in K at which the constants match the library.", schema=positive)
    add("tolerance", "number", "Maximum relative error as a fraction.", schema={"minimum": 0, "exclusiveMaximum": 1})
    add("confirm", "boolean", "Set true after reviewing the transfer to apply it.")
    add("offset", "integer", "First record.", schema={"minimum": 0})
    add("limit", "integer", "Number of records.", schema={"minimum": 1, "maximum": 500})
    add("species", "array", "Library fluids in SPECIES_INIT order. The remainder species is last.",
        schema=dict(minItems=2, maxItems=21, items=dict(
            type="object", required=["material", "phase", "pressure"], additionalProperties=False,
            properties=dict(material=dict(type="string"), phase=dict(type="string", enum=["gas", "supercritical"]),
                            pressure=dict(type="integer", exclusiveMinimum=0)))))
    for key, text in (("turbulent_prandtl", "Turbulent Prandtl"), ("lewis", "Lewis")):
        add(key, "array", f"{text} number for each species. The library does not supply it.", nullable=True,
            schema=dict(items=dict(type="number", exclusiveMinimum=0)))
    return result
