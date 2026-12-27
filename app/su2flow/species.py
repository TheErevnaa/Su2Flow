"""Checked nonreacting transport for direct single-zone SU2 flow cases."""

import math
import re
from .species_inlets import WALLS, uniform_inlets, wrong_counts

MODEL = "KIND_SCALAR_MODEL"
SPECIES = "SPECIES_TRANSPORT"
DIFF = "DIFFUSIVITY_MODEL"
COEFFICIENT = {
    "CONSTANT_DIFFUSIVITY": "DIFFUSIVITY_CONSTANT",
    "CONSTANT_SCHMIDT": "SCHMIDT_NUMBER_LAMINAR",
}
TURBULENT = "SCHMIDT_NUMBER_TURBULENT"
INITIAL = "SPECIES_INIT"
INLETS = "MARKER_INLET_SPECIES"


def number(text, label, *, positive=False):
    text = str(text).strip()
    if not re.fullmatch(
        r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", text
    ) or not math.isfinite(float(text)):
        raise ValueError(f"{label} requires one finite decimal number.")
    value = float(text)
    if positive and value <= 0:
        raise ValueError(f"{label} must be positive.")
    return value


def fractions(values, label):
    # SU2 only warns about fractions outside 0 to 1 or a sum above 1 (CConfig.cpp 6046-6048). See value_ranges.
    values = [number(x, label) for x in values]
    if not 1 <= len(values) <= 20:
        raise ValueError("Use between 1 and 20 transported species.")
    if not math.isfinite(sum(values)):
        raise ValueError(f"{label} exceeds the numerical range.")
    return values


def read(case):
    get = lambda key: case.get(key).value
    solver = get("SOLVER")
    incompressible = (solver in ("INC_NAVIER_STOKES", "INC_RANS")
                      and get("FLUID_MODEL") == "CONSTANT_DENSITY"
                      and get("INC_DENSITY_MODEL") == "CONSTANT")
    mixture = (solver in ("INC_NAVIER_STOKES", "INC_RANS")
               and get("FLUID_MODEL") == "FLUID_MIXTURE"
               and get("INC_DENSITY_MODEL") == "VARIABLE")
    compressible = (solver in ("NAVIER_STOKES", "RANS")
                    and get("FLUID_MODEL") in ("STANDARD_AIR", "IDEAL_GAS"))
    if (
        case.zone_scopes()
        or not (incompressible or compressible or mixture)
        or get("SYSTEM_MEASUREMENTS") != "SI"
        or get("MATH_PROBLEM") != "DIRECT"
    ):
        raise ValueError(
            "Choose direct single-zone SI Navier–Stokes or RANS with standard air, ideal gas, "
            "constant-density incompressible flow or a variable-density species mixture. "
            "Use More settings for other cases."
        )
    if (
        get(MODEL) not in ("NONE", SPECIES)
        or get(DIFF) not in COEFFICIENT
        or get("MARKER_WALL_SPECIES")
        or get("SPECIFIED_INLET_PROFILE")
    ):
        raise ValueError(
            "Edit chemistry, other diffusion models, wall species or inlet profiles under More settings."
        )
    markers = list(uniform_inlets(case))
    rows = get(INLETS) or ()
    supplied = {r.marker: r.values for r in rows}
    initial = get(INITIAL) or ()
    if len(set(markers)) != len(markers) or len(supplied) != len(rows) or set(supplied) - set(markers):
        raise ValueError("Resolve duplicate or unmatched inlets under More settings.")
    if len(initial) > 20 or any(len(values) != len(initial) for values in supplied.values()):
        raise ValueError("Check the initial and inlet species counts under More settings.")
    if get("SPECIES_CLIPPING"):
        for key in ("SPECIES_CLIPPING_MIN", "SPECIES_CLIPPING_MAX"):
            if not initial or not case.is_set(key, "master") or len(get(key) or ()) != len(initial):
                raise ValueError(
                    "Set one clipping minimum and maximum per transported species under More settings."
                )
    return initial, markers, supplied


def edits(case, enabled, initial, inlets, model, coefficient, turbulent):
    previous, markers, supplied = read(case)
    changes = []

    def change(key, value):
        changes.append(dict(key=key, value=value))

    target = SPECIES if enabled else "NONE"
    if target != case.get(MODEL).value:
        change(MODEL, target)
    if not enabled:
        return changes
    values = fractions(initial, INITIAL)
    if previous and len(values) != len(previous):
        raise ValueError("Change existing species counts and related lists together under More settings.")
    if tuple(values) != previous:
        change(INITIAL, values)
    if set(markers) != set(inlets):
        raise ValueError("Supply every inlet once.")
    rows = []
    for marker in markers:
        parts = fractions(inlets[marker], marker)
        if len(parts) != len(values):
            raise ValueError(f"{marker} needs one fraction per transported species.")
        rows.append(dict(marker=marker, values=parts))
    if any(tuple(row["values"]) != supplied.get(row["marker"]) for row in rows):
        change(INLETS, rows)
    if model not in COEFFICIENT:
        raise ValueError("Select constant diffusivity or constant Schmidt number.")
    if case.get(DIFF).value != model:
        change(DIFF, model)

    def coefficient_value(key, text):
        value = number(text, key)
        # A default that was not typed is written only when this turns species transport on.
        if value != case.get(key).value or (not case.is_set(key, "master") and case.get(MODEL).value != SPECIES):
            change(key, value)

    coefficient_value(COEFFICIENT[model], coefficient)
    if case.get("SOLVER").value in ("INC_RANS", "RANS"):
        coefficient_value(TURBULENT, turbulent)
    return changes


BOUNDS = ("SPECIES_CLIPPING_MIN", "SPECIES_CLIPPING_MAX")
EDIT_KEYS = {INITIAL, INLETS, WALLS, *BOUNDS, "SPECIES_CLIPPING", DIFF, *COEFFICIENT.values(), TURBULENT, MODEL}


def input_issues(case, scope):
    """Check decoded values without applying mass-fraction rules to flamelet scalars."""
    from core.su2model import Diagnostic
    def get(key):
        return case.get(key, scope).value

    def error(key, message):
        return Diagnostic("error", "species_input_invalid", message, key=key, scope=scope)

    if get(MODEL) != SPECIES:
        return
    initial = get(INITIAL)
    count = len(initial) if isinstance(initial, (list, tuple)) else 0

    def composition(key, name, values):
        if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= 20:
            return error(key, f"{name} needs 1 to 20 transported mass fractions.")
        for i, value in enumerate(values):
            if not isinstance(value, (int, float)) or not math.isfinite(value):
                return error(key, f"{name} Y_{i} needs a finite number.")
        if key == INLETS and count and len(values) != count:
            return error(key, f"{name} needs {count} fractions in SPECIES_INIT order.")

    issue = composition(INITIAL, "Initial mixture", initial)
    if issue:
        yield issue
    if not get("SPECIFIED_INLET_PROFILE"):
        rows = get(INLETS)
        seen = set()
        required = set(uniform_inlets(case,scope))
        for row in rows if isinstance(rows, (list,tuple)) else ():
            marker = getattr(row, "marker", None)
            if not marker or marker in seen:
                yield error(INLETS, "Supply one composition per inlet.")
                break
            seen.add(marker)
            if marker not in required:
                yield error(INLETS, f"{marker} is not a uniform species inlet in this scope.")
            issue = composition(INLETS, marker, getattr(row, "values", None))
            if issue:
                yield issue
    if get("SPECIES_CLIPPING"):
        low, high = map(get, BOUNDS)
        for key, values in zip(BOUNDS, (low, high)):
            if values is None:
                continue  # Missing pairs are reported by the generator.
            if not isinstance(values, (list,tuple)) or len(values) != count:
                yield error(key, f"Supply {count} clipping values in SPECIES_INIT order.")
                break
            if any(not isinstance(x, (int,float)) or not math.isfinite(x) for x in values):
                yield error(key, "Supply finite clipping values.")
                break
        else:
            if low is not None and high is not None:
                for i, (a,b) in enumerate(zip(low,high)):
                    if a > b:
                        yield error(BOUNDS[0], f"Y_{i} clipping minimum exceeds its maximum.")
    keys = [COEFFICIENT.get(get(DIFF))]
    if get("SOLVER") in ("INC_RANS", "RANS"):
        keys.append(TURBULENT)
    for key in keys:
        if key and case.is_set(key, scope):
            value = get(key)
            if not isinstance(value, (float,int)) or not math.isfinite(value):
                yield error(key, f"Enter a finite {key}.")


def check_edits(case, fields):
    """Validate the final transaction, allowing unrelated edits and raw repair."""
    targets = {}
    typed = {(row.get("scope", "master"), row["key"].upper()) for row in fields if not row.get("raw")}
    for scope in {scope for scope, key in typed if key in (INLETS, WALLS)}:
        for issue in wrong_counts(case, scope):
            if (scope, issue.key) in typed:
                exc = ValueError(f"{issue.key} / {issue.message}")
                exc.key, exc.scope = issue.key, scope
                raise exc
    for row in fields:
        key = row["key"].upper()
        if key in EDIT_KEYS and not row.get("raw"):
            targets.setdefault(row.get("scope", "master"), set()).add(key)
    for scope, keys in targets.items():
        if INITIAL in keys:
            keys.update((INLETS, *BOUNDS))
        if "SPECIES_CLIPPING" in keys or keys.intersection(BOUNDS):
            keys.update(BOUNDS)
        if DIFF in keys:
            keys.update(COEFFICIENT.values())
        for issue in input_issues(case, scope):
            if issue.key == INITIAL and case.get(INITIAL, scope).value is None and INITIAL not in keys:
                # Allow staged activation. Validation still reports the missing initial mixture.
                continue
            if issue.key in keys or MODEL in keys:
                exc = ValueError(f"{issue.key} / {issue.message}")
                exc.key, exc.scope = issue.key, scope
                raise exc


def transport_notice(case, scope):
    from core.su2model import Diagnostic
    def get(key):
        return case.get(key, scope).value
    if (get(MODEL) == SPECIES and get(DIFF) == "CONSTANT_SCHMIDT"
            and get("SOLVER") in ("NAVIER_STOKES", "RANS")
            and get("FLUID_MODEL") in ("IDEAL_GAS", "STANDARD_AIR")):
        return Diagnostic("warning", "species_schmidt_review",
                          "In channel tests, constant Schmidt gave uniform Diffusivity_i "
                          "despite varying density. The solver uses these values in species transport, "
                          "so mass fractions may be affected. Check the volume output before relying on them.",
                          key=DIFF, scope=scope)
