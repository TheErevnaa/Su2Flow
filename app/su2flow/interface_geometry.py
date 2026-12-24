"""Advisory geometry comparison of the two sides of an SU2 8.6.0 zone interface.

SU2 interpolates between nonmatching sides and sets no limit on gaps, area or facet size.
Every number here is a measurement of the staged meshes at their initial position.
"""
import numpy as np

SAMPLES = 20000
COVERAGE = .99      # advisory threshold, not an SU2 limit


def surface(zone, name):
    """Compact copy of one marker: 3D points and faces with local indices."""
    faces = [f for m in zone.markers if m.name == name for f in m.cells]
    used = sorted({i for f in faces for i in f[1:]})
    if not used:
        raise ValueError(f'{name} has no faces.')
    points = np.array([tuple(zone.points[i])[:zone.ndime] for i in used], dtype=float)
    if zone.ndime == 2:
        points = np.column_stack([points, np.zeros(len(points))])
    if not np.isfinite(points).all():
        raise ValueError(f'{name} has nonfinite coordinates.')
    local = {i: k for k, i in enumerate(used)}
    return dict(dimension=zone.ndime, points=points, faces=[tuple(local[i] for i in f[1:]) for f in faces])


def _measures(side):
    """Size, centroid and unit normal of each face. Size is length in 2D and area in 3D."""
    points, faces = side['points'], side['faces']
    size, centre, normal = np.empty(len(faces)), np.empty((len(faces), 3)), np.empty((len(faces), 3))
    widths = np.array([len(f) for f in faces])
    for width in np.unique(widths):
        rows = np.flatnonzero(widths == width)
        poly = points[np.array([faces[i] for i in rows])]
        centre[rows] = poly.mean(axis=1)
        if width == 2:
            edge = poly[:, 1] - poly[:, 0]
            vector = np.column_stack([edge[:, 1], -edge[:, 0], np.zeros(len(edge))])
        else:
            rel = poly - centre[rows, None]
            vector = np.cross(rel, np.roll(rel, -1, axis=1)).sum(axis=1) / 2
        size[rows] = np.linalg.norm(vector, axis=1)
        normal[rows] = vector / np.maximum(size[rows, None], 1e-300)
    return size, centre, normal


def _locator(side):
    from vtkmodules.util.numpy_support import numpy_to_vtk
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator, vtkUnstructuredGrid
    grid, points = vtkUnstructuredGrid(), vtkPoints()
    points.SetData(numpy_to_vtk(side['points'], deep=True))
    grid.SetPoints(points)
    for face in side['faces']:
        grid.InsertNextCell({2: 3, 3: 5, 4: 9}[len(face)], len(face), face)
    locator = vtkStaticCellLocator()
    locator.SetDataSet(grid)
    locator.BuildLocator()
    return grid, locator


def _closest(target, points):
    from vtkmodules.vtkCommonCore import reference
    from vtkmodules.vtkCommonDataModel import vtkGenericCell
    grid, locator = _locator(target)
    cell, found = vtkGenericCell(), [0., 0., 0.]
    distance, owner = np.empty(len(points)), np.empty(len(points), dtype=np.int64)
    for i, point in enumerate(points):
        index, part, square = reference(0), reference(0), reference(0.)
        locator.FindClosestPoint(point, found, cell, index, part, square)
        distance[i], owner[i] = float(square) ** .5, int(index)
    return distance, owner


def _one_way(source, target, measured, other):
    size, centre, normal = measured
    pick = np.arange(len(size))
    if len(pick) > SAMPLES:
        pick = np.linspace(0, len(size) - 1, SAMPLES).astype(np.int64)
    gap, owner = _closest(target, centre[pick])
    weight = size[pick]
    total = weight.sum()
    if not total:
        raise ValueError('An interface side has no measurable area.')
    # A face centre at least half of the local face size away faces no partner.
    span = lambda values: values if source['dimension'] == 2 else np.sqrt(values)
    reach = .5 * np.maximum(span(weight), span(other[0][owner]))
    covered = gap < reach
    angle = np.degrees(np.arccos(np.clip(np.abs((normal[pick] * other[2][owner]).sum(axis=1)), 0, 1)))
    return dict(faces=len(size), size=float(size.sum()), sampled_faces=len(pick), maximum_gap=float(gap.max()),
                mean_gap=float((gap * weight).sum() / total), coverage=float(weight[covered].sum() / total),
                mean_normal_angle_deg=float((angle[covered] * weight[covered]).sum() / weight[covered].sum())
                if covered.any() else None)


def _conformal(a, b, tol):
    if len(a['points']) != len(b['points']) or len(a['faces']) != len(b['faces']):
        return False
    from scipy.spatial import cKDTree
    gap, match = cKDTree(b['points']).query(a['points'])
    if gap.max() > tol or len(np.unique(match)) != len(match):
        return False
    return ({frozenset(int(match[i]) for i in f) for f in a['faces']} == {frozenset(f) for f in b['faces']})


def compare(a, b):
    """Measurements for one interface. Advisories never state that SU2 will fail."""
    if a['dimension'] != b['dimension']:
        raise ValueError('The interface joins a 2D and a 3D zone.')
    extent = max(float(np.ptp(s['points'], axis=0).max()) for s in (a, b))
    left, right = _measures(a), _measures(b)
    result = dict(conformal=_conformal(a, b, 1e-6 * extent), owner=_one_way(a, b, left, right),
                  partner=_one_way(b, a, right, left), units='mesh coordinates at the initial position')
    result['size_ratio'] = result['owner']['size'] / result['partner']['size']
    notes = []
    for label in ('owner', 'partner'):
        share = result[label]['coverage']
        if share < COVERAGE:
            notes.append(f'{100 * (1 - share):.1f}% of the {label} side has no opposite face within half a face size')
    if not result['conformal'] and abs(result['size_ratio'] - 1) > .02:
        notes.append(f'side sizes differ by a factor of {result["size_ratio"]:.3g}')
    result['advisories'] = notes
    return result
