#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The eye of a Results graphic: one place that says what is shown (R11.26, RG-53/54/110/122).

A graphic draws up to three things: the coloured faces, the arrows and the lines; oil-flow lines and zones are drawn straight into the scene (``sceneKeys``, RG-180). Its eye switches all
of them. ``setShown`` writes the eye into the graphic (what was on is remembered in ``workspace.visibilityFacets`` and
comes back with the eye); ``sync`` brings the drawn parts of one display control to it. The view's
``setGraphicShown`` calls both and then the legend.
"""
from __future__ import annotations

import json
import logging

from su2flow_ui.base.graphic import props_xml

logger = logging.getLogger(__name__)

FACETS = 'workspace.visibilityFacets'


def parts(item) -> tuple[bool, bool, bool]:
    """(faces, arrows, lines) switched on for a display item."""
    return (bool(getattr(item, 'visibility', False)), bool(getattr(item, 'vectorsOn', False)),
            bool(getattr(item, 'streamlinesOn', False)))


def _setParts(item, faces, arrows, lines) -> None:
    item.visibility, item.vectorsOn, item.streamlinesOn = bool(faces), bool(arrows), bool(lines)


def _items(graphic) -> list:
    return list((getattr(graphic, 'displayItems', None) or {}).values())


def _options(graphic) -> dict:
    options = getattr(graphic, 'renderOptions', None)
    return options if options is not None else {}


def _loads(text) -> dict:
    try:
        value = json.loads(text or '')
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


# ---- oil-flow lines and zones --------------------------------------------- #
SCENE_SHOW = 'workspace.sceneShown'


def hasSceneParts(graphic) -> bool:
    options = _options(graphic)
    return options.get('oilflow.on') == 'true' or bool(options.get('zones.visible'))


def sceneShown(graphic) -> bool:
    return hasSceneParts(graphic) and props_xml.getBool(_options(graphic), SCENE_SHOW, True)


def sceneKeys(scene) -> list:
    return [key for key in list(scene.items()) if str(key) == 'oilflow' or str(key).startswith('zone:')]


def syncScene(graphic, scene, shown: bool = True) -> None:
    """The parts a graphic draws straight into the scene follow its eye (all off when ``shown`` is False: a saved
    scene hides the graphic)."""
    changed = False
    shown = bool(shown) and sceneShown(graphic)
    for key in sceneKeys(scene):
        item = scene.item(key)
        if item.isVisible() != shown:
            item.setVisible(shown)
            changed = True
    if changed:
        scene._rebuildRepeats()         # mirrored copies take the visibility of their original


# ---- the eye ------------------------------------------------------------- #
def isShown(graphic) -> bool:
    """The eye is on: at least one part of the graphic is switched on."""
    if graphic is None:
        return False
    items = _items(graphic)
    if not items and not hasSceneParts(graphic):
        return True                                 # it draws something the display items do not describe
    return any(any(parts(item)) for item in items) or sceneShown(graphic)


def _default(kind: str) -> tuple[bool, bool, bool]:
    if kind == 'vectors':
        return False, True, False
    if kind in ('pathlines', 'streamlines'):
        return False, False, True
    return True, False, False


def _kind(graphic, hint: str) -> str:
    if hint:
        return hint
    try:
        from su2flow_ui.base.graphic.graphic_kind import kindOf
        return kindOf(graphic)
    except Exception:       # noqa: BLE001 - a partly built graphic: faces
        logger.debug('graphic kind unreadable', exc_info=True)
        return ''


def setShown(graphic, shown: bool, kind: str = '') -> list:
    """Write the eye into ``graphic``; returns the display items that changed (the graphic itself comes last when
    its lines or zones changed). A part the user had switched off stays off when the eye comes back."""
    shown = bool(shown)
    if graphic is None or isShown(graphic) == shown:
        return []
    changed = []
    items = _items(graphic)
    if not shown:
        for item in items:
            now = parts(item)
            item.properties[FACETS] = json.dumps(dict(zip(('surface', 'vectors', 'pathlines'), now)))
            if any(now):
                _setParts(item, False, False, False)
                changed.append(item)
    else:
        kept = [_loads(item.properties.get(FACETS)) for item in items]
        nothing = not any(any(k.values()) for k in kept)
        for item, facets in zip(items, kept):
            if facets and not nothing:
                wanted = (facets.get('surface'), facets.get('vectors'), facets.get('pathlines'))
            else:
                wanted = _default(_kind(graphic, kind))
            before = parts(item)
            _setParts(item, *wanted)
            if parts(item) != before:
                changed.append(item)
    if hasSceneParts(graphic) and sceneShown(graphic) != shown:
        _options(graphic)[SCENE_SHOW] = 'true' if shown else 'false'
        changed.append(graphic)
    return changed


def snapshot(graphic) -> dict:
    """What ``restore`` needs to put the eye back exactly as it is now."""
    options = _options(graphic)
    keys = (FACETS, SCENE_SHOW)
    return {'items': [(item, parts(item), item.properties.get(FACETS)) for item in _items(graphic)],
            'options': {key: options.get(key) for key in keys}}


def restore(graphic, state: dict) -> None:
    def put(bag, key, value):
        if value is None:
            bag.pop(key, None)
        else:
            bag[key] = value
    for item, now, facets in state['items']:
        _setParts(item, *now)
        put(item.properties, FACETS, facets)
    for key, value in state['options'].items():
        put(_options(graphic), key, value)


# ---- the drawn parts of one display control ------------------------------- #
def sync(control, shown: bool = True) -> None:
    """Every actor and legend of ``control`` follows its display item (all off when ``shown`` is False)."""
    faces, arrows, lines = parts(control._displayItem) if shown else (False, False, False)
    for names, on in ((('_scaffoldActor', '_contourLinesActor', '_capActor'), faces),
                      (('_vectorActor', '_vectorLegend'), arrows),
                      (('_streamActor', '_streamArrowActor', '_seedPreviewActor', '_streamLegend'), lines)):
        for name in names:
            actor = getattr(control, name, None)
            if actor is not None:
                actor.SetVisibility(on)
    if getattr(control._displayItem, 'properties', {}).get('contour.mode') == 'lines':
        surface = getattr(control, '_scaffoldActor', None)
        if surface is not None:
            surface.SetVisibility(False)           # mode Lines draws the lines without the filled surface
    from su2flow_ui.view.results.graphics import display_control, display_extras
    display_extras._syncOverlayVisibility(control, faces)
    display_control._syncFrame(control)         # RG-59: the selection frame goes and comes with the parts
    timer = getattr(control, '_pulseTimer', None)
    pulse = getattr(control, '_pulseActor', None)
    if pulse is not None and not lines:
        if timer is not None:
            timer.stop()
        pulse.SetVisibility(False)
    elif pulse is not None and timer is not None and not timer.isActive():
        control._setUpPulse()


def missingParts(control) -> bool:
    """Arrows or lines are switched on but were never built (the graphic was opened with its eye off)."""
    _faces, arrows, lines = parts(control._displayItem)
    return bool((arrows and getattr(control, '_vectorActor', None) is None)
                or (lines and getattr(control, '_streamActor', None) is None))


# ---- what the graphic's own legend describes ------------------------------ #
def needsLegend(graphic) -> bool:
    """A part that is shown takes its colours from the graphic's own scale (RG-93, RG-99)."""
    from su2flow_ui.base.constants import VectorComponent
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    items = _items(graphic)
    if not items and hasSceneParts(graphic):        # oil-flow lines and zones have one plain colour each
        return False
    if not items:
        return True
    for item in items:
        faces, arrows, lines = parts(item)
        if getattr(item, 'solidColor', False):
            continue
        properties = getattr(item, 'properties', None) or {}
        if faces:
            return True
        if arrows:
            own = props_xml.getStr(properties, 'vector.colorField', '')
            magnitude = getattr(graphic, 'fieldComponent', None) in (None, VectorComponent.MAGNITUDE)
            try:
                same = not own or (own == getSolverFieldName(graphic.field) and magnitude)
            except Exception:       # noqa: BLE001 - a graphic without a field yet
                same = True
            if same:
                return True
        if lines and props_xml.getStr(properties, 'stream.colorMode', 'field') not in ('tof', 'seedId'):
            return True
    return False
