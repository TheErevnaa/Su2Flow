"""Several CGNS zones as linked SU2 zones, or joined into one conforming SU2 zone.

SU2 8.6.0 reads one CGNS zone per file. Linked configurations receive one mesh per
zone. A single configuration receives one mesh only when the file declares
one-to-one connectivity, and nodes merge only through those declared pairs.
"""
from collections import Counter
from core.source_store import HashedBytes, digest_of

import numpy as np

from .cgns import array, child, groups, marker_name, one, read_zone, sections, zone_type
from .cgns_adf import open_tree
from .mesh_replace import parse


def _short(node):
    return node.name.rsplit('/', 1)[1]


def names(data):
    """CGNS zone names in the library's alphanumeric order."""
    with open_tree(data, arrays=False) as f:
        return sorted(_short(z) for z in groups(one(f, b'CGNSBase_t'), b'Zone_t'))


def _connections(zone, kind, shape):
    """Declared pairs of one zone as (name, donor, own IDs, donor index data)."""
    found, other = [], []
    for holder in groups(zone, b'ZoneGridConnectivity_t'):
        for node in groups(holder, b'GridConnectivity1to1_t'):
            if any(groups(node, b'GridConnectivityProperty_t')):
                other.append(f'{_short(node)} · periodic or averaged interface')
                continue
            found.append(('range', node))
        for node in groups(holder, b'GridConnectivity_t'):
            types = list(groups(node, b'GridConnectivityType_t'))
            matched = types and array(types[0]).tobytes() == b'Abutting1to1'
            if matched and not any(groups(node, b'GridConnectivityProperty_t')):
                found.append(('list', node))
            else:
                other.append(f'{_short(node)} · {"periodic" if matched else "nonmatching"} interface')
        other.extend(f'{_short(n)} · overset holes' for n in groups(holder, b'OversetHoles_t'))
    return found, other


def _flat(index, shape):
    """Zero-based vertex IDs from one-based I, J, K rows. I varies fastest."""
    index = np.asarray(index, dtype=np.int64) - 1
    if (index < 0).any() or (index >= np.asarray(shape)).any():
        raise ValueError('CGNS connectivity points outside a structured zone.')
    strides = np.cumprod((1, *shape[:-1]))
    return index @ strides


def range_pairs(own, donor, transform):
    """Ordered one-based vertex rows on both sides of a structured interface."""
    dim = len(own[0])
    begin, end = (np.asarray(v, dtype=np.int64) for v in own)
    start, stop = (np.asarray(v, dtype=np.int64) for v in donor)
    transform = np.asarray(transform, dtype=np.int64)
    if sorted(map(abs, transform.tolist())) != list(range(1, dim + 1)):
        raise ValueError('Invalid CGNS interface transform.')
    matrix = np.zeros((dim, dim), dtype=np.int64)
    for axis, value in enumerate(transform):
        matrix[abs(value) - 1, axis] = np.sign(value)
    if not np.array_equal(matrix @ (end - begin) + start, stop):
        raise ValueError('The CGNS interface ranges do not agree with their transform.')
    step = np.where(end >= begin, 1, -1)
    axes = [np.arange(b, e + s, s) for b, e, s in zip(begin, end, step)]
    rows = np.stack(np.meshgrid(*axes, indexing='ij'), axis=-1).reshape(-1, dim)
    return rows, (rows - begin) @ matrix.T + start


class _Union:
    def __init__(self, count):
        self.root = np.arange(count, dtype=np.int64)

    def find(self, i):
        while self.root[i] != i:
            self.root[i] = self.root[self.root[i]]
            i = self.root[i]
        return i

    def join(self, a, b):
        a, b = self.find(a), self.find(b)
        self.root[max(a, b)] = min(a, b)


def _face_nodes(record):
    """Marker rows as node tuples. Mixed sections keep text rows from the reader."""
    code, ids = record
    if code is None:
        return [tuple(map(int, line.split()[1:])) for line in ids]
    return list(map(tuple, ids.tolist()))


SURFACE = {2: 3, 3: 5, 4: 9}


def _cell_lines(kind_ids):
    code, ids = kind_ids
    if code is None:
        for line in ids:
            values = line.split()
            yield int(values[0]), list(map(int, values[1:]))
    else:
        for row in ids.tolist():
            yield code, row


def _write(dim, cells, points, boundaries, check):
    out = [f'NDIME= {dim}\nNELEM= {len(cells)}\n']
    for i, (code, row) in enumerate(cells):
        if i % 8192 == 0:
            check()
        out.append(f'{code} ' + ' '.join(map(str, row)) + '\n')
    out.append(f'NPOIN= {len(points)}\n')
    for i, row in enumerate(points):
        if i % 8192 == 0:
            check()
        out.append(' '.join('%.17g' % v for v in row) + '\n')
    out.append(f'NMARK= {len(boundaries)}\n')
    for name, faces in boundaries.items():
        out.append(f'MARKER_TAG= {name}\nMARKER_ELEMS= {len(faces)}\n')
        out.extend(f'{SURFACE[len(f)] if dim == 3 else 3} ' + ' '.join(map(str, f)) + '\n' for f in faces)
    return ''.join(out).encode('ascii')


def _read(data, cancelled):
    def check():
        if cancelled is not None and cancelled.is_set():
            raise ValueError('CGNS conversion cancelled.')
    check()
    found, notes, skipped = [], [], []
    with open_tree(data) as f:
        base = one(f, b'CGNSBase_t')
        dim, physical = map(int, array(base, size=2))
        for zone in sorted(groups(base, b'Zone_t'), key=_short):
            kind = zone_type(zone, dim, physical)
            shape = None
            if kind == b'Structured':
                shape = tuple(map(int, array(zone, size=3 * dim).reshape(3, dim)[0]))
            links, other = _connections(zone, kind, shape)
            skipped.extend(f'{_short(zone)} · {text}' for text in other)
            faces = [(_short(n).replace(' ', ''), child(n, 'PointRange')) for how, n in links
                     if shape and how == 'range']
            if any(how == 'range' for how, _ in links) and not shape:
                raise ValueError('Structured CGNS connectivity on an unstructured zone.')
            zone_notes = []
            kind, points, interior, boundaries = read_zone(zone, dim, physical, check, None, zone_notes, True, faces)
            notes.extend(f'{_short(zone)} · {text}' for text in zone_notes)
            pairs = []
            for how, node in links:
                donor = array(node, 'i').tobytes().decode('ascii').strip()
                donor = donor.rsplit('/', 1)[-1]
                if how == 'range':
                    size = (2, dim)
                    own, target = (child(node, k) for k in ('PointRange', 'PointRangeDonor'))
                    if any(child(n, ' data').shape != size for n in (own, target)):
                        raise ValueError(f'Invalid interface ranges in {_short(node)}.')
                    turn = array(child(node, 'Transform'), size=dim) if 'Transform' in node else np.arange(1, dim + 1)
                    pairs.append((_short(node), donor, 'range',
                                  *range_pairs(array(own).reshape(size), array(target).reshape(size), turn)))
                else:
                    pairs.append((_short(node), donor, *_lists(node, dim)))
            table = None if shape else _boundary_faces(zone, len(points), dim, check)
            found.append(dict(name=_short(zone), kind=kind.decode(), shape=shape, dim=dim, points=points, faces=table,
                              interior=interior, boundaries=boundaries, pairs=pairs,
                              connected=[name for name, _ in faces]))
            check()
    if len(found) < 2:
        raise ValueError('Expected at least two CGNS zones.')
    return found, notes, skipped, check


def _lists(node, dim):
    from .cgns_conditions import FACES, location
    where = location(node)
    if where not in (b'Vertex', FACES[dim]):
        raise ValueError(f'Use vertex or {FACES[dim].decode()} records for CGNS interface {_short(node)}.')
    faces = where != b'Vertex'
    if faces and 'PointRange' in node and 'PointList' not in node:
        first, last = _face_range(node)
        own = np.arange(first, last + 1).reshape(-1, 1)
        if [k for k in ('PointListDonor', 'CellListDonor') if k in node] != ['PointListDonor']:
            raise ValueError(f'Expected a PointListDonor for CGNS interface {_short(node)}.')
        target = array(child(node, 'PointListDonor')).reshape(-1, 1)
        if len(own) != len(target):
            raise ValueError(f'CGNS interface {_short(node)} pairs different face counts.')
        return 'faces', own, target
    if 'PointList' not in node:
        raise ValueError(f'Expected a PointList for CGNS interface {_short(node)}.')
    donor = [k for k in ('PointListDonor', 'CellListDonor') if k in node]
    if donor != ['PointListDonor']:
        raise ValueError(f'Expected a PointListDonor for CGNS interface {_short(node)}.')
    own = child(child(node, 'PointList'), ' data')
    target = child(child(node, 'PointListDonor'), ' data')
    rows = [array(child(node, k)).reshape(d.shape if d.ndim == 2 else (-1, 1))
            for k, d in (('PointList', own), ('PointListDonor', target))]
    if len(rows[0]) != len(rows[1]) or not len(rows[0]):
        raise ValueError(f'CGNS interface {_short(node)} pairs different {"face" if faces else "point"} counts.')
    return 'faces' if faces else 'list', rows[0], rows[1]


def _face_range(node):
    values = array(child(node, 'PointRange')).reshape(-1)
    if len(values) != 2 or values[0] < 1 or values[1] < values[0]:
        raise ValueError(f'Invalid face range in CGNS interface {_short(node)}. Structured zones need vertex ranges.')
    return map(int, values)


def _boundary_faces(zone, npoints, dim, check):
    """Element number (one-based) → zero-based nodes, for the boundary sections of an unstructured zone."""
    table, number = {}, 1
    for _, size, code, ids in sections(zone, npoints, dim, check):
        if size == dim - 1:
            table.update(enumerate(_face_nodes((code, ids)), number))
        number += len(ids)
    return table


def _face_pairs(label, zone, donor, own, target, tol):
    """Vertex pairs of face lists. Only coincident nodes decide which vertex meets which."""
    sides = []
    for part, rows in ((zone, own), (donor, target)):
        if part['faces'] is None:
            raise ValueError(f'CGNS interface {label} lists faces of the structured zone {part["name"]}. '
                             'Use vertex ranges there.')
        if rows.shape[1] != 1:
            raise ValueError(f'CGNS interface {label} needs one element number per face.')
        numbers = rows[:, 0].tolist()
        if len(set(numbers)) != len(numbers):
            raise ValueError(f'CGNS interface {label} repeats a face of zone {part["name"]}.')
        if any(n not in part['faces'] for n in numbers):
            raise ValueError(f'CGNS interface {label} names elements of zone {part["name"]} that are no boundary faces.')
        sides.append([part['faces'][n] for n in numbers])
    pairs, back = {}, {}
    for a, b in zip(*sides):
        if len(a) != len(b):
            raise ValueError(f'CGNS interface {label} pairs faces with different node counts.')
        gaps = np.linalg.norm(zone['points'][list(a)][:, None] - donor['points'][list(b)][None], axis=2)
        near = gaps <= tol
        if not near.any(axis=1).all() or not near.any(axis=0).all():
            raise ValueError(f'CGNS interface {label} pairs faces {gaps.min(axis=1).max():.3g} apart. '
                             'Only coincident interfaces can be joined.')
        if (near.sum(axis=1) != 1).any() or (near.sum(axis=0) != 1).any():
            raise ValueError(f'The coordinates do not decide the node pairs of CGNS interface {label}.')
        for u, k in zip(a, near.argmax(axis=1)):
            v = b[k]
            if pairs.setdefault(u, v) != v or back.setdefault(v, u) != u:
                raise ValueError(f'CGNS interface {label} pairs one node with several nodes.')
    return np.array(list(pairs)), np.array(list(pairs.values()))


def _ids(zone, rows):
    rows = np.asarray(rows, dtype=np.int64)
    if zone['shape'] and rows.shape[1] == zone['dim']:
        return _flat(rows, zone['shape'])
    if rows.shape[1] != 1 or rows.min() < 1 or rows.max() > len(zone['points']):
        raise ValueError(f'Invalid interface point in CGNS zone {zone["name"]}.')
    return rows[:, 0] - 1


def separate(data, cancelled=None):
    """One SU2 mesh per CGNS zone. Interfaces stay as markers for explicit coupling."""
    from core.su2_quality import FACES
    zones, notes, skipped, check = _read(data, cancelled)
    result = []
    for zone in zones:
        boundaries = {name: _face_nodes(rec) for name, rec in zone['boundaries'].items()}
        if not boundaries:
            raise ValueError(f'CGNS zone {zone["name"]} has no boundary faces.')
        cells = [c for rec in zone['interior'] for c in _cell_lines(rec)]
        faces = Counter(frozenset(ids[k] for k in f) for code, ids in cells for f in FACES[code])
        marked = {frozenset(f) for rows in boundaries.values() for f in rows}
        bare = sum(n == 1 and f not in marked for f, n in faces.items())
        if bare:
            notes.append(f'{zone["name"]} · {bare} exterior faces have no boundary. Add them before running SU2')
        raw = _write(zone['dim'], cells, zone['points'], boundaries, check)
        _, reports = parse(raw)
        reports[0].update(cgns_zone=zone['name'], cgns_zone_type=zone['kind'])
        result.append((zone['name'], raw, reports[0]))
    links = [f'{z["name"]}/{p[0]} → {p[1]}' for z in zones for p in z['pairs']]
    return result, notes + [f'{text} · set the SU2 interface or periodic boundaries' for text in links + skipped]


def join(data, cancelled=None):
    """One conforming mesh through every declared one-to-one interface."""
    from core.su2_quality import FACES
    zones, notes, skipped, check = _read(data, cancelled)
    if skipped:
        raise ValueError('These CGNS interfaces cannot be joined: ' + ', '.join(skipped)
                         + '. Use one linked SU2 configuration per zone.')
    if not any(z['pairs'] for z in zones):
        raise ValueError('The CGNS zones declare no one-to-one connectivity. Use one linked SU2 configuration per '
                         f'zone. Zones: {", ".join(z["name"] for z in zones)}.')
    start = np.r_[0, np.cumsum([len(z['points']) for z in zones])]
    points = np.concatenate([z['points'] for z in zones])
    if not np.isfinite(points).all():
        raise ValueError('Nonfinite CGNS coordinates.')
    at = {z['name']: i for i, z in enumerate(zones)}
    single = any(z['points'].dtype == np.float32 for z in zones)
    tol = float(np.ptp(points, axis=0).max()) * (1e-6 if single else 1e-9)
    union = _Union(len(points))
    groups_of = list(range(len(zones)))
    for i, zone in enumerate(zones):
        for name, donor, how, own, target in zone['pairs']:
            check()
            if donor not in at or at[donor] == i:
                raise ValueError(f'CGNS interface {zone["name"]}/{name} needs another zone as its donor.')
            j = at[donor]
            if how == 'faces':
                a, b = _face_pairs(f'{zone["name"]}/{name}', zone, zones[j], own, target, tol)
            else:
                a, b = _ids(zone, own), _ids(zones[j], target)
            a, b = a + start[i], b + start[j]
            gap = np.linalg.norm(points[a] - points[b], axis=1).max()
            if gap > tol:
                raise ValueError(f'CGNS interface {zone["name"]}/{name} pairs points {gap:.3g} apart. '
                                 'Only coincident interfaces can be joined.')
            for u, v in zip(a.tolist(), b.tolist()):
                union.join(u, v)
            old, new = groups_of[i], groups_of[j]
            groups_of = [new if g == old else g for g in groups_of]
    if len(set(groups_of)) != 1:
        raise ValueError('Some CGNS zones are not connected to the others. Use one linked SU2 configuration per zone.')
    root = np.array([union.find(i) for i in range(len(points))])
    kept, number = np.unique(root, return_inverse=True)
    owner = np.searchsorted(start, np.arange(len(points)), side='right') - 1
    for i in range(len(zones)):
        if len(np.unique(number[owner == i])) != (owner == i).sum():
            raise ValueError(f'CGNS connectivity folds zone {zones[i]["name"]} onto itself.')

    cells, faces = [], Counter()
    for i, zone in enumerate(zones):
        for rec in zone['interior']:
            for code, row in _cell_lines(rec):
                ids = number[np.asarray(row) + start[i]].tolist()
                cells.append((code, ids))
                faces.update(frozenset(ids[k] for k in f) for f in FACES[code])
        check()
    if faces and max(faces.values()) > 2:
        raise ValueError('Joined CGNS zones overlap: one face belongs to more than two cells.')
    seen = Counter(name for z in zones for name in z['boundaries'] if name not in z['connected'])
    boundaries, dropped, covered = {}, Counter(), set()
    for i, zone in enumerate(zones):
        for name, rec in zone['boundaries'].items():
            label = name if seen[name] < 2 else f'{zone["name"].replace(" ", "")}_{name}'
            rows = []
            for row in _face_nodes(rec):
                ids = number[np.asarray(row) + start[i]].tolist()
                key = frozenset(ids)
                if faces.get(key) == 2:
                    dropped[f'{zone["name"]}/{name}'] += 1
                    continue
                if name in zone['connected']:
                    raise ValueError(f'CGNS interface {zone["name"]}/{name} leaves faces without a donor cell.')
                if faces.get(key) != 1 or key in covered:
                    raise ValueError(f'Boundary {label} repeats a face or does not touch one volume cell.')
                covered.add(key)
                rows.append(ids)
            if rows:
                boundaries[marker_name(label, boundaries)] = rows
    missing = sum(n == 1 for n in faces.values()) - len(covered)
    if missing or not boundaries:
        raise ValueError(f'{missing} exterior faces have no boundary after joining the CGNS zones.')
    raw = HashedBytes(f'% SU2Flow joined CGNS source SHA256 {digest_of(data)}\n'.encode()
                      + _write(zones[0]['dim'], cells, points[kept], boundaries, check))
    check()
    mesh, reports = parse(raw)
    reports[0].update(cgns_zones=[z['name'] for z in zones], cgns_zone_type='Joined',
                      merged_points=int(len(points) - len(kept)))
    notes.extend(f'{name} · {count} interface faces became interior' for name, count in dropped.items())
    renamed = sorted(n for n, c in seen.items() if c > 1)
    if renamed:
        notes.append('Zone names added to repeated boundaries: ' + ', '.join(renamed))
    return raw, mesh, reports, notes


def linked(data, case, cancelled=None):
    """Combined viewport mesh for a master configuration. File names come from its zones."""
    from .zone_meshes import TAG, layout
    import json
    pairs = layout(case)
    parts, notes = separate(data, cancelled)
    if len(parts) != len(pairs):
        raise ValueError(f'The configuration has {len(pairs)} zones but the CGNS file has {len(parts)}: '
                         + ', '.join(name for name, _, _ in parts) + '.')
    raw = [TAG + json.dumps(pairs, ensure_ascii=True, separators=(',', ':')).encode('ascii'),
           f'\nNZONE= {len(pairs)}'.encode()]
    for i, (_, body, _) in enumerate(parts, 1):
        raw.extend((f'\nIZONE= {i}\n'.encode(), body))
    raw = b''.join(raw)
    mesh, reports = parse(raw)
    for report, (name, _, detail) in zip(reports, parts, strict=True):
        report.update(cgns_zone=name, cgns_zone_type=detail['cgns_zone_type'])
    order = [f'zone{i} · {name} → {filename}' for i, ((name, _, _), (_, filename)) in enumerate(zip(parts, pairs))]
    return raw, mesh, reports, order + notes
