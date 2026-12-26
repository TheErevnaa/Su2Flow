"""Result schemas of the operations in material_ops."""

_TEXT = {"type": "string"}
_NUMBER = {"type": "number"}
_NOTES = {"type": "array", "items": _TEXT}


def _object(description="", **properties):
    out = dict(type="object", properties=properties)
    return dict(out, description=description) if description else out


def _list(item, description=""):
    out = dict(type="array", items=item)
    return dict(out, description=description) if description else out


_INTERVAL = dict(_list(_NUMBER, "Lower and upper temperature in K."), minItems=2, maxItems=2)
_REFUSED = _list(_object(item=_TEXT, reason=_TEXT))
_FLUID = _object(
    "Constants matched at one temperature. Errors are relative fractions over the interval.",
    material=_TEXT, phase=_TEXT, pressure={"type": "integer", "description": "Library isobar in Pa."},
    model=_TEXT, interval=_INTERVAL, temperature=dict(_NUMBER, description="Matching temperature in K."),
    source=_TEXT, fields=_list(_object(key=_TEXT, value=_NUMBER, unit=_TEXT)),
    errors=dict(type="object", additionalProperties=_object(
        error=_NUMBER, worst=dict(_NUMBER, description="Temperature in K of the largest error."))),
    max_error=_NUMBER,
    curve=dict(type="object", additionalProperties=_list(
        _list(_NUMBER), "Rows of temperature in K, library value and model value.")),
    notes=_NOTES)
_MIXTURE = _object(
    "Species lists in SPECIES_INIT order, the remainder species last.",
    species=_list({"type": "object"}),
    fields=_list(_object(key=_TEXT, unit=_TEXT, values=_list(_NUMBER), origin=dict(enum=["library", "user"]))),
    interval=_INTERVAL, temperature=dict(_NUMBER, description="INC_TEMPERATURE_INIT in K."),
    max_error=_NUMBER, notes=_NOTES)
_FORMULAS = _object(
    "Saved formulas and the targets this case accepts.",
    rows=_list({"type": "object"}), targets={}, functions=_list(_TEXT),
    variables=dict(type="object", additionalProperties=_TEXT), unsupported=_REFUSED)

_OFFER = _object(
    "What one library entry writes into each property group of the case.",
    entry=_TEXT, name=_TEXT, scope=_TEXT, state={"type": "object", "description": "Phase, pressure in Pa, composition and temperatures in K."},
    needs_density={"type": "boolean", "description": "The library has no density for this solid. Give your own."},
    rows=_list(_object(
        group=_TEXT, title=_TEXT, model={"type": ["string", "null"]}, ok={"type": "boolean"},
        reason=dict(_TEXT, description="Why the entry cannot fill this group, or empty."),
        fields=_list(_object(key=_TEXT, label=_TEXT, unit=_TEXT, value={}, current={}, is_set={"type": "boolean"})),
        error={"type": ["number", "null"], "description": "Largest relative error over the interval."},
        errors={"type": "object"}, notes=_NOTES, source=_TEXT, curve={"type": "object"}, unknown_range={"type": "boolean"},
        spread=_list({"type": "object"}, "For every curve: one value, polynomial or formula, its range in K, pressure in Pa, the ends of "
                                         "the library data there, how far the solver is off, and the same in words."),
        better={"type": ["object", "null"], "description": "A polynomial that can replace the constant: model, error, range in K. Give it as models."},
        before=dict(_TEXT, description="Model of the case that models replaces."))))

from . import solution_ops  # noqa: E402

RESULTS = {
    **solution_ops.RESULTS,
    "materials.fluid.list": _list(_object(material=_TEXT, name=_TEXT, phase=_TEXT, pressure=_NUMBER,
                                          interval=_INTERVAL, source=_TEXT), "Library records for the model."),
    "materials.fluid.preview": _FLUID,
    "materials.fluid.apply": _FLUID,
    "materials.fluid.review": _object(
        "Saved transfers that still reproduce the configuration.",
        reviews=_list({"type": "object"}), note=dict(_TEXT, description="Empty, or why a saved review no longer applies."),
        model={"type": ["string", "null"], "description": "Gas model of the scope that accepts a transfer."}),
    "materials.mixture.preview": _MIXTURE,
    "materials.mixture.apply": _MIXTURE,
    "materials.mixture.review": _object(review={"type": ["object", "null"]}, note=_TEXT),
    "materials.offer.kinds": _object(
        "What the case can take from the library.",
        groups=_list(_object(group=_TEXT, title=_TEXT, model={"type": ["string", "null"]}, reason=_TEXT)),
        imports=_list(_object(model=_TEXT, title=_TEXT, name=_TEXT, reason=dict(_TEXT, description="Empty when it can be used now.")))),
    "materials.offer.states": _object("States of one library entry.", states=_list({"type": "object"}), needs_density={"type": "boolean"}, start={"type": "object"}),
    "materials.offer.preview": _OFFER,
    "materials.offer.apply": _OFFER,
    "materials.compatibility": _object(
        "One page of library records.", total={"type": "integer"}, offset={"type": "integer"},
        records=_list(_object(id=_TEXT, name=_TEXT, category=_TEXT, targets={},
                              refused=_list(_object(target=_TEXT, reason=_TEXT)))),
        reactions=_REFUSED, unsupported=_REFUSED),
    "wrapper.formulas": _FORMULAS,
    "wrapper.preview": _list(_object(kind=_TEXT, target=_TEXT, unit=_TEXT,
                                     values=_list(_object(label=_TEXT, value=_NUMBER))),
                             "Formula values at the sample point and time."),
    "wrapper.apply": _FORMULAS,
    "expressions.objective": _object(
        solver=_TEXT, math_problem=_TEXT, objectives=_list(_TEXT),
        allowed=_list(_TEXT, "Objectives this solver evaluates. Empty when SU2Flow has no list for the solver."),
        errors=_NOTES, notes=_NOTES),
}
