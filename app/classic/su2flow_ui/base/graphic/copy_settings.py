#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Copy one graphic's settings onto existing graphics (P4 GFX-39).

Fluent's "copy settings" carries a graphic's display settings to other graphics
of the same type and leaves what each graphic *is* alone.  Here that is:

copied    every stored Graphic setting (field, component, colour map and range,
          vectors, streamline integration, line width ...), the ``renderOptions``
          (colour-map bar, lights, scene, annotations, repeats and
          custom-definition options ...) and, onto EVERY display item of the
          target, the source's first item appearance and ``properties``.
kept      the target's uuid, name, time, its display items (the surfaces it is
          drawn on), and the identity / geometry keys below.

Qt-free; the caller saves and notifies the targets (``notifyReportUpdated``).
"""
from __future__ import annotations

import copy

from su2flow_ui.base.graphic.graphic_kind import customKindOf, kindOf

# Graphic attributes copied (the toElement fields minus uuid/name/time/items).
GRAPHIC_ATTRS = (
    'field', 'fieldComponent', 'fieldDisplayName', 'numberOfLevels', 'useNodeValues',
    'relevantScaffoldsOnly', 'useCustomRange', 'customRangeMin', 'customRangeMax',
    'clipToRange', 'useCustomColorScheme', 'colorScheme', 'customMinColor',
    'customMaxColor', 'includeVectors', 'vectorField', 'vectorScaleFactor',
    'vectorNumMax', 'vectorFixedLength', 'stepSize', 'maxSteps', 'maxLength',
    'accuracyControl', 'tolerance', 'streamlineType', 'lineWidth')

# renderOptions keys that say what/where the graphic is, never copied.
KEPT_OPTIONS = ('kind', 'custom.kind', 'region', 'oilflow.patch', 'oilflow.on',
                'setsVtk.dirs', 'setsVtk.enabled', 'zones.visible', 'views.named', 'colormap.linkGroup', 'colormap.ownScale')
KEPT_OPTION_PREFIXES = ('viewports.',)

# DisplayItem appearance copied onto each target item.
ITEM_ATTRS = ('visibility', 'opacity', 'solidColor', 'color', 'edges', 'faces',
              'frontFaceCulling', 'vectorsOn', 'streamlinesOn', 'maxNumberOfSamplePoints',
              'streamlinesIntegrateForward', 'streamlinesIntegrateBackward')
# item properties tied to the target's own geometry (seed points/lines, its vortex surface).
KEPT_ITEM_PREFIXES = ('seed.', 'vortex.')


# The parts a person can tick. Field is off unless it is asked for.
PARTS = ('colours', 'look', 'field')
DEFAULT_PARTS = ('colours', 'look')
FIELD_ATTRS = ('field', 'fieldComponent', 'fieldDisplayName', 'vectorField')
RANGE_ATTRS = ('useCustomRange', 'customRangeMin', 'customRangeMax', 'clipToRange')
COLOUR_ATTRS = ('numberOfLevels', 'useCustomColorScheme', 'colorScheme', 'customMinColor', 'customMaxColor')
# Options and surface properties that are numbers or words of the field itself.
FIELD_KEYS = ('colormap.title', 'vector.colorField')
RANGE_KEYS = ('colormap.rangeUnit', 'colormap.lockedRange', 'colormap.ticks', 'colormap.center', 'range.alltimes',
              'contour.levels')


def sameField(source, target) -> bool:
    return (source.field, source.fieldComponent) == (target.field, target.fieldComponent)


def _partOf(name: str) -> str:
    if name in FIELD_ATTRS or name in FIELD_KEYS:
        return 'field'
    if name in RANGE_ATTRS or name in RANGE_KEYS:
        return 'range'
    if name in COLOUR_ATTRS or name.startswith('colormap.'):
        return 'colours'
    return 'look'


def summary(source, targets, parts) -> str:
    """One line that says what a copy with ``parts`` ticked changes."""
    names = {'colours': 'colours and range', 'look': 'look', 'field': 'field'}
    chosen = [names[p] for p in PARTS if p in parts]
    if not chosen:
        return 'Nothing is ticked: nothing changes.'
    text = 'Will change: {}.'.format(', '.join(chosen))
    if 'field' not in parts:
        text += ' The field stays.'
    other = [g.name for g in targets if not sameField(source, g)]
    if other and 'colours' in parts and 'field' not in parts:
        text += ' {}: another field, so the range stays.'.format(', '.join(other))
    if other and 'field' in parts and 'colours' not in parts:
        text += ' {}: a range that was set by hand becomes automatic, it belongs to the old field.'.format(
            ', '.join(other))
    return text


def kindKey(graphic) -> tuple[str, str]:
    return kindOf(graphic), customKindOf(graphic)


def compatible(source, target) -> bool:
    """Settings copy only between graphics of the same kind (and custom kind)."""
    return target is not source and kindKey(source) == kindKey(target)


def candidates(source, graphics) -> list:
    """The graphics ``source``'s settings can be copied to."""
    return [g for g in graphics if compatible(source, g)]


def _keptOption(key: str) -> bool:
    return key in KEPT_OPTIONS or key.startswith(KEPT_OPTION_PREFIXES)


def _value(v):
    try:
        return copy.copy(v)          # QColor copies; enums/str/int return themselves
    except Exception:   # noqa: BLE001
        return v


def copyGraphic(source, target, parts=DEFAULT_PARTS) -> list[str]:
    """Copy the ticked ``parts`` of ``source``'s settings onto ``target`` in place; returns the names
    of what changed (``attr``, ``renderOptions[key]``, ``item.attr``...)."""
    if not compatible(source, target):
        raise ValueError('settings copy needs two graphics of the same kind')
    wanted = set(parts)
    same = sameField(source, target) or 'field' in wanted    # the range numbers belong to one field
    if 'colours' in wanted and same:
        wanted.add('range')

    def take(name):
        return _partOf(name) in wanted

    changed = []
    if 'field' in wanted and 'range' not in wanted and not sameField(source, target) and target.useCustomRange:
        target.useCustomRange = False
        changed.append('useCustomRange')
    for attr in GRAPHIC_ATTRS:
        if not take(attr):
            continue
        new = getattr(source, attr)
        if getattr(target, attr) != new:
            setattr(target, attr, _value(new))
            changed.append(attr)

    src, dst = source.renderOptions, target.renderOptions
    for key in [k for k in dst if not _keptOption(k) and take(k) and k not in src]:
        del dst[key]
        changed.append(f'renderOptions[{key}]')
    for key, value in src.items():
        if _keptOption(key) or not take(key) or dst.get(key) == value:
            continue
        dst[key] = copy.deepcopy(value)
        changed.append(f'renderOptions[{key}]')

    items = list(source.displayItems.values())
    if items:
        first = items[0]
        for item in target.displayItems.values():
            for attr in ITEM_ATTRS if 'look' in wanted else ():
                new = getattr(first, attr)
                if getattr(item, attr) != new:
                    setattr(item, attr, _value(new))
                    changed.append(f'item.{attr}')
            props = item.properties
            for key in [k for k in props
                        if not k.startswith(KEPT_ITEM_PREFIXES) and take(k) and k not in first.properties]:
                del props[key]
                changed.append(f'item.properties[{key}]')
            for key, value in first.properties.items():
                if key.startswith(KEPT_ITEM_PREFIXES) or not take(key) or props.get(key) == value:
                    continue
                props[key] = value
                changed.append(f'item.properties[{key}]')
    return changed


async def copyTo(source, targets, parts=DEFAULT_PARTS) -> dict:
    """Copy onto each target, then save + notify it (redraws its views).
    Returns {target uuid: changed names}."""
    out = {}
    for target in targets:
        out[target.uuid] = copyGraphic(source, target, parts)
        await target.notifyReportUpdated()
    return out
