#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""FF-0805: the colour-map rules one graphic's options apply to a lookup table,
shared by the surface path (graphic_view._updateLookupTable,
display_control._applyScalarInterpolationMode).

The rules read ``graphic.renderOptions`` and ``graphic.clipToRange`` (the
document the editor writes through results.graphic_edit.apply):

* log scale (``colormap.log``) only on a strictly positive range;
* above / below colours (``colormap.aboveColor`` / ``colormap.belowColor``)
  and their switches (``colormap.useAbove`` / ``colormap.useBelow``, both on
  with ``clipToRange``);
* banded (``colormap.banded``): the mapper does not interpolate scalars
  before mapping, so each table value is a flat band;
* the locked range (``colormap.lockedRange``), the imported control points
  (``colormap.imported``), reverse / centre / opacity / NaN colour
  (colormap_options.applyLookupTableOptions) and the legend box
  (colormap_options.applyScalarBarOptions).
"""
from __future__ import annotations

import logging

from PySide6.QtGui import QColor

from su2flow_ui.base.graphic import props_xml as _props
from su2flow_ui.base.render import colormap_options as O

logger = logging.getLogger(__name__)

TRANSPARENT = '#00000000'


def logScaleOn(options, lo) -> bool:
    """Log10 colouring is applied only when asked for and the range is above 0."""
    return _props.getBool(options, 'colormap.log') and lo is not None and lo > 0


def applyLogScale(lut, options, lo) -> None:
    if logScaleOn(options, lo):
        lut.SetScaleToLog10()
    else:
        lut.SetScaleToLinear()


def rgba(options, key, default=TRANSPARENT) -> tuple:
    color = QColor(_props.getStr(options, key, default))
    if not color.isValid():
        color = QColor(default)
    return color.getRgbF()


def outOfRangeSwitches(graphic) -> tuple[bool, bool]:
    """(use the above colour, use the below colour); clip to range turns both on."""
    options = graphic.renderOptions
    clip = bool(graphic.clipToRange)
    return (clip or _props.getBool(options, 'colormap.useAbove'),
            clip or _props.getBool(options, 'colormap.useBelow'))


def applyOutOfRange(lut, graphic) -> None:
    options = graphic.renderOptions
    lut.SetAboveRangeColor(*rgba(options, 'colormap.aboveColor'))
    lut.SetBelowRangeColor(*rgba(options, 'colormap.belowColor'))
    useAbove, useBelow = outOfRangeSwitches(graphic)
    lut.SetUseAboveRangeColor(1 if useAbove else 0)
    lut.SetUseBelowRangeColor(1 if useBelow else 0)


def bandedOn(options) -> bool:
    return _props.getBool(options, 'colormap.banded')


def applyBanded(mapper, options) -> None:
    if mapper is None:
        return
    if bandedOn(options):
        mapper.InterpolateScalarsBeforeMappingOff()
    else:
        mapper.InterpolateScalarsBeforeMappingOn()


def lockedRange(graphic):
    """The locked range (lo, hi), or None (CMAP-05; a custom range wins)."""
    if graphic.useCustomRange:
        return None
    return O.parseRange((graphic.renderOptions or {}).get(O.LOCKED_RANGE))
