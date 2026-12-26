"""Places of notes, dimension lines and the logo in the part of the view that no panel covers.

A stored item with ``free`` counts its place in that part; older items count in the whole view and stay there.
"""
import math
import weakref

_followed = weakref.WeakKeyDictionary()     # actor -> {name of its coordinate: how to place it again}
_logos = weakref.WeakKeyDictionary()        # scene -> (chosen corner of its logo, corner of the stamp or None)
LOGO = (0.16, 0.10)


def _area():
    from su2flow_ui.view.results.graphics import view_corners
    return view_corners.freeArea()          # the whole view while a picture is written


def whole(point, area=None):
    """A place given as parts of the free area, as parts of the whole view."""
    left, bottom, right, top = area or _area()
    return left + point[0] * (right - left), bottom + point[1] * (top - bottom)


def free(point, area=None):
    """A click (parts of the whole view) as parts of the free area."""
    left, bottom, right, top = area or _area()
    return [round(min(1.0, max(0.0, (point[0] - left) / (right - left))), 4),
            round(min(1.0, max(0.0, (point[1] - bottom) / (top - bottom))), 4)]


def _fraction(coordinate, value):
    coordinate.SetCoordinateSystemToNormalizedViewport()
    coordinate.SetValue(*whole(value))


def _pixels(coordinate, value):
    """Pixels from the lower left corner of the free area."""
    from vtkmodules.vtkRenderingCore import vtkCoordinate
    origin = vtkCoordinate()
    origin.SetCoordinateSystemToNormalizedViewport()
    origin.SetValue(*whole((0.0, 0.0)))
    coordinate.SetCoordinateSystemToDisplay()
    coordinate.SetReferenceCoordinate(origin)
    coordinate.SetValue(*value)


def _follow(actor, end, put, value):
    _followed.setdefault(actor, {})[end] = (put, value)
    put(getattr(actor, end)(), value)


def replace():
    """A panel opened, closed or moved."""
    for actor, ends in list(_followed.items()):
        for end, (put, value) in ends.items():
            put(getattr(actor, end)(), value)
    for scene, where in list(_logos.items()):
        _put_logo(scene, *where)


def _install():
    from su2flow_ui.view.results.graphics import view_corners, viewport_framing
    if replace not in view_corners.followers:
        view_corners.followers.append(replace)
        viewport_framing.addClearListener(replace)


def place(actor, item, x=20, y=40):
    """The place of a stored text item that has ``free``."""
    _install()
    if 'at' in item:
        place_end(actor, item['at'])
    else:
        _follow(actor, 'GetPositionCoordinate', _pixels, (float(item.get('x', x)), float(item.get('y', y))))


def place_end(actor, point, end='GetPositionCoordinate'):
    _install()
    _follow(actor, end, _fraction, (float(point[0]), float(point[1])))


def length_text(points, unit=None):
    if unit is None:
        try:
            from .plot_volume import length_unit
            unit = length_unit()
        except Exception:       # noqa: BLE001 - no case open: SU2 meshes are in metres
            unit = 'm'
    return f'{math.dist(points[0], points[1]):.4g} {unit}'


def model_point(renderer, part):
    """The model point under a click given as parts of the view; None beside the model."""
    from vtkmodules.vtkRenderingCore import vtkCellPicker
    width, height = renderer.GetRenderWindow().GetSize()
    picker = vtkCellPicker()
    picker.SetTolerance(0.005)
    if not picker.Pick(part[0] * width, part[1] * height, 0.0, renderer):
        return None
    return [float(v) for v in picker.GetPickPosition()]


def logo_corner(chosen, boxes, taken=(), area=None, lift=0.0, axes=0.0):
    """(corner, (x, y, w, h)): the chosen corner, or the next one no legend or stamp is in.

    At the right the logo stands ``lift`` higher, above the coordinates of the pointer; at the left it
    stands above the ``axes``. Both are parts of the free area."""
    area = area or _area()
    order = ['bottom-right', 'top-right', 'top-left', 'bottom-left']
    start = order.index(chosen) if chosen in order else 0
    size = (LOGO[0] * (area[2] - area[0]), LOGO[1] * (area[3] - area[1]))

    def box(corner):
        x = 0.02 if corner.endswith('left') else 0.98 - LOGO[0]
        y = 0.02 if corner.startswith('bottom') else 0.98 - LOGO[1]
        x, y = whole((x, y), area)
        if corner == 'bottom-right':
            y += lift * (area[3] - area[1])
        elif corner == 'bottom-left':
            y = max(y, area[1] + axes * (area[3] - area[1]))
        return x, y, size[0], size[1]

    def is_free(corner):
        x, y, w, h = box(corner)
        return corner not in taken and not any(x < r and x + w > l and y < t and y + h > b for l, b, r, t in boxes)
    found = next((c for c in order[start:] + order[:start] if is_free(c)), order[start])
    return found, box(found)


def _seen(name):
    """The visible widgets of this name."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    return [w for w in (app.allWidgets() if app is not None else ()) if w.objectName() == name and w.isVisible()]


def _listed():
    """The corner the Display list stands in: open or closed at the top right (display_list.applyRegions)."""
    from su2flow_ui.view.results.graphics import view_corners
    return ('top-right',) if not view_corners._whole[0] and _seen('results.disp') else ()   # it is in no picture


def _pointer_height():
    """The height that the coordinates of the pointer take at the bottom right, as part of the free area."""
    from su2flow_ui.view.results.graphics import view_corners, viewport_framing
    rects = None if view_corners._whole[0] else viewport_framing.clearRects()
    boxes = _seen('results.cursorReadout') if rects else []
    return max((w.height() + 12 for w in boxes), default=0) / rects[0].h if boxes else 0.0


def stamp_corner(chosen):
    """The chosen corner of the stamp, or the next one the Display list does not cover."""
    order = ['bottom-right', 'top-right', 'top-left', 'bottom-left']
    taken = _listed()
    return next(c for c in order[order.index(chosen):] + order if c not in taken) if chosen in order else chosen


def place_logo(scene, chosen, stamp=None):
    """The logo of a scene in its corner; it follows when a panel or the window changes."""
    _install()
    _logos[scene] = (chosen, stamp_corner(stamp) if stamp else None)
    _put_logo(scene, *_logos[scene])


def _put_logo(scene, chosen, stamp):
    widget = getattr(scene, '_logoWidget', None)
    if widget is None:
        return
    from su2flow_ui.view.results.graphics import legend_layout, view_corners
    _corner, (x, y, w, h) = logo_corner(chosen, view_corners.legendBoxes(),
                                (stamp,) + _listed(),
                                lift=_pointer_height(), axes=legend_layout.TRIAD)
    representation = widget.GetRepresentation()
    representation.SetPosition(x, y)
    representation.SetPosition2(w, h)
