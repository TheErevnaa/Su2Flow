"""Folding inside linear mesh cells whose corners are all valid.

The Jacobian determinant of the usual finite element map is a polynomial of
degree two along each axis of a hexahedron, and of degree two in height on each
vertical edge of a prism. Its Bernstein coefficients bound it over the whole cell.
Triangles, tetrahedra and quadrilaterals are decided by their corners. So are
pyramids: without the factor (1 - height)^2 their determinant is bilinear.
SU2 8.6.0 does not make this check. It is a warning about the mesh.
"""
import numpy as np

from core.mesh_faces import nodes_of, of_kinds, spread, steps, table

# Values at 0, 1/2 and 1 to Bernstein coefficients, and the two halves of an interval.
# Written out, because a large matrix product of numpy (OpenBLAS 0.3.31) in two threads at once ends the program.
def _to_net(v, axis):
    a, b, c = np.moveaxis(v, axis, 0)
    return np.stack((a, -.5 * a + 2 * b - .5 * c, c), axis)


def _halves(v, axis):
    a, b, c = np.moveaxis(v, axis, 0)
    middle = .25 * a + .5 * b + .25 * c
    return (np.stack((a, .5 * a + .5 * b, middle), axis),
            np.stack((middle, .5 * b + .5 * c, c), axis))


LEVELS = 6
# Separates roundoff from a reliable sign, relative to the largest value in the cell.
TOL = 1e-12
BATCH = 8192
KINDS = {9: 2, 12: 3, 13: 3}


def _det(a, b, c):
    return np.einsum('...i,...i->...', np.cross(a, b), c)


def _bilinear(v, a, b):
    """Value and two slopes of the bilinear map of four corners at every (a, b)."""
    w = np.array([(1 - a) * (1 - b), a * (1 - b), a * b, (1 - a) * b])
    da = np.array([b - 1, 1 - b, b, -b])
    db = np.array([a - 1, -a, a, 1 - a])
    return [np.einsum('nix,ig->ngx', v, k) for k in (w, da, db)]


def nets(kind, v):
    """Bernstein nets of the determinant, shape (cells, parts, 3 per axis)."""
    n = len(v)
    v = v - v[:, :1]
    t = np.array([0, .5, 1])
    if kind == 13:
        # Same vertex order as corner_quality: 0, 2, 1 is right-handed towards 3, 5, 4.
        low, high = v[:, [0, 2, 1]], v[:, [3, 5, 4]]
        ring = low[:, None] * (1 - t)[None, :, None, None] + high[:, None] * t[None, :, None, None]
        r, s, up = ring[:, :, 1] - ring[:, :, 0], ring[:, :, 2] - ring[:, :, 0], high - low
        # Linear over the triangle, so its three vertices decide each height.
        value = np.stack([_det(r, s, np.broadcast_to(up[:, None, i], r.shape)) for i in range(3)], axis=1)
        return _to_net(value, 2)
    a, b = (x.ravel() for x in np.meshgrid(t, t, indexing='ij'))
    lower, upper = _bilinear(v[:, :4], a, b), _bilinear(v[:, 4:], a, b)
    value = np.stack([_det(lower[1] * (1 - c) + upper[1] * c, lower[2] * (1 - c) + upper[2] * c,
                           upper[0] - lower[0]) for c in t], axis=2).reshape(n, 1, 3, 3, 3)
    for axis in (2, 3, 4):
        value = _to_net(value, axis)
    return value


def _values(net):
    """Determinants at the box corners of nets shaped (boxes, 3 per axis)."""
    return net[(slice(None),) + (slice(None, None, 2),) * (net.ndim - 1)].reshape(len(net), -1)


def decide(net):
    """(folded, undecided) masks for cells whose corner determinants are positive."""
    n = len(net)
    folded, left = np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
    size = np.abs(net).reshape(n, -1).max(axis=1)
    owner = np.repeat(np.arange(n), net.shape[1])
    net = net.reshape((-1,) + net.shape[2:])
    for level in range(LEVELS + 1):
        limit = TOL * size[owner]
        folded[owner[_values(net).min(axis=1) < -limit]] = True
        keep = (net.reshape(len(net), -1).min(axis=1) <= limit) & ~folded[owner]
        net, owner = net[keep], owner[keep]
        if not len(net):
            break
        if level == LEVELS:
            left[owner] = True
            break
        for axis in range(1, net.ndim):
            net = np.concatenate(_halves(net, axis))
            owner = np.concatenate((owner, owner))
    return folded, left


def audit(elements, points, skip=()):
    """Sorted cell IDs. ``skip`` holds the cells already reported for their corners."""
    points = np.asarray(points, dtype=float)
    cells = table(elements)
    wanted = np.ones(len(cells), dtype=bool)
    wanted[list(skip)] = False
    report = dict(checked=0, folded=[], undecided=[])
    for kind, indices in of_kinds(cells):
        if KINDS.get(kind) != points.shape[1]:
            continue
        indices = indices[wanted[indices]]

        def check(start, stop):
            ids = indices[start:stop]
            v = points[nodes_of(cells, ids, int(cells.sizes[ids[0]]))]
            if kind == 9:
                e, f = np.roll(v, -1, axis=1) - v, np.roll(v, 1, axis=1) - v
                corner = e[..., 0] * f[..., 1] - e[..., 1] * f[..., 0]
                size = TOL * np.linalg.norm(e, axis=2) * np.linalg.norm(f, axis=2)
                folded = (corner < -size).any(axis=1) & (corner > size).any(axis=1)
                return ids, ids[folded], ids[:0]
            net = nets(kind, v)
            # SU2 turns uniformly reversed cells, so only the sign inside one cell matters.
            total = _values(net.reshape((-1,) + net.shape[2:])).reshape(len(ids), -1).sum(axis=1)
            net *= np.where(total < 0, -1., 1.).reshape((-1,) + (1,) * (net.ndim - 1))
            folded, left = decide(net)
            return ids, ids[folded], ids[left]
        for ids, folded, left in spread(check, steps(len(indices), BATCH), 'inside of the cells'):
            report['checked'] += len(ids)
            report['folded'].extend(folded.tolist())
            report['undecided'].extend(left.tolist())
    report['folded'].sort()
    report['undecided'].sort()
    return report
