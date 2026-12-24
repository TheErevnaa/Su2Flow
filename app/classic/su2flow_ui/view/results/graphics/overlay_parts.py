#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""What a second graphic draws straight into the scene (R11.26, RG-180): oil-flow lines and zones.

The scene knows one item per key ('oilflow', 'zone:...'), and only the first graphic of the view filled them: the
eye of a second one was on and nothing was drawn. ``Layer`` is the scene as one added graphic sees it: the same calls,
its own keys, so the drawing code of the first graphic serves every other one.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_SEP = '|'


class Layer:
    """``scene`` with the item keys of one graphic; everything else is the scene's."""

    def __init__(self, scene, uid):
        self._scene, self._prefix = scene, f'{uid}{_SEP}'

    def __getattr__(self, name):
        return getattr(self.__dict__['_scene'], name)

    def key(self, key) -> str:
        return self._prefix + str(key)

    def item(self, key):
        return self._scene.item(self.key(key))

    def addItem(self, key, item):
        self._scene.addItem(self.key(key), item)

    def removeItem(self, key):
        self._scene.removeItem(self.key(key))

    def items(self) -> dict:
        n = len(self._prefix)
        return {k[n:]: v for k, v in self._scene.items().items() if str(k).startswith(self._prefix)}


def split(key) -> tuple[str, str]:
    """(graphic uuid or '', plain key) of a scene key."""
    uid, sep, plain = str(key).rpartition(_SEP)
    return (uid, plain) if sep else ('', str(key))


def layer(view, uid) -> Layer:
    layers = view.__dict__.setdefault('_overlayLayers', {})
    if uid not in layers or layers[uid]._scene is not view._sceneManager:
        layers[uid] = Layer(view._sceneManager, uid)
    return layers[uid]


def draw(view, graphic) -> None:
    """(Re)draw the scene parts of an added graphic at its time."""
    from su2flow_ui.view.results.graphics import graphic_eye
    if not graphic_eye.hasSceneParts(graphic):
        return
    try:
        _draw(view, graphic, layer(view, graphic.uuid))
    except Exception:       # noqa: BLE001 - what cannot be drawn is told, the other graphics stay
        logger.exception('scene parts of %s not drawn', getattr(graphic, 'name', graphic))
        from su2flow_ui.view.results.graphics import results_notice
        results_notice.tell(f'{getattr(graphic, "name", "")}: its lines or zones could not be drawn.')


def _draw(view, graphic, scene) -> None:
    from su2flow_ui.view.results.graphics import graphic_eye, oil_flow_dialog
    options = graphic.renderOptions
    if options.get('zones.visible'):
        from su2flow_ui.view.results.graphics.zones_panel import applyZoneOptions
        applyZoneOptions(graphic, scene)
    oil_flow_dialog.restoreOilFlowOptions(graphic, scene)
    graphic_eye.syncScene(graphic, scene)


async def retime(view) -> None:
    """The shown time changed: oil-flow lines are traced again."""
    from su2flow_ui.view.results.graphics import oil_flow_dialog
    for uid, graphic in list(getattr(view, '_overlayGraphics', {}).items()):
        if not oil_flow_dialog.isOilFlowOn(graphic):
            continue
        scene = layer(view, uid)
        try:
            polyData = await oil_flow_dialog.drawOilFlowFromOptions(graphic, scene)
        except Exception as exc:    # noqa: BLE001 - the lines of the old time are gone; say why
            logger.warning('oil flow of %s: %s', getattr(graphic, 'name', uid), exc)
            from su2flow_ui.view.results.graphics import results_notice
            results_notice.tell(f'{getattr(graphic, "name", "")}: {exc}')
            continue
        if view._overlayGraphics.get(uid) is not graphic and polyData is not None:
            clear(view, uid)            # taken off the view meanwhile


def clear(view, uid) -> None:
    """An added graphic leaves the view."""
    layers = view.__dict__.get('_overlayLayers', {})
    scene = layers.pop(uid, None)
    if scene is None:
        return
    from su2flow_ui.view.results.graphics import oil_flow_dialog
    oil_flow_dialog.clearOilFlow(scene)         # a trace under way stops too
    for key in list(scene.items()):
        scene.removeItem(key)
