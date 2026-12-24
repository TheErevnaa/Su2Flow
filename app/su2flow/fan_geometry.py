"""Resolve a single planar SU2 fan pair for flow along its measured normal.

This is a geometric convention only. The caller must confirm operating direction,
exclude competing relations and supply the actuator model and physical values.
"""
from collections import defaultdict
from math import isfinite

import numpy as np

from core.multizone_mesh import _SU2_NODES
from core.su2_quality import FACES
from .periodic import check_jump


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _vector(value, label):
    _require(isinstance(value, (list, tuple)) and len(value) == 3 and
             all(type(x) in (int, float) and isfinite(x) for x in value),
             f"Expected a finite three-component fan {label}.")
    return np.asarray(value, dtype=float)


def _pair(relation):
    block = relation.get('jumpSurface')
    _require(isinstance(block, dict) and relation.get('kind') == 'jump' and
             relation.get('jumpKind', block.get('kind')) == block.get('kind') == 'fan',
             "Expected a fan jump, not a porous or other interface.")
    verification = relation.get('verification')
    if isinstance(verification, dict):
        verification = verification.get('status')
    _require(verification == 'verified' and relation.get('state', 'valid') == 'valid'
             and not relation.get('verificationReason'),
             "Fan geometry must be verified and valid.")
    _require(block.get('form') == 'conformal' and relation.get('form', 'conformal') == 'conformal'
             and not relation.get('shared') and not relation.get('coupled'),
             "Expected a single uncoupled conformal fan pair.")
    names = []
    for side in ('owner', 'neighbour'):
        name = block.get(side + 'Patch')
        members = relation.get(side)
        if isinstance(members, dict):
            members = [members]
        _require(isinstance(name, str) and name.strip() and isinstance(members, list)
                 and len(members) == 1 and members[0].get('solverName') == name,
                 f"Expected exactly one matching {side} boundary for the fan.")
        for key in ('region', 'patchUuid'):
            if key in block and key in members[0]:
                _require(members[0][key] == block[key], f"Fan {side} {key} mismatch.")
        names.append(name)
    _require(names[0] != names[1], "Fan boundaries must be distinct.")
    if 'exportedPatches' in relation:
        rows = relation['exportedPatches']
        _require(len(rows) == 2 and {r.get('patch') for r in rows} == set(names)
                 and all(r.get('type', 'marker') == 'marker' and
                         r.get('region', block.get('region')) == block.get('region') for r in rows),
                 "Exported boundary membership differs from the fan pair.")
    return block, names


def _owners(zone, faces, names):
    """Index just the relevant volume faces, never all cells in a large run."""
    targets = {frozenset(face[1:]) for group in faces for face in group}
    nodes = {i for key in targets for i in key}
    for marker in zone.markers:
        if marker.name not in names:
            _require(not any(frozenset(face[1:]) in targets for face in marker.cells),
                     "Fan face belongs to another boundary.")
    owners = {}
    for cell in zone.elements:
        ids = cell[1:]
        if len(nodes.intersection(ids)) < 3:
            continue
        _require(cell[0] in (10, 12, 13, 14) and
                 len(set(ids)) == len(ids) == _SU2_NODES[cell[0]] and
                 min(ids) >= 0 and max(ids) < len(zone.points), "Invalid fan owner cell.")
        for local in FACES[cell[0]]:
            key = frozenset(ids[i] for i in local)
            if key in targets:
                _require(key not in owners, "Fan face has multiple volume owners.")
                owners[key] = [i for i in ids if i not in key]
    _require(len(owners) == len(targets), "Fan face has no matching volume owner.")
    return owners


def _side(points, faces, owners, normal, origin, tol):
    edges = defaultdict(list)
    area, moment = 0., np.zeros(3)
    signs = set()
    for index, face in enumerate(faces):
        ids = list(face[1:])
        xyz = points[ids]
        for a, b in zip(ids, ids[1:] + ids[:1]):
            edges[tuple(sorted((a, b)))].append(index)
        turns = []
        for i in range(len(ids)):
            v = np.cross(xyz[i] - xyz[i-1], xyz[(i+1) % len(ids)] - xyz[i])
            length = np.linalg.norm(v)
            _require(length > tol**2 and abs(v @ normal) >= length * (1 - 1e-9),
                     "Degenerate fan face or inconsistent surface normal.")
            turns.append(v @ normal > 0)
        _require(all(turns) or not any(turns), "Folded or nonconvex fan face.")
        for j in range(1, len(ids)-1):
            tri = xyz[[0, j, j+1]]
            weight = np.linalg.norm(np.cross(tri[1]-tri[0], tri[2]-tri[0])) / 2
            area += weight
            moment += weight * (tri.mean(axis=0) - origin)
        # Every off-face vertex must lie strictly in one half-space. This also
        # rejects flat cells and cells straddling the disk despite a valid centroid.
        depth = (points[owners[frozenset(ids)]] - origin) @ normal
        _require(len(depth) and np.isfinite(depth).all() and np.all(np.abs(depth) > tol),
                 "Ambiguous fan owner depth.")
        signs.update(np.sign(depth))
    _require(len(signs) == 1, "Fan boundary has volume owners on both sides.")
    links = defaultdict(set)
    for group in edges.values():
        _require(len(group) <= 2, "Fan surface has a non-manifold edge.")
        if len(group) == 2:
            a, b = group
            links[a].add(b)
            links[b].add(a)
    found, stack = set(), [0]
    while stack:
        i = stack.pop()
        if i not in found:
            found.add(i)
            stack.extend(links[i] - found)
    _require(len(found) == len(faces), "Fan boundary contains disconnected surfaces.")
    return signs.pop(), float(area), origin + moment / area


def _direction(zone, relation):
    block, names = _pair(relation)
    _require(zone.ndime == 3, "Fan orientation requires a 3D volume mesh.")
    normal = _vector(block.get('normal'), 'normal')
    length = np.linalg.norm(normal)
    _require(abs(length - 1) <= 1e-6, "Expected a unit fan normal.")
    normal /= length
    if 'normal' in relation:
        _require(np.allclose(normal, _vector(relation['normal'], 'normal'), rtol=0, atol=1e-6),
                 "Conflicting fan normals.")
    points = np.asarray(zone.points, dtype=float)[:, :3]
    groups = []
    for name in names:
        matching = [m.cells for m in zone.markers if m.name == name]
        _require(len(matching) == 1 and len(matching[0]), f"Expected one nonempty boundary {name}.")
        for face in matching[0]:
            _require((face[0], len(face)) in ((5, 4), (9, 5)) and
                     len(set(face[1:])) == len(face)-1 and min(face[1:]) >= 0
                     and max(face[1:]) < len(points), "Invalid fan face connectivity.")
        groups.append(matching[0])
    ids = {i for group in groups for face in group for i in face[1:]}
    xyz = points[list(ids)]
    _require(np.isfinite(xyz).all(), "Nonfinite fan coordinates.")
    reason, stats = check_jump(zone, *names)
    _require(not reason, reason)
    origin = xyz[0]
    tol = max(1e-12, float(np.ptp(xyz, axis=0).max()) * 1e-8,
              32 * np.finfo(float).eps * np.abs(xyz).max())
    _require(np.max(np.abs((xyz - origin) @ normal)) <= tol,
             "Fan is nonplanar or inconsistent with its normal.")
    owners = _owners(zone, groups, names)
    a, b = [_side(points, faces, owners, normal, origin, tol) for faces in groups]
    _require(a[0] != b[0], "Fan owners must be on opposite sides.")
    _require(np.isclose(a[1], b[1], rtol=1e-6, atol=0) and np.linalg.norm(a[2]-b[2]) <= tol,
             "Fan sides disagree in area or centre.")
    if 'area' in block:
        area = block['area']
        _require(type(area) in (int, float) and isfinite(area) and
                 np.isclose(a[1], area, rtol=1e-6, atol=0), "Fan area differs from the mesh.")
    if 'centre' in block:
        _require(np.linalg.norm(a[2] - _vector(block['centre'], 'centre')) <= tol,
                 "Fan centre differs from the mesh.")
    inlet, outlet = names if a[0] < 0 else reversed(names)
    return dict(inlet=inlet, outlet=outlet, normal=normal.tolist(), faces=int(stats['faces_per_side']),
                shared_perimeter=int(stats['shared_perimeter']), area=a[1], centre=a[2].tolist())


def direction(zone, relation):
    """Return JSON-safe marker order for flow along the stated unit normal.

    Raise ValueError with the reason whenever the direction is not established.
    """
    try:
        with np.errstate(over='raise', invalid='raise', divide='raise'):
            return _direction(zone, relation)
    except (AttributeError, IndexError, KeyError, TypeError, ArithmeticError) as error:
        raise ValueError("Malformed fan relation or volume connectivity.") from error
