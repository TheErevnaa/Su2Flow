# -*- coding: utf-8 -*-
"""Units of the Surface / Volume / Point report dialogs: the computed table names them."""
from __future__ import annotations

import re


def resultUnit(result, row: int = 0) -> str:
    """The unit of a report value: its column's, else the one in the row label ('F drag [N]')."""
    units = list(getattr(result, 'units', None) or ())
    unit = str(units[1] or '') if len(units) > 1 else ''
    if not unit and result.rows:
        found = re.search(r'\[([^\]]+)\]\s*$', str(result.rows[row][0]))
        unit = found[1] if found else ''
    return '' if unit == '-' else unit


def withUnit(text: str, unit: str) -> str:
    """'1.234 Pa'; the text alone without a unit."""
    return f'{text} {unit}' if unit and text else text
