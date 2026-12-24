"""Read SU2 8.6.0 CTecplotFileWriter nodal .dat volumes on a static mesh."""

from io import BytesIO
from pathlib import Path
import math
import re

import numpy as np

from core.su2_quality import FACES

TITLE = b'TITLE = "Visualization of the solution"'
ZONE = re.compile(
    rb"ZONE (?:STRANDID=[1-9][0-9]*, SOLUTIONTIME=([0-9]+(?:\.[0-9]+)?(?:e[+-][0-9]+)?), )?"
    rb"NODES= ([0-9]+), ELEMENTS= ([0-9]+), DATAPACKING=POINT, ZONETYPE=(FEQUADRILATERAL|FEBRICK)"
)
VARIABLES = re.compile(rb'VARIABLES = "[^"\x00-\x1f]+"(?:,"[^"\x00-\x1f]+")*')
NUMBER = re.compile(
    rb"-?(?:0\.000000e\+00|[1-9]\.[0-9]{6}e[+-](?:[0-9]{2}|[12][0-9]{2}|3[01][0-9]|32[0-4]))"
)
# Connectivity is one-based and padded to the zone width, including mixed meshes.
PADDING = {
    5: (0, 1, 2, 2),
    9: (0, 1, 2, 3),
    10: (0, 1, 2, 2, 3, 3, 3, 3),
    12: tuple(range(8)),
    13: (0, 1, 1, 2, 3, 4, 4, 5),
    14: (0, 1, 2, 3, 4, 4, 4, 4),
}


def recognized(path, raw):
    return Path(path).suffix.lower() == ".dat" and raw.startswith(TITLE)


def _header(stream):
    if stream.readline(128).rstrip(b"\r\n") != TITLE:
        raise ValueError("Expected the SU2 Tecplot ASCII visualization header.")
    fields = stream.readline(1 << 20).rstrip(b"\r\n")
    zone = ZONE.fullmatch(stream.readline(1024).rstrip(b"\r\n"))
    if not VARIABLES.fullmatch(fields) or not zone:
        raise ValueError("Expected an SU2 POINT-packed Tecplot ASCII volume with quoted variables.")
    names = re.findall(r'"([^"]+)"', fields.decode("utf8"))
    if any(
        name.strip() != name or name.casefold() in {"pointid", "vtkghosttype"} for name in names
    ) or len(set(names)) != len(names):
        raise ValueError("Duplicate or ambiguous SU2 Tecplot field names.")
    stamp = zone[1].decode("ascii") if zone[1] else None
    if stamp is not None and (not math.isfinite(float(stamp)) or format(float(stamp), ".6g") != stamp):
        raise ValueError("Invalid SU2 Tecplot solution time.")
    return names, int(zone[2]), int(zone[3]), 2 if zone[4] == b"FEQUADRILATERAL" else 3, stamp


def suggested_time(path):
    """Leave the original editable cell blank for files without a recorded time."""
    if Path(path).suffix.lower() != ".dat":
        return ""
    try:
        with Path(path).open("rb") as stream:
            return _header(stream)[-1] or ""
    except (OSError, ValueError):
        return ""


def check_time(path, raw, time):
    if recognized(path, raw):
        stamp = _header(BytesIO(raw))[-1]
        if stamp is not None and float(format(float(time), ".6g")) != float(stamp):
            raise ValueError(
                f"{Path(path).name} records SOLUTIONTIME={stamp} s. Check the supplied time."
            )


def _edges(kind, ids):
    return {
        tuple(sorted((ids[i], ids[j])))
        for face in FACES[kind]
        for i, j in zip(face, face[1:] + face[:1])
    }


def _topology(stream, zone):
    # CTecplotFileWriter groups cells by type. Match each cell exactly once,
    # allowing reorientation only when its local edge incidence is preserved.
    expected = {tuple(sorted(e[1:])): e for e in zone.elements}
    if len(expected) != len(zone.elements):
        raise ValueError("Duplicate mesh cells prevent Tecplot connectivity verification.")
    for _ in zone.elements:
        tokens = stream.readline(256).split()
        if not tokens or any(not v.isdigit() for v in tokens):
            raise ValueError("Expected a Tecplot element connectivity record.")
        row = tuple(int(v) - 1 for v in tokens)
        ids = tuple(dict.fromkeys(row))
        cell = expected.pop(tuple(sorted(ids)), None)
        if cell is None:
            raise ValueError("Tecplot connectivity differs from the active mesh.")
        kind = cell[0]
        if row != tuple(ids[j] for j in PADDING[kind]):
            raise ValueError("Invalid SU2 Tecplot element padding or shape.")
        if ids != tuple(cell[1:]) and _edges(kind, ids) != _edges(kind, cell[1:]):
            raise ValueError("Tecplot element edges differ from the active mesh.")
    if stream.read(1):
        raise ValueError("Unexpected records after SU2 Tecplot volume connectivity.")


def attached(raw, base, zone, solver=None):
    from core.result_data import attach_fields
    from vtkmodules.util.numpy_support import vtk_to_numpy

    if getattr(zone, "su2_fem", None) or solver in ("FEM_EULER", "FEM_NAVIER_STOKES", "FEM_LES"):
        raise ValueError("Use a verified DG restart for element-local samples.")
    stream = BytesIO(raw)
    names, n, m, dim, _ = _header(stream)
    coords = list("xyz"[:dim])
    if dim != zone.ndime or names[:dim] != coords or "z" in names[dim:] or len(names) <= dim:
        raise ValueError("Expected coordinates and point fields for the selected SU2 volume dimension.")
    if n != len(zone.points) or m != len(zone.elements) or n == 0 or m == 0:
        raise ValueError("Tecplot volume point or element count differs from the active mesh.")
    # The writer uses scientific notation with six fractional digits and a tab
    # after each field. Reject truncated data before allocating the value matrix.
    width = len(names)
    if len(raw) - stream.tell() < n * width * 13:
        raise ValueError("Incomplete SU2 Tecplot point records.")
    values = np.empty((n, width), dtype=float)
    for i in range(n):
        tokens = stream.readline(24 * width + 4).split()
        if len(tokens) != width or any(not NUMBER.fullmatch(t) for t in tokens):
            raise ValueError(f"Invalid or incomplete Tecplot point record {i+1}.")
        values[i] = tokens
        if b"e-324" in b" ".join(tokens) and any(float(t) == 0 for t in tokens if t.endswith(b"e-324")):
            raise ValueError("Underflow in SU2 Tecplot point data.")
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite SU2 Tecplot field value.")
    points = values[:, :dim]
    reference = vtk_to_numpy(base.GetPoints().GetData())[:, :dim]
    if len(np.unique(points, axis=0)) != n:
        raise ValueError("Ambiguous coordinates at SU2 Tecplot writer precision.")
    for i in range(dim):
        encoded = np.fromiter((float(format(x, ".6e")) for x in reference[:, i]), float, count=n)
        if not np.array_equal(points[:, i], encoded):
            raise ValueError("Tecplot coordinates or point order differ from the active mesh.")
    _topology(stream, zone)
    columns = {name: values[:, i] for i, name in enumerate(names)}
    # Keep the original full-precision mesh for the volume and all boundary patches.
    columns.update({name: reference[:, i] for i, name in enumerate(coords)})
    return attach_fields(base, columns, dim)
