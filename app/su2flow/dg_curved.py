"""Uniform P2/P3 solutions on two-dimensional biquadratic SU2 quadrilaterals."""

from hashlib import sha256
import numpy as np
from su2flow.late_imports import cKDTree

from core import mesh_tools
from core.multizone_mesh import MultiZoneMesh
from .dg_affine import lattice


def _weights(t):
    return np.column_stack(((1 - t) * (1 - 2 * t), 4 * t * (1 - t), t * (2 * t - 1)))


def _jacobian(net, scale):
    # The determinant is bicubic. A positive Bernstein control net proves
    # positivity over the entire element, including between solution samples.
    t = np.linspace(0, 1, 4)
    bern = np.column_stack(
        ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3)
    )
    inv = np.linalg.inv(bern)
    basis = _weights(t)
    deriv = np.column_stack((4 * t - 3, 4 - 8 * t, 4 * t - 1))
    x, y = net.T.reshape(2, 3, 3)
    du, dv = basis @ (x, y) @ deriv.T, deriv @ (x, y) @ basis.T
    det = du[0] * dv[1] - du[1] * dv[0]
    coeff = inv @ det @ inv.T
    if not np.isfinite(coeff).all() or np.min(coeff) <= 1e-12 * scale**2:
        raise ValueError(
            "Cannot verify a positive Jacobian over the quadratic FEM element."
        )


def parse(raw, degree, elements, points, markers):
    """Build conforming display subcells on the solution lattice only."""
    if degree not in (2, 3):
        raise ValueError(
            "Quadratic high-order geometry needs uniform P2 or P3 solution quads."
        )
    points = np.asarray(points, dtype=float)
    if not np.isfinite(points).all() or len(np.unique(points, axis=0)) != len(points):
        raise ValueError("Nonfinite or coincident quadratic FEM geometry.")
    roles, owners = {}, {}
    edges = ((0, 1, 2), (2, 5, 8), (8, 7, 6), (6, 3, 0))
    for index, nodes in enumerate(elements):
        if len(set(nodes)) != 9 or min(nodes) < 0 or max(nodes) >= len(points):
            raise ValueError("Expected nine distinct quadratic FEM geometry nodes.")
        for i in (0, 2, 6, 8):
            if roles.setdefault(nodes[i], "corner") != "corner":
                raise ValueError("Inconsistent quadratic FEM corner.")
        if nodes[4] in roles:
            raise ValueError("Reused quadratic FEM interior node.")
        roles[nodes[4]] = "interior"
        for a, b, c in edges:
            u, mid, v = nodes[a], nodes[b], nodes[c]
            key = tuple(sorted((u, v)))
            if roles.setdefault(mid, key) != key:
                raise ValueError("Reused quadratic FEM midpoint.")
            sides = owners.setdefault(key, [])
            if sides and (len(sides) > 1 or sides[0] != (v, mid, u)):
                raise ValueError(
                    "Quadratic FEM faces disagree in midpoint or orientation."
                )
            sides.append((u, mid, v))
    if len(roles) != len(points):
        raise ValueError("Unused quadratic FEM nodes.")
    exterior = {v[0] for v in owners.values() if len(v) == 1}
    uv, subs = lattice(9, degree)
    shape = (_weights(uv[:, 1])[:, :, None] * _weights(uv[:, 0])[:, None, :]).reshape(
        -1, 9
    )
    n = degree + 1
    maps = []
    display, shared, boundary = [], {}, {}
    scale = float(np.ptp(points, axis=0).max())
    for index, nodes in enumerate(elements):
        net = points[nodes]
        _jacobian(net - net[0], scale)
        xyz = net[0] + shape @ (net - net[0])
        ids = []
        for local, pt in enumerate(xyz):
            j, i = divmod(local, n)
            if i in (0, degree) and j in (0, degree):
                key = ("point", nodes[6 * (j // degree) + 2 * (i // degree)])
            elif i in (0, degree) or j in (0, degree):
                if i in (0, degree):
                    a, b, k = nodes[2 * (i // degree)], nodes[6 + 2 * (i // degree)], j
                else:
                    a, b, k = nodes[6 * (j // degree)], nodes[6 * (j // degree) + 2], i
                key = ("edge", a, b, k) if a < b else ("edge", b, a, degree - k)
            else:
                key = ("inside", index, local)
            if key not in shared:
                shared[key] = len(display)
                display.append(pt)
            ids.append(shared[key])
        array = np.asarray(ids).reshape(n, n)
        for edge, line in zip(
            edges, (array[0, :], array[:, -1], array[-1, ::-1], array[::-1, 0])
        ):
            side = tuple(nodes[i] for i in edge)
            if side in exterior:
                boundary[side] = list(zip(line, line[1:]))
        maps.append(ids)
    maps = np.asarray(maps)
    if not any(len(sides) == 2 for sides in owners.values()):
        raise ValueError("Quadratic FEM needs a shared edge between cells.")
    cells = maps[:, subs].reshape(-1, 4)
    vertices = np.asarray(display)[cells]
    sides = np.roll(vertices, -1, axis=1) - vertices
    turn = np.roll(sides, -1, axis=1)
    cross = sides[:, :, 0] * turn[:, :, 1] - sides[:, :, 1] * turn[:, :, 0]
    if not np.isfinite(cross).all() or np.any(cross <= 1e-12 * scale**2):
        raise ValueError("Non-convex or degenerate quadratic FEM display subcells.")
    lines = ["NDIME= 2", f"NELEM= {len(cells)}"]
    lines.extend(
        "9 " + " ".join(map(str, cell)) + f" {i}" for i, cell in enumerate(cells)
    )
    lines.append(f"NPOIN= {len(display)}")
    lines.extend(f"{x} {y} {i}" for i, (x, y) in enumerate(display))
    lines.append(f"NMARK= {len(markers)}")
    for name, faces in markers:
        lines.extend((f"MARKER_TAG= {name}", f"MARKER_ELEMS= {len(faces) * degree}"))
        for face in faces:
            if face not in boundary:
                raise ValueError("Invalid quadratic boundary orientation or midpoint.")
            lines.extend(f"3 {a} {b}" for a, b in boundary.pop(face))
    if boundary:
        raise ValueError("Missing quadratic boundary edges.")
    mesh = MultiZoneMesh.parse([s + "\n" for s in lines])
    reports = mesh_tools.check(mesh)
    zone = mesh.zones[0]
    if reports[0]["coincident_points"] or reports[0]["unused_points"]:
        raise ValueError("Duplicate or unused quadratic display points.")
    zone.su2_fem_lattice = maps
    zone.su2_fem = dict(
        degree=degree,
        geometry_degree=2,
        dofs=int(maps.size),
        native_elements=len(elements),
        native_points=len(points),
        display_cells=len(cells),
        display_points=len(display),
        probe_ids="display subcells",
        sha256=sha256(raw).hexdigest(),
    )
    reports[0]["native_fem"] = zone.su2_fem.copy()
    return mesh, set(zone.marker_names()), reports


def extract(zone, columns, corners):
    from .dg_results import _summary, PREFIX, corner_order
    from .dg_tensor import XYZ, SAMPLES
    from .dg_affine import TYPES, IDS

    maps = zone.su2_fem_lattice
    if "x" not in columns or "y" not in columns:
        raise ValueError("Quadratic DG restart needs both coordinates.")
    xy = np.column_stack((columns["x"], columns["y"]))
    for key, values in columns.items():
        if len(values) != len(xy) or not np.isfinite(values).all():
            raise ValueError("Incomplete or nonfinite DG data for " + key)
    pts = np.asarray(zone.points)[:, :2]
    tol = np.ptp(pts, axis=0).max() * 1e-9
    dist, ids = cKDTree(pts).query(xy, k=2)
    if np.any(dist[:, 0] > tol) or np.any(dist[:, 1] <= tol):
        raise ValueError("Unexpected quadratic DG coordinates.")

    # Match each solution block by its complete set of display vertex IDs.
    class Blocks:
        elements = [(9, *row) for row in maps]

    order = corner_order(Blocks, ids[:, 0]).reshape(maps.shape)
    _, subs = lattice(9, zone.su2_fem["degree"])
    idx = order[:, subs].ravel()
    out = _summary(
        zone, {k: np.asarray(v)[idx] for k, v in columns.items()}, corners=corners
    )
    if corners is not None:
        corners[XYZ] = np.column_stack((xy, np.zeros(len(xy))))
        corners[TYPES] = np.full(len(idx) // 4, 9, dtype=np.uint8)
        corners[IDS] = idx
        for key, values in columns.items():
            if PREFIX + key in corners:
                corners[SAMPLES + PREFIX + key] = np.asarray(values)
    return out
