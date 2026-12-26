#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Split views: the parts share what the panels leave free, and each part has its own fit, legends and axes.

`SceneManager` makes the parts. Here they get their place between the panels, a fitted camera, the legends of the
graphics they show and the origin axes. While a view is split, the first part is "the view" for everything that asks
`viewport_framing.clearRects`: legends, texts and the scale bar then lie inside it.
"""
from __future__ import annotations

import json
import logging
import weakref

from su2flow_ui.base.render import camera_lens
from su2flow_ui.view.results.graphics import viewport_framing
from su2flow_ui.view.shell.interfaces import Rect

logger = logging.getLogger(__name__)
WHOLE = (0., 0., 1., 1.)
_views = weakref.WeakSet()


def extras(view) -> list:
    scene = getattr(view, '_sceneManager', None)
    return list(getattr(scene, '_extraRenderers', ()) or ())


def _canvasPart(canvas, renderer) -> tuple:
    """(width, height) in Qt pixels of the part ``renderer`` draws."""
    x0, y0, x1, y1 = renderer.GetViewport()
    return max(1, round((x1 - x0) * canvas.width())), max(1, round((y1 - y0) * canvas.height()))


def partSize():
    """The size of the first part of the split view on the screen; None when no view shown is split."""
    import shiboken6
    for view in list(_views):
        if shiboken6.isValid(view) and extras(view) and view._view.isVisible():
            return _canvasPart(view._view, view._view.renderer())
    return None


viewport_framing.setPartProvider(partSize)


def locate(view, x, y) -> tuple:
    """(x, y) in 0..1 of the part under the point (x, y) of the canvas (0..1, y up)."""
    for renderer in [view._view.renderer(), *extras(view)]:
        x0, y0, x1, y1 = renderer.GetViewport()
        if x0 <= x < x1 and y0 <= y < y1:
            return (x - x0) / (x1 - x0), (y - y0) / (y1 - y0)
    return x, y


def _flags(view) -> dict:
    try:
        found = json.loads(view._graphic.renderOptions.get('viewports.matrix', '{}'))
        return found if isinstance(found, dict) else {}
    except (ValueError, AttributeError):
        return {}


def partsOf(view, graphic) -> tuple:
    """The parts of a split view that show ``graphic``; () for one undivided view."""
    more = extras(view) if graphic is not None else []
    if not more:
        return ()
    flags = _flags(view)
    return tuple(i for i in range(len(more) + 1) if _graphicIn(view, graphic, i, flags))


def _graphicIn(view, graphic, index, flags) -> bool:
    """Any surface of ``graphic`` is ticked for the part ``index``."""
    if graphic is None:
        return True
    found = [flags.get(str(c.displayItem.scaffoldUuid)) for c in view._controls.values()
             if c.graphicUuid == graphic.uuid]
    return not found or any(row is None or index >= len(row) or row[index] for row in found)


class Parts:
    """The parts of one Results view."""

    def __init__(self, view):
        self._view = weakref.ref(view)
        self._area = WHOLE
        self._strips, self._axes, self._shared, self._hidden, self._kept = [], [], {}, [], None
        self._whole = False
        canvas = view._view
        self._fit, self._refit = canvas.fitCamera, canvas.refitUntouched
        canvas.fitCamera, canvas.refitUntouched = self.fitCamera, self.refitUntouched
        canvas._partAxes = self.axesChanged
        renderer = canvas.renderer()
        renderer.AddObserver('StartEvent', self._before, 1.)
        renderer.AddObserver('EndEvent', self._after)

    # ---- where the parts are
    def area(self) -> tuple:
        if self._whole:
            return WHOLE
        rects = viewport_framing.wholeRects()
        if rects is None:
            return WHOLE
        clear, view = rects
        found = ((clear.x - view.x) / view.w, 1. - (clear.bottom - view.y) / view.h,
                 (clear.right - view.x) / view.w, 1. - (clear.y - view.y) / view.h)
        found = tuple(min(1., max(0., v)) for v in found)
        return found if found[2] - found[0] > .05 and found[3] - found[1] > .05 else WHOLE

    def arrange(self) -> None:
        """After the scene made its parts, and whenever a panel moved."""
        view = self._view()
        scene, split = view._sceneManager, bool(extras(view))
        self._area = self.area() if split else WHOLE
        scene.setArea(self._area)
        self._setStrips(view, split)
        for renderer in extras(view):
            if not getattr(renderer, '_suSeen', False):
                renderer._suSeen = True
                renderer._suToFit = renderer._suNewCamera
                own = weakref.ref(renderer)
                renderer.AddObserver('StartEvent', lambda *_, own=own: own() is not None and camera_lens.beforeFrame(own()))
        if split:
            for renderer in [view._view.renderer(), *extras(view)]:
                renderer.GetActiveCamera().SetWindowCenter(0., 0.)
        else:
            self._shared.clear()
            rects = viewport_framing.clearRects()
            if rects is not None:
                viewport_framing.framing().recentre(view._view.renderer(), *rects)
            else:
                view._view.renderer().GetActiveCamera().SetWindowCenter(0., 0.)
        view._view._placeOriginAxes()
        self.axesChanged()

    def moved(self) -> None:
        """A panel opened, moved or closed: parts nobody has turned, moved or zoomed are fitted to their new size."""
        view = self._view()
        if view is None or not extras(view) or self.area() == self._area:
            return
        untouched = [r for r in self._cameras(view) if self._untouched(r)]
        self.arrange()
        self._fitParts(view, untouched)
        view._view.refresh()

    def whole(self, on: bool) -> None:
        """While a picture is written the parts share the whole of it."""
        view = self._view()
        if view is None or not extras(view) or on == self._whole:
            return
        from vtkmodules.vtkRenderingCore import vtkCamera
        first, others = view._view.renderer(), [r for r in self._cameras(view)[1:]]
        self._whole = on
        if on:
            self._kept = []
            for renderer in others:
                saved = vtkCamera()
                saved.DeepCopy(renderer.GetActiveCamera())
                self._kept.append((renderer, saved, getattr(renderer.GetActiveCamera(), '_ffLens', None)))
        self.arrange()
        if on:
            self._fitParts(view, others)
        else:
            for renderer, saved, lens in self._kept or ():
                renderer.GetActiveCamera().DeepCopy(saved)
                renderer.GetActiveCamera()._ffLens = lens
            self._kept = None
        first.GetActiveCamera().SetWindowCenter(0., 0.)

    def _setStrips(self, view, split) -> None:
        """What lies under the panels is painted too: a plain background, no part of a picture."""
        from vtkmodules.vtkRenderingCore import vtkRenderer
        window = view._view.renderer().GetRenderWindow()
        for strip in self._strips:
            window.RemoveRenderer(strip)
        self._strips = []
        if not split or self._area == WHOLE:
            return
        left, bottom, right, top = self._area
        for box in ((0., 0., left, 1.), (right, 0., 1., 1.), (left, 0., right, bottom), (left, top, right, 1.)):
            if box[2] - box[0] > 1e-6 and box[3] - box[1] > 1e-6:
                strip = vtkRenderer()
                strip.SetViewport(*box)
                strip.InteractiveOff()
                window.AddRenderer(strip)
                self._strips.append(strip)

    # ---- cameras
    @staticmethod
    def _cameras(view) -> list:
        """One renderer for each camera, the first part first."""
        out, seen = [], []
        for renderer in [view._view.renderer(), *extras(view)]:
            camera = renderer.GetActiveCamera()
            if camera not in seen:
                seen.append(camera)
                out.append(renderer)
        return out

    @staticmethod
    def _untouched(renderer) -> bool:
        fitted = getattr(renderer, '_suFitted', None)
        return fitted is not None and camera_lens.samePlace(fitted, camera_lens.place(renderer.GetActiveCamera()))

    @staticmethod
    def _bounds(view, renderer):
        """Everything the parts with this camera draw."""
        found = None
        for other in [view._view.renderer(), *extras(view)]:
            if other.GetActiveCamera() is renderer.GetActiveCamera():
                box = other.ComputeVisiblePropBounds()
                if box[0] <= box[1]:
                    found = box if found is None else tuple(
                        (min if i % 2 == 0 else max)(a, b) for i, (a, b) in enumerate(zip(found, box)))
        return found and tuple(found)

    def _fitParts(self, view, renderers, bounds=None) -> None:
        first = view._view.renderer()
        for renderer in renderers:
            box = bounds or self._bounds(view, renderer)
            renderer._suToFit = box is None and renderer is not first
            if box is None:
                continue
            if renderer is first:
                self._fit(box)          # with the box axes and room for the legend
            else:
                width, height = _canvasPart(view._view, renderer)
                roof = self._roof(view)
                viewport_framing.framing().fit(renderer, Rect(0, 0, width, round(height*roof)), Rect(0, 0, width, height),
                                               box)
            renderer._suFitted = camera_lens.place(renderer.GetActiveCamera())

    @staticmethod
    def _roof(view) -> float:
        """The share of the height above a lying legend at the bottom: the first part was fitted above it."""
        slots = view.__dict__.get('_legendSlots') or ()
        top = max((y + h for _x, y, _w, h in slots if y < .3), default=0.)
        return 1. - top if top < .5 else 1.

    def fitCamera(self, *args, **kwargs):
        view = self._view()
        if view is None or not extras(view):
            return self._fit(*args, **kwargs)
        bounds = args[0] if args and isinstance(args[0], tuple) else kwargs.get('bounds')
        chosen, every = self._underPointer(view), self._cameras(view)
        self._fitParts(view, [r for r in every if chosen is None or r.GetActiveCamera() is chosen.GetActiveCamera()],
                       bounds)
        view._view.refresh()

    def refitUntouched(self, *args, **kwargs):
        view = self._view()
        return False if view is None or extras(view) else self._refit(*args, **kwargs)     # moved() does it by part

    @staticmethod
    def _underPointer(view):
        """The part the pointer is on, or was on when it opened the menu of the view; None beside the view."""
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QApplication, QMenu
        canvas, at = view._view, QApplication.widgetAt(QCursor.pos())
        if at is None or not (at is canvas or canvas.isAncestorOf(at)
                              or isinstance(at, QMenu) and at.property('su2OfView')):
            return None
        poked = canvas.interactor().FindPokedRenderer(*canvas.interactor().GetEventPosition())
        return poked if any(poked is r for r in [canvas.renderer(), *extras(view)]) else None

    # ---- what each part draws beside the model
    def _before(self, *_):
        view = self._view()
        if view is None:
            return
        others = extras(view)
        if not others:
            return
        try:
            self._sync(view, others)
        except Exception:       # noqa: BLE001 - the model is drawn without them
            logger.debug('parts of the view not completed', exc_info=True)

    def _sync(self, view, others) -> None:
        from su2flow_ui.view.results.graphics import legends_on_view
        first, flags = view._view.renderer(), _flags(view)
        lights = [first.GetLights().GetItemAsObject(i) for i in range(first.GetLights().GetNumberOfItems())]
        for renderer in [*others, *self._strips]:
            renderer.SetBackground(first.GetBackground())
            renderer.SetBackground2(first.GetBackground2())
            renderer.SetGradientBackground(first.GetGradientBackground())
        legends = [e for e in legends_on_view.entries(view)[0] if e.visible()]
        for index, renderer in enumerate(others, 1):
            have = renderer.GetLights()
            if [have.GetItemAsObject(i) for i in range(have.GetNumberOfItems())] != lights:
                renderer.RemoveAllLights()
                renderer.AutomaticLightCreationOff()
                for light in lights:
                    renderer.AddLight(light)
            wanted = [e.actor() for e in legends if _graphicIn(view, e.graphic, index, flags)]
            for actor in self._shared.get(renderer, ()):
                if actor not in wanted:
                    renderer.RemoveViewProp(actor)
            for actor in wanted:
                if not renderer.HasViewProp(actor):
                    renderer.AddViewProp(actor)
            self._shared[renderer] = wanted
            if getattr(renderer, '_suToFit', False) and self._bounds(view, renderer) is not None:
                self._fitParts(view, [renderer])
            renderer.ResetCameraClippingRange()
        for entry in legends:               # the first part shows no legend of a graphic it does not show
            if not _graphicIn(view, entry.graphic, 0, flags):
                prop = entry.bar.GetScalarBarRepresentation() if entry.primary else entry.bar
                prop.SetVisibility(0)
                self._hidden.append(prop)

    def _after(self, *_):
        while self._hidden:
            self._hidden.pop().SetVisibility(1)

    def axesChanged(self) -> None:
        """The origin axes of the other parts, on and off with those of the first."""
        view = self._view()
        for widget in self._axes:
            widget.EnabledOff()
            widget.SetInteractor(None)
        self._axes = []
        first = getattr(view._view, '_originAxes', None) if view is not None else None
        if first is None or not first.GetEnabled():
            return
        from vtkmodules.vtkInteractionWidgets import vtkOrientationMarkerWidget
        from vtkmodules.vtkRenderingAnnotation import vtkAxesActor
        from su2flow_ui.view.results.graphics import view_corners
        for renderer in extras(view):
            widget = vtkOrientationMarkerWidget()
            widget.SetOrientationMarker(vtkAxesActor())
            widget.SetInteractor(view._view.interactor())
            widget.SetDefaultRenderer(renderer)
            widget.SetCurrentRenderer(renderer)
            width, height = _canvasPart(view._view, renderer)
            widget.SetViewport(*view_corners.axesViewport(width, height))
            widget.EnabledOn()
            widget.InteractiveOff()
            self._axes.append(widget)


def of(view):
    return view.__dict__.get('_splitParts')


def install(view) -> None:
    parts = view.__dict__['_splitParts'] = Parts(view)
    _views.add(view)

    def whole(on):
        parts.whole(on)
    from su2flow_ui.view.results.graphics import view_corners
    viewport_framing.addClearListener(parts.moved, first=True)
    view_corners.wholeListeners.append(whole)

    def gone(*_):
        viewport_framing.removeClearListener(parts.moved)
        if whole in view_corners.wholeListeners:
            view_corners.wholeListeners.remove(whole)
    view.destroyed.connect(gone)


def arrange(view, fit=False) -> None:
    """The scene has made its parts; ``fit``: the user chose another layout."""
    parts = of(view)
    if parts is None:
        return
    untouched = parts._untouched(view._view.renderer())
    parts.arrange()
    legends = getattr(view, '_restackScalarBars', None)
    if callable(legends):
        legends()
    if fit and extras(view):
        parts._fitParts(view, parts._cameras(view))
    elif fit and untouched:
        view._view.fitCamera()
