"""Advisory checks of rotating periodic sectors for SU2 8.6.0 MARKER_PERIODIC."""
from math import acos, degrees, dist, isfinite, sqrt

from .periodic import transform


def _norm(v):
    return sqrt(sum(x * x for x in v))


def rotation(values):
    """Unit axis and angle in degrees of SU2's combined X, Y, Z rotation, or None without rotation."""
    if len(values) != 9 or not all(map(isfinite, values)):
        raise ValueError('Expected nine finite transform parameters.')
    turn = (0., 0., 0., *values[3:6], 0., 0., 0.)
    columns = [transform(e, turn, 1, 3) for e in ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))]
    m = [[columns[c][r] for c in range(3)] for r in range(3)]
    skew = (m[2][1] - m[1][2], m[0][2] - m[2][0], m[1][0] - m[0][1])
    angle = degrees(acos(max(-1., min(1., (m[0][0] + m[1][1] + m[2][2] - 1) / 2))))
    if angle < 1e-9:
        return None
    if _norm(skew) > 1e-9:
        axis = tuple(v / _norm(skew) for v in skew)
    else:       # half turn: the axis is a column of R + I
        rows = [tuple(m[r][c] + (r == c) for r in range(3)) for c in range(3)]
        best = max(rows, key=_norm)
        axis = tuple(v / _norm(best) for v in best)
    return axis, angle


def inspect(zone, pair, motion=None):
    """One rotating pair, or None for a pure translation. Matching itself is checked in periodic.py."""
    left, right, values = pair
    found = rotation(values)
    if found is None:
        return None
    axis, angle = found
    centre = tuple(values[:3])
    count = 360 / angle
    sectors = round(count)
    whole = abs(sectors * angle - 360) <= 1e-4 * sectors
    notes = []
    if not whole:
        notes.append(f'{angle:.6g}° does not divide a full circle ({count:.4g} sectors)')
    if zone.ndime == 2 and abs(abs(axis[2]) - 1) > 1e-9:
        notes.append('a 2D sector can rotate only about Z')
    along = sum(a * t for a, t in zip(axis, values[6:9]))
    across = _norm([t - along * a for a, t in zip(axis, values[6:9])])
    if abs(along) > 1e-12 or across > 1e-12:
        notes.append('the pair combines rotation with translation')
    nodes = [{i for m in zone.markers if m.name == name for f in m.cells for i in f[1:]} for name in (left, right)]
    shared = nodes[0] & nodes[1]

    def off_axis(point):
        d = [p - c for p, c in zip((*point[:zone.ndime], 0., 0.)[:3], centre)]
        s = sum(a * b for a, b in zip(axis, d))
        return _norm([x - s * a for x, a in zip(d, axis)])
    reach = max((off_axis(zone.points[i]) for i in nodes[0] | nodes[1]), default=0.)
    stray = sum(off_axis(zone.points[i]) > 1e-6 * max(reach, 1e-300) for i in shared)
    if stray:
        notes.append(f'{stray} shared nodes lie away from the rotation axis')
    if motion:
        rate, origin = motion['rate'], motion['origin']
        speed = _norm(rate)
        if speed:
            unit = [r / speed for r in rate]
            if abs(abs(sum(a * b for a, b in zip(axis, unit))) - 1) > 1e-6:
                notes.append('ROTATION_RATE turns about another axis than the periodic pair')
            elif off_axis_origin(origin, centre, axis) > 1e-6 * max(reach, dist(origin, centre), 1e-300):
                notes.append('MOTION_ORIGIN is not on the periodic rotation axis')
    return dict(owner=left, neighbour=right, axis=list(axis), centre=list(centre), angle_deg=angle,
                sectors=sectors if whole else None, axis_nodes=len(shared) - stray, advisories=notes)


def off_axis_origin(origin, centre, axis):
    d = [a - b for a, b in zip(origin, centre)]
    s = sum(a * b for a, b in zip(axis, d))
    return _norm([x - s * a for x, a in zip(d, axis)])


def motion(case, scope='master'):
    """Rotation settings of a rotating zone, or None."""
    if case.get('GRID_MOVEMENT', scope).value not in ('ROTATING_FRAME', 'RIGID_MOTION'):
        return None
    rows = {}
    for name, key in (('rate', 'ROTATION_RATE'), ('origin', 'MOTION_ORIGIN')):
        values = case.get(key, scope).value
        if values is None:
            values = (0., 0., 0.)
        if len(values) != 3:
            return None
        rows[name] = [float(v) for v in values]
    return rows


def audit(zone, pairs, motion=None):
    rows = [inspect(zone, pair, motion) for pair in pairs if len(pair[2]) == 9 and all(map(isfinite, pair[2]))]
    return [r for r in rows if r is not None]
