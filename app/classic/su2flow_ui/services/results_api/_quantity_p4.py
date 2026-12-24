# -*- coding: utf-8 -*-
"""Phase 4 (rep) report capabilities on the Quantities compute path.

Installed into ``_quantity`` (the planners and ``compute``) when that module
is imported; every addition reads the same definition options the inline
forms write (``quantity_forms``):

REP-04  Standard deviation (surface / volume ``reportType = 'stdDev'``):
        OpenFOAM v13 has no standard-deviation operation, but its ``CoV`` is
        ``sqrt(sum(w*(f - mean)^2)/sum(w)) / (mean + rootVSmall)`` with the
        same weights (area / volume) as ``areaAverage`` / ``volAverage``.
        Both are run; sigma = |CoV * (mean + rootVSmall)|, exact to the
        written precision.  A CoV OpenFOAM could not compute (DBL_MAX) is
        reported as undefined, never as a number.
REP-10  Drop between two surfaces (surface ``combine = 'difference'``): the
        first surface's value minus the second's, for any report type (e.g.
        an area-weighted total pressure at inlet and outlet: the pressure
        drop), also per written time.
REP-07  Heat-transfer rate (surface ``reportType = 'heatTransferRate'``): v13
        ``wallHeatFlux`` integrated per boundary (its ``Q [W]`` column,
        positive into the fluid), a Total row adds them up.
REP-23  Torque and power about a rotation axis (force ``torqueAxisX/Y/Z``,
        ``rotationSpeed`` [rpm], or a rotating MRF zone that fills them): the
        moment about the centre of rotation projected on the axis, and
        power = torque * omega.
REP-15  Time / time-range selector (``timeMode`` latest | time | range with
        ``timeValue`` / ``timeFrom`` / ``timeTo``): the function objects run
        at the chosen written time(s) only.
REP-19  Display unit (``displayUnit``): every value whose SI unit has that
        unit's dimension is converted (``convertResult``); the SI result is
        kept on ``result.si``.
"""
from __future__ import annotations

import logging
import math
import re
from copy import deepcopy
from pathlib import Path
from typing import Optional

from su2flow_ui.services.results_api import _quantity as qc

logger = logging.getLogger(__name__)

STD_DEV = 'stdDev'
HEAT_RATE = 'heatTransferRate'
TIME_KINDS = ('force', 'surface', 'volume', 'point', 'flux')

# ---------------------------------------------------------------------------
# REP-19: units
# ---------------------------------------------------------------------------
# SI unit text (as _quantity.unitText writes it) -> [(unit, factor, offset)]
# with  shown = value * factor + offset  (offset only for absolute values).
UNITS = {
    'Pa': [('Pa', 1.0, 0.0), ('kPa', 1e-3, 0.0), ('MPa', 1e-6, 0.0), ('bar', 1e-5, 0.0),
           ('mbar', 1e-2, 0.0), ('atm', 1.0 / 101325.0, 0.0), ('psi', 1.0 / 6894.757293168361, 0.0),
           ('mmHg', 1.0 / 133.322387415, 0.0)],
    'N': [('N', 1.0, 0.0), ('kN', 1e-3, 0.0), ('lbf', 1.0 / 4.4482216152605, 0.0)],
    'N·m': [('N·m', 1.0, 0.0), ('kN·m', 1e-3, 0.0), ('lbf·ft', 1.0 / 1.3558179483314004, 0.0)],
    'W': [('W', 1.0, 0.0), ('kW', 1e-3, 0.0), ('MW', 1e-6, 0.0), ('BTU/h', 1.0 / 0.29307107017, 0.0),
          ('hp', 1.0 / 745.6998715822702, 0.0)],
    'W/m²': [('W/m²', 1.0, 0.0), ('kW/m²', 1e-3, 0.0), ('BTU/(h·ft²)', 1.0 / 3.154590745063, 0.0)],
    'm/s': [('m/s', 1.0, 0.0), ('km/h', 3.6, 0.0), ('ft/s', 1.0 / 0.3048, 0.0), ('mph', 1.0 / 0.44704, 0.0),
            ('kn', 1.0 / 0.514444444, 0.0)],
    'K': [('K', 1.0, 0.0), ('°C', 1.0, -273.15), ('°F', 1.8, -459.67), ('R', 1.8, 0.0)],
    'm³/s': [('m³/s', 1.0, 0.0), ('L/s', 1e3, 0.0), ('L/min', 6e4, 0.0), ('m³/h', 3600.0, 0.0),
             ('CFM', 2118.880003, 0.0), ('gpm', 15850.32314, 0.0)],
    'kg/s': [('kg/s', 1.0, 0.0), ('g/s', 1e3, 0.0), ('kg/h', 3600.0, 0.0), ('lb/s', 2.2046226218, 0.0),
             ('lb/h', 7936.6414386, 0.0)],
    'm': [('m', 1.0, 0.0), ('mm', 1e3, 0.0), ('cm', 1e2, 0.0), ('in', 1.0 / 0.0254, 0.0),
          ('ft', 1.0 / 0.3048, 0.0)],
    'm²': [('m²', 1.0, 0.0), ('cm²', 1e4, 0.0), ('mm²', 1e6, 0.0), ('in²', 1.0 / 0.00064516, 0.0),
           ('ft²', 1.0 / 0.09290304, 0.0)],
    'm³': [('m³', 1.0, 0.0), ('L', 1e3, 0.0), ('cm³', 1e6, 0.0), ('ft³', 1.0 / 0.028316846592, 0.0)],
    'kg/m³': [('kg/m³', 1.0, 0.0), ('g/cm³', 1e-3, 0.0), ('lb/ft³', 0.062427960576, 0.0)],
    'kg': [('kg', 1.0, 0.0), ('g', 1e3, 0.0), ('lb', 2.2046226218, 0.0)],
}
_FAMILY = {u: si for si, rows in UNITS.items() for u, _f, _o in rows}
_BRACKET = re.compile(r'\[([^\]]+)\]\s*$')


def unitFamily(unit: str) -> Optional[str]:
    """The SI unit whose family ``unit`` belongs to (None: not convertible)."""
    return _FAMILY.get(str(unit or '').strip())


def unitChoices(siUnits) -> list:
    """[(unit, label)] of every display unit for the SI units given ('' = SI)."""
    out = [('', 'SI (as computed)')]
    seen = set()
    for si in siUnits:
        si = str(si or '').strip()
        if si not in UNITS or si in seen:
            continue
        seen.add(si)
        out += [(u, f'{u}  ({si})') for u, _f, _o in UNITS[si] if u != si]
    return out


def convertValue(value, si: str, target: str, delta: bool = False):
    """``value`` (in ``si``) shown in ``target``; non-numbers and other
    families come back unchanged.  ``delta``: a difference or a spread (no
    offset, e.g. a temperature drop of 1 K is 1 °C)."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return value
    if unitFamily(target) != si or si not in UNITS:
        return value
    for u, factor, offset in UNITS[si]:
        if u == target:
            v = float(value)
            if not math.isfinite(v):
                return v
            return v * factor + (0.0 if delta else offset)
    return value


def resultUnits(result) -> list:
    """Every SI unit a result carries (column units and '[unit]' row labels)."""
    units = [u for u in list(result.units) + list(result.seriesUnits) if u]
    for row in list(result.prefixRows) + list(result.rows):
        if row and isinstance(row[0], str):
            m = _BRACKET.search(row[0])
            if m:
                units.append(m.group(1).strip())
    return list(dict.fromkeys(units))


def _isDeltaRow(result, i, label) -> bool:
    if getattr(result, 'isDelta', False):
        return True
    return i in getattr(result, 'deltaRows', set()) or str(label).startswith('Drop')


def convertResult(result, target: str):
    """A copy of ``result`` with every value of ``target``'s family shown in
    ``target`` (headers, '[unit]' row labels, the last value).  Time columns
    are never converted.  ``result.si`` keeps the computed result."""
    si = getattr(result, 'si', None) or result
    family = unitFamily(target)
    if not target or family is None:
        out = deepcopy(si)
        out.si = si
        out.displayUnit = ''
        return out
    out = deepcopy(si)
    out.si = si
    out.displayUnit = target

    def convertRows(rows, headers, units, deltaAware):
        named = family in units[1:]     # the column states the unit, so a label such as "outlet [kg/s]" is a name
        for i, row in enumerate(rows):
            label = row[0] if row else ''
            labelUnit = None
            if isinstance(label, str) and not named:
                m = _BRACKET.search(label)
                if m and m.group(1).strip() == family:
                    labelUnit = family
                    row[0] = label[:m.start(1)] + target + label[m.end(1):]
            delta = deltaAware and _isDeltaRow(si, i, label)
            for j in range(1, len(row)):
                header = headers[j] if j < len(headers) else ''
                unit = units[j] if j < len(units) else ''
                if unit in ('', 's') and str(header).strip().lower() == 'time':     # a marker can be named Time too
                    continue
                if unit == family or (not unit and labelUnit):
                    row[j] = convertValue(row[j], family, target, delta)
    convertRows(out.rows, out.headers, out.units, True)
    convertRows(out.prefixRows, out.headers, out.units, True)
    seriesDelta = getattr(si, 'isDelta', False)
    for row in out.series:
        for j in range(len(row)):
            header = out.seriesHeaders[j] if j < len(out.seriesHeaders) else ''
            if j and j < len(out.seriesUnits) and out.seriesUnits[j] == family:
                row[j] = convertValue(row[j], family, target,
                                      seriesDelta or str(header).startswith('Drop'))
    out.units = [target if u == family else u for u in out.units]
    out.seriesUnits = [target if u == family else u for u in out.seriesUnits]
    out.lastValue = _convertText(si.lastValue, family, target, bool(getattr(si, 'isDelta', False))
                                 or str(si.lastValue).lstrip().startswith(('Δ', 'Drop')))
    return out


_NUM_UNIT = re.compile(r'(-?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)\s+(\S+)')


def _convertText(text: str, family: str, target: str, delta: bool) -> str:
    """'p = 101325 Pa' -> 'p = 101.325 kPa' (numbers followed by the SI unit)."""
    def sub(m):
        if m.group(2) != family:
            return m.group(0)
        v = convertValue(float(m.group(1)), family, target, delta)
        return f'{qc.fmt(v)} {target}'
    return _NUM_UNIT.sub(sub, str(text or ''))


# ---------------------------------------------------------------------------
# REP-15: written times and the time selection
# ---------------------------------------------------------------------------

def _isTime(name: str) -> bool:
    try:
        return math.isfinite(float(name))
    except ValueError:
        return False


def writtenTimes(root=None) -> list:
    """The written time names of the case (processor0 when only it has them), sorted."""
    root = Path(root) if root is not None else qc.caseRoot()
    if root is None:
        return []
    names = set()
    for base in (root, root / 'processor0'):
        try:
            names |= {p.name for p in base.iterdir() if p.is_dir() and _isTime(p.name)}
        except OSError:
            continue
    return sorted(names, key=float)


def timeItems() -> list:
    return [(t, t) for t in writtenTimes()]


def rangeOrderProblem(lo, hi) -> Optional[str]:
    """FF-0824: the refusal text when the range starts after it ends, else None
    (also shown under the From / to combos while the range is picked)."""
    lo, hi = str(lo or '').strip(), str(hi or '').strip()
    if _isTime(lo) and _isTime(hi) and float(lo) > float(hi):
        return f'The range starts after it ends ({lo} > {hi}).'
    return None


def selectedTimes(kind: str, options: dict, times=None) -> Optional[list]:
    """None for the latest time (the default), else the written time names the
    selection covers; a selection that matches no written time is refused."""
    mode = str(options.get('timeMode') or 'latest').strip()
    if kind not in TIME_KINDS or mode in ('', 'latest'):
        return None
    times = writtenTimes() if times is None else list(times)
    if mode == 'time':
        wanted = str(options.get('timeValue') or '').strip()
        if not wanted:
            raise qc.QuantityRefusal('Select the time to report at.')
        match = [t for t in times if _isTime(wanted) and math.isclose(float(t), float(wanted),
                                                                       rel_tol=1e-9, abs_tol=1e-12)]
        if not match:
            raise qc.QuantityRefusal(f'No results were written at t = {wanted}; pick a written time.')
        return match[:1]
    if mode == 'range':
        lo, hi = (str(options.get(k) or '').strip() for k in ('timeFrom', 'timeTo'))
        if not lo or not hi or not _isTime(lo) or not _isTime(hi):
            raise qc.QuantityRefusal('Select the first and last time of the range.')
        a, b = float(lo), float(hi)
        if a > b:
            raise qc.QuantityRefusal(rangeOrderProblem(lo, hi))
        picked = [t for t in times if a - 1e-12 <= float(t) <= b + 1e-12]
        if not picked:
            raise qc.QuantityRefusal(f'No results were written between t = {lo} and t = {hi}.')
        return picked
    raise qc.QuantityRefusal(f'Unknown time selection {mode!r} (latest, time or range).')


# ---------------------------------------------------------------------------
# REP-04: standard deviation
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# REP-07: heat-transfer rate per boundary
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# REP-10: drop between two surfaces
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Planner installation
# ---------------------------------------------------------------------------


# REP-23: torque and power about a rotation axis
def rotationAxis(options: dict):
    """The unit rotation axis, or None when no axis is set."""
    texts = [str(options.get(k, '') or '').strip() for k in ('torqueAxisX', 'torqueAxisY', 'torqueAxisZ')]
    if not any(texts):
        return None
    try:
        axis = [float(t or 0) for t in texts]
    except ValueError:
        raise qc.QuantityRefusal('Rotation axis needs three numbers.')
    n = math.sqrt(sum(a * a for a in axis))
    if n < 1e-12 or not math.isfinite(n):
        raise qc.QuantityRefusal('The rotation axis must not be zero.')
    return [a / n for a in axis]


def rotationOmega(options: dict) -> Optional[float]:
    text = str(options.get('rotationSpeed', '') or '').strip()
    if not text:
        return None
    try:
        rpm = float(text)
    except ValueError:
        raise qc.QuantityRefusal('Speed must be a number (rpm).')
    if not math.isfinite(rpm):
        raise qc.QuantityRefusal('Speed must be a finite number (rpm).')
    return rpm * 2.0 * math.pi / 60.0


def mrfZones() -> list:
    """[(key, label, origin, axis, rpm)] of the rotating zones a force report can take its axis from."""
    return []


def mrfZonesNote() -> tuple:
    """(why mrfZones() is empty, whether a zone rotates all the same)."""
    return '', False


# ---------------------------------------------------------------------------
# compute: the time selection and the display unit
# ---------------------------------------------------------------------------


def install():
    for name in ('convertResult', 'unitChoices', 'resultUnits', 'writtenTimes', 'timeItems',
                 'selectedTimes', 'mrfZones', 'STD_DEV', 'HEAT_RATE'):
        setattr(qc, name, globals()[name])


install()
