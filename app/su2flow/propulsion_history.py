"""Read the marker columns actually emitted by a single SU2 engine or disk run."""

import csv
from pathlib import Path

import numpy as np

from core.su2model import Case
from core.su2model.document import CfgDocument

ROLES = {
    "MARKER_ENGINE_INFLOW": "Engine inflow",
    "MARKER_ENGINE_EXHAUST": "Engine exhaust",
    "MARKER_ACTDISK": "Actuator inlet",
}
OUTLET = "Actuator outlet"
PREFIXES = tuple(role + " history · " for role in (*ROLES.values(), OUTLET))
AXES = ("Inner_Iter", "Time_Iter", "Outer_Iter", "Cur_Time")


def _source(root):
    config = root / "case.cfg"
    if config.is_symlink() or not config.is_file():
        return None
    raw = config.read_bytes()
    if not any(key.encode() in raw for key in ROLES):
        return None
    # This view has no reason to follow CONFIG_LIST or secondary case files.
    case = Case(CfgDocument.from_bytes(raw, scope="master"))
    if case.is_set("CONFIG_LIST", "master"):
        return None
    analyzed = set(case.get("MARKER_ANALYZE").value or ())
    selected = {}
    for key, role in ROLES.items():
        for record in case.get(key).value or ():
            if record.marker in analyzed:
                selected[role + " history · " + record.marker] = record.marker
            if key == "MARKER_ACTDISK" and record.partner in analyzed:
                selected[OUTLET + " history · " + record.partner] = record.partner
    if not selected:
        return None
    from .output_names import history_name, output_path
    try:
        path = output_path(root,history_name(case))
    except (ValueError,OSError):
        return None
    return path, selected


def source_path(root, name):
    """Identify the real history behind a virtual table before exporting data."""
    source = _source(Path(root).resolve(strict=True))
    if not source or name not in source[1]:
        raise ValueError("Boundary history is no longer available.")
    return source[0]


def _records(stream):
    for line in stream:
        text = line.strip()
        if not text or text.startswith(("%", "TITLE=", "TITLE ", "ZONE ", "ZONE=")):
            continue
        if text.startswith("VARIABLES"):
            # SU2 v8.6 writes VARIABLES = \ and puts all labels on the next line.
            text = text[9:].lstrip(" =")
            if not text or text == "\\":
                continue
        yield text


def views(root, *, name=None):
    """List virtual names, or load one view without accumulating unrelated fields."""
    try:
        source = _source(Path(root).resolve(strict=True))
        if not source:
            return {}
        path, selected = source
        with path.open(encoding="utf-8-sig", newline="") as stream:
            records = csv.reader(_records(stream), skipinitialspace=True)
            header = [value.strip() for value in next(records, ())]
            # SU2 permits explicit LIFT, DRAG alongside AERO_COEFF. This
            # duplicates CL/CD without making the marker columns ambiguous.
            if not header or not all(header):
                raise ValueError("Empty boundary history fields.")
            axes = [axis for axis in AXES if axis in header]
            if not axes or any(header.count(axis) != 1 for axis in axes):
                return {}
            layout = {}
            for title, marker in selected.items():
                fields = [key for key in header if key.endswith("(" + marker + ")")]
                if fields and len(set(fields)) == len(fields):
                    layout[title] = [axes[0], *fields, *axes[1:]]
            if name is None:
                return {title: None for title in layout} if next(records, None) else {}
            if name not in layout:
                return {}
            indices = [header.index(field) for field in layout[name]]
            rows = []
            for index, values in enumerate(records, 1):
                if len(values) != len(header):
                    raise ValueError(f"Incomplete boundary history at row {index}.")
                if any("_" in values[i] for i in indices):
                    raise ValueError(f"Invalid boundary history at row {index}.")
                rows.append([float(values[i]) for i in indices])
            if not rows:
                return {}
            data = np.asarray(rows)
            data[~np.isfinite(data)] = np.nan
            return {name: dict(zip(layout[name], data.T))}
    except (OSError, ValueError, AttributeError, TypeError, csv.Error) as exc:
        if name is not None:
            raise ValueError(f"Cannot read boundary history. {exc}") from exc
        # A malformed or incomplete run must not hide other available tables.
        return {}
