"""CGNS boundary condition locations: whole sections, partial sections and structured faces."""
import re

import numpy as np

FACES = {2: b'EdgeCenter', 3: b'FaceCenter'}
CORNER = np.cos(np.radians(40.))     # a sharper turn between two faces ends a side


def _name(node):
    return node.name.rsplit('/', 1)[1].replace(' ', '')


def location(bc):
    from .cgns import array, groups
    nodes = list(groups(bc, b'GridLocation_t'))
    if len(nodes) > 1:
        raise ValueError(f'Expected one GridLocation for boundary {_name(bc)}.')
    return array(nodes[0]).tobytes() if nodes else b'Vertex'


def _limits(name, region, shape):
    from .cgns import array, child
    dim = len(shape)
    if child(region, ' data').shape != (2, dim):
        raise ValueError(f'Invalid PointRange shape for {name}.')
    limits = array(region, size=2 * dim).reshape(2, dim)
    return limits.min(axis=0), limits.max(axis=0)


def vertex_face(name, region, shape):
    """Axis, side and cell slices of a vertex PointRange on one exterior side."""
    dim = len(shape)
    lo, hi = _limits(name, region, shape)
    if (lo < 1).any() or (hi > shape).any():
        raise ValueError(f'PointRange outside the structured zone for {name}.')
    lo, hi = lo - 1, hi - 1
    fixed = np.flatnonzero(lo == hi)
    if len(fixed) != 1 or lo[fixed[0]] not in (0, shape[fixed[0]] - 1):
        raise ValueError(f'PointRange for {name} must cover part of one exterior side.')
    axis = int(fixed[0])
    slices = tuple(slice(lo[a], hi[a]) for a in reversed(range(dim)) if a != axis)
    return axis, 2 * axis + int(lo[axis] != 0), slices


def structured_face(bc, shape):
    """Vertex and face-centred PointRange records give the same exterior patch."""
    from .cgns import child
    name, dim = _name(bc), len(shape)
    if 'PointRange' not in bc or 'PointList' in bc:
        raise ValueError(f'Expected one PointRange for structured boundary {name}.')
    region = child(bc, 'PointRange')
    where = location(bc)
    if where == b'Vertex':
        return vertex_face(name, region, shape)
    lo, hi = _limits(name, region, shape)
    named = re.fullmatch(rb'([IJK])FaceCenter', where)
    if named and b'IJK'.index(named[1]) < dim:
        axes = [b'IJK'.index(named[1])]
    elif where == FACES[dim]:
        axes = list(range(dim))
    else:
        raise ValueError(f'Use a vertex PointRange or a face-centred range for structured boundary {name}.')
    # The normal index counts vertices. The other indices count cells.
    found = []
    for axis in axes:
        cells = np.array(shape) - 1
        cells[axis] = shape[axis]
        if (lo >= 1).all() and (hi <= cells).all() and lo[axis] == hi[axis] and lo[axis] in (1, shape[axis]):
            found.append(axis)
    if len(found) != 1:
        raise ValueError(f'The face range for {name} does not identify one exterior side. '
                         'Use a vertex PointRange, IFaceCenter, JFaceCenter or KFaceCenter.')
    axis = found[0]
    slices = tuple(slice(lo[a] - 1, hi[a]) for a in reversed(range(dim)) if a != axis)
    return axis, 2 * axis + int(lo[axis] != 1), slices


def _elements(bc, dim):
    """One-based element IDs of a face-located condition, or None for vertex records."""
    from .cgns import array, child
    name = _name(bc)
    keys = [k for k in ('PointRange', 'PointList', 'ElementRange', 'ElementList') if k in bc]
    if len(keys) != 1:
        raise ValueError(f'Expected one location list for CGNS boundary {name}.')
    key = keys[0]
    where = location(bc)
    if key.startswith('Point') and where == b'Vertex':
        return None
    if key.startswith('Point') and where != FACES[dim]:
        raise ValueError(f'CGNS boundary {name} uses {where.decode("ascii", "replace")}. '
                         f'Use {FACES[dim].decode()} records for a {dim}D unstructured zone.')
    values = array(child(bc, key))
    if key.endswith('Range'):
        if len(values) != 2:
            raise ValueError(f'Invalid element range for CGNS boundary {name}.')
        lo, hi = sorted(map(int, values))
        return np.arange(lo, hi + 1)
    if len(np.unique(values)) != len(values) or not len(values):
        raise ValueError(f'Repeated or empty element list for CGNS boundary {name}.')
    return np.sort(values)


def _vertices(bc, count):
    """Zero-based points of an unstructured vertex condition."""
    from .cgns import array, child
    name = _name(bc)
    values = array(child(bc, 'PointRange' if 'PointRange' in bc else 'PointList')).reshape(-1)
    if 'PointRange' in bc:
        if len(values) != 2:
            raise ValueError(f'Invalid point range for CGNS boundary {name}.')
        lo, hi = sorted(map(int, values))
        if lo < 1 or hi > count:
            raise ValueError(f'CGNS boundary {name} names points outside the zone.')
        return np.arange(lo - 1, hi)
    if not len(values) or values.min() < 1 or values.max() > count:
        raise ValueError(f'CGNS boundary {name} names points outside the zone.')
    return np.unique(values.astype(np.int64)) - 1


def _rows(record):
    """Flat face nodes and their starts, for fixed or mixed sections."""
    code, ids = record
    if code is None:
        rows = [list(map(int, line.split()[1:])) for line in ids]
        return np.concatenate(rows), np.cumsum([0, *map(len, rows)])[:-1]
    ids = np.asarray(ids)
    return ids.reshape(-1), np.arange(len(ids)) * ids.shape[1]


def _sides(flat, sizes, coords):
    """Side number of each face. Neighbours belong to one side unless they meet at a sharp corner."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    n, flat = len(sizes), flat.astype(np.int64)         # keys of two points need 64 bits
    first = np.cumsum(np.append(0, sizes))[:-1]
    face = np.repeat(np.arange(n), sizes)
    after = np.arange(len(flat)) + 1
    after[first + sizes - 1] = first
    there = flat[after]
    if coords.shape[1] == 2:        # edges that share a point, with the direction away from it
        key = flat
        vector = coords[there] - coords[flat]
        flip = np.ones(len(flat))
    else:                           # polygons that share an edge, with their area vectors
        low, high = np.minimum(flat, there), np.maximum(flat, there)
        key = low * (int(flat.max()) + 1) + high
        origin = coords[flat[first]][face]
        vector = np.add.reduceat(np.cross(coords[flat] - origin, coords[there] - origin), first)[face]
        flip = np.where(flat < there, 1., -1.)      # neighbours of one orientation run opposite ways
    length = np.linalg.norm(vector, axis=1)
    vector = vector * (flip / np.where(length > 0, length, 1.))[:, None]
    order = np.argsort(key, kind='stable')
    a, b = order[:-1], order[1:]
    joined = (key[a] == key[b]) & (-np.einsum('ij,ij->i', vector[a], vector[b]) >= CORNER)
    links = coo_matrix((np.ones(joined.sum()), (face[a[joined]], face[b[joined]])), shape=(n, n))
    return connected_components(links, directed=False)[1]


def _decided(faces, coords):
    """False when one side of the found faces has no point of its own.

    The points of two opposite sides of a hexahedron are also all points of the four sides between
    them. Nothing in the record tells whether those belong to the condition."""
    flat = np.concatenate([nodes for nodes, _ in faces])
    sizes = np.concatenate([n for _, n in faces])
    side = np.repeat(_sides(flat, sizes, coords), sizes)
    pairs = np.unique(np.column_stack([side, flat]), axis=0)
    if pairs[-1, 0] == 0:
        return True
    users = np.bincount(pairs[:, 1])
    own = np.bincount(pairs[:, 0], weights=users[pairs[:, 1]] == 1)
    return bool((own > 0).all())


def faces_of_vertices(points, boundaries, count, coords=None):
    """Section rows whose points are all listed, or None when the points do not decide the faces.

    coords holds one row per point. Without it only whole sections are compared."""
    listed = np.zeros(count, dtype=bool)
    listed[points] = True
    chosen, faces = {}, []
    for name, record in boundaries.items():
        flat, starts = _rows(record)
        rows = np.flatnonzero(np.logical_and.reduceat(listed[flat], starts))
        if len(rows):
            ends = np.append(starts[1:], len(flat))
            sizes = (ends - starts)[rows]
            nodes = flat[np.repeat(starts[rows] - np.append(0, np.cumsum(sizes)[:-1]), sizes) + np.arange(sizes.sum())]
            faces.append((nodes, sizes))
            chosen[name] = rows, np.unique(nodes)
    covered = np.zeros(count, dtype=np.int64)
    for _, nodes in chosen.values():
        covered[nodes] += 1
    if not chosen or (covered[points] == 0).any():
        return None
    # A section whose points all belong to other chosen sections may only touch the condition.
    if len(chosen) > 1 and any((covered[nodes] > 1).all() for _, nodes in chosen.values()):
        return None
    if coords is not None and not _decided(faces, coords):
        return None
    return {name: rows for name, (rows, _) in chosen.items()}


def _coordinates(zone, dim, count):
    from .cgns import array, child, one
    coords = one(zone, b'GridCoordinates_t')
    return np.column_stack([array(child(coords, 'Coordinate' + axis), 'f', count) for axis in 'XYZ'[:dim]])


def apply(zone, dim, boundaries, faces, notes=None, split=True, count=None):
    """Keep section names unless a condition covers only part of a boundary section.

    SU2's own CGNS reader names markers after sections, so complete coverage does
    not rename anything. Uncovered faces of a divided section keep its name.
    """
    from .cgns import groups, marker_name
    if not split:
        return boundaries
    first = {name: (a, b) for name, a, b in faces}
    owner = {name: np.full(b - a + 1, -1) for name, (a, b) in first.items()}
    names, vertex = [], []
    for node in groups(zone, b'ZoneBC_t'):
        for bc in groups(node, b'BC_t'):
            ids = _elements(bc, dim)
            if ids is None:
                vertex.append(bc)
                continue
            left = len(ids)
            for name, (a, b) in first.items():
                rows = ids[(ids >= a) & (ids <= b)] - a
                if (owner[name][rows] >= 0).any():
                    raise ValueError(f'Overlapping CGNS boundary conditions at {_name(bc)}.')
                owner[name][rows] = len(names)
                left -= len(rows)
            if left:
                raise ValueError(f'CGNS boundary {_name(bc)} names elements outside the boundary sections.')
            names.append(_name(bc))
    if len(set(names)) != len(names):
        raise ValueError('Duplicate CGNS boundary condition names.')
    # Point records come second, so they never displace a condition that names its faces.
    coords = _coordinates(zone, dim, count) if vertex and count else None
    for bc in vertex:
        name = _name(bc)
        picked = faces_of_vertices(_vertices(bc, count), boundaries, count, coords) if count else None
        if picked:
            partial = any(len(rows) < len(owner[n]) for n, rows in picked.items())
            taken = any((owner[n][rows] >= 0).any() for n, rows in picked.items())
            if taken or name in names or partial and (
                    name in boundaries or not re.fullmatch(r'[a-zA-Z0-9_.+-]+', name)):
                picked = None
        if not picked:
            if notes is not None:
                notes.append(f'{name} · vertex records do not identify faces · section boundaries kept')
            continue
        for n, rows in picked.items():
            owner[n][rows] = len(names)
        names.append(name)
        if notes is not None:
            notes.append(f'{name} · {sum(map(len, picked.values()))} faces found from its points')
    whole = {}      # condition -> sections it covers completely
    divided = {name for name, row in owner.items() if len(np.unique(row)) > 1}
    for name, row in owner.items():
        if name not in divided and row[0] >= 0:
            whole.setdefault(names[row[0]], []).append(name)
    if notes is not None:
        notes.extend(f'{bc} · sections {", ".join(items)}' for bc, items in whole.items() if items != [bc])
    if not divided:
        return boundaries
    result, parts = {}, {}
    for name, (code, ids) in boundaries.items():
        if name not in divided:
            result[name] = (code, ids)
            continue
        row = owner[name]
        for key in np.unique(row):
            pick = np.flatnonzero(row == key)
            chosen = [ids[i] for i in pick] if code is None else ids[pick]
            parts.setdefault(name if key < 0 else names[key], []).append((code, chosen))
    for name, pieces in parts.items():
        marker_name(name, result)
        if len(pieces) == 1:
            result[name] = pieces[0]
        else:  # one condition over parts of several sections
            rows = []
            for code, ids in pieces:
                rows.extend(ids if code is None else (
                    f'{code} ' + ' '.join(map(str, row)) + '\n' for row in ids.tolist()))
            result[name] = (None, rows)
    if notes is not None:
        notes.append('Divided boundary sections: ' + ', '.join(sorted(divided)))
    return result
