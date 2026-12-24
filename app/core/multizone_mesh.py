"""
Multi-zone SU2 mesh parser.

Parses a single combined .su2 mesh file that may contain one or more zones
defined by NZONE / IZONE blocks.  Each zone contains its own NDIME, NPOIN,
NELEM, and NMARK sections.

When no NZONE header is found the file is treated as a single-zone mesh
(full backward compatibility with the legacy parser).

Usage
-----
>>> from core.multizone_mesh import MultiZoneMesh
>>> mz = MultiZoneMesh.parse(file_lines)
>>> mz.nzone          # 2
>>> mz.zones[0].markers[0]["name"]  # "inlet"
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

import logging

import numpy as np

from core import load_trace, mesh_arrays


def log(level, msg):
    getattr(logging.getLogger(__name__), level)(msg)


# ── SU2 element-type → node count mapping ──────────────────────────────────
_SU2_NODES: dict[int, int] = {
    3: 2,   # LINE
    5: 3,   # TRIANGLE
    9: 4,   # QUADRILATERAL
    10: 4,  # TETRAHEDRON
    12: 8,  # HEXAHEDRON
    13: 6,  # WEDGE / PRISM
    14: 5,  # PYRAMID
}


# ── Data classes ────────────────────────────────────────────────────────────

@dataclass
class MarkerData:
    """Raw marker (boundary patch) parsed from the mesh file."""
    name: str
    cells: list[tuple[int, ...]]  # Each tuple: (cell_type, node0, node1, ...)


@dataclass
class ZoneMeshData:
    """All mesh data belonging to a single zone."""
    zone_id: int                         # 0-indexed internally
    ndime: int = 2
    # Parsed zones hold mesh_arrays.PointTable and CellTable. Both read like these lists.
    points: list[tuple[float, ...]] = field(default_factory=list)
    elements: list[tuple[int, ...]] = field(default_factory=list)
    markers: list[MarkerData] = field(default_factory=list)

    # ── convenience ─────────────────────────────────────────────────────
    @property
    def npoints(self) -> int:
        return len(self.points)

    @property
    def nelements(self) -> int:
        return len(self.elements)

    @property
    def nmarkers(self) -> int:
        return len(self.markers)

    def marker_names(self) -> list[str]:
        """Return list of marker names in parse order."""
        return [m.name for m in self.markers]


# ── Multi-zone container ───────────────────────────────────────────────────

@dataclass
class MultiZoneMesh:
    """Container for the full multi-zone mesh."""
    nzone: int
    zones: list[ZoneMeshData] = field(default_factory=list)

    # ── predicates ──────────────────────────────────────────────────────
    def is_multizone(self) -> bool:
        return self.nzone > 1

    # ── queries ─────────────────────────────────────────────────────────
    def get_zone(self, zone_id: int) -> ZoneMeshData:
        """Return zone by 0-indexed id."""
        for z in self.zones:
            if z.zone_id == zone_id:
                return z
        raise KeyError(f"Zone {zone_id} not found")

    def all_marker_names(self) -> list[str]:
        """Flat list of all marker names across all zones."""
        names: list[str] = []
        for z in self.zones:
            names.extend(z.marker_names())
        return names

    def markers_for_zone(self, zone_id: int) -> list[str]:
        """Return marker names belonging to *zone_id*."""
        return self.get_zone(zone_id).marker_names()

    def zone_for_marker(self, marker_name: str) -> int:
        """Return the zone_id that owns *marker_name*.  Raises KeyError."""
        for z in self.zones:
            if marker_name in z.marker_names():
                return z.zone_id
        raise KeyError(f"Marker '{marker_name}' not found in any zone")

    # ── static factory ──────────────────────────────────────────────────
    @staticmethod
    def parse(lines: list[str]) -> MultiZoneMesh:
        """
        Parse an SU2 mesh file (already split into lines) into a
        :class:`MultiZoneMesh` object.

        Handles both single-zone and multi-zone formats.
        """
        return _parse_su2_lines(lines)


# ── Private parsing helpers ─────────────────────────────────────────────────

def _strip_comments(line: str) -> str:
    """Remove trailing SU2-style ``%`` comments and strip whitespace."""
    idx = line.find("%")
    if idx != -1:
        line = line[:idx]
    return line.strip()


def _find_key(lines: list[str], key: str, start: int = 0) -> int | None:
    """Return the line index where *key* appears (case-insensitive), or None."""
    target = key.upper()
    for i in range(start, len(lines)):
        clean = _strip_comments(lines[i])
        if clean.upper().startswith(target):
            return i
    return None


def _read_int_value(line: str) -> int:
    """Extract the integer after the ``=`` sign."""
    return int(line.split("=")[1].strip().split()[0])


def _parse_zone_block(lines: list[str], zone_id: int, *, boundary_only=False) -> ZoneMeshData:
    """
    Parse a single zone block.

    *lines* should start at the first line **after** the ``IZONE=`` header
    (or at the file start for single-zone files) and extend to the end of
    that zone's data (or end-of-file).
    """
    zone = ZoneMeshData(zone_id=zone_id)

    # ── NDIME ───────────────────────────────────────────────────────────
    idx = _find_key(lines, "NDIME")
    if idx is None:
        raise ValueError(f"Zone {zone_id}: NDIME not found")
    zone.ndime = _read_int_value(lines[idx])

    # ── NPOIN ───────────────────────────────────────────────────────────
    idx_npoin = _find_key(lines, "NPOIN")
    if idx_npoin is None:
        raise ValueError(f"Zone {zone_id}: NPOIN not found")
    num_points = _read_int_value(lines[idx_npoin])
    for i in range(num_points):
        parts = lines[idx_npoin + 1 + i].split()
        if zone.ndime == 2:
            zone.points.append((float(parts[0]), float(parts[1]), 0.0))
        else:
            zone.points.append((float(parts[0]), float(parts[1]), float(parts[2])))

    # ── NELEM ───────────────────────────────────────────────────────────
    idx_nelem = _find_key(lines, "NELEM")
    if idx_nelem is None:
        raise ValueError(f"Zone {zone_id}: NELEM not found")
    num_elems = _read_int_value(lines[idx_nelem])
    for i in range(0 if boundary_only else num_elems):
        parts = lines[idx_nelem + 1 + i].split()
        cell_type = int(parts[0])
        n_nodes = _SU2_NODES.get(cell_type)
        if n_nodes is None:
            log("warning", f"Zone {zone_id}: unsupported cell type {cell_type}")
            # Best-effort: take all remaining ints as node ids
            n_nodes = len(parts) - 2  # exclude cell_type and trailing element id
        node_ids = tuple(int(parts[j]) for j in range(1, 1 + n_nodes))
        zone.elements.append((cell_type, *node_ids))

    # ── NMARK / MARKER_TAG ──────────────────────────────────────────────
    idx_nmark = _find_key(lines, "NMARK")
    if idx_nmark is None:
        log("warning", f"Zone {zone_id}: NMARK not found — zone has no markers")
        return _freeze(zone)
    num_markers = _read_int_value(lines[idx_nmark])

    cursor = idx_nmark + 1
    for _ in range(num_markers):
        # Find MARKER_TAG
        while cursor < len(lines):
            clean = _strip_comments(lines[cursor])
            if clean.upper().startswith("MARKER_TAG"):
                break
            cursor += 1
        if cursor >= len(lines):
            raise ValueError("Missing declared boundary marker")
        marker_name = lines[cursor].split("=")[1].strip()
        cursor += 1

        # MARKER_ELEMS
        clean = _strip_comments(lines[cursor])
        num_marker_elems = int(clean.split("=")[1].strip())
        cursor += 1

        cells: list[tuple[int, ...]] = []
        for _ in range(num_marker_elems):
            parts = lines[cursor].split()
            cell_type = int(parts[0])
            node_ids = tuple(int(p) for p in parts[1:1 + _SU2_NODES.get(cell_type, 0)])
            cells.append((cell_type, *node_ids))
            cursor += 1

        zone.markers.append(MarkerData(name=marker_name, cells=cells))

    return _freeze(zone)


def _freeze(zone):
    zone.points = mesh_arrays.points(zone.points)
    zone.elements = mesh_arrays.cells(zone.elements)
    for marker in zone.markers:
        marker.cells = mesh_arrays.cells(marker.cells)
    return zone


def _split_zone_blocks(lines: list[str]) -> list[tuple[int, list[str]]]:
    """
    Split a multi-zone file into per-zone line blocks.

    Returns a list of ``(zone_id_0indexed, lines_for_zone)`` tuples.
    """
    # Collect positions of IZONE= headers
    izone_positions: list[tuple[int, int]] = []  # (line_idx, 1-indexed zone number)
    for i, raw in enumerate(lines):
        clean = _strip_comments(raw)
        if clean.upper().startswith("IZONE"):
            zone_num = _read_int_value(clean)
            izone_positions.append((i, zone_num))

    if not izone_positions:
        # No IZONE headers → entire file is a single zone
        return [(0, lines)]

    blocks: list[tuple[int, list[str]]] = []
    for idx, (line_idx, zone_num) in enumerate(izone_positions):
        start = line_idx + 1  # skip the IZONE= line itself
        if idx + 1 < len(izone_positions):
            end = izone_positions[idx + 1][0]
        else:
            end = len(lines)
        # Convert 1-indexed SU2 zone number → 0-indexed
        blocks.append((zone_num - 1, lines[start:end]))

    return blocks


def _parse_su2_lines(lines: list[str], *, boundary_only=False) -> MultiZoneMesh:
    """
    Top-level parser entry-point.

    1. Check for ``NZONE=`` header.
    2. Split into zone blocks (or treat as single zone).
    3. Parse each zone block independently.
    """
    # Strip trailing whitespace from every line for consistency
    lines = [s for line in lines if (s := _strip_comments(line))]

    # ── Detect NZONE ────────────────────────────────────────────────────
    nzone = 1
    idx = _find_key(lines, "NZONE")
    if idx is not None:
        nzone = _read_int_value(lines[idx])
        log("info", f"Multi-zone mesh detected: NZONE={nzone}")
    else:
        log("info", "Single-zone mesh (no NZONE header)")

    # ── Split into zone blocks ──────────────────────────────────────────
    blocks = _split_zone_blocks(lines)

    if len(blocks) != nzone:
        raise ValueError("Mesh zone count does not match NZONE")

    # ── Parse each zone ─────────────────────────────────────────────────
    zones: list[ZoneMeshData] = []
    for zone_id, zone_lines in blocks:
        log("info", f"Parsing zone {zone_id} ({len(zone_lines)} lines)")
        zone = _parse_zone_block(zone_lines, zone_id, boundary_only=boundary_only)
        zones.append(zone)
        log("info",
            f"  Zone {zone_id}: ndime={zone.ndime}, "
            f"points={zone.npoints}, elements={zone.nelements}, "
            f"markers={zone.nmarkers} ({zone.marker_names()})")

    mesh = MultiZoneMesh(nzone=nzone, zones=zones)
    return mesh


# ── Bounded array parser ────────────────────────────────────────────────────

_CHUNK = 1 << 20
#: numpy reads numbers while it holds the interpreter lock, so this much text at a time (about 10 ms)
_NUMBERS = 1 << 18
_HEADER_LINE = re.compile(rb"[ \t]*([%A-Za-z_][^\n]*)")
_LEADS = np.zeros(256, dtype=bool)
_LEADS[[37, 95, *range(65, 91), *range(97, 123)]] = True
_WIDTHS = np.zeros(256, dtype=np.int64)
for _kind, _width in _SU2_NODES.items():
    _WIDTHS[_kind] = _width


class _Irregular(Exception):
    """Not the regular layout. The line parser decides, with its original messages."""


def _chunks(buffer, start, end, cancelled=None, size=None):
    """(offset, bytes) pieces that stop at line ends."""
    from core.source_store import check_cancel
    size = min(size or _CHUNK, _CHUNK)
    while start < end:
        check_cancel(cancelled)
        stop = min(end, start + size)
        if stop < end:
            cut = buffer.rfind(b"\n", start, stop)
            if cut < 0:
                cut = buffer.find(b"\n", stop, end)
            stop = end if cut < 0 else cut + 1
        yield start, bytes(buffer[start:stop])
        start = stop


def _lettered(part):
    """Starts of the lines whose first character after blanks is a letter, an underscore or %."""
    raw = np.frombuffer(part, dtype=np.uint8)
    starts = np.flatnonzero(raw == 10) + 1
    starts = np.concatenate(([0], starts[starts < len(raw)]))
    at, found = starts, []
    for _ in range(64):
        lead = raw[at]
        found.append(starts[_LEADS[lead]])
        blank = (lead == 32) | (lead == 9)
        at, starts = at[blank] + 1, starts[blank]
        inside = at < len(raw)
        at, starts = at[inside], starts[inside]
        if not len(at):
            return np.sort(np.concatenate(found)).tolist()
    # a line led by more than 64 blanks
    return sorted([*np.concatenate(found).tolist(), *(s for s in starts.tolist() if _HEADER_LINE.match(part, s))])


def _headers(buffer, cancelled=None):
    """(line start, line end, text without comment) for each line led by a letter or %."""
    rows = []
    for base, part in _chunks(buffer, 0, len(buffer), cancelled):
        for match in map(_HEADER_LINE.match, itertools.repeat(part), _lettered(part)):
            text = _strip_comments(match[1].decode("utf-8", "replace"))
            if "\r" in text:    # a lone carriage return is a line end in text mode
                raise _Irregular
            rows.append((base + match.start(), base + match.end(), text))
    return rows


def _line_widths(raw):
    """(last byte of each line, tokens per line)."""
    # Bytes above space start or continue a token. Other control bytes are not expected.
    token = raw > 32
    first = token.copy()
    first[1:] = token[1:] > token[:-1]
    ends = np.flatnonzero(raw == 10)
    if not len(ends) or ends[-1] != len(raw) - 1:
        ends = np.append(ends, len(raw) - 1)
    return ends, np.diff(np.searchsorted(np.flatnonzero(first), ends, side='right'), prepend=0)


def _values(part, dtype, expected):
    """The numbers of one piece of text. Anything but ``expected`` numbers is irregular."""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        try:
            found = np.fromstring(part, dtype=dtype, sep=" ")
        except ValueError:
            raise _Irregular from None
    if len(found) != expected:
        raise _Irregular
    return found


def _table(buffer, start, end, dtype, cancelled=None):
    """(values, tokens per nonblank line) of a numeric block."""
    values, counts = [], []
    for _, part in _chunks(buffer, start, end, cancelled, _NUMBERS):
        widths = _line_widths(np.frombuffer(part, dtype=np.uint8))[1]
        widths = widths[widths > 0]
        if not len(widths):
            continue
        values.append(_values(part, dtype, int(widths.sum())))
        counts.append(widths)
    if not values:
        return np.empty(0, dtype), np.empty(0, np.int64)
    return np.concatenate(values), np.concatenate(counts)


def _some_points(buffer, start, end, count, ndime, ids, cancelled=None):
    """Coordinates of the sorted rows ``ids`` of a point block. The other lines are only counted."""
    coords = np.zeros((len(ids), 3))
    row = done = 0
    for _, part in _chunks(buffer, start, end, cancelled, _NUMBERS):
        raw = np.frombuffer(part, dtype=np.uint8)
        ends, widths = _line_widths(raw)
        starts = np.concatenate(([0], ends[:-1] + 1))
        filled = widths > 0
        ends, starts, widths = ends[filled], starts[filled], widths[filled]
        stop = done + int(np.searchsorted(ids[done:], row + len(widths)))
        wanted = ids[done:stop] - row
        row += len(widths)
        if not len(wanted):
            continue
        width = int(widths[wanted[0]])
        if width < ndime or np.any(widths[wanted] != width):
            raise _Irregular
        if len(wanted) < len(widths):       # keep the text of the wanted lines
            change = np.zeros(len(raw) + 1, dtype=np.int8)
            change[starts[wanted]] += 1
            change[ends[wanted] + 1] -= 1
            part = raw[np.cumsum(change[:-1], dtype=np.int8).view(bool)].tobytes()
        coords[done:stop, :ndime] = _values(part, np.float64, width * len(wanted)).reshape(-1, width)[:, :ndime]
        done = stop
    if row != count:
        raise _Irregular
    return coords


def _cells(buffer, start, end, count, cancelled=None):
    values, widths = _table(buffer, start, end, np.int64, cancelled)
    if len(widths) != count:
        raise _Irregular
    rows = np.cumsum(widths) - widths
    types = values[rows]
    if count and (types.min() < 0 or types.max() > 255):
        raise _Irregular
    nodes = _WIDTHS[types]
    if np.any(nodes == 0) or np.any(widths < nodes + 1):
        raise _Irregular
    offsets = np.concatenate(([0], np.cumsum(nodes))).astype(np.int64)
    from core.source_store import check_cancel
    index = np.arange(offsets[-1])
    first = rows + 1 - offsets[:-1]
    for a in range(0, count, _CHUNK):       # np.repeat holds the interpreter lock
        check_cancel(cancelled)
        b = min(a + _CHUNK, count)
        index[offsets[a]:offsets[b]] += np.repeat(first[a:b], nodes[a:b])
    return mesh_arrays.CellTable(types, offsets, values[index])


def _regular_zone(buffer, records, stop, zone_id, boundary_only, cancelled, known=None):
    """Parse one zone from its header records. ``stop`` is where the zone ends."""
    def position(key):
        index = next((i for i, r in enumerate(records) if r[2].upper().startswith(key)), None)
        if index is None:
            raise _Irregular
        return index

    def block(index):
        after = records[index + 1][0] if index + 1 < len(records) else stop
        return records[index][1], after

    zone = ZoneMeshData(zone_id=zone_id, ndime=_read_int_value(records[position("NDIME")][2]))
    if zone.ndime not in (2, 3):
        raise _Irregular
    if known is not None:       # the markers were read from this file before
        zone.markers = [MarkerData(m.name, m.cells) for m in known.markers]
    index = position("NPOIN")
    count = _read_int_value(records[index][2])
    if known is None and boundary_only == "surface":
        zone.markers = _markers(buffer, records, position("NMARK"), block, cancelled)
        used = np.zeros(max(count, 0), dtype=bool)
        for marker in zone.markers:
            ids = marker.cells.compact()[0]
            if len(ids) and (ids[0] < 0 or ids[-1] >= count):
                raise _Irregular
            used[ids] = True
        ids = np.flatnonzero(used)
        position("NELEM")
        coords = _some_points(buffer, *block(index), count, zone.ndime, ids, cancelled)
        zone.points = SurfacePoints(ids, coords, count)
        return zone
    values, widths = _table(buffer, *block(index), np.float64, cancelled)
    if count < 1 or len(widths) != count or np.any(widths != widths[0]) or widths[0] < zone.ndime:
        raise _Irregular
    rows = values.reshape(count, int(widths[0]))
    coords = np.zeros((count, 3))
    coords[:, :zone.ndime] = rows[:, :zone.ndime]
    zone.points = mesh_arrays.PointTable(coords)
    index = position("NELEM")
    if not boundary_only:
        zone.elements = _cells(buffer, *block(index), _read_int_value(records[index][2]), cancelled)
    if known is None:
        zone.markers = _markers(buffer, records, position("NMARK"), block, cancelled)
    return zone


def _markers(buffer, records, index, block, cancelled):
    markers = []
    cursor = index + 1
    for _ in range(_read_int_value(records[index][2])):
        while cursor < len(records) and not records[cursor][2].upper().startswith("MARKER_TAG"):
            cursor += 1
        if cursor + 1 >= len(records) or not records[cursor + 1][2].upper().startswith("MARKER_ELEMS"):
            raise _Irregular
        if bytes(buffer[slice(*block(cursor))]).strip():
            raise _Irregular
        name = records[cursor][2].split("=")[1].strip()
        size = int(records[cursor + 1][2].split("=")[1].strip())
        markers.append(MarkerData(name, _cells(buffer, *block(cursor + 1), size, cancelled)))
        cursor += 2
    return markers


class SurfacePoints(NamedTuple):
    """The points that the markers of a zone use."""
    ids: object         # sorted original point IDs
    coords: object
    count: int          # points of the zone


class Surfaces(NamedTuple):
    """The first look at a mesh file: ``mesh`` has markers and their points, but no volume."""
    mesh: MultiZoneMesh
    records: list
    size: int


def _parse_regular(buffer, *, boundary_only=False, cancelled=None, known=None):
    """Array parse in bounded passes, or None when the line parser must decide."""
    try:
        records = known.records if known is not None else _headers(buffer, cancelled)
        named = [r for r in records if r[2]]
        nzone = next((_read_int_value(r[2]) for r in named if r[2].upper().startswith("NZONE")), 1)
        starts = [i for i, r in enumerate(named) if r[2].upper().startswith("IZONE")]
        groups = [(0, named, len(buffer))] if not starts else [
            (_read_int_value(named[a][2]) - 1, named[a + 1:b], named[b][0] if b < len(named) else len(buffer))
            for a, b in zip(starts, [*starts[1:], len(named)])]
        if len(groups) != nzone:
            return None
        comments = [r for r in records if not r[2]]
        if comments:
            buffer = _Blanked(buffer, comments)
        held = known.mesh.zones if known is not None else [None] * len(groups)
        zones = [_regular_zone(buffer, rows, stop, number, boundary_only, cancelled, zone)
                 for (number, rows, stop), zone in zip(groups, held, strict=True)]
        mesh = MultiZoneMesh(nzone=nzone, zones=zones)
        return Surfaces(mesh, records, len(buffer)) if boundary_only == "surface" else mesh
    except (_Irregular, ValueError, IndexError, OverflowError):
        return None


class _Blanked:
    """A read-only buffer whose comment lines read as blanks."""

    def __init__(self, buffer, comments):
        self.buffer = buffer
        self.starts = [c[0] for c in comments]
        self.ends = [c[1] for c in comments]
        self.rfind, self.find = buffer.rfind, buffer.find

    def __len__(self):
        return len(self.buffer)

    def __getitem__(self, item):
        from bisect import bisect_right
        part = bytearray(self.buffer[item])
        first = item.start or 0
        for i in range(bisect_right(self.ends, first), len(self.starts)):
            a, b = self.starts[i] - first, self.ends[i] - first
            if a >= len(part):
                break
            a, b = max(a, 0), min(b, len(part))
            part[a:b] = b" " * (b - a)
        return bytes(part)


def _parse_path(filepath, boundary_only=False, cancelled=None, known=None):
    import mmap
    with load_trace.stage("parse", file=Path(filepath).name) as stage, Path(filepath).open("rb") as stream:
        size = stream.seek(0, 2)
        load_trace.count(opens=1, bytes=size)
        mesh = None
        if size:
            with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as buffer:
                if known is not None and known.size != size:
                    known = None
                mesh = _parse_regular(buffer, boundary_only=boundary_only, cancelled=cancelled, known=known)
        stage.add(regular=int(mesh is not None))
    return mesh


# ── Convenience: parse from file path ───────────────────────────────────────

def parse_su2_boundaries(filepath: Path, cancelled=None) -> MultiZoneMesh:
    """Read only coordinates and boundary cells for surface visualization.

    The returned zones intentionally have no volume elements and must not
    be used for a volume mesh check.
    """
    mesh = _parse_path(filepath, True, cancelled)
    if mesh is not None:
        return mesh
    with Path(filepath).open(encoding="utf-8-sig", errors="replace") as fh:
        return _parse_su2_lines(fh, boundary_only=True)


def read_surfaces(filepath: Path, cancelled=None) -> Surfaces | None:
    """Markers and only the points they use, or None when the line parser must decide."""
    return _parse_path(filepath, "surface", cancelled)


def parse_su2_file(filepath: Path, cancelled=None, known: Surfaces | None = None) -> MultiZoneMesh:
    """Read an SU2 mesh file from disk and parse it.

    ``known`` is what ``read_surfaces`` gave for the same unchanged file. It is not read again."""
    mesh = _parse_path(filepath, False, cancelled, known)
    if mesh is not None:
        return mesh
    with Path(filepath).open(encoding="utf-8", errors="replace") as fh:
        lines = fh.readlines()
    return MultiZoneMesh.parse(lines)
