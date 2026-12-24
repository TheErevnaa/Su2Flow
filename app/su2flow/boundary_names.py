"""Plain names for SU2's boundary settings in texts of the window.

Messages are raised with the names of the settings, because the API and the log pass them on as they are.
The window shows them through ``shown``: 'Use MARKER_FAR.' reads 'Use Far-field.' there.
"""
from functools import lru_cache
import re

# A name before '=' is a line of a file and stays.
KEY=re.compile(r'\b(?:MARKER_[A-Z][A-Z_]*|DV_MARKER|GEO_MARKER)\b(?!\s*=)')


@lru_cache(maxsize=None)
def label(key):
    """The name on the pages, or the key when no page has it."""
    from .boundary_form import KIND_BY_NAME
    for kind in KIND_BY_NAME.values():
        if kind.key==key:
            return kind.label
    from .generator_overlay import tables
    try:
        return tables()[1].item(key).label or key
    except KeyError:
        return key


def shown(text):
    """``text`` or an exception as the window shows it."""
    text=str(text)
    return KEY.sub(lambda m:label(m[0]),text) if 'MARKER' in text else text
