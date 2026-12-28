"""Units of SU2 Point, Surface, Volume and function report values.

The run that wrote the result decides, see run_units. Time steps, zones and runs in
US units are covered. An unknown run gives no unit and a note. Values of a scaled run are
multiplied by their reference, see scaled_results."""

from copy import deepcopy
import math

from . import scaled_results
from .operating import energy
from .quantity_flow_units import verified_case
from .run_units import AVERAGED, FLOW, NOT_PROVEN, SCALED, US, RunCase, Unknown, field_unit, run_of, system
from .quantity_point import resolve_field

# SU2 8.6.0 writes these solver values without scaling. A dimensional run has
# reference values of 1, so they are SI. CFlowCompOutput.cpp 219-263 and 324-360,
# CFlowIncOutput.cpp 334-366 and 439-472, CFlowOutput.cpp 1361-1371 and 1656-1722.
# Turb_Kin_Energy and Omega are the primitive SST variables (CTurbSSTSolver.cpp 124-130).
PRIMITIVES = {
    "Pressure": "Pa", "Density": "kg/m³", "Velocity": "m/s", "Temperature": "K",
    "Momentum": "kg/(m²·s)", "Energy": "J/m³", "Enthalpy": "J/kg",
    "Laminar_Viscosity": "Pa·s", "Eddy_Viscosity": "Pa·s",
    "Heat_Capacity": "J/(kg·K)", "Thermal_Conductivity": "W/(m·K)", "Heat_Flux": "W/m²",
    "Nu_Tilde": "m²/s", "Turb_Kin_Energy": "m²/s²", "Omega": "1/s", "Wall_Distance": "m",
    "Vorticity": "1/s", "Q_Criterion": "1/s²", "Delta_Time": "s", "Turb_Delta_Time": "s",
}
VECTORS = {"Velocity", "Momentum"}
THERMAL = {"Temperature", "Heat_Flux"}
FUNCTIONS = {
    "Q": "1/s²", "pressure_total": "Pa", "vorticity": "1/s", "wallHeatFlux": "W/m²",
    "wallShearStress": "Pa", "heatTransferCoeff": "W/(m²·K)",
}
SAME_UNIT = {
    "average",
    "weightedAverage",
    "volumeAverage",
    "weightedVolumeAverage",
    "minimum",
    "maximum",
    "minimumLocation",
    "maximumLocation",
    "minimumMagnitude",
    "maximumMagnitude",
    "stdDev",
}


# Integrals over (volume, area per unit depth).
_OVER_VOLUME = {"Pa": ("Pa·m³", "Pa·m²"), "kg/m³": ("kg", "kg/m"),
                "psf": ("psf·ft³", "psf·ft²"), "slug/ft³": ("slug", "slug/ft")}
_FUNCTION_ARRAYS = {"Q": "Q_Criterion", "vorticity": "Vorticity", "wallHeatFlux": "Heat_Flux"}


class Unit(str):
    """A unit with what the stored number is multiplied by. Plain text has 1."""
    factor = 1.0

    def __new__(cls, text, factor=1.0):
        unit = super().__new__(cls, text)
        unit.factor = factor
        return unit


def _like(unit, source):
    """The factor of ``source`` on the unit of its integral."""
    factor = getattr(source, "factor", 1.0)
    return Unit(unit, factor) if unit and factor != 1.0 else unit


def _settings(window, region=None, notes=None):
    """The checked steady SI job, else the run that wrote the result, else None and a note."""
    case = verified_case(window)
    if case is not None:
        return case
    try:
        run = run_of(window, region)
        case = RunCase(run.case.source, run.case.scope)
        case.run, case.dimension = run, scaled_results.dimension(window)
        return case
    except Unknown as exc:
        _reason(notes, str(exc))
        return None


def _reason(notes, text):
    if notes is not None and text != NOT_PROVEN and text not in notes:
        notes.append(text)


def _length(case):
    return "ft" if isinstance(case, RunCase) and str(case.value("SYSTEM_MEASUREMENTS")) == US else "m"


def _recorded(case, name, notes):
    try:
        return field_unit(case, name)
    except Unknown as exc:
        why = str(exc)
        if system(case) == SCALED and getattr(case, "run", None) is not None:
            try:
                found = scaled_results.of_run(case.run, case.dimension, name)
                _reason(notes, found.note)
                if found.unit != found.stored:
                    return Unit(found.unit, found.factor)
                return ""       # the stored numbers are shown, and the note says what they are
            except Unknown as other:
                why = str(other)
        _reason(notes, why)
        return ""


def scaled(result, series, uniform=False, profile=False):
    """The rows of a time table as the values of the result are shown. ``uniform``: every column is the same value of
    another surface. ``profile``: the columns are those of the result, after the time."""
    factors = getattr(result, "_su2_factors", None)
    if not factors:
        return series
    out = []
    for row in series:
        row = list(row)
        if uniform:
            columns = dict.fromkeys(range(1, len(row)), next(iter(factors.values())))
        elif profile:
            columns = {j + 1: factor for (_, j), factor in factors.items()}
        else:
            columns = {len(row) - len(result.rows) + i: factor for (i, _), factor in factors.items()}
        for j, factor in columns.items():
            if isinstance(row[j], (float, int)):
                row[j] *= factor
        out.append(row)
    return out


def row_units(result):
    """One unit per value row, for the columns of the time table."""
    units = [""] * len(result.rows)
    for i, _, unit, _ in getattr(result, "_su2_measures", ()):
        units[i] = unit
    return units


def _primitive(case, grid, token, notes=None):
    array, component, _ = resolve_field(grid, token)
    name = array.GetName()
    # 2D vorticity is a scalar, 3D vorticity a vector.
    if name != "Vorticity" and (name in VECTORS | {"MeanVelocity"}) != (component is not None):
        return ""
    if isinstance(case, RunCase):
        return _recorded(case, name, notes)
    if name in AVERAGED:
        return _recorded(RunCase(case), name, notes)
    if name in THERMAL and case.get("SOLVER").value.startswith("INC_"):
        if not energy(case)[0] or case.get("WEAKLY_COUPLED_HEAT_EQUATION").value:
            return ""
    return PRIMITIVES.get(name, "")


def _reduced(unit, operation, physical):
    if operation in SAME_UNIT:
        return unit
    if operation == "volumeIntegral" and unit in _OVER_VOLUME:
        return _like(_OVER_VOLUME[unit][not physical], unit)
    return ""


def _present(qc, result, measures, labels, summary, mixed):
    factors = {(i, j): unit.factor for i, j, unit, _ in measures if getattr(unit, "factor", 1.0) != 1.0}
    if factors:
        result._su2_factors = factors
        result.rows = [list(row) for row in result.rows]        # the caller may keep them for its time table
        for (i, j), factor in factors.items():
            if isinstance(result.rows[i][j], (float, int)):
                result.rows[i][j] *= factor
    measures = [(i, j, str(unit), delta) for i, j, unit, delta in measures]
    result._su2_measures = measures
    result._su2_format = (labels, summary, mixed)
    parts = []
    for i, j, unit, delta in measures:
        if mixed:
            result.rows[i][0] = labels[i] + (f" [{unit}]" if unit else "")
        else:
            result.units[j] = unit
        if i in summary and j == 1:
            value = result.rows[i][j]
            rendered = "undefined" if value is None else qc.fmt(value) + (f" {unit}" if unit else "")
            parts.append(f"{labels[i]} = {rendered}")
    if parts:
        result.lastValue = " · ".join(parts)


def _note(result, units, case, arrays=None):
    result.notes.append("Field units from the settings of the run that wrote this result."
                        if isinstance(case, RunCase) else
                        "Field units verified against the matching steady job.")
    if {"Pa", "psf"} & set(units) and (arrays is None or any("Pressure" in a for a in arrays)):
        result.notes.append("Pressure is shown as the solver wrote it. No reference pressure is added.")
    if any(delta and unit == "K" for _, _, unit, delta in result._su2_measures):
        result.notes.append("Temperature deviations use interval scales without an absolute offset.")


def point(qc, window, result, grid, tokens, region=None):
    case = _settings(window, region, result.notes)
    if case is None:
        return
    units = [_primitive(case, grid, t, result.notes) for t in tokens]
    if not any(units):
        return
    measures = [(i, 1, unit, False) for i, unit in enumerate(units)]
    labels = [row[0] for row in result.rows]
    _present(qc, result, measures, labels, (0, 1), len(set(units)) > 1)
    _note(result, units, case)


def function(qc, window, result, grid, key, tokens, region=None):
    """Each field gives a minimum and a maximum row. Field Min/Max adds a point ID and X, Y, Z for both."""
    case = _settings(window, region, result.notes)
    if case is None:
        return
    if tokens and tokens != ["p"]:
        fields = [_primitive(case, grid, t, result.notes) for t in tokens]
    elif isinstance(case, RunCase):
        fields = [_recorded(case, _FUNCTION_ARRAYS[key], result.notes) if key in _FUNCTION_ARRAYS else ""]
    else:
        fields = [FUNCTIONS.get(key, "")]
        if key == "wallHeatFlux" and not _primitive(case, grid, "SU2:Heat_Flux:"):
            fields = [""]
    if not any(fields):
        return
    located = ["", *[_length(case)] * 3] * 2 if key == "fieldMinMax" else []
    units = [u for unit in fields for u in [unit, unit, *located]]
    if len(units) != len(result.rows):
        raise ValueError("The function rows do not match their fields.")
    measures = [(i, 1, unit, False) for i, unit in enumerate(units)]
    _present(qc, result, measures, [row[0] for row in result.rows], (0, 1), len(set(units)) > 1)
    _note(result, fields, case)


def columns(qc, window, result, grid, leading, tokens, region=None):
    """Profiles carry one unit per column. Cell arrays and unknown fields stay without one.

    The mesh keeps its length unit in every reference mode. The age along a line is a
    length divided by the solution velocity, so it is in seconds only for a dimensional run."""
    case = _settings(window, region, result.notes)
    if case is None:
        return
    recorded = isinstance(case, RunCase)
    timed = not recorded or (system(case) != SCALED and str(case.value("SOLVER")) in FLOW)
    second = "s" if timed else ""
    if not timed and getattr(case, "run", None) is not None and str(case.value("SOLVER")) in FLOW:
        found = scaled_results.answer(case.run, case.dimension, "s")
        second = Unit("s", found.factor) if found.unit == "s" else ""
    leading = [{"m": _length(case), "s": second}.get(unit, unit) for unit in leading]
    fields = []
    for token in tokens:
        if token in ("U", "Velocity", "SU2:Velocity:"):  # Streamlines write three component columns.
            fields += [_recorded(case, "Velocity", result.notes) if recorded else "m/s"] * 3
        else:
            cell = token.startswith(("SU2Cell:", "su2:cell:"))
            fields.append("" if cell else _primitive(case, grid, token, result.notes))
    units = [*leading, *fields]
    if len(units) != len(result.headers):
        raise ValueError("The profile columns do not match their fields.")
    measures = [(i, j, unit, False) for i in range(len(result.rows)) for j, unit in enumerate(units) if unit]
    _present(qc, result, measures, [], (), False)
    if any(fields):
        _note(result, fields, case)


def surface(qc, window, result, grid, token, operation, label, region=None, totalled=True):
    """Select numeric rows explicitly so marker text cannot set conversion rules."""
    if operation not in SAME_UNIT | {
        "areaWeightedAverage", "massWeightedAverage", "absMassWeightedAverage",
        "weightedAreaAverage", "areaNormalAverage", "Integral",
    }:
        return
    case = _settings(window, region, result.notes)
    if case is None:
        return
    if operation == "areaNormalAverage":
        from urllib.parse import quote
        token = token + "MAGNITUDE" if token.startswith("SU2:") else f"SU2:{quote(token, safe='')}:MAGNITUDE"
    source = _primitive(case, grid, token, result.notes)
    if not source:
        return
    unit = source
    if operation == "Integral":
        over_area = {"Pa": ("N", "N/m"), "psf": ("lbf", "lbf/ft"), "W/m²": ("W", "W/m")}
        if source not in over_area:
            return
        from .quantity_flux import _zone
        planar = _zone(window, region).ndime == 2 and not case.get("AXISYMMETRIC").value
        unit = _like(over_area[source][planar], source)
        from .field_names import integral
        array = resolve_field(grid, token)[0].GetName()
        label = "Scalar " + integral(array, getattr(case, "case", case)).replace("Integral of ", "area integral of ")
        if source != "W/m²":
            result.notes.append("This scalar integral includes no normal projection or viscous traction.")
    elif operation == "stdDev":
        label = "Standard deviation of " + label
    last = len(result.rows) - 1
    drops = getattr(result, "deltaRows", set())
    if last in drops:
        label = "Drop in " + label
    measures = [
        (i, 1, unit, operation == "stdDev" or i in drops)
        for i, row in enumerate(result.rows) if isinstance(row[1], (float, int))
    ]
    _present(qc, result, measures, [label] * len(result.rows), (last,) if totalled else (), False)
    _note(result, [source], case, [resolve_field(grid, token)[0].GetName()])


def volume(qc, window, result, grid, token, operation, cell, basis, label, selection=None, region=None):
    if cell:
        return
    case = verified_case(window)
    case = case or _settings(window, region, result.notes)
    if case is None:
        return
    source = _primitive(case, grid, token, result.notes)
    if not source:
        return
    physical = basis != "area"
    unit = _reduced(source, operation, physical)
    if selection is None:
        if not unit:
            return
        if operation == "volumeIntegral":
            if source in ("Pa", "psf"):
                from .field_names import integral
                label = integral(resolve_field(grid, token)[0].GetName()) + ("" if physical else " per unit depth")
            else:
                label = "Total mass" if physical else "Mass per unit depth"
        elif operation == "stdDev":
            label = "Standard deviation of " + label
        measures = [(0, 1, unit, operation == "stdDev")]
        if len(result.headers) > 2:
            measures.extend((0, i, _length(case), False) for i in (2, 3, 4))
        _present(qc, result, measures, [label], (0,), False)
    else:
        labels, units, index = selection
        units = units.copy()
        units[5] = source
        units[6] = _reduced(source, "volumeIntegral", physical)
        units[index] = unit or units[index]
        measures = [(i, 1, u, i == index and operation == "stdDev") for i, u in enumerate(units)]
        _present(qc, result, measures, labels, (index,), True)
    _note(result, [source], case, [resolve_field(grid, token)[0].GetName()])


def convert(qc, native, target):
    from su2flow_ui.services.results_api._quantity_p4 import convertValue, unitFamily

    family = unitFamily(target)
    if not family or not any(u == family for _, _, u, _ in native._su2_measures):
        raise qc.QuantityRefusal("Choose a matching field unit.")
    out = deepcopy(native)
    out.si = native
    out.displayUnit = target
    converted = []
    for i, j, u, delta in native._su2_measures:
        if u == family:
            value = convertValue(native.rows[i][j], u, target, delta)
            if value is not None and not math.isfinite(value):
                raise qc.QuantityRefusal("The field value exceeds the display range.")
            out.rows[i][j] = value
            u = target
        converted.append((i, j, u, delta))
    spread = all(delta for _, _, u, delta in native._su2_measures if u == family)
    differences = {i for i, _, _, delta in native._su2_measures if delta}
    first = len(native.seriesUnits) - len(native.rows)     # the series column of the first row
    for j, u in enumerate(native.seriesUnits):
        if u != family:
            continue
        # A difference or a spread in K has no offset, like its row in the table.
        delta = spread or j - first in differences
        for row in out.series:
            row[j] = convertValue(row[j], u, target, delta)
            if row[j] is not None and not math.isfinite(row[j]):
                raise qc.QuantityRefusal("The field value exceeds the display range.")
        out.seriesUnits[j] = target
    _present(qc, out, converted, *native._su2_format)
    return out
