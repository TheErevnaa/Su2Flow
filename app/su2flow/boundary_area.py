"""Area, centre and inward direction of one boundary of the loaded mesh."""
from dataclasses import dataclass

import numpy as np

from .interface_geometry import _measures, surface

FLAT = 1e-3         # 1 minus the cosine: 2.6 degrees between a face and the mean direction


@dataclass(frozen=True)
class Patch:
    dimension: int
    area: float             # length for a 2D mesh, SU2 takes a depth of 1
    centre: tuple           # x, y, z
    inward: tuple           # unit vector into the flow, the mean over the area
    flat: bool              # all faces have this direction
    low: tuple
    high: tuple


def _inside(zone, nodes, centre, normal):
    """+1 when the cells at the boundary lie on the side of ``normal``, else -1."""
    from core.mesh_faces import nodes_of, table
    cells = table(zone.elements)
    side, counted = 0., 0
    points = getattr(zone.points, 'array', None)
    points = np.asarray(points if points is not None else [tuple(p)[:zone.ndime] for p in zone.points], dtype=float)[:, :zone.ndime]
    own = np.zeros(len(points), dtype=bool)
    own[nodes] = True
    size = cells.sizes if hasattr(cells, 'sizes') else np.array([len(c)-1 for c in zone.elements])
    for width in np.unique(size):
        rows = np.flatnonzero(size == width)
        index = nodes_of(cells, rows, int(width))
        touching = index[own[index].sum(axis=1) >= zone.ndime]
        if len(touching):
            middle = points[touching].mean(axis=1)
            side += ((middle-centre[:zone.ndime]) @ normal[:zone.ndime]).sum()
            counted += len(touching)
    if not counted:
        raise ValueError('No cell touches this boundary.')
    return 1 if side >= 0 else -1


def patch(zone, name):
    """The Patch of a boundary. ValueError when the mesh has no faces for it or it closes on itself."""
    side = surface(zone, name)
    size, centre, normal = _measures(side)
    # The faces of a file may point to both sides. All take the direction of the largest one.
    turn = np.sign(normal @ normal[size.argmax()])
    curved = turn == 0
    turn[curved] = 1
    total = float(size.sum())
    if not total > 0:
        raise ValueError(f'{name} has no area.')
    mean = ((normal*turn[:, None])*size[:, None]).sum(axis=0)/total
    length = float(np.linalg.norm(mean))
    if length < 1e-6:
        raise ValueError(f'{name} faces every way, so it has no single direction.')
    unit = mean/length
    middle = (centre*size[:, None]).sum(axis=0)/total
    nodes = sorted({int(i) for m in zone.markers if m.name == name for f in m.cells for i in f[1:]})
    unit = unit*_inside(zone, np.array(nodes), middle, unit)
    return Patch(side['dimension'], total, tuple(map(float, middle)), tuple(map(float, unit+0.)), length > 1-FLAT,
                 tuple(map(float, side['points'].min(axis=0))), tuple(map(float, side['points'].max(axis=0))))
