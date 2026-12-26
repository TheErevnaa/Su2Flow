"""The preview of Results > Images is a small export: the same function, the same settings, fewer pixels.

A file, a chart or the graphic that is alone in the view is exported directly; the view does not show it happen. A
graphic that is not in the view is drawn beside it from its own data, as its small picture is. The drawing waits for a
pause in the changes. Until it is ready the preview keeps its last picture. ``None`` from ``image`` means that this
item has no such picture (its data are not loaded): the preview then shows the small picture as before.
"""
from __future__ import annotations

import dataclasses
import logging
import shutil
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QImage
import shiboken6

logger = logging.getLogger(__name__)

PAUSE_MS = 400          # after the last change
WIDTH = 900             # pixels of the drawn picture at most
WAITING = 'Preview is being drawn.'
_beside: list = []      # fn(view, item) -> (actors, colour bar) or None, for items of other modules


def registerBeside(fn) -> None:
    if fn not in _beside:
        _beside.append(fn)


def smallSpec(settings, path, view, content):
    """The export the form asks for, as one small PNG."""
    from su2flow_ui.view.results.workspace.images_page import buildSpec
    spec = buildSpec(settings, str(path), view, content)
    from su2flow_ui.base.render.image_export import targetSize
    wide, high = targetSize(spec)
    less = min(1., WIDTH / wide)
    extra = dict(spec.extra, mult=1, rulerLengthPx=max(1, round(spec.extra['rulerLengthPx']*less)))
    extra['cropMargin'] = round(spec.extra['cropMargin']*less)
    if settings.crop == 'custom':       # the dashed box shows the part
        extra['fit'] = False
    return dataclasses.replace(
        spec, fmt='png', vector=False, widthPx=max(1, round(wide*less)), heightPx=max(1, round(high*less)),
        sizeByPrint=False, dpi=100, multiPagePdf=False, zip=False, afterExport='none', extra=extra,
        crop='none' if settings.crop == 'custom' else spec.crop)


class RealPreview(QObject):
    def __init__(self, page):
        super().__init__(page)
        self._page, self._provider, self.canvas = page, page._provider, page.preview.canvas
        self.follower = None
        self._made = {}             # item id -> (what it was drawn from, picture or None)
        self._took = 0.
        self.drawn = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._run)

    # ---- what the canvas asks for
    def image(self):
        """The last picture of the shown item, or None."""
        item = self.canvas._item
        found = self._made.get(item.id) if item is not None else None
        return found[1] if found else None

    def waiting(self) -> bool:
        return self._timer.isActive()

    def poke(self) -> None:
        if self.canvas.isVisible():
            self._timer.start(max(PAUSE_MS, round(2000*self._took)))

    # ---- drawing
    def _state(self, item):
        from su2flow_ui.view.results.workspace import thumb_follow
        from su2flow_ui.view.results.workspace.images_page import KIND_FILE, _graphicState
        s = self.canvas._settings
        out = [repr(s), tuple(self.canvas._view), item.name]
        if item.kind == KIND_FILE:
            try:
                return (*out, Path(item.path).stat().st_mtime_ns)
            except OSError:
                return (*out, None)
        view = self._provider._currentView()
        if view is not None:
            source, camera = view._view.renderer(), view._view.renderer().GetActiveCamera()
            out += [camera.GetPosition(), camera.GetFocalPoint(), camera.GetViewUp(), camera.GetParallelScale(),
                    camera.GetParallelProjection(), camera.GetWindowCenter(), source.GetBackground(),
                    source.GetBackground2(), source.GetSize(), str(self._provider.currentTime()),
                    tuple(str(g.uuid) for g in thumb_follow.shownGraphics(view))]
        return (*out, _graphicState(item))

    def _run(self) -> None:
        if not shiboken6.isValid(self.canvas) or not self.canvas.isVisible():
            return
        if self.follower is not None and self.follower._busy():
            self._timer.start(PAUSE_MS)
            return
        item = self.canvas._item
        if item is None:
            return
        try:
            state = self._state(item)
            if item.id in self._made and self._made[item.id][0] == state:
                self._page.preview._refreshNote()
                return
            began = time.perf_counter()
            image = self.draw(item)
            self._took = time.perf_counter() - began
        except Exception:       # noqa: BLE001 - then the small picture is shown
            logger.debug('images: no real preview of %s', item.name, exc_info=True)
            image, state = None, self._state(item)
        self._made[item.id] = (state, image)
        while len(self._made) > 24:
            self._made.pop(next(iter(self._made)))
        self.drawn += 1
        self.canvas.update()
        self._page.preview._refreshNote()

    def draw(self, item):
        """The small export of ``item`` as a picture; None when it cannot be made here."""
        from su2flow_ui.view.results.workspace.images_page import KIND_CHART, KIND_FILE
        if item.kind in (KIND_FILE, KIND_CHART):
            source = self._provider.source(item)
            return self._export(item, source) if source is not None else None
        view = self._provider._currentView()
        if view is None:
            return None
        if self._alone(view, item):
            return self._fromView(view, item)
        return self._fromBeside(view, item)

    def _export(self, item, source):
        from su2flow_ui.base.render import image_export
        from su2flow_ui.view.results.workspace.images_page import contentFractionFor
        folder = Path(tempfile.mkdtemp(prefix='ffpreview_'))
        try:
            spec = smallSpec(self.canvas._settings, folder / 'a.png', self.canvas._view, contentFractionFor(item))
            spec = dataclasses.replace(spec, title=spec.title.replace('{name}', item.name))
            image = QImage(image_export.export(spec, source).paths[0])
            return None if image.isNull() else image
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def _alone(self, view, item) -> bool:
        """The view shows this graphic and nothing else."""
        from su2flow_ui.services.results.viewport_service import ResultsViewportService
        from su2flow_ui.view.results.workspace import thumb_follow
        uid = getattr(item.ref, 'owner_uid', None)
        shown = [g.uuid for g in thumb_follow.shownGraphics(view)]
        surfaces = any(a.GetVisibility() for key in ResultsViewportService().layers.keys() if key.startswith('surface:')
                       for a in ResultsViewportService().layers.actors(key))
        return item.id.startswith('gfx:') and shown == [uid] and not surfaces and view.isVisible()

    def _fromView(self, view, item):
        from su2flow_ui.base.render import export_ink
        window = view._view.renderer().GetRenderWindow()
        swap = window.GetSwapBuffers()
        if self.follower is not None:
            self.follower._reading = True
        window.SwapBuffersOff()             # the screen keeps its picture
        try:
            image = self._export(item, self._provider.source(item))
            window.Render()                 # what the view holds is its own picture again
            for prop in export_ink._everyProp(window):
                if prop.IsA('vtkScalarBarActor'):
                    prop.Modified()         # its texts were laid out for the larger picture
            return image
        finally:
            window.SetSwapBuffers(swap)
            if self.follower is not None:
                self.follower._reading = False

    def _fromBeside(self, view, item):
        from vtkmodules.vtkRenderingCore import vtkLightKit, vtkRenderer, vtkRenderWindow
        from su2flow_ui.view.results.graphics import picture_fit
        from su2flow_ui.view.results.workspace.images_page import ViewSource
        parts = next((p for p in (fn(view, item) for fn in (_graphicParts, *_beside)) if p), None)
        if not parts:
            return None
        props, bar = parts
        source, renderer, window = view._view.renderer(), vtkRenderer(), vtkRenderWindow()
        window.SetOffScreenRendering(1)
        window.SetSize(*source.GetRenderWindow().GetSize())
        renderer.SetBackground(*source.GetBackground())
        renderer.SetBackground2(*source.GetBackground2())
        renderer.SetGradientBackground(source.GetGradientBackground())
        kit = vtkLightKit()
        kit.AddLightsToRenderer(renderer)
        for prop in props:
            renderer.AddActor(prop)
        if bar is not None:
            renderer.AddActor2D(bar)
        renderer.GetActiveCamera().DeepCopy(source.GetActiveCamera())
        renderer.ResetCameraClippingRange()
        window.AddRenderer(renderer)
        bounds = picture_fit.modelBounds(renderer)
        far = bounds is None or picture_fit.mostlyFarField(bounds)
        try:
            return self._export(item, ViewSource(window, None, lambda: None if far else bounds))
        finally:
            window.RemoveRenderer(renderer)
            window.Finalize()


def _graphicParts(view, item):
    """The surfaces and the legend of a plain graphic that is not in the view."""
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from su2flow_ui.view.results.workspace import thumb_follow
    graphic = GraphicsDB().getVisualReports().get(getattr(item.ref, 'owner_uid', None))
    if graphic is None or not item.id.startswith('gfx:'):
        return None
    with thumb_follow._eyeOn(graphic):
        if not thumb_follow.plain(graphic):
            return None
        thumb_follow._range(graphic)
        lut, bar = thumb_follow._legend(view, graphic)
        if bar is not None:             # where the legend of a graphic lies in the view
            from su2flow_ui.view.results.graphics.graphic_view import _legendFonts
            bar.UnconstrainedFontSizeOn()
            _legendFonts(bar)
            bar.SetPosition(.2, .03)
            bar.SetWidth(.26)
            bar.SetHeight(.17)
        return thumb_follow._surfaces(graphic, lut), bar


def install(page) -> None:
    if getattr(page._provider, '_workspace', None) is None or hasattr(page, '_realPreview'):
        return
    page._realPreview = page.preview.canvas.real = RealPreview(page)
