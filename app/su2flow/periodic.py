"""Check SU2 8.6.0 periodic transforms against paired linear boundary meshes."""
from collections import Counter
from math import cos, sin, radians, isfinite

import numpy as np
from su2flow.late_imports import cKDTree

TOL = 1e-6


def records(case,scope='master'):
    pairs = case.get('MARKER_PERIODIC', scope).value or ()
    return tuple((p.marker, p.partner, tuple(map(float, p.values))) for p in pairs)


def transform(point, values, sign, dim):
    # COptionPeriodic negates all angles and shifts for the reverse direction.
    a, b, c = (radians(sign*v) for v in values[3:6])
    x, y = point[0]-values[0], point[1]-values[1]
    z = point[2]-values[2] if dim == 3 else 0.
    y, z = cos(a)*y-sin(a)*z, sin(a)*y+cos(a)*z
    x, z = cos(b)*x+sin(b)*z, -sin(b)*x+cos(b)*z
    x, y = cos(c)*x-sin(c)*y, sin(c)*x+cos(c)*y
    return tuple(v+values[i]+sign*values[i+6] for i, v in enumerate((x,y,z)[:dim]))


def coordinates(zone, ids):
    """Rows of the selected points without copying the whole table."""
    ids = np.asarray(ids, dtype=np.int64)
    table = getattr(zone.points, 'array', None)
    if table is None:
        return np.array([tuple(zone.points[i])[:zone.ndime] for i in ids.tolist()], dtype=float).reshape(-1, zone.ndime)
    return np.asarray(table)[ids][:, :zone.ndime]


def transform_rows(rows, values, sign, dim):
    """transform() for an array of points."""
    origin = np.array(transform((0.,)*3, (0., 0., 0., *values[3:6], 0., 0., 0.), sign, 3))
    matrix = np.array([transform(e, (0., 0., 0., *values[3:6], 0., 0., 0.), sign, 3)
                       for e in ((1.,0.,0.),(0.,1.,0.),(0.,0.,1.))]) - origin
    full = np.zeros((len(rows), 3))
    centre = np.array(values[:3], dtype=float)
    full[:, :dim] = rows - centre[:dim]
    return (full @ matrix + centre + sign*np.array(values[6:9], dtype=float))[:, :dim]


def match(zone, source, target, values, sign):
    moved = transform_rows(coordinates(zone, source), values, sign, zone.ndime)
    error, found = cKDTree(coordinates(zone, target)).query(moved)
    bad = np.flatnonzero(~(error <= TOL))
    if len(bad):
        return {}, None, f'Point {source[bad[0]]} has no opposite match within {TOL:g}.'
    return {i: target[j] for i, j in zip(source, found.tolist())}, float(error.max(initial=0.)), ''


def _hint(zone, nodes, values, forward):
    """Say why a pair fails when SU2's own sign convention explains it."""
    opposite = tuple(values[:3])+tuple(-v for v in values[3:])
    if not match(zone, *nodes, opposite, 1)[2] and not match(zone, *reversed(nodes), opposite, -1)[2]:
        return ' The pair matches with the opposite signs. Swap the two boundaries or reverse the angles and translation.'
    turns = sum(bool(v) for v in values[3:6])
    if forward and turns and (turns > 1 or any(values[6:9])):
        # Common/include/option_structure.inl 1751-1775 negates each entry for the way back.
        return (' the solver returns by negating every angle and shift. With '
                + ('several angles' if turns > 1 else 'rotation and translation together')
                + ' that is not the inverse motion.')
    return ''


def check(zone, left, right, values):
    if len(values)!=9 or not all(map(isfinite,values)):
        return 'Expected nine finite transform parameters.', None
    nodes = []
    faces = []
    for name in (left,right):
        markers = [m for m in zone.markers if m.name == name]
        if len(markers)!=1 or not markers[0].cells:
            return f'Expected one nonempty boundary named {name}.', None
        faces.append(markers[0].cells)
        nodes.append(sorted({i for face in faces[-1] for i in face[1:]}))
    if len(nodes[0])!=len(nodes[1]):
        return f'Point or face counts differ. Points {len(nodes[0])} and {len(nodes[1])}.', None
    forward, a, reason = match(zone,*nodes,values,1)
    if reason:
        return left+' to '+right+' · '+reason+_hint(zone,nodes,values,False), None
    reverse, b, reason = match(zone,*reversed(nodes),values,-1)
    if reason:
        return right+' to '+left+' · '+reason+_hint(zone,nodes,values,True), None
    if any(reverse[j]!=i for i,j in forward.items()):
        return 'Point mapping is not reciprocal.', None
    split = _split_quads(faces[0], faces[1], forward) + _split_quads(faces[1], faces[0], reverse)
    if split:
        return (f'Points match but {split} quadrilaterals face two triangles. '
                'The solver pairs points only and gives no message. Use the same face types on both boundaries.'), None
    if len(faces[0])!=len(faces[1]):
        return f'Point or face counts differ. Faces {len(faces[0])} and {len(faces[1])}.', None
    mapped = Counter((f[0],tuple(sorted(forward[i] for i in f[1:]))) for f in faces[0])
    expected = Counter((f[0],tuple(sorted(f[1:]))) for f in faces[1])
    if mapped!=expected or any(n>1 for n in expected.values()):
        return 'Faces differ or are duplicated.', None
    # A quadrilateral's vertex set alone cannot distinguish edges from
    # diagonals. Preserve cyclic adjacency while allowing either winding.
    def quad_edges(face, mapping=None):
        ids=face[1:]
        if mapping is not None:
            ids=tuple(mapping[i] for i in ids)
        return frozenset((min(i,j),max(i,j)) for i,j in zip(ids,ids[1:]+ids[:1]))
    opposite={quad_edges(f) for f in faces[1] if f[0]==9}
    if any(quad_edges(f,forward) not in opposite for f in faces[0] if f[0]==9):
        return 'Quadrilateral edges differ. Review the face node order on both boundaries.', None
    return '', dict(points_per_side=len(forward), faces_per_side=len(faces[0]), max_distance=max(a,b))


def _split_quads(quads, triangles, mapping):
    """Quadrilaterals whose four mapped nodes hold two triangles of the other side."""
    owner = {}
    for k, face in enumerate(quads):
        if face[0]==9:
            ids = [mapping[i] for i in face[1:]]
            for skip in range(4):
                owner[frozenset(ids[:skip]+ids[skip+1:])] = k
    hits = Counter(owner.get(frozenset(f[1:])) for f in triangles if f[0]==5)
    hits.pop(None, None)
    return sum(n>1 for n in hits.values())


def advisories(zone, pairs):
    """Points SU2 cannot tell apart, and pairs that disagree where they meet."""
    rows, sides = [], []
    for left, right, values in pairs:
        nodes = [sorted({i for m in zone.markers if m.name==name for f in m.cells for i in f[1:]})
                 for name in (left, right)]
        if len(values)!=9 or not all(map(isfinite, values)) or not all(nodes):
            continue
        sides.append((left, right, values, nodes))
        for name, ids in zip((left, right), nodes):
            if len(ids)>1:
                spacing = cKDTree(coordinates(zone, ids)).query(coordinates(zone, ids), k=2)[0][:, 1]
                close = int((spacing <= 2*TOL).sum())
                if close:
                    rows.append(f'{name} has {close} points closer than {2*TOL:g} to another point. '
                                'The solver matches with a fixed distance of 1e-06, so check the mesh scale')
    for k, (a, b, first, own) in enumerate(sides):
        for c, d, second, other in sides[k+1:]:
            # A point on both pairs reaches the far corner by either order.
            for sign, name, mine in ((1, c, other[0]), (-1, d, other[1])):
                shared = sorted(set(own[0]) & set(mine))
                if not shared:
                    continue
                start = coordinates(zone, shared)
                one = transform_rows(transform_rows(start, first, 1, zone.ndime), second, sign, zone.ndime)
                two = transform_rows(transform_rows(start, second, sign, zone.ndime), first, 1, zone.ndime)
                stray = int((np.linalg.norm(one-two, axis=1) > 2*TOL).sum())
                if stray:
                    rows.append(f'{a} / {b} and {c} / {d} lead {stray} shared points of {a} and {name} '
                                'to different places depending on the order')
    return rows


def audit(zone, pairs):
    uses = Counter(name for left,right,_ in pairs for name in (left,right))
    rows = []
    for left,right,values in pairs:
        if uses[left]>1 or uses[right]>1:
            reason, stats = 'Periodic boundary used more than once.', None
        else:
            reason, stats = check(zone,left,right,values)
        rows.append(dict(owner=left, neighbour=right, matched=not reason,
                         reason=reason, **(stats or {})))
    return rows

def check_jump(zone,left,right):
    """FoamMesh DP-6710 duplicates the interior of a conformal jump surface."""
    reason,stats=check(zone,left,right,(0.,)*9)
    if reason:
        return reason,None
    def topology(name):
        marker=next(m for m in zone.markers if m.name==name)
        points=set()
        edges=Counter()
        for face in marker.cells:
            ids=face[1:]
            points.update(ids)
            if zone.ndime==2:
                edges.update((i,) for i in ids)
            else:
                edges.update(tuple(sorted(pair)) for pair in zip(ids,ids[1:]+ids[:1]))
        rim={i for edge,count in edges.items() if count==1 for i in edge}
        return points,rim
    a,rim_a=topology(left)
    b,rim_b=topology(right)
    shared=a & b
    if shared-(rim_a & rim_b) or shared==a:
        return 'Shared interior or identical node IDs. A jump needs duplicated nodes.',None
    return '',dict(stats,shared_perimeter=len(shared),distinct_per_side=len(a-shared))
