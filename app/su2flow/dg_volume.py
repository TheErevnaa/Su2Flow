"""SU2 8.6.0 straight tetrahedra, prisms, pyramids and affine hexahedra.

Native prisms list the base with its normal towards the opposite triangle. The
display mesh uses the finite-volume winding, which swaps the last two corners
of both triangles.
"""

from itertools import product
import numpy as np

CUBE = np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)])
FACES = {
    10: ((0, 2, 1), (0, 1, 3), (1, 2, 3), (0, 3, 2)),
    12: ((0, 4, 7, 3), (1, 2, 6, 5), (0, 1, 5, 4), (3, 7, 6, 2), (0, 3, 2, 1), (4, 5, 6, 7)),
    13: ((0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)),
    14: ((0, 3, 2, 1), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)),
}
PRISM = (0, 2, 1, 3, 5, 4)
SIZES = {10: 4, 12: 8, 13: 6, 14: 5}


class NotAffine(ValueError):
    """A valid first corner, but the map of the cell is not linear."""


def dofs(kind, p):
    n = p + 1
    return {
        5: n * (n + 1) // 2,
        9: n**2,
        10: n * (n + 1) * (n + 2) // 6,
        12: n**3,
        13: n * n * (n + 1) // 2,
        14: n * (n + 1) * (2 * n + 1) // 6,
    }[kind]


def basis(kind, points, tol):
    axes = {10: [1, 2, 3], 12: [1, 3, 4], 13: [1, 2, 3], 14: [1, 3, 4]}[kind]
    matrix = points[axes] - points[0]
    if kind == 13 and np.linalg.det(matrix) < 0:
        # Both windings contain the same equidistant samples.
        matrix = matrix[[1, 0, 2]]
        points = points[list(PRISM)]
    if (
        not np.isfinite(matrix).all()
        or np.linalg.det(matrix) <= 0
        or np.linalg.svd(matrix, compute_uv=False)[-1] <= tol
    ):
        raise ValueError("Inverted or degenerate native FEM volume.")
    if kind == 12 and np.max(np.abs(points - points[0] - CUBE @ matrix)) > tol:
        raise NotAffine("Native FEM hexes must be affine parallelepipeds.")
    if kind == 13 and np.max(np.abs(points[3:] - points[:3] - matrix[2])) > tol:
        raise NotAffine("Straight native FEM prisms need two parallel, equal triangles.")
    if kind == 14 and np.max(np.abs(points[2] - points[0] - matrix[0] - matrix[1])) > tol:
        raise NotAffine("Straight native FEM pyramids need a parallelogram base.")
    return matrix


def lattice(kind, p):
    """Reference lattice with native linear subcell orientations.

    SU2 CFEMStandardElement::SubConnTetrahedron splits each triangular
    slice into interior cubes, two rows of prisms and one tip tetrahedron.
    """
    if kind == 13:
        return _prism(p)
    if kind == 14:
        raise ValueError("A pyramid lattice contains two cell shapes.")
    nodes = [(i, j, k) for k, j, i in product(range(p + 1), repeat=3) if kind == 12 or i + j + k <= p]
    index = {v: r for r, v in enumerate(nodes)}
    cells = []
    for i, j, k in nodes:
        if max(i, j, k) == p:
            continue
        if kind == 12:
            cells.append(tuple(index[tuple(n)] for n in CUBE + [i, j, k]))
            continue
        left = p - i - j - k
        if left == 1 and j == 0:
            cells.append((index[i, j, k], index[i + 1, j, k], index[i, j + 1, k], index[i, j, k + 1]))
        if left < 2:
            continue
        a, b, c, d, e, f, g, h = [index.get(tuple(n)) for n in CUBE + [i, j, k]]
        if left == 2:
            cells.extend(
                [
                    (d, index[i, j + 2, k], h, c),
                    (b, d, h, c),
                    (b, h, f, c),
                    (e, h, f, b),
                    (a, d, e, b),
                    (d, h, e, b),
                ]
            )
        else:
            cells.extend(
                [(a, d, e, b), (d, h, e, b), (e, h, f, b), (b, c, d, h), (c, f, g, h), (b, f, c, h)]
            )
    if len(cells) != p**3:
        raise ValueError("Invalid reference volume subdivision.")
    return np.asarray(nodes) / p, np.asarray(cells)


def _prism(p):
    """Triangular rows on each of p + 1 levels, in finite-volume winding."""
    nodes = [(i, j, k) for k in range(p + 1) for j in range(p + 1) for i in range(p + 1 - j)]
    index = {v: r for r, v in enumerate(nodes)}
    cells = []
    for k, j in product(range(p), repeat=2):
        for i in range(p - j):
            triangles = [((i, j), (i + 1, j), (i, j + 1))]
            if i + j < p - 1:
                triangles.append(((i, j + 1), (i + 1, j), (i + 1, j + 1)))
            for a, b, c in triangles:
                cells.append(tuple(index[(*n, z)] for z in (k, k + 1) for n in (a, c, b)))
    if len(cells) != p**3:
        raise ValueError("Invalid reference prism subdivision.")
    return np.asarray(nodes) / p, np.asarray(cells)


def _pyramid(p):
    """SU2's level-by-level split into upright and inverted pyramids and tetrahedra."""
    nodes = [(i, j, k) for k in range(p + 1) for j in range(p - k + 1) for i in range(p - k + 1)]
    index = {v: r for r, v in enumerate(nodes)}
    pyramids, tets = [], []
    for k in range(p):
        n = p - k
        for j, i in product(range(n), repeat=2):
            pyramids.append([(i, j, k), (i + 1, j, k), (i + 1, j + 1, k), (i, j + 1, k), (i, j, k + 1)])
        for j, i in product(range(1, n), repeat=2):
            pyramids.append(
                [(i - 1, j - 1, k + 1), (i - 1, j, k + 1), (i, j, k + 1), (i, j - 1, k + 1), (i, j, k)]
            )
        for j, i in product(range(n), range(1, n)):
            tets.append([(i - 1, j, k + 1), (i, j, k + 1), (i, j, k), (i, j + 1, k)])
        for j, i in product(range(1, n), range(n)):
            tets.append([(i, j - 1, k + 1), (i, j, k), (i, j, k + 1), (i + 1, j, k)])

    def number(cells):
        return np.asarray([[index[v] for v in c] for c in cells], dtype=np.int64)

    coords = np.asarray(nodes) / p
    split = [(14, number(pyramids))]
    if tets:
        ids = number(tets)
        edges = coords[ids[:, 1:]] - coords[ids[:, :1]]
        turned = np.linalg.det(edges) < 0
        ids[turned] = ids[turned][:, [0, 2, 1, 3]]
        split.append((10, ids))
    return coords, split


def groups(kind, p):
    """Reference samples and [(VTK type, subcells)] for any straight volume."""
    if kind == 14:
        return _pyramid(p)
    coords, cells = lattice(kind, p)
    return coords, [(kind, cells)]
