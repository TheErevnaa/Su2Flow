"""Source-verified CGNS volume section membership, independent of patch labels.

The bound ranges refer to the SU2 converter's ordered internal elements. A
CGNS volume section is a named group, not evidence of physical properties.
"""
from dataclasses import dataclass
from core.source_store import StoredBytes, digest_of


@dataclass(frozen=True)
class Section:
    name: str
    first: int        # CGNS ElementRange, inclusive and one-based
    last: int
    start: int        # SU2 output region cell range, zero-based and half-open
    stop: int


@dataclass(frozen=True)
class Binding:
    source_sha256: str
    mesh_sha256: str
    sections: tuple[Section, ...]

    def token(self, section):
        return f'cgns:{self.source_sha256}:{section.first}:{section.last}'


def _bind(source, raw, ranges, count):
    if not ranges:
        return None
    cursor = previous = 0
    sections = []
    for name, first, last in ranges:
        if not name.strip() or first <= previous or last < first:
            raise ValueError('Invalid CGNS volume section range or name.')
        stop = cursor + last - first + 1
        sections.append(Section(name, first, last, cursor, stop))
        cursor, previous = stop, last
    if cursor != count or len({s.name for s in sections}) != len(sections):
        raise ValueError('Incomplete or ambiguous CGNS volume sections.')
    return Binding(digest_of(source), digest_of(raw), tuple(sections))


def verify(source_bytes, raw):
    """Recover only from the explicitly supplied source that reproduces the entire SU2 file."""
    from .cgns import convert
    converted, _, _, binding = convert(source_bytes, with_sections=True)
    if converted != raw:
        # Projects saved before partial boundary conditions were read keep section markers.
        converted, _, _, binding = convert(source_bytes, with_sections=True, split_conditions=False)
    if converted != raw:
        raise ValueError('CGNS source does not reproduce the active SU2 mesh byte for byte.')
    return binding


def _active(window):
    binding = getattr(window, 'su2_cell_sections', None)
    raw = getattr(window, 'su2_raw_mesh', None)
    if (not isinstance(binding, Binding) or not isinstance(raw, (bytes, bytearray, StoredBytes))
            or digest_of(raw) != binding.mesh_sha256
            or not raw.startswith(b'% SU2Flow CGNS source SHA256 ' + binding.source_sha256.encode('ascii') + b'\n')):
        return None
    return binding


def items(window):
    """Original Volume selector triples. No rows for missing or stale CGNS sources."""
    binding = _active(window)
    if binding is None:
        return []
    return [(binding.token(s), s.name, False) for s in binding.sections]


def resolve(window, region, token):
    """Verify exact source ID and the in-memory geometry before using any local cell ID."""
    from core.multizone_mesh import MultiZoneMesh
    from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
    binding = _active(window)
    if binding is None:
        raise ValueError('No verified CGNS volume sections for this mesh. Reload the matching CGNS source.')
    selected = [s for s in binding.sections if binding.token(s) == token]
    if len(selected) != 1 or region != DEFAULT_REGION_NAME:
        raise ValueError('Select an exact CGNS volume section of the loaded region.')
    original = MultiZoneMesh.parse(window.su2_raw_mesh.decode('ascii').splitlines())
    zones = window.su2_geometry[1].zones
    if (len(zones) != 1 or len(original.zones) != 1 or original.zones[0] != zones[0]
            or len(zones[0].elements) != binding.sections[-1].stop):
        raise ValueError('CGNS volume geometry or cell order changed. Reload the matching mesh.')
    return selected[0]
