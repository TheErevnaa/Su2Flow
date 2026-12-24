"""Mesh-marker reader (plan §6 "Mesh markers", §7 ``case.mesh_markers``).

Reads the zone and boundary-marker names of a mesh without loading the
mesh itself. Lenient: a broken, truncated or missing file gives diagnostics
and whatever could be read, never an exception.

Formats
-------
* Native SU2 ASCII (``.su2``), single zone or ``NZONE=``/``IZONE=``
  multizone. The file is streamed in binary; point and element lines are
  skipped by their declared counts and never parsed.
* CGNS (``.cgns``) stored as HDF5, through the optional ``h5py``. Markers
  are the element sections one dimension below the cell dimension, which is
  what SU2's CGNS reader uses; ``ZoneBC`` names are the fallback. Without
  ``h5py`` the result carries ``cgns_reader_unavailable``. CGNS files in the
  older ADF container are reported as ``cgns_adf_unsupported``.

How SU2 v8.6 reads the ASCII keys (checked with ``SU2_CFD -d``): the key must
be written exactly as ``NDIME=`` -- upper case, no blank before ``=``;
leading blanks are fine. ``ndime= 3`` and ``NDIME = 3`` are rejected. This
reader accepts those forms too, so that the markers still show, and reports
each with the error ``mesh_key_not_su2_form``. ``%`` lines are comments.
SU2 removes the blanks inside a ``MARKER_TAG`` value (``my wall`` becomes
``mywall``); this reader does the same and reports it as information.

Qt-free, standard library only.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from typing import BinaryIO, Iterable

from .diagnostics import Diagnostic

__all__ = [
    "MarkerInfo",
    "ZoneInfo",
    "MeshInfo",
    "read_mesh_info",
    "marker_tags",
    "mesh_path_for",
    "compare_markers",
]


# --------------------------------------------------------------- data model
@dataclass(frozen=True)
class MarkerInfo:
    """One boundary marker: its tag as SU2 sees it, and its element count
    (``None`` when the count is missing or unreadable)."""

    tag: str
    n_elements: int | None


@dataclass(frozen=True)
class ZoneInfo:
    """One zone. ``index`` is the 0-based position of the zone in the file.
    Counts are as declared in the file; ``None`` when missing."""

    index: int
    ndim: int | None
    n_elements: int | None
    n_points: int | None
    markers: tuple[MarkerInfo, ...] = ()


@dataclass(frozen=True)
class MeshInfo:
    """What was read from a mesh file. ``format`` is ``"su2"`` or ``"cgns"``."""

    path: Path
    format: str
    zones: tuple[ZoneInfo, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = field(default=())


# ------------------------------------------------------------------ helpers
def marker_tags(info: MeshInfo, zone: int | None = None) -> list[str]:
    """Marker tags in file order, without duplicates or empty tags.

    ``zone`` is a ``ZoneInfo.index``; ``None`` means all zones. An unknown
    zone gives an empty list.
    """
    zones = info.zones if zone is None else [z for z in info.zones if z.index == zone]
    seen: dict[str, None] = {}
    for z in zones:
        for m in z.markers:
            if m.tag:
                seen.setdefault(m.tag, None)
    return list(seen)


def mesh_path_for(cfg_path: str | Path, mesh_filename: str) -> Path:
    """The mesh file a config names, as SU2 opens it when run from the
    config's folder: an absolute path is kept, a relative one is joined to
    the folder of ``cfg_path``."""
    name = mesh_filename.strip()
    p = Path(name)
    if p.is_absolute() or re.match(r"^[A-Za-z]:[\\/]", name):
        return p
    return Path(cfg_path).parent / p


def compare_markers(mesh_tags: Iterable[str], config_markers: Iterable[str]) -> list[Diagnostic]:
    """Warnings for mesh tags no config key uses (``mesh_marker_unused``) and
    for config markers the mesh does not have (``marker_not_in_mesh``).

    Names compare exactly, as in SU2. ``NONE`` (SU2's empty marker list) is
    ignored on the config side unless the mesh has a tag of that name.
    """
    mesh = list(dict.fromkeys(mesh_tags))
    cfg = list(dict.fromkeys(config_markers))
    mesh_set, cfg_set = set(mesh), set(cfg)
    mesh_upper = {t.upper(): t for t in mesh}
    cfg_upper = {t.upper(): t for t in cfg}
    out: list[Diagnostic] = []
    for tag in mesh:
        if tag not in cfg_set:
            hint = _case_hint(tag, cfg_upper, "the config uses")
            out.append(Diagnostic("warning", "mesh_marker_unused",
                                  f"mesh marker '{tag}' is not used by any config key{hint}"))
    for name in cfg:
        if name in mesh_set or (name.upper() == "NONE"):
            continue
        hint = _case_hint(name, mesh_upper, "the mesh has")
        out.append(Diagnostic("warning", "marker_not_in_mesh",
                              f"marker '{name}' is not in the mesh{hint}"))
    return out


def _case_hint(name: str, others_upper: dict[str, str], what: str) -> str:
    other = others_upper.get(name.upper())
    if other is not None and other != name:
        return f" ({what} '{other}'; names are case-sensitive)"
    return ""


# -------------------------------------------------------------- entry point
_HDF5_SIG = b"\x89HDF\r\n\x1a\n"
_ADF_SIG = b"ADF Database Version"  # after a 4-byte "@(#)" with the high bit set


def read_mesh_info(path: str | Path, fmt: str | None = None) -> MeshInfo:
    """Read zones and markers of a mesh file. Never raises for file content.

    ``fmt`` may force ``"su2"`` or ``"cgns"`` (as ``MESH_FORMAT`` would);
    otherwise the extension and the file signature decide.
    """
    p = Path(path)
    fmt_l = fmt.lower() if fmt else None
    if not p.is_file():
        guess = fmt_l or ("cgns" if p.suffix.lower() == ".cgns" else "su2")
        return MeshInfo(p, guess, (), (Diagnostic(
            "error", "mesh_file_missing", f"mesh file not found: {p}"),))
    try:
        with p.open("rb") as fh:
            head = fh.read(2048)
    except OSError as exc:
        return MeshInfo(p, fmt_l or "su2", (), (Diagnostic(
            "error", "mesh_file_unreadable", f"cannot read mesh file {p}: {exc}"),))

    is_hdf5 = any(head[o:o + 8] == _HDF5_SIG for o in (0, 512, 1024))
    is_adf = _ADF_SIG in head[:64]
    if fmt_l is None:
        fmt_l = "cgns" if (p.suffix.lower() == ".cgns" or is_hdf5 or is_adf) else "su2"
    if fmt_l == "cgns":
        return _read_cgns(p, is_hdf5, is_adf)
    diags: list[Diagnostic] = []
    if p.suffix.lower() != ".su2":
        diags.append(Diagnostic("info", "mesh_format_assumed",
                                f"'{p.name}' has no .su2 extension; read as SU2 ASCII"))
    return _read_su2(p, diags)


# ---------------------------------------------------------------- SU2 ASCII
_KEY_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)(\s*)=(.*)$")
_MESH_KEYS = frozenset({"NZONE", "IZONE", "NDIME", "NELEM", "NPOIN", "NMARK",
                        "MARKER_TAG", "MARKER_ELEMS"})
# Sections after the markers whose data lines are skipped by count.
_FFD_COUNT_KEYS = frozenset({"FFD_CORNER_POINTS", "FFD_CONTROL_POINTS", "FFD_SURFACE_POINTS"})


class _Lines:
    """Binary line stream with a 1-based line counter and one-line pushback."""

    def __init__(self, fh: BinaryIO):
        self._fh = fh
        self.lineno = 0
        self._back: bytes | None = None

    def next(self) -> bytes | None:
        if self._back is not None:
            line, self._back = self._back, None
            self.lineno += 1
            return line
        line = self._fh.readline()
        if not line:
            return None
        self.lineno += 1
        return line

    def push_back(self, line: bytes) -> None:
        self._back = line
        self.lineno -= 1

    def skip(self, n: int) -> tuple[int, bool]:
        """Skip up to ``n`` data lines. Stops early at EOF, or before a line
        holding ``=`` (a keyword: the declared count was too large).
        Returns (lines skipped, stopped at a keyword)."""
        if n <= 0:
            return 0, False
        done = 0
        if self._back is not None:
            line = self.next()
            if b"=" in line:
                self.push_back(line)
                return 0, True
            done = 1
        k = 0
        for line in islice(self._fh, n - done):
            if b"=" in line:
                self.lineno += k + 1
                self.push_back(line)
                return done + k, True
            k += 1
        self.lineno += k
        return done + k, False


class _Zone:
    def __init__(self, index: int, line: int | None):
        self.index = index
        self.line = line
        self.ndim: int | None = None
        self.nelem: int | None = None
        self.npoin: int | None = None
        self.nmark: int | None = None
        self.nmark_line: int | None = None
        self.markers: list[list] = []   # [tag, n_elements, line]
        self.stray = 0
        self.stray_line: int | None = None
        self.seen: set[str] = set()

    def markers_done(self) -> bool:
        return self.nmark is not None and len(self.markers) >= self.nmark

    def freeze(self) -> ZoneInfo:
        return ZoneInfo(self.index, self.ndim, self.nelem, self.npoin,
                        tuple(MarkerInfo(t, n) for t, n, _ in self.markers))


def _read_su2(path: Path, diags: list[Diagnostic]) -> MeshInfo:
    def diag(sev: str, code: str, msg: str, key: str | None = None, line: int | None = None):
        diags.append(Diagnostic(sev, code, msg, key=key, line=line))

    zones: list[_Zone] = []
    nzone: int | None = None
    nzone_line: int | None = None
    izones: list[int] = []
    cur: _Zone | None = None

    def count_value(key: str, text: str, line: int) -> int | None:
        tok = text.split()
        try:
            v = int(tok[0])
        except (IndexError, ValueError):
            diag("error", "mesh_bad_value", f"{key}= needs a whole number, got '{text.strip()}'",
                 key, line)
            return None
        if v < 0:
            diag("error", "mesh_bad_value", f"{key}= must not be negative ({v})", key, line)
            return None
        return v

    def skip(src: _Lines, key: str, n: int | None, line: int) -> None:
        if not n:
            return
        done, hit_key = src.skip(n)
        if hit_key:
            diag("error", "mesh_count_mismatch",
                 f"{key}= {n} but a keyword follows after {done} line(s)", key, line)
        elif done < n:
            diag("error", "mesh_truncated",
                 f"file ends after {done} of the {n} lines {key}= announces", key, line)

    try:
        fh = path.open("rb")
    except OSError as exc:
        diag("error", "mesh_file_unreadable", f"cannot read mesh file {path}: {exc}")
        return MeshInfo(path, "su2", (), tuple(diags))

    with fh:
        src = _Lines(fh)
        while True:
            raw = src.next()
            if raw is None:
                break
            line_no = src.lineno
            s = raw.strip()
            if not s or s.startswith(b"%"):
                continue
            if b"=" not in s:
                # A data line where a keyword was expected.
                if cur is not None and not cur.markers_done():
                    cur.stray += 1
                    if cur.stray_line is None:
                        cur.stray_line = line_no
                continue
            m = _KEY_RE.match(s.decode("utf-8", "replace"))
            if m is None:
                continue
            key_as_written, gap, value = m.group(1), m.group(2), m.group(3)
            key = key_as_written.upper()
            if key in _MESH_KEYS and (gap or key_as_written != key):
                diag("error", "mesh_key_not_su2_form",
                     f"'{key_as_written}{gap}=' is not read by SU2; write '{key}='", key, line_no)

            if key == "NZONE":
                nzone = count_value(key, value, line_no)
                nzone_line = line_no
                continue
            if key == "IZONE":
                iz = count_value(key, value, line_no)
                izones.append(iz if iz is not None else -1)
                cur = _Zone(len(zones), line_no)
                zones.append(cur)
                continue
            if key in _MESH_KEYS and cur is None:
                cur = _Zone(0, line_no)
                zones.append(cur)
            if cur is not None:
                cur.seen.add(key)

            if key == "NDIME":
                if cur.ndim is not None:
                    diag("warning", "mesh_key_repeated", "NDIME= given twice in a zone", key, line_no)
                v = count_value(key, value, line_no)
                if v is not None and v not in (2, 3):
                    diag("error", "mesh_bad_value", f"NDIME= must be 2 or 3, got {v}", key, line_no)
                cur.ndim = v
            elif key == "NELEM":
                cur.nelem = count_value(key, value, line_no)
                skip(src, key, cur.nelem, line_no)
            elif key == "NPOIN":
                # A second number (points owned by this rank) may follow.
                cur.npoin = count_value(key, value, line_no)
                skip(src, key, cur.npoin, line_no)
            elif key == "NMARK":
                cur.nmark = count_value(key, value, line_no)
                cur.nmark_line = line_no
            elif key == "MARKER_TAG":
                tag = value.strip()
                if " " in tag:
                    squeezed = tag.replace(" ", "")
                    diag("info", "mesh_tag_blanks_removed",
                         f"SU2 reads marker tag '{tag}' as '{squeezed}'", key, line_no)
                    tag = squeezed
                if not tag:
                    diag("error", "mesh_marker_empty_tag", "MARKER_TAG= has no name", key, line_no)
                elif any(t == tag for t, _, _ in cur.markers):
                    diag("warning", "mesh_marker_duplicate",
                         f"marker '{tag}' appears twice in zone {cur.index}", key, line_no)
                if "NMARK" not in cur.seen:
                    diag("error", "mesh_missing_key", "MARKER_TAG= before NMARK=", key, line_no)
                cur.markers.append([tag, None, line_no])
            elif key == "MARKER_ELEMS":
                n = count_value(key, value, line_no)
                if not cur.markers or cur.markers[-1][1] is not None:
                    diag("error", "mesh_missing_key", "MARKER_ELEMS= without a MARKER_TAG= before it",
                         key, line_no)
                else:
                    cur.markers[-1][1] = n
                skip(src, key, n, line_no)
            elif key in _FFD_COUNT_KEYS and cur is not None:
                skip(src, key, count_value(key, value, line_no), line_no)
            # Any other key (AOA_OFFSET, NPERIODIC, FFD_TAG, ...) is ignored.

    # ---- checks per zone and across zones
    if not zones:
        target = _link_placeholder(path)
        if target is not None:
            diag("error", "mesh_link_placeholder",
                 f"'{path.name}' only holds the path '{target}' (a symbolic link checked out "
                 "as a text file); SU2 cannot read it")
        else:
            diag("error", "mesh_missing_key", "no NDIME= found: not an SU2 mesh file", "NDIME")
    for z in zones:
        where = f"zone {z.index}"
        for key, val in (("NDIME", z.ndim), ("NELEM", z.nelem), ("NPOIN", z.npoin), ("NMARK", z.nmark)):
            if val is None and key not in z.seen:
                diag("error", "mesh_missing_key", f"{key}= not found in {where}", key, z.line)
        for tag, n, line in z.markers:
            if n is None:
                diag("error", "mesh_missing_key", f"marker '{tag}' has no MARKER_ELEMS=",
                     "MARKER_ELEMS", line)
        if z.nmark is not None:
            if len(z.markers) < z.nmark:
                diag("error", "mesh_marker_count",
                     f"NMARK= {z.nmark} but {len(z.markers)} marker(s) found in {where}",
                     "NMARK", z.nmark_line)
            elif len(z.markers) > z.nmark:
                diag("warning", "mesh_marker_count",
                     f"NMARK= {z.nmark} but {len(z.markers)} marker(s) found in {where}; "
                     "SU2 reads only the first ones", "NMARK", z.nmark_line)
        if z.stray:
            diag("warning", "mesh_stray_lines",
                 f"{z.stray} data line(s) outside any counted section in {where}",
                 None, z.stray_line)
    if nzone is not None and nzone > 1:
        if not izones:
            diag("error", "mesh_zone_count", f"NZONE= {nzone} but no IZONE= found", "NZONE", nzone_line)
        elif len(izones) != nzone:
            diag("error", "mesh_zone_count",
                 f"NZONE= {nzone} but {len(izones)} IZONE= block(s) found", "NZONE", nzone_line)
    elif izones and nzone is None:
        diag("warning", "mesh_zone_count", "IZONE= found but no NZONE=", "IZONE")
    if izones and izones != list(range(1, len(izones) + 1)):
        diag("warning", "mesh_zone_order",
             f"IZONE= values are {izones}, expected 1..{len(izones)} in order", "IZONE")
    return MeshInfo(path, "su2", tuple(z.freeze() for z in zones), tuple(diags))


def _link_placeholder(path: Path) -> str | None:
    """The target text if ``path`` is a git symlink stored as a short text file."""
    try:
        if path.stat().st_size > 1024:
            return None
        text = path.read_bytes().decode("utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not text or "\n" in text or "=" in text or not text.lower().endswith((".su2", ".cgns")):
        return None
    return text


# --------------------------------------------------------------------- CGNS
# CGNS element type codes -> topological dimension (CGNS SIDS ElementType_t).
def _cgns_elem_dim(code: int) -> int | None:
    if code == 2:                      # NODE
        return 0
    if code in (3, 4, 24):             # BAR_2, BAR_3, BAR_4
        return 1
    if code in (5, 6, 7, 8, 9, 22, 25, 26, 27, 28):   # TRI/QUAD families, NGON_n
        return 2
    if code in range(10, 20) or code == 23 or 29 <= code <= 56:  # volume types, NFACE_n
        return 3
    return None                        # MIXED (20) and unknown: decided elsewhere


def _read_cgns(path: Path, is_hdf5: bool, is_adf: bool) -> MeshInfo:
    diags: list[Diagnostic] = []
    if is_adf:
        diags.append(Diagnostic("warning", "cgns_adf_unsupported",
                                f"'{path.name}' is a CGNS file in the old ADF container; "
                                "its markers cannot be read here (convert it to HDF5 CGNS)"))
        return MeshInfo(path, "cgns", (), tuple(diags))
    try:
        import h5py  # optional dependency
    except ImportError:
        diags.append(Diagnostic("warning", "cgns_reader_unavailable",
                                "reading CGNS markers needs the Python package h5py, "
                                "which is not installed"))
        return MeshInfo(path, "cgns", (), tuple(diags))
    if not is_hdf5:
        diags.append(Diagnostic("error", "cgns_bad_file",
                                f"'{path.name}' is not an HDF5 CGNS file"))
        return MeshInfo(path, "cgns", (), tuple(diags))
    try:
        zones = _cgns_zones(h5py, path, diags)
    except Exception as exc:  # noqa: BLE001 - lenient read: any h5py failure
        diags.append(Diagnostic("error", "cgns_bad_file", f"cannot read CGNS file: {exc}"))
        zones = []
    return MeshInfo(path, "cgns", tuple(zones), tuple(diags))


def _attr_text(obj, name: str) -> str:
    v = obj.attrs.get(name)
    if v is None:
        return ""
    if hasattr(v, "tobytes"):
        v = v.tobytes()
    if isinstance(v, bytes):
        v = v.decode("ascii", "replace")
    return str(v).replace("\x00", "").strip()


def _children(h5py, group, label: str):
    for name, obj in group.items():
        if isinstance(obj, h5py.Group) and _attr_text(obj, "label") == label:
            yield name, obj


def _data(obj):
    if " data" not in obj:
        return None
    return obj[" data"][()]


def _cgns_zones(h5py, path: Path, diags: list[Diagnostic]) -> list[ZoneInfo]:
    out: list[ZoneInfo] = []
    with h5py.File(path, "r") as f:
        bases = list(_children(h5py, f, "CGNSBase_t"))
        if not bases:
            diags.append(Diagnostic("error", "cgns_bad_file", "no CGNSBase_t node found"))
            return out
        if len(bases) > 1:
            diags.append(Diagnostic("warning", "cgns_many_bases",
                                    f"{len(bases)} CGNS bases; only the first, '{bases[0][0]}', is read"))
        _, base = bases[0]
        bd = _data(base)
        cell_dim = int(bd.ravel()[0]) if bd is not None and bd.size else None
        for zi, (zname, zone) in enumerate(_children(h5py, base, "Zone_t")):
            ztype = ""
            for _, zt in _children(h5py, zone, "ZoneType_t"):
                d = _data(zt)
                if d is not None:
                    ztype = bytes(d.ravel().astype("uint8")).decode("ascii", "replace").strip("\x00 ")
            if ztype and ztype.lower() != "unstructured":
                diags.append(Diagnostic("error", "cgns_structured_unsupported",
                                        f"zone '{zname}' is {ztype}; SU2 reads unstructured CGNS only"))
            sizes = _data(zone)
            flat = [int(x) for x in sizes.ravel()] if sizes is not None else []
            n_points = flat[0] if len(flat) >= 2 else None
            n_cells = flat[1] if len(flat) >= 2 else None
            sections = []
            for sname, sec in _children(h5py, zone, "Elements_t"):
                sd = _data(sec)
                etype = int(sd.ravel()[0]) if sd is not None and sd.size else None
                if etype == 20:  # MIXED: the type of the first element decides
                    conn = sec.get("ElementConnectivity")
                    cd = conn.get(" data") if conn is not None else None
                    etype = int(cd[0]) if cd is not None and cd.size else None
                rng = sec.get("ElementRange")
                rd = _data(rng) if rng is not None else None
                count, first = None, None
                if rd is not None and rd.size >= 2:
                    r = [int(x) for x in rd.ravel()]
                    count, first = r[1] - r[0] + 1, r[0]
                dim = _cgns_elem_dim(etype) if etype is not None else None
                sections.append((first if first is not None else 1 << 62, sname, dim, count))
            # HDF5 lists children by name; the element numbering gives file order.
            sections = [t[1:] for t in sorted(sections, key=lambda t: t[0])]
            dims = [d for _, d, _ in sections if d is not None]
            cdim = cell_dim if cell_dim in (2, 3) else (max(dims) if dims else None)
            markers = [MarkerInfo(n, c) for n, d, c in sections if cdim is not None and d == cdim - 1]
            if not markers:
                for _, zbc in _children(h5py, zone, "ZoneBC_t"):
                    for bname, _ in _children(h5py, zbc, "BC_t"):
                        markers.append(MarkerInfo(bname, None))
                if markers:
                    diags.append(Diagnostic("info", "cgns_markers_from_bc",
                                            f"zone '{zname}': no boundary element sections; "
                                            "marker names taken from ZoneBC"))
            out.append(ZoneInfo(zi, cdim, n_cells, n_points, tuple(markers)))
        if not out:
            diags.append(Diagnostic("error", "cgns_bad_file", "no Zone_t node found"))
    return out
