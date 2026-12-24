"""SU2 8.6.0 spanwise and mixing-plane output in TURBOMACHINERY."""
from pathlib import Path
import re

import numpy as np

PREFIX = "Turbomachinery · "
SPATIAL = "Spanwise coordinates and mixing-plane indices are spatial. Select a physical pressure history."
_PROFILE = re.compile(r"(inflow|outflow)_spanwise_(kinematic|thermodynamic)_values(?:_(\d+))?\.dat")
_DIVISION = re.compile(r"spanwise_division_(inflow|outflow)(?:_(\d+)\.dat)?")
_MIXING = re.compile(r"Mixing_Plane_Interpolator_Donor_(\d+)_Target_(\d+)\.dat")
_COMMON = ("SpanWise Value[m]", "iSpan")
_THERMO = _COMMON + ("Pressure[Pa]", "TotalPressure[Pa]", "Temperature[K]", "TotalTemperature[K]",
                      "Enthalpy[J]", "TotalEnthalpy[J]", "Density[kg/m3]", "Entropy[J/K]")
_KINEMATIC = _COMMON + ("Normal Mach[-]", "Tangential Mach[-]", "3rd Component Mach[-]", "Mach Module[-]",
                         "Normal Velocity[m/s]", "Tangential Velocity[m/s]", "3rd Component Velocity[m/s]",
                         "Velocity Module[m/s]", "Absolute Flow Angle[deg]", "Relative Flow Angle[deg]")
_TWO_D = tuple(k for k in _KINEMATIC if not k.startswith("3rd Component"))
_GEOMETRY = ("iSpan", "x_coord", "y_coord", "z_coord", "radius", "Relative Angular Coord",
             "Delta Angular Coord", "processor")
_COEFFICIENTS = ("Target Span", "Donor Span", "Interpolation Coefficient")


class Profile(dict):
    """Preserve the native column order while suggesting the first physical quantity for plotting."""

    def __init__(self, fields, values):
        super().__init__(zip(fields, values.T))
        self.default_y = fields[2] if fields[:2] == _COMMON else fields[1]


def _table(fields, rows):
    if not rows:
        raise ValueError("Missing turbomachinery rows.")
    values = np.asarray(rows, dtype=float)
    index = 1 if fields[:2] == _COMMON else 0
    if fields != _GEOMETRY:
        if not np.array_equal(values[:, index], np.arange(len(rows))):
            raise ValueError("Incomplete or repeated span indices.")
    elif not np.all(np.isfinite(values[:, 0]) & (values[:, 0] >= 0) & (values[:, 0] % 1 == 0)):
        raise ValueError("Invalid span index.")
    values[~np.isfinite(values)] = np.nan
    return Profile(fields, values)


def _profile(path, stream, match, division, name):
    direction = match[1]
    zone = match[2] if division else match[3]
    place = "zone " + zone if zone is not None else "single zone"
    title = stream.readline().strip()
    if division:
        if title != 'TITLE = "Global index visualization file"':
            raise ValueError("Unexpected span-division title.")
        supported = (_GEOMETRY,)
        caption = direction + " division"
    else:
        mode = match[2]
        pattern = rf'TITLE = "{direction.title()} Span-?wise {mode.title()} Values\. iOuterIter = (\d+)\s*"'
        parsed = re.fullmatch(pattern, title)
        if not parsed:
            raise ValueError("Unexpected span-profile title.")
        supported = (_THERMO,) if mode == "thermodynamic" else (_KINEMATIC, _TWO_D)
        caption = f"{direction} {mode} · outer {parsed[1]}"
    key = PREFIX + place + " · " + caption
    if name is not None and name != key:
        return {}
    if stream.readline().strip() != "VARIABLES =":
        raise ValueError("Missing spanwise variables.")
    raw = stream.readline().strip()
    fields = tuple(k.strip() for k in re.findall(r'"([^"]+)"', raw))
    if fields not in supported or re.sub(r'"[^"]+"', '', raw).strip():
        raise ValueError("Unrecognized spanwise variable list.")
    rows = []
    for line in stream:
        if not line.strip():
            continue
        tokens = line.split()
        if len(tokens) != len(fields) or "_" in line:
            raise ValueError(f"Invalid spanwise row in {path.name}.")
        rows.append([float(t) for t in tokens])
        if name is None:
            return {key: None}
    return {key: _table(fields, rows)} if rows else {}


def _mixing(stream, match, name):
    first = stream.readline().strip()
    expected = f"Mixing-Plane Interpolator Details. Donor Zone = {match[1]} Target Zone = {match[2]}. Interpolation Method = "
    if not first.startswith(expected) or first[len(expected):] not in ("MATCHING", "NEAREST_SPAN", "LINEAR_INTERPOLATION", "UNKNOWN"):
        raise ValueError("Unexpected mixing-plane donor, target or method.")
    title = PREFIX + f"donor {match[1]} to target {match[2]} · " + first[len(expected):] + " · interface "
    groups = {}
    current = None
    for row in stream:
        row = row.strip()
        if row == "Grouped by Donor Span":
            break  # The rest is a reverse index of the same coefficients.
        if not row or set(row) <= {"=", "-"}:
            continue
        if row.startswith("Marker Interface "):
            marker = row[len("Marker Interface "):]
            if not marker.isdecimal() or title + marker in groups:
                raise ValueError("Invalid mixing-plane interface.")
            current = title + marker
            groups[current] = []
            if next(stream, "").strip() != "---------------------" or next(stream, "").strip() != ", ".join(_COEFFICIENTS):
                raise ValueError("Invalid mixing-plane columns.")
            continue
        tokens = [value.strip() for value in row.split(",")]
        if current is None or len(tokens) != 3 or "_" in row or not all(v.isdecimal() for v in tokens[:2]):
            raise ValueError("Invalid mixing-plane row.")
        groups[current].append([float(v) for v in tokens])
    if name is None:
        return {key: None for key, rows in groups.items() if rows}
    return {name: _table(_COEFFICIENTS, groups[name])} if name in groups else {}


def views(root, *, name=None):
    """Use fixed solver file patterns only. Never open a path formed from the display label."""
    base = Path(root).resolve(strict=True)
    folder = base / "TURBOMACHINERY"
    if not folder.is_dir() or folder.is_symlink() or folder.resolve() != folder:
        return {}
    found = {}
    for path in sorted(folder.iterdir()):
        profile = _PROFILE.fullmatch(path.name)
        division = _DIVISION.fullmatch(path.name)
        mixing = _MIXING.fullmatch(path.name)
        if not (profile or division or mixing):
            continue
        try:
            if path.is_symlink() or not path.is_file() or path.resolve() != path:
                continue
            with path.open(encoding="utf-8-sig") as stream:
                data = (_mixing(stream, mixing, name) if mixing else
                        _profile(path, stream, profile or division, bool(division), name))
        except (OSError, ValueError):
            # A file being rewritten must not hide valid tables in the same run.
            continue
        found.update(data)
    return found

