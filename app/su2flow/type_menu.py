"""The small list of boundary types beside Change Type, and the two lines of a row in the boundary list."""
import re

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QMenu

from . import boundary_form as form

GROUPS = (
    ('Inlets and Outlets', ('inlet', 'supersonic_inlet', 'outlet', 'supersonic_outlet', 'farfield', 'riemann', 'giles',
                            'engine_inflow', 'engine_exhaust')),
    ('Walls', ('euler_wall', 'heatflux_wall', 'isothermal_wall', 'heattransfer_wall', 'smoluchowski_maxwell')),
    ('Symmetry and Pairs', ('symmetry', 'periodic', 'actuator_disk', 'nearfield', 'fluid_interface', 'cht_interface')),
    ('Structure', ('clamped', 'normal_displacement', 'displacement', 'pressure', 'load', 'damper')),
)
NONE = 'none'           # the type "No condition set"


def groups(session, scope, current=None):
    """[(title, [(name, label)])] of the types that act in this zone."""
    left = {kind.name: kind.label for kind in form.kinds(session, scope, current)}
    found = [(title, [(name, left.pop(name)) for name in names if name in left]) for title, names in GROUPS]
    return [part for part in (*found, ('Others', [*left.items(), (NONE, 'No condition set')])) if part[1]]


def show(page, session, scope, marker, choose, at=None):
    """The list at the button, or at the pointer after a right click. ``choose`` gets the name of the type."""
    owner, held = form.condition(session, scope, marker)
    now = (held or {}).get('kind')
    menu = QMenu(page)
    menu.setObjectName('su2_type_menu')
    menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
    for title, kinds in groups(session, owner, now):
        if menu.actions():
            menu.addSeparator()
        menu.addAction(title).setEnabled(False)         # the style does not show the title of a section
        for name, label in kinds:
            action = menu.addAction(label)
            action.setData(name)
            action.setCheckable(True)
            action.setChecked(name == (now or NONE))
            action.triggered.connect(lambda _=False, name=name: choose(name))
    old = getattr(page, 'su2_types', None)
    if old is not None:
        old.deleteLater()
    page.su2_types = menu
    if at is None:
        button = page._ui.changeType
        at = button.mapToGlobal(QPoint(0, button.height()))
    menu.popup(at)
    return menu


def fit(label, text, width, lines=2):
    """As much of a line as two rows hold. A cut is at a comma, so no number is cut in half."""
    label.setWordWrap(True)
    metrics = label.fontMetrics()
    pieces = re.split(r'(?<=,) |(?= · )', text)
    for count in range(len(pieces), 0, -1):
        part = ''.join(p if p.startswith(' ') or not i else ' '+p for i, p in enumerate(pieces[:count]))
        part = part if count == len(pieces) else part.rstrip(',')+' …'
        if count == 1 or metrics.boundingRect(QRect(0, 0, max(width, 40), 10000), Qt.TextFlag.TextWordWrap, part).height() \
                <= lines*metrics.lineSpacing():
            label.setText(part)
            return part
    return ''
