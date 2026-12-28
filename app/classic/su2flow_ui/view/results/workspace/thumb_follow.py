#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The small pictures of Results > Images follow what they show, without the Refresh button.

One ``ThumbFollower`` per Images page. Everything that can change a picture calls ``poke``: a render of the view, an
edit of a graphic, a surface, a scene or a plot, new results. The changes are collected; one update runs when they
have settled, never while the user drags or an animation plays. While the page is closed nothing is drawn: it is
brought up to date when it opens.

Each stored picture carries the state of the graphic it shows (``stateOf``). A graphic that is not in the view and has
another state now is drawn again beside the view when it is a plain coloured surface. Anything else is marked as out
of date until it is shown again. The view itself is never changed.
"""
from __future__ import annotations

import hashlib
import logging
from types import SimpleNamespace

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication
import shiboken6

from su2flow_ui.view.results.workspace import saved_thumbs

logger = logging.getLogger(__name__)

SETTLE_MS = 500             # after the last change
OPEN_MS = 50                # after the page opened
WAIT_MS = 250               # the view is still busy
SIZE = (336, 200)           # twice a card: sharp in the preview too
OUT_OF_DATE = 'Out of date'
SAMPLES = 200_000           # values of an array that go into its checksum

_stale: set = set()         # item ids whose picture shows an earlier state
_live: list = []            # the followers of the open pages


# ---------------------------------------------------------------- the state of a picture
def _checksum(array, seen={}) -> str:       # noqa: B006 - one small memory for the process
    """A few digits for the values of one array; read once for every change of it."""
    if array is None:
        return ''
    key, stamp = id(array), array.GetMTime()
    found = seen.get(key)
    if found is None or found[0] != stamp:
        import numpy as np
        from vtkmodules.util.numpy_support import vtk_to_numpy
        values = vtk_to_numpy(array).reshape(-1)
        step = max(1, values.size // SAMPLES)
        text = hashlib.sha1(np.ascontiguousarray(values[::step]).tobytes())
        text.update(repr((values.size, float(values.sum(dtype=float)) if values.size else 0)).encode())
        if len(seen) > 400:
            seen.clear()
        found = seen[key] = (stamp, text.hexdigest()[:12])
    return found[1]


def _dataState(graphic) -> str:
    """The values and points the graphic draws; '' when they are not loaded."""
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    names = {getSolverFieldName(graphic.field), getSolverFieldName(graphic.vectorField)}
    out = []
    for uid, item in graphic.displayItems.items():
        data = getattr(item, 'dataSet', None)
        if data is None:
            return ''
        points = data.GetPoints() if hasattr(data, 'GetPoints') else None
        out.append(f'{uid}:{data.GetNumberOfCells()}:{_checksum(points.GetData() if points else None)}')
        for kind in (data.GetPointData(), data.GetCellData()):
            out += [_checksum(kind.GetArray(name)) for name in sorted(names) if kind.GetArray(name) is not None]
    return hashlib.sha1('|'.join(out).encode()).hexdigest()[:16] if out else ''


def _settingsText(graphic, timed=True) -> str:
    """The saved settings of a graphic as if its eye were on. Its name is not part of the picture; without ``timed``
    its time is not either."""
    from lxml import etree
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    from su2flow_ui.view.results.graphics import graphic_eye
    before = graphic_eye.snapshot(graphic)
    try:
        graphic_eye.setShown(graphic, True)
        for item in graphic.displayItems.values():
            item.properties.pop(graphic_eye.FACETS, None)
        if graphic.renderOptions.get(graphic_eye.SCENE_SHOW) == 'true':
            del graphic.renderOptions[graphic_eye.SCENE_SHOW]
        root = graphic.toElement()
    finally:
        graphic_eye.restore(graphic, before)
    for name in ('name', 'uuid') if timed else ('name', 'uuid', 'time'):
        for node in root.findall('{*}' + name) + root.findall(name):
            root.remove(node)
    texts = [etree.tostring(root)]
    for uid in graphic.displayItems:
        scaffold = ScaffoldsDB().getScaffolds().get(uid)
        if scaffold is not None:
            texts.append(etree.tostring(scaffold.toElement()))
    return hashlib.sha1(b'|'.join(texts)).hexdigest()[:16]


def stateOf(graphic) -> str:
    """``settings/values`` of a graphic."""
    try:
        return f'{_settingsText(graphic)}/{_dataState(graphic)}'
    except Exception:       # noqa: BLE001 - a picture without a state counts as unknown
        logger.debug('thumbs: state of %s unreadable', getattr(graphic, 'name', graphic), exc_info=True)
        return ''


def sameState(stored: str, now: str) -> bool:
    """Values that are not loaded (on either side) say nothing against a picture."""
    if not stored or not now:
        return False
    parts = list(zip(stored.split('+'), now.split('+')))
    if len(stored.split('+')) != len(now.split('+')):
        return False
    for old, new in parts:
        (settings, _, values), (settings2, _, values2) = old.partition('/'), new.partition('/')
        if settings != settings2 or (values and values2 and values != values2):
            return False
    return True


def _sceneLook(scene) -> tuple:
    """(camera, the time or None, whether graphics and camera alone make the picture) of a saved scene."""
    from su2flow_ui.view.results.graphics.scene_tools import splitSceneCamera
    camera, look = splitSceneCamera(scene.cameraJson)
    view = look.get('su2') if isinstance(look.get('su2'), dict) else {}
    return camera, view.get('time'), not view.get('field') and not look.get('annotations')


def _atTime(graphic, time) -> bool:
    try:
        return time is None or float(graphic.time) == float(time)
    except (TypeError, ValueError):
        return False


def sceneState(scene, find) -> str:
    """The members, their graphics, and the camera of a saved scene. A scene has its own time: the values of a graphic
    that is at another time now say nothing about it."""
    own = repr([(str(m.graphicUuid), m.visible, m.opacity) for m in scene.members]) + str(scene.cameraJson)
    out = [hashlib.sha1(own.encode()).hexdigest()[:16]]
    _camera, time, _alone = _sceneLook(scene)
    for member in scene.members:
        graphic = find(member.graphicUuid)
        if member.visible and graphic is not None:
            out.append(f'{_settingsText(graphic, False)}/{_dataState(graphic) if _atTime(graphic, time) else ""}')
    return '+'.join(out)


# ---------------------------------------------------------------- the mark
def isStale(itemId) -> bool:
    return itemId in _stale


def marked(image: QImage) -> QImage:
    """``image`` with a strip that says it is old."""
    out = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(out)
    try:
        strip = QRect(0, 0, out.width(), max(14, round(out.height() * .17)))
        p.fillRect(out.rect(), QColor(128, 128, 128, 90))
        p.fillRect(strip, QColor(20, 24, 32, 215))
        font = QFont(QApplication.font())
        font.setPixelSize(max(9, round(strip.height() * .68)))
        p.setFont(font)
        p.setPen(QColor('#ffffff'))
        p.drawText(strip, Qt.AlignmentFlag.AlignCenter, OUT_OF_DATE)
    finally:
        p.end()
    return out


# ---------------------------------------------------------------- drawing beside the view
_target: list = [None]


def _window():
    if _target[0] is None:
        import atexit
        from vtkmodules.vtkRenderingCore import vtkRenderWindow
        window = _target[0] = vtkRenderWindow()
        window.SetOffScreenRendering(1)
        window.SetMultiSamples(0)
        window.SetSize(*SIZE)
        atexit.register(window.Finalize)
        QApplication.instance().aboutToQuit.connect(window.Finalize)
    return _target[0]


def _read(window, free=False) -> QImage | None:
    """The last frame of ``window``, without drawing it again. ``free``: only the part no panel lies over."""
    import numpy as np
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkRenderingCore import vtkWindowToImageFilter
    read = vtkWindowToImageFilter()
    read.SetInput(window)
    read.SetInputBufferTypeToRGB()
    read.ReadFrontBufferOff()
    read.ShouldRerenderOff()
    read.Update()
    w, h, _ = read.GetOutput().GetDimensions()
    if w < 2 or h < 2:
        return None
    rgb = vtk_to_numpy(read.GetOutput().GetPointData().GetScalars()).reshape(h, w, -1)[::-1, :, :3]
    from su2flow_ui.base.render import capture_area
    rgb = np.ascontiguousarray(capture_area.cut(rgb, capture_area.shownPart((w, h)) if free else None))
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


def _copy(actor, opacity=None):
    """A second actor with the data and the colours of ``actor``; None for a kind this module does not know."""
    from vtkmodules.vtkRenderingCore import vtkActor
    mapper = actor.GetMapper() if isinstance(actor, vtkActor) else None
    if mapper is None:
        return None
    mine = mapper.NewInstance()
    mine.ShallowCopy(mapper)
    out = vtkActor()
    out.ShallowCopy(actor)
    out.SetMapper(mine)
    if opacity is not None:
        out.GetProperty().DeepCopy(actor.GetProperty())
        out.GetProperty().SetOpacity(opacity)
    return out


def _legend(view, graphic):
    """A colour bar for a small picture, or None when the graphic shows none."""
    from su2flow_ui.base.graphic import props_xml
    from vtkmodules.vtkCommonCore import vtkLookupTable
    from vtkmodules.vtkRenderingAnnotation import vtkScalarBarActor
    lut, bar = vtkLookupTable(), vtkScalarBarActor()
    bar.SetLookupTable(lut)
    view._updateLookupTable(graphic, lut, bar)
    coloured = any(not item.solidColor for item in graphic.displayItems.values())
    if not coloured or not props_xml.getBool(graphic.renderOptions, 'colormap.show', True):
        return lut, None
    bar.SetOrientationToHorizontal()
    bar.SetPosition(.2, .02)
    bar.SetWidth(.6)
    bar.SetHeight(.17)
    from su2flow_ui.view.results.graphics import legend_layout
    colour = legend_layout.textColourFor(view._view.renderer().GetBackground())
    for text in (bar.GetTitleTextProperty(), bar.GetLabelTextProperty()):
        text.SetItalic(False)
        text.SetShadow(False)
        if colour is not None:
            text.SetColor(*colour)
    return lut, bar


def _draw(view, props, legend, camera=None, fit=False) -> QImage | None:
    from vtkmodules.vtkRenderingCore import vtkLightKit, vtkRenderer
    source, window = view._view.renderer(), _window()
    renderer = vtkRenderer()
    renderer.SetBackground(*source.GetBackground())
    renderer.SetBackground2(*source.GetBackground2())
    renderer.SetGradientBackground(source.GetGradientBackground())
    kit = vtkLightKit()
    kit.AddLightsToRenderer(renderer)
    for prop in props:
        renderer.AddActor(prop)
    if legend is not None:
        renderer.AddActor2D(legend)
    mine = renderer.GetActiveCamera()
    mine.DeepCopy(source.GetActiveCamera())
    mine.SetWindowCenter(0, 0)
    if camera:
        restoreCamera(mine, camera)
    window.AddRenderer(renderer)
    try:
        if fit:
            renderer.ResetCamera()
            mine.Zoom(1.15)
        renderer.ResetCameraClippingRange()
        window.Render()
        return _read(window)
    finally:
        window.RemoveRenderer(renderer)


def restoreCamera(camera, data) -> None:
    from su2flow_ui.base.render.scene import SceneManager
    stand = SimpleNamespace(GetActiveCamera=lambda: camera, ResetCameraClippingRange=lambda: None,
                            GetRenderWindow=lambda: None)
    SceneManager.restoreCamera(SimpleNamespace(_renderer=stand, renderer=lambda: stand, _aspect=lambda: 0.0), data)


_FILTERS = ('clip.shape', 'thresh.field', 'warp.mode', 'contour.mode')
_SCENE_OPTIONS = ('repeats.', 'zones.', 'oilflow.')


def plain(graphic) -> bool:
    """A graphic of coloured surfaces only: it can be drawn without the view."""
    from su2flow_ui.base.graphic import props_xml
    from su2flow_ui.view.results.graphics import graphic_eye
    if graphic_eye.hasSceneParts(graphic) or props_xml.getBool(graphic.renderOptions, 'mesh.display', False) \
            or props_xml.getStr(graphic.renderOptions, 'viewports.layout', '1') not in ('', '1'):
        return False
    if props_xml.getInt(graphic.renderOptions, 'repeats.count', 1) > 1 \
            or props_xml.getBool(graphic.renderOptions, 'repeats.mirror', False):
        return False
    items = list(graphic.displayItems.values())
    for item in items:
        if getattr(item, 'dataSet', None) is None or item.vectorsOn or item.streamlinesOn:
            return False
        if any(item.properties.get(key) for key in _FILTERS) \
                or any(props_xml.getBool(item.properties, key, False) for key in ('color.processor', 'surface.smooth')):
            return False
    return any(item.visibility for item in items) and not graphic.includeVectors


def _surfaces(graphic, lut, opacity=None) -> list:
    """The actors of a plain graphic, coloured as ``DisplayControl`` colours them."""
    from su2flow_ui.base.graphic import props_xml as p
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    from su2flow_ui.view.results.graphics.colormap_scalar_rules import bandedOn
    from su2flow_ui.view.results.graphics.display_control import defaultLight
    from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper
    out = []
    for item in graphic.displayItems.values():
        if not item.visibility:
            continue
        mapper, actor = vtkPolyDataMapper(), vtkActor()
        mapper.SetInputData(item.dataSet)
        mapper.SetScalarVisibility(not item.solidColor)
        mapper.SetColorModeToMapScalars()
        mapper.UseLookupTableScalarRangeOn()
        mapper.SetInterpolateScalarsBeforeMapping(not bandedOn(graphic.renderOptions))
        mapper.SetLookupTable(lut)
        if graphic.useNodeValues:
            mapper.SetScalarModeToUsePointFieldData()
        else:
            mapper.SetScalarModeToUseCellFieldData()
        mapper.SelectColorArray(getSolverFieldName(graphic.field))
        actor.SetMapper(mapper)
        look = actor.GetProperty()
        ambient, diffuse = defaultLight(not item.solidColor)
        look.SetAmbient(p.getFloat(item.properties, 'light.ambient', ambient))
        look.SetDiffuse(p.getFloat(item.properties, 'light.diffuse', diffuse))
        look.SetOpacity(item.opacity if opacity is None else opacity)
        look.SetColor(item.color.redF(), item.color.greenF(), item.color.blueF())
        look.SetEdgeVisibility(item.edges)
        edge = QColor(p.getStr(item.properties, 'edge.color', '#808080'))
        look.SetEdgeColor(edge.redF(), edge.greenF(), edge.blueF())
        if not item.faces:
            look.SetRepresentationToWireframe()
        look.SetFrontfaceCulling(item.frontFaceCulling)
        out.append(actor)
    return out


def _eyeOn(graphic):
    """``with``: the graphic with its eye on; the eye comes back afterwards."""
    from contextlib import contextmanager
    from su2flow_ui.view.results.graphics import graphic_eye

    @contextmanager
    def shown():
        before = graphic_eye.snapshot(graphic)
        try:
            graphic_eye.setShown(graphic, True)
            yield
        finally:
            graphic_eye.restore(graphic, before)
    return shown()


def drawPlain(view, graphic) -> QImage | None:
    """A plain graphic that is not in the view, seen from the side the view looks from. None: it cannot be drawn."""
    with _eyeOn(graphic):
        if not plain(graphic):
            return None
        _range(graphic)
        lut, bar = _legend(view, graphic)
        return _draw(view, _surfaces(graphic, lut), bar, fit=True)


def _range(graphic) -> None:
    if not graphic.useCustomRange:
        graphic.rangeMin, graphic.rangeMax = graphic.getValueRange(graphic.useNodeValues, graphic.relevantScaffoldsOnly)


def drawScene(view, scene, find) -> QImage | None:
    """A saved scene of plain graphics, with its own camera."""
    camera, time, alone = _sceneLook(scene)
    props, legend = [], None
    if not alone:
        return None
    for member in scene.members:
        graphic = find(member.graphicUuid)
        if not member.visible:
            continue
        if graphic is None or not _atTime(graphic, time):
            return None
        with _eyeOn(graphic):
            if not plain(graphic):
                return None
            _range(graphic)
            lut, bar = _legend(view, graphic)
            props += _surfaces(graphic, lut, member.opacity)
            legend = legend or bar
    if not props:
        return None
    return _draw(view, props, legend, camera, fit=not camera)


def drawAlone(view, graphic) -> QImage | None:
    """One of several graphics of the view, from copies of what the view draws for it."""
    from su2flow_ui.view.results.graphics import overlay_parts
    actors = []
    for control in view._controls.values():
        if getattr(control, 'graphicUuid', None) == graphic.uuid:
            actors += [a for a in control.actors() if a is not getattr(control, '_seedPreviewActor', None)]
    primary = graphic is view._graphic
    for key, item in view._sceneManager.items().items():
        owner, _plain = overlay_parts.split(key)
        if owner == str(graphic.uuid) or (primary and not owner):
            actors += list(item.actors())
    copies = [_copy(a) for a in actors if a.GetVisibility()]
    if not copies or any(c is None for c in copies):
        return None
    _lut, bar = _legend(view, graphic)
    return _draw(view, copies, bar)


# ---------------------------------------------------------------- one per page
class ThumbFollower(QObject):
    def __init__(self, page):
        super().__init__(page)
        self._page, self._provider = page, page._provider
        self._work = page._provider._workspace
        self._due, self._forced = True, False
        self._reading = False               # our own read of the view is no change
        self._watched = (None, None)
        self._charts: dict = {}             # item id -> the state its picture was drawn from
        self._chartTask = None
        self._results = 0
        self._left: list = []               # items still to be checked, one for each turn of the event loop
        self.drawn = 0                      # pictures made; the checks read it
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._run)
        self._next = QTimer(self)
        self._next.setSingleShot(True)
        self._next.setInterval(0)
        self._next.timeout.connect(self._one)
        self._connect()
        page.installEventFilter(self)
        _live.append(self)
        page.destroyed.connect(lambda *_a, me=self: _live.remove(me) if me in _live else None)

    # ---- what can change a picture
    def _connect(self) -> None:
        from su2flow_ui.base.graphic.graphics_db import GraphicsDB
        from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
        from su2flow_ui.services.results.results_service import ResultsService
        from su2flow_ui.services.results.viewport_service import ResultsViewportService

        async def changed(_uid):
            self.poke()
        self._changed = changed             # the signals hold it as long as this object lives
        for signal in (GraphicsDB().reportAdded, GraphicsDB().reportUpdated, GraphicsDB().removingReport,
                       ScaffoldsDB().scaffoldUpdated):
            signal.asyncConnect(changed, self)
            self.destroyed.connect(lambda *_a, s=signal: changed in s._callbacks and s.disconnect(changed))
        try:
            ResultsService.instance().resultsInvalidated.connect(self._newResults)
        except Exception:       # noqa: BLE001 - a view without the result service still follows the edits
            logger.debug('thumbs: no result service', exc_info=True)
        ResultsViewportService().canvasChanged.connect(self._newCanvas)
        tree = getattr(self._work, '_tree', None)
        if tree is not None and hasattr(tree, 'model'):
            for signal in (tree.model().rowsInserted, tree.model().rowsRemoved, tree.model().dataChanged):
                signal.connect(self.poke)

    def _newResults(self, *_args) -> None:
        self._results += 1
        self.poke()

    def _newCanvas(self, *_args) -> None:
        self.poke()

    def _watch(self) -> None:
        """Every frame of the view starts the wait again."""
        view = self._provider._currentView()
        window = view._view.renderer().GetRenderWindow() if view is not None else None
        old, tag = self._watched
        if window is old:
            return
        if old is not None:
            old.RemoveObserver(tag)
        self._watched = (window, window.AddObserver('EndEvent', self._rendered) if window is not None else None)

    def _rendered(self, *_args) -> None:
        if shiboken6.isValid(self) and not self._reading:
            self.poke()

    def eventFilter(self, obj, event):
        if obj is self._page:
            if event.type() == QEvent.Type.Show:
                self._due = True
                self._timer.start(OPEN_MS)
            elif event.type() == QEvent.Type.Hide:
                self._timer.stop()
                self._next.stop()
                self._due = True
        return False

    def poke(self, *_args) -> None:
        """Something changed. The update waits until nothing else changes; a closed page only remembers it."""
        if not shiboken6.isValid(self):
            return
        self._due = True
        if self._page.isVisible():
            self._timer.start(SETTLE_MS)

    def force(self) -> None:
        """The Refresh button: every picture is made again where it can be."""
        self._forced = True
        self._charts.clear()
        self.poke()

    # ---- when
    def _busy(self) -> bool:
        if getattr(self._page, '_exporting', False) or getattr(self._page, 'recipeBusy', False):
            return True
        if any(name in self._provider.__dict__ for name in ('_su2_batch', '_su2_before', '_viewBefore', '_shownBefore')):
            return True
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return True
        clock = self._provider._timeController()
        if clock is not None and any(getattr(clock, name, bool)() for name in ('isPlaying', 'isPreparing', 'isBusy')):
            return True
        return not settled(self._provider._currentView())

    def _run(self) -> None:
        if not self._page.isVisible():
            return
        self._watch()
        if self._busy():
            self._timer.start(WAIT_MS)
            return
        self._due = False
        try:
            self._list()
            self._shown()
        except Exception:       # noqa: BLE001 - a small picture never stops the page
            logger.exception('thumbs: the shown pictures were not updated')
        self._left = [i.id for i in self._page.model.items() if i.kind in ('gfx', 'scene')]
        self._again = self._forced
        self._forced = False
        self._next.start()
        self._drawCharts()
        real = getattr(self._page, '_realPreview', None)
        if real is not None:
            real.poke()

    def _one(self) -> None:
        """One picture for each turn of the event loop, so the window answers."""
        if not self._page.isVisible() or self._busy():
            self.poke()
            return
        drawn = self.drawn
        while self._left and self.drawn == drawn:
            try:
                self._check(self._left.pop(0))
            except Exception:       # noqa: BLE001
                logger.exception('thumbs: a picture was not checked')
        if self._left:
            self._next.start()

    # ---- the list
    def _list(self) -> None:
        now = [_listed(i) for i in self._provider.items()]
        if now != [_listed(i) for i in self._page.model.items()]:
            self._page.refresh()
        known = {i[0] for i in now}
        _stale.intersection_update(known)

    # ---- the graphics in the view
    def _shown(self) -> None:
        view = self._provider._currentView()
        graphics = shownGraphics(view)
        self._inView = set()
        if view is None or not view.isVisible():
            return
        everything = 1 + len(getattr(view, '_overlayGraphics', None) or {})
        for graphic in graphics:
            key = 'gfx:' + str(graphic.uuid)
            if everything == 1:
                image = self._grab(view)
            else:
                state = (_lookOf(view, graphic), stateOf(graphic))
                if not self._forced and self.__dict__.setdefault('_looks', {}).get(key) == state and not isStale(key) \
                        and saved_thumbs.thumbPath(key) is not None and saved_thumbs.thumbPath(key).is_file():
                    self._inView.add(key)
                    continue
                image = drawAlone(view, graphic)
                self._looks[key] = state
            if image is not None:
                self._store(key, image, stateOf(graphic))
                self._inView.add(key)

    def _grab(self, view) -> QImage | None:
        self._reading = True
        try:
            window = view._view.renderer().GetRenderWindow()
            image = _read(window, True)
            if image is None or _blank(image):          # nothing kept from the last frame
                image = saved_thumbs.grabRenderWindow(window)
            return image
        finally:
            self._reading = False

    def _store(self, key, image, state) -> None:
        from su2flow_ui.view.results.workspace import images_page
        small = _fitted(image)
        _stale.discard(key)
        old = images_page._THUMBS.get(key)
        if old is not None and state == saved_thumbs.loadState(_file(key)) and old == small:
            return
        saved_thumbs.storeThumb(_file(key), small, small.size(), state)
        self._put(key, small)

    def _put(self, key, image) -> None:
        """The picture is on the card and in the preview at once."""
        from su2flow_ui.view.results.workspace import images_page
        self.drawn += 1
        images_page._THUMBS[key] = image
        self._paint()

    def _paint(self) -> None:
        self._page.gallery.update()
        self._page.preview.canvas.update()

    # ---- everything else
    def _find(self, uid):
        from su2flow_ui.base.graphic.graphics_db import GraphicsDB
        return GraphicsDB().getVisualReports().get(uid)

    def _check(self, key) -> None:
        item = self._page.model.item(key)
        if item is None or key in self._inView:
            return
        view = self._provider._currentView()
        if item.kind == 'gfx':
            target = self._find(getattr(item.ref, 'owner_uid', None) or getattr(item.ref, 'uid', None))
            now = stateOf(target) if target is not None else ''
            draw = lambda: drawPlain(view, target)      # noqa: E731
        else:
            target = getattr(item.ref, 'payload', None)
            target = target if hasattr(target, 'members') else None
            now = sceneState(target, self._find) if target is not None else ''
            draw = lambda: drawScene(view, target, self._find)      # noqa: E731
        if target is None:
            return
        path = saved_thumbs.thumbPath(_file(key))
        have = path is not None and path.is_file()
        if have and not self._again and sameState(saved_thumbs.loadState(_file(key)), now):
            if key in _stale:
                _stale.discard(key)
                self._paint()
            return
        image = None
        if view is not None:
            try:
                image = draw()
            except Exception:       # noqa: BLE001 - then it is marked
                logger.debug('thumbs: %s could not be drawn', key, exc_info=True)
        if image is not None and not _blank(image):
            self._store(key, image, now)
        elif have and not sameState(saved_thumbs.loadState(_file(key)), now) and key not in _stale:
            _stale.add(key)
            self._paint()

    # ---- charts
    def _chartState(self, item) -> str:
        return repr((_content(item), self._results, str(self._provider.currentTime())))

    def _drawCharts(self) -> None:
        if self._chartTask is not None and not self._chartTask.done():
            return                          # it looks at the list again before it ends
        todo = [i for i in self._page.model.items() if i.kind == 'chart' and self._charts.get(i.id) != self._chartState(i)]
        if todo:
            from su2flow_ui.core_utils.tasks import spawn
            self._chartTask = spawn(self._chartLoop(), name='images.chartThumbs')

    async def _chartLoop(self) -> None:
        import asyncio
        while shiboken6.isValid(self) and self._page.isVisible():
            item = next((i for i in self._page.model.items()
                         if i.kind == 'chart' and self._charts.get(i.id) != self._chartState(i)), None)
            if item is None:
                return
            if self._busy():
                await asyncio.sleep(WAIT_MS / 1000)
                continue
            state = self._chartState(item)
            image = None
            try:
                image = await self._chart(item)
            except Exception:       # noqa: BLE001 - the card says that it has no picture
                logger.debug('thumbs: chart %s not drawn', item.name, exc_info=True)
            if not shiboken6.isValid(self):
                return
            self._charts[item.id] = state
            from su2flow_ui.view.results.workspace import images_page
            if image is None:
                images_page.dropThumbnails(item.id)
                self._paint()
            else:
                self._put(item.id, _fitted(image))

    async def _chart(self, item) -> QImage | None:
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from su2flow_ui.view.results.workspace import images_page
        figure = self._provider.source(item)
        with TemporaryDirectory(prefix='su2flow-thumb-') as folder:
            path = Path(folder) / 'chart.png'
            if figure is not None:
                figure.savefig(str(path), dpi=60)
            else:
                plot = images_page._savedPlotId(item)
                if plot is None:
                    return None
                path = await images_page._exportSavedPlot(plot, path, 'png')
            return saved_thumbs.decodeScaled(path, _qsize())


def _listed(item) -> tuple:
    """What the list knows of an item. A saved plot or scene is read again after an edit, so its content counts."""
    return item.id, item.name, item.sub, item.grp, _content(item)


def _content(item) -> str:
    from lxml import etree
    payload = getattr(item.ref, 'payload', None) if item.kind in ('chart', 'scene') else None
    return etree.tostring(payload.toElement()).decode() if hasattr(payload, 'toElement') else ''


def _qsize():
    from PySide6.QtCore import QSize
    return QSize(*SIZE)


def _file(key: str) -> str:
    """The name a picture is stored under."""
    return saved_thumbs.sceneKey(key[6:]) if key.startswith('scene:') else key


def _fitted(image: QImage) -> QImage:
    if image.width() <= SIZE[0] and image.height() <= SIZE[1]:
        return image
    return image.scaled(_qsize(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


def _blank(image: QImage) -> bool:
    small = image.scaled(48, 32)
    first = small.pixel(0, 0)
    return all(small.pixel(x, y) == first for x in range(48) for y in range(32))


def _lookOf(view, graphic) -> tuple:
    """What a copy of the shown parts depends on: a move of the camera or an edit gives another value."""
    camera = view._view.renderer().GetActiveCamera()
    source = view._view.renderer()
    out = [camera.GetPosition(), camera.GetFocalPoint(), camera.GetViewUp(), camera.GetParallelScale(),
           camera.GetParallelProjection(), camera.GetViewAngle(), source.GetBackground(), source.GetBackground2()]
    for control in view._controls.values():
        if getattr(control, 'graphicUuid', None) == graphic.uuid:
            out += [(a.GetVisibility(), a.GetProperty().GetOpacity(), a.GetProperty().GetColor()) for a in control.actors()
                    if hasattr(a, 'GetProperty')]
    return tuple(out)


def settled(view) -> bool:
    """No part of the view is still being worked out."""
    from su2flow_ui.view.results.graphics import offthread_jobs
    tasks = [getattr(c, '_task', None) for c in getattr(view, '_controls', {}).values()]
    return not offthread_jobs.isBusy() and all(t is None or t.done() for t in tasks + list(getattr(view, '_partTasks', ())))


def shownGraphics(view) -> list:
    """The graphics of the view whose eye is on."""
    from su2flow_ui.view.results.graphics import graphic_eye
    if view is None or getattr(view, '_graphic', None) is None:
        return []
    graphics = [view._graphic, *(getattr(view, '_overlayGraphics', None) or {}).values()]
    hidden = view.__dict__.get('_sceneHidden', set())
    return [g for g in graphics if graphic_eye.isShown(g) and g.uuid not in hidden]


# ---------------------------------------------------------------- the calls of the other modules
def follow(page) -> None:
    """Give an Images page its follower; a page without a Results workspace has nothing to follow."""
    if getattr(page._provider, '_workspace', None) is not None and not hasattr(page, '_thumbFollower'):
        page._thumbFollower = ThumbFollower(page)
        page.preview.canvas.timeText = lambda: _timeText(page._provider, page.preview.canvas._item)
        from su2flow_ui.view.results.workspace import preview_export
        preview_export.install(page)
        page._realPreview.follower = page._thumbFollower


def _timeText(provider, item=None) -> str:
    own = getattr(provider, 'sceneTime', None)        # a saved scene shows the time it was saved at
    saved = own(item) if own and item is not None and item.id.startswith('scene:') else None
    now = provider.currentTime() if saved is None else saved
    return '' if now is None else f't = {now} s'


def poke() -> None:
    for follower in list(_live):
        if shiboken6.isValid(follower):
            follower.poke()


def force() -> None:
    for follower in list(_live):
        if shiboken6.isValid(follower):
            follower.force()


def pageOpen() -> bool:
    return any(shiboken6.isValid(f) and f._page.isVisible() for f in _live)


def keepShown(view) -> None:
    """The Images page is closed: keep the last frame of a graphic that is alone in the view, without drawing it."""
    graphics = shownGraphics(view)
    if len(graphics) != 1 or getattr(view, '_overlayGraphics', None):
        return
    image = _read(view._view.renderer().GetRenderWindow(), True)
    if image is None or _blank(image):
        return
    from su2flow_ui.view.results.workspace import images_page
    key, small = 'gfx:' + str(graphics[0].uuid), _fitted(image)
    if saved_thumbs.storeThumb(key, small, small.size(), stateOf(graphics[0])):
        _stale.discard(key)
        images_page.dropThumbnails(key)


def _after(owner, name, call=poke) -> None:
    from functools import wraps
    original = getattr(owner, name)

    @wraps(original)
    def wrapped(*args, **kwargs):
        try:
            return original(*args, **kwargs)
        finally:
            call()
    setattr(owner, name, staticmethod(wrapped) if isinstance(owner.__dict__.get(name), staticmethod) else wrapped)


def install(pageClass) -> None:
    """Follow every Images page, and hear of the scenes and plots that are saved."""
    from functools import wraps
    from su2flow_ui.base.graphic.scene_model import ResultsWorkspaceStateManager as scenes
    from su2flow_ui.base.plot.plot_definition import PlotDefinitionManager as plots
    for owner, names in ((scenes, ('addScene', 'updateScene', 'removeScene')), (plots, ('addPlot', 'updatePlot', 'removePlot'))):
        for name in names:
            _after(owner, name)
    original = pageClass.__init__

    @wraps(original)
    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            follow(self)
        except Exception:       # noqa: BLE001 - the page works with its Refresh button
            logger.exception('thumbs: the pictures will not follow')
    pageClass.__init__ = init
