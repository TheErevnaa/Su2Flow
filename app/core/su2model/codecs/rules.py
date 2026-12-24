"""Cross-key rules (plan §4.4): facts that tie two or more keys together.

Each rule is one small function with a stable ``code``. Its severity is
what SU2 v8.6.0 does with the case, measured by dry run (``SU2_CFD -d``)
or, for the Python-only keys, by loading the file with ``SU2.io.Config``:

* SU2 rejects the file, crashes, or its Python reader raises -> ``error``;
* SU2 accepts the file but silently ignores or changes a value ->
  ``warning``.

The evidence for each rule is in
``docs/config_generator_audit/evidence/cross_key_rules_v8_6.md`` and the
script beside it (``cross_key_rules_v8_6.py``).

``check_cross_keys(get_typed, table)`` runs every rule. ``get_typed(key)``
returns the typed value of a key (as its codec decodes it), ``None`` when
the key is not set, or an :class:`Undecoded` (the key's tokens) when the
value does not decode. Count rules use the token count of an
:class:`Undecoded` value; every other rule skips it. ``typed_getter(doc,
table)`` builds such a getter for a ``CfgDocument``.

Rules never assume a default value they cannot see: where SU2 fills in a
default, the rule uses the default SU2 uses (read from ``CConfig.cpp``).

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any, Callable

from ..diagnostics import Diagnostic
from . import codec_for
from ._dv import DV_PARAM_COUNT, DV_TAG_KINDS, dv_value_count
from .base import CodecError
from ..tokenizer import TokenizeError, tokenize_value


class Undecoded(tuple):
    """The tokens of a value that its codec could not decode."""


Getter = Callable[[str], Any]

INC_SOLVERS = ("INC_EULER", "INC_NAVIER_STOKES", "INC_RANS")
# Solvers for which CConfig resets KIND_TURB_MODEL to NONE.
NO_TURB_SOLVERS = ("EULER", "INC_EULER", "NEMO_EULER", "FEM_EULER")
INC_INLET_TYPES = ("VELOCITY_INLET", "PRESSURE_INLET")
INC_OUTLET_TYPES = ("PRESSURE_OUTLET", "MASS_FLOW_OUTLET")
MATERIAL_LISTS = ("ELASTICITY_MODULUS", "POISSON_RATIO", "MATERIAL_DENSITY",
                  "MATERIAL_THERMAL_EXPANSION_COEFF")
# CConfig default of CFL_ADAPT_PARAM (factor down, factor up, min, max, ...).
CFL_ADAPT_DEFAULT = (0.1, 1.2, 10.0, 100.0, 0.001, 0.0)


# ------------------------------------------------------------- helpers
def _diag(severity: str, code: str, message: str, key: str) -> Diagnostic:
    return Diagnostic(severity, code, message, key=key, scope="cross_key")


def _typed(v: Any) -> bool:
    """A decoded value (set and not :class:`Undecoded`)."""
    return v is not None and not isinstance(v, Undecoded)


def _count(v: Any) -> int | None:
    """Entries of a list value; ``None`` when unset."""
    if v is None:
        return None
    return len(v)


def _len_or(v: Any, unset: int) -> int:
    """List length as SU2 counts it, with ``unset`` for a key not set (or
    set to ``NONE``, which SU2 also reads as an empty list)."""
    n = _count(v)
    return unset if not n else n


def _scalar(get: Getter, key: str, default: Any = None) -> Any:
    v = get(key)
    return default if v is None or isinstance(v, Undecoded) else v


def _turb_model(get: Getter) -> str:
    if _scalar(get, "SOLVER", "NONE") in NO_TURB_SOLVERS:
        return "NONE"
    return _scalar(get, "KIND_TURB_MODEL", "NONE")


# --------------------------------------------------- design variables
def rule_dv_param(get: Getter, table: Any) -> list[Diagnostic]:
    """DV_PARAM against DV_KIND (``COptionDVParam``).

    * DV_PARAM without DV_KIND: rejected ("Design_Variable array has not
      been allocated") -> error ``dv_kind_missing``.
    * More groups than kinds: rejected ("undefined design variable type")
      -> error ``dv_param_group_count``; fewer groups: accepted, the later
      kinds get no parameters -> warning ``dv_param_group_count``.
    * A group shorter than its kind needs: rejected, or a crash when it is
      the last group -> error ``dv_param_size``. A longer group: rejected
      unless it is the last one, whose extra values are ignored -> error /
      warning ``dv_param_size``. Not reported: the one entry SU2's own
      tutorials give a kind without parameters (``FFD_SETTING`` with its
      box tag, which the Python scripts read).
    * A non-number where a number is expected (any entry but the FFD tag):
      SU2's C++ reader reads garbage, its Python reader raises -> error
      ``dv_param_value``.
    """
    kinds, params = get("DV_KIND"), get("DV_PARAM")
    if not _typed(params) or not params:
        return []
    if kinds is None or (_typed(kinds) and not kinds):
        return [_diag("error", "dv_kind_missing", "DV_PARAM is set but DV_KIND is not; SU2 "
                      "stops (\"Design_Variable array has not been allocated\")", "DV_PARAM")]
    if not _typed(kinds):
        return []
    out: list[Diagnostic] = []
    nk, ng = len(kinds), len(params)
    if ng > nk:
        out.append(_diag("error", "dv_param_group_count", f"DV_PARAM has {ng} groups but DV_KIND "
                         f"lists {nk} kinds; SU2 stops (\"undefined design variable type\")",
                         "DV_PARAM"))
        return out
    if ng < nk:
        out.append(_diag("warning", "dv_param_group_count", f"DV_PARAM has {ng} groups but "
                         f"DV_KIND lists {nk} kinds; SU2 uses only the first {ng} design "
                         "variables", "DV_PARAM"))
    for i, (kind, group) in enumerate(zip(kinds, params)):
        need = DV_PARAM_COUNT.get(kind)
        if need is None:
            continue
        last = i == ng - 1
        if len(group) < need:
            out.append(_diag("error", "dv_param_size", f"DV_PARAM group {i + 1} ({kind}) has "
                             f"{len(group)} entries, {need} needed; SU2 "
                             + ("crashes" if last else "stops"), "DV_PARAM"))
        elif len(group) > need:
            if last and need == 0:
                pass  # FFD_SETTING ( BOX ), SCALE_GRID ( 1.0 ): SU2's own style; the Python
                #       scripts read the tag, the solver ignores it
            elif last:
                out.append(_diag("warning", "dv_param_size", f"DV_PARAM group {i + 1} ({kind}) "
                                 f"has {len(group)} entries, {need} needed; SU2 ignores the "
                                 "extra values", "DV_PARAM"))
            elif need == 0:
                # SCALE_GRID, NO_DEFORMATION, ...: SU2 reads no entry for it, so
                # it can only be the last variable of a list (an empty group cannot
                # be written: "may not have beginning semicolon")
                out.append(_diag("error", "dv_param_size", f"DV_PARAM group {i + 1} ({kind}): "
                                 f"{kind} takes no parameters, so it must be the last design "
                                 "variable of the list; SU2 stops (\"wrong number of "
                                 "parameters\")", "DV_PARAM"))
            else:
                out.append(_diag("error", "dv_param_size", f"DV_PARAM group {i + 1} ({kind}) has "
                                 f"{len(group)} entries, {need} needed; SU2 stops (\"wrong "
                                 "number of parameters\")", "DV_PARAM"))
        first = 1 if kind in DV_TAG_KINDS else 0
        bad = [p for p in group[first:need] if isinstance(p, str)]
        if bad:
            out.append(_diag("error", "dv_param_value", f"DV_PARAM group {i + 1} ({kind}): "
                             f"{bad[0]!r} is not a number", "DV_PARAM"))
    return out


def rule_dv_value_count(get: Getter, table: Any) -> list[Diagnostic]:
    """DV_VALUE count against DV_KIND/DV_PARAM (``COptionDVValue``): too few
    entries are rejected ("DV_VALUE does not contain enough entries") ->
    error; extra entries are ignored -> warning. ``NONE`` or no DV_VALUE is
    accepted."""
    kinds, params, values = get("DV_KIND"), get("DV_PARAM"), get("DV_VALUE")
    if not values or not _typed(kinds) or not _typed(params) or not kinds or not params:
        return []
    if len(params) > len(kinds):
        return []  # already fatal (dv_param_group_count)
    need = sum(dv_value_count(k, p) for k, p in zip(kinds, params))
    have = len(values)
    if have < need:
        return [_diag("error", "dv_value_count", f"DV_VALUE has {have} entries, {need} needed "
                      "by DV_KIND/DV_PARAM; SU2 stops (\"DV_VALUE does not contain enough "
                      "entries\")", "DV_VALUE")]
    if have > need:
        return [_diag("warning", "dv_value_count", f"DV_VALUE has {have} entries, {need} needed; "
                      "SU2 ignores the extra values", "DV_VALUE")]
    return []


def rule_dv_later_tools(get: Getter, table: Any) -> list[Diagnostic]:
    """Design-variable keys SU2_CFD does not need but a later tool does
    (P9 GB2, evidence ``gb2_def.py`` / ``gb2_def2.py``: SU2_DEF and
    ``SU2_CFD -d`` on a real 8x8 mesh). Warnings only, since SU2_CFD
    accepts the file:

    * DEFINITION_DV without DV_MARKER: SU2_DEF and SU2_CFD accept it, but
      SU2's Python shape optimizer reads ``konfig["DV_MARKER"]`` after each
      deformation (SU2/run/deform.py:108) and stops with "Config parameter
      not found: DV_MARKER" (SU2/io/config.py:168). Reported by the
      DesignVariable object (``dv_marker_missing``), not here.
    * ``dv_value_missing``: DV_KIND and DV_PARAM with a kind that takes
      parameters, without DV_VALUE. SU2_CFD accepts it; SU2_DEF crashes
      (HICKS_HENNE: access violation after "Design variables definition").
      FFD_SETTING / SCALE_GRID without DV_VALUE run."""
    out: list[Diagnostic] = []
    kinds, params, values = get("DV_KIND"), get("DV_PARAM"), get("DV_VALUE")
    if values is None and _typed(kinds) and _typed(params) and kinds and params:
        takes = [k for k in kinds[:len(params)] if DV_PARAM_COUNT.get(k, 0) > 0]
        if takes:
            out.append(_diag("warning", "dv_value_missing", f"DV_PARAM is set for {takes[0]} but "
                             "DV_VALUE is not: SU2_CFD runs, but SU2_DEF crashes on this file",
                             "DV_VALUE"))
    return out


# ------------------------------------------------------------- FFD box
def rule_ffd_degree(get: Getter, table: Any) -> list[Diagnostic]:
    """FFD_DEGREE against FFD_DEFINITION. One without the other makes SU2
    crash -> error ``ffd_degree_missing``. A different number of groups and
    boxes crashes or silently truncates, depending on the key order (both
    keys set the same box count) -> error ``ffd_degree_count``."""
    boxes, degrees = get("FFD_DEFINITION"), get("FFD_DEGREE")
    nb, nd = _count(boxes) or 0, _count(degrees) or 0
    if nb and not nd:
        return [_diag("error", "ffd_degree_missing", f"FFD_DEFINITION has {nb} box(es) but "
                      "FFD_DEGREE is not set; SU2 crashes", "FFD_DEGREE")]
    if nd and not nb:
        return [_diag("error", "ffd_degree_missing", "FFD_DEGREE is set but FFD_DEFINITION is "
                      "not; SU2 crashes", "FFD_DEGREE")]
    if nb and nd and nb != nd:
        return [_diag("error", "ffd_degree_count", f"FFD_DEGREE has {nd} group(s) but "
                      f"FFD_DEFINITION has {nb} box(es); SU2 crashes or drops boxes",
                      "FFD_DEGREE")]
    return []


# ------------------------------------------------------- material lists
def rule_material_list_count(get: Getter, table: Any) -> list[Diagnostic]:
    """ELASTICITY_MODULUS, POISSON_RATIO, MATERIAL_DENSITY and
    MATERIAL_THERMAL_EXPANSION_COEFF must have equal lengths (an unset
    list counts 1). SU2 rejects a mismatch for every solver -> error."""
    lens = {k: _len_or(get(k), 1) for k in MATERIAL_LISTS}
    if len(set(lens.values())) > 1:
        detail = ", ".join(f"{k} {n}" for k, n in lens.items())
        return [_diag("error", "material_list_count", "the material lists must have the same "
                      f"length (an unset list counts 1): {detail}", "ELASTICITY_MODULUS")]
    return []


# ----------------------------------------------------------- objectives
def rule_objective_counts(get: Getter, table: Any) -> list[Diagnostic]:
    """OBJECTIVE_FUNCTION against OBJECTIVE_WEIGHT and MARKER_MONITORING
    (``CConfig::SetPostprocessing``).

    * More than one objective and MARKER_MONITORING neither of length 1
      nor of the objective count: rejected -> error
      ``objective_marker_count``.
    * 1 < weights < objectives: rejected -> error ``objective_weight_count``.
    * One weight for several objectives: accepted, but SU2 replaces it
      with 1.0 for every objective -> warning ``objective_weight_count``.
    * More weights than objectives: accepted, the extra ones are ignored
      -> warning ``objective_weight_count``.
    """
    objs, weights, mons = get("OBJECTIVE_FUNCTION"), get("OBJECTIVE_WEIGHT"), get("MARKER_MONITORING")
    out: list[Diagnostic] = []
    n_obj = _count(objs) or 0
    n_mon = _count(mons) or 0
    if n_obj > 1 and n_mon and n_mon not in (1, n_obj):
        out.append(_diag("error", "objective_marker_count", f"OBJECTIVE_FUNCTION lists {n_obj} "
                         f"objectives but MARKER_MONITORING has {n_mon} markers; it must have 1 "
                         f"or {n_obj}", "MARKER_MONITORING"))
    n_w = _count(weights) or 0
    if not n_w:
        return out
    if n_obj <= 1:
        # One objective (or SU2's default, DRAG). With several monitored
        # markers SU2 repeats the objective per marker with the first weight.
        if n_w > 1:
            out.append(_diag("warning", "objective_weight_count", f"OBJECTIVE_WEIGHT has {n_w} "
                             "weights for one objective; SU2 uses only the first",
                             "OBJECTIVE_WEIGHT"))
    elif 1 < n_w < n_obj:
        out.append(_diag("error", "objective_weight_count", f"OBJECTIVE_WEIGHT has {n_w} "
                         f"weights for {n_obj} objectives; SU2 stops (give {n_obj} weights or 1)",
                         "OBJECTIVE_WEIGHT"))
    elif n_w == 1:
        out.append(_diag("warning", "objective_weight_count", "OBJECTIVE_WEIGHT has 1 weight for "
                         f"{n_obj} objectives; SU2 replaces it with 1.0 for every objective",
                         "OBJECTIVE_WEIGHT"))
    elif n_w > n_obj:
        out.append(_diag("warning", "objective_weight_count", f"OBJECTIVE_WEIGHT has {n_w} "
                         f"weights for {n_obj} objectives; SU2 ignores the extra weights",
                         "OBJECTIVE_WEIGHT"))
    return out


def rule_ref_origin_moment(get: Getter, table: Any) -> list[Diagnostic]:
    """REF_ORIGIN_MOMENT_X/Y/Z: the three lengths must be equal (unset = 0),
    and a length other than 0 or 1 must equal the MARKER_MONITORING count.
    SU2 rejects both -> error ``ref_origin_moment_count``."""
    lens = [_count(get(f"REF_ORIGIN_MOMENT_{c}")) or 0 for c in "XYZ"]
    if len(set(lens)) > 1:
        return [_diag("error", "ref_origin_moment_count", "REF_ORIGIN_MOMENT_X, _Y and _Z must "
                      f"have the same length, got {lens[0]}, {lens[1]}, {lens[2]}",
                      "REF_ORIGIN_MOMENT_X")]
    n_mon = _count(get("MARKER_MONITORING")) or 0
    if lens[0] > 1 and lens[0] != n_mon:
        return [_diag("error", "ref_origin_moment_count", f"REF_ORIGIN_MOMENT_X/Y/Z have "
                      f"{lens[0]} values but MARKER_MONITORING has {n_mon} markers; give 1 or "
                      f"{n_mon}", "REF_ORIGIN_MOMENT_X")]
    return []


# ------------------------------------------------- incompressible BCs
def rule_inc_bc_types(get: Getter, table: Any) -> list[Diagnostic]:
    """INC_INLET_TYPE / INC_OUTLET_TYPE for an incompressible solver with
    inlets / outlets: one entry per MARKER_INLET / MARKER_OUTLET marker
    (an unset list counts 0), and only VELOCITY_INLET/PRESSURE_INLET
    (outlets: PRESSURE_OUTLET/MASS_FLOW_OUTLET). SU2 rejects both -> error
    ``inc_inlet_type_count``, ``inc_inlet_type_value``,
    ``inc_outlet_type_count``, ``inc_outlet_type_value``. Compressible
    solvers ignore these keys."""
    if _scalar(get, "SOLVER", "NONE") not in INC_SOLVERS:
        return []
    out: list[Diagnostic] = []
    for side, marker_key, type_key, allowed in (
            ("inlet", "MARKER_INLET", "INC_INLET_TYPE", INC_INLET_TYPES),
            ("outlet", "MARKER_OUTLET", "INC_OUTLET_TYPE", INC_OUTLET_TYPES)):
        n_mark = _count(get(marker_key)) or 0
        if not n_mark:
            continue
        types = get(type_key)
        n_type = _count(types) or 0
        if n_type != n_mark:
            out.append(_diag("error", f"inc_{side}_type_count", f"{type_key} has {n_type} "
                             f"entries but {marker_key} has {n_mark} markers; list one type per "
                             "marker", type_key))
        if _typed(types):
            bad = [t for t in types if t not in allowed]
            if bad:
                out.append(_diag("error", f"inc_{side}_type_value", f"{type_key}: {bad[0]} is not "
                                 f"available for an incompressible solver; use "
                                 f"{' or '.join(allowed)}", type_key))
    return out


# -------------------------------------------------------- CFL adaption
def rule_cfl_adapt_param(get: Getter, table: Any) -> list[Diagnostic]:
    """CFL_ADAPT_PARAM when CFL_ADAPT= YES (missing entries take SU2's
    defaults 0.1, 1.2, 10, 100, 0.001, 0): factor down > 1, factor up < 1
    and minimum CFL > maximum CFL are rejected -> error ``cfl_adapt_param``."""
    if _scalar(get, "CFL_ADAPT", False) is not True:
        return []
    raw = get("CFL_ADAPT_PARAM")
    given = list(raw) if _typed(raw) else []
    p = [float(given[i]) if i < len(given) else CFL_ADAPT_DEFAULT[i]
         for i in range(len(CFL_ADAPT_DEFAULT))]
    out: list[Diagnostic] = []
    if p[0] > 1.0:
        out.append(_diag("error", "cfl_adapt_param", f"CFL_ADAPT_PARAM: the factor down ({p[0]:g}) "
                         "must not exceed 1.0", "CFL_ADAPT_PARAM"))
    if p[1] < 1.0:
        out.append(_diag("error", "cfl_adapt_param", f"CFL_ADAPT_PARAM: the factor up ({p[1]:g}) "
                         "must be at least 1.0", "CFL_ADAPT_PARAM"))
    if p[2] > p[3]:
        out.append(_diag("error", "cfl_adapt_param", f"CFL_ADAPT_PARAM: the minimum CFL ({p[2]:g}) "
                         f"is larger than the maximum CFL ({p[3]:g})", "CFL_ADAPT_PARAM"))
    return out


# --------------------------------------------------- inlet turbulence
def rule_inlet_turbulent_count(get: Getter, table: Any) -> list[Diagnostic]:
    """MARKER_INLET_TURBULENT takes 2 values per marker for SST
    (intensity, viscosity ratio) and 1 for SA. SU2 rejects other counts ->
    error ``inlet_turbulent_count``."""
    recs = get("MARKER_INLET_TURBULENT")
    if not _typed(recs) or not recs:
        return []
    need = {"SST": 2, "SA": 1}.get(_turb_model(get))
    have = len(recs[0].values)
    if need is not None and have != need:
        return [_diag("error", "inlet_turbulent_count", f"MARKER_INLET_TURBULENT gives {have} "
                      f"value(s) per marker; {_turb_model(get)} needs {need}",
                      "MARKER_INLET_TURBULENT")]
    return []


# ------------------------------------------------- CHT contact resistance
def rule_cht_contact_resistance(get: Getter, table: Any) -> list[Diagnostic]:
    """CHT_INTERFACE_CONTACT_RESISTANCE: 1 value, or one per CHT interface
    (half the MARKER_CHT_INTERFACE markers); every value >= 0. SU2 rejects
    both -> error ``cht_contact_resistance_count`` /
    ``cht_contact_resistance_value``."""
    vals = get("CHT_INTERFACE_CONTACT_RESISTANCE")
    n = _count(vals) or 0
    if not n:
        return []
    out: list[Diagnostic] = []
    n_if = len(get("MARKER_CHT_INTERFACE") or ())   # pairs
    if n != 1 and n != n_if:
        out.append(_diag("error", "cht_contact_resistance_count", "CHT_INTERFACE_CONTACT_RESISTANCE "
                         f"has {n} values for {n_if} CHT interface(s); give 1 or {n_if}",
                         "CHT_INTERFACE_CONTACT_RESISTANCE"))
    if _typed(vals) and any(float(v) < 0 for v in vals):
        out.append(_diag("error", "cht_contact_resistance_value", "CHT_INTERFACE_CONTACT_RESISTANCE "
                         "values must not be negative", "CHT_INTERFACE_CONTACT_RESISTANCE"))
    return out


# ------------------------------------------------------- fluid mixture
def rule_fluid_mixture_species_count(get: Getter, table: Any) -> list[Diagnostic]:
    """FLUID_MODEL= FLUID_MIXTURE: per-species property lists need
    len(SPECIES_INIT) + 1 entries (``CConfig::SetPostprocessing``).
    MOLECULAR_WEIGHT and SPECIFIC_HEAT_CP always; MU_CONSTANT for
    CONSTANT_VISCOSITY; MU_REF, MU_T_REF and SUTHERLAND_CONSTANT for
    SUTHERLAND (SU2's default). SU2 rejects a mismatch -> error
    ``fluid_mixture_species_count``. Unset lists count 1, except the three
    Sutherland lists, which count 1 only when all three are unset."""
    if _scalar(get, "FLUID_MODEL") != "FLUID_MIXTURE":
        return []
    want = (_count(get("SPECIES_INIT")) or 0) + 1
    checks = {k: _len_or(get(k), 1) for k in ("MOLECULAR_WEIGHT", "SPECIFIC_HEAT_CP")}
    visc = _scalar(get, "VISCOSITY_MODEL", "SUTHERLAND")
    if visc == "CONSTANT_VISCOSITY":
        checks["MU_CONSTANT"] = _len_or(get("MU_CONSTANT"), 1)
    elif visc == "SUTHERLAND":
        trio = ("MU_REF", "MU_T_REF", "SUTHERLAND_CONSTANT")
        unset = 1 if all(not get(k) for k in trio) else 0
        for k in trio:
            checks[k] = _len_or(get(k), unset)
    bad = {k: n for k, n in checks.items() if n != want}
    if bad:
        detail = ", ".join(f"{k} {n}" for k, n in bad.items())
        return [_diag("error", "fluid_mixture_species_count", "FLUID_MIXTURE needs "
                      f"len(SPECIES_INIT) + 1 = {want} entries per species list; got {detail}",
                      next(iter(bad)))]
    return []


# --------------------------------------------- Python reader: OPT_OBJECTIVE
def rule_opt_objective_monitoring(get: Getter, table: Any) -> list[Diagnostic]:
    """OPT_OBJECTIVE in SU2's Python reader looks up MARKER_MONITORING: if
    it is not set the reader raises ``KeyError``; if it has more than one
    marker but fewer than the objectives, ``IndexError``. -> error
    ``opt_objective_monitoring``. (The reader also needs MARKER_MONITORING
    to come first in the file; the writer's key order takes care of it.)"""
    objs = get("OPT_OBJECTIVE")
    if not _typed(objs) or not objs:
        return []
    mons = get("MARKER_MONITORING")
    if mons is None:
        return [_diag("error", "opt_objective_monitoring", "OPT_OBJECTIVE needs MARKER_MONITORING "
                      "(SU2's Python reader raises KeyError)", "OPT_OBJECTIVE")]
    n_mon = len(mons) if _typed(mons) and mons else 1     # ( NONE ) reads as ['NONE']
    if n_mon > 1 and len(objs) > n_mon:
        return [_diag("error", "opt_objective_monitoring", f"OPT_OBJECTIVE lists {len(objs)} "
                      f"objectives but MARKER_MONITORING has {n_mon} markers (SU2's Python "
                      "reader raises IndexError)", "OPT_OBJECTIVE")]
    return []


# =====================================================================
# Compatibility rules of CConfig::SetPostprocessing (review 2, D2).
# Each one mirrors one ``SU2_MPI::Error`` check of CConfig.cpp (v8.6.0);
# the line is given in the docstring. All are errors: SU2 stops.
# =====================================================================
EULER_SOLVERS = ("EULER", "INC_EULER", "FEM_EULER", "NEMO_EULER")
FLUID_SOLVERS = ("EULER", "NAVIER_STOKES", "RANS", "INC_EULER", "INC_NAVIER_STOKES", "INC_RANS",
                 "NEMO_EULER", "NEMO_NAVIER_STOKES")         # CConfig::GetFluidProblem
NEMO_SOLVERS = ("NEMO_EULER", "NEMO_NAVIER_STOKES")
VISCOUS_WALL_KEYS = ("MARKER_HEATFLUX", "MARKER_ISOTHERMAL", "MARKER_HEATTRANSFER",
                     "MARKER_SMOLUCHOWSKI_MAXWELL", "MARKER_CHT_INTERFACE")
CENTERED_SCHEMES = ("JST", "JST_KE", "JST_MAT", "LAX-FRIEDRICH", "LD2", "CDS")
IDEAL_FLUIDS = ("STANDARD_AIR", "IDEAL_GAS", "INC_IDEAL_GAS", "FLUID_MIXTURE", "FLUID_FLAMELET",
                "INC_IDEAL_GAS_POLY", "CONSTANT_DENSITY", "FLUID_CANTERA")
NONEQ_FLUIDS = ("MUTATIONPP", "SU2_NONEQ")
INC_ONLY_FLUIDS = ("CONSTANT_DENSITY", "INC_IDEAL_GAS", "INC_IDEAL_GAS_POLY")
DUAL_TIME = ("DUAL_TIME_STEPPING-1ST_ORDER", "DUAL_TIME_STEPPING-2ND_ORDER")
UNSTEADY_MARCHING = ("TIME_STEPPING",) + DUAL_TIME
#: objectives SU2 accepts only as the first one (or repeated) of several
FIRST_ONLY_OBJECTIVES = (
    "INVERSE_DESIGN_PRESSURE", "INVERSE_DESIGN_HEATFLUX", "THRUST_COEFFICIENT",
    "TORQUE_COEFFICIENT", "FIGURE_OF_MERIT", "SURFACE_TOTAL_PRESSURE", "SURFACE_STATIC_PRESSURE",
    "SURFACE_STATIC_TEMPERATURE", "SURFACE_MASSFLOW", "SURFACE_UNIFORMITY", "SURFACE_SECONDARY",
    "SURFACE_MOM_DISTORTION", "SURFACE_SECOND_OVER_UNIFORM", "SURFACE_PRESSURE_DROP",
    "SURFACE_SPECIES_0", "SURFACE_SPECIES_VARIANCE", "CUSTOM_OBJFUNC")
#: per-marker motion lists: 3 values per MARKER_MOVING marker (CConfig.cpp:4711-4767)
MOTION_XYZ_KEYS = ("SURFACE_MOTION_ORIGIN", "SURFACE_TRANSLATION_RATE", "SURFACE_ROTATION_RATE",
                   "SURFACE_PLUNGING_AMPL", "SURFACE_PLUNGING_OMEGA", "SURFACE_PITCHING_AMPL",
                   "SURFACE_PITCHING_OMEGA", "SURFACE_PITCHING_PHASE")


def _err(code: str, message: str, key: str) -> Diagnostic:
    return _diag("error", code, message, key)


def _solver(get: Getter) -> str:
    return _scalar(get, "SOLVER", "NONE")


def _yes(get: Getter, key: str) -> bool:
    return _scalar(get, key, False) is True


def _num(get: Getter, key: str, default: float) -> float:
    v = _scalar(get, key, default)
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _n(get: Getter, key: str) -> int:
    """Entries of a list key as SU2 counts them (unset, NONE or undecoded = 0)."""
    v = get(key)
    return (_count(v) or 0) if _typed(v) else 0


def _items(get: Getter, key: str) -> tuple:
    v = get(key)
    return tuple(v) if _typed(v) else ()


def _markers(get: Getter, key: str) -> list[str]:
    """Marker names of a marker key, whatever its codec's record shape."""
    out: list[str] = []
    for item in _items(get, key):
        if hasattr(item, "marker"):
            out.append(item.marker)
            if getattr(item, "partner", None):
                out.append(item.partner)
        elif isinstance(item, (tuple, list)):
            out.extend(str(x) for x in item)
        else:
            out.append(str(item))
    return [m for m in out if m.upper() != "NONE"]


def _multizone(get: Getter) -> bool:
    """CConfig's Multizone_Problem as far as the keys show it: MULTIZONE=
    YES, SOLVER= MULTIPHYSICS, or a zone of a package (it sees the
    master's CONFIG_LIST with more than one zone)."""
    return (_yes(get, "MULTIZONE") or _solver(get) == "MULTIPHYSICS"
            or _n(get, "CONFIG_LIST") > 1)


def _inc_fluid(get: Getter) -> str:
    """Kind_FluidModel after CConfig.cpp:5488: an incompressible solver with
    constant or Boussinesq density uses CONSTANT_DENSITY."""
    fluid = _scalar(get, "FLUID_MODEL", "STANDARD_AIR")
    if _solver(get) in INC_SOLVERS and _scalar(get, "INC_DENSITY_MODEL", "CONSTANT") in (
            "CONSTANT", "BOUSSINESQ"):
        return "CONSTANT_DENSITY"
    return fluid


def rule_solver_models(get: Getter, table: Any) -> list[Diagnostic]:
    """Solver against turbulence / transition model and wall kinds
    (CConfig.cpp:3823-3866, 4559).

    * NAVIER_STOKES / INC_NAVIER_STOKES with a KIND_TURB_MODEL ->
      ``turb_model_laminar``.
    * RANS / INC_RANS with KIND_TURB_MODEL= NONE written -> ``turb_model_none``
      (left unset it is ``explicit_value_missing`` of the feature model).
    * KIND_TRANS_MODEL without a turbulence model -> ``trans_model_without_turb``.
    * An Euler solver with a viscous wall marker -> ``euler_viscous_wall``.
    * INC_RANS with SST_OPTIONS COMPRESSIBILITY-SARKAR / -WILCOX ->
      ``sst_compressibility_inc``.
    * A NEMO solver with a turbulence model -> ``nemo_turb_model``.
    """
    solver = _solver(get)
    turb = _scalar(get, "KIND_TURB_MODEL", "NONE")
    out: list[Diagnostic] = []
    if solver in ("NAVIER_STOKES", "INC_NAVIER_STOKES") and turb != "NONE":
        out.append(_err("turb_model_laminar", f"KIND_TURB_MODEL= {turb} with SOLVER= {solver}; SU2 "
                        f"stops (\"KIND_TURB_MODEL must be NONE if SOLVER= {solver}\"). Use RANS / "
                        "INC_RANS for a turbulence model", "KIND_TURB_MODEL"))
    if solver in ("RANS", "INC_RANS") and turb == "NONE" and _typed(get("KIND_TURB_MODEL")):
        out.append(_err("turb_model_none", f"SOLVER= {solver} needs a turbulence model; "
                        "KIND_TURB_MODEL is NONE", "KIND_TURB_MODEL"))
    trans = _scalar(get, "KIND_TRANS_MODEL", "NONE")
    if trans != "NONE" and turb == "NONE":
        out.append(_err("trans_model_without_turb", f"KIND_TRANS_MODEL= {trans} needs a turbulence "
                        "model (SU2: \"KIND_TURB_MODEL cannot be NONE to use a transition model\")",
                        "KIND_TRANS_MODEL"))
    if solver in EULER_SOLVERS:
        walls = [k for k in VISCOUS_WALL_KEYS if _markers(get, k)]
        if walls:
            out.append(_err("euler_viscous_wall", f"SOLVER= {solver} has {', '.join(walls)}; Euler "
                            "solvers take only slip walls (MARKER_EULER), SU2 stops", walls[0]))
    if solver == "INC_RANS" and turb == "SST":
        bad = [o for o in _items(get, "SST_OPTIONS")
               if str(o).upper() in ("COMPRESSIBILITY-SARKAR", "COMPRESSIBILITY-WILCOX")]
        if bad:
            out.append(_err("sst_compressibility_inc", f"SST_OPTIONS {bad[0]} is only supported for "
                            "SOLVER= RANS, not INC_RANS", "SST_OPTIONS"))
    if solver in NEMO_SOLVERS and turb != "NONE":
        out.append(_err("nemo_turb_model", f"SOLVER= {solver}: SU2 has no turbulence model for the "
                        f"NEMO solver (KIND_TURB_MODEL= {turb})", "KIND_TURB_MODEL"))
    return out


def rule_wall_functions(get: Getter, table: Any) -> list[Diagnostic]:
    """MARKER_WALL_FUNCTIONS and WALL_ROUGHNESS (CConfig.cpp:3893-3896, 5672).

    * STANDARD_WALL_FUNCTION with a solver other than RANS / INC_RANS ->
      ``wall_function_solver``.
    * STANDARD_WALL_FUNCTION together with WALL_ROUGHNESS ->
      ``wall_function_roughness``.
    * A WALL_ROUGHNESS marker that is not a heat-flux, isothermal,
      heat-transfer or CHT wall -> ``wall_roughness_marker``.
    """
    out: list[Diagnostic] = []
    solver = _solver(get)
    rough = _markers(get, "WALL_ROUGHNESS")
    std = [r for r in _items(get, "MARKER_WALL_FUNCTIONS")
           if getattr(r, "kind", None) == "STANDARD_WALL_FUNCTION"]
    if std:
        if solver not in ("RANS", "INC_RANS"):
            out.append(_err("wall_function_solver", "STANDARD_WALL_FUNCTION (marker "
                            f"{std[0].marker}) is only available for RANS or INC_RANS, not "
                            f"SOLVER= {solver}", "MARKER_WALL_FUNCTIONS"))
        if rough:
            out.append(_err("wall_function_roughness", "STANDARD_WALL_FUNCTION and WALL_ROUGHNESS "
                            "cannot be used together; SU2 stops", "WALL_ROUGHNESS"))
    if rough:
        walls = {m for k in ("MARKER_HEATFLUX", "MARKER_ISOTHERMAL", "MARKER_HEATTRANSFER",
                             "MARKER_CHT_INTERFACE") for m in _markers(get, k)}
        bad = [m for m in rough if m not in walls]
        if bad:
            out.append(_err("wall_roughness_marker", f"WALL_ROUGHNESS marker {bad[0]} is not a viscous "
                            "wall (MARKER_HEATFLUX, MARKER_ISOTHERMAL, MARKER_HEATTRANSFER or "
                            "MARKER_CHT_INTERFACE)", "WALL_ROUGHNESS"))
    return out


def rule_incompressible(get: Getter, table: Any) -> list[Diagnostic]:
    """Incompressible solver options (CConfig.cpp:3932-3938, 5480-5540,
    5575-5611).

    ``inc_fixed_cl`` FIXED_CL_MODE; ``inc_cht_energy`` a multizone CHT
    fluid without INC_ENERGY_EQUATION; ``inc_euler_density`` INC_EULER with
    variable density or the energy equation; ``inc_sutherland_fluid``
    Sutherland viscosity (SU2's default) without an ideal-gas fluid;
    ``inc_poly_coeffs`` a polynomial model without its coefficients;
    ``inc_units`` SYSTEM_MEASUREMENTS= US."""
    solver = _solver(get)
    if solver not in INC_SOLVERS:
        return []
    out: list[Diagnostic] = []
    if _yes(get, "FIXED_CL_MODE"):
        out.append(_err("inc_fixed_cl", "FIXED_CL_MODE is not implemented for the incompressible "
                        "solver", "FIXED_CL_MODE"))
    if _multizone(get) and _markers(get, "MARKER_CHT_INTERFACE") \
            and not _yes(get, "INC_ENERGY_EQUATION"):
        out.append(_err("inc_cht_energy", "a multizone CHT fluid zone needs INC_ENERGY_EQUATION= YES "
                        "(SU2 stops)", "INC_ENERGY_EQUATION"))
    density = _scalar(get, "INC_DENSITY_MODEL", "CONSTANT")
    if solver == "INC_EULER" and (density != "CONSTANT" or _yes(get, "INC_ENERGY_EQUATION")):
        out.append(_err("inc_euler_density", "INC_EULER needs INC_DENSITY_MODEL= CONSTANT and "
                        "INC_ENERGY_EQUATION= NO", "INC_DENSITY_MODEL"))
    fluid = _inc_fluid(get)
    if solver != "INC_EULER" and _scalar(get, "VISCOSITY_MODEL", "SUTHERLAND") == "SUTHERLAND" \
            and fluid not in ("INC_IDEAL_GAS", "INC_IDEAL_GAS_POLY", "FLUID_MIXTURE") \
            and not (density == "VARIABLE" and fluid not in IDEAL_FLUIDS):
        out.append(_err("inc_sutherland_fluid", "VISCOSITY_MODEL= SUTHERLAND (SU2's default) needs "
                        "INC_DENSITY_MODEL= VARIABLE with FLUID_MODEL= INC_IDEAL_GAS or "
                        f"INC_IDEAL_GAS_POLY; the fluid here is {fluid}. Use VISCOSITY_MODEL= "
                        "CONSTANT_VISCOSITY with MU_CONSTANT", "VISCOSITY_MODEL"))
    for key, coeffs, cond in (
            ("FLUID_MODEL", "CP_POLYCOEFFS", fluid == "INC_IDEAL_GAS_POLY"),
            ("VISCOSITY_MODEL", "MU_POLYCOEFFS",
             _scalar(get, "VISCOSITY_MODEL", "SUTHERLAND") == "POLYNOMIAL_VISCOSITY"),
            ("CONDUCTIVITY_MODEL", "KT_POLYCOEFFS",
             _scalar(get, "CONDUCTIVITY_MODEL", "CONSTANT_PRANDTL") == "POLYNOMIAL_CONDUCTIVITY")):
        if cond:
            vals = _items(get, coeffs)
            if get(coeffs) is None or (vals and sum(float(v) for v in vals) == 0.0):
                out.append(_err("inc_poly_coeffs", f"{key} is polynomial but {coeffs} is not set "
                                "(or all zero)", coeffs))
    if _scalar(get, "SYSTEM_MEASUREMENTS", "SI") == "US" \
            and _scalar(get, "FLUID_MODEL", "STANDARD_AIR") == "STANDARD_AIR":
        out.append(_err("inc_units", "the incompressible solver needs SYSTEM_MEASUREMENTS= SI",
                        "SYSTEM_MEASUREMENTS"))
    return out


def rule_fluid_model(get: Getter, table: Any) -> list[Diagnostic]:
    """Fluid model against solver, density model, units, schemes and
    boundaries (CConfig.cpp:4361-4376, 4553-4626, 5496-5527, 5560-5566).

    ``fluid_model_compressible`` an incompressible-only fluid with another
    solver; ``variable_density_fluid`` INC_DENSITY_MODEL= VARIABLE with a
    non ideal-gas fluid; ``boussinesq_body_force``; ``inc_init_option``
    INIT_OPTION_INC= OPERATING_PRESSURE with constant density;
    ``polynomial_compressible``; ``fluid_mixture_models`` FLUID_MIXTURE
    without variable density or species transport; ``us_units``;
    ``nicf_scheme`` / ``nicf_boundary`` a non-ideal fluid with another
    scheme than ROE, HLLC or JST, or with inlet/outlet/far-field markers;
    ``nemo_transport_model``."""
    solver = _solver(get)
    fluid = _scalar(get, "FLUID_MODEL", "STANDARD_AIR")
    density = _scalar(get, "INC_DENSITY_MODEL", "CONSTANT")
    out: list[Diagnostic] = []
    if fluid == "FLUID_MIXTURE":
        if density != "VARIABLE":
            out.append(_err("fluid_mixture_models", "FLUID_MIXTURE needs INC_DENSITY_MODEL= VARIABLE",
                            "INC_DENSITY_MODEL"))
        if _scalar(get, "KIND_SCALAR_MODEL", "NONE") != "SPECIES_TRANSPORT":
            out.append(_err("fluid_mixture_models", "FLUID_MIXTURE needs KIND_SCALAR_MODEL= "
                            "SPECIES_TRANSPORT", "KIND_SCALAR_MODEL"))
    units = _scalar(get, "SYSTEM_MEASUREMENTS", "SI")
    if units == "US" and fluid != "STANDARD_AIR":
        out.append(_err("us_units", f"SYSTEM_MEASUREMENTS= US works only with FLUID_MODEL= "
                        f"STANDARD_AIR, not {fluid}", "SYSTEM_MEASUREMENTS"))
    elif units == "US" and solver not in INC_SOLVERS \
            and _scalar(get, "VISCOSITY_MODEL", "SUTHERLAND") != "SUTHERLAND":
        out.append(_err("us_units", "SYSTEM_MEASUREMENTS= US works only with VISCOSITY_MODEL= "
                        "SUTHERLAND", "VISCOSITY_MODEL"))
    if solver in NEMO_SOLVERS and fluid == "SU2_NONEQ":
        transport = _scalar(get, "TRANSPORT_COEFF_MODEL", "WILKE")
        if transport not in ("WILKE", "SUTHERLAND", "GUPTA-YOS"):
            out.append(_err("nemo_transport_model", f"TRANSPORT_COEFF_MODEL= {transport} is not "
                            "available with SU2_NONEQ; use WILKE, SUTHERLAND or GUPTA-YOS",
                            "TRANSPORT_COEFF_MODEL"))
        elif solver == "NEMO_NAVIER_STOKES" and str(_scalar(get, "GAS_MODEL", "N2")).upper() \
                == "AIR-7" and transport != "GUPTA-YOS":
            out.append(_err("nemo_transport_model", "GAS_MODEL= AIR-7 (ionized) needs "
                            "TRANSPORT_COEFF_MODEL= GUPTA-YOS", "TRANSPORT_COEFF_MODEL"))
    if fluid not in IDEAL_FLUIDS and solver not in NEMO_SOLVERS:
        conv = _scalar(get, "CONV_NUM_METHOD_FLOW", None)
        if conv not in ("ROE", "HLLC", "JST"):
            out.append(_err("nicf_scheme", f"FLUID_MODEL= {fluid} (non-ideal) needs "
                            "CONV_NUM_METHOD_FLOW= ROE, HLLC or JST", "CONV_NUM_METHOD_FLOW"))
    if fluid not in IDEAL_FLUIDS and fluid not in NONEQ_FLUIDS:
        bcs = [k for k in ("MARKER_INLET", "MARKER_OUTLET", "MARKER_FAR") if _markers(get, k)]
        if bcs:
            out.append(_err("nicf_boundary", f"FLUID_MODEL= {fluid} (non-ideal) cannot use "
                            f"{', '.join(bcs)}; use MARKER_RIEMANN or MARKER_GILES", bcs[0]))
    if density == "BOUSSINESQ" and _yes(get, "BODY_FORCE"):
        out.append(_err("boussinesq_body_force", "BODY_FORCE= YES cannot be combined with "
                        "INC_DENSITY_MODEL= BOUSSINESQ", "BODY_FORCE"))
    if density == "VARIABLE" and fluid not in ("INC_IDEAL_GAS", "INC_IDEAL_GAS_POLY", "FLUID_MIXTURE",
                                               "FLUID_FLAMELET", "FLUID_CANTERA"):
        out.append(_err("variable_density_fluid", f"INC_DENSITY_MODEL= VARIABLE needs an ideal-gas "
                        f"fluid (INC_IDEAL_GAS, INC_IDEAL_GAS_POLY, ...), not {fluid}",
                        "FLUID_MODEL"))
    if _scalar(get, "INIT_OPTION_INC", None) == "OPERATING_PRESSURE" \
            and _inc_fluid(get) == "CONSTANT_DENSITY":
        out.append(_err("inc_init_option", "INIT_OPTION_INC= OPERATING_PRESSURE does not work with "
                        "a constant-density fluid; use DENSITY_INIT", "INIT_OPTION_INC"))
    if solver not in INC_SOLVERS:
        if fluid in INC_ONLY_FLUIDS:
            out.append(_err("fluid_model_compressible", f"FLUID_MODEL= {fluid} is for the "
                            f"incompressible solvers only, not SOLVER= {solver}", "FLUID_MODEL"))
        poly = [k for k, v in (("VISCOSITY_MODEL", "POLYNOMIAL_VISCOSITY"),
                               ("CONDUCTIVITY_MODEL", "POLYNOMIAL_CONDUCTIVITY"))
                if _scalar(get, k, None) == v]
        if poly:
            out.append(_err("polynomial_compressible", f"{poly[0]} polynomial models are for the "
                            "incompressible solvers only", poly[0]))
    return out


def rule_time_domain(get: Getter, table: Any) -> list[Diagnostic]:
    """Time marching and iteration keys (CConfig.cpp:4146-4199, 4256,
    4664, 5933-5945).

    ``time_marching_domain`` an unsteady TIME_MARCHING without
    TIME_DOMAIN= YES; ``iter_unsteady`` ITER in an unsteady or multizone
    case; ``time_step_value`` TIME_STEP <= 0 without UNST_CFL_NUMBER;
    ``overwrite_unsteady`` WRT_*_OVERWRITE= NO in an unsteady case;
    ``harmonic_balance_solver``; ``cfl_adapt_solver`` CFL_ADAPT for a
    non-fluid solver or with TIME_STEPPING."""
    solver = _solver(get)
    domain = _yes(get, "TIME_DOMAIN")
    marching = _scalar(get, "TIME_MARCHING", "NO")
    out: list[Diagnostic] = []
    if marching in UNSTEADY_MARCHING and not domain:
        out.append(_err("time_marching_domain", f"TIME_MARCHING= {marching} needs TIME_DOMAIN= YES",
                        "TIME_DOMAIN"))
    if _typed(get("ITER")) and (domain or _multizone(get)):
        out.append(_err("iter_unsteady", "ITER must not be used in an unsteady or multizone case; "
                        "use TIME_ITER, OUTER_ITER or INNER_ITER", "ITER"))
    if domain:
        if _typed(get("TIME_STEP")) and _num(get, "TIME_STEP", 0.0) <= 0.0 \
                and _num(get, "UNST_CFL_NUMBER", 0.0) == 0.0:
            out.append(_err("time_step_value", "TIME_STEP must be > 0 in an unsteady case (or set "
                            "UNST_CFL_NUMBER)", "TIME_STEP"))
        off = [k for k in ("WRT_RESTART_OVERWRITE", "WRT_SURFACE_OVERWRITE", "WRT_VOLUME_OVERWRITE")
               if _scalar(get, k, True) is False]
        if off:
            out.append(_err("overwrite_unsteady", f"{off[0]}= NO (iteration numbers in file names) "
                            "is incompatible with TIME_DOMAIN= YES", off[0]))
    if marching == "HARMONIC_BALANCE" and solver not in ("EULER", "NAVIER_STOKES", "RANS"):
        out.append(_err("harmonic_balance_solver", "TIME_MARCHING= HARMONIC_BALANCE is only "
                        f"implemented for EULER, NAVIER_STOKES and RANS, not {solver}",
                        "TIME_MARCHING"))
    if _yes(get, "CFL_ADAPT"):
        if solver not in FLUID_SOLVERS:
            out.append(_err("cfl_adapt_solver", f"CFL_ADAPT is only available for the finite-volume "
                            f"fluid solvers, not SOLVER= {solver}", "CFL_ADAPT"))
        elif domain and marching == "TIME_STEPPING":
            out.append(_err("cfl_adapt_solver", "CFL_ADAPT is not available with TIME_MARCHING= "
                            "TIME_STEPPING", "CFL_ADAPT"))
    return out


def rule_pressure_based(get: Getter, table: Any) -> list[Diagnostic]:
    """KIND_INCOMP_SYSTEM= PRESSURE_BASED limits (CConfig.cpp:4268-4293),
    incompressible solvers only -> ``pressure_based_option``."""
    if _solver(get) not in INC_SOLVERS or _scalar(get, "KIND_INCOMP_SYSTEM",
                                                    "DENSITY_BASED") != "PRESSURE_BASED":
        return []
    found: list[tuple[str, str]] = []
    if _num(get, "MGLEVEL", 0) > 0:
        found.append(("MGLEVEL", "MGLEVEL > 0 (the Poisson solver is single-grid)"))
    if _scalar(get, "MATH_PROBLEM", "DIRECT") in ("CONTINUOUS_ADJOINT", "DISCRETE_ADJOINT"):
        found.append(("MATH_PROBLEM", "an adjoint MATH_PROBLEM"))
    if _markers(get, "MARKER_PERIODIC"):
        found.append(("MARKER_PERIODIC", "MARKER_PERIODIC"))
    if _scalar(get, "KIND_STREAMWISE_PERIODIC", "NONE") != "NONE":
        found.append(("KIND_STREAMWISE_PERIODIC", "streamwise periodicity"))
    if _yes(get, "TIME_DOMAIN") and _scalar(get, "TIME_MARCHING", "NO") == "TIME_STEPPING":
        found.append(("TIME_MARCHING", "TIME_MARCHING= TIME_STEPPING (use dual time stepping)"))
    if _scalar(get, "KIND_PB_ITER", "SIMPLE") == "SIMPLEC" \
            and _num(get, "TRANSIENT_TERM_REMOVAL_FACTOR", 0.0) != 0.0:
        found.append(("TRANSIENT_TERM_REMOVAL_FACTOR", "KIND_PB_ITER= SIMPLEC with "
                      "TRANSIENT_TERM_REMOVAL_FACTOR other than 0"))
    return [_err("pressure_based_option", f"KIND_INCOMP_SYSTEM= PRESSURE_BASED does not support "
                 f"{why}", key) for key, why in found]


def rule_grid_movement(get: Getter, table: Any) -> list[Diagnostic]:
    """SURFACE_MOVEMENT / GRID_MOVEMENT against MARKER_MOVING
    (CConfig.cpp:4641, 4676-4777).

    ``surface_movement_count`` SURFACE_MOVEMENT and MARKER_MOVING differ in
    length; ``steady_motion_kind`` a steady case with a grid movement other
    than ROTATING_FRAME / STEADY_TRANSLATION or a surface movement other
    than MOVING_WALL; ``motion_param_count`` a per-marker motion list
    without 3 values per moving marker (MOVE_MOTION_ORIGIN: 1)."""
    out: list[Diagnostic] = []
    kinds = _items(get, "SURFACE_MOVEMENT")
    n_kind, n_mov = _n(get, "SURFACE_MOVEMENT"), len(_markers(get, "MARKER_MOVING"))
    if n_kind != n_mov:
        out.append(_err("surface_movement_count", f"SURFACE_MOVEMENT has {n_kind} entries but "
                        f"MARKER_MOVING has {n_mov} markers; they must match", "SURFACE_MOVEMENT"))
    grid = _scalar(get, "GRID_MOVEMENT", "NONE")
    steady = not _yes(get, "TIME_DOMAIN") and _scalar(get, "TIME_MARCHING", "NO") != "HARMONIC_BALANCE"
    if steady and (grid != "NONE" or n_kind > 0):
        if grid not in ("NONE", "ROTATING_FRAME", "STEADY_TRANSLATION"):
            out.append(_err("steady_motion_kind", f"GRID_MOVEMENT= {grid} needs an unsteady case "
                            "(steady: ROTATING_FRAME or STEADY_TRANSLATION)", "GRID_MOVEMENT"))
        bad = [k for k in kinds[:n_mov] if k != "MOVING_WALL"]
        if bad:
            out.append(_err("steady_motion_kind", f"SURFACE_MOVEMENT= {bad[0]} needs an unsteady "
                            "case (steady: MOVING_WALL)", "SURFACE_MOVEMENT"))
    if n_mov:
        for key in MOTION_XYZ_KEYS:
            n = _n(get, key)
            if n and n // 3 != n_mov:
                out.append(_err("motion_param_count", f"{key} has {n} values; it needs 3 (x, y, z) "
                                f"per MARKER_MOVING marker ({3 * n_mov})", key))
        n = _n(get, "MOVE_MOTION_ORIGIN")
        if n and n != n_mov:
            out.append(_err("motion_param_count", f"MOVE_MOTION_ORIGIN has {n} values; it needs one "
                            f"per MARKER_MOVING marker ({n_mov})", "MOVE_MOTION_ORIGIN"))
    return out


def rule_numerics(get: Getter, table: Any) -> list[Diagnostic]:
    """Centered schemes against MUSCL and the reconstruction gradient
    (CConfig.cpp:3983-3996, 5891-5914).

    ``centered_muscl`` MUSCL_FLOW= YES (or MUSCL_ADJFLOW= YES) written with
    a centered scheme; ``centered_grad_recon`` NUM_METHOD_GRAD_RECON set
    for a fluid solver with a centered flow scheme while a MUSCL
    reconstruction is active."""
    out: list[Diagnostic] = []
    flow_c = _scalar(get, "CONV_NUM_METHOD_FLOW", None) in CENTERED_SCHEMES
    adj_c = _scalar(get, "CONV_NUM_METHOD_ADJFLOW", None) in CENTERED_SCHEMES
    for key, centered in (("MUSCL_FLOW", flow_c), ("MUSCL_ADJFLOW", adj_c)):
        if centered and _scalar(get, key, None) is True:
            out.append(_err("centered_muscl", f"{key}= YES with a centered scheme; centered schemes "
                            f"do not use MUSCL (use {key}= NO)", key))
    recon = _scalar(get, "NUM_METHOD_GRAD_RECON", "NONE")
    if flow_c and _solver(get) in FLUID_SOLVERS and recon != "NONE" \
            and recon != _scalar(get, "NUM_METHOD_GRAD", "WEIGHTED_LEAST_SQUARES"):
        muscl_adj = _scalar(get, "MUSCL_ADJFLOW", None)
        adj_active = muscl_adj is True or (muscl_adj is None and not adj_c)
        if adj_active or any(_yes(get, k) for k in ("MUSCL_TURB", "MUSCL_HEAT", "MUSCL_SPECIES")):
            out.append(_err("centered_grad_recon", "NUM_METHOD_GRAD_RECON must not be set with a "
                            "centered flow scheme", "NUM_METHOD_GRAD_RECON"))
    return out


def rule_streamwise_periodic(get: Getter, table: Any) -> list[Diagnostic]:
    """KIND_STREAMWISE_PERIODIC (CConfig.cpp:5651-5665) ->
    ``streamwise_periodic``: incompressible viscous solvers only, needs a
    MARKER_PERIODIC pair and INC_NONDIM= DIMENSIONAL, no AXISYMMETRIC, and
    with STREAMWISE_PERIODIC_TEMPERATURE no MARKER_ISOTHERMAL."""
    if _scalar(get, "KIND_STREAMWISE_PERIODIC", "NONE") == "NONE":
        return []
    solver = _solver(get)
    why: list[str] = []
    if solver not in INC_SOLVERS:
        why.append(f"is only implemented for the incompressible solvers, not {solver}")
    elif solver == "INC_EULER":
        why.append("is not available with INC_EULER")
    if not _markers(get, "MARKER_PERIODIC"):
        why.append("needs a MARKER_PERIODIC pair")
    density = _scalar(get, "INC_DENSITY_MODEL", "CONSTANT")
    energy = _yes(get, "INC_ENERGY_EQUATION") or density == "BOUSSINESQ" or (
        density != "CONSTANT" and _scalar(get, "KIND_SCALAR_MODEL", "NONE") == "NONE")
    if energy and _yes(get, "STREAMWISE_PERIODIC_TEMPERATURE") and _markers(get, "MARKER_ISOTHERMAL"):
        why.append("with STREAMWISE_PERIODIC_TEMPERATURE= YES allows no MARKER_ISOTHERMAL")
    if _scalar(get, "INC_NONDIM", "INITIAL_VALUES") != "DIMENSIONAL":
        why.append("needs INC_NONDIM= DIMENSIONAL")
    if _yes(get, "AXISYMMETRIC"):
        why.append("has no axisymmetric correction")
    return [_err("streamwise_periodic", f"KIND_STREAMWISE_PERIODIC {w}", "KIND_STREAMWISE_PERIODIC")
            for w in why[:1]]          # SU2 stops at the first


def rule_objective_kinds(get: Getter, table: Any) -> list[Diagnostic]:
    """Objective kinds (CConfig.cpp:4097-4139, 5644-5649).

    ``objective_first_only`` a per-case objective (INVERSE_DESIGN_*,
    SURFACE_*, CUSTOM_OBJFUNC, ...) after the first of several, different
    from the first; ``custom_objfunc_missing`` CUSTOM_OBJFUNC first but no
    expression (single zone); ``pressure_drop_analyze``
    SURFACE_PRESSURE_DROP with fewer than two MARKER_ANALYZE markers."""
    objs = _items(get, "OBJECTIVE_FUNCTION") or (("DRAG",) if get("OBJECTIVE_FUNCTION") is None
                                                 else ())
    out: list[Diagnostic] = []
    if len(objs) > 1:
        bad = [o for o in objs[1:] if o in FIRST_ONLY_OBJECTIVES and o != objs[0]]
        if bad:
            out.append(_err("objective_first_only", f"OBJECTIVE_FUNCTION: {bad[0]} can only be the "
                            "first of several objectives (or the only kind)", "OBJECTIVE_FUNCTION"))
    if objs and objs[0] == "CUSTOM_OBJFUNC" and not _multizone(get):
        expr = get("CUSTOM_OBJFUNC")
        if expr is None or (_typed(expr) and not str(expr).strip()):
            out.append(_err("custom_objfunc_missing", "OBJECTIVE_FUNCTION= CUSTOM_OBJFUNC needs the "
                            "expression in CUSTOM_OBJFUNC (e.g. LIFT/DRAG)", "CUSTOM_OBJFUNC"))
    if "SURFACE_PRESSURE_DROP" in objs and len(_markers(get, "MARKER_ANALYZE")) < 2:
        out.append(_err("pressure_drop_analyze", "SURFACE_PRESSURE_DROP needs two MARKER_ANALYZE "
                        "markers (outlet, inlet)", "MARKER_ANALYZE"))
    return out


def rule_species(get: Getter, table: Any) -> list[Diagnostic]:
    """Species transport (CConfig.cpp:5990-6045), when KIND_SCALAR_MODEL is
    SPECIES_TRANSPORT or FLAMELET.

    ``species_solver`` a solver other than (INC_)NAVIER_STOKES / (INC_)RANS;
    ``species_multigrid`` variable density, dual time stepping and
    MGLEVEL > 0; ``species_objective_analyze`` SURFACE_SPECIES_0 /
    _VARIANCE with more than one MARKER_ANALYZE marker;
    ``species_clipping_bounds`` SPECIES_CLIPPING without both bounds;
    ``diffusivity_constant_missing`` CONSTANT_DIFFUSIVITY (SU2's default)
    without DIFFUSIVITY_CONSTANT; ``lewis_number_count``
    CONSTANT_LEWIS_NUMBER not len(SPECIES_INIT) + 1 long."""
    if _scalar(get, "KIND_SCALAR_MODEL", "NONE") not in ("SPECIES_TRANSPORT", "FLAMELET"):
        return []
    solver = _solver(get)
    out: list[Diagnostic] = []
    if solver not in ("INC_NAVIER_STOKES", "INC_RANS", "NAVIER_STOKES", "RANS", "MULTIPHYSICS"):
        out.append(_err("species_solver", f"species transport needs a viscous flow solver, not "
                        f"SOLVER= {solver}", "KIND_SCALAR_MODEL"))
    if solver in INC_SOLVERS and _scalar(get, "INC_DENSITY_MODEL", "CONSTANT") != "CONSTANT" \
            and _yes(get, "TIME_DOMAIN") and _scalar(get, "TIME_MARCHING", "NO") in DUAL_TIME \
            and _num(get, "MGLEVEL", 0) > 0:
        out.append(_err("species_multigrid", "dual time stepping with species-dependent variable "
                        "density does not support MGLEVEL > 0", "MGLEVEL"))
    objs = _items(get, "OBJECTIVE_FUNCTION")
    if any(o in ("SURFACE_SPECIES_0", "SURFACE_SPECIES_VARIANCE") for o in objs) \
            and len(_markers(get, "MARKER_ANALYZE")) > 1:
        out.append(_err("species_objective_analyze", "SURFACE_SPECIES_0 / SURFACE_SPECIES_VARIANCE "
                        "take only one MARKER_ANALYZE marker", "MARKER_ANALYZE"))
    if _yes(get, "SPECIES_CLIPPING") and (get("SPECIES_CLIPPING_MIN") is None
                                          or get("SPECIES_CLIPPING_MAX") is None):
        out.append(_err("species_clipping_bounds", "SPECIES_CLIPPING= YES needs SPECIES_CLIPPING_MIN "
                        "and SPECIES_CLIPPING_MAX", "SPECIES_CLIPPING"))
    model = _scalar(get, "DIFFUSIVITY_MODEL", "CONSTANT_DIFFUSIVITY")
    if model == "CONSTANT_DIFFUSIVITY" and get("DIFFUSIVITY_CONSTANT") is None:
        out.append(_err("diffusivity_constant_missing", "DIFFUSIVITY_MODEL= CONSTANT_DIFFUSIVITY "
                        "(SU2's default) needs DIFFUSIVITY_CONSTANT", "DIFFUSIVITY_CONSTANT"))
    if model == "CONSTANT_LEWIS":
        want = _n(get, "SPECIES_INIT") + 1
        have = _len_or(get("CONSTANT_LEWIS_NUMBER"), 1)
        if have != want:
            out.append(_err("lewis_number_count", f"CONSTANT_LEWIS_NUMBER has {have} entries; "
                            f"len(SPECIES_INIT) + 1 = {want} needed", "CONSTANT_LEWIS_NUMBER"))
    return out


def rule_misc_requirements(get: Getter, table: Any) -> list[Diagnostic]:
    """Companion keys (CConfig.cpp:4596, 4635-4639, 5173, 5392).

    ``giles_without_turbo`` MARKER_GILES without MARKER_TURBOMACHINERY;
    ``reynolds_missing`` NAVIER_STOKES / RANS with INIT_OPTION= REYNOLDS
    (SU2's default) and no REYNOLDS_NUMBER > 0; ``fixed_cl_aoa_limit``
    FIXED_CL_MODE with UPDATE_AOA_ITER_LIMIT= 0; ``turb_fixed_values_domain``
    TURB_FIXED_VALUES without TURB_FIXED_VALUES_DOMAIN."""
    out: list[Diagnostic] = []
    if _markers(get, "MARKER_GILES") and not _markers(get, "MARKER_TURBOMACHINERY"):
        out.append(_err("giles_without_turbo", "MARKER_GILES needs turbomachinery markers "
                        "(MARKER_TURBOMACHINERY)", "MARKER_GILES"))
    if _solver(get) in ("NAVIER_STOKES", "RANS") and _scalar(get, "INIT_OPTION", "REYNOLDS") \
            == "REYNOLDS" and _num(get, "REYNOLDS_NUMBER", 0.0) <= 0.0:
        out.append(_err("reynolds_missing", "NAVIER_STOKES / RANS with INIT_OPTION= REYNOLDS (the "
                        "default) need REYNOLDS_NUMBER > 0", "REYNOLDS_NUMBER"))
    if _yes(get, "FIXED_CL_MODE") and _num(get, "UPDATE_AOA_ITER_LIMIT", 200) == 0:
        out.append(_err("fixed_cl_aoa_limit", "FIXED_CL_MODE needs UPDATE_AOA_ITER_LIMIT > 0",
                        "UPDATE_AOA_ITER_LIMIT"))
    if _yes(get, "TURB_FIXED_VALUES") and get("TURB_FIXED_VALUES_DOMAIN") is None:
        out.append(_err("turb_fixed_values_domain", "TURB_FIXED_VALUES= YES needs "
                        "TURB_FIXED_VALUES_DOMAIN", "TURB_FIXED_VALUES_DOMAIN"))
    return out


def rule_multizone_layout(get: Getter, table: Any) -> list[Diagnostic]:
    """Zone layout of a multizone case (``CConfig::SetnZone``).

    ``config_list_missing`` SOLVER= MULTIPHYSICS without CONFIG_LIST ("CONFIG_LIST
    must be provided if PHYSICAL_PROBLEM=MULTIPHYSICS"), or MULTIZONE= YES with
    MULTIZONE_MESH= NO and no CONFIG_LIST ("... you must provide a list of
    config files using CONFIG_LIST"). MULTIZONE= YES without CONFIG_LIST and
    MULTIZONE_MESH= YES (the default) is accepted: the zone count is the mesh's
    NZONE and every zone reads the master file.
    ``zone_interface_odd`` an odd number of MARKER_ZONE_INTERFACE markers in a
    multizone case ("Number of markers in MARKER_ZONE_INTERFACE must be a
    multiple of 2"; a single-zone case accepts it, the codec warns)."""
    out: list[Diagnostic] = []
    if not _n(get, "CONFIG_LIST") and not isinstance(get("CONFIG_LIST"), Undecoded):
        if _solver(get) == "MULTIPHYSICS":
            out.append(_err("config_list_missing", "SOLVER= MULTIPHYSICS needs CONFIG_LIST (one "
                            "config file per zone); SU2 stops", "CONFIG_LIST"))
        elif _yes(get, "MULTIZONE") and _scalar(get, "MULTIZONE_MESH", True) is False:
            out.append(_err("config_list_missing", "MULTIZONE= YES with MULTIZONE_MESH= NO needs "
                            "CONFIG_LIST (one config file per zone); SU2 stops", "CONFIG_LIST"))
    if _multizone(get):
        v = get("MARKER_ZONE_INTERFACE")
        if isinstance(v, Undecoded):
            n = len(v)
        elif _typed(v):
            n = sum(1 for pair in v for m in pair if m is not None)
        else:
            n = 0
        if n % 2:
            out.append(_err("zone_interface_odd", f"MARKER_ZONE_INTERFACE has {n} markers; a "
                            "multizone case needs them in pairs (SU2 stops: \"must be a multiple "
                            "of 2\")", "MARKER_ZONE_INTERFACE"))
    return out


# =====================================================================
# P8 strict-write rules: cases the schema no longer offers (evidence
# p8_schema_checks_v8_6.md) that SU2 v8.6 rejects. Proof: the P8 cases of
# cross_key_rules_v8_6.py.
# =====================================================================
COMPRESSIBLE_SOLVERS = ("EULER", "NAVIER_STOKES", "RANS")
#: CONV_NUM_METHOD_FLOW values the compressible solvers reject
#: (CDriver::InitializeNumerics "Invalid upwind scheme or not implemented";
#: LD2 in CConfig::SetOutput)
COMPRESSIBLE_BAD_SCHEMES = ("LD2", "SW", "AUSMPLUSM", "SCALAR_UPWIND", "BOUNDED_SCALAR",
                            "CONVECTIVE_TEMPLATE", "FDS", "UDS")
#: the only CONV_NUM_METHOD_FLOW values of the incompressible solvers
INC_DENSITY_SCHEMES = ("JST", "LAX-FRIEDRICH", "LD2", "FDS")
INC_PRESSURE_SCHEMES = ("CDS", "UDS")


def rule_inc_nondim(get: Getter, table: Any) -> list[Diagnostic]:
    """INC_NONDIM for an incompressible solver (CConfig.cpp:5607-5611): only
    INITIAL_VALUES, REFERENCE_VALUES or DIMENSIONAL; a FREESTREAM_* value is
    rejected ("Incompressible non-dim. scheme invalid") -> ``inc_nondim_value``.
    Other solvers (HEAT_EQUATION, EULER, ...) accept every value."""
    if _solver(get) not in INC_SOLVERS:
        return []
    value = _scalar(get, "INC_NONDIM", "INITIAL_VALUES")
    if value in ("INITIAL_VALUES", "REFERENCE_VALUES", "DIMENSIONAL"):
        return []
    return [_err("inc_nondim_value", f"INC_NONDIM= {value} with SOLVER= {_solver(get)}; SU2 stops "
                 "(\"Incompressible non-dim. scheme invalid\"). Use INITIAL_VALUES, "
                 "REFERENCE_VALUES or DIMENSIONAL", "INC_NONDIM")]


def rule_flow_scheme(get: Getter, table: Any) -> list[Diagnostic]:
    """CONV_NUM_METHOD_FLOW against the solver (CDriver::InitializeNumerics,
    measured by dry run; NEMO is not checkable on a stub mesh and is skipped).

    * EULER / NAVIER_STOKES / RANS: LD2, SW, AUSMPLUSM, SCALAR_UPWIND,
      BOUNDED_SCALAR, CONVECTIVE_TEMPLATE, FDS and UDS are rejected ->
      ``flow_scheme_solver``; AUSMPLUSUP / AUSMPLUSUP2 need MACH_NUMBER > 0
      (SU2's default is 0) -> ``ausmplusup_mach``.
    * INC_* (density based, SU2's default): only JST, LAX-FRIEDRICH, LD2, FDS.
    * INC_* with KIND_INCOMP_SYSTEM= PRESSURE_BASED: only CDS, UDS.
    An unset CONV_NUM_METHOD_FLOW is not checked here."""
    scheme = _scalar(get, "CONV_NUM_METHOD_FLOW", None)
    if scheme is None:
        return []
    solver = _solver(get)
    if solver in COMPRESSIBLE_SOLVERS:
        if scheme in COMPRESSIBLE_BAD_SCHEMES:
            return [_err("flow_scheme_solver", f"CONV_NUM_METHOD_FLOW= {scheme} is not available "
                         f"for SOLVER= {solver}; SU2 stops (\"Invalid upwind scheme or not "
                         "implemented\")", "CONV_NUM_METHOD_FLOW")]
        if scheme in ("AUSMPLUSUP", "AUSMPLUSUP2") and _num(get, "MACH_NUMBER", 0.0) <= 0.0:
            return [_err("ausmplusup_mach", f"CONV_NUM_METHOD_FLOW= {scheme} needs MACH_NUMBER > 0 "
                         "(a reference Mach number); SU2 stops", "MACH_NUMBER")]
        return []
    if solver in INC_SOLVERS:
        pressure = _scalar(get, "KIND_INCOMP_SYSTEM", "DENSITY_BASED") == "PRESSURE_BASED"
        allowed = INC_PRESSURE_SCHEMES if pressure else INC_DENSITY_SCHEMES
        if scheme not in allowed:
            kind = "pressure based" if pressure else "density based"
            return [_err("flow_scheme_solver", f"CONV_NUM_METHOD_FLOW= {scheme} is not available "
                         f"for the {kind} incompressible solver; use {', '.join(allowed)}",
                         "CONV_NUM_METHOD_FLOW")]
    return []


#: MESH_FORMAT values for which SU2 builds the mesh itself (CConfig: a
#: RECTANGLE is 2D, a BOX 3D)
GENERATED_MESH_NDIM = {"RECTANGLE": 2, "BOX": 3}


def rule_output_stl_dimension(get: Getter, table: Any, ndim: int | None) -> list[Diagnostic]:
    """OUTPUT_FILES with STL_ASCII needs a 3D mesh (CConfig.cpp:3803, "STL
    output only reasonable for 3D cases"). ``ndim`` is the mesh's NDIME as
    the caller read it (``None``: unknown); MESH_FORMAT RECTANGLE / BOX fix
    it. 2D -> error ``output_stl_dimension``; unknown -> the same code as a
    warning."""
    files = _items(get, "OUTPUT_FILES")
    if "STL_ASCII" not in files:
        return []
    ndim = GENERATED_MESH_NDIM.get(_scalar(get, "MESH_FORMAT", "SU2"), ndim)
    if ndim == 2:
        return [_err("output_stl_dimension", "OUTPUT_FILES: STL_ASCII needs a 3D mesh and this mesh "
                     "is 2D; SU2 stops (\"STL output only reasonable for 3D cases\")",
                     "OUTPUT_FILES")]
    if ndim is None:
        return [_diag("warning", "output_stl_dimension", "OUTPUT_FILES: STL_ASCII works only with a "
                      "3D mesh (SU2 stops on a 2D one); the mesh could not be read, so this was "
                      "not checked", "OUTPUT_FILES")]
    return []


# =====================================================================
# P8 round 2: the selector sweep (every allowed value of every selector
# of features.json under every solver family, SU2_CFD -d against
# Case.validate). Each rule mirrors a rejection or crash measured there;
# evidence in cross_key_rules_v8_6.md, section "P8 round 2".
# =====================================================================
FEM_SOLVERS = ("FEM_EULER", "FEM_NAVIER_STOKES", "FEM_LES", "FEM_RANS")
#: RIEMANN_SOLVER_FEM values the DG solver implements (others: "Riemann
#: solver not implemented")
FEM_RIEMANN_SOLVERS = ("ROE", "LAX-FRIEDRICH", "AUSM", "TURKEL_PREC", "HLLC", "MSW")
#: solvers whose verification solution SU2 reads (HEAT_EQUATION and
#: ELASTICITY accept and ignore KIND_VERIFICATION_SOLUTION)
VERIFICATION_SOLVERS = COMPRESSIBLE_SOLVERS + INC_SOLVERS + ("FEM_EULER", "FEM_NAVIER_STOKES",
                                                            "FEM_LES")
#: verification solution -> (solvers it needs, needs TIME_DOMAIN= YES)
VERIFICATION_NEEDS = {
    "INVISCID_VORTEX": (("EULER", "FEM_EULER"), True),
    "RINGLEB": (("EULER", "FEM_EULER"), False),
    "NS_UNIT_QUAD": (("NAVIER_STOKES", "FEM_NAVIER_STOKES"), False),
    "TAYLOR_GREEN_VORTEX": (("NAVIER_STOKES", "FEM_NAVIER_STOKES"), True),
    "MMS_NS_UNIT_QUAD": (("NAVIER_STOKES", "FEM_NAVIER_STOKES"), False),
    "MMS_NS_UNIT_QUAD_WALL_BC": (("NAVIER_STOKES", "FEM_NAVIER_STOKES"), False),
    "MMS_NS_TWO_HALF_CIRCLES": (("NAVIER_STOKES", "FEM_NAVIER_STOKES"), False),
    "MMS_NS_TWO_HALF_SPHERES": (("NAVIER_STOKES", "FEM_NAVIER_STOKES"), False),
    "MMS_INC_EULER": (("INC_EULER",), False),
    "MMS_INC_NS": (("INC_NAVIER_STOKES",), False),
    "INC_TAYLOR_GREEN_VORTEX": ((), False),   # "CIncTGVSolution not yet fully implemented/tested"
    "USER_DEFINED_SOLUTION": ((), False),     # "User must implement this function"
}
#: further values the verification classes demand, measured by dry run, in
#: the order SU2 checks them: solution -> ((key, SU2's default, needed), ...).
#: The chains of INVISCID_VORTEX and NS_UNIT_QUAD go on (free-stream
#: density, Prandtl number > 1e20); those later steps are not checked.
VERIFICATION_VALUES = {
    "INVISCID_VORTEX": (("FREESTREAM_PRESSURE", 101325.0, 1.0),),
    "NS_UNIT_QUAD": (("FLUID_MODEL", "STANDARD_AIR", "IDEAL_GAS"), ("GAMMA_VALUE", 1.4, 1.5),
                     ("VISCOSITY_MODEL", "SUTHERLAND", "CONSTANT_VISCOSITY")),
    "TAYLOR_GREEN_VORTEX": (("VISCOSITY_MODEL", "SUTHERLAND", "CONSTANT_VISCOSITY"),),
    "MMS_NS_UNIT_QUAD": (("VISCOSITY_MODEL", "SUTHERLAND", "CONSTANT_VISCOSITY"),),
}


def rule_fem_riemann(get: Getter, table: Any) -> list[Diagnostic]:
    """RIEMANN_SOLVER_FEM with a FEM solver: only ROE, LAX-FRIEDRICH, AUSM,
    TURKEL_PREC, HLLC and MSW are implemented; SU2 stops on the others
    ("Riemann solver not implemented") -> ``riemann_fem_value``. Other
    solvers ignore the key."""
    if _solver(get) not in FEM_SOLVERS:
        return []
    value = _scalar(get, "RIEMANN_SOLVER_FEM", "ROE")
    if value in FEM_RIEMANN_SOLVERS:
        return []
    return [_err("riemann_fem_value", f"RIEMANN_SOLVER_FEM= {value} is not implemented for the DG "
                 f"solver; use {', '.join(FEM_RIEMANN_SOLVERS)}", "RIEMANN_SOLVER_FEM")]


def rule_sa_options(get: Getter, table: Any) -> list[Diagnostic]:
    """SA_OPTIONS combinations (ParseSAOptions, option_structure.hpp:1330-1372),
    read whenever KIND_TURB_MODEL= SA is set, whatever the solver
    (CConfig.cpp:3856) -> ``sa_options_combination``:
    NEGATIVE with EDWARDS; and without EXPERIMENTAL, NEGATIVE without
    WITHFT2 or with BCM, EDWARDS with any other option, BCM with WITHFT2,
    QCR2000, COMPRESSIBILITY or ROTATION."""
    if _scalar(get, "KIND_TURB_MODEL", "NONE") != "SA":
        return []
    opts = set(_items(get, "SA_OPTIONS"))
    neg, edw = "NEGATIVE" in opts, "EDWARDS" in opts
    msg = None
    if neg and edw:
        msg = "NEGATIVE and EDWARDS are two versions of SA; choose one"
    elif "EXPERIMENTAL" not in opts:
        any_but_bc = bool(opts & {"WITHFT2", "QCR2000", "COMPRESSIBILITY", "ROTATION"})
        if neg and ("WITHFT2" not in opts or "BCM" in opts):
            msg = "NEGATIVE needs WITHFT2 and no BCM (a non-standard SA-neg)"
        elif edw and (any_but_bc or "BCM" in opts):
            msg = "EDWARDS takes no other option (a non-standard SA-noft2-Edwards)"
        elif not neg and not edw and "BCM" in opts and any_but_bc:
            msg = "BCM takes no WITHFT2, QCR2000, COMPRESSIBILITY or ROTATION (a non-standard SA-BCM)"
    if msg is None:
        return []
    return [_err("sa_options_combination", f"SA_OPTIONS: {msg}; SU2 stops unless EXPERIMENTAL is "
                 "added", "SA_OPTIONS")]


def rule_radiation_solver(get: Getter, table: Any) -> list[Diagnostic]:
    """RADIATION_MODEL= P1 runs only with the incompressible solvers: with
    EULER, NAVIER_STOKES, RANS, HEAT_EQUATION, FEM_* or ELASTICITY SU2_CFD
    crashes (access violation, rc 3221225477) -> ``radiation_solver``.
    NEMO is not checkable here and is not flagged."""
    model = _scalar(get, "RADIATION_MODEL", "NONE")
    solver = _solver(get)
    if model == "NONE" or solver in INC_SOLVERS + NEMO_SOLVERS + ("MULTIPHYSICS", "NONE"):
        return []
    return [_err("radiation_solver", f"RADIATION_MODEL= {model} works only with INC_EULER, "
                 f"INC_NAVIER_STOKES or INC_RANS; with SOLVER= {solver} SU2_CFD crashes",
                 "RADIATION_MODEL")]


def rule_species_sizes(get: Getter, table: Any) -> list[Diagnostic]:
    """Species transport (CConfig.cpp:6021-6066), with KIND_SCALAR_MODEL
    SPECIES_TRANSPORT or FLAMELET:

    * TIME_DISCRE_SPECIES other than EULER_IMPLICIT / EULER_EXPLICIT ->
      ``time_discre_scalar``;
    * the values per MARKER_WALL_SPECIES / MARKER_INLET_SPECIES marker and
      the clipping bounds must number len(SPECIES_INIT) ->
      ``species_input_size`` ("Make sure all species inputs have the same size")."""
    if _scalar(get, "KIND_SCALAR_MODEL", "NONE") not in ("SPECIES_TRANSPORT", "FLAMELET"):
        return []
    out: list[Diagnostic] = []
    ts = _scalar(get, "TIME_DISCRE_SPECIES", "EULER_IMPLICIT")
    if ts not in ("EULER_IMPLICIT", "EULER_EXPLICIT"):
        out.append(_err("time_discre_scalar", f"TIME_DISCRE_SPECIES= {ts}: only EULER_IMPLICIT and "
                        "EULER_EXPLICIT are implemented in the scalar solver; SU2 stops",
                        "TIME_DISCRE_SPECIES"))
    if _scalar(get, "KIND_SCALAR_MODEL", "NONE") != "SPECIES_TRANSPORT":
        return out
    n = _n(get, "SPECIES_INIT")
    sizes = []
    if _yes(get, "SPECIES_CLIPPING"):   # unset bounds: species_clipping_bounds reports them
        sizes += [(k, _n(get, k)) for k in ("SPECIES_CLIPPING_MIN", "SPECIES_CLIPPING_MAX")
                  if get(k) is not None]
    inlets = _items(get, "MARKER_INLET_SPECIES")
    if inlets:
        sizes.append(("MARKER_INLET_SPECIES", len(getattr(inlets[0], "values", ()))))
    walls = _items(get, "MARKER_WALL_SPECIES")
    if walls:
        sizes.append(("MARKER_WALL_SPECIES", len(getattr(walls[0], "species", ()))))
    for key, size in sizes:
        if size != n:
            out.append(_err("species_input_size", f"{key} has {size} species value(s) but "
                            f"SPECIES_INIT has {n}; SU2 stops (\"Make sure all species inputs "
                            "have the same size\")", key))
    return out


def rule_material_model(get: Getter, table: Any) -> list[Diagnostic]:
    """ELASTICITY material against the geometry -> ``material_geometry``.

    SU2's table (v8.4 CDriver.cpp:2263-2303; the v8.6 sweep of all 16
    MATERIAL_MODEL x MATERIAL_COMPRESSIBILITY x GEOMETRIC_CONDITIONS
    combinations gives the same, evidence ``gb1_sweep``):

    * SMALL_DEFORMATIONS: only LINEAR_ELASTIC, either compressibility
      ("Material model does not correspond to geometric conditions");
    * LARGE_DEFORMATIONS: LINEAR_ELASTIC stops (same message);
      NEO_HOOKEAN needs MATERIAL_COMPRESSIBILITY= COMPRESSIBLE, KNOWLES and
      IDEAL_DE need NEARLY_INCOMPRESSIBLE ("Material model not
      implemented"). SU2's default compressibility is COMPRESSIBLE
      (CConfig.cpp:2750)."""
    if _solver(get) != "ELASTICITY":
        return []
    model = _scalar(get, "MATERIAL_MODEL", "LINEAR_ELASTIC")
    geo = _scalar(get, "GEOMETRIC_CONDITIONS", "SMALL_DEFORMATIONS")
    comp = _scalar(get, "MATERIAL_COMPRESSIBILITY", "COMPRESSIBLE")
    if (model == "LINEAR_ELASTIC") != (geo == "SMALL_DEFORMATIONS"):
        return [_err("material_geometry", f"MATERIAL_MODEL= {model} does not go with "
                     f"GEOMETRIC_CONDITIONS= {geo} (LINEAR_ELASTIC needs SMALL_DEFORMATIONS, "
                     "the other models need LARGE_DEFORMATIONS); SU2 stops", "MATERIAL_MODEL")]
    need = {"NEO_HOOKEAN": "COMPRESSIBLE", "KNOWLES": "NEARLY_INCOMPRESSIBLE",
            "IDEAL_DE": "NEARLY_INCOMPRESSIBLE"}.get(model)
    if need is not None and comp != need:
        return [_err("material_geometry", f"MATERIAL_MODEL= {model} is only implemented with "
                     f"MATERIAL_COMPRESSIBILITY= {need}, not {comp}; SU2 stops "
                     "(\"Material model not implemented\")", "MATERIAL_COMPRESSIBILITY")]
    return []


def rule_p8_requirements(get: Getter, table: Any) -> list[Diagnostic]:
    """Single requirements found by the sweep, each an SU2 stop:

    * ``hb_period`` TIME_MARCHING= HARMONIC_BALANCE with HB_PERIOD unset or
      negative (SU2's default -1; CConfig.cpp:4783);
    * ``sgs_model_missing`` FEM_LES without a KIND_SGS_MODEL (CConfig.cpp:6934);
    * ``muscl_adjturb`` MUSCL_ADJTURB= YES, never supported (CConfig.cpp:5866);
    * ``fluid_model_solver`` SU2_NONEQ or MUTATIONPP with EULER,
      NAVIER_STOKES or RANS ("Unknown fluid model"); FLUID_CANTERA outside
      INC_NAVIER_STOKES / INC_RANS, without CANTERA_MECHANISM_FILE and
      CANTERA_PHASE_NAME, or without INC_DENSITY_MODEL= VARIABLE
      (CConfig.cpp:4459-4471);
    * ``inlet_profile_solver`` SPECIFIED_INLET_PROFILE= YES with
      HEAT_EQUATION, a FEM solver or ELASTICITY ("not implemented yet for
      this solver");
    * ``hybrid_rans_les_required`` STOCHASTIC_BACKSCATTER= YES or
      ENFORCE_LES= YES with RANS / INC_RANS and HYBRID_RANSLES= NONE."""
    solver = _solver(get)
    out: list[Diagnostic] = []
    if _scalar(get, "TIME_MARCHING", "NO") == "HARMONIC_BALANCE" and solver in COMPRESSIBLE_SOLVERS \
            and _num(get, "HB_PERIOD", -1.0) < 0:
        out.append(_err("hb_period", "TIME_MARCHING= HARMONIC_BALANCE needs HB_PERIOD >= 0 (SU2's "
                        "default is -1); SU2 stops (\"Not a valid value for time period\")",
                        "HB_PERIOD"))
    if solver == "FEM_LES" and _scalar(get, "KIND_SGS_MODEL", "NONE") == "NONE":
        out.append(_err("sgs_model_missing", "SOLVER= FEM_LES needs KIND_SGS_MODEL (IMPLICIT_LES, "
                        "SMAGORINSKY, WALE or VREMAN); SU2 stops (\"Subgrid Scale model not "
                        "specified\")", "KIND_SGS_MODEL"))
    if _yes(get, "MUSCL_ADJTURB"):
        out.append(_err("muscl_adjturb", "MUSCL_ADJTURB= YES is not supported; SU2 stops. Use "
                        "MUSCL_ADJTURB= NO", "MUSCL_ADJTURB"))
    fluid = _scalar(get, "FLUID_MODEL", "STANDARD_AIR")
    if fluid in NONEQ_FLUIDS and solver in COMPRESSIBLE_SOLVERS:
        out.append(_err("fluid_model_solver", f"FLUID_MODEL= {fluid} is a NEMO gas model; with "
                        f"SOLVER= {solver} SU2 stops", "FLUID_MODEL"))
    if fluid == "FLUID_CANTERA":
        if solver not in ("INC_NAVIER_STOKES", "INC_RANS"):
            out.append(_err("fluid_model_solver", "FLUID_CANTERA is only available for "
                            f"INC_NAVIER_STOKES or INC_RANS, not SOLVER= {solver}", "FLUID_MODEL"))
        else:
            missing = [k for k in ("CANTERA_MECHANISM_FILE", "CANTERA_PHASE_NAME") if get(k) is None]
            if missing:
                out.append(_err("fluid_model_solver", f"FLUID_CANTERA needs {' and '.join(missing)} "
                                "(no default); SU2 stops", missing[0]))
            if _scalar(get, "INC_DENSITY_MODEL", "CONSTANT") != "VARIABLE":
                out.append(_err("fluid_model_solver", "FLUID_CANTERA needs INC_DENSITY_MODEL= "
                                "VARIABLE; SU2 stops", "INC_DENSITY_MODEL"))
    if _yes(get, "SPECIFIED_INLET_PROFILE") and (solver in ("HEAT_EQUATION", "ELASTICITY")
                                                 or solver in FEM_SOLVERS):
        out.append(_err("inlet_profile_solver", f"SPECIFIED_INLET_PROFILE= YES is not implemented "
                        f"for SOLVER= {solver}; SU2 stops", "SPECIFIED_INLET_PROFILE"))
    if solver in ("RANS", "INC_RANS") and _scalar(get, "HYBRID_RANSLES", "NONE") == "NONE":
        for key in ("STOCHASTIC_BACKSCATTER", "ENFORCE_LES"):
            if _yes(get, key):
                out.append(_err("hybrid_rans_les_required", f"{key}= YES can only be used with a "
                                "hybrid RANS/LES model (HYBRID_RANSLES); SU2 stops "
                                "(CConfig.cpp:6901-6905)", key))
    return out


def rule_verification_solution(get: Getter, table: Any) -> list[Diagnostic]:
    """KIND_VERIFICATION_SOLUTION with a flow solver (HEAT_EQUATION and
    ELASTICITY ignore it) -> ``verification_solution``: the solver each
    solution needs, TIME_DOMAIN= YES for the two vortices, and the two
    solutions SU2 never runs (INC_TAYLOR_GREEN_VORTEX, USER_DEFINED_SOLUTION),
    then the values of VERIFICATION_VALUES. Not checked (listed in the
    evidence): the later steps of INVISCID_VORTEX and NS_UNIT_QUAD, and
    MMS_NS_UNIT_QUAD_WALL_BC / MMS_NS_TWO_HALF_CIRCLES / _SPHERES, which stop
    on "Sutherland must be selected" even with VISCOSITY_MODEL= SUTHERLAND."""
    value = _scalar(get, "KIND_VERIFICATION_SOLUTION", "NO_VERIFICATION_SOLUTION")
    solver = _solver(get)
    if value not in VERIFICATION_NEEDS or solver not in VERIFICATION_SOLVERS:
        return []
    solvers, unsteady = VERIFICATION_NEEDS[value]
    if not solvers:
        why = "SU2 v8.6 does not run it"
    elif solver not in solvers:
        why = f"it needs SOLVER= {' or '.join(solvers)}"
    elif unsteady and not _yes(get, "TIME_DOMAIN"):
        why = "it needs TIME_DOMAIN= YES (unsteady)"
    else:
        why = None
        for key, default, needed in VERIFICATION_VALUES.get(value, ()):
            same = (_num(get, key, default) == needed if isinstance(needed, float)
                    else _scalar(get, key, default) == needed)
            if not same:
                why = f"it needs {key}= {needed}"
                break
        if why is None:
            return []
    return [_err("verification_solution", f"KIND_VERIFICATION_SOLUTION= {value} with SOLVER= "
                 f"{solver}: {why}; SU2 stops", "KIND_VERIFICATION_SOLUTION")]


def rule_mesh_3d_only(get: Getter, table: Any, ndim: int | None) -> list[Diagnostic]:
    """Options SU2 v8.6 allows on 3D meshes only (2D -> error, mesh unknown
    -> warning): LM_OPTIONS= LM2015 with KIND_TRANS_MODEL= LM, whatever the
    solver (CConfig.cpp:3873) -> ``lm2015_dimension``; KIND_VERIFICATION_SOLUTION=
    MMS_NS_TWO_HALF_SPHERES -> ``verification_solution``;
    STOCHASTIC_BACKSCATTER= YES with a hybrid RANS/LES model (RANS,
    INC_RANS; CConfig.cpp:6861) -> ``backscatter_dimension``."""
    found = []
    if _solver(get) in ("RANS", "INC_RANS") and _scalar(get, "HYBRID_RANSLES", "NONE") != "NONE" \
            and _yes(get, "STOCHASTIC_BACKSCATTER"):
        found.append(("backscatter_dimension", "STOCHASTIC_BACKSCATTER",
                      "STOCHASTIC_BACKSCATTER= YES"))
    if _scalar(get, "KIND_TRANS_MODEL", "NONE") == "LM" and "LM2015" in _items(get, "LM_OPTIONS"):
        found.append(("lm2015_dimension", "LM_OPTIONS", "LM_OPTIONS= LM2015"))
    if _scalar(get, "KIND_VERIFICATION_SOLUTION", None) == "MMS_NS_TWO_HALF_SPHERES" \
            and _solver(get) in VERIFICATION_SOLVERS:
        found.append(("verification_solution", "KIND_VERIFICATION_SOLUTION",
                      "KIND_VERIFICATION_SOLUTION= MMS_NS_TWO_HALF_SPHERES"))
    ndim = GENERATED_MESH_NDIM.get(_scalar(get, "MESH_FORMAT", "SU2"), ndim)
    out = []
    for code, key, what in found:
        if ndim == 2:
            out.append(_err(code, f"{what} needs a 3D mesh and this mesh is 2D; SU2 stops", key))
        elif ndim is None:
            out.append(_diag("warning", code, f"{what} works only with a 3D mesh (SU2 stops on a "
                             "2D one); the mesh could not be read, so this was not checked", key))
    return out


RULES: tuple[Callable[[Getter, Any], list[Diagnostic]], ...] = (
    rule_dv_param,
    rule_dv_value_count,
    rule_dv_later_tools,
    rule_ffd_degree,
    rule_material_list_count,
    rule_objective_counts,
    rule_ref_origin_moment,
    rule_inc_bc_types,
    rule_cfl_adapt_param,
    rule_inlet_turbulent_count,
    rule_cht_contact_resistance,
    rule_fluid_mixture_species_count,
    rule_opt_objective_monitoring,
    rule_solver_models,
    rule_wall_functions,
    rule_incompressible,
    rule_fluid_model,
    rule_time_domain,
    rule_pressure_based,
    rule_grid_movement,
    rule_numerics,
    rule_streamwise_periodic,
    rule_objective_kinds,
    rule_species,
    rule_misc_requirements,
    rule_multizone_layout,
    rule_inc_nondim,
    rule_flow_scheme,
    rule_fem_riemann,
    rule_sa_options,
    rule_radiation_solver,
    rule_species_sizes,
    rule_material_model,
    rule_p8_requirements,
    rule_verification_solution,
)

#: rules that also need the mesh dimension: ``rule(get, table, ndim)``
MESH_RULES: tuple[Callable[[Getter, Any, "int | None"], list[Diagnostic]], ...] = (
    rule_output_stl_dimension,
    rule_mesh_3d_only,
)

CODES: tuple[str, ...] = (
    "dv_kind_missing", "dv_param_group_count", "dv_param_size", "dv_param_value",
    "dv_value_count", "ffd_degree_missing", "ffd_degree_count", "material_list_count",
    "objective_marker_count", "objective_weight_count", "ref_origin_moment_count",
    "inc_inlet_type_count", "inc_inlet_type_value", "inc_outlet_type_count",
    "inc_outlet_type_value", "cfl_adapt_param", "inlet_turbulent_count",
    "cht_contact_resistance_count", "cht_contact_resistance_value",
    "fluid_mixture_species_count", "opt_objective_monitoring",
    # review 2 (D2): CConfig::SetPostprocessing compatibility checks
    "turb_model_laminar", "turb_model_none", "trans_model_without_turb", "euler_viscous_wall",
    "sst_compressibility_inc", "nemo_turb_model", "wall_function_solver",
    "wall_function_roughness", "wall_roughness_marker", "inc_fixed_cl", "inc_cht_energy",
    "inc_euler_density", "inc_sutherland_fluid", "inc_poly_coeffs", "inc_units",
    "fluid_mixture_models", "us_units", "nemo_transport_model", "nicf_scheme", "nicf_boundary",
    "boussinesq_body_force", "variable_density_fluid", "inc_init_option",
    "fluid_model_compressible", "polynomial_compressible", "time_marching_domain",
    "iter_unsteady", "time_step_value", "overwrite_unsteady", "harmonic_balance_solver",
    "cfl_adapt_solver", "pressure_based_option", "surface_movement_count", "steady_motion_kind",
    "motion_param_count", "centered_muscl", "centered_grad_recon", "streamwise_periodic",
    "objective_first_only", "custom_objfunc_missing", "pressure_drop_analyze", "species_solver",
    "species_multigrid", "species_objective_analyze", "species_clipping_bounds",
    "diffusivity_constant_missing", "lewis_number_count", "giles_without_turbo",
    "reynolds_missing", "fixed_cl_aoa_limit", "turb_fixed_values_domain",
    # leftover gaps L1, L2 (CConfig::SetnZone)
    "config_list_missing", "zone_interface_odd",
    # P8 strict write (p8_schema_checks_v8_6.md)
    "inc_nondim_value", "flow_scheme_solver", "ausmplusup_mach", "output_stl_dimension",
    # P8 round 2: the selector sweep
    "riemann_fem_value", "sa_options_combination", "radiation_solver", "time_discre_scalar",
    "species_input_size", "material_geometry", "hb_period", "sgs_model_missing", "muscl_adjturb",
    "fluid_model_solver", "inlet_profile_solver", "verification_solution", "lm2015_dimension",
    "hybrid_rans_les_required", "backscatter_dimension",
    # P9 GB2: keys only a later tool needs (warnings)
    "dv_value_missing",
)


def check_cross_keys(get_typed: Getter, table: Any, *, ndim: int | None = None) -> list[Diagnostic]:
    """Every cross-key diagnostic for one config. ``ndim`` is the NDIME of
    the config's mesh when the caller could read it (``None``: unknown)."""
    out: list[Diagnostic] = []
    for rule in RULES:
        out.extend(rule(get_typed, table))
    for mesh_rule in MESH_RULES:
        out.extend(mesh_rule(get_typed, table, ndim))
    return out


def typed_getter(doc: Any, table: Any) -> Getter:
    """``get_typed`` for a ``CfgDocument``: decodes the first entry of a key
    with its codec. Unknown keys and keys without a codec give ``None``;
    a value that does not decode gives :class:`Undecoded`."""
    cache: dict[str, Any] = {}

    def get(key: str) -> Any:
        key = key.upper()
        if key in cache:
            return cache[key]
        value = None
        entry = doc.entry(key) if key in set(doc.keys()) else None
        if entry is not None and table.has(key):
            spec = table.get(key)
            codec = codec_for(spec)
            if codec is not None:
                try:
                    value = codec.decode(entry.value_text, spec)
                except CodecError:
                    try:
                        value = Undecoded(tokenize_value(entry.value_text))
                    except TokenizeError:
                        value = Undecoded()
        cache[key] = value
        return value

    return get


__all__ = ["check_cross_keys", "typed_getter", "Undecoded", "RULES", "MESH_RULES", "CODES"]
