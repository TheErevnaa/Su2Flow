"""Where a new surface goes: inside the bounds of the mesh, not size 1 at the origin."""
import dataclasses


def fromBounds(scaffold, kind, bounds):
    """``scaffold`` placed and sized by ``bounds``; unchanged for other kinds or without a mesh."""
    from su2flow_ui.base.plot import plot_builder
    line = plot_builder.defaultLine(bounds)
    if line is None:
        return scaffold
    centre = [0.5 * (bounds[2 * i] + bounds[2 * i + 1]) for i in range(3)]
    size = [bounds[2 * i + 1] - bounds[2 * i] for i in range(3)]
    radius = 0.25 * min(s for s in size if s > 0)

    def vec(name, values):
        return {name + axis: f'{v:.6g}' for axis, v in zip('XYZ', values)}

    if kind == 'plane':
        fields = {**vec('origin', centre), **vec('boundsMin', bounds[0::2]), **vec('boundsMax', bounds[1::2])}
    elif kind == 'disk':
        fields = {**vec('center', centre), 'outerRadius': f'{radius:.6g}'}
    elif kind == 'sphere':
        fields = {**vec('center', centre), 'radius': f'{radius:.6g}'}
    elif kind == 'point':
        fields = vec('point', centre)
    elif kind in ('line', 'rake'):
        fields = {**vec('point1', line[0]), **vec('point2', line[1])}
    elif kind == 'parallelogram':       # in the plane of the two longest sides, half as wide
        u, v = sorted(sorted(range(3), key=lambda i: -size[i])[:2])
        origin = list(centre)
        origin[u] -= 0.25 * size[u]
        origin[v] -= 0.25 * size[v]
        first, second = list(origin), list(origin)
        first[v] += 0.5 * size[v]
        second[u] += 0.5 * size[u]
        fields = {**vec('origin', origin), **vec('point1', first), **vec('point2', second)}
    else:
        return scaffold
    return dataclasses.replace(scaffold, **fields)
