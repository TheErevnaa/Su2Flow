# -*- coding: utf-8 -*-
"""One property table of a material, read from a CSV file."""
from __future__ import annotations

from ..errors import FieldError, ValidationFailed
from .vocabulary import refusal


def _table_json(t) -> dict:
    return {'pLow': t.pLow, 'pHigh': t.pHigh, 'TLow': t.TLow, 'THigh': t.THigh, 'values': [list(r) for r in t.values]}


def _read_text(path) -> str:
    """As the group reads a file (a .gz file is unpacked)."""
    import gzip
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, 'rt', encoding='utf-8', errors='replace') as f:
        return f.read()


def read_table(key, path) -> dict:
    """One table of the Tabulated Properties group from a CSV file (Import Table)."""
    from su2flow_ui.base.material import tabulated
    prop = next((p for p in tabulated.TABLE_PROPERTIES if p.key == key), None)
    if prop is None:
        raise ValidationFailed(errors=[FieldError('key', 'not_a_choice', f'one of {list(tabulated.TABLE_KEYS)}')])
    try:
        return _table_json(tabulated.parseCsv(_read_text(path), prop))
    except (OSError, tabulated.TableError) as ex:
        raise refusal('path', 'refused', str(ex), cause=ex)
