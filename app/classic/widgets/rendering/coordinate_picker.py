#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Click-to-pick a 3D world coordinate from the shared render view.

Reuses the existing ``MouseHandler`` / ``pointUnder`` pattern already used by
``RotationCenterWidget`` and ``RulerWidget``: arming installs a temporary mouse
handler on the rendering widget; the next left-click that lands on a rendered
actor reports the picked world position and auto-disarms. Dragging (rotate) is
left untouched because a pick only fires when press and release share a pixel.
"""

from PySide6.QtCore import QObject, Signal

from widgets.rendering import click_owner
from widgets.rendering.rendering_widget import MouseHandler
from widgets.rendering.surface_point import pointUnder


class _ClickPickHandler(MouseHandler):
    picked = Signal(tuple)

    def __init__(self, view):
        super().__init__(view.interactor().GetInteractorStyle())
        self._renderer = view.renderer()

    def _leftButtonClicked(self, x, y):
        point = pointUnder(x, y, self._renderer)
        if point is not None:
            self.picked.emit(point)
        else:
            _hint(self.tr('No model under the pointer'))        # stays armed
        return False


def _hint(text):
    from su2flow_ui.services.results.active_pick_service import ActivePickService
    ActivePickService().setHint(text)


def _presentView(given):
    """The 3D view shown now: the one the picker was made with may have been replaced."""
    if given is None:
        return None
    from su2flow_ui.services.results.active_pick_service import ActivePickService
    return ActivePickService().view() or given


def _pauseTool(view):
    """Gives the view its own mouse style for the pick. The style of an active click tool, else None."""
    own = getattr(view, '_style', None)
    if own is None:
        return None
    interactor = view.interactor()
    style = interactor.GetInteractorStyle()
    if style is own:
        return None
    interactor.SetInteractorStyle(own)
    return style


class CoordinatePicker(QObject):
    """Pick a single world coordinate by clicking the model in the 3D view.

    ``view`` is the ``RenderingWidget`` (e.g. ``app.renderingView.view()``) or
    ``None`` when no view is available, in which case the picker is inert and
    ``available`` reports ``False``.
    """

    pointPicked = Signal(float, float, float)
    armedChanged = Signal(bool)

    def __init__(self, view, parent=None):
        super().__init__(parent)
        self._view = view
        self._handler = None
        self._paused = None

    @property
    def available(self) -> bool:
        return self._view is not None

    def isArmed(self) -> bool:
        return self._handler is not None

    def arm(self) -> bool:
        if self._view is None:
            return False
        if self._handler is None:
            self._view = _presentView(self._view)
            self._paused = _pauseTool(self._view)
            click_owner.take(self)          # plane handles and select-by-click stand back
            self._handler = _ClickPickHandler(self._view)
            self._handler.picked.connect(self._onPicked)
            self._view.setMouseHandler(self._handler)
            self.armedChanged.emit(True)
        return True

    def disarm(self):
        if self._handler is None:
            return
        self._view.resetMouseHandler()
        self._handler = None
        click_owner.release(self)
        paused, self._paused = self._paused, None
        # put the tool back, unless it was switched off or another one started meanwhile
        if paused is not None and not getattr(paused, 'dropped', False) \
                and self._view.interactor().GetInteractorStyle() is self._view._style:
            self._view.interactor().SetInteractorStyle(paused)
        self.armedChanged.emit(False)

    def _onPicked(self, pos):
        self.disarm()
        self.pointPicked.emit(pos[0], pos[1], pos[2])
