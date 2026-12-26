"""The title of a colour legend: typed by a person, or automatic. Only a typed title is stored.

An automatic title is the name of a field. A stored title that is the name of any field was left behind by a change of
the field; it is read as automatic, so a project that holds one shows the right name again.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

KEY = 'colormap.title'


def automatic(graphic) -> str:
    return getattr(graphic, 'fieldDisplayName', '') or ''


def _fieldTitles() -> set:
    from su2flow_ui.base.constants import FieldType
    from su2flow_ui.base.field import VECTOR_COMPONENT_TEXTS
    from su2flow_ui.base.graphic.graphic_fields import graphicFields
    out = set()
    try:
        for field in graphicFields():
            out.add(field.text)
            if field.type == FieldType.VECTOR:
                out.update(f'{field.text} ({part})' for part in VECTOR_COMPONENT_TEXTS.values())
    except Exception:       # noqa: BLE001 - no case is open: only the own name is known
        logger.debug('field names not read', exc_info=True)
    return out


def isAutomatic(graphic, text) -> bool:
    text = str(text or '').strip()
    if not text or text == automatic(graphic):
        return True
    default = getattr(graphic, 'getDefaultFieldDisplayName', None)
    return bool(default and text == default()) or text in _fieldTitles()


def typed(graphic) -> str:
    """The title a person typed, '' for an automatic one."""
    text = str((getattr(graphic, 'renderOptions', None) or {}).get(KEY, '') or '').strip()
    return '' if isAutomatic(graphic, text) else text


def titleOf(graphic) -> str:
    return typed(graphic) or automatic(graphic)


def legendTitle(graphic, text, shownBefore=None) -> str:
    """What is stored for the ``text`` of a title box: '' for an automatic title. ``shownBefore`` is the automatic
    title that stood in the box when it was filled; None when a typed one stood there or nothing is known."""
    text = str(text or '').strip()
    return '' if text == shownBefore or isAutomatic(graphic, text) else text


def store(graphic, text, shownBefore=None) -> None:
    title = legendTitle(graphic, text, shownBefore)
    if title:
        graphic.renderOptions[KEY] = title
    else:
        graphic.renderOptions.pop(KEY, None)


def fill(box, graphic) -> None:
    """Put the title into a text box and remember on it whether it was automatic."""
    box.setText(titleOf(graphic))
    box._automaticTitle = None if typed(graphic) else box.text().strip()


def boxText(box, graphic) -> str:
    """What the box asks to store: '' when it still shows the automatic title it was filled with."""
    return legendTitle(graphic, box.text(), getattr(box, '_automaticTitle', None))
