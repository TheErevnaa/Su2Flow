"""The units in the hint of a box: the ones its own label names, else the ones of the open case.

The texts of box_hints.py say 'in m' or 'in K or R'. A label follows the unit system of the case, so its hint does too.
"""
import re

from PySide6.QtWidgets import QFormLayout, QGroupBox, QLabel

LENGTHS = ('m', 'mm', 'cm', 'µm', 'um', 'ft', 'in', 'yd')
BRACKET = re.compile(r'[(\[]([^()\[\]]+)[)\]]\s*$')
IN_M = re.compile(r'\bin m(?![\w^²³/·*])')
PAIRS = (('K', 'R'), ('Pa', 'psf'), ('m/s', 'ft/s'), ('kg/m^3', 'slug/ft^3'), ('m', 'ft'), ('m^2', 'in^2'))
VALUES = (('288 K', '519 R'), ('101325 Pa', '2116 psf'))        # examples in the hints
SCALE = ('0.001 turns millimetres into metres', '0.03937 turns millimeters into inches')


def bracket(text):
    found = BRACKET.search((text or '').strip().rstrip(':'))
    return found.group(1).strip().replace('²', '^2').replace('³', '^3').replace('·', '*') if found else ''


def label_unit(box):
    """The unit that stands in brackets in the name of the box, its row label or the title of its group, or ''."""
    found = bracket(box.accessibleName())
    node = box
    while not found and node.parentWidget() is not None and not node.isWindow():
        parent = node.parentWidget()
        form = parent.layout()
        label = form.labelForField(node) if isinstance(form, QFormLayout) else None
        if isinstance(label, QLabel):
            found = bracket(label.text())
        if not found and isinstance(parent, QGroupBox):
            found = bracket(parent.title())
        node = parent
    return found


def _shown_unit(box):
    """The length unit that a panel with its own choice of unit shows (the section panel), or ''."""
    node = box.parentWidget()
    while node is not None:
        if hasattr(node, '_unitBox') and getattr(node, '_unit', None) in LENGTHS:
            return node._unit
        node = node.parentWidget()
    return ''


def _window():
    try:
        from su2flow_ui.app import app
        return app.window
    except (ImportError, AttributeError):
        return None


def _case_us(window):
    case = getattr(getattr(getattr(window, 'su2_document', None), 'session', None), 'case', None)
    return case is not None and case.get('SYSTEM_MEASUREMENTS').value == 'US'


def _one(text, si, us, wanted):
    """'K or R' as the member that the label shows. 'in' stands before the pair and stays."""
    return re.sub(rf'(?<![\w^/]){re.escape(si)} or {re.escape(us)}(?![\w^/])', us if wanted == 'us' else si, text)


def fit(box, text):
    """``text`` with the units of this box. The hint of a box whose unit nobody knows stays as it is."""
    unit = label_unit(box)
    for si, us in PAIRS:
        if unit in (si, us):
            text = _one(text, si, us, 'us' if unit == us else 'si')
    if unit in ('R', 'psf'):
        for si, us in VALUES:
            text = text.replace(si, us)
    if SCALE[0] in text and _case_us(_window()):
        text = text.replace(*SCALE)
    if IN_M.search(text):
        length = unit if unit in LENGTHS else _shown_unit(box)
        if not length and not unit:
            length = canvas()
        if length and length != 'm':
            text = IN_M.sub('in ' + length, text)
    if ' in m/s' in text and (unit == 'ft/s' or not unit and canvas() != 'm'):
        text = text.replace(' in m/s', ' in ft/s')
    return text


def canvas():
    """The unit of the coordinates in the view: m, ft or in."""
    window = _window()
    if window is None or getattr(window, 'su2_document', None) is None:
        return 'm'
    from .length_labels import unit
    try:
        return unit(window)
    except (AttributeError, KeyError, ValueError):
        return 'm'
