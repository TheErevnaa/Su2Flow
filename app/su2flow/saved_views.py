"""Point measurements and cell selections on saved graphics and across SU2 zones.

A saved graphic owns its result time. Point and cell IDs are therefore read from
the volume held for that graphic, never from the frame shown on the mesh canvas.
"""
import math

import numpy as np


def _named(block):
    from su2flow_ui.base.selection.derived_op import _named as named
    return named(block)


def zone_grids(block, region=''):
    """Region name to internal mesh, for one SU2 zone or every zone in a block."""
    children = _named(block)
    if 'internalMesh' in children:
        found = {region or 'region0': children['internalMesh']}
    else:
        found = {name: _named(child).get('internalMesh') for name, child in children.items()
                 if child is not None and hasattr(child, 'GetNumberOfBlocks')}
        found = {name: grid for name, grid in found.items() if grid is not None}
        if region:
            if region not in found:
                raise ValueError(f'The saved graphic has no SU2 zone {region}.')
            found = {region: found[region]}
    if not found or any(g is None or not g.GetNumberOfCells() for g in found.values()):
        raise ValueError('The saved graphic has no volume cells for this selection.')
    return found


def graphic_grids(graphic):
    """Volumes of a saved graphic at its own time."""
    from .held_volume import complete_block
    block = getattr(graphic, 'polyMesh', None)
    ref = getattr(graphic, 'volumeRef', None)
    if block is None and ref is None:
        raise ValueError('Open the saved graphic before measuring or selecting its cells.')
    return zone_grids(complete_block(ref if ref is not None else block), getattr(graphic, 'region', '') or '')


def canvas_grids(window):
    import su2_results
    if not su2_results.active(window):
        raise ValueError('Load an SU2 mesh in this project first.')
    return {name: regions['internalMesh'].dataSet for name, regions in window.su2_blocks.items()}


def grids(window, controller):
    graphic = controller.graphic()
    return canvas_grids(window) if graphic is None else graphic_grids(graphic)


def resolve(found, points):
    """Coordinates for explicit (zone, point) pairs. A bare ID is allowed for one zone."""
    if not isinstance(points, list) or len(points) < 2:
        raise ValueError('Choose at least two mesh points.')
    pairs, xyz = [], []
    for item in points:
        if type(item) is int:
            if len(found) != 1:
                raise ValueError('Name the SU2 zone of every point. Zones: ' + ', '.join(found))
            zone, point = next(iter(found)), item
        elif isinstance(item, dict) and set(item) == {'zone', 'point'}:
            zone, point = item['zone'], item['point']
        else:
            raise ValueError('Give each point as a zone name and a zero-based point ID.')
        if not isinstance(zone, str) or zone not in found:
            raise ValueError(f'Choose an available SU2 zone: {", ".join(found)}.')
        if type(point) is not int or not 0 <= point < found[zone].GetNumberOfPoints():
            raise ValueError(f'Point {point} is outside {zone}.')
        pairs.append((zone, point))
        xyz.append(list(found[zone].GetPoint(point)))
    return pairs, xyz


def distances(pairs, xyz):
    lengths = [math.dist(a, b) for a, b in zip(xyz, xyz[1:])]
    return dict(points=[dict(zone=z, point=p) for z, p in pairs], coordinates=xyz, segments=lengths,
                length=math.fsum(lengths), displacement=[b - a for a, b in zip(xyz[0], xyz[-1])],
                units='mesh coordinates')


def measure(window, points):
    from .desktop_viewport import tools
    controller = tools(window)
    return distances(*resolve(grids(window, controller), points))


def annotate(window, points, kind='distance'):
    """Draw a ruler or angle whose ends keep their zone and point IDs."""
    from .desktop_viewport import tools
    if kind not in ('distance', 'angle') or not isinstance(points, list) \
            or len(points) != (2 if kind == 'distance' else 3):
        raise ValueError('Choose two points for distance or three for angle, vertex second.')
    controller = tools(window)
    if controller._tool:
        raise ValueError('Finish the active viewport tool first.')
    pairs, xyz = resolve(grids(window, controller), points)
    data = distances(pairs, xyz)
    if min(data['segments']) == 0:
        raise ValueError('Adjacent points must be distinct.')
    controller.measurements.begin(kind)
    label = ''
    for point in xyz:
        label = controller.measurePoint(point)
    item = controller.measurements._items[-1]
    graphic = controller.graphic()
    if graphic is None:
        item['su2_zone_binding'] = (window.__dict__.setdefault('_su2_motion_scope', object()), tuple(pairs))
    else:
        item['su2_saved_binding'] = (graphic.uuid, tuple(pairs))
    return dict(data, label=label)


def move(item, points):
    """Redraw one finished ruler at new coordinates."""
    from su2flow_ui.view.results.graphics import viewport_geometry as geo
    item['points'] = [tuple(p) for p in points]
    line, label = item['actors']
    vertices = line.GetMapper().GetInput().GetPoints()
    for i, point in enumerate(points):
        vertices.SetPoint(i, *point)
    vertices.Modified()
    text = geo.measurementText(item['kind'], item['points'])
    if item['kind'] == 'distance':
        text = text.split('  ')[0]
        anchor = tuple((a + b) / 2 for a, b in zip(*item['points']))
    else:
        anchor = item['points'][1]
    label.SetInput(text)
    if label.IsA('vtkActor2D'):
        label.GetPositionCoordinate().SetValue(*anchor)
    else:
        label.SetPosition(*anchor)


def _follow(item, points):
    if [tuple(p) for p in points] != [tuple(p) for p in item['points']]:
        move(item, points)


def refresh_canvas(window, controller):
    """Move cross-zone rulers with the frame shown on the mesh canvas."""
    if controller.graphic() is not None:
        return
    found = None
    layer = controller.measurements
    for item in list(layer._items):
        binding = item.get('su2_zone_binding')
        if binding is None:
            continue
        token, pairs = binding
        found = canvas_grids(window) if found is None else found
        if token is not getattr(window, '_su2_motion_scope', None) or any(z not in found for z, _ in pairs):
            _remove(layer, item)
            continue
        _follow(item, [found[z].GetPoint(p) for z, p in pairs])


def refresh_saved(controller):
    """Move rulers of the bound graphic after its own time changes."""
    graphic = controller.graphic()
    if graphic is None:
        return
    items = [i for i in controller.measurements._items if i.get('su2_saved_binding')]
    if not items:
        return
    try:
        found = graphic_grids(graphic)
    except (ValueError, LookupError):
        found = {}
    for item in items:
        uid, pairs = item['su2_saved_binding']
        if uid != graphic.uuid or any(z not in found or p >= found[z].GetNumberOfPoints() for z, p in pairs):
            _remove(controller.measurements, item)
            continue
        _follow(item, [found[z].GetPoint(p) for z, p in pairs])


def _remove(layer, item):
    for actor in item['actors']:
        layer._renderer.RemoveActor(actor)
    layer._items.remove(item)


def merge_ids(previous, current, add):
    """Union per dataset. Keys identify the dataset revision that supplied the IDs."""
    if not add or not previous:
        return current
    if set(previous) != set(current) or any(previous[k][0] != current[k][0] for k in current):
        raise ValueError('Start a new selection after changing the graphic, its time or the visibility mode.')
    return {k: (current[k][0], np.union1d(previous[k][1], current[k][1]).astype(np.int64)) for k in current}


def _revision(data):
    return data.GetAddressAsString(''), data.GetMTime()


def select(window, controller, polygon, visible=False, add=False, zones=None):
    """Whole-cell selection through every chosen zone, or on the faces a saved graphic shows."""
    from su2flow_ui.view.results.graphics import viewport_geometry as geo
    from su2flow_ui.view.results.graphics.viewport_interaction import TOOL_SELECT_RECT, TOOL_SELECT_POLYGON, _append
    if visible:
        if zones is not None or controller.graphic() is None:
            raise ValueError('Visible faces belong to the displayed surfaces. Leave the zone list empty.')
        targets = {str(i): d for i, d in enumerate(controller.selectionTargets(True)) if d is not None}
    else:
        targets = grids(window, controller)
        if zones is not None:
            if (not isinstance(zones, list) or not zones or len(set(map(str, zones))) != len(zones)
                    or any(z not in targets for z in zones)):
                raise ValueError(f'Choose distinct SU2 zones from {", ".join(targets)}.')
            targets = {z: targets[z] for z in zones}
    if not targets:
        raise ValueError('Display a surface before selecting visible cells.')
    if controller._tool in (TOOL_SELECT_RECT, TOOL_SELECT_POLYGON):
        controller.cancelTool()
    renderer = controller.renderer()
    depth = None
    if visible:
        renderer.GetRenderWindow().Render()
        depth = geo.zBuffer(renderer)
        if depth is None:
            raise ValueError('The current viewport has no depth buffer for visible-only selection.')
    current = {name: ((bool(visible), *_revision(data)),
                      np.asarray(geo.selectCellIds(renderer, data, polygon, visible, depth), dtype=np.int64))
               for name, data in targets.items()}
    state = getattr(controller, '_su2_zone_selection', None)
    if add and controller.selection is not None and (state is None or state[0] != id(controller.selection)):
        raise ValueError('Start a new selection before adding cells here.')
    chosen = merge_ids(state[1] if state and controller.selection is not None else None, current, add)
    pieces = [geo.extractCells(targets[name], ids) for name, (_, ids) in chosen.items() if ids.size]
    # Extraction can advance the source modification time without changing cells.
    chosen = {name: ((bool(visible), *_revision(targets[name])), ids) for name, (_, ids) in chosen.items()}
    controller._su2_selection = None
    data = controller._setSelection(_append(pieces))
    controller._su2_zone_selection = (id(data), chosen) if data is not None else None
    return data, {name: ids for name, (_, ids) in chosen.items()}


def install():
    """Keep rulers on saved graphics when the graphic time changes."""
    from functools import wraps
    from su2flow_ui.view.results.graphics import overlay_parts
    from su2flow_ui.view.results.graphics.viewport_interaction import toolsOf
    original = overlay_parts.retime
    if getattr(original, 'su2_rulers', False):
        return

    @wraps(original)
    async def retime(view, *args, **kwargs):
        result = await original(view, *args, **kwargs)
        controller = toolsOf(view)
        if controller is not None:
            refresh_saved(controller)
        return result

    retime.su2_rulers = True
    overlay_parts.retime = retime


def commands(window):
    def measure_points(points):
        return measure(window, points)

    def annotate_points(points, kind='distance'):
        return annotate(window, points, kind)

    def select_cells(vertices, visible_only=False, add=False, zones=None):
        if (type(visible_only) is not bool or type(add) is not bool or not isinstance(vertices, list)
                or len(vertices) < 3 or any(
                    not isinstance(p, list) or len(p) != 2 or
                    any(type(c) not in (int, float) or not math.isfinite(c) for c in p) for p in vertices)):
            raise ValueError('Use three or more finite [x, y] pixel positions.')
        from .desktop_viewport import tools
        data, ids = select(window, tools(window), vertices, visible_only, add, zones)
        return dict(cells=0 if data is None else data.GetNumberOfCells(),
                    points=0 if data is None else data.GetNumberOfPoints(),
                    bounds=None if data is None else list(data.GetBounds()),
                    datasets={name: int(len(v)) for name, v in ids.items()})

    return {'viewport.measure_zone_points': measure_points,
            'viewport.annotate_zone_points': annotate_points,
            'viewport.select_zone_cells': select_cells}
