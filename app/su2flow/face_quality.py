"""Offline linear SU2 face diagnostics. No geometry or solver input mutations."""

import numpy as np

from core.mesh_faces import spread
from .mesh_scale import zone_feet

BATCH = 16384


ANGLE_NOTE = (
    'The internal face angle measures how far the line joining cell centres deviates '
    'from the face normal. Ideally it is 0°. SU2 Orthogonality is an area-weighted '
    'angle on dual control volumes. Ideally it is 90°. The two angles need not add up to 90°.'
)


def _dot(a, b):
    return np.einsum("...i,...i->...", a, b)


def _quads(face, ids, owners, report, flags):
    # Opposite corners define the two triangles of each diagonal split.
    edges = np.roll(face, -1, axis=1) - face
    normals = np.cross(edges, np.roll(edges, -1, axis=1))
    overall = normals.sum(axis=1)
    valid = (_dot(normals, overall[:, None]) > 0).all(axis=1)
    report["quadrilaterals"] += len(face)
    report["invalid_quads"] += int((~valid).sum())
    for i in np.flatnonzero(~valid):
        flags.update(owners(i))
    if valid.any():
        first, second = normals[:, :2], normals[:, 2:]
        angles = np.degrees(
            np.arctan2(np.linalg.norm(np.cross(first, second), axis=2), _dot(first, second))
        )
        peak = angles.max(axis=1)
        peak[~valid] = -1
        index = int(peak.argmax())
        current = report["maximum_warpage_deg"]
        if current is None or peak[index] > current:
            report.update(
                maximum_warpage_deg=float(peak[index]),
                worst_quad_nodes=ids[index].tolist(),
                worst_quad_cells=owners(index),
            )
    return overall


def _batch(points, faces, group, chosen, report, flags):
    ids, width = group.nodes[chosen], group.width
    face = points[ids]
    rel = face - face[:, :1]
    if width == 4:
        normal = _quads(rel, ids, lambda i: group.cells_of(chosen[i]), report, flags)
    elif width == 3:
        normal = np.cross(rel[:, 1], rel[:, 2])
    else:
        edge = rel[:, 1]
        normal = np.column_stack((edge[:, 1], -edge[:, 0], np.zeros(len(edge))))
    if group.count[chosen[0]] != 2:
        return
    # Require strict separation from the entire shared face plane. This
    # deliberately avoids extrapolation from just two cell centroids.
    other = np.concatenate([faces.others(group, chosen, side) for side in (0, 1)], axis=1)
    other = points[other] - face[:, :1]
    scale = np.linalg.norm(normal, axis=1) * np.linalg.norm(rel, axis=2).max(axis=1)
    tolerance = 128 * np.finfo(float).eps * scale
    valid = scale > 0
    if width == 4:
        planar = np.abs(_dot(rel, normal[:, None])).max(axis=1) <= tolerance
        report["nonplanar_internal_quads"] += int((valid & ~planar).sum())
        valid &= planar
    distance = _dot(other, normal[:, None])
    same = valid & ((distance.min(axis=1) > tolerance) | (distance.max(axis=1) < -tolerance))
    report["same_side"] += int(same.sum())
    flags.update(group.cell[chosen[same]].ravel().tolist())


def _empty():
    return dict(
        quadrilaterals=0,
        maximum_warpage_deg=None,
        worst_quad_nodes=[],
        worst_quad_cells=[],
        invalid_quads=0,
        nonplanar_internal_quads=0,
        same_side=0,
    )


def audit(zone, points, faces):
    """Reuse the faces of the zone. Count a shared quadrilateral once."""
    report, flags = _empty(), set()
    # Batches keep the order they always had: a full one counts from its last face, the rest follow.
    # It decides which of several equally warped faces is named.
    batches, first = [], []
    for width, group in faces.groups.items():
        pair = group.count == 2
        extra = np.zeros(len(group), dtype=np.int64)
        for side in (0, 1):
            extra[pair] += faces.table.sizes[group.cell[pair, side]] - width
        for size in np.unique(extra[pair]).tolist():
            first.append(np.flatnonzero(pair & (extra == size)))
            batches.append(group)
        if width == 4 and not pair.all():
            first.append(np.flatnonzero(~pair))
            batches.append(group)
    order = []
    for group, rows in zip(batches, first):
        for start in range(0, len(rows), BATCH):
            chosen = rows[start : start + BATCH]
            late = len(chosen) < BATCH
            order.append((late, int(group.seq[rows[0] if late else chosen[-1]]), group, chosen))
    order.sort(key=lambda row: row[:2])

    def check(_late, _seq, group, chosen):
        part, found = _empty(), set()
        _batch(points, faces, group, chosen, part, found)
        return part, found

    for part, found in spread(check, order, "shape of the faces"):
        flags |= found
        peak = report["maximum_warpage_deg"]
        if part["maximum_warpage_deg"] is not None and (peak is None or part["maximum_warpage_deg"] > peak):
            report.update({key: part[key] for key in ("maximum_warpage_deg", "worst_quad_nodes", "worst_quad_cells")})
        for key in ("quadrilaterals", "invalid_quads", "nonplanar_internal_quads", "same_side"):
            report[key] += part[key]
    report["flagged_cells"] = sorted(flags)
    return report


def diagnostics(zone, non_orth=70.0, skew=4.0, **settings):
    from core.su2_quality import diagnostics as original
    from .periodic import audit as pairs
    from .periodic_sector import audit as sectors

    # The typed periodic values belong to the coordinates SU2_CFD computes with, feet for a US case.
    placed = zone_feet(zone) if settings.pop("us", False) else zone
    periodic = settings.pop("periodic", ())
    report = original(zone, non_orth, skew, **settings)
    report["periodic"] = pairs(placed, periodic)
    report["angle_note"] = ANGLE_NOTE
    faces = report["orientation"]["face_geometry"]
    corners = report["orientation"]["cells"]["corner_quality"]
    shapes = report["orientation"]["cell_shapes"]["flagged_cells"]
    if faces["flagged_cells"] or corners["mixed"] or corners["singular"] or shapes:
        report["flagged_cells"] = sorted(
            set(report["flagged_cells"]).union(faces["flagged_cells"], corners["mixed"], corners["singular"], shapes)
        )
    from .cell_jacobian import audit as inside

    report["orientation"]["cells"]["inside"] = found = inside(
        zone.elements, np.asarray(zone.points, dtype=float)[:, : zone.ndime], (*corners["mixed"], *corners["singular"])
    )
    report["flagged_cells"] = sorted(set(report["flagged_cells"]).union(found["folded"]))
    report["sectors"] = sectors(placed, periodic)
    return report
