"""FoamFlow 1.1.7 viewport behaviour for flat SU2 cases.

A 2D SU2 mesh is one sheet in x and y without thickness, and its markers are lines.
The base expects a slab whose front and back are patches of faces. The functions
before ``install`` need neither a window nor the base.
"""
import logging
import math

logger = logging.getLogger(__name__)

REACH_PX = 6.           # how far a click may miss a line
SELECTED = 'Magenta'    # the base marks the edges of a selected face with it
COLOUR_WIDTH = 4        # pixels of a line that shows field colours
_FLAT = 1e-9
BOX_ORDER = 'Each box max must be greater than the box min.'     # text of the base


# ------------------------------------------------------------------ geometry


def only_lines(data):
    """``data`` is vtkPolyData made of lines, like a marker of a 2D mesh."""
    return bool(data is not None and data.IsA('vtkPolyData') and data.GetNumberOfLines()
                and not data.GetNumberOfPolys() and not data.GetNumberOfStrips())


def surface_of(actor):
    mapper = actor.GetMapper() if actor is not None and hasattr(actor, 'GetMapper') else None
    return mapper.GetInput() if mapper is not None and hasattr(mapper, 'GetInput') else None


def flat_axis(surfaces):
    """The axis across a case whose boundary is lines in one plane, else None."""
    surfaces = list(surfaces)
    if not surfaces or not all(map(only_lines, surfaces)):
        return None
    boxes = [surface.GetBounds() for surface in surfaces]
    size = [max(b[2*i+1] for b in boxes) - min(b[2*i] for b in boxes) for i in range(3)]
    flat = [i for i in range(3) if size[i] <= _FLAT * max(size)]
    return flat[0] if len(flat) == 1 else None


def joined_lines(surfaces):
    """The marker lines of all surfaces as one vtkPolyData, without fields."""
    from vtkmodules.vtkCommonDataModel import vtkPolyData
    from vtkmodules.vtkFiltersCore import vtkAppendPolyData
    append = vtkAppendPolyData()
    for surface in surfaces:
        bare = vtkPolyData()
        bare.CopyStructure(surface)
        append.AddInputData(bare)
    append.Update()
    return append.GetOutput()


def line_distance(data, matrix, size, at):
    """Pixels from ``at`` to the nearest line of ``data``. inf when none is in front.

    ``matrix`` takes mesh coordinates to the view cube (4x4), ``size`` is the view in pixels.
    """
    import numpy as np
    from vtkmodules.util.numpy_support import vtk_to_numpy
    cells = data.GetLines()
    offsets = vtk_to_numpy(cells.GetOffsetsArray()).astype(np.int64)
    ids = vtk_to_numpy(cells.GetConnectivityArray()).astype(np.int64)
    if len(ids) < 2:
        return math.inf
    joins = np.ones(len(ids) - 1, dtype=bool)
    ends = offsets[1:-1] - 1                    # the last point of a cell is not joined to the next cell
    joins[ends[(ends >= 0) & (ends < len(joins))]] = False
    points = vtk_to_numpy(data.GetPoints().GetData())
    cube = np.c_[points, np.ones(len(points))] @ np.asarray(matrix, dtype=float).T
    front = cube[:, 3] > 0
    joins &= front[ids[:-1]] & front[ids[1:]]
    if not joins.any():
        return math.inf
    pixels = np.full((len(points), 2), np.nan)
    pixels[front] = (cube[front, :2] / cube[front, 3:4] + 1.) / 2. * np.asarray(size, dtype=float)
    start = pixels[ids[:-1][joins]]
    along = pixels[ids[1:][joins]] - start
    rel = np.asarray(at, dtype=float) - start
    square = (along ** 2).sum(axis=1)
    part = np.clip((rel * along).sum(axis=1) / np.where(square > 0, square, 1.), 0., 1.)
    return float(np.sqrt(((rel - part[:, None] * along) ** 2).sum(axis=1)).min())


# -------------------------------------------------------------------- clicks
def _is_surface(name):
    """The sheet of a stored surface, or a graphic (its actor carries the item's UUID)."""
    from uuid import UUID
    try:
        UUID(name[len('surface:'):] if name.startswith('surface:') else name)
    except ValueError:
        return False
    return True


def rank(actor, is_wall):
    """0 a stored surface or graphic, 1 a solid wall, None anything a click should not find."""
    if not (actor.GetVisibility() and actor.GetPickable()):
        return None
    if is_wall(actor):                          # faint walls only frame a graphic
        return 1 if actor.GetProperty().GetOpacity() >= 1. else None
    return 0 if _is_surface(actor.GetObjectName() or '') else None


def nearest_line(actors, is_wall, distance, reach=REACH_PX):
    """The line actor within ``reach`` pixels. A stored surface comes before a wall."""
    best = None
    for actor in actors:
        order = rank(actor, is_wall)
        data = surface_of(actor)
        if order is None or not only_lines(data):
            continue
        key = order, distance(actor, data)
        if key[1] <= reach and (best is None or key < best[0]):
            best = key, actor
    return best[1] if best else None


def _view_distance(renderer, x, y):
    import numpy as np
    width, height = renderer.GetSize()
    left, bottom = renderer.GetOrigin()
    view = renderer.GetActiveCamera().GetCompositeProjectionTransformMatrix(width / height, -1., 1.)

    def array(matrix):
        return np.array([[matrix.GetElement(i, j) for j in range(4)] for i in range(4)])
    view = array(view)
    return lambda actor, data: line_distance(data, view @ array(actor.GetMatrix()), (width, height),
                                             (x - left, y - bottom))


def refined(renderer, x, y, hit, flat, overlay, is_wall):
    """The object meant by a click whose exact pixel shows ``hit``."""
    if flat:
        if only_lines(surface_of(hit)) or min(renderer.GetSize()) <= 0:
            return hit
        return nearest_line(renderer.GetActors(), is_wall, _view_distance(renderer, x, y)) or hit
    if hit is None or hit is not overlay:
        return hit
    from vtkmodules.vtkRenderingCore import vtkPropCollection, vtkPropPicker
    walls = vtkPropCollection()
    for actor in renderer.GetActors():
        if actor is not overlay and rank(actor, is_wall) == 1:
            walls.AddItem(actor)
    if not walls.GetNumberOfItems():
        return hit
    picker = vtkPropPicker()
    picker.PickProp(int(x), int(y), renderer, walls)
    return picker.GetActor() or hit


# ------------------------------------------------------------------- handles
def in_sheet(start, normal):
    """``normal`` turned back into the sheet when the drag began in it. None: no direction is left."""
    if abs(start[2]) > _FLAT:
        return tuple(normal)
    length = math.hypot(normal[0], normal[1])
    return (normal[0] / length, normal[1] / length, 0.) if length > 1e-6 else None


def held(kind, payload, start):
    """A dragged ``payload`` with the z values that ``start`` (the geometry before the drag) had."""
    if start is None or start[0] != kind or kind not in ('point', 'line', 'sphere', 'box'):
        return payload
    return tuple((*new[:2], old[2]) if isinstance(new, (tuple, list)) else new
                 for new, old in zip(payload, start[1:]))


def thick_box(low, high):
    """Corners for the box handles. VTK gives a box without z thickness no usable faces."""
    low, high = [min(p) for p in zip(low, high)], [max(p) for p in zip(low, high)]
    size = max(b - a for a, b in zip(low, high))
    if high[2] - low[2] <= _FLAT * size:
        low[2], high[2] = low[2] - .01 * size, high[2] + .01 * size
    return tuple(low), tuple(high)


def start_gesture(original, flat, travel):
    """The centre dot slides along the cut. Seen face-on, the base finds no point for it."""
    def start(plane, handle, ray):
        begun = original(plane, handle, ray)
        normal = plane._normal
        if handle != 'centre' or 'direction' in begun or abs(normal[2]) > _FLAT or not flat():
            return begun
        along = -normal[1], normal[0], 0.
        return dict(direction=along, travel0=travel(plane._origin, along, *ray))
    start.su2_flat = True
    return start


def gesture(original, flat, angle):
    def move(plane, ray, snap):
        origin, normal = original(plane, ray, snap)
        if normal is None or abs(normal[2]) <= _FLAT or not flat():
            return origin, normal
        before = plane._drag['normal']
        kept = in_sheet(before, normal)
        if kept is None:
            return origin, None
        if kept != tuple(normal):
            plane._angle = angle(before, kept)
        return origin, kept
    move.su2_flat = True
    return move


# ------------------------------------------------------------------- install
def flat_case():
    """The open project shows a 2D SU2 mesh."""
    from su2flow_ui.app import app
    import su2_results
    window = getattr(app, 'window', None)
    return bool(su2_results.active(window) and
                all(zone.ndime == 2 for zone in window.su2_geometry[1].zones))


def install_outline():
    from su2flow_ui.view.shell import domain_outline as base
    surfaces, edges = base.DomainOutline._surfaces, base.domainEdges
    if getattr(edges, 'su2_flat', False):
        return

    def with_lines(actors):
        from su2flow_ui.mesh.mesh_model import isMeshPart
        from .flat_sheets import is_sheet
        actors = [actor for actor in actors if not is_sheet(actor)]     # the lines alone are the outline
        found = surfaces(actors)
        return found or [data for data in map(surface_of, filter(isMeshPart, actors)) if only_lines(data)]

    def domain_edges(found):
        found = list(found)
        return joined_lines(found) if found and all(map(only_lines, found)) else edges(found)
    domain_edges.su2_flat = True
    base.DomainOutline._surfaces = staticmethod(with_lines)
    base.domainEdges = domain_edges


def install_first_view():
    from su2flow_ui.mesh import first_view as base
    original = base.firstDirection
    if getattr(original, 'su2_flat', False):
        return

    def direction(infos):
        # The mesh is drawn before window.su2_geometry is set, so the surfaces decide.
        from .flat_sheets import boundaries
        axis = flat_axis(info.dataSet for info in boundaries(infos).values())
        return original(infos) if axis is None else base.FACE_ON[axis]
    direction.su2_flat = True
    base.firstDirection = direction
    show = base.showFirst

    def show_first(view, infos):
        from su2flow import view_names
        shown = show(view, infos)
        if infos:
            view_names.set_flat(view, flat_axis(info.dataSet for info in infos.values()))
        return shown
    base.showFirst = show_first


def install_clicks():
    from su2flow_ui.app import app
    from su2flow_ui.mesh import mesh_model
    from widgets.rendering.rendering_widget import RenderingWidget
    import su2_results
    original = RenderingWidget.pickActor
    if getattr(original, 'su2_flat', False):
        return

    def pick(widget, x, y):
        hit = original(widget, x, y)
        window = getattr(app, 'window', None)
        if not su2_results.active(window):
            return hit
        props = getattr(window, 'su2_props', None)
        try:
            return refined(widget._renderer, x, y, hit, flat_case(), props[0] if props else None,
                           mesh_model.isMeshPart)
        except Exception:                       # the exact pick still stands
            logger.warning('The click was not refined for the mesh.', exc_info=True)
            return hit
    pick.su2_flat = True
    RenderingWidget.pickActor = pick

    highlight, surface = mesh_model._applyHighlight, mesh_model._applySurfaceMode

    def mark(actor):
        highlight(actor)
        if only_lines(surface_of(actor)):
            actor.GetProperty().SetColor(mesh_model._colour(SELECTED))
            actor.GetProperty().SetLineWidth(3)

    def unmark(actor):
        surface(actor)
        if only_lines(surface_of(actor)):       # the base leaves the width of the mark
            actor.GetProperty().SetLineWidth(1)
    mesh_model._applyHighlight = mark
    mesh_model._applySurfaceMode = unmark


def install_handles():
    from su2flow_ui.view.results.workspace import plane_manipulator as planes
    from su2flow_ui.view.results.workspace.surface_editor_preview import SurfaceEditorPreview as Preview
    Plane = planes.PlaneManipulator
    if getattr(Plane._gesture, 'su2_flat', False):
        return
    Plane._startGesture = start_gesture(Plane._startGesture, flat_case, planes.pointer_travel)
    Plane._gesture = gesture(Plane._gesture, flat_case, planes.angle_between)
    started, finished, short = Preview._dragStarted, Preview._dragFinished, Preview._short
    place = Preview._placeWidget

    def placed(preview, geometry):
        if geometry[0] == 'box' and flat_case():
            geometry = ('box', *thick_box(*geometry[1:]))   # for display: held() keeps the stored z
        return place(preview, geometry)

    def start(preview, *args):
        preview._su2_start = None
        if flat_case():
            try:
                preview._su2_start = preview._editor.widgetGeometry()
            except Exception:                   # the form does not read: nothing to keep
                logger.debug('no geometry before the drag', exc_info=True)
        started(preview, *args)

    def finish(preview, *args):
        finished(preview, *args)
        before = getattr(preview, '_su2_start', None)
        preview._su2_start = None
        if before is not None and before[0] in ('point', 'line', 'sphere', 'box'):
            preview.syncWidget()                # the handle goes to the place that was kept

    def shortened(preview, kind, payload):
        return held(kind, short(preview, kind, payload), getattr(preview, '_su2_start', None))
    Preview._dragStarted, Preview._dragFinished, Preview._short = start, finish, shortened
    Preview._placeWidget = placed


def flat_box_errors(original, flat):
    """A box region of a 2D case may be as thin as its sheet: z min may equal z max."""
    def errors(region):
        found = original(region)
        if len(found) != 1 or region.method != 'box' or found[0] != BOX_ORDER or not flat():
            return found
        low, high = ([float(getattr(region, f'box{end}{axis}')) for axis in 'XYZ'] for end in ('Min', 'Max'))
        return [] if low[0] < high[0] and low[1] < high[1] and low[2] == high[2] else found
    errors.su2_flat = True
    return errors


def readable_lines(actors, is_wall, colour, own=()):
    """Draw the walls that are lines in ``colour``. ``own`` are the colours that may be replaced: a mark stays."""
    def near(a, b):
        return all(abs(x - y) < 1e-3 for x, y in zip(a, b))
    from .flat_sheets import is_sheet
    for actor in actors:
        if is_wall(actor) and (only_lines(surface_of(actor)) or
                               is_sheet(actor) and actor.GetProperty().GetRepresentation() != 2):
            prop = actor.GetProperty()
            if not near(prop.GetColor(), colour) and any(near(prop.GetColor(), c) for c in own):
                prop.SetColor(*colour)


def dark_fill():
    """The dark theme's quiet surface colour, for the cells of a flat mesh: pale grey glares on the dark ground."""
    from su2flow_ui.view.theming.tokens import TokenSet
    value = TokenSet.load('dark').color('card.border').lstrip('#')
    return tuple(int(value[i:i + 2], 16) / 255. for i in (0, 2, 4))


def calm_sheets(actors, dark, pale, calm):
    """The cells of a flat mesh are ``calm`` on a dark ground and ``pale`` otherwise. A mark stays."""
    from .flat_sheets import is_sheet
    for actor in actors:
        if not is_sheet(actor):
            continue
        prop = actor.GetProperty()
        want, other = (calm, pale) if dark and prop.GetRepresentation() == 2 else (pale, calm)
        if all(abs(x - y) < 1e-3 for x, y in zip(prop.GetColor(), other)):
            prop.SetColor(*want)


def install_line_colour():
    """The base draws every wall in pale grey, which cannot be seen as a thin line on the light background."""
    from su2flow_ui.mesh import mesh_model
    from su2flow_ui.view.results.graphics.legend_layout import textColourFor
    from widgets.rendering.rendering_widget import RenderingWidget
    original = RenderingWidget.__init__
    if getattr(original, 'su2_flat', False):
        return
    light, dark = (1., 1., 1.), (0., 0., 0.)

    def start(renderer, _event):
        first = renderer.GetBackground()
        second = renderer.GetBackground2() if renderer.GetGradientBackground() else first
        ground = [(a + b) / 2. for a, b in zip(first, second)]
        colour = textColourFor(ground)
        if colour is None:
            return
        own = [mesh_model._colour('Gainsboro')] + [c for c in map(textColourFor, (light, dark)) if c]
        collection = renderer.GetActors()
        collection.InitTraversal()
        actors = [collection.GetNextActor() for _ in range(collection.GetNumberOfItems())]
        readable_lines(actors, mesh_model.isMeshPart, colour, own)
        calm_sheets(actors, 0.2126 * ground[0] + 0.7152 * ground[1] + 0.0722 * ground[2] < 0.5,
                    tuple(mesh_model._colour('Gainsboro')), dark_fill())

    def init(widget, *args, **kwargs):
        original(widget, *args, **kwargs)
        widget._renderer.AddObserver('StartEvent', start)
    init.su2_flat = True
    RenderingWidget.__init__ = init


def colour_width(control):
    """A wall of a 2D case that shows field colours is wider than the outline that lies on the same place."""
    actor = control._scaffoldActor
    if not control._highlighted and only_lines(surface_of(actor)):
        actor.GetProperty().SetLineWidth(1 if control._displayItem.solidColor else COLOUR_WIDTH)


def install_colour_width():
    """One pixel of colour under a grey outline of one pixel looks grey."""
    from su2flow_ui.view.results.graphics.display_control import DisplayControl
    if getattr(DisplayControl._applyDisplayMode, 'su2_flat', False):
        return
    apply, unmark = DisplayControl._applyDisplayMode, DisplayControl._highlightOff

    def applied(control):
        apply(control)
        colour_width(control)

    def unmarked(control):
        unmark(control)                 # sets the width again
        colour_width(control)
    applied.su2_flat = True
    DisplayControl._applyDisplayMode, DisplayControl._highlightOff = applied, unmarked


def install_box_region():
    from su2flow_ui.base.scaffold.region_scaffold import RegionScaffold
    if not getattr(RegionScaffold.validationErrors, 'su2_flat', False):
        RegionScaffold.validationErrors = flat_box_errors(RegionScaffold.validationErrors, flat_case)


def install():
    install_outline()
    install_box_region()
    install_first_view()
    install_clicks()
    install_line_colour()
    install_colour_width()
    install_handles()
    from . import planar_features
    planar_features.install()
