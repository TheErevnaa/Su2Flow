#!/usr/bin/env python
# -*- coding: utf-8 -*-

from vtkmodules.util.misc import calldata_type
from vtkmodules.vtkCommonCore import vtkCommand, VTK_INT
from vtkmodules.vtkInteractionWidgets import vtkDistanceWidget, vtkDistanceRepresentation
from vtkmodules.vtkRenderingAnnotation import vtkAxisActor2D  # noqa: F401 - the type of the ruler's axis
from vtkmodules.vtkRenderingCore import vtkPointPicker, vtkRenderer

from widgets.rendering import click_owner
from widgets.rendering.surface_point import pointBeside, pointUnder


LABEL_SIZE = 18
_shown = []         # the rulers that are on


def rulerOn(renderer) -> bool:
    return any(ruler._renderer is renderer for ruler in _shown)


def clear(renderer) -> None:
    """Remove the ruler of this view, as its button does (Clear Measurements, Close Project)."""
    for ruler in [r for r in _shown if r._renderer is renderer]:
        ruler.off()
        if ruler.cleared is not None:
            ruler.cleared()


class RulerWidget:
    def __init__(self, interactor, renderer: vtkRenderer, host=None):
        self._widget = vtkDistanceWidget()
        self._renderer = renderer

        self._position1 = None
        self._position2 = None
        self._loose = False         # the first point lies beside a 3D model: its depth follows the second point
        self._host = host           # the widget that shows the hint
        self._hint = None
        self._observer = None
        self.cleared = None         # called after clear()

        self._widget.SetInteractor(interactor)
        self._widget.CreateDefaultRepresentation()
        self._widget.AddObserver(vtkCommand.PlacePointEvent, self._pointCreated)
        self._widget.AddObserver(vtkCommand.InteractionEvent, self._pointMoved)
        self._widget.AddObserver(vtkCommand.EndInteractionEvent, self._pointMoved)

        self._representation: vtkDistanceRepresentation = self._widget.GetRepresentation()
        # the text had the size of the line: one click left a huge "0" on the view (RG-196)
        axis = self._representation.GetAxis()
        axis.GetProperty().SetLineWidth(2)
        axis.UseFontSizeFromPropertyOn()
        text = axis.GetTitleTextProperty()
        text.SetFontSize(LABEL_SIZE)
        text.ItalicOff()
        text.BoldOn()
        text.ShadowOn()
        axis.TitleVisibilityOff()
        self._look()

    def _look(self, *_):
        """Line and text read on the background as it is now; the unit is that of Measure Distance."""
        from su2flow_ui.view.results.graphics import viewport_geometry
        from su2flow_ui.view.results.graphics.legend_layout import textColourFor
        one = viewport_geometry.measurementText('distance', ((0., 0., 0.), (1., 0., 0.))).split('  ')[0]
        self._representation.SetLabelFormat('%.6g ' + one.split(' ', 1)[1])
        ground = self._renderer.GetBackground()
        if self._renderer.GetGradientBackground():
            ground = [(a + b) / 2 for a, b in zip(ground, self._renderer.GetBackground2())]
        colour = textColourFor(ground) or (1.0, 1.0, 1.0)
        axis = self._representation.GetAxis()
        axis.GetProperty().SetColor(*colour)
        axis.GetTitleTextProperty().SetColor(*colour)

    def on(self):
        self._widget.On()
        click_owner.take(self)
        _shown.append(self)
        self._observer = self._renderer.AddObserver('StartEvent', self._look)
        if self._host is not None:
            from PySide6.QtCore import QCoreApplication
            from su2flow_ui.view.results.graphics.viewport_layers import CursorReadout
            self._hint = CursorReadout._makeLabel(self._host)
            self._hint.setObjectName('rulerHint')
            self._hint.setText(QCoreApplication.translate('RulerWidget', 'Click two points on the model'))
            self._hint.adjustSize()
            self._hint.move(max(0, (self._host.width() - self._hint.width()) // 2), 60)
            self._hint.show()

    def _hideHint(self):
        hint, self._hint = self._hint, None
        if hint is not None:
            hint.hide()
            hint.deleteLater()

    def off(self):
        click_owner.release(self)
        if self in _shown:
            _shown.remove(self)
        if self._observer is not None:
            self._renderer.RemoveObserver(self._observer)
            self._observer = None
        self._hideHint()
        self._widget.Off()

    @calldata_type(VTK_INT)
    def _pointCreated(self, obj, event, handleID):
        self._representation.GetAxis().SetTitleVisibility(handleID == 1)
        if handleID == 0:
            self._adjustPoint1()
        elif handleID == 1:
            self._adjustPoint2()
            self._hideHint()

    def _pointMoved(self, obj, event):
        self._representation.GetAxis().TitleVisibilityOn()
        if self._position1 != self._representation.GetPoint1WorldPosition():  # point1 handle has moved
            self._adjustPoint1()

        if self._position2 != self._representation.GetPoint2WorldPosition():  # point2 handle has moved
            self._adjustPoint2()

    def _adjustPoint1(self):
        p = [0, 0, 0]  # position buffer
        self._pixel(self._representation.GetPoint1WorldPosition, p)

        pos = self._pickActorPoint(p[0], p[1])
        self._loose = pos is None and self._position2 is None
        if pos is None:
            pos = pointBeside(p[0], p[1], self._renderer, self._position2)
        if pos is not None:  # snap to actor
            self._representation.SetPoint1WorldPosition(pos)
            self._representation.BuildRepresentation()      # the length follows the moved end
            self._position1 = pos
        else:
            self._representation.GetPoint1WorldPosition(p)
            self._position1 = p

    def _adjustPoint2(self):
        p = [0, 0, 0]  # position buffer
        self._pixel(self._representation.GetPoint2WorldPosition, p)

        pos = self._pickActorPoint(p[0], p[1])
        if pos is None:
            pos = pointBeside(p[0], p[1], self._renderer, self._position1)
        elif self._loose:
            self._pixel(self._representation.GetPoint1WorldPosition, p)
            first = pointBeside(p[0], p[1], self._renderer, pos)
            if first is not None:
                self._representation.SetPoint1WorldPosition(first)
                self._position1 = first
        self._loose = False
        if pos is not None:  # snap to actor
            self._representation.SetPoint2WorldPosition(pos)
            self._representation.BuildRepresentation()      # the length follows the moved end
            self._position2 = pos
        else:
            self._representation.GetPoint2WorldPosition(p)
            self._position2 = p

    def _pixel(self, end, p):
        """The place of an end on the screen. VTK cuts it to a whole pixel, up to one too low."""
        end(p)
        self._renderer.SetWorldPoint(*p, 1.0)
        self._renderer.WorldToDisplay()
        p[:] = self._renderer.GetDisplayPoint()

    def _pickActorPoint(self, dpx, dpy):
        return pointUnder(dpx, dpy, self._renderer)      # None: beside the model
