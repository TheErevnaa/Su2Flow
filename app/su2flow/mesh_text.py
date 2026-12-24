"""Write zones as SU2 8.6.0 ASCII mesh text."""
from io import BytesIO
from typing import NamedTuple

import numpy as np

WIDTH = {3: 2, 5: 3, 9: 4, 10: 4, 12: 8, 13: 6, 14: 5}
VOLUME = {2: (5, 9), 3: (10, 12, 13, 14)}
SURFACE = {2: (3,), 3: (5, 9)}


class Zone(NamedTuple):
    dim: int
    points: object      # (n, dim)
    cells: list         # [(VTK type, zero-based rows)]
    markers: dict       # name -> [(VTK type, rows)]


def check(zone, name='The mesh'):
    if zone.dim not in (2, 3) or not len(zone.points) or not zone.cells or not np.isfinite(zone.points).all():
        raise ValueError(f'{name} holds no valid points or cells.')
    groups = [(VOLUME[zone.dim], zone.cells)] + [(SURFACE[zone.dim], rows) for rows in zone.markers.values()]
    for allowed, parts in groups:
        for kind, rows in parts:
            if kind not in allowed or rows.ndim != 2 or rows.shape[1] != WIDTH[kind]:
                raise ValueError(f'{name} holds an element of VTK type {kind} in the wrong place.')
            if len(rows) and (rows.min() < 0 or rows.max() >= len(zone.points)):
                raise ValueError(f'{name} names points outside the mesh.')
    for tag in zone.markers:
        if not tag or not tag.isascii() or not tag.isprintable() or any(c in tag for c in ' \t%=(),'):
            raise ValueError(f'Boundary {tag!r} cannot be written to an SU2 mesh.')


def text(zones):
    """ASCII bytes. Double coordinates keep every digit."""
    out = BytesIO()

    def line(value):
        out.write(value.encode('ascii') + b'\n')

    def elements(parts):
        for kind, rows in parts:
            np.savetxt(out, np.column_stack((np.full(len(rows), kind), rows)), fmt='%d', newline='\n')

    if len(zones) > 1:
        line(f'NZONE= {len(zones)}')
    for number, zone in enumerate(zones, 1):
        check(zone, f'Zone {number}')
        if len(zones) > 1:
            line(f'IZONE= {number}')
        line(f'NDIME= {zone.dim}')
        line(f'NELEM= {sum(len(rows) for _, rows in zone.cells)}')
        elements(zone.cells)
        line(f'NPOIN= {len(zone.points)}')
        np.savetxt(out, zone.points, fmt='%.17g', newline='\n')
        line(f'NMARK= {len(zone.markers)}')
        for tag, parts in zone.markers.items():
            line(f'MARKER_TAG= {tag}')
            line(f'MARKER_ELEMS= {sum(len(rows) for _, rows in parts)}')
            elements(parts)
    return out.getvalue()
