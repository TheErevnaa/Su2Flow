"""``Boundary``: one mesh marker with one kind plus N roles (plan §6, layer L3).

Model
=====
* **Kind** — the boundary condition. One *primary key* per kind (the
  ``KINDS`` table below, taken from ``CConfig::SetMarkers`` of SU2 v8.6:
  every option that gives a marker a ``KindBC``). Layout and stride come
  from the option table (``data/su2_options_v8_6.json``) through the
  codecs; the table here only names the values of a record.
* **Roles** — per-marker attributes held in marker lists
  (``MARKER_MONITORING``, ``MARKER_PLOTTING`` ...; table ``ROLES``) and the
  marker *pairs* of ``MARKER_ZONE_INTERFACE``,
  ``MARKER_MIXINGPLANE_INTERFACE`` and ``MARKER_TURBOMACHINERY``
  (``PAIR_ROLES``; the partner is the field ``<role>_partner``).
* **Weak kinds** — ``MARKER_ZONE_INTERFACE`` and ``MARKER_FLUID_LOAD`` are
  roles, but SU2 counts their markers as boundary markers of the config
  file (``nMarker_CfgFile``). A marker whose only membership is one of
  these keys has that role's name as its ``kind`` (``zone_interface``,
  ``fluid_load``); a marker with a real kind lists them in ``roles`` only.
  The tutorials need this: CHT interface markers are in both
  ``MARKER_CHT_INTERFACE`` and ``MARKER_ZONE_INTERFACE``; FSI walls are in
  ``MARKER_HEATFLUX``/``MARKER_PRESSURE`` and ``MARKER_FLUID_LOAD``.
* **Companions** — per-marker data in other keys: ``INC_INLET_TYPE`` /
  ``INC_OUTLET_TYPE`` (aligned **by position** with ``MARKER_INLET`` /
  ``MARKER_OUTLET``) and the records keyed **by marker name**:
  ``MARKER_WALL_FUNCTIONS``, ``MARKER_INLET_TURBULENT``,
  ``MARKER_INLET_SPECIES``, ``MARKER_WALL_SPECIES``, ``MARKER_EMISSIVITY``,
  ``WALL_ROUGHNESS``, ``MARKER_ACTDISK_BEM_CG``, ``MARKER_ACTDISK_BEM_AXIS``.
  The global ``INLET_TYPE``/``ACTDISK_TYPE``/``ENGINE_INFLOW_TYPE`` only
  change field labels (``labels()``), never the layout.

Pairs (decided for P5a)
-----------------------
Two-marker records (``MARKER_PERIODIC`` periodic/donor, ``MARKER_ACTDISK``
inlet/outlet face, ``MARKER_CHT_INTERFACE``, ``MARKER_FLUID_INTERFACE``) give
**both** markers the kind (SU2 does the same). Each marker is its own
``Boundary``; the record is shared and shown on both sides with the field
``partner`` (the other marker) and the read-only field ``side`` (``0`` =
first marker of the record, ``1`` = second). Editing a value or the partner
on either side rewrites that one record. A marker that owns a record (first)
uses it; otherwise the record where it is second. Removing either marker
removes the record; the other marker keeps its roles and loses that kind.

Fields of a view
----------------
``marker``, ``kind`` (``None`` when the marker only has roles), ``roles``
(tuple, ``ROLE_ORDER``), the kind's value fields (``KINDS``), ``partner`` and
``side`` for pair kinds, the companion fields that apply to the kind (or that
the marker has), and ``<pair role>_partner`` for pair roles it has.
``obj.set(field, value)`` re-encodes only the key(s) that field lives in and
writes them with ``case.set``; a key left empty is unset. ``kind`` changes
with ``obj.set("kind", k)`` (kinds without values) or
``obj.change_kind(k, **values)``.

Scopes (multizone)
-----------------
The object list of a scope shows the markers of **that scope's own file**
only. A zone also gets, key by key, every boundary key the master sets and
the zone file does not (SU2 ``CConfig::SetDefaultFromConfig``; a zone that
sets ``MARKER_HEATFLUX`` replaces the master's list, the master's
``MARKER_CHT_INTERFACE`` still applies). Those inherited markers are not
listed as zone objects; they are edited in the master. ``validate`` of a
zone uses the effective kinds: a zone marker that also gets a kind from the
master is reported as ``marker_two_kinds``, and a role-only zone marker
whose kind comes from the master is not ``role_without_kind``.

Design keys
-----------
Renaming a marker also renames it in ``DV_MARKER`` and in the marker lists
of ``DEFINITION_DV`` (same scope, one commit). Removing a boundary (or
``change_kind(None)``) that would leave ``DV_MARKER``/``DEFINITION_DV``
naming a marker without any boundary kind is refused (``ObjectError``
``marker_in_design``); the design variable is not deleted silently.

Writer rule (plan §6): every primary key once; markers keep the file's order,
new ones are appended; aligned companions are edited at the same position.

Standard library only; no Qt.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from ..codecs._common import MarkerKindRecord, MarkerRecord, WallSpeciesRecord
from ..diagnostics import Diagnostic
from ._util import as_tuple, commit, is_incompressible, own_value, resolve_label
from .base import ObjectError, ObjectType, ObjectView

MASTER = "master"


# ===================================================================== tables
@dataclass(frozen=True)
class Field:
    """One named value of a record. ``start``/``width`` index the record's
    numbers; ``type`` is ``float``, ``vec3`` or ``enum`` (the record kind of
    ``MARKER_RIEMANN``/``MARKER_GILES``)."""

    name: str
    type: str
    start: int = 0
    width: int = 1
    label: str = ""
    label_when: tuple = ()
    #: display unit ``{dimension, si, us}`` when no ``label_when`` rule gives one
    #: (a rule's ``units`` member gives the unit of the variant it labels)
    unit: Mapping[str, str] | None = None

    def schema(self, extra: Mapping[str, Any] | None = None) -> dict:
        d: dict[str, Any] = {"name": self.name, "type": self.type, "label": self.label}
        if self.unit:
            d["unit"] = dict(self.unit)
        if self.label_when:
            d["label_when"] = [dict(r) for r in self.label_when]
        if extra:
            d.update(extra)
        return d


@dataclass(frozen=True)
class Kind:
    """A boundary kind. ``layout``: ``list`` (marker list), ``value1`` (one
    number per marker, ``addStringDoubleListOption``), ``stride`` (fixed
    record), ``kind_values`` (marker, enum, numbers) or ``pairs``."""

    name: str
    key: str
    layout: str
    fields: tuple[Field, ...] = ()
    partner: bool = False
    label: str = ""


def _lw(key: str, labels: Mapping[str, Any], when: Any = None) -> dict:
    """A ``label_when`` rule. A label may be given as ``(label, unit)``: the
    unit then sits in the rule's ``units`` member beside the label, so label
    and unit come out of the same rule (unit None: the value has no unit)."""
    d: dict[str, Any] = {"key": key}
    d.update(_labels_units(labels))
    if when is not None:
        d["when"] = when
    return d


def _fw(field: str, labels: Mapping[str, Any]) -> dict:
    d: dict[str, Any] = {"field": field}
    d.update(_labels_units(labels))
    return d


def _labels_units(labels: Mapping[str, Any]) -> dict:
    lab: dict[str, str] = {}
    units: dict[str, Any] = {}
    for v, x in labels.items():
        if isinstance(x, tuple):
            lab[v] = x[0]
            units[v] = dict(x[1]) if x[1] else None
        else:
            lab[v] = x
    return {"labels": lab, "units": units} if units else {"labels": lab}


# Display units (``{dimension, si, us}``; display only, never converted).
# US column: SU2's US system (ft, slug, s, R, lbf). Only the lengths SU2
# divides by 12 for US (CConfig.cpp:5350-5388: "The US system uses feet, but
# SU2 assumes that the grid is in inches"; SURFACE_MOTION_ORIGIN among them)
# are in inches (U_LENGTH_IN).
U_TEMPERATURE = {"dimension": "temperature", "si": "K", "us": "R"}
U_PRESSURE = {"dimension": "pressure", "si": "Pa", "us": "psf"}
U_DENSITY = {"dimension": "density", "si": "kg/m^3", "us": "slug/ft^3"}
U_VELOCITY = {"dimension": "velocity", "si": "m/s", "us": "ft/s"}
U_MASS_FLOW = {"dimension": "mass_flow", "si": "kg/s", "us": "slug/s"}
U_FORCE = {"dimension": "force", "si": "N", "us": "lbf"}
U_LENGTH = {"dimension": "length", "si": "m", "us": "ft"}
U_LENGTH_IN = {"dimension": "length", "si": "m", "us": "in"}
U_ANGULAR_VELOCITY = {"dimension": "angular_velocity", "si": "rad/s", "us": "rad/s"}
U_ANGLE = {"dimension": "angle", "si": "deg", "us": "deg"}
U_RPM = {"dimension": "rotational_speed", "si": "rev/min", "us": "rev/min"}
U_HEAT_FLUX = {"dimension": "heat_flux", "si": "W/m^2", "us": "lbf/(ft*s)"}
U_HTC = {"dimension": "heat_transfer_coefficient", "si": "W/(m^2*K)", "us": "lbf/(ft*s*R)"}
# MARKER_DAMPER: force = -area * constant * velocity (v8.4 CFEASolver.cpp:2054-2066,
# BC_Damper), so the constant is a force per area per velocity
U_DAMPING = {"dimension": "damping_per_area", "si": "N*s/m^3", "us": "lbf*s/ft^3"}
# Actuator disk MASSFLOW: value / (rho_ref * V_ref), divided again by 32.174 in US
# (v8.4 CEulerSolver.cpp:3749-3757): kg/s, lbm/s
U_MASS_FLOW_LBM = {"dimension": "mass_flow", "si": "kg/s", "us": "lbm/s"}
# Actuator disk POWER: value / (rho_ref * V_ref^3 / 550) (v8.4 CEulerSolver.cpp:3711-3713):
# horsepower in US (550 ft*lbf/s); in SI the same arithmetic counts units of 550 W
U_ACT_POWER = {"dimension": "power", "si": "550 W", "us": "hp"}
#: label of a value a variant does not use
NOT_USED = "Not used for this type"
_NU = (NOT_USED, None)


_INC = {"ref": "is_incompressible"}
# Labels and units of the record values per type. Sources: the MARKER_INLET,
# MARKER_OUTLET, MARKER_ACTDISK, MARKER_GILES formats of config_template.cfg
# (v8.6.0) and CConfig.cpp (v8.6.0) 1700-1730; the per-type meaning of the
# MARKER_RIEMANN / MARKER_GILES values from the solver, which is only in the
# v8.4 tree (SU2_CFD/src/solvers/CEulerSolver.cpp: BC_Riemann 5111-5225,
# BC_TurboRiemann 5582-5690, BC_Giles 6263-6460, 9292-9296). A type whose
# boundary code never reads a value gets NOT_USED (SU2 stops with "Invalid
# Riemann input!" for a Riemann type the boundary code does not handle).
# Compressible INLET_TYPE other than TOTAL_CONDITIONS / MASS_FLOW: "Unsupported
# INLET_TYPE." (v8.6.0 CEulerSolver.cpp:7227, 7352, 7422). The incompressible solvers need an
# INC_INLET_TYPE per inlet (CConfig.cpp:5618-5626); value 1 is the
# temperature for both of their types.
_INC_SOLVERS = {s: ("Temperature", U_TEMPERATURE)
                for s in ("INC_EULER", "INC_NAVIER_STOKES", "INC_RANS")}
_INLET_A = (_lw("INC_INLET_TYPE", {"VELOCITY_INLET": ("Temperature", U_TEMPERATURE),
                                   "PRESSURE_INLET": ("Temperature", U_TEMPERATURE)}, _INC),
            _lw("SOLVER", _INC_SOLVERS, _INC),
            _lw("INLET_TYPE", {"TOTAL_CONDITIONS": ("Total temperature", U_TEMPERATURE),
                               "MASS_FLOW": ("Density", U_DENSITY),
                               "INPUT_FILE": _NU, "VELOCITY_INLET": _NU,
                               "PRESSURE_INLET": _NU}))
_INLET_B = (_lw("INC_INLET_TYPE", {"VELOCITY_INLET": ("Velocity magnitude", U_VELOCITY),
                                   "PRESSURE_INLET": ("Total pressure", U_PRESSURE)}, _INC),
            _lw("INLET_TYPE", {"TOTAL_CONDITIONS": ("Total pressure", U_PRESSURE),
                               "MASS_FLOW": ("Velocity magnitude", U_VELOCITY),
                               "INPUT_FILE": _NU, "VELOCITY_INLET": _NU,
                               "PRESSURE_INLET": _NU}))
_INLET_DIR = (_lw("INLET_TYPE", {"INPUT_FILE": _NU, "VELOCITY_INLET": _NU,
                                 "PRESSURE_INLET": _NU}, {"not": _INC}),)
_OUTLET = (_lw("INC_OUTLET_TYPE", {
    "PRESSURE_OUTLET": ("Back pressure (static gauge)", U_PRESSURE),
    "MASS_FLOW_OUTLET": ("Target mass flow", U_MASS_FLOW)}, _INC),)
_P, _T, _RHO = U_PRESSURE, U_TEMPERATURE, U_DENSITY
_RIEMANN_TYPES = ("TOTAL_CONDITIONS_PT", "DENSITY_VELOCITY", "STATIC_PRESSURE",
                  "TOTAL_SUPERSONIC_INFLOW", "STATIC_SUPERSONIC_INFLOW_PT",
                  "STATIC_SUPERSONIC_INFLOW_PD", "MIXING_IN", "MIXING_OUT", "MIXING_IN_1D",
                  "MIXING_OUT_1D", "SUPERSONIC_OUTFLOW", "RADIAL_EQUILIBRIUM",
                  "TOTAL_CONDITIONS_PT_1D", "STATIC_PRESSURE_1D", "MASS_FLOW_OUTLET")


def _per_type(used: Mapping[str, Any]) -> dict:
    """Every Riemann/Giles type (``Riemann_Map`` = ``Giles_Map``,
    option_structure.hpp:2031-2064): its label and unit, NOT_USED when absent."""
    return {t: used.get(t, _NU) for t in _RIEMANN_TYPES}


_RIEMANN_A = (_fw("riemann_type", _per_type({
    "TOTAL_CONDITIONS_PT": ("Total pressure", _P), "DENSITY_VELOCITY": ("Density", _RHO),
    "STATIC_PRESSURE": ("Static pressure", _P),
    "STATIC_SUPERSONIC_INFLOW_PT": ("Static pressure", _P),
    "STATIC_SUPERSONIC_INFLOW_PD": ("Static pressure", _P),
    "RADIAL_EQUILIBRIUM": ("Static pressure at mid-span", _P)})),)
_RIEMANN_B = (_fw("riemann_type", _per_type({
    "TOTAL_CONDITIONS_PT": ("Total temperature", _T),
    "DENSITY_VELOCITY": ("Velocity magnitude", U_VELOCITY),
    "STATIC_SUPERSONIC_INFLOW_PT": ("Static temperature", _T),
    "STATIC_SUPERSONIC_INFLOW_PD": ("Static density", _RHO)})),)
_RIEMANN_DIR = (_fw("riemann_type", _per_type({
    "TOTAL_CONDITIONS_PT": ("Flow direction", None), "DENSITY_VELOCITY": ("Flow direction", None),
    "STATIC_SUPERSONIC_INFLOW_PT": ("Mach number (x, y, z)", None),
    "STATIC_SUPERSONIC_INFLOW_PD": ("Mach number (x, y, z)", None)})),)
_GILES_A = (_fw("giles_type", _per_type({
    "TOTAL_CONDITIONS_PT": ("Total pressure", _P), "TOTAL_CONDITIONS_PT_1D": ("Total pressure", _P),
    "STATIC_PRESSURE": ("Static pressure", _P), "STATIC_PRESSURE_1D": ("Static pressure", _P),
    "RADIAL_EQUILIBRIUM": ("Static pressure at mid-span", _P),
    "MASS_FLOW_OUTLET": ("Target mass flow", U_MASS_FLOW)})),)
_GILES_B = (_fw("giles_type", _per_type({
    "TOTAL_CONDITIONS_PT": ("Total temperature", _T),
    "TOTAL_CONDITIONS_PT_1D": ("Total temperature", _T),
    "MASS_FLOW_OUTLET": ("Mass-flow relaxation factor", None)})),)
_GILES_DIR = (_fw("giles_type", _per_type({
    "TOTAL_CONDITIONS_PT": ("Flow direction (normal, tangential, span)", None),
    "TOTAL_CONDITIONS_PT_1D": ("Flow direction (normal, tangential, span)", None)})),)
# MARKER_ACTDISK: ( inlet face, outlet face, takeoff value 1, takeoff value 2,
# takeoff rev/min, cruise value 1, cruise value 2, cruise rev/min )
# (config_template.cfg 1269-1283: psf, R, lbs in US). Value 2 is read only by
# VARIABLES_JUMP; the other types read value 1 of takeoff (Mach < 0.5) or
# cruise (CEulerSolver.cpp 3540-3760, v8.4). MASSFLOW and POWER: units from the
# v8.4 arithmetic, see U_MASS_FLOW_LBM and U_ACT_POWER.
_F, _RPM = U_FORCE, U_RPM
_ACT = {
    "VARIABLES_JUMP": (("Takeoff pressure jump", _P), ("Takeoff temperature jump", _T),
                       ("Takeoff rev/min", _RPM), ("Cruise pressure jump", _P),
                       ("Cruise temperature jump", _T), ("Cruise rev/min", _RPM)),
    "BC_THRUST": (("Takeoff BC thrust", _F), _NU, ("Takeoff rev/min", _RPM),
                  ("Cruise BC thrust", _F), _NU, ("Cruise rev/min", _RPM)),
    "NET_THRUST": (("Takeoff target net thrust", _F), _NU, ("Takeoff rev/min", _RPM),
                   ("Cruise target net thrust", _F), _NU, ("Cruise rev/min", _RPM)),
    "DRAG_MINUS_THRUST": (("Takeoff drag minus thrust", _F), _NU, ("Takeoff rev/min", _RPM),
                          ("Cruise drag minus thrust", _F), _NU, ("Cruise rev/min", _RPM)),
    "MASSFLOW": (("Takeoff target mass flow", U_MASS_FLOW_LBM), _NU, ("Takeoff rev/min", _RPM),
                 ("Cruise target mass flow", U_MASS_FLOW_LBM), _NU, ("Cruise rev/min", _RPM)),
    "POWER": (("Takeoff target power", U_ACT_POWER), _NU, ("Takeoff rev/min", _RPM),
              ("Cruise target power", U_ACT_POWER), _NU, ("Cruise rev/min", _RPM)),
    "VARIABLE_LOAD": (_NU,) * 6,
    "BLADE_ELEMENT": (("Takeoff drag minus thrust", _F), _NU, ("Takeoff rev/min", _RPM),
                      ("Cruise drag minus thrust", _F), _NU, ("Cruise rev/min", _RPM)),
}
_ACT_NAMES = ("takeoff_a", "takeoff_b", "takeoff_rpm", "cruise_a", "cruise_b", "cruise_rpm")


def _act_fields() -> tuple[Field, ...]:
    # the base label and unit: SU2's default ACTDISK_TYPE= VARIABLES_JUMP (CConfig.cpp:1686)
    return tuple(Field(n, "float", i, 1, _ACT["VARIABLES_JUMP"][i][0],
                       (_lw("ACTDISK_TYPE", {t: v[i] for t, v in _ACT.items()}),),
                       _ACT["VARIABLES_JUMP"][i][1])
                 for i, n in enumerate(_ACT_NAMES))


def _f(name, start=0, label="", width=1, type_=None, label_when=(), unit=None):
    return Field(name, type_ or ("vec3" if width == 3 else "float"), start, width, label,
                 tuple(label_when), unit)


#: Every SU2 v8.6 option that gives a marker a boundary kind
#: (``CConfig::SetMarkers``), in SU2's order.
KINDS: tuple[Kind, ...] = (
    Kind("euler_wall", "MARKER_EULER", "list", label="Euler (slip) wall"),
    Kind("farfield", "MARKER_FAR", "list", label="Far-field"),
    Kind("symmetry", "MARKER_SYM", "list", label="Symmetry plane"),
    Kind("periodic", "MARKER_PERIODIC", "stride", (
        # angles in degrees: option_structure.inl 1740-1764 (deg2rad)
        _f("rotation_center", 0, "Rotation centre", 3, unit=U_LENGTH),
        _f("rotation_angles", 3, "Rotation angles", 3, unit=U_ANGLE),
        _f("translation", 6, "Translation", 3, unit=U_LENGTH)), partner=True,
        label="Periodic"),
    Kind("actuator_disk", "MARKER_ACTDISK", "stride", _act_fields(), partner=True,
         label="Actuator disk"),
    Kind("nearfield", "MARKER_NEARFIELD", "list", label="Near-field"),
    Kind("fluid_interface", "MARKER_FLUID_INTERFACE", "pairs", partner=True,
         label="Fluid interface"),
    Kind("cht_interface", "MARKER_CHT_INTERFACE", "pairs", partner=True,
         label="CHT interface"),
    Kind("inlet", "MARKER_INLET", "stride", (
        # base label and unit: SU2's default INLET_TYPE= TOTAL_CONDITIONS (CConfig.cpp:1706)
        _f("a", 0, "Total temperature", label_when=_INLET_A, unit=U_TEMPERATURE),
        _f("b", 1, "Total pressure", label_when=_INLET_B, unit=U_PRESSURE),
        _f("direction", 2, "Flow direction", 3, label_when=_INLET_DIR)), label="Inlet"),
    Kind("riemann", "MARKER_RIEMANN", "kind_values", (
        Field("riemann_type", "enum", -1, 1, "Riemann type"),
        _f("a", 0, "First value (follows the Riemann type)", label_when=_RIEMANN_A),
        _f("b", 1, "Second value (follows the Riemann type)", label_when=_RIEMANN_B),
        _f("direction", 2, "Direction (follows the Riemann type)", 3,
           label_when=_RIEMANN_DIR)), label="Riemann"),
    Kind("giles", "MARKER_GILES", "kind_values", (
        Field("giles_type", "enum", -1, 1, "Giles type"),
        _f("a", 0, "First value (follows the Giles type)", label_when=_GILES_A),
        _f("b", 1, "Second value (follows the Giles type)", label_when=_GILES_B),
        _f("direction", 2, "Flow direction (normal, tangential, span)", 3,
           label_when=_GILES_DIR),
        _f("relax_avg", 5, "Under-relaxation (average)"),
        _f("relax_fourier", 6, "Under-relaxation (Fourier)")), label="Giles"),
    Kind("engine_inflow", "MARKER_ENGINE_INFLOW", "value1", (
        # base: SU2's default ENGINE_INFLOW_TYPE= FAN_FACE_MACH (CConfig.cpp:1894)
        _f("value", 0, "Fan face Mach", label_when=(_lw("ENGINE_INFLOW_TYPE", {
            "FAN_FACE_MACH": ("Fan face Mach", None),
            "FAN_FACE_MDOT": ("Fan face mass flow", U_MASS_FLOW),
            "FAN_FACE_PRESSURE": ("Fan face pressure", U_PRESSURE)}),)),),
         label="Engine inflow"),
    Kind("engine_exhaust", "MARKER_ENGINE_EXHAUST", "stride", (
        _f("total_temperature", 0, "Total nozzle temperature", unit=U_TEMPERATURE),
        _f("total_pressure", 1, "Total nozzle pressure", unit=U_PRESSURE)),
         label="Engine exhaust"),
    Kind("supersonic_inlet", "MARKER_SUPERSONIC_INLET", "stride", (
        _f("temperature", 0, "Static temperature", unit=U_TEMPERATURE),
        _f("pressure", 1, "Static pressure", unit=U_PRESSURE),
        _f("velocity", 2, "Velocity", 3, unit=U_VELOCITY)), label="Supersonic inlet"),
    Kind("supersonic_outlet", "MARKER_SUPERSONIC_OUTLET", "list", label="Supersonic outlet"),
    Kind("internal", "MARKER_INTERNAL", "list", label="Internal"),
    Kind("custom", "MARKER_CUSTOM", "list", label="Custom"),
    Kind("outlet", "MARKER_OUTLET", "value1", (
        _f("value", 0, "Back pressure (static)", label_when=_OUTLET, unit=U_PRESSURE),),
         label="Outlet"),
    Kind("isothermal_wall", "MARKER_ISOTHERMAL", "value1", (
        _f("temperature", 0, "Wall temperature", unit=U_TEMPERATURE),), label="Isothermal wall"),
    Kind("smoluchowski_maxwell", "MARKER_SMOLUCHOWSKI_MAXWELL", "value1", (
        _f("temperature", 0, "Wall temperature", unit=U_TEMPERATURE),),
         label="Smoluchowski/Maxwell slip wall"),
    # heat flux and coefficient: the template writes "(J/m^2)" and "(J/(K*m^2))"
    # (config_template.cfg 1180-1189); the solver uses them as rates (W).
    Kind("heatflux_wall", "MARKER_HEATFLUX", "value1", (
        _f("heat_flux", 0, "Heat flux", unit=U_HEAT_FLUX),), label="Heat-flux wall"),
    Kind("heattransfer_wall", "MARKER_HEATTRANSFER", "stride", (
        _f("heat_transfer_coefficient", 0, "Heat-transfer coefficient", unit=U_HTC),
        _f("ambient_temperature", 1, "Reservoir temperature", unit=U_TEMPERATURE)),
         label="Convective wall"),
    Kind("clamped", "MARKER_CLAMPED", "list", label="Clamped"),
    Kind("normal_displacement", "MARKER_NORMAL_DISPL", "value1", (
        _f("displacement", 0, "Normal displacement", unit=U_LENGTH),),
         label="Normal displacement"),
    Kind("pressure", "MARKER_PRESSURE", "value1", (
        _f("pressure", 0, "Pressure", unit=U_PRESSURE),), label="Pressure load"),
    Kind("damper", "MARKER_DAMPER", "value1", (
        _f("damping_constant", 0, "Damping constant", unit=U_DAMPING),), label="Damper"),
    # MARKER_LOAD: force = direction/|direction| * load * multiplier * area / nodes
    # (v8.4 CFEASolver.cpp:1957-2016, BC_Dir_Load): the load is a traction (Pa),
    # the multiplier a plain factor
    Kind("load", "MARKER_LOAD", "stride", (
        _f("load", 0, "Load (traction)", unit=U_PRESSURE), _f("multiplier", 1, "Multiplier"),
        _f("direction", 2, "Direction", 3)), label="Load"),
    Kind("displacement", "MARKER_DISPLACEMENT", "stride", (
        _f("displacement", 0, "Displacement", unit=U_LENGTH), _f("multiplier", 1, "Multiplier"),
        _f("direction", 2, "Direction", 3)), label="Displacement"),
)
KIND_BY_NAME = {k.name: k for k in KINDS}
KIND_BY_KEY = {k.key: k for k in KINDS}

#: marker-list roles: role -> key
ROLES: dict[str, str] = {
    "monitoring": "MARKER_MONITORING",
    "plotting": "MARKER_PLOTTING",
    "analyze": "MARKER_ANALYZE",
    "designing": "MARKER_DESIGNING",
    "deform_mesh": "MARKER_DEFORM_MESH",
    "deform_mesh_sym_plane": "MARKER_DEFORM_MESH_SYM_PLANE",
    "deform_mesh_internal": "MARKER_DEFORM_MESH_INTERNAL",
    "moving": "MARKER_MOVING",
    "python_custom": "MARKER_PYTHON_CUSTOM",
    "fluid_load": "MARKER_FLUID_LOAD",
    "shroud": "MARKER_SHROUD",
    "sobolev": "MARKER_SOBOLEVBC",
    "species_strong_bc": "MARKER_SPECIES_STRONG_BC",
    "geometry": "GEO_MARKER",
}
#: marker-pair roles: role -> key (first, second) per pair
PAIR_ROLES: dict[str, str] = {
    "zone_interface": "MARKER_ZONE_INTERFACE",
    "mixingplane_interface": "MARKER_MIXINGPLANE_INTERFACE",
    "turbomachinery": "MARKER_TURBOMACHINERY",
    # ( original_1, copy_1, ... ): SU2 duplicates the original marker on mesh
    # read under the copy's name (config_template.cfg 1564-1566); the
    # partner of the original is its copy
    "create_copy": "MARKER_CREATE_COPY",
}
ROLE_ORDER = tuple(ROLES) + tuple(PAIR_ROLES)
#: roles whose markers SU2 counts as config-file boundary markers
WEAK_KINDS = ("zone_interface", "fluid_load")

#: keys aligned by position with a primary key
ALIGNED: dict[str, tuple[str, str]] = {   # field -> (key, primary key)
    "inc_inlet_type": ("INC_INLET_TYPE", "MARKER_INLET"),
    "inc_outlet_type": ("INC_OUTLET_TYPE", "MARKER_OUTLET"),
}
#: per-marker records keyed by marker name: field -> (key, layout, label)
COMPANIONS: dict[str, tuple[str, str, str]] = {
    "wall_function": ("MARKER_WALL_FUNCTIONS", "wall_function", "Wall function"),
    "inlet_turbulent": ("MARKER_INLET_TURBULENT", "values", "Inlet turbulence values"),
    "inlet_species": ("MARKER_INLET_SPECIES", "values", "Inlet species values"),
    "wall_species": ("MARKER_WALL_SPECIES", "wall_species", "Wall species conditions"),
    "emissivity": ("MARKER_EMISSIVITY", "value1", "Wall emissivity"),
    "roughness": ("WALL_ROUGHNESS", "value1", "Sand-grain roughness height"),
    "bem_cg": ("MARKER_ACTDISK_BEM_CG", "pair_values", "BEM centre of gravity (inlet, outlet)"),
    "bem_axis": ("MARKER_ACTDISK_BEM_AXIS", "pair_values", "BEM axis (inlet, outlet)"),
}
_WALLS = ("heatflux_wall", "isothermal_wall", "heattransfer_wall")
#: companion fields shown for a kind (others only when the marker has them)
KIND_COMPANIONS: dict[str, tuple[str, ...]] = {
    "inlet": ("inc_inlet_type", "inlet_turbulent", "inlet_species"),
    "outlet": ("inc_outlet_type",),
    "actuator_disk": ("bem_cg", "bem_axis"),
    **{w: ("wall_function", "wall_function_values", "roughness", "wall_species", "emissivity")
       for w in _WALLS},
}
#: Fields of a moving marker, aligned **by position** with ``MARKER_MOVING``:
#: field -> (key, width, label). Width 0: one enum per marker; 1: one number
#: per marker; 3: (x, y, z) per marker. SU2 v8.6 ``CConfig.cpp``: 4641
#: "Number of SURFACE_MOVEMENT must match number of MARKER_MOVING"; 4711-4777:
#: a vector key that is not written is zero for every moving marker, a written
#: one needs three values per marker ("must be three times the number of
#: MARKER_MOVING"), MOVE_MOTION_ORIGIN one per marker (default NO).
MOVING: dict[str, tuple[str, int, str]] = {
    "surface_movement": ("SURFACE_MOVEMENT", 0, "Surface movement"),
    "motion_origin": ("SURFACE_MOTION_ORIGIN", 3, "Motion origin (x, y, z)"),
    "translation_rate": ("SURFACE_TRANSLATION_RATE", 3, "Translation rate (x, y, z)"),
    "rotation_rate": ("SURFACE_ROTATION_RATE", 3, "Rotation rate (x, y, z)"),
    "pitching_omega": ("SURFACE_PITCHING_OMEGA", 3, "Pitching angular frequency (x, y, z)"),
    "pitching_ampl": ("SURFACE_PITCHING_AMPL", 3, "Pitching amplitude (x, y, z)"),
    "pitching_phase": ("SURFACE_PITCHING_PHASE", 3, "Pitching phase (x, y, z)"),
    "plunging_omega": ("SURFACE_PLUNGING_OMEGA", 3, "Plunging angular frequency (x, y, z)"),
    "plunging_ampl": ("SURFACE_PLUNGING_AMPL", 3, "Plunging amplitude (x, y, z)"),
    "move_motion_origin": ("MOVE_MOTION_ORIGIN", 1, "Move the motion origin (0/1)"),
}
#: help text of the moving fields (the schema has no help member yet)
MOVING_HELP = ("SU2 needs one entry per moving marker in every list that is written: when "
               "one moving marker sets a vector and another does not, the other gets "
               "(0, 0, 0) (MOVE_MOTION_ORIGIN: 0), which is what SU2 uses when the list is "
               "not written at all. A list no moving marker sets is not written.")
MOVING_ALIGNED = tuple(v[0] for v in MOVING.values())

#: unit of each x, y, z part of a MOVING vector field (CConfig.cpp 2494-2511 and
#: config_template.cfg 644-669: rad/s, degrees, m/s, m; the origin is one of
#: the lengths SU2 divides by 12 for US, CConfig.cpp:5362-5366)
MOVING_UNITS: dict[str, Mapping[str, str] | None] = {
    "motion_origin": U_LENGTH_IN,
    "translation_rate": U_VELOCITY,
    "rotation_rate": U_ANGULAR_VELOCITY,
    "pitching_omega": U_ANGULAR_VELOCITY,
    "pitching_ampl": U_ANGLE,
    "pitching_phase": U_ANGLE,
    "plunging_omega": U_ANGULAR_VELOCITY,
    "plunging_ampl": U_LENGTH,
}

#: label and unit data of companion fields for schema ``fields`` (description
#: only). Sources: WALL_ROUGHNESS "This must be in m." (config_template.cfg
#: 1505); MARKER_ACTDISK_BEM_CG / _AXIS formats (template 1285-1293);
#: MARKER_INLET_TURBULENT: SA one value (NuFactor), SST two (intensity,
#: viscosity ratio) (template 1441-1444; CConfig.cpp:5977-5989 stops on another
#: count); MARKER_WALL_FUNCTIONS extra values per type (option_structure.inl,
#: COptionWallFunction: EQUILIBRIUM and LOGARITHMIC models 2 numbers + 1
#: integer, NONEQUILIBRIUM a RANS model name + 1 number, the others none);
#: MARKER_INLET_SPECIES / MARKER_WALL_SPECIES: one entry per SPECIES_INIT
#: species (template 947-950, 1196-1202).
_XYZ = (("x", "X"), ("y", "Y"), ("z", "Z"))
_WF_VALUES = [{"name": "exchange_distance", "label": "Exchange distance", "unit": U_LENGTH},
              {"name": "stretching_factor", "label": "Stretching factor"},
              {"name": "n_points", "label": "Number of points in the wall model"}]
COMPANION_FIELD_DATA: dict[str, dict] = {
    "roughness": {"unit": {"dimension": "length", "si": "m", "us": "m"}},
    "bem_cg": {"components": [
        {"name": f"{side}_{a}", "label": f"{side.capitalize()} face centre {b}",
         "unit": U_LENGTH} for side in ("inlet", "outlet") for a, b in _XYZ]},
    "bem_axis": {"components": [
        {"name": f"{side}_{a}", "label": f"{side.capitalize()} face axis {b}"}
        for side in ("inlet", "outlet") for a, b in _XYZ]},
    "inlet_turbulent": {"components_when": [{"key": "KIND_TURB_MODEL", "components": {
        "SA": [{"name": "nu_factor", "label": "Viscosity ratio nu_tilde/nu (NuFactor)"}],
        "SST": [{"name": "intensity", "label": "Turbulence intensity"},
                {"name": "viscosity_ratio", "label": "Turbulent-to-laminar viscosity ratio"}]}}]},
    "inlet_species": {"components": [{"name": "mass_fraction",
                                      "label": "Species mass fraction"}],
                      "repeat": {"per": "SPECIES_INIT"}},
    "wall_species": {"components": [
        {"name": "bc_type", "label": "Condition type (FLUX or VALUE)"},
        {"name": "value", "label": "Flux or value"}], "repeat": {"per": "SPECIES_INIT"}},
    "wall_function_values": {"components_when": [{"field": "wall_function", "components": {
        "NO_WALL_FUNCTION": [], "STANDARD_WALL_FUNCTION": [], "ADAPTIVE_WALL_FUNCTION": [],
        "SCALABLE_WALL_FUNCTION": [], "EQUILIBRIUM_WALL_MODEL": _WF_VALUES,
        "LOGARITHMIC_WALL_MODEL": _WF_VALUES,
        "NONEQUILIBRIUM_WALL_MODEL": [
            {"name": "rans_model", "label": "RANS turbulence model (SA or SST)"},
            {"name": "exchange_distance", "label": "Exchange distance", "unit": U_LENGTH}]}}]},
}

ALIGNED_KEYS = frozenset(a[0] for a in ALIGNED.values()) | frozenset(MOVING_ALIGNED)
#: the keys this type owns (schema v1 ``owner``), the MOVING lists included
#: (they sit in the Boundary editor of the navigation data)
ALL_KEYS: tuple[str, ...] = tuple(dict.fromkeys(
    [k.key for k in KINDS] + list(ROLES.values()) + list(PAIR_ROLES.values())
    + [a[0] for a in ALIGNED.values()] + [c[0] for c in COMPANIONS.values()]
    + list(MOVING_ALIGNED)))
#: the keys a boundary reads and writes
EDIT_KEYS: tuple[str, ...] = ALL_KEYS


# =================================================================== snapshot
def _num(v: Any, what: str) -> Any:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ObjectError("wrong_type", f"{what}: expected a number, got {v!r}")
    return v


def _vec(v: Any, n: int, what: str) -> tuple:
    t = as_tuple(v, f"{n} numbers for {what}")
    if len(t) != n:
        raise ObjectError("wrong_type", f"{what}: expected {n} numbers, got {len(t)}")
    return tuple(_num(x, what) for x in t)


def _record_markers(rec: Any) -> tuple:
    if isinstance(rec, str):
        return (rec,)
    if isinstance(rec, tuple):
        return tuple(m for m in rec if m is not None)
    if isinstance(rec, MarkerRecord):
        return (rec.marker,) if rec.partner is None else (rec.marker, rec.partner)
    return (rec.marker,)


def _replace_marker(rec: Any, old: str, new: str) -> Any:
    if isinstance(rec, str):
        return new if rec == old else rec
    if isinstance(rec, tuple):
        return tuple(new if m == old else m for m in rec)
    if isinstance(rec, MarkerRecord):
        return MarkerRecord(new if rec.marker == old else rec.marker, rec.values,
                            new if rec.partner == old else rec.partner)
    if isinstance(rec, MarkerKindRecord):
        return MarkerKindRecord(new if rec.marker == old else rec.marker, rec.kind, rec.values)
    if isinstance(rec, WallSpeciesRecord):
        return WallSpeciesRecord(new if rec.marker == old else rec.marker, rec.species)
    return rec


class _Snapshot:
    """The decoded Boundary keys of one scope's own file."""

    def __init__(self, case: Any, scope: str):
        self.case = case
        self.scope = scope
        self.values: dict[str, tuple] = {}
        self.broken: set[str] = set()
        doc = case.document(scope)
        for key in EDIT_KEYS:
            is_set, v = own_value(case, scope, key)
            if not is_set:
                continue
            if isinstance(v, tuple):
                self.values[key] = v
            else:
                self.broken.add(key)
        order: dict[str, None] = {}
        file_keys = [k for k in doc.keys() if k in self.values and k not in ALIGNED_KEYS]
        for key in file_keys:
            for rec in self.values[key]:
                for m in _record_markers(rec):
                    order.setdefault(m, None)
        self.order = list(order)

    # ---------------------------------------------------------- queries
    def get(self, key: str) -> tuple:
        return self.values.get(key, ())

    def kind_records(self, marker: str) -> list[tuple[Kind, int, int]]:
        """(kind, index, side) of every kind record naming the marker."""
        out = []
        for kind in KINDS:
            for i, rec in enumerate(self.get(kind.key)):
                ms = _record_markers(rec)
                if ms and ms[0] == marker:
                    out.append((kind, i, 0))
                elif len(ms) > 1 and ms[1] == marker:
                    out.append((kind, i, 1))
        return out

    def kinds(self, marker: str) -> list[str]:
        return list(dict.fromkeys(k.name for k, _, _ in self.kind_records(marker)))

    def main_record(self, marker: str) -> tuple[Kind, int, int] | None:
        recs = self.kind_records(marker)
        if not recs:
            return None
        first = recs[0][0]
        same = [r for r in recs if r[0] is first]
        owned = [r for r in same if r[2] == 0]
        return (owned or same)[0]

    def roles(self, marker: str) -> tuple[str, ...]:
        out = []
        for role, key in ROLES.items():
            if marker in self.get(key):
                out.append(role)
        for role, key in PAIR_ROLES.items():
            if any(marker in pair for pair in self.get(key)):
                out.append(role)
        return tuple(out)

    def kind(self, marker: str) -> str | None:
        rec = self.main_record(marker)
        if rec is not None:
            return rec[0].name
        roles = self.roles(marker)
        for weak in WEAK_KINDS:
            if weak in roles:
                return weak
        return None

    def pair_partner(self, role: str, marker: str) -> str | None:
        for a, b in self.get(PAIR_ROLES[role]):
            if a == marker:
                return b
            if b == marker:
                return a
        return None

    def companion(self, fieldname: str, marker: str) -> tuple[int, Any] | None:
        key = COMPANIONS[fieldname][0]
        for i, rec in enumerate(self.get(key)):
            if _record_markers(rec)[0] == marker:
                return i, rec
        return None

    def aligned(self, fieldname: str, marker: str) -> Any:
        key, primary = ALIGNED[fieldname]
        if key not in self.values:
            return None
        idx = [i for i, r in enumerate(self.get(primary)) if r.marker == marker]
        types = self.values[key]
        if not idx or idx[0] >= len(types):
            return None
        return types[idx[0]]

    def moving(self, fieldname: str, marker: str) -> Any:
        """The entry of a ``MOVING`` field for a moving marker (``None``
        when the key is not set or holds no entry at the marker's place)."""
        key, width, _ = MOVING[fieldname]
        movers = self.get(ROLES["moving"])
        if key not in self.values or marker not in movers:
            return None
        return _moving_entry(self.values[key], width, movers.index(marker))

    def has_marker(self, marker: str) -> bool:
        return marker in self.order


# ===================================================================== editing
class _Work:
    """Pending key values; ``changes()`` gives the keys to write."""

    def __init__(self, snap: _Snapshot):
        self.snap = snap
        self.cur: dict[str, list] = {k: list(v) for k, v in snap.values.items()}
        self.touched: set[str] = set()

    def get(self, key: str) -> list:
        if key in self.snap.broken:
            raise ObjectError("key_not_decodable", f"{key} does not decode; fix it as text "
                              "before editing boundaries through it", key=key)
        return self.cur.setdefault(key, [])

    def put(self, key: str, items: list) -> None:
        self.get(key)
        self.cur[key] = list(items)
        self.touched.add(key)

    def changes(self) -> dict[str, Any]:
        """Keys whose value changed (an unchanged key keeps its bytes)."""
        out: dict[str, Any] = {}
        for key in EDIT_KEYS:   # a fixed order: primary keys before companions
            if key not in self.touched:
                continue
            items = self.cur.get(key, [])
            if key in self.snap.values and tuple(items) == self.snap.values[key]:
                continue
            if not items:
                if key in self.snap.values:
                    out[key] = None
            else:
                out[key] = tuple(items)
        return out

    def commit(self) -> None:
        commit(self.snap.case, self.snap.scope, self.changes())

    # ------------------------------------------------------------ helpers
    def drop_marker_everywhere(self, marker: str) -> None:
        for key in list(self.snap.values):
            if key in ALIGNED_KEYS:
                continue
            items = self.get(key)
            kept = [r for r in items if marker not in _record_markers(r)]
            if len(kept) != len(items):
                if key in ("MARKER_INLET", "MARKER_OUTLET"):
                    self._drop_aligned(key, [i for i, r in enumerate(items)
                                             if marker in _record_markers(r)])
                if key == ROLES["moving"]:
                    self.moving_drop(items.index(marker))
                self.put(key, kept)

    def drop_kind_records(self, marker: str) -> None:
        for kind in KINDS:
            if kind.key not in self.snap.values and kind.key not in self.cur:
                continue
            items = self.get(kind.key)
            gone = [i for i, r in enumerate(items) if marker in _record_markers(r)]
            if gone:
                if kind.key in ("MARKER_INLET", "MARKER_OUTLET"):
                    self._drop_aligned(kind.key, gone)
                self.put(kind.key, [r for i, r in enumerate(items) if i not in gone])

    def _drop_aligned(self, primary: str, indices: list[int]) -> None:
        for key, prim in ALIGNED.values():
            if prim != primary or key not in self.snap.values:
                continue
            types = self.get(key)
            if len(types) == len(self.get(primary)):  # aligned: keep it aligned
                self.put(key, [t for i, t in enumerate(types) if i not in indices])

    def append_aligned(self, fieldname: str, value: Any, *, required: bool) -> None:
        """A record was appended to the primary key: append the companion."""
        key, primary = ALIGNED[fieldname]
        n_after = len(self.get(primary))
        if key in self.snap.values or self.cur.get(key):
            types = self.get(key)
            if value is None:
                if required:
                    raise ObjectError("companion_required", f"{key} lists one entry per "
                                      f"{primary} marker; give {fieldname}", key=key)
                return
            if len(types) != n_after - 1:
                raise ObjectError("companion_misaligned", f"{key} has {len(types)} entries for "
                                  f"{n_after - 1} {primary} markers; fix it first", key=key)
            self.put(key, types + [value])
            return
        if value is None:
            if required:
                raise ObjectError("companion_required", f"an incompressible solver needs {key} "
                                  f"(one entry per {primary} marker); give {fieldname}", key=key)
            return
        if n_after != 1:
            raise ObjectError("companion_misaligned", f"{key} is not set but {primary} has "
                              f"other markers; set {key} for all of them first", key=key)
        self.put(key, [value])

    # ------------------------------------------- lists aligned with MARKER_MOVING
    def _moving_set_keys(self) -> list[tuple[str, str, int]]:
        """(field, key, width) of every MOVING list that is set (pending)."""
        out = []
        for f, (key, width, _) in MOVING.items():
            if key in self.snap.broken or self.cur.get(key):
                out.append((f, key, width))
        return out

    def moving_append(self, marker: str, values: Mapping[str, Any]) -> None:
        """``marker`` was just appended to MARKER_MOVING: give it its entry in
        every MOVING list. A given value is written; a list that is set gets
        zeros (vectors, MOVE_MOTION_ORIGIN) for a value not given, and
        SURFACE_MOVEMENT must be given when it is set. A list that already
        holds exactly one entry more than the markers before (set ahead of the
        marker) keeps that entry for the new marker."""
        n = len(self.get(ROLES["moving"])) - 1          # moving markers before this one
        for f, (key, width, _) in MOVING.items():
            v = _moving_value(f, values.get(f))
            w = max(width, 1)
            cur = self.get(key) if (key in self.snap.broken or self.cur.get(key)) else []
            if cur:
                if len(cur) == w * (n + 1):              # set ahead of the marker
                    if v is not None and list(_moving_flat(width, v)) != cur[w * n:]:
                        raise ObjectError("companion_misaligned", f"{key} already holds an "
                                          f"entry for {marker}; set {f} after adding it",
                                          key=key)
                    continue
                if len(cur) != w * n:
                    raise ObjectError("companion_misaligned", f"{key} has {len(cur)} values for "
                                      f"{n} MARKER_MOVING markers ({w} each); fix it first",
                                      key=key)
                if v is None:
                    if width == 0:
                        raise ObjectError("companion_required", f"{key} lists one entry per "
                                          f"MARKER_MOVING marker; give {f}", key=key)
                    v = _moving_zero(width)
                self.put(key, cur + list(_moving_flat(width, v)))
            elif v is not None:
                if n and width == 0:
                    raise ObjectError("companion_misaligned", f"{key} is not set but "
                                      "MARKER_MOVING has other markers; set it for all of "
                                      "them first", key=key)
                self.put(key, list(_moving_flat(width, _moving_zero(width))) * n
                         + list(_moving_flat(width, v)))

    def moving_drop(self, index: int) -> None:
        """The marker at ``index`` of MARKER_MOVING goes: drop its entry from
        every MOVING list that is aligned (a misaligned list is left alone;
        the validator reports it)."""
        n = len(self.get(ROLES["moving"]))
        for f, key, width in self._moving_set_keys():
            w = max(width, 1)
            cur = self.get(key)
            if len(cur) == w * n:
                new = cur[:w * index] + cur[w * (index + 1):]
                # only zeros left: the same as not writing it (CConfig.cpp 4711-4772)
                self.put(key, [] if width and all(x == 0 for x in new) else new)

    def moving_permute(self, order: list[int]) -> None:
        """MARKER_MOVING is reordered (``order[i]`` = old index of the new
        i-th marker): reorder every aligned MOVING list the same way."""
        n = len(order)
        for f, key, width in self._moving_set_keys():
            w = max(width, 1)
            cur = self.get(key)
            if len(cur) != w * n:
                raise ObjectError("companion_misaligned", f"{key} has {len(cur)} values for "
                                  f"{n} MARKER_MOVING markers ({w} each); fix it first", key=key)
            self.put(key, [x for i in order for x in cur[w * i:w * (i + 1)]])

    def moving_set(self, marker: str, field: str, value: Any) -> None:
        key, width, _ = MOVING[field]
        movers = self.get(ROLES["moving"])
        if marker not in movers:
            # a value for a marker that does not move yet makes it move (the
            # role 'moving' alone cannot be added while SURFACE_MOVEMENT is set:
            # SU2 needs the new marker's kind of movement)
            if value is None:
                return
            self.put(ROLES["moving"], movers + [marker])
            self.moving_append(marker, {field: value})
            return
        n, i, w = len(movers), movers.index(marker), max(width, 1)
        v = _moving_value(field, value)
        cur = self.get(key) if (key in self.snap.broken or self.cur.get(key)) else []
        if cur and len(cur) != w * n:
            raise ObjectError("companion_misaligned", f"{key} has {len(cur)} values for {n} "
                              f"MARKER_MOVING markers ({w} each); fix it first", key=key)
        if v is None:
            if not cur:
                return
            if width == 0:
                if n > 1:
                    raise ObjectError("companion_required", f"{key} lists one entry per "
                                      "MARKER_MOVING marker; it cannot be emptied for one "
                                      "of them", key=key)
                self.put(key, [])
                return
            new = cur[:w * i] + list(_moving_flat(width, _moving_zero(width))) + cur[w * (i + 1):]
            # all zero: the same as not writing the list (CConfig.cpp 4711-4772)
            self.put(key, [] if all(x == 0 for x in new) else new)
            return
        if not cur:
            if width == 0 and n > 1:
                raise ObjectError("companion_misaligned", f"{key} is not set; set it for all "
                                  f"{n} MARKER_MOVING markers at once", key=key)
            cur = list(_moving_flat(width, _moving_zero(width))) * n
        self.put(key, cur[:w * i] + list(_moving_flat(width, v)) + cur[w * (i + 1):])


def _moving_entry(values: tuple, width: int, index: int) -> Any:
    w = max(width, 1)
    part = values[w * index:w * (index + 1)]
    if len(part) != w:
        return None
    return tuple(part) if width == 3 else part[0]


def _moving_zero(width: int) -> Any:
    return (0.0, 0.0, 0.0) if width == 3 else 0


def _moving_flat(width: int, v: Any) -> tuple:
    return tuple(v) if width == 3 else (v,)


def _moving_value(field: str, v: Any) -> Any:
    """Check the type of a MOVING field value (the codecs check the rest)."""
    if v is None:
        return None
    width = MOVING[field][1]
    if width == 0:
        if not isinstance(v, str):
            raise ObjectError("wrong_type", f"{field}: expected an enum value, got {v!r}")
        return v
    if width == 3:
        return _vec(v, 3, field)
    if isinstance(v, bool) or not isinstance(v, int):
        raise ObjectError("wrong_type", f"{field}: expected 0 or 1, got {v!r}")
    return v


# ===================================================================== records
def _record_values(kind: Kind, rec: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if kind.layout in ("list", "pairs"):
        return out
    values = rec.values
    for f in kind.fields:
        if f.type == "enum":
            out[f.name] = rec.kind
        elif kind.layout == "value1" and not values:
            # ``MARKER_HEATFLUX= wall_buildings``: SU2 v8.6 accepts a marker
            # without its value and value-initialises it, so it means 0.0
            # (option_structure.inl COptionStringValuesList::SetValue 1152-1207,
            # CStringValuesListHelper<T>::resize gives T()). The line is kept as
            # written while nobody edits the key.
            out[f.name] = 0.0
        elif f.width == 1:
            out[f.name] = values[f.start] if f.start < len(values) else None
        else:
            out[f.name] = tuple(values[f.start:f.start + f.width])
    return out


def _build_record(kind: Kind, marker: str, partner: str | None, fv: Mapping[str, Any]) -> Any:
    if kind.layout == "list":
        return marker
    if kind.layout == "pairs":
        # MARKER_CHT_INTERFACE / MARKER_FLUID_INTERFACE are plain string lists in
        # SU2 v8.6 (CConfig.cpp 1645, 1657 addStringListOption; 6345-6355 every
        # listed marker gets the KindBC); the pairing is MARKER_ZONE_INTERFACE's.
        # A zone file may name its own side only (fea_fsi/stat_fsi,
        # sliding_interface): a marker without a partner is kept as (marker, None).
        return (marker, partner or None)
    numbers: list = []
    enum_value = None
    for f in kind.fields:
        if f.name not in fv:
            raise ObjectError("value_required", f"{kind.name} needs the field {f.name!r}")
        v = fv[f.name]
        if f.type == "enum":
            if not isinstance(v, str):
                raise ObjectError("wrong_type", f"{f.name}: expected an enum value, got {v!r}")
            enum_value = v
        elif kind.layout == "value1" and v is None:
            # the value-less form is read and kept, never written for a new
            # record: give the number (SU2 would use 0.0)
            raise ObjectError("value_required", f"{kind.name} needs {f.name!r} (SU2 uses "
                              "0.0 for a marker written without a value; give 0.0 for that)")
        elif f.width == 1:
            numbers.append(_num(v, f.name))
        else:
            numbers.extend(_vec(v, f.width, f.name))
    if kind.layout == "kind_values":
        return MarkerKindRecord(marker, enum_value, tuple(numbers))
    if kind.partner and not partner:
        raise ObjectError("partner_required", f"{kind.name} needs a partner marker")
    return MarkerRecord(marker, tuple(numbers), partner if kind.partner else None)


def _refuse_mixed_value1(kind: Kind, items: list, idx: int | None) -> None:
    """A one-value key with markers written without a value (``MARKER_HEATFLUX=
    wall_buildings``) cannot get a valued record beside them: SU2 stops with
    "Unequal number of values defined for MARKER_HEATFLUX" (dry run). The
    other bare markers must get their value (SU2 used 0.0) first."""
    if kind.layout != "value1":
        return
    bare = [r.marker for i, r in enumerate(items) if not r.values and i != idx]
    if bare:
        raise ObjectError("value_required", f"{kind.key} lists {', '.join(bare)} without a "
                          "value; SU2 needs the same number of values for every marker "
                          "(\"Unequal number of values\"). Give "
                          f"{'it' if len(bare) == 1 else 'them'} a value first (SU2 used 0.0)",
                          key=kind.key)


def _pack_pairs(items: list) -> list:
    """A pairs-layout list as SU2's file reads back: the markers in order,
    taken two by two (an unpartnered marker followed by another one becomes
    its pair; only the last one can stay alone)."""
    flat = [m for rec in items for m in rec if m is not None]
    if len(flat) % 2:
        flat.append(None)
    return [(flat[i], flat[i + 1]) for i in range(0, len(flat), 2)]


def _ordered_roles(roles: Iterable[str]) -> tuple[str, ...]:
    roles = set(roles)
    bad = sorted(r for r in roles if r not in ROLE_ORDER)
    if bad:
        raise ObjectError("unknown_role", f"unknown role(s): {', '.join(bad)}; "
                          f"known: {', '.join(ROLE_ORDER)}")
    return tuple(r for r in ROLE_ORDER if r in roles)


# ======================================================================== view
class BoundaryView(ObjectView):
    type = "Boundary"

    def _snap(self) -> _Snapshot:
        snap = _Snapshot(self.case, self.scope)
        if not snap.has_marker(self.id):
            raise ObjectError("object_gone", f"boundary {self.id!r} no longer exists in "
                              f"{self.scope}")
        return snap

    # ------------------------------------------------------------ read
    def fields(self) -> dict[str, Any]:
        return _fields(self._snap(), self.id)

    def keys(self) -> tuple[str, ...]:
        snap = self._snap()
        return tuple(k for k in snap.values if (k not in ALIGNED_KEYS and any(
            self.id in _record_markers(r) for r in snap.values[k])) or
            (k in ALIGNED_KEYS and _aligned_has(snap, k, self.id)))

    def matches(self, fields: Mapping[str, Any]) -> bool:
        """``kind`` also matches a role of the marker, so that the feature
        model's ``{"object_exists": {"Boundary": {"kind": "zone_interface"}}}``
        holds for a CHT marker that is also a zone interface."""
        mine = self.fields()
        for k, v in fields.items():
            if k == "kind":
                if mine.get("kind") != v and v not in mine.get("roles", ()):
                    return False
            elif k not in mine or mine[k] != v:
                return False
        return True

    def labels(self) -> dict[str, str]:
        """Display label of every field, after ``label_when`` (plan §7)."""
        snap = self._snap()
        values = _fields(snap, self.id)
        kind = KIND_BY_NAME.get(values.get("kind"))
        aligned = {ALIGNED[f][0]: values.get(f) for f in ALIGNED if f in values}
        out = {"marker": "Marker", "kind": "Kind", "roles": "Roles"}
        if kind is not None:
            for f in kind.fields:
                out[f.name] = resolve_label(self.case, self.scope, f.schema(), values, aligned)
            if kind.partner:
                out["partner"] = "Partner marker"
                out["side"] = "Side in the record"
        for name in values:
            if name in COMPANIONS:
                out.setdefault(name, COMPANIONS[name][2])
            elif name in ALIGNED:
                out.setdefault(name, ALIGNED[name][0])
            elif name == "wall_function_values":
                out.setdefault(name, "Wall function values")
            elif name in MOVING:
                out.setdefault(name, MOVING[name][2])
            elif name.endswith("_partner"):
                out.setdefault(name, name[:-8].replace("_", " ").capitalize() + " partner")
        return out

    # ----------------------------------------------------------- write
    def set(self, field: str, value: Any) -> None:  # noqa: C901 - one dispatch
        snap = self._snap()
        m = self.id
        work = _Work(snap)
        if field == "marker":
            self._rename(snap, work, value)
            return
        if field == "kind":
            kind = KIND_BY_NAME.get(value) if value is not None else None
            if value is not None and value not in KIND_BY_NAME and value not in WEAK_KINDS:
                raise ObjectError("unknown_kind", f"unknown boundary kind {value!r}")
            if kind is not None and (kind.fields or kind.partner) and snap.kind(m) != value:
                raise ObjectError("values_required", f"kind {value} needs values; use "
                                  f"change_kind({value!r}, ...)")
            if snap.kind(m) == value:
                rec = snap.main_record(m)
                if rec is not None:
                    work.put(rec[0].key, work.get(rec[0].key))
                work.commit()
                return
            self.change_kind(value)
            return
        if field == "roles":
            self._set_roles(snap, work, value)
            return
        if field == "side":
            raise ObjectError("read_only_field", "side is read-only")
        rec = snap.main_record(m)
        kind = rec[0] if rec else None
        if field == "partner":
            if kind is None or not kind.partner:
                raise ObjectError("unknown_field", f"{self.kind_name(snap)} has no partner")
            _, idx, side = rec
            items = work.get(kind.key)
            r = items[idx]
            if not isinstance(value, str) or not value or value == m:
                raise ObjectError("bad_marker", f"invalid partner {value!r}")
            if kind.layout == "pairs":
                items[idx] = (r[0], value) if side == 0 else (value, r[1])
            elif side == 0:
                items[idx] = MarkerRecord(r.marker, r.values, value)
            else:
                items[idx] = MarkerRecord(value, r.values, r.partner)
            work.put(kind.key, items)
            work.commit()
            return
        if kind is not None and field in {f.name for f in kind.fields}:
            _, idx, side = rec
            items = work.get(kind.key)
            r = items[idx]
            fv = _record_values(kind, r)
            if value is None:
                raise ObjectError("value_required", f"{field} cannot be empty")
            if fv[field] == value and not isinstance(value, bool):
                return     # the value it shows: a no-op (a bare marker keeps its line)
            _refuse_mixed_value1(kind, items, idx)
            fv[field] = value
            marker, partner = _record_markers(r)[0], (r.partner if isinstance(r, MarkerRecord)
                                                      else None)
            items[idx] = _build_record(kind, marker, partner, fv)
            work.put(kind.key, items)
            work.commit()
            return
        if field in ALIGNED:
            self._set_aligned(snap, work, field, value)
            return
        if field in COMPANIONS or field == "wall_function_values":
            self._set_companion(snap, work, field, value)
            return
        if field.endswith("_partner") and field[:-8] in PAIR_ROLES:
            self._set_pair_role(snap, work, field[:-8], value)
            return
        if field in MOVING:
            work.moving_set(m, field, value)
            work.commit()
            return
        raise ObjectError("unknown_field", f"Boundary has no field {field!r}")

    def kind_name(self, snap=None) -> str | None:
        return (snap or self._snap()).kind(self.id)

    def change_kind(self, kind: str | None, **values: Any) -> None:
        """Move the marker to another kind's primary key (``None``: drop the
        kind, keep the roles). ``values`` are the new kind's value fields,
        ``partner`` for a pair kind, and the companion fields it needs
        (``inc_inlet_type`` ...). The old record and its aligned entries go."""
        snap = self._snap()
        m = self.id
        if kind is not None and kind not in KIND_BY_NAME and kind not in WEAK_KINDS:
            raise ObjectError("unknown_kind", f"unknown boundary kind {kind!r}")
        work = _Work(snap)
        work.drop_kind_records(m)
        _add_kind(snap, work, m, kind, dict(values))
        _refuse_dropping_dv_markers(self.case, self.scope, snap, work)
        work.commit()

    # ------------------------------------------------------- internals
    def _rename(self, snap: _Snapshot, work: _Work, new: Any) -> None:
        if not isinstance(new, str) or not new.strip() or new != new.strip():
            raise ObjectError("bad_marker", f"invalid marker name {new!r}")
        if new == self.id:
            return
        if snap.has_marker(new):
            raise ObjectError("marker_exists", f"marker {new!r} is already used in "
                              f"{self.scope}")
        for key, items in snap.values.items():
            if key not in ALIGNED_KEYS and any(self.id in _record_markers(r) for r in items):
                work.put(key, [_replace_marker(r, self.id, new) for r in items])
        # the design keys name deforming surfaces too (SU2: "DV_MARKER contains
        # marker names that do not exist in the lists of BCs")
        from .design import marker_rename_changes
        changes = work.changes()
        changes.update(marker_rename_changes(self.case, self.scope, self.id, new))
        commit(self.case, self.scope, changes)
        self.id = new

    def _set_roles(self, snap: _Snapshot, work: _Work, value: Any) -> None:
        new = set(_ordered_roles(as_tuple(value, "a list of roles")))
        old = set(snap.roles(self.id))
        m = self.id
        for role in ROLE_ORDER:
            if role in PAIR_ROLES:
                if role in new and role not in old:
                    raise ObjectError("pair_role_needs_partner", f"set {role}_partner to add "
                                      f"the {role} role")
                key = PAIR_ROLES[role]
                if role in old and role not in new:
                    work.put(key, [p for p in work.get(key) if m not in p])
                elif role in old:
                    work.put(key, work.get(key))
                continue
            key = ROLES[role]
            if role in new and role not in old:
                work.put(key, work.get(key) + [m])
                if role == "moving":
                    work.moving_append(m, {})
            elif role in old and role not in new:
                if role == "moving":
                    work.moving_drop(work.get(key).index(m))
                work.put(key, [x for x in work.get(key) if x != m])
            elif role in old:
                work.put(key, work.get(key))
        work.commit()

    def _set_pair_role(self, snap: _Snapshot, work: _Work, role: str, partner: Any) -> None:
        key = PAIR_ROLES[role]
        m = self.id
        pairs = work.get(key)
        idx = next((i for i, p in enumerate(pairs) if m in p), None)
        if partner is None:
            if idx is not None:
                del pairs[idx]
                work.put(key, pairs)
                work.commit()
            return
        if not isinstance(partner, str) or not partner or partner == m:
            raise ObjectError("bad_marker", f"invalid partner {partner!r}")
        if idx is None:
            pairs.append((m, partner))
        else:
            a, b = pairs[idx]
            pairs[idx] = (a, partner) if a == m else (partner, b)
        work.put(key, pairs)
        work.commit()

    def _set_aligned(self, snap: _Snapshot, work: _Work, field: str, value: Any) -> None:
        key, primary = ALIGNED[field]
        m = self.id
        idx = [i for i, r in enumerate(snap.get(primary)) if r.marker == m]
        if not idx:
            raise ObjectError("unknown_field", f"{field} needs the marker in {primary}")
        n = len(snap.get(primary))
        if key in snap.values:
            types = work.get(key)
            if value is None:
                if n == 1 and len(types) <= 1:
                    work.put(key, [])
                    work.commit()
                    return
                raise ObjectError("companion_misaligned", f"{key} is aligned with {primary}; "
                                  "an entry cannot be removed on its own", key=key)
            if len(types) != n:
                if n == 1:
                    types = [value]
                else:
                    raise ObjectError("companion_misaligned", f"{key} has {len(types)} "
                                      f"entries for {n} {primary} markers", key=key)
            else:
                types[idx[0]] = value
            work.put(key, types)
        else:
            if value is None:
                return
            if n != 1:
                raise ObjectError("companion_misaligned", f"{key} is not set; set it for all "
                                  f"{n} {primary} markers at once", key=key)
            work.put(key, [value])
        work.commit()

    def _set_companion(self, snap: _Snapshot, work: _Work, field: str, value: Any) -> None:
        m = self.id
        if field == "wall_function_values":
            cur = snap.companion("wall_function", m)
            if cur is None and value is None:
                return
            if cur is None:
                raise ObjectError("unknown_field", "set wall_function first")
            field, value = "wall_function", (cur[1].kind, value)
        elif field == "wall_function" and value is not None and isinstance(value, str):
            cur = snap.companion("wall_function", m)
            value = (value, cur[1].values if cur is not None and cur[1].kind == value else ())
        key, layout, _ = COMPANIONS[field]
        items = work.get(key)
        cur = snap.companion(field, m)
        if value is None:
            if cur is not None:
                del items[cur[0]]
                work.put(key, items)
                work.commit()
            return
        rec = _companion_record(field, layout, m, value, snap)
        if cur is None:
            items.append(rec)
        else:
            items[cur[0]] = rec
        work.put(key, items)
        work.commit()


def _aligned_has(snap: _Snapshot, key: str, marker: str) -> bool:
    for fieldname, (k, primary) in ALIGNED.items():
        if k == key:
            return any(r.marker == marker for r in snap.get(primary))
    if key in MOVING_ALIGNED:
        return marker in snap.get(ROLES["moving"])
    return False


def _companion_record(field: str, layout: str, marker: str, value: Any, snap: _Snapshot) -> Any:
    if layout == "value1":
        return MarkerRecord(marker, (_num(value, field),))
    if layout == "values":
        vals = tuple(_num(v, field) for v in as_tuple(value, f"numbers for {field}"))
        if not vals:
            raise ObjectError("value_required", f"{field} needs at least one value")
        return MarkerRecord(marker, vals)
    if layout == "wall_function":
        kind, vals = value if isinstance(value, tuple) and len(value) == 2 and \
            isinstance(value[0], str) else (value, ())
        if not isinstance(kind, str):
            raise ObjectError("wrong_type", f"wall_function: expected a kind name, got {kind!r}")
        return MarkerKindRecord(marker, kind, tuple(as_tuple(vals, "wall function values")))
    if layout == "wall_species":
        pairs = []
        for p in as_tuple(value, "(kind, value) pairs"):
            p = as_tuple(p, "a (kind, value) pair")
            if len(p) != 2 or not isinstance(p[0], str):
                raise ObjectError("wrong_type", "wall_species: give (FLUX|VALUE, number) pairs")
            pairs.append((p[0], _num(p[1], field)))
        return WallSpeciesRecord(marker, tuple(pairs))
    if layout == "pair_values":
        rec = snap.main_record(marker)
        if rec is None or rec[0].name != "actuator_disk" or rec[2] != 0:
            raise ObjectError("unknown_field", f"{field} belongs to the inlet face of an "
                              "actuator disk")
        partner = snap.get("MARKER_ACTDISK")[rec[1]].partner
        return MarkerRecord(marker, _vec(value, 6, field), partner)
    raise AssertionError(layout)


def _companion_value(field: str, rec: Any) -> Any:
    layout = COMPANIONS[field][1]
    if layout == "value1":
        return rec.values[0] if rec.values else None
    if layout in ("values", "pair_values"):
        return tuple(rec.values)
    if layout == "wall_function":
        return rec.kind
    if layout == "wall_species":
        return tuple(rec.species)
    raise AssertionError(layout)


def _fields(snap: _Snapshot, m: str) -> dict[str, Any]:
    out: dict[str, Any] = {"marker": m, "kind": snap.kind(m), "roles": snap.roles(m)}
    rec = snap.main_record(m)
    kind = rec[0] if rec else None
    shown: tuple[str, ...] = ()
    if kind is not None:
        r = snap.get(kind.key)[rec[1]]
        out.update(_record_values(kind, r))
        if kind.partner:
            ms = _record_markers(r)
            out["partner"] = (ms[1] if len(ms) > 1 else None) if rec[2] == 0 else ms[0]
            out["side"] = rec[2]
        shown = KIND_COMPANIONS.get(kind.name, ())
        if kind.name == "actuator_disk" and rec[2] == 1:
            shown = ()
    for f in ALIGNED:
        v = snap.aligned(f, m)
        if f in shown or v is not None:
            out[f] = v
    for f in COMPANIONS:
        c = snap.companion(f, m)
        if f in shown or c is not None:
            out[f] = _companion_value(f, c[1]) if c is not None else None
            if f == "wall_function":
                out["wall_function_values"] = tuple(c[1].values) if c is not None else None
    for role in PAIR_ROLES:
        if role in out["roles"]:
            out[f"{role}_partner"] = snap.pair_partner(role, m)
    if "moving" in out["roles"]:
        for f in MOVING:
            out[f] = snap.moving(f, m)
    return out


def _add_kind(snap: _Snapshot, work: _Work, m: str, kind: str | None,
              values: dict[str, Any]) -> None:
    """Append the marker to ``kind``'s primary key (and aligned companions)."""
    if kind is None:
        return
    if kind in WEAK_KINDS:
        if kind == "fluid_load":
            key = ROLES["fluid_load"]
            if m not in work.get(key):
                work.put(key, work.get(key) + [m])
        else:
            key = PAIR_ROLES["zone_interface"]
            partner = values.pop("zone_interface_partner", None)
            if not any(m in p for p in work.get(key)):
                if not partner:
                    raise ObjectError("partner_required", "zone_interface needs "
                                      "zone_interface_partner")
                work.put(key, work.get(key) + [(m, partner)])
        return
    spec = KIND_BY_NAME[kind]
    partner = values.pop("partner", None)
    fv = {f.name: values.pop(f.name) for f in spec.fields if f.name in values}
    rec = _build_record(spec, m, partner, fv)
    _refuse_mixed_value1(spec, work.get(spec.key), None)
    items = work.get(spec.key) + [rec]
    work.put(spec.key, _pack_pairs(items) if spec.layout == "pairs" else items)
    for fieldname, (key, primary) in ALIGNED.items():
        if primary == spec.key:
            required = is_incompressible(snap.case, snap.scope)
            work.append_aligned(fieldname, values.pop(fieldname, None), required=required)


# ======================================================================== type
class BoundaryType(ObjectType):
    name = "Boundary"
    keys = ALL_KEYS

    # ------------------------------------------------------------ list
    def list(self, case: Any, scope: str) -> list[ObjectView]:
        snap = _Snapshot(case, scope)
        return [BoundaryView(case, scope, m) for m in snap.order]

    def get(self, case: Any, scope: str, marker: str) -> BoundaryView:
        view = BoundaryView(case, scope, marker)
        view._snap()
        return view

    # ------------------------------------------------------------- add
    def add(self, case: Any, scope: str, **fields: Any) -> ObjectView:
        """``case.add("Boundary", scope, marker=..., kind=..., <values>,
        roles=(...), <companions>, <pair role>_partner=...)``."""
        m = fields.pop("marker", None)
        if not isinstance(m, str) or not m.strip() or m != m.strip() or m.upper() == "NONE":
            raise ObjectError("bad_marker", f"invalid marker name {m!r}")
        kind = fields.pop("kind", None)
        roles = _ordered_roles(as_tuple(fields.pop("roles", ()), "a list of roles"))
        if kind is not None and kind not in KIND_BY_NAME and kind not in WEAK_KINDS:
            raise ObjectError("unknown_kind", f"unknown boundary kind {kind!r}")
        snap = _Snapshot(case, scope)
        # A marker whose only membership is MARKER_ZONE_INTERFACE /
        # MARKER_FLUID_LOAD (a weak kind) may still get a real kind: in SU2 those
        # lists pair markers or flag them, they give no KindBC (CConfig.cpp
        # SetMarkers: MARKER_FLUID_LOAD fills only Marker_CfgFile_TagBound, 6504-6507;
        # MARKER_ZONE_INTERFACE only sets Marker_CfgFile_ZoneInterface, 6546-6551),
        # so a Giles boundary or a pressure load can be an interface as well.
        if snap.has_marker(m) and (snap.main_record(m) is not None
                                   or (kind in WEAK_KINDS and snap.kind(m) == kind)):
            raise ObjectError("marker_exists", f"marker {m!r} already has the kind "
                              f"{snap.kind(m)} in {scope}")
        pair_partners = {r: fields.pop(f"{r}_partner") for r in PAIR_ROLES
                         if f"{r}_partner" in fields}
        moving_values = {f: fields.pop(f) for f in list(fields) if f in MOVING}
        if kind is None and not roles and not pair_partners:
            raise ObjectError("empty_boundary", "give a kind or at least one role")
        already_moving = m in snap.get(ROLES["moving"])
        if moving_values and "moving" not in roles and not already_moving:
            raise ObjectError("unknown_field", f"{', '.join(sorted(moving_values))} need the "
                              "role 'moving'")
        work = _Work(snap)
        if kind == "zone_interface" and "zone_interface" in pair_partners:
            fields["zone_interface_partner"] = pair_partners.pop("zone_interface")
        _add_kind(snap, work, m, kind, fields)
        companions = {f: fields.pop(f) for f in list(fields) if f in COMPANIONS}
        wf_values = fields.pop("wall_function_values", None)
        if fields:
            raise ObjectError("unknown_field", f"Boundary({kind}) has no field(s) "
                              f"{', '.join(sorted(fields))}")
        for role in roles:
            if role in PAIR_ROLES:
                if role not in pair_partners and not (role == kind):
                    raise ObjectError("pair_role_needs_partner", f"give {role}_partner")
                continue
            key = ROLES[role]
            if m not in work.get(key):
                work.put(key, work.get(key) + [m])
                if role == "moving":
                    work.moving_append(m, moving_values)
        if already_moving:
            for f, v in moving_values.items():
                work.moving_set(m, f, v)
        for role, partner in pair_partners.items():
            if not isinstance(partner, str) or not partner or partner == m:
                raise ObjectError("bad_marker", f"invalid {role} partner {partner!r}")
            key = PAIR_ROLES[role]
            work.put(key, work.get(key) + [(m, partner)])
        # companions keyed by marker: built against the pending primary record
        pending = _PendingSnap(snap, work)
        for f, v in companions.items():
            if v is None:
                continue
            if f == "wall_function":
                v = (v, tuple(wf_values or ()))
            key, layout, _ = COMPANIONS[f]
            work.put(key, work.get(key) + [_companion_record(f, layout, m, v, pending)])
        work.commit()
        return BoundaryView(case, scope, m)

    # ----------------------------------------------------------- order
    def reorder(self, case: Any, scope: str, name: str, order: Iterable[str]) -> None:
        """Put the markers of one list in the given order, without removing
        and adding boundaries. ``name`` is a role (``"monitoring"``), a pair
        role (``"zone_interface"``), a kind (``"heatflux_wall"``) or the key
        itself (``"MARKER_MONITORING"``). ``order`` names every marker of the
        list once; for a list of records (kinds, marker pairs) it names the
        first marker of each record. The order of a list is a setting: SU2
        prints the monitoring surfaces in list order, ``REF_ORIGIN_MOMENT_*``
        take one value per ``MARKER_MONITORING`` marker in that order, and
        ``SURFACE_PRESSURE_DROP`` is the first ``MARKER_ANALYZE`` marker minus
        the second. Aligned lists (``INC_INLET_TYPE``, ``INC_OUTLET_TYPE``,
        the ``SURFACE_*`` lists of ``MARKER_MOVING``) follow."""
        key = (ROLES.get(name) or PAIR_ROLES.get(name)
               or (KIND_BY_NAME[name].key if name in KIND_BY_NAME else None)
               or (name if name in set(ROLES.values()) | set(PAIR_ROLES.values())
                   | set(KIND_BY_KEY) else None))
        if key is None:
            raise ObjectError("unknown_list", f"no marker list named {name!r}; give a role, "
                              "a kind or its key")
        order = list(as_tuple(order, "a list of marker names"))
        snap = _Snapshot(case, scope)
        work = _Work(snap)
        items = work.get(key)
        firsts = [_record_markers(r)[0] if _record_markers(r) else None for r in items]
        if sorted(order, key=str) != sorted(firsts, key=str):
            raise ObjectError("order_mismatch", f"{key} lists {', '.join(map(str, firsts))}; "
                              "give each of them once, in the new order", key=key)
        perm: list[int] = []
        left = list(range(len(items)))
        for m in order:
            i = next(j for j in left if firsts[j] == m)
            left.remove(i)
            perm.append(i)
        if perm == list(range(len(items))):
            return
        if key in ("MARKER_INLET", "MARKER_OUTLET"):
            for akey, prim in ALIGNED.values():
                if prim != key or not (work.cur.get(akey) or akey in snap.broken):
                    continue
                types = work.get(akey)
                if len(types) != len(items):
                    raise ObjectError("companion_misaligned", f"{akey} has {len(types)} entries "
                                      f"for {len(items)} {key} markers; fix it first", key=akey)
                work.put(akey, [types[i] for i in perm])
        if key == ROLES["moving"]:
            work.moving_permute(perm)
        work.put(key, [items[i] for i in perm])
        work.commit()

    # ---------------------------------------------------------- remove
    def remove(self, case: Any, obj: ObjectView) -> None:
        snap = obj._snap()
        work = _Work(snap)
        work.drop_marker_everywhere(obj.id)
        _refuse_dropping_dv_markers(case, obj.scope, snap, work)
        work.commit()

    # -------------------------------------------------------- validate
    def validate(self, case: Any, scope: str) -> list[Diagnostic]:
        snap = _Snapshot(case, scope)
        out: list[Diagnostic] = []
        inherited = _inherited_kinds(case, scope)
        for m in snap.order:
            kinds = snap.kinds(m)
            keys = [KIND_BY_NAME[k].key for k in kinds]
            from_master = [k for k in inherited.get(m, ()) if k not in keys and k not in _WEAK_KEYS]
            if len(keys) + len(from_master) > 1:
                what = ", ".join(keys + [f"{k} (from the master)" for k in from_master])
                out.append(Diagnostic("warning", "marker_two_kinds",
                                      f"marker '{m}' has {len(keys) + len(from_master)} kinds "
                                      f"({what}); give it one kind",
                                      key=keys[1] if len(keys) > 1 else (keys or from_master)[0],
                                      scope=scope))
            for kind in KINDS:
                n = sum(1 for r in snap.get(kind.key) if _record_markers(r)[:1] == (m,))
                if n > 1:
                    out.append(Diagnostic("warning", "marker_listed_twice",
                                          f"marker '{m}' is listed {n} times in {kind.key}",
                                          key=kind.key, scope=scope))
            if scope != MASTER:
                no_kind = snap.kind(m) is None and m not in inherited
            else:
                no_kind = snap.kind(m) is None and not _counted_elsewhere(case, scope, m)
            if no_kind:
                roles = snap.roles(m)
                what = ", ".join(roles) if roles else "a companion key"
                out.append(Diagnostic("warning", "role_without_kind",
                                      f"marker '{m}' has {what} but no boundary kind",
                                      key=_first_key(snap, m), scope=scope))
        if not is_incompressible(case, scope):  # incompressible: codecs.rules reports it
            for f, (key, primary) in ALIGNED.items():
                if key in snap.values and primary in snap.values \
                        and len(snap.values[key]) not in (len(snap.values[primary]),):
                    out.append(Diagnostic(
                        "info", "companion_count",
                        f"{key} has {len(snap.values[key])} entries for "
                        f"{len(snap.values[primary])} {primary} markers (ignored by this "
                        "solver)", key=key, scope=scope))
        out.extend(_mesh_diagnostics(case, scope, snap))
        if scope == MASTER:
            out.extend(_interface_diagnostics(case, snap))
        return out


class _PendingSnap:
    """A snapshot view that sees the pending primary records of a ``_Work``."""

    def __init__(self, snap: _Snapshot, work: _Work):
        self.case, self.scope = snap.case, snap.scope
        self._work = work

    def get(self, key: str) -> tuple:
        return tuple(self._work.cur.get(key, ()))

    def main_record(self, marker: str):
        for kind in KINDS:
            for i, rec in enumerate(self.get(kind.key)):
                ms = _record_markers(rec)
                if ms and ms[0] == marker:
                    return (kind, i, 0)
        return None


def _refuse_dropping_dv_markers(case: Any, scope: str, snap: _Snapshot, work: _Work) -> None:
    """Removing a boundary (and a pair partner whose only kind was the shared
    record) must not leave ``DV_MARKER`` / ``DEFINITION_DV`` naming a marker
    that no longer has a boundary: refuse, naming the references, unless the
    marker keeps a kind in this scope's pending keys or in another scope."""
    from .design import marker_references
    keys = [k.key for k in KINDS] + [ROLES["fluid_load"], PAIR_ROLES["zone_interface"]]

    def with_kind(values: Mapping[str, Any]) -> set[str]:   # kind or weak kind
        return {m for key in keys for rec in values.get(key, ()) for m in _record_markers(rec)}

    for m in sorted(with_kind(snap.values) - with_kind(work.cur)):
        refs = marker_references(case, scope, m)
        if refs and not _counted_elsewhere(case, scope, m):
            raise ObjectError("marker_in_design", f"marker '{m}' is named in "
                              f"{' and '.join(refs)}; remove it there first (SU2 stops: "
                              "\"DV_MARKER contains marker names that do not exist in the lists "
                              "of BCs\")", key=refs[0])


_WEAK_KEYS = ("MARKER_ZONE_INTERFACE", "MARKER_FLUID_LOAD")


def _inherited_kinds(case: Any, scope: str) -> dict[str, list[str]]:
    """Zone scope: marker -> the kind keys (and weak-kind keys) it gets from
    the master. SU2 (``CConfig::SetDefaultFromConfig``) gives a zone every
    option the master sets and the zone file does not (all but
    ``SCREEN_OUTPUT``/``HISTORY_OUTPUT``), key by key: a zone that sets
    ``MARKER_HEATFLUX`` replaces the master's list, while the master's
    ``MARKER_CHT_INTERFACE`` still applies there."""
    if scope == MASTER:
        return {}
    out: dict[str, list[str]] = {}
    doc = case.document(scope)
    for key in [k.key for k in KINDS] + [PAIR_ROLES["zone_interface"], ROLES["fluid_load"]]:
        if doc.has(key):
            continue
        try:
            v = case.get(key, scope)
        except Exception:  # noqa: BLE001 - a key unknown to an old table
            continue
        if not v.is_set or v.inherited_from is None or not isinstance(v.value, tuple):
            continue
        for rec in v.value:
            for m in _record_markers(rec):
                if key not in out.setdefault(m, []):
                    out[m].append(key)
    # a weak kind is a kind only when the marker has no real one
    weak = (PAIR_ROLES["zone_interface"], ROLES["fluid_load"])
    for m, keys in out.items():
        real = [k for k in keys if k not in weak]
        out[m] = real or keys[:1]
    return out


def _first_key(snap: _Snapshot, m: str) -> str | None:
    for key in snap.values:
        if key not in ALIGNED_KEYS and any(m in _record_markers(r) for r in snap.values[key]):
            return key
    return None


def _counted_elsewhere(case: Any, scope: str, marker: str) -> bool:
    """A role-only marker in the master of a multizone case may have its
    kind in a zone; in a zone, in the master's keys. True when found."""
    others = [s for s in case.scopes() if s != scope]
    for s in others:
        snap = _Snapshot(case, s)
        if snap.has_marker(marker) and snap.kind(marker) is not None:
            return True
    return False


# ======================================================================== mesh
def _effective_kind_markers(case: Any, scope: str) -> set[str]:
    """Markers SU2 counts as config-file boundary markers in a scope: every
    kind key and the weak kinds, own or inherited from the master."""
    out: set[str] = set()
    keys = [k.key for k in KINDS] + [PAIR_ROLES["zone_interface"], ROLES["fluid_load"]]
    for key in keys:
        try:
            v = case.get(key, scope).value
        except Exception:  # noqa: BLE001
            continue
        if isinstance(v, tuple):
            for rec in v:
                out.update(_record_markers(rec))
    return out


def _mesh_diagnostics(case: Any, scope: str, snap: _Snapshot) -> list[Diagnostic]:
    fn = getattr(case, "mesh_markers", None)
    if fn is None:
        return []
    try:
        tags = fn(scope)
    except Exception:  # noqa: BLE001 - mesh problems are the mesh reader's business
        return []
    if tags is None:
        return []
    out: list[Diagnostic] = []
    tagset = set(tags)
    internal = set(snap.get("MARKER_INTERNAL"))
    if scope == MASTER and case.zone_scopes():
        used: set[str] = set()
        for s in case.scopes():
            used |= _effective_kind_markers(case, s)
        report_unused = False   # the zones report their own markers
    else:
        used = _effective_kind_markers(case, scope)
        report_unused = True
    if report_unused:
        for tag in tags:
            if tag not in used:
                out.append(Diagnostic("warning", "mesh_marker_unused",
                                      f"mesh marker '{tag}' has no boundary kind in the "
                                      "config", scope=scope))
    for m in snap.order:
        if m in tagset or m in internal or m.upper() == "NONE":
            continue
        out.append(Diagnostic("warning", "marker_not_in_mesh",
                              f"marker '{m}' is not in the mesh {case.mesh_filename(scope)}",
                              key=_first_key(snap, m), scope=scope))
    return out


#: master keys that join markers of different zones
INTERFACE_KEYS = ("MARKER_ZONE_INTERFACE", "MARKER_CHT_INTERFACE", "MARKER_FLUID_INTERFACE")


def _interface_diagnostics(case: Any, snap: _Snapshot) -> list[Diagnostic]:
    """Master of a package: ``interface_marker_without_zone`` (warning) for a
    marker of :data:`INTERFACE_KEYS` that belongs to no zone, e.g. left behind
    by ``Case.remove_zone`` (the master is never edited for it). SU2 v8.6.0
    accepts such a marker, in the dry run and in a real run on real meshes
    (evidence: ``cross_key_rules_v8_6.md``), so this is a warning.

    When every zone's mesh is readable (``case.mesh_markers``) the marker is
    looked up in the union of the zones' mesh markers. Otherwise the fallback
    is: the marker has no boundary kind in any scope. Interface keys that are
    kinds (MARKER_CHT_INTERFACE, MARKER_FLUID_INTERFACE) give their markers a
    kind, so the fallback only finds pure MARKER_ZONE_INTERFACE markers."""
    zones = case.zone_scopes() if hasattr(case, "zone_scopes") else []
    if not zones:
        return []
    markers: dict[str, str] = {}
    for key in INTERFACE_KEYS:
        for rec in snap.get(key):
            for m in _record_markers(rec):
                if m and m.upper() != "NONE":
                    markers.setdefault(m, key)
    if not markers:
        return []
    tags: set[str] | None = None
    try:
        per_zone = [None if case.zone_missing(z) else case.mesh_markers(z) for z in zones]
    except Exception:  # noqa: BLE001 - mesh problems are the mesh reader's business
        per_zone = [None]
    if all(t is not None for t in per_zone):
        tags = set().union(*per_zone)
    else:
        snaps = [snap] + [_Snapshot(case, z) for z in zones]
    out: list[Diagnostic] = []
    for m, key in markers.items():
        if tags is not None:
            if m in tags:
                continue
            why = "is in no zone's mesh"
        else:
            if any(s.main_record(m) is not None for s in snaps):
                continue
            why = "has no boundary kind in the master or any zone"
        out.append(Diagnostic("warning", "interface_marker_without_zone",
                              f"interface marker '{m}' ({key}) {why}; was its zone removed? "
                              "SU2 accepts it, but the interface joins nothing there",
                              key=key, scope=MASTER))
    return out


# ====================================================================== schema
def owners() -> dict[str, dict]:
    """Schema v1 ``owner`` of every key this type writes."""
    out: dict[str, dict] = {}
    for k in KINDS:
        out[k.key] = {"object": "Boundary", "kind": k.name}
    for role, key in ROLES.items():
        out[key] = {"object": "Boundary", "role": role}
    for role, key in PAIR_ROLES.items():
        out[key] = {"object": "Boundary", "role": role}
    for f, (key, primary) in ALIGNED.items():
        out[key] = {"object": "Boundary", "kind": KIND_BY_KEY[primary].name, "field": f,
                    "aligned_with": primary}
    for f, (key, _, _) in COMPANIONS.items():
        kinds = [k for k, fs in KIND_COMPANIONS.items() if f in fs]
        d = {"object": "Boundary", "field": f}
        if len(kinds) == 1:
            d["kind"] = kinds[0]
        elif kinds:
            d["kinds"] = kinds
        out[key] = d
    for f, (key, _, _) in MOVING.items():
        out[key] = {"object": "Boundary", "role": "moving", "field": f,
                    "aligned_with": ROLES["moving"]}
    return out


#: Labels of the two markers of a pair key (labels only). MARKER_ACTDISK and
#: the BEM keys: ( inlet face, outlet face, ... ) (config_template.cfg 1269-1283);
#: MARKER_TURBOMACHINERY: ( inflow, outflow ) of each blade row (template).
PAIR_LABELS: dict[str, tuple[str, str]] = {
    "MARKER_ACTDISK": ("Inlet face marker", "Outlet face marker"),
    "MARKER_ACTDISK_BEM_CG": ("Inlet face marker", "Outlet face marker"),
    "MARKER_ACTDISK_BEM_AXIS": ("Inlet face marker", "Outlet face marker"),
    "MARKER_TURBOMACHINERY": ("Inflow marker", "Outflow marker"),
}


def _pair_labels(key: str, fs: list[dict]) -> list[dict]:
    if key in PAIR_LABELS and len(fs) >= 2:
        fs[0]["label"], fs[1]["label"] = PAIR_LABELS[key]
    return fs


#: Field labels that equal the navigation item labels (labels only), where the
#: generated label would spell out the key name.
FIELD_LABELS: dict[tuple[str, str], str] = {
    ("INC_INLET_TYPE", "inc_inlet_type"): "Incompressible inlet type",
    ("INC_OUTLET_TYPE", "inc_outlet_type"): "Incompressible outlet type",
    ("SURFACE_MOVEMENT", "surface_movement"): "Surface motion type",
}


def key_fields(table: Any = None) -> dict[str, list[dict]]:
    """Schema v1 ``fields`` of the structured keys of this type (one record)."""
    out = _key_fields(table)
    for key, fs in out.items():
        _pair_labels(key, fs)
        for f in fs:
            f["label"] = FIELD_LABELS.get((key, f["name"]), f["label"])
    return out


def _key_fields(table: Any = None) -> dict[str, list[dict]]:
    mref = {"name": "marker", "type": "marker_ref", "label": "Marker"}
    out: dict[str, list[dict]] = {}
    for k in KINDS:
        fs = [dict(mref)]
        if k.partner:
            fs.append({"name": "partner", "type": "marker_ref", "label": "Partner marker"})
        for f in k.fields:
            extra = None
            if f.type == "enum" and table is not None and table.has(k.key):
                extra = {"allowed_values": list(table.get(k.key).enum_values or ())}
            fs.append(f.schema(extra))
        out[k.key] = fs
    for role, key in ROLES.items():
        out[key] = [dict(mref)]
    for role, key in PAIR_ROLES.items():
        if role == "create_copy":
            out[key] = [{"name": "marker", "type": "marker_ref", "label": "Original marker"},
                        {"name": f"{role}_partner", "type": "marker_ref",
                         "label": "Name of the copy"}]
            continue
        out[key] = [dict(mref), {"name": f"{role}_partner", "type": "marker_ref",
                                 "label": "Partner marker"}]
    for f, (key, primary) in ALIGNED.items():
        d = {"name": f, "type": "enum", "label": key.replace("_", " ").capitalize(),
             "aligned_with": primary}
        if table is not None and table.has(key):
            d["allowed_values"] = list(table.get(key).enum_values or ())
        out[key] = [d]
    for f, (key, layout, label) in COMPANIONS.items():
        fs = [dict(mref)]
        if layout == "value1":
            fs.append({"name": f, "type": "float", "label": label})
        elif layout == "values":
            fs.append({"name": f, "type": "float_list", "label": label})
        elif layout == "pair_values":
            fs[0:1] = [dict(mref), {"name": "partner", "type": "marker_ref",
                                    "label": "Outlet face marker"}]
            fs.append({"name": f, "type": "float_list", "label": label, "count": 6})
        elif layout == "wall_function":
            d = {"name": f, "type": "enum", "label": label}
            if table is not None and table.has(key):
                d["allowed_values"] = list(table.get(key).enum_values or ())
            fs.append(d)
            fs.append({"name": "wall_function_values", "type": "float_list",
                       "label": "Wall function values"})
        elif layout == "wall_species":
            fs.append({"name": f, "type": "record_list", "label": label})
        for d in fs:
            d.update(COMPANION_FIELD_DATA.get(d["name"], {}))
        out[key] = fs
    for f, (key, width, label) in MOVING.items():
        d = {"name": f, "type": {0: "enum", 1: "int", 3: "vec3"}[width],
             "label": label.replace(" (x, y, z)", ""), "aligned_with": ROLES["moving"],
             "help": MOVING_HELP}
        if width == 0 and table is not None and table.has(key):
            d["allowed_values"] = list(table.get(key).enum_values or ())
        if width == 3:
            d["components"] = [{"name": a, "label": b, "unit": MOVING_UNITS.get(f)}
                               for a, b in _XYZ]
        out[key] = [d]
    return out


BOUNDARY = BoundaryType()
BOUNDARY.owners = owners
BOUNDARY.key_fields = key_fields

TYPES: dict[str, ObjectType] = {"Boundary": BOUNDARY}

__all__ = ["TYPES", "BOUNDARY", "BoundaryType", "BoundaryView", "KINDS", "KIND_BY_NAME",
           "KIND_BY_KEY", "ROLES", "PAIR_ROLES", "ROLE_ORDER", "WEAK_KINDS", "ALIGNED",
           "COMPANIONS", "KIND_COMPANIONS", "MOVING", "MOVING_HELP", "ALL_KEYS", "EDIT_KEYS", "Field", "Kind",
           "owners", "key_fields"]
