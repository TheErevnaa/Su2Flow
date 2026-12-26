"""Texts and lines of a picture for its paper and its size.

A text or a line that cannot be read on the paper of the picture takes the ink that can. A picture with more pixels
than the view draws its texts larger by itself; the lines, the letters of the axes and the gap between the title and
the numbers of a legend are given the same factor here. Everything goes back after the capture.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

READABLE = 3.           # contrast below this cannot be read (WCAG, large text and lines)


def _luminance(colour) -> float:
    r, g, b = (c/12.92 if c <= .04045 else ((c + .055)/1.055)**2.4 for c in colour)
    return .2126*r + .7152*g + .0722*b


def contrast(a, b) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + .05)/(low + .05)


def _everyProp(window) -> list:
    """The visible props of every layer, with the parts inside assemblies and widgets."""
    from su2flow_ui.base.render.export_overlays import windowRenderers
    out = []

    def add(prop):
        if prop is None or not prop.GetVisibility():
            return
        out.append(prop)
        if prop.IsA('vtkPropAssembly'):
            parts = prop.GetParts()
            for i in range(parts.GetNumberOfItems()):
                add(parts.GetItemAsObject(i))
        elif prop.IsA('vtkScalarBarRepresentation'):
            add(prop.GetScalarBarActor())
    for renderer in windowRenderers(window):
        props = renderer.GetViewProps()
        for i in range(props.GetNumberOfItems()):
            add(props.GetItemAsObject(i))
    return out


def _captions(prop) -> list:
    return [getattr(prop, f'Get{k}AxisCaptionActor2D')() for k in 'XYZ'] if prop.IsA('vtkAxesActor') else []


def _texts(prop) -> list:
    if prop.IsA('vtkScalarBarActor'):
        return [prop.GetTitleTextProperty(), prop.GetLabelTextProperty(), prop.GetAnnotationTextProperty()]
    if prop.IsA('vtkAxesActor'):
        return [c.GetCaptionTextProperty() for c in _captions(prop)]
    if prop.IsA('vtkCubeAxesActor'):
        return [getter(i) for i in range(3) for getter in (prop.GetTitleTextProperty, prop.GetLabelTextProperty)]
    if prop.IsA('vtkTextActor') or prop.IsA('vtkBillboardTextActor3D') or prop.IsA('vtkTextActor3D') \
            or prop.IsA('vtkCornerAnnotation'):
        return [prop.GetTextProperty()]
    return []


def _overlayLines(prop) -> list:
    """Lines that belong to a scale, not to the model."""
    if prop.IsA('vtkCubeAxesActor'):
        return [getattr(prop, f'Get{k}Axes{part}Property')() for k in 'XYZ' for part in ('Lines', 'Gridlines')]
    if prop.IsA('vtkActor2D') and not prop.IsA('vtkScalarBarActor') and not prop.IsA('vtkTextActor'):
        return [prop.GetProperty()]
    return []


def _wideLines(prop) -> list:
    if prop.IsA('vtkAxesActor'):
        return [getattr(prop, f'Get{k}Axis{part}Property')() for k in 'XYZ' for part in ('Shaft', 'Tip')]
    return _overlayLines(prop) or ([prop.GetProperty()] if prop.IsA('vtkActor') else [])


def dressed(window, paper=None, scale: int = 1):
    """Prepare ``window`` for one capture on ``paper`` (r, g, b) at ``scale`` times its size. Returns the undo."""
    undo, seen = [], []

    def put(owner, name, value):
        old = getattr(owner, 'Get' + name)()
        undo.append(lambda: getattr(owner, 'Set' + name)(*(old if isinstance(old, tuple) else (old,))))
        getattr(owner, 'Set' + name)(*(value if isinstance(value, tuple) else (value,)))

    def once(things):
        fresh = [t for t in things if t is not None and not any(t is s for s in seen)]
        seen.extend(fresh)
        return fresh

    def restore():
        for fn in reversed(undo):
            try:
                fn()
            except Exception:
                logger.debug('export: a text was not put back', exc_info=True)

    try:
        props = _everyProp(window)
        if paper is not None:
            from su2flow_ui.view.results.graphics.legend_layout import textColourFor
            ink = textColourFor(paper)
            for prop in props:
                for look in once(_texts(prop) + _overlayLines(prop)):
                    if ink is not None and contrast(look.GetColor(), paper) < READABLE:
                        put(look, 'Color', tuple(ink))
                    if hasattr(look, 'SetShadow') and look.GetShadow():
                        put(look, 'Shadow', 0)      # a light shadow is a stain on clear paper
        if scale > 1:
            seen.clear()
            for prop in props:
                if prop.IsA('vtkScalarBarActor'):
                    put(prop, 'VerticalTitleSeparation', prop.GetVerticalTitleSeparation()*scale)
                    put(prop, 'TextPad', prop.GetTextPad()*scale)
                for caption in _captions(prop):
                    text = caption.GetTextActor()
                    size = text.GetScaledTextProperty().GetFontSize()
                    put(text, 'TextScaleMode', 0)
                    put(caption.GetCaptionTextProperty(), 'FontSize', size)
                for look in once(_wideLines(prop)):
                    put(look, 'LineWidth', look.GetLineWidth()*scale)
                    if look.IsA('vtkProperty'):
                        put(look, 'PointSize', look.GetPointSize()*scale)
    except Exception:       # noqa: BLE001 - a text colour never stops a picture
        logger.debug('export: texts and lines not prepared', exc_info=True)
    return restore


def paperOf(window):
    """The middle colour behind the model."""
    from su2flow_ui.base.render.export_overlays import windowRenderers
    for renderer in windowRenderers(window):
        if renderer.GetLayer() == 0:
            first, second = renderer.GetBackground(), renderer.GetBackground2()
            return tuple((a + b)/2. for a, b in zip(first, second)) if renderer.GetGradientBackground() else first
    return None
