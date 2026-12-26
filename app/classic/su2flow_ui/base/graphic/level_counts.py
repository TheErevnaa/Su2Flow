"""The number of levels of a contour graphic: one for each use of a contour mode.

Filled uses the graphic's own number of colours. Lines, Banded and Filled + lines use ``contour.bands`` of the
surfaces and start at ``LINE_LEVELS``.
"""
from __future__ import annotations

LINE_LEVELS = 10
LINE_MODES = ('lines', 'banded', 'both')


def _items(graphic) -> list:
    return list((getattr(graphic, 'displayItems', None) or {}).values())


def _properties(item) -> dict:
    if not isinstance(getattr(item, 'properties', None), dict):
        item.properties = {}
    return item.properties


def shown(graphic, mode) -> int:
    """The number the box shows for ``mode``."""
    colours = int(getattr(graphic, 'numberOfLevels', 256))
    if mode not in LINE_MODES:
        return colours
    items = _items(graphic)
    props = _properties(items[0]) if items else {}
    stored = str(props.get('contour.bands') or '')
    # An older project stored a copy of the number of colours beside a filled graphic: that is not a choice.
    if stored.isdigit() and (props.get('contour.mode', '') in LINE_MODES or int(stored) != colours):
        return int(stored)
    return LINE_LEVELS


def store(graphic, mode, number) -> None:
    """Keep ``number`` for ``mode``. Call it before the new mode is written into the surfaces."""
    colours = str(getattr(graphic, 'numberOfLevels', 256))
    for item in _items(graphic):
        props = _properties(item)
        if mode in LINE_MODES:
            props['contour.bands'] = str(int(number))
        elif props.get('contour.mode', '') not in LINE_MODES and str(props.get('contour.bands')) == colours:
            del props['contour.bands']
    if mode not in LINE_MODES:
        graphic.numberOfLevels = int(number)
