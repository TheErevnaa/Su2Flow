"""``Material``: the fluid or solid of a scope (plan §6, layer L3).

Shape (decided for P5a): **one ``Material`` per scope** (id ``"material"``).
SU2 has one material per zone; the per-zone material *lists* of the FEA
solver (``ELASTICITY_MODULUS``, ``POISSON_RATIO``, ``MATERIAL_DENSITY`` ...
one value per material region) are kept as the tuples the file holds.

``phase`` (read-only) follows ``SOLVER``: ``fluid`` (flow solvers),
``solid_heat`` (``HEAT_EQUATION``), ``solid_elastic`` (``ELASTICITY``), or
``None`` (``NONE``/``MULTIPHYSICS``/``TEMPLATE_SOLVER``). The object is
listed when the phase is known or a material key is set here.

Fields depend on the selected models (``MODEL_FIELDS``): the fluid model
(``FLUID_MODEL``), the viscosity and conductivity models (viscous solvers),
the incompressible density model, and the solid's ``MATERIAL_MODEL``. A
field set in the file is always shown, even when the model does not use it.
Values are file-native (no unit conversion). ``set(field, v)`` writes one
key (a no-op when the value is already the one SU2 uses); ``None`` unsets.

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any

from ..diagnostics import Diagnostic
from ._util import changes_needed, commit, effective_value, solver
from .base import ObjectError, ObjectType, ObjectView

OBJECT_ID = "material"

#: field -> key, in display order
FIELDS: dict[str, str] = {
    # fluid
    "fluid_model": "FLUID_MODEL",
    "gamma_value": "GAMMA_VALUE",
    "gas_constant": "GAS_CONSTANT",
    "critical_temperature": "CRITICAL_TEMPERATURE",
    "critical_pressure": "CRITICAL_PRESSURE",
    "critical_density": "CRITICAL_DENSITY",
    "acentric_factor": "ACENTRIC_FACTOR",
    "molecular_weight": "MOLECULAR_WEIGHT",
    "specific_heat_cp": "SPECIFIC_HEAT_CP",
    "cp_polycoeffs": "CP_POLYCOEFFS",
    "mixing_viscosity_model": "MIXING_VISCOSITY_MODEL",
    "inc_density_model": "INC_DENSITY_MODEL",
    "density": "INC_DENSITY_INIT",
    "thermal_expansion_coeff": "THERMAL_EXPANSION_COEFF",
    "viscosity_model": "VISCOSITY_MODEL",
    "mu_constant": "MU_CONSTANT",
    "mu_ref": "MU_REF",
    "mu_t_ref": "MU_T_REF",
    "sutherland_constant": "SUTHERLAND_CONSTANT",
    "mu_polycoeffs": "MU_POLYCOEFFS",
    "conductivity_model": "CONDUCTIVITY_MODEL",
    "thermal_conductivity_constant": "THERMAL_CONDUCTIVITY_CONSTANT",
    "prandtl_lam": "PRANDTL_LAM",
    "kt_polycoeffs": "KT_POLYCOEFFS",
    "turbulent_conductivity_model": "TURBULENT_CONDUCTIVITY_MODEL",
    "prandtl_turb": "PRANDTL_TURB",
    # solid
    "material_model": "MATERIAL_MODEL",
    "material_compressibility": "MATERIAL_COMPRESSIBILITY",
    "elasticity_modulus": "ELASTICITY_MODULUS",
    "poisson_ratio": "POISSON_RATIO",
    "material_density": "MATERIAL_DENSITY",
    "formulation_elasticity_2d": "FORMULATION_ELASTICITY_2D",
    "material_thermal_expansion_coeff": "MATERIAL_THERMAL_EXPANSION_COEFF",
    "material_reference_temperature": "MATERIAL_REFERENCE_TEMPERATURE",
}
KEY_FIELD = {k: f for f, k in FIELDS.items()}
ALL_KEYS = tuple(FIELDS.values())
LABELS = {
    "density": "Density (INC_DENSITY_INIT)",
    "gamma_value": "Ratio of specific heats",
    "gas_constant": "Specific gas constant",
    "specific_heat_cp": "Specific heat (cp)",
    "mu_constant": "Laminar viscosity",
    "mu_ref": "Sutherland reference viscosity",
    "mu_t_ref": "Sutherland reference temperature",
    "prandtl_lam": "Laminar Prandtl number",
    "prandtl_turb": "Turbulent Prandtl number",
    "thermal_conductivity_constant": "Thermal conductivity",
    "elasticity_modulus": "Young's modulus",
    "poisson_ratio": "Poisson's ratio",
    "material_density": "Density",
    # Brief F2: readable labels instead of the spelled-out key (tree labels)
    "conductivity_model": "Thermal conductivity model",
    "cp_polycoeffs": "Cp polynomial coefficients",
    "kt_polycoeffs": "Conductivity polynomial coefficients",
    "mu_polycoeffs": "Viscosity polynomial coefficients",
    "inc_density_model": "Density model",
    "mixing_viscosity_model": "Mixture viscosity model",
    "thermal_expansion_coeff": "Thermal expansion coefficient",
    "formulation_elasticity_2d": "2D elasticity formulation",
    "material_reference_temperature": "Stress-free reference temperature",
    "material_thermal_expansion_coeff": "Solid thermal expansion coefficient",
}

FLUID_SOLVERS = ("EULER", "NAVIER_STOKES", "RANS", "INC_EULER", "INC_NAVIER_STOKES", "INC_RANS",
                 "FEM_EULER", "FEM_NAVIER_STOKES", "FEM_RANS", "FEM_LES", "NEMO_EULER",
                 "NEMO_NAVIER_STOKES")
VISCOUS_SOLVERS = ("NAVIER_STOKES", "RANS", "INC_NAVIER_STOKES", "INC_RANS",
                   "FEM_NAVIER_STOKES", "FEM_RANS", "FEM_LES", "NEMO_NAVIER_STOKES")
INC_FLOW = ("INC_EULER", "INC_NAVIER_STOKES", "INC_RANS")
RANS_SOLVERS = ("RANS", "INC_RANS", "FEM_RANS")

#: (selector field, its value) -> the fields that value uses
MODEL_FIELDS: dict[tuple[str, str], tuple[str, ...]] = {
    ("fluid_model", "STANDARD_AIR"): (),
    ("fluid_model", "IDEAL_GAS"): ("gamma_value", "gas_constant"),
    ("fluid_model", "VW_GAS"): ("gamma_value", "gas_constant", "critical_temperature",
                                "critical_pressure"),
    ("fluid_model", "PR_GAS"): ("gamma_value", "gas_constant", "critical_temperature",
                                "critical_pressure", "acentric_factor"),
    ("fluid_model", "CONSTANT_DENSITY"): ("specific_heat_cp",),
    ("fluid_model", "INC_IDEAL_GAS"): ("molecular_weight", "specific_heat_cp"),
    ("fluid_model", "INC_IDEAL_GAS_POLY"): ("molecular_weight", "cp_polycoeffs"),
    ("fluid_model", "FLUID_MIXTURE"): ("molecular_weight", "specific_heat_cp",
                                       "mixing_viscosity_model"),
    ("inc_density_model", "CONSTANT"): ("density",),
    ("inc_density_model", "BOUSSINESQ"): ("density", "thermal_expansion_coeff"),
    ("viscosity_model", "CONSTANT_VISCOSITY"): ("mu_constant",),
    ("viscosity_model", "SUTHERLAND"): ("mu_ref", "mu_t_ref", "sutherland_constant"),
    ("viscosity_model", "POLYNOMIAL_VISCOSITY"): ("mu_polycoeffs",),
    ("conductivity_model", "CONSTANT_CONDUCTIVITY"): ("thermal_conductivity_constant",),
    ("conductivity_model", "CONSTANT_PRANDTL"): ("prandtl_lam",),
    ("conductivity_model", "POLYNOMIAL_CONDUCTIVITY"): ("kt_polycoeffs",),
    ("turbulent_conductivity_model", "CONSTANT_PRANDTL_TURB"): ("prandtl_turb",),
}
SOLID_HEAT_FIELDS = ("material_density", "specific_heat_cp", "thermal_conductivity_constant")
SOLID_ELASTIC_FIELDS = ("material_model", "material_compressibility", "elasticity_modulus",
                        "poisson_ratio", "material_density", "formulation_elasticity_2d",
                        "material_thermal_expansion_coeff", "material_reference_temperature")


def phase(case: Any, scope: str) -> str | None:
    s = solver(case, scope)
    if s in FLUID_SOLVERS:
        return "fluid"
    if s == "HEAT_EQUATION":
        return "solid_heat"
    if s == "ELASTICITY":
        return "solid_elastic"
    return None


def _value(case: Any, scope: str, field: str) -> Any:
    return effective_value(case, scope, FIELDS[field])


def shown_fields(case: Any, scope: str) -> tuple[str, ...]:
    """The fields the selected models use, plus every field set here."""
    ph = phase(case, scope)
    s = solver(case, scope)
    names: list[str] = []
    if ph == "fluid":
        names.append("fluid_model")
        names += MODEL_FIELDS.get(("fluid_model", _value(case, scope, "fluid_model")), ())
        if s in INC_FLOW:
            names.append("inc_density_model")
            names += MODEL_FIELDS.get(("inc_density_model",
                                       _value(case, scope, "inc_density_model")), ())
        if s in VISCOUS_SOLVERS:
            for sel in ("viscosity_model", "conductivity_model"):
                names.append(sel)
                names += MODEL_FIELDS.get((sel, _value(case, scope, sel)), ())
        if s in RANS_SOLVERS:
            names.append("turbulent_conductivity_model")
            names += MODEL_FIELDS.get(("turbulent_conductivity_model",
                                       _value(case, scope, "turbulent_conductivity_model")), ())
    elif ph == "solid_heat":
        names += SOLID_HEAT_FIELDS
    elif ph == "solid_elastic":
        names += SOLID_ELASTIC_FIELDS
    doc = case.document(scope)
    names += [f for f, k in FIELDS.items() if doc.has(k)]
    keep = set(names)
    return tuple(f for f in FIELDS if f in keep)


class MaterialView(ObjectView):
    type = "Material"

    def fields(self) -> dict[str, Any]:
        out: dict[str, Any] = {"phase": phase(self.case, self.scope)}
        for f in shown_fields(self.case, self.scope):
            out[f] = _value(self.case, self.scope, f)
        return out

    def keys(self) -> tuple[str, ...]:
        doc = self.case.document(self.scope)
        return tuple(k for k in ALL_KEYS if doc.has(k))

    def labels(self) -> dict[str, str]:
        out = {"phase": "Phase"}
        for f in shown_fields(self.case, self.scope):
            out[f] = LABELS.get(f) or f.replace("_", " ").capitalize()
        return out

    def sources(self) -> dict[str, str]:
        return {f: self.case.get(FIELDS[f], self.scope).source
                for f in shown_fields(self.case, self.scope)}

    def set(self, field: str, value: Any) -> None:
        if field == "phase":
            if value == phase(self.case, self.scope):
                return
            raise ObjectError("read_only_field", "phase follows SOLVER; set SOLVER instead")
        if field not in FIELDS:
            raise ObjectError("unknown_field", f"Material has no field {field!r}")
        key = FIELDS[field]
        commit(self.case, self.scope, changes_needed(self.case, self.scope, {key: value}))


class MaterialType(ObjectType):
    name = "Material"
    keys = ALL_KEYS

    def list(self, case: Any, scope: str) -> list[ObjectView]:
        doc = case.document(scope)
        if phase(case, scope) is None and not any(doc.has(k) for k in ALL_KEYS):
            return []
        return [MaterialView(case, scope, OBJECT_ID)]

    def add(self, case: Any, scope: str, **fields: Any) -> ObjectView:
        fields.pop("phase", None)
        bad = sorted(set(fields) - set(FIELDS))
        if bad:
            raise ObjectError("unknown_field", f"Material has no field(s) {', '.join(bad)}")
        # selectors first, so that a later value is checked against them
        order = sorted(fields, key=lambda f: list(FIELDS).index(f))
        changes = {FIELDS[f]: fields[f] for f in order if fields[f] is not None}
        commit(case, scope, changes_needed(case, scope, changes, explicit=True))
        return MaterialView(case, scope, OBJECT_ID)

    def remove(self, case: Any, obj: ObjectView) -> None:
        commit(case, obj.scope, {k: None for k in ALL_KEYS if case.document(obj.scope).has(k)})

    def validate(self, case: Any, scope: str) -> list[Diagnostic]:
        # the counts of the per-material lists are codecs.rules'
        # (rule_material_list_count); key applicability is the feature model's
        return []


def owners() -> dict[str, dict]:
    return {k: {"object": "Material", "field": f} for f, k in FIELDS.items()}


def key_fields(table: Any = None) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for f, k in FIELDS.items():
        d: dict[str, Any] = {"name": f, "type": "value",
                             "label": LABELS.get(f) or f.replace("_", " ").capitalize()}
        out[k] = [d]
    return out


MATERIAL = MaterialType()
MATERIAL.owners = owners
MATERIAL.key_fields = key_fields

TYPES: dict[str, ObjectType] = {"Material": MATERIAL}

__all__ = ["TYPES", "MATERIAL", "MaterialType", "MaterialView", "FIELDS", "ALL_KEYS",
           "MODEL_FIELDS", "phase", "shown_fields", "owners", "key_fields"]
