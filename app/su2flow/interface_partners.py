"""The boundaries of other zones that one side of an interface can be joined to, those that touch it first."""
import numpy as np

from .interface_geometry import _measures, compare, surface

CONTACT = .05       # share of a side that faces the other one. A corner that two boundaries share stays below it
STEEP = 60          # degrees between the faces. Boundaries that only meet at an edge are steeper


def _side(zone, name):
    try:
        side = surface(zone, name)
    except (ValueError, IndexError, KeyError):
        return None                             # no faces: nothing to measure
    points, size = side['points'], _measures(side)[0]
    reach = float(size.max() if side['dimension'] == 2 else np.sqrt(size.max()))
    return side, points.min(axis=0), points.max(axis=0), reach


def _gap(one, other):
    """(share, mean gap) of two sides that touch, or None. Far apart boxes need no measurement."""
    if one is None or other is None:
        return None
    a, low, high, reach = one
    b, low2, high2, reach2 = other
    if a['dimension'] != b['dimension'] or np.maximum(low2 - high, low - high2).max() > max(reach, reach2):
        return None
    try:
        found = compare(a, b)
    except ValueError:
        return None
    sides = [found[k] for k in ('owner', 'partner')]
    best = max(sides, key=lambda s: s['coverage'])
    if best['coverage'] < CONTACT or best['mean_normal_angle_deg'] > STEEP:
        return None
    return best['coverage'], best['mean_gap']


def partners(zones, region, marker):
    """([(name, mean gap)] that touch, best first, [name] of the others by name). ``region`` is 'zone<ID>' of the marker."""
    own = next((z for z in zones if f'zone{z.zone_id}' == region), None)
    if own is None:
        return [], []
    mine, near, far = _side(own, marker), {}, set()
    for zone in zones:
        if zone is own:
            continue
        for name in dict.fromkeys(m.name for m in zone.markers):
            found = _gap(mine, _side(zone, name)) if name != marker else None
            if found:
                near[name] = found
            elif name != marker:
                far.add(name)
    order = sorted(near, key=lambda n: (-round(near[n][0], 2), near[n][1], n))
    return [(n, near[n][1]) for n in order], sorted(far - set(near))
