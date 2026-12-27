"""Messages name a setting as it stands on its page, and a choice by its words.

Messages are raised with the SU2 names, because the API and the log pass them on as they are. The window
shows them through boundary_names.shown, which ends here.
"""
from functools import lru_cache
import re

from .native_pages import PAGES, WINDOWS
from .plain_names import NAMES
from .words import plain as on_off

TITLES = {
    'run_conditions': 'Solution > Run Conditions', 'reference_values': 'Setup > Reference Values',
    'numerical_conditions': 'Solution > Numerical Conditions', 'initialization': 'Solution > Initialization',
    'zone_conditions': 'Setup > Zone Conditions', 'dynamic_mesh': 'Setup > Dynamic Mesh',
    'multi_region_coupling': 'Setup > Multizone Coupling', 'monitors': 'Solution > Monitors',
    'function_objects': 'Solution > Custom Outputs', 'expressions': 'Solution > Expressions',
}
# A word of capitals with an underscore. One before '=' or after it belongs to a line of a file and stays.
WORD = re.compile(r'\b[A-Z][A-Za-z0-9]*(?:[_-][A-Z0-9a-z]+)*_[A-Z0-9a-z_-]*[A-Z0-9a-z]\b(?!\s*=)')
# References to the sources of SU2 and names of its functions help no user.
SOURCE = re.compile(r'\s*\((?:[A-Za-z0-9]+\.(?:cpp|hpp|inl)[ 0-9,\-]*|(?:is|has)_[a-z_]+)\)')


@lru_cache(maxsize=None)
def _choices():
    return {value: text for names in NAMES.values() for value, text in names.items() if '_' in value}


@lru_cache(maxsize=None)
def place_of(key, scope='master'):
    """'Solution > Numerical Conditions > CFL number', the label alone for a setting without a page,
    or None when ``key`` is no setting."""
    from .generator_overlay import tables
    try:
        label = tables()[1].item(key).label or key
    except KeyError:
        return None
    where = next((TITLES[page] for page, groups in PAGES.items()
                  if any(key in keys for _, keys in groups)), None)
    if where is None:
        where = next((f'{TITLES[page]} > {title}' for page, title, groups in WINDOWS.values()
                      if any(key in keys for _, keys in groups)), None)
    text = f'{where} > {label}' if where else label
    return text if scope == 'master' else f'{text} ({scope})'


# 'KEY= VALUE' inside a sentence. At the start of a line it is a line of a file.
SETTING = re.compile(r'(?<=[^\n] )\b([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*) ?= ?([A-Z][A-Z0-9_-]*[A-Z0-9]|[0-9]+)\b')


def _setting(match):
    key, value = match[1], match[2]
    place = place_of(key)
    if place is None:
        return match[0]
    return f'{place}: {NAMES.get(key, {}).get(value, {"YES": "On", "NO": "Off"}.get(value, value.capitalize()))}'


TIP_LINE = re.compile(r'\nSU2 names?: [^\n]*\Z')


def words(text, markers):
    """``text`` with every SU2 name replaced. ``markers`` names the boundary settings."""
    line = TIP_LINE.search(text)       # the last line of a tip keeps the SU2 name
    if line:
        return words(text[:line.start()], markers) + line[0]
    from .generator_overlay import plain
    text = plain(on_off(SETTING.sub(_setting, SOURCE.sub('', text))))

    def word(match):
        found = match[0]
        if text[:match.start()].rstrip().endswith(('=', 'history field')):    # a line of a file, or a history name
            return found
        if found.startswith(('MARKER_', 'DV_MARKER', 'GEO_MARKER')):
            return markers(found)
        return place_of(found) or _choices().get(found, found)

    return WORD.sub(word, text)
