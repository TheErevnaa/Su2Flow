"""Read SU2 8.6.0 equivalent-area output without interpreting it as sound-source inversion."""

import csv
import math
from pathlib import Path
import re

import numpy as np

MATRIX = "Equivalent area · all azimuths"
PREFIX = "Near-field design · "
PRESSURE = "Cp = (p-p_inf)/p_inf"
OVERLAY = "Computed and target area"
_TITLE = 'TITLE = "Equivalent Area evaluation at each azimuthal angle"'
_ANGLE = r"<greek>F</greek>=\s*(\d{1,3}) deg\."
_ZONE = re.compile(r'ZONE T= "' + _ANGLE + '"')
_FORMATS = {
    "m": ("m. (cylindrical coordinate system)", "m"),
    "in": ("in. (cyl. coord. system)", "ft"),
}


def _header(stream):
    if stream.readline().strip() != _TITLE:
        raise ValueError("Unexpected equivalent-area title.")
    token, _, raw = stream.readline().partition("=")
    if token.strip() != "VARIABLES":
        raise ValueError("Missing equivalent-area column names.")
    labels = next(csv.reader([raw.strip()], skipinitialspace=True, strict=True))
    first, *fields = labels
    for length, (suffix, area) in _FORMATS.items():
        prefix = f"Height ({length}) at r="
        if first.startswith(prefix) and first.endswith(" " + suffix):
            radius = first[len(prefix) : -(len(suffix) + 1)]
            if not math.isfinite(float(radius)):
                raise ValueError("Invalid near-field radius.")
            return f"Height ({length}) at r={radius} {length}", area, fields
    raise ValueError("Unknown equivalent-area units.")


def _rows(stream, size):
    row = 2
    for line in stream:
        row += 1
        line = line.strip()
        if not line:
            continue
        if line.startswith("ZONE"):
            yield line
            continue
        values = line.split(",")
        if len(values) != size or "_" in line:
            raise ValueError(f"Invalid equivalent-area data at line {row}.")
        data = [float(v) for v in values]
        if not math.isfinite(data[0]):
            raise ValueError(f"Invalid near-field coordinate at line {row}.")
        yield data


def _table(fields, rows):
    data = np.asarray(rows, dtype=float)
    data[~np.isfinite(data)] = np.nan
    return dict(zip(fields, data.T))


def _matrix(stream, name):
    axis, unit, fields = _header(stream)
    pattern = re.compile(re.escape(f"Equivalent Area ({unit}<sup>2</sup>), ") + _ANGLE)
    columns = [axis]
    for field in fields:
        match = pattern.fullmatch(field)
        if not match:
            raise ValueError("Invalid equivalent-area azimuth column.")
        columns.append(f"Equivalent Area ({unit}^2) at {int(match[1])}°")
    if not fields or len(set(columns)) != len(columns):
        raise ValueError("Missing or repeated equivalent-area azimuths.")
    rows = []
    for row in _rows(stream, len(columns)):
        if isinstance(row, str):
            raise ValueError("Unexpected zone in Equivalent_Area.dat.")
        if name is not None or not rows:
            rows.append(row)
    if not rows:
        return {}
    return {MATRIX: None if name is None else _table(columns, rows)}


class Profile(dict):
    """The raw profile stays unchanged. Derived values always use the target SU2 printed."""

    def __init__(self, data, unit, names, name):
        super().__init__(data)
        self.axis, self.actual, self.target, _ = data
        self.angles = [int(k[len(PREFIX):-1]) for k in names]
        self.angle = int(name[len(PREFIX):-1])
        self.delta = f"Computed minus target ({unit}^2)"
        self.difference = self[self.actual] - self[self.target]

    def check_target(self, folder):
        path = folder / "TargetEA.dat"
        status, message = self._check(path)
        self.metadata = dict(azimuth_deg=self.angle, target_status=status, note=message,
                             source="nearfield_flow.dat", axis=self.axis, difference_label=self.delta)

    def _check(self, path):
        try:
            if path.is_symlink():
                return "unverified", "Linked TargetEA.dat was not followed."
            if not path.is_file():
                if np.all(self[self.target]==0):
                    return "absent", "TargetEA.dat absent here. All printed targets are zero."
                return "absent", "TargetEA.dat absent here. The printed target contains nonzero or missing values."
            with path.open(encoding="utf-8-sig",newline="") as stream:
                matrix = _matrix(stream,MATRIX)[MATRIX]
            keys = list(matrix)
            expected = [self.axis, *(f"{self.actual} at {angle}°" for angle in self.angles)]
            if keys != expected:
                return "mismatch", "TargetEA.dat units, radius or azimuth order differ. The solver reads by position."
            position = self.angles.index(self.angle)+1
            if len(matrix[self.axis])!=len(self[self.axis]):
                return "mismatch", "TargetEA.dat station count differs. The solver does not interpolate."
            for key, target, label in ((self.axis,self.axis,"station coordinates"),(keys[position],self.target,"target values")):
                if (not np.isfinite(matrix[key]).all() or not np.isfinite(self[target]).all() or
                        not np.allclose(matrix[key],self[target],rtol=1e-8,atol=0)):
                    return "mismatch", f"TargetEA.dat {label} differ. The solver reads by position."
            return "matched", "Current TargetEA.dat agrees with this printed profile."
        except (OSError, ValueError, KeyError, csv.Error, OverflowError):
            return "unverified", "Cannot verify TargetEA.dat against the original matrix format."


def _profiles(stream, name):
    axis, unit, fields = _header(stream)
    label = f"Equivalent Area ({unit}<sup>2</sup>)"
    if fields != [label, "Target " + label, "Cp"]:
        raise ValueError("Invalid near-field pressure or area columns.")
    columns = [axis, f"Equivalent Area ({unit}^2)", f"Target Equivalent Area ({unit}^2)", PRESSURE]
    counts = {}
    current = None
    rows = []
    for row in _rows(stream, len(columns)):
        if isinstance(row, str):
            match = _ZONE.fullmatch(row)
            if not match:
                raise ValueError("Invalid near-field azimuth zone.")
            current = PREFIX + str(int(match[1])) + "°"
            if current in counts:
                raise ValueError("Repeated near-field azimuth.")
            counts[current] = 0
        elif current is None:
            raise ValueError("Missing near-field azimuth.")
        else:
            counts[current] += 1
            if current == name:
                rows.append(row)
    if len(set(counts.values())) != 1 or not all(counts.values()):
        raise ValueError("Incomplete near-field azimuth profiles.")
    if name is None:
        return dict.fromkeys(counts)
    return {name: Profile(_table(columns, rows),unit,counts,name)} if rows else {}


def views(root, *, name=None):
    """Read each output independently. Never follow a linked or user-supplied filename."""
    result = {}
    for file, reader in (("Equivalent_Area.dat", _matrix), ("nearfield_flow.dat", _profiles)):
        if name is not None and (name == MATRIX) != (reader is _matrix):
            continue
        path = Path(root) / file
        try:
            if not path.is_symlink() and path.is_file():
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    result.update(reader(stream, name))
                if isinstance(result.get(name),Profile):
                    result[name].check_target(path.parent)
        except (OSError, ValueError, csv.Error) as exc:
            if name is not None:
                raise ValueError(f"Cannot read {file}. {exc}") from exc
    return result

