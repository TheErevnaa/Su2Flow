"""Checks where different cell shapes meet, from linear SU2 connectivity.

SU2 8.6.0 sets no limit for size changes or warpage, so those are measurements. A quad
facing two triangles is a topology error: neither side has a neighbour there.
"""
from collections import defaultdict

import numpy as np

from core.mesh_faces import spread, steps
from core.su2_quality import FACES

NAMES = {5: 'triangle', 9: 'quadrilateral', 10: 'tetrahedron', 12: 'hexahedron', 13: 'prism', 14: 'pyramid'}


def split_quads(faces):
    """Exterior quads whose four nodes are also covered by two exterior triangles."""
    quads, triangles = faces.groups.get(4), faces.groups.get(3)
    if quads is None or triangles is None:
        return []
    # Only a triangle edge on a quad diagonal can matter, so the search below sees very few faces.
    far = int(faces.table.connectivity.max()) + 1
    edge = lambda nodes, a, b: np.minimum(nodes[:, a], nodes[:, b]) * far + np.maximum(nodes[:, a], nodes[:, b])
    quad, triangle = np.flatnonzero(quads.count == 1), np.flatnonzero(triangles.count == 1)
    corners, sides = quads.nodes[quad].astype(np.int64), triangles.nodes[triangle].astype(np.int64)
    diagonals = np.column_stack((edge(corners, 0, 2), edge(corners, 1, 3)))
    edges = np.column_stack((edge(sides, 0, 1), edge(sides, 1, 2), edge(sides, 2, 0)))
    quad = quad[np.isin(diagonals, edges).any(axis=1)]
    triangle = triangle[np.isin(edges, diagonals).any(axis=1)]
    by_edge = defaultdict(list)
    for nodes, cell in zip(triangles.nodes[triangle].tolist(), triangles.cell[triangle, 0].tolist()):
        for a, b in zip(nodes, nodes[1:] + nodes[:1]):
            by_edge[min(a, b), max(a, b)].append((frozenset(nodes), cell))
    found = []
    for nodes, cell in zip(quads.nodes[quad].tolist(), quads.cell[quad, 0].tolist()):
        corners = frozenset(nodes)
        for a, b in ((nodes[0], nodes[2]), (nodes[1], nodes[3])):
            sides = [(f, c) for f, c in by_edge.get((min(a, b), max(a, b)), ()) if f < corners]
            if len(sides) == 2 and sides[0][0] != sides[1][0]:
                found.append((nodes, sorted({cell, sides[0][1], sides[1][1]})))
                break
    return found


def warpage(points, faces):
    """Largest angle in degrees between the two triangles of either diagonal split."""
    quad = points[faces]
    edges = np.roll(quad, -1, axis=1) - quad
    normals = np.cross(edges, np.roll(edges, -1, axis=1))
    first, second = normals[:, :2], normals[:, 2:]
    cosine, sine = (first * second).sum(axis=2), np.linalg.norm(np.cross(first, second), axis=2)
    return np.degrees(np.arctan2(sine, cosine)).max(axis=1)


def audit(zone, points, faces, sizes=None):
    """Reuse the faces and cell sizes from su2_quality.diagnostics."""
    kinds = faces.types if faces else np.array([e[0] for e in zone.elements], dtype=np.uint8)
    groups = faces.groups if faces else {}
    names, counts = np.unique(kinds, return_counts=True)
    report = dict(cells={NAMES[int(k)]: int(n) for k, n in zip(names, counts)}, split_quads=0,
                  split_quad_nodes=[], maximum_ratio=None, ratios={}, warpage={}, flagged_cells=[])
    if zone.ndime == 3 and len(names) > 1:
        broken = split_quads(faces)
        report.update(split_quads=len(broken), split_quad_nodes=[n for n, _ in broken[:20]],
                      flagged_cells=sorted({c for _, cells in broken for c in cells}))
    shared = [(g.seq[g.count == 2], g.cell[g.count == 2]) for g in groups.values()]
    pairs = shared[0][1] if shared else ()
    if len(shared) > 1:
        walk = np.argsort(np.concatenate([seq for seq, _ in shared]), kind='stable')
        pairs = np.concatenate([cells for _, cells in shared])[walk]
    if len(pairs):
        from core.su2_quality import measures
        size = np.abs(measures(zone)[2]) if sizes is None else sizes
        a, b = size[pairs[:, 0]], size[pairs[:, 1]]
        good = (a > 0) & (b > 0)
        ratio = np.maximum(a, b)[good] / np.minimum(a, b)[good]
        types = kinds[pairs[good]]
        types = types.min(axis=1) * 256 + types.max(axis=1)
        if len(ratio):
            worst = int(ratio.argmax())
            report.update(maximum_ratio=float(ratio[worst]), worst_pair=pairs[good][worst].tolist())
        for code in np.flatnonzero(np.bincount(types)).tolist():
            x, y = divmod(code, 256)
            rows = types == code
            report['ratios'][f'{NAMES[int(x)]} / {NAMES[int(y)]}'] = dict(
                faces=int(rows.sum()), maximum=float(ratio[rows].max()))
    if zone.ndime == 3:
        quads = groups.get(4)
        angle = np.zeros(0 if quads is None else len(quads))

        def fill(start, stop):
            angle[start:stop] = warpage(points, quads.nodes[start:stop])
        for _ in spread(fill, steps(len(angle)), 'warpage of the faces'):
            pass
        for kind in names.tolist():
            if quads is None or not any(len(f) == 4 for f in FACES[kind]):
                continue
            chosen = (kinds[quads.cell[:, 0]] == kind) | ((quads.count > 1) & (kinds[quads.cell[:, 1]] == kind))
            for face, cells in quads.more.items():
                chosen[face] = (kinds[cells] == kind).any()
            report['warpage'][NAMES[kind]] = dict(faces=int(chosen.sum()), maximum_deg=float(angle[chosen].max()),
                                                  mean_deg=float(angle[chosen].mean()))
    return report
