"""Geometry of coupled surfaces: fluid-structure, heat transfer, sliding, mixing-plane and actuator-disk pairs.

SU2 8.6.0 (Common/src/interface_interpolation) starts every search at the nearest donor point and
sets no limit on its distance. Every message is an advisory. Meshes are read at their initial position.
"""
import numpy as np
from su2flow.late_imports import cKDTree

from core.mesh_arrays import table
from core.su2_quality import FACES
from .interface_geometry import _measures, surface
from .periodic import check_jump, coordinates

SLOPE = .2              # advisory share of the face normal along the relative motion
DISK_TOLERANCE = .1     # Common/src/geometry/CPhysicalGeometry.cpp 6448, a fixed distance
INTERFACE_KEYS = ('MARKER_ZONE_INTERFACE', 'MARKER_CHT_INTERFACE')


def outward(zone, name):
    """Surface of one marker with face normals pointing out of the zone.

    Only cells that touch the marker with enough points are visited one by one.
    """
    side = surface(zone, name)
    faces = [f[1:] for m in zone.markers if m.name == name for f in m.cells]
    cells = table(zone.elements)
    size, centre, normal = _measures(side)
    owners = np.full(len(faces), -1, dtype=np.int64)
    repeated = 0
    if len(cells):
        mask = np.zeros(len(zone.points), dtype=np.int64)
        mask[np.array(sorted({i for f in faces for i in f}), dtype=np.int64)] = 1
        running = np.concatenate(([0], np.cumsum(mask[cells.connectivity])))
        touching = np.flatnonzero(running[cells.offsets[1:]] - running[cells.offsets[:-1]] >= zone.ndime)
        wanted = {frozenset(f): k for k, f in enumerate(faces)}
        for c in touching.tolist():
            kind, *ids = cells[c]
            for local in FACES.get(kind, ()):
                k = wanted.get(frozenset(ids[j] for j in local))
                if k is None:
                    continue
                repeated += owners[k] >= 0
                owners[k] = c
    known = np.flatnonzero(owners >= 0)
    for k in known.tolist():
        inside = coordinates(zone, cells[int(owners[k])][1:]).mean(axis=0)
        reference = np.zeros(3)
        reference[:zone.ndime] = inside
        if normal[k] @ (centre[k] - reference) < 0:
            normal[k] = -normal[k]
    points = side['points']
    edges = np.array([max(np.linalg.norm(points[a] - points[b]) for a, b in zip(f, (*f[1:], f[0])))
                      for f in side['faces']])
    reach = np.zeros(len(points))       # longest edge of the faces at each point
    for f, length in zip(side['faces'], edges.tolist()):
        for i in f:
            reach[i] = max(reach[i], length)
    return dict(side, size=size, centre=centre, normal=normal, known=owners >= 0, reach=reach,
                without_cell=int((owners < 0).sum()), inside_zone=int(repeated))


def _facing(a, b):
    """Area share of side a whose nearest partner face points the same way out of its own zone."""
    gap, j = cKDTree(b['centre']).query(a['centre'])
    dot = (a['normal'] * b['normal'][j]).sum(axis=1)
    span = (lambda v: v) if a['dimension'] == 2 else np.sqrt
    near = gap < np.maximum(span(a['size']), span(b['size'][j]))
    usable = near & a['known'] & b['known'][j] & (np.abs(dot) > .5)
    total = a['size'][usable].sum()
    return float(a['size'][usable & (dot > 0)].sum() / total) if total else None


def _reach(target, donor):
    distance, j = cKDTree(donor['points']).query(target['points'])
    return float(distance.max()), int((distance > donor['reach'][j]).sum())


def _relative(a, b):
    """Difference of two zone motions as (rate, origin, translation), or a reason text."""
    zero = dict(rate=[0.] * 3, origin=[0.] * 3, translation=[0.] * 3)
    a, b = a or zero, b or zero
    shift = np.subtract(a['translation'], b['translation'])
    ra, rb = np.array(a['rate'], float), np.array(b['rate'], float)
    if np.allclose(ra, rb, atol=0, rtol=1e-9) and np.allclose(a['origin'], b['origin']):
        return np.zeros(3), np.zeros(3), shift
    # w_a x (x - o_a) - w_b x (x - o_b) = (w_a - w_b) x x + constant
    return ra - rb, np.zeros(3), shift - np.cross(ra, a['origin']) + np.cross(rb, b['origin'])


def _sliding(side, label, rate, shift):
    """Share of one side that the relative motion of the zones pushes through or away from the other."""
    velocity = np.cross(rate, side['centre']) + shift
    speed = np.linalg.norm(velocity, axis=1)
    moving = speed > 1e-9 * max(float(speed.max(initial=0.)), 1e-300)
    if not moving.any():
        return 0., []
    along = np.zeros(len(speed))
    along[moving] = np.abs((velocity[moving] * side['normal'][moving]).sum(axis=1)) / speed[moving]
    share = float(side['size'][along > SLOPE].sum() / side['size'].sum())
    if share > .01:
        return share, [f'{100 * share:.1f}% of {label} is not parallel to the relative motion of the two zones. '
                       'A sliding surface must be swept by the motion']
    return share, []


def _span(side, motion):
    """Angle in degrees that a side covers about the rotation axis, from the largest empty gap."""
    rate = np.array(motion['rate'], float)
    axis = rate / np.linalg.norm(rate)
    rel = side['points'] - np.array(motion['origin'], float)
    rel = rel - np.outer(rel @ axis, axis)
    radius = np.linalg.norm(rel, axis=1)
    rel = rel[radius > 1e-6 * max(float(radius.max(initial=0.)), 1e-300)]
    if len(rel) < 3:
        return None
    first = rel[0] / np.linalg.norm(rel[0])
    angle = np.sort(np.degrees(np.arctan2(rel @ np.cross(axis, first), rel @ first)))
    gaps = np.diff(np.append(angle, angle[0] + 360))
    # A full ring leaves one ordinary step as its largest gap.
    typical = np.median(gaps[gaps > 1e-6]) if (gaps > 1e-6).any() else 360.
    return 360. if gaps.max() <= 3 * typical else float(360 - gaps.max())


def pair(a, b, names, settings=None):
    """Measurements of one interface between two prepared sides."""
    settings = settings or {}
    if a['dimension'] != b['dimension']:
        raise ValueError('The interface joins a 2D and a 3D zone.')
    notes = []
    for side, name in ((a, names[0]), (b, names[1])):
        if side['without_cell']:
            notes.append(f'{side["without_cell"]} faces of {name} belong to no cell')
        if side['inside_zone']:
            notes.append(f'{side["inside_zone"]} faces of {name} have cells of the same zone on both sides')
    same = max((v for v in (_facing(a, b), _facing(b, a)) if v is not None), default=None)
    if same is not None and same > .01:
        notes.append(f'the zones lie on the same side of {100 * same:.1f}% of the surface, so the meshes overlap')
    distances = {}
    for target, donor, donor_side, target_side in ((names[1], names[0], a, b), (names[0], names[1], b, a)):
        worst, far = _reach(target_side, donor_side)
        distances[f'{donor} to {target}'] = worst
        if far:
            notes.append(f'{far} points of {target} are farther from the nearest point of {donor} than the faces there '
                         'are long. The solver extrapolates or copies the nearest value without an error')
    motions = settings.get('motion') or (None, None)
    rate, _, shift = _relative(*motions)
    result = dict(same_side=same, nearest_point=distances)
    if rate.any() or shift.any():
        moved = {}
        for side, name in ((a, names[0]), (b, names[1])):
            moved[name], text = _sliding(side, name, rate, shift)
            notes.extend(text)
        result['not_swept'] = moved
        if rate.any() and settings.get('moves'):
            turning = next(m for m in motions if m and any(m['rate']))
            spans = [_span(s, turning) for s in (a, b)]
            result['angle_covered_deg'] = dict(zip(names, spans))
            if any(v is not None and v < 359 for v in spans):
                notes.append('the surfaces do not cover a full circle. The solver does not repeat periodic sectors across a '
                             'moving zone interface, so the sides separate as the zone turns')
    result['advisories'] = notes
    return result


def disk(zone, left, right):
    """Shape and orientation of one MARKER_ACTDISK pair (inlet marker first)."""
    a, b = outward(zone, left), outward(zone, right)
    reason, _ = check_jump(zone, left, right)
    notes = []
    total = [(s['normal'] * s['size'][:, None]).sum(axis=0) for s in (a, b)]
    area = float(a['size'].sum())
    centre = (a['centre'] * a['size'][:, None]).sum(axis=0) / area if area else a['centre'].mean(axis=0)
    length = float(np.linalg.norm(total[0]))
    normal = total[0] / length if length > 1e-9 * area else None
    for side, name in ((a, left), (b, right)):
        if side['without_cell']:
            notes.append(f'{side["without_cell"]} faces of {name} belong to no cell')
        if side['inside_zone']:
            notes.append(f'{side["inside_zone"]} faces of {name} have cells on both sides. Split the mesh at the disk')
    depth = None
    if normal is None:
        notes.append(f'{left} is a closed surface without one disk direction')
    else:
        depth = float(np.ptp((a['points'] - centre) @ normal))
        if a['known'].all() and b['known'].all() and normal @ total[1] > 0:
            notes.append('both boundaries have their cells on the same side of the disk')
    distance = float(cKDTree(b['points']).query(a['points'])[0].max())
    if reason and distance <= DISK_TOLERANCE:
        notes.append(f'the boundaries do not match, and the solver would still pair them because all points lie within '
                     f'{DISK_TOLERANCE:g} (largest distance {distance:.4g})')
    return dict(owner=left, neighbour=right, size=area, centre=centre.tolist(),
                normal=None if normal is None else normal.tolist(), depth=depth,
                largest_distance=distance, advisories=notes)


# ------------------------------------------------------------------ case data
def zone_motion(case, scope):
    """Primitive motion of a zone, or None. moves is true only when the mesh itself moves."""
    kind = case.get('GRID_MOVEMENT', scope).value
    if kind not in ('ROTATING_FRAME', 'RIGID_MOTION', 'STEADY_TRANSLATION'):
        return None
    out = dict(moves=kind == 'RIGID_MOTION')
    for name, key in (('rate', 'ROTATION_RATE'), ('origin', 'MOTION_ORIGIN'), ('translation', 'TRANSLATION_RATE')):
        values = case.get(key, scope).value or (0., 0., 0.)
        if len(values) != 3:
            return None
        out[name] = [float(v) for v in values]
    if kind == 'ROTATING_FRAME':
        out['translation'] = [0.] * 3
    if kind == 'STEADY_TRANSLATION':
        out['rate'] = [0.] * 3
    return out


def interfaces(case):
    """((left, right), [keys]) for every declared coupling."""
    found = {}
    for key in INTERFACE_KEYS:
        for scope in ('master', *case.zone_scopes()):
            for names in case.get(key, scope).value or ():
                found.setdefault(tuple(names), set()).add(key)
    return [(names, sorted(keys)) for names, keys in found.items()]


def snapshot(case):
    """Plain values for a worker thread."""
    from .mesh_scale import us
    from .periodic import records
    scopes = list(case.zone_scopes())
    return dict(scopes=scopes, interfaces=interfaces(case), us={s: us(case, s) for s in scopes or ['master']},
                motion={s: zone_motion(case, s) for s in scopes},
                interpolation={s: str(case.get('KIND_INTERPOLATION', s).value) for s in scopes},
                periodic={s: records(case, s) for s in scopes or ['master']},
                disks={s: [(d.marker, d.partner) for d in case.get('MARKER_ACTDISK', s).value or ()]
                       for s in scopes or ['master']})


def scope_of(spec, index, count):
    if not spec['scopes']:
        return 'master' if count == 1 else None
    return spec['scopes'][index] if len(spec['scopes']) == count else None


def computed(zones, spec):
    """The zones with the coordinates SU2_CFD compares and applies the typed positions to: feet for US units."""
    from .mesh_scale import zone_feet
    units = spec.get('us', {})
    return [zone_feet(z) if units.get(scope_of(spec, i, len(zones)), bool(units) and all(units.values())) else z
            for i, z in enumerate(zones)]


def check_interfaces(zones, spec):
    """All declared interfaces on loaded zones, in SU2 zone order."""
    from .interface_geometry import compare
    owners = {}
    for i, zone in enumerate(zones):
        for name in {m.name for m in zone.markers}:
            owners.setdefault(name, []).append(i)
    rows = []
    for (left, right), keys in spec['interfaces']:
        a, b = owners.get(left, []), owners.get(right, [])
        row = dict(owner=left, partner=right, keys=keys, owner_zones=a, partner_zones=b, advisories=[])
        rows.append(row)
        if len(a) != 1 or len(b) != 1 or a == b:
            row['reason'] = 'Requires one boundary in each of two different zones.'
            continue
        try:
            sides = outward(zones[a[0]], left), outward(zones[b[0]], right)
            row['geometry'] = compare(*sides)
            names = [scope_of(spec, i, len(zones)) for i in (a[0], b[0])]
            motions = tuple(spec['motion'].get(n) for n in names)
            row['coupling'] = pair(*sides, (left, right), dict(motion=motions, moves=any(m and m['moves'] for m in motions)))
            # The donor zone's setting is the one SU2 reads (CInterpolatorFactory.cpp).
            row['interpolation'] = {f'from {m}': spec['interpolation'].get(n) for m, n in zip((left, right), names)}
            row['advisories'] = row['geometry']['advisories'] + row['coupling']['advisories']
        except ValueError as exc:
            row['reason'] = str(exc)
    return rows


def check_disks(zone, disks):
    rows = []
    for left, right in disks:
        try:
            rows.append(disk(zone, left, right))
        except ValueError as exc:
            rows.append(dict(owner=left, neighbour=right, reason=str(exc), advisories=[]))
    return rows
