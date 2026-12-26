"""A picture that fits its model: the camera, the part of the view that is written, and the size of the body.

``place`` puts the camera so that the model fills the free part of the view with a margin. ``box`` is the part of
the view that holds the model and what is drawn beside it, as fractions with the origin at the bottom left.
"""
from __future__ import annotations

import logging
import math

from su2flow_ui.view.shell.interfaces import Rect

logger = logging.getLogger(__name__)

MARGIN = 0.05           # beside the model, as a share of it
FAR = 5.                # a model that much larger than the body is mostly far field
_ENDS = 36              # pixels beside a colour bar for its end numbers
_AIR = 8                # pixels round every other thing


def diagonal(bounds) -> float:
    return math.dist(bounds[::2], bounds[1::2])


def union(boxes):
    boxes = [b for b in boxes if b is not None and b[0] <= b[1]]
    if not boxes:
        return None
    return tuple((max if i % 2 else min)(b[i] for b in boxes) for i in range(6))


def _props(renderer) -> list:
    props = renderer.GetViewProps()
    props.InitTraversal()
    return [p for p in (props.GetNextProp() for _ in range(props.GetNumberOfItems())) if p is not None]


def modelBounds(renderer, leftOut=()):
    """Bounds of what the picture shows, without the mesh behind it and without the marks of tools."""
    from su2flow_ui.mesh.mesh_model import isMeshPart
    from widgets.rendering.tool_marks import isMark
    return union(p.GetBounds() for p in _props(renderer)
                 if p.IsA('vtkActor') and p.GetVisibility() and p.GetUseBounds() and not isMark(p)
                 and not isMeshPart(p) and p not in leftOut and p.GetBounds() is not None)


def shownBounds(renderer):
    """What a picture of the view has to fit. None keeps the view on the screen: several views side by side, or a
    far field much larger than the body."""
    from su2flow_ui.services.results.viewport_service import ResultsViewportService
    if splitView(renderer):
        return None
    layers = ResultsViewportService().layers
    bounds = modelBounds(renderer, [a for key in layers.keys() if key.startswith('base:') for a in layers.actors(key)])
    return None if bounds is None or mostlyFarField(bounds) else bounds


def note(recipe, spec, result) -> None:
    """Remember in the settings of a picture how it was framed, and the size it came out with."""
    if not spec.extra.get('fit') and not spec.asSeen or not recipe.camera:
        return
    recipe.camera['framing'] = 'fit' if spec.extra.get('fit') else 'screen'
    if spec.extra.get('fit') and result.paths:
        from PIL import Image
        try:
            with Image.open(result.paths[0]) as img:
                recipe.res = f'{img.width}x{img.height}'
        except OSError:         # a vector file has no pixels
            pass


def again(recipe, spec):
    """``spec`` for a picture that is drawn from its settings: framed as it was the first time."""
    from dataclasses import replace
    way = (recipe.camera or {}).get('framing')
    return replace(spec, asSeen=way == 'screen',
                   extra={**spec.extra, 'fit': way == 'fit', 'fitShown': way == 'fit'})


def wallBounds():
    """Bounds of every wall of the loaded mesh, None without one."""
    try:
        from su2flow_ui.app import app
        from su2flow_ui.coredb.boundary_db import BoundaryDB, BoundaryType
        if not app.meshModelLoaded():
            return None
        walls = {str(item.data) for item in BoundaryDB.getBoundarySelectorItems(
            types=[BoundaryType.WALL, BoundaryType.THERMO_COUPLED_WALL])}
        infos = getattr(app.meshModel(), '_actorInfos', None) or {}
        return union(info.dataSet.GetBounds() for key, info in infos.items()
                     if str(key) in walls and info.dataSet is not None)
    except Exception:       # noqa: BLE001 - no case open
        logger.debug('walls not read', exc_info=True)
        return None


def mostlyFarField(bounds) -> bool:
    body = wallBounds()
    return body is not None and 0. < FAR * diagonal(body) < diagonal(bounds)


def _others(renderer) -> list:
    """(fractions, is a colour bar) of the legends, texts and small pictures drawn over the model."""
    from vtkmodules.vtkRenderingAnnotation import vtkScalarBarActor
    from vtkmodules.vtkRenderingCore import vtkTextActor
    window = renderer.GetRenderWindow()
    width, height = window.GetSize()
    out = []
    for prop in _props(renderer):
        if not prop.GetVisibility():
            continue
        bar = isinstance(prop, vtkScalarBarActor) or prop.IsA('vtkScalarBarRepresentation')
        if prop.IsA('vtkScalarBarRepresentation'):
            x, y = prop.GetPosition()
            w, h = prop.GetPosition2()
        elif bar:
            (x, y), w, h = prop.GetPosition(), prop.GetWidth(), prop.GetHeight()
        elif isinstance(prop, vtkTextActor) and prop.GetInput():
            size, at = [0., 0.], prop.GetActualPositionCoordinate().GetComputedViewportValue(renderer)
            prop.GetSize(renderer, size)
            x, y, w, h = at[0]/width, at[1]/height, size[0]/width, size[1]/height
        else:
            continue
        side = (_ENDS if bar else _AIR) / width
        out.append(((x - side, y - _AIR/height, x + w + side, y + h + _AIR/height), bar))
    renderers = window.GetRenderers()
    renderers.InitTraversal()
    for other in (renderers.GetNextItem() for _ in range(renderers.GetNumberOfItems())):
        if other is not renderer and other.GetDraw() and any(p.GetVisibility() for p in _props(other)):
            x0, y0, x1, y1 = other.GetViewport()
            if (x1 - x0) * (y1 - y0) < .2:
                out.append(((x0, y0, x1, y1), False))
    return out


def splitView(renderer) -> bool:
    x0, y0, x1, y1 = renderer.GetViewport()
    return (x1 - x0) * (y1 - y0) < .99


def place(renderer, bounds) -> None:
    """Fit ``bounds`` into the part of the view that the colour bars leave free."""
    from su2flow_ui.view.results.graphics.viewport_framing import ViewportFraming
    width, height = renderer.GetSize()
    low, right = 0., 1.
    for (x0, y0, x1, y1), bar in _others(renderer):
        if bar and y1 < .4:
            low = max(low, y1)
        elif bar and x0 > .6:
            right = min(right, x0)
    whole, wide, free = Rect(0, 0, width, height), round(right*width), round((1. - low)*height)
    framing = ViewportFraming(1. / (1. + 2.*MARGIN))
    framing.fit(renderer, Rect(0, 0, wide, free), whole, bounds)
    part = _modelBox(renderer, bounds)
    if low and part:                        # a flat model lies close above its colour bar
        tall = min(free, math.ceil((part[3] - part[1])*height))
        framing.recentre(renderer, Rect(0, free - tall, wide, tall), whole)


def _modelBox(renderer, bounds):
    """The model with its margin as fractions of the view; None when it reaches behind the camera."""
    camera = renderer.GetActiveCamera()
    matrix = camera.GetCompositeProjectionTransformMatrix(renderer.GetTiledAspectRatio(), -1, 1)
    xs, ys = [], []
    for i in range(8):
        x, y, _z, w = matrix.MultiplyPoint((bounds[i & 1], bounds[2 + (i >> 1 & 1)], bounds[4 + (i >> 2)], 1.))
        if w <= 0:
            return None
        xs.append((x/w + 1.)/2.)
        ys.append((y/w + 1.)/2.)
    width, height = renderer.GetSize()
    air = MARGIN * max((max(xs) - min(xs)) * width, (max(ys) - min(ys)) * height)
    return min(xs) - air/width, min(ys) - air/height, max(xs) + air/width, max(ys) + air/height


def box(renderer, bounds):
    """[x0, y0, x1, y1] of the picture: the model with its margin and everything drawn beside it."""
    model = _modelBox(renderer, bounds)
    if model is None:
        return [0., 0., 1., 1.]
    parts = [model, *(part for part, _bar in _others(renderer))]
    return [max(0., min(p[0] for p in parts)), max(0., min(p[1] for p in parts)),
            min(1., max(p[2] for p in parts)), min(1., max(p[3] for p in parts))]


def crop(img, part, ratio=None):
    """The ``part`` of a captured picture, widened or heightened to ``ratio`` inside the picture where it can."""
    from su2flow_ui.base.render import image_post as ip
    x0, y0, x1, y1 = part[0]*img.width, (1. - part[3])*img.height, part[2]*img.width, (1. - part[1])*img.height
    if ratio:
        def widen(a, b, size, end):
            a = (a + b - size)/2.
            return (min(max(0., a), end - size) if size <= end else a), size
        w, h = x1 - x0, y1 - y0
        w, h = max(w, h*ratio), max(h, w/ratio)
        (x0, w), (y0, h) = widen(x0, x1, w, img.width), widen(y0, y1, h, img.height)
        x1, y1 = x0 + w, y0 + h
    x0, y0 = math.floor(x0), math.floor(y0)
    return ip.place_box(img, (x0, y0, x0 + max(1, round(x1 - x0)), y0 + max(1, round(y1 - y0))))
