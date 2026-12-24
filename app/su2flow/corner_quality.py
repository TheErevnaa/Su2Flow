"""Signed edge determinants at linear SU2 cell corners, independent of solver winding checks."""

import numpy as np

# Origin followed by three adjacent vertices. Use right-handed edge order on
# the canonical SU2 shapes. Pyramids have four edges at the apex, so only
# their four base corners have a unique three-edge determinant.
CORNERS = {
    10: ((0, 1, 2, 3), (1, 2, 0, 3), (2, 0, 1, 3), (3, 0, 2, 1)),
    12: (
        (0, 1, 3, 4),
        (1, 2, 0, 5),
        (2, 3, 1, 6),
        (3, 0, 2, 7),
        (4, 7, 5, 0),
        (5, 4, 6, 1),
        (6, 5, 7, 2),
        (7, 6, 4, 3),
    ),
    13: ((0, 2, 1, 3), (1, 0, 2, 4), (2, 1, 0, 5), (3, 4, 5, 0), (4, 5, 3, 1), (5, 3, 4, 2)),
    14: ((0, 1, 3, 4), (1, 2, 0, 4), (2, 3, 1, 4), (3, 0, 2, 4)),
}


def empty():
    return dict(
        samples=0,
        minimum=None,
        worst_cell=None,
        worst_local_node=None,
        mixed=[],
        singular=[],
        uniformly_reversed=0,
    )


def determinants(kind, vertices):
    """The scaled determinant at each corner of a bounded batch of cells."""
    corners = CORNERS[kind]
    values = np.empty((len(vertices), len(corners)))
    for j, (origin, a, b, c) in enumerate(corners):
        edges = vertices[:, [a, b, c]] - vertices[:, origin, None, :]
        lengths = np.hypot.reduce(edges, axis=2, keepdims=True)
        np.divide(edges, lengths, out=edges, where=lengths > 0)
        values[:, j] = np.einsum("ij,ij->i", np.cross(edges[:, 0], edges[:, 1]), edges[:, 2])
    return values


def update(report, kind, vertices, ids, values=None):
    """Accumulate one bounded batch from the existing orientation audit. ``values``: its determinants, when known."""
    corners = CORNERS[kind]
    if values is None:
        values = determinants(kind, vertices)
    # The tolerance only separates roundoff at zero from a reliable sign.
    tol = 128 * np.finfo(float).eps
    if not np.isfinite(values).all():
        raise ValueError("Cannot normalize a nonfinite cell corner. Check the mesh coordinates.")
    pos = values > tol
    neg = values < -tol
    mixed = pos.any(axis=1) & neg.any(axis=1)
    singular = (~(pos | neg)).any(axis=1)
    report["samples"] += values.size
    report["mixed"].extend(ids[mixed].tolist())
    report["singular"].extend(ids[singular].tolist())
    report["uniformly_reversed"] += int(neg.all(axis=1).sum())
    i, j = np.unravel_index(values.argmin(), values.shape)
    if report["minimum"] is None or values[i, j] < report["minimum"]:
        report.update(
            minimum=float(values[i, j]), worst_cell=int(ids[i]), worst_local_node=corners[j][0]
        )
