"""Curved, bilinear and mixed high-order cells (SU2 8.6.0).

Triangles, quads, tetrahedra, hexes, prisms and pyramids of geometry degree 1 to
3 with solutions of degree 1 to 5, in any conforming mixture.

Geometry nodes and solution samples both use SU2's row order: k outside, then j,
then i. Shared points are recognised by exact integer weights on their cell
corners, so neighbouring faces have to agree in every node.
"""

from hashlib import sha256
from math import comb

import numpy as np
from su2flow.late_imports import cKDTree

from core import mesh_tools
from core.multizone_mesh import MultiZoneMesh
from .dg_volume import FACES, dofs as sample_count, groups

PARENTS = {5: 3, 9: 4, 10: 4, 12: 8, 13: 6, 14: 5}
EDGES = {5: ((0, 1), (1, 2), (2, 0)), 9: ((0, 1), (1, 2), (2, 3), (3, 0))}
SHAPES = {2: 3, 3: 5, 4: 9}
# Divisible by n cubed and by every pyramid denominator m * n for degrees 1 to 5.
SCALE = 60**3


def reference(kind, n):
    """Integer lattice coordinates in SU2 row order."""
    r = range(n + 1)
    if kind == 5:
        rows = [(i, j) for j in r for i in range(n + 1 - j)]
    elif kind == 9:
        rows = [(i, j) for j in r for i in r]
    elif kind == 10:
        rows = [(i, j, k) for k in r for j in range(n + 1 - k) for i in range(n + 1 - k - j)]
    elif kind == 13:
        rows = [(i, j, k) for k in r for j in r for i in range(n + 1 - j)]
    elif kind == 14:
        rows = [(i, j, k) for k in r for j in range(n + 1 - k) for i in range(n + 1 - k)]
    else:
        rows = [(i, j, k) for k in r for j in r for i in r]
    return np.asarray(rows, dtype=np.int64)


def weights(kind, n):
    """Corner weights of every lattice point. They add up to SCALE for every degree."""
    p = reference(kind, n)
    if kind in (5, 10):
        return np.column_stack((n - p.sum(axis=1), p)) * (SCALE // n)
    i, j = p[:, 0], p[:, 1]
    if kind == 13:
        base = np.column_stack((n - i - j, i, j))
        return np.column_stack((base * (n - p[:, 2:3]), base * p[:, 2:3])) * (SCALE // n**2)
    m = n - p[:, 2] if kind == 14 else n
    base = np.column_stack(((m - i) * (m - j), i * (m - j), i * j, (m - i) * j))
    if kind == 9:
        return base * (SCALE // n**2)
    if kind == 14:
        # The square shrinks towards the apex, where only the apex counts.
        size = np.maximum(m, 1)[:, None]
        return np.column_stack((base * (SCALE // (n * size)), p[:, 2] * (SCALE // n)))
    return np.column_stack((base * (n - p[:, 2:3]), base * p[:, 2:3])) * (SCALE // n**3)


def edge_weights(n):
    return np.column_stack((np.arange(n, -1, -1), np.arange(n + 1))) * (SCALE // n)


def corner_nodes(kind, n):
    """Row index of each cell corner in ordinary corner order."""
    w = weights(kind, n)
    return np.array([int(np.flatnonzero(w[:, c] == SCALE)[0]) for c in range(PARENTS[kind])])


def _powers(kind, q):
    if kind != 14:
        return reference(kind, q)
    r = range(q + 1)
    return np.array([(i, j, k) for i in r for j in r for k in range(q + 1 - max(i, j))])


def _collapsed(x):
    """Pyramid coordinates in which its levels are full squares."""
    u = 1 - x[:, 2]
    size = np.where(u > 1e-12, u, 1)
    return np.column_stack((x[:, 0] / size, x[:, 1] / size, x[:, 2]))


def _modes(kind, q, x, axis=None):
    """Modes spanning SU2's orthogonal basis, or one derivative.

    For pyramids x is collapsed. SU2 8.6.0 fem_standard_element.cpp 1271-1316
    multiplies the square modes i, j by (1 - t)^max(i, j). The first two
    derivatives are divided by (1 - t), which keeps them polynomial.
    """
    powers = _powers(kind, q)
    t = 2 * x - 1  # Centred monomials stay well conditioned up to degree 5.
    values, slopes = [], []
    for d in range(powers.shape[1]):
        e = powers[:, d]
        values.append(t[:, d : d + 1] ** e)
        slopes.append(2 * e * t[:, d : d + 1] ** np.maximum(e - 1, 0))
    if kind != 14:
        return np.prod([slopes[d] if d == axis else values[d] for d in range(len(values))], axis=0)
    level = np.maximum(powers[:, 0], powers[:, 1])
    u = 1 - x[:, 2:3]
    if axis is None:
        return values[0] * values[1] * values[2] * u**level
    lower = u ** np.maximum(level - 1, 0)
    if axis == 2:
        return values[0] * values[1] * (u**level * slopes[2] - level * lower * values[2])
    return (slopes[0] * values[1] if axis == 0 else values[0] * slopes[1]) * values[2] * lower


def _lagrange(kind, q, x, axis=None):
    nodes = reference(kind, q) / q
    if kind == 14:
        nodes = _collapsed(nodes)
    return np.linalg.solve(_modes(kind, q, nodes).T, _modes(kind, q, x, axis).T).T


def shape(kind, q, x):
    """Lagrange basis values of SU2's standard element at reference points x."""
    return _lagrange(kind, q, _collapsed(x) if kind == 14 else x)


def resample(kind, p, n):
    """Evaluate a degree p element on the lattice of degree n. Common points stay exact."""
    old, new = reference(kind, p), reference(kind, n)
    out = shape(kind, p, new / n)
    for r, x in enumerate(new * p):
        same = np.flatnonzero((old * n == x).all(axis=1))
        if len(same):
            out[r] = 0
            out[r, same[0]] = 1
    return out


def _line(m):
    t = np.arange(m + 1) / m
    return np.column_stack([comb(m, i) * t**i * (1 - t) ** (m - i) for i in range(m + 1)])


def _simplex(kind, m):
    from math import factorial

    p = reference(kind, m)
    full = np.column_stack((m - p.sum(axis=1), p))
    x = full / m
    out = np.ones((len(x), len(full)))
    for column, e in enumerate(full):
        scale = factorial(m)
        for value in e:
            scale //= factorial(int(value))
        out[:, column] = scale * np.prod(x ** e, axis=1)
    return out


class Jacobian:
    """Bernstein coefficients of the determinant: all positive proves a valid map."""

    def __init__(self, kind, q):
        self.kind = kind
        if kind in (5, 10):
            m = max((2 if kind == 5 else 3) * (q - 1), 1)
            x = reference(kind, m) / m
            self.inverse = np.linalg.inv(_simplex(kind, m))
        elif kind == 13:
            tri, line = 3 * q - 2, 3 * q - 1
            flat = reference(5, tri) / tri
            x = np.array([(*p, k / line) for k in range(line + 1) for p in flat])
            self.inverse = np.kron(np.linalg.inv(_line(line)), np.linalg.inv(_simplex(5, tri)))
        elif kind == 14:
            # With r = a (1 - c) and s = b (1 - c) the determinant is
            # det(x_a / (1 - c), x_b / (1 - c), x_c), a polynomial in a, b and c.
            side, line = 3 * q - 1, max(3 * q - 3, 1)
            r = range(side + 1)
            x = np.array([(i / side, j / side, k / line) for k in range(line + 1) for j in r for i in r])
            one = np.linalg.inv(_line(side))
            self.inverse = np.kron(np.linalg.inv(_line(line)), np.kron(one, one))
        else:
            dim = 2 if kind == 9 else 3
            m = dim * q - 1
            x = reference(kind, m) / m
            one = np.linalg.inv(_line(m))
            self.inverse = np.kron(one, one) if dim == 2 else np.kron(np.kron(one, one), one)
        self.slopes = [_lagrange(kind, q, x, axis) for axis in range(x.shape[1])]

    def check(self, points, names):
        """Points hold every geometry node of each element of this shape."""
        for start in range(0, len(points), 256):
            net = points[start : start + 256]
            net = net - net[:, :1]
            matrix = np.stack([np.einsum("sn,end->esd", s, net) for s in self.slopes], axis=2)
            coeff = np.linalg.det(matrix) @ self.inverse.T
            size = np.abs(coeff).max(axis=1)
            low = coeff.min(axis=1)
            if not np.isfinite(coeff).all() or np.any(low <= 1e-7 * size):
                bad = names[start + int(np.argmin(np.where(np.isfinite(low), low / np.maximum(size, 1e-300), -1)))]
                raise ValueError(
                    f"Cannot verify a positive Jacobian over FEM element {bad} "
                    f"(VTK type {self.kind})."
                )


def element(dim, index, order, kind, nodes):
    """Validate one native record. Returns (VTK type, geometry degree, solution degree, nodes)."""
    q, parent = kind // 100 + 1, kind % 100
    if parent not in ((5, 9) if dim == 2 else (10, 12, 13, 14)):
        raise ValueError("Unsupported high-order element type.")
    if order == 1:
        raise ValueError(
            f"FEM element {index} has a P0 solution. The solver divides by the solution degree when it "
            "places the samples (fem_standard_element.cpp 668), so it cannot write their coordinates."
        )
    if q not in (1, 2, 3) or order not in range(2, 7):
        raise ValueError(
            f"FEM element {index} is outside the checked range. Use geometry degree 1 to 3 with P1 through "
            "P5 solutions. The solver has no integration rule for curved tetrahedra above P5 with its "
            "default quadrature factor."
        )
    if len(nodes) != sample_count(parent, q) + 1 or nodes[-1] != index:
        raise ValueError("Expected ordered FEM element IDs and complete connectivity.")
    return parent, q, order - 1, tuple(nodes[:-1])


def _rows(kind, q, nodes):
    """Row order of a native record. Linear records list their corners instead."""
    if q > 1:
        return tuple(nodes)
    out = [None] * len(nodes)
    for node, row in zip(nodes, corner_nodes(kind, 1)):
        out[row] = node
    return tuple(out)


def _keys(corners, table):
    """Hashable identity of every lattice point from its nonzero corner weights."""
    return [tuple(sorted((corners[c], int(w)) for c, w in enumerate(row) if w)) for row in table]


def _cycle(nodes):
    start = nodes.index(min(nodes))
    return tuple(nodes[start:] + nodes[:start])


def _positive(cells, points):
    """Smallest signed corner measure of each linear display cell, relative to its edges."""
    corner = {
        5: [(0, 1, 2)],
        9: [(i, (i + 1) % 4, (i - 1) % 4) for i in range(4)],
        10: [(0, 1, 2, 3)],
        12: [(i, i // 4 * 4 + (i + 1) % 4, i // 4 * 4 + (i - 1) % 4, (i + 4) % 8) if i < 4
             else (i, 4 + (i - 1) % 4, 4 + (i + 1) % 4, i - 4) for i in range(8)],
        13: [(0, 2, 1, 3), (1, 0, 2, 4), (2, 1, 0, 5), (3, 4, 5, 0), (4, 5, 3, 1), (5, 3, 4, 2)],
        14: [(i, (i + 1) % 4, (i - 1) % 4, 4) for i in range(4)],
    }
    for kind, ids in cells.items():
        xyz = points[ids]
        for a, *rest in corner[kind]:
            edges = xyz[:, rest] - xyz[:, [a]]
            size = np.prod(np.linalg.norm(edges, axis=2), axis=1)
            yield kind, np.linalg.det(edges) / np.maximum(size, 1e-300)


def _subcells(kind, p):
    if kind in (5, 9):
        from .dg_affine import lattice

        return [(kind, lattice(kind, p)[1])]
    return groups(kind, p)[1]


class _Faces:
    """Positions on one face of an element, whatever its geometry degree."""

    def __init__(self):
        self.tables = {}

    def points(self, kind, q, net, local, n):
        key = kind, q, local, n
        if key not in self.tables:
            corners = reference(kind, 1)[corner_nodes(kind, 1)][list(local)]
            table = edge_weights(n) if len(local) == 2 else weights(SHAPES[len(local)], n)
            self.tables[key] = shape(kind, q, table @ corners / SCALE)
        return net[0] + self.tables[key] @ (net - net[0])


def parse(raw, dim, elements, points, markers):
    points = np.asarray(points, dtype=float)
    if not np.isfinite(points).all() or len(np.unique(points, axis=0)) != len(points):
        raise ValueError("Nonfinite or coincident curved FEM geometry.")
    top = max(e[2] for e in elements)  # The display mesh uses one lattice, so that it conforms.
    kinds = sorted({e[0] for e in elements})
    layouts = sorted({e[:2] for e in elements})
    scale = float(np.ptp(points, axis=0).max())
    size = len(points)
    elements = [(k, q, p, _rows(k, q, nodes)) for k, q, p, nodes in elements]
    for kind, q in layouts:
        names = [i for i, e in enumerate(elements) if e[:2] == (kind, q)]
        nodes = [elements[i][3] for i in names]
        if min(map(min, nodes)) < 0 or max(map(max, nodes)) >= size:
            raise ValueError("Unknown curved FEM geometry node.")
        Jacobian(kind, q).check(points[np.asarray(nodes)], names)

    degrees = sorted({e[2] for e in elements})
    table = {k: weights(*k) for k in layouts}
    at = {k: corner_nodes(*k) for k in layouts}
    fine = {(k, p): weights(k, p) for k in kinds for p in degrees}
    values = {(k, q, p): shape(k, q, reference(k, p) / p) for k, q in layouts for p in degrees}
    split = {(k, p): _subcells(k, p) for k in kinds for p in degrees}
    known, roles, seen, exterior = {}, {}, set(), {}
    shared, display, support = {}, [], []
    known_samples, samples = {}, []
    blocks, cells, local = [], [], []
    native, native_types, stacks = [], [], {}
    faces_at = _Faces()
    offset = shown_offset = 0
    for index, (kind, q, p, nodes) in enumerate(elements):
        if len(set(nodes)) != len(nodes):
            raise ValueError("Repeated geometry node in a curved FEM element.")
        corners = [nodes[i] for i in at[kind, q]]
        for node, key in zip(nodes, _keys(corners, table[kind, q])):
            if known.setdefault(key, node) != node or roles.setdefault(node, key) != key:
                raise ValueError("Curved FEM neighbours disagree in a shared face or edge node.")
        net = points[list(nodes)]
        for face in EDGES[kind] if dim == 2 else FACES[kind]:
            side = [corners[i] for i in face]
            ring = tuple(side) if dim == 2 else _cycle(side)
            back = tuple(side[::-1]) if dim == 2 else _cycle(side[::-1])
            if ring in seen:
                raise ValueError("Duplicate or inconsistently oriented curved FEM face.")
            seen.add(ring)
            other = exterior.pop(back, None)
            if other is None:
                exterior[ring] = frozenset(side), q, index
            elif other[1] != q:
                # SU2 joins faces by their corners only and would run with a gap here.
                far = elements[other[2]]
                far_corners = [far[3][i] for i in at[far[:2]]]
                n = max(q, other[1])
                here = faces_at.points(kind, q, net, tuple(face), n)
                there = faces_at.points(*far[:2], points[list(far[3])],
                                        tuple(far_corners.index(c) for c in side), n)
                if np.abs(here - there).max() > 1e-9 * scale:
                    raise ValueError(
                        f"FEM elements {other[2]} and {index} have geometry degrees {other[1]} and {q}, "
                        "and their shared face has two different shapes. The solver would run with a gap."
                    )
        for key, point in zip(_keys(corners, fine[kind, p]), net[0] + values[kind, q, p] @ (net - net[0])):
            if key not in known_samples:
                known_samples[key] = len(samples)
                samples.append(point)
        blocks.append((kind, *(known_samples[key] for key in _keys(corners, fine[kind, p]))))
        for shape_type, subs in split[kind, p]:
            native.append((subs + offset).ravel())
            native_types.extend([shape_type] * len(subs))
        stacks.setdefault((kind, p), []).append((offset, shown_offset))
        offset += len(blocks[-1]) - 1
        xyz = net[0] + values[kind, q, top] @ (net - net[0])
        ids = []
        for key, point in zip(_keys(corners, fine[kind, top]), xyz):
            if key not in shared:
                shared[key] = len(display)
                display.append(point)
                support.append(frozenset(c for c, _ in key))
            ids.append(shared[key])
        for shape_type, subs in split[kind, top]:
            for sub in subs:
                cells.append((shape_type, *(ids[i] for i in sub)))
            local.append((subs + shown_offset).ravel())
        shown_offset += len(ids)
    if len(roles) != size:
        raise ValueError("Unused curved FEM geometry nodes.")
    display = np.asarray(display)
    grouped = {k: np.asarray([c[1:] for c in cells if c[0] == k])
               for k in sorted({c[0] for c in cells})}
    for kind, measure in _positive(grouped, display):
        if not np.isfinite(measure).all() or np.any(measure <= 1e-9):
            raise ValueError("Non-convex or degenerate curved FEM display subcells. Refine the curved cells.")

    # Faces of display subcells without a neighbour form the display boundary.
    from core.su2_quality import FACES as LINEAR

    outside = {}
    for kind, *ids in cells:
        for face in EDGES[kind] if dim == 2 else LINEAR[kind]:
            side = tuple(ids[i] for i in face)
            key = frozenset(side)
            if outside.pop(key, None) is None:
                outside[key] = side
    owned = {}
    parents = {item[0]: ring for ring, item in exterior.items()}
    for side in outside.values():
        face = frozenset().union(*(support[i] for i in side))
        if face not in parents:
            raise ValueError("Curved FEM display subcells do not meet on an interior face.")
        owned.setdefault(face, []).append(side)

    rows = []
    for name, faces in markers:
        shown = []
        for tag, *nodes in faces:
            parent = tag % 100
            count = {3: 2, 5: 3, 9: 4}.get(parent)
            q = tag // 100 + 1
            if count is None or q > 3 or (dim == 2) != (parent == 3):
                raise ValueError("Unsupported FEM boundary face type.")
            if parent == 3:
                if len(nodes) != q + 1:
                    raise ValueError("Incomplete curved boundary edge.")
                corners = [nodes[0], nodes[-1]]
                scaled = edge_weights(q)
            else:
                if len(nodes) != sample_count(parent, q):
                    raise ValueError("Incomplete curved boundary face.")
                nodes = _rows(parent, q, nodes)
                corners = [nodes[i] for i in corner_nodes(parent, q)]
                scaled = weights(parent, q)
            if any(known.get(k) != n for k, n in zip(_keys(corners, scaled), nodes)):
                raise ValueError("Curved boundary nodes differ from the volume mesh.")
            ring = tuple(corners) if dim == 2 else _cycle(corners)
            if ring not in exterior:
                raise ValueError("Invalid curved FEM boundary face or orientation.")
            if exterior[ring][1] != q:
                raise ValueError("The solver needs boundary faces with the geometry degree of their volume element.")
            shown.extend(owned[exterior.pop(ring)[0]])
        rows.append((name, shown))
    if exterior:
        raise ValueError("Incomplete curved FEM boundaries.")

    lines = [f"NDIME= {dim}", f"NELEM= {len(cells)}"]
    lines.extend(" ".join(map(str, c)) + f" {i}" for i, c in enumerate(cells))
    lines.append(f"NPOIN= {len(display)}")
    lines.extend(" ".join(repr(float(v)) for v in x) + f" {i}" for i, x in enumerate(display))
    lines.append(f"NMARK= {len(rows)}")
    for name, faces in rows:
        lines.extend((f"MARKER_TAG= {name}", f"MARKER_ELEMS= {len(faces)}"))
        lines.extend(f"{SHAPES[len(f)] if dim == 3 else 3} " + " ".join(map(str, f)) for f in faces)
    mesh = MultiZoneMesh.parse([s + "\n" for s in lines])
    reports = mesh_tools.check(mesh)
    zone = mesh.zones[0]
    if reports[0]["coincident_points"] or reports[0]["unused_points"]:
        raise ValueError("Duplicate or unused curved display points.")
    zone.su2_fem_curved = dict(
        blocks=blocks, samples=np.asarray(samples), top=top, count=shown_offset,
        local=np.concatenate(local).astype(np.int64), native=np.concatenate(native).astype(np.int64),
        types=np.asarray(native_types, dtype=np.uint8),
        stacks={key: np.asarray(rows, dtype=np.int64) for key, rows in stacks.items()})
    zone.su2_fem = dict(
        degree=top if len(degrees) == 1 else None,
        geometry_degree=max(q for _, q in layouts),
        dofs=offset,
        native_elements=len(elements),
        native_points=size,
        display_cells=len(cells),
        display_points=len(display),
        probe_ids="display subcells",
        sha256=sha256(raw).hexdigest(),
    )
    if len(degrees) > 1:
        used = [e[2] for e in elements]
        zone.su2_fem.update(degree_counts={str(p): used.count(p) for p in degrees}, display_degree=top,
                            interpolated_elements=sum(p != top for p in used))
    if len({q for _, q in layouts}) > 1:
        used = [e[1] for e in elements]
        zone.su2_fem["geometry_degree_counts"] = {str(q): used.count(q) for q in sorted(set(used))}
    reports[0]["native_fem"] = zone.su2_fem.copy()
    return mesh, set(zone.marker_names()), reports


def extract(zone, columns, corners):
    """Match restart blocks to elements, in any order, by all of their samples.

    The DG element fields keep the written samples and SU2's own subcells. Where
    solution degrees differ, the mesh view needs one lattice: elements of lower
    degree are evaluated there with their own Lagrange basis.
    """
    from .dg_affine import IDS, TYPES
    from .dg_results import PREFIX, _summary, corner_order
    from .dg_tensor import SAMPLES, XYZ

    layout = zone.su2_fem_curved
    names = "xyz"[: zone.ndime]
    if any(k not in columns for k in names):
        raise ValueError("Curved DG restart needs every coordinate.")
    xyz = np.column_stack([columns[k] for k in names])
    for key, values in columns.items():
        if len(values) != len(xyz) or not np.isfinite(values).all():
            raise ValueError("Incomplete or nonfinite DG data for " + key)
    pts = layout["samples"]
    tol = np.ptp(pts, axis=0).max() * 1e-9
    dist, ids = cKDTree(pts).query(xyz, k=2)
    if np.any(dist[:, 0] > tol) or np.any(dist[:, 1] <= tol):
        raise ValueError("Unexpected curved DG coordinates.")

    class Blocks:
        elements = layout["blocks"]

    order = corner_order(Blocks, ids[:, 0])
    top, local = layout["top"], layout["local"]
    parts = []
    for (kind, p), starts in layout["stacks"].items():
        source = order[starts[:, :1] + np.arange(sample_count(kind, p))]
        target = starts[:, 1:] + np.arange(sample_count(kind, top))
        parts.append((source, target, None if p == top else resample(kind, p, top).T))

    def shown(values):
        values = np.asarray(values)
        out = np.empty(layout["count"], dtype=float)
        for source, target, table in parts:
            out[target] = values[source] if table is None else values[source] @ table
        return out[local]

    cells = np.fromiter((i for c in zone.elements for i in c[1:]), dtype=np.int64, count=len(local))
    place = np.asarray(zone.points, dtype=float)[cells]
    selected = {k: place[:, i] for i, k in enumerate(names)}
    selected.update((k, shown(v)) for k, v in columns.items() if k not in names and k != "PointID")
    out = _summary(zone, selected, corners=corners)
    if corners is not None:
        corners[XYZ] = xyz if zone.ndime == 3 else np.column_stack((xyz, np.zeros(len(xyz))))
        corners[TYPES] = layout["types"]
        corners[IDS] = order[layout["native"]]
        for key, values in columns.items():
            if PREFIX + key in corners:
                corners[SAMPLES + PREFIX + key] = np.asarray(values)
    return out
