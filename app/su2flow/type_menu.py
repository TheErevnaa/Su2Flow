"""The small list of boundary types beside Change Type, and the two lines of a row in the boundary list."""
import re

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtWidgets import QMenu
from su2flow_ui.view.widgets.combo_items import setComboItemEnabled

from . import boundary_choices, boundary_form as form

GROUPS = (
    ('Inlets and Outlets', ('inlet', 'supersonic_inlet', 'outlet', 'supersonic_outlet', 'farfield', 'riemann', 'giles',
                            'engine_inflow', 'engine_exhaust')),
    ('Walls', ('adiabatic_wall', 'heatflux_wall', 'isothermal_wall', 'heattransfer_wall', 'euler_wall', 'smoluchowski_maxwell')),
    ('Symmetry and Pairs', ('symmetry', 'periodic', 'actuator_disk', 'nearfield', 'fluid_interface', 'cht_interface')),
    ('Structure', ('clamped', 'normal_displacement', 'displacement', 'pressure', 'load', 'damper')),
)
NONE = 'none'           # the type "No condition set"


def groups(session, scope, current=None):
    """[(title, [(name, label)])] of the types that act in this zone."""
    left = {kind.name: boundary_choices.label(session, scope, kind.name) for kind in form.kinds(session, scope, current)}
    left.update({f.name: boundary_choices.label(session, scope, f.name) for f in boundary_choices.FIXED.values() if f.kind in left})
    found = [(title, [(name, left.pop(name)) for name in names if name in left]) for title, names in GROUPS]
    return [part for part in (*found, ('Others', [*left.items(), (NONE, 'No condition set')])) if part[1]]


def offered(session, scope, current=None):
    """[(title, [(name, label, reason)])]: the groups, and the usual walls that do not act here with the reason why."""
    from .wall_thermal import unavailable
    parts = groups(session, scope, current)
    grey = {name: (name, label, why) for name, label, why in unavailable(session, scope, {n for _, rows in parts for n, _ in rows})}
    held = {title: {name: (name, label, '') for name, label in rows} for title, rows in parts}
    for title, order in GROUPS:
        rows = {**held.get(title, {}), **{name: grey[name] for name in order if name in grey}}
        if rows:
            held[title] = {name: rows[name] for name in order if name in rows}
    return [(title, [*held[title].values()]) for title in (*(t for t, _ in GROUPS), 'Others') if title in held]


def fill(combo, session, scope, current=None):
    """The same types in the list of the window, under the same titles. "No condition set" stands there already.
    A row that cannot be chosen has no data, so nothing finds it by its name."""
    for title, kinds in offered(session, scope, current):
        kinds = [row for row in kinds if row[0] != NONE]
        if not kinds:
            continue
        combo.addItem(title)
        setComboItemEnabled(combo, combo.count()-1, False)
        for name, label, why in kinds:
            combo.addItem(label, None if why else name)
            if why:
                setComboItemEnabled(combo, combo.count()-1, False, why)


def show(page, session, scope, marker, choose, at=None):
    """The list at the button, or at the pointer after a right click. ``choose`` gets the name of the type."""
    owner, held = form.condition(session, scope, marker)
    now = (held or {}).get('kind')
    choice = boundary_choices.choice_of(session, owner, marker, held)
    menu = QMenu(page)
    menu.setObjectName('su2_type_menu')
    menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
    menu.setToolTipsVisible(True)
    for title, kinds in offered(session, owner, now):
        if menu.actions():
            menu.addSeparator()
        menu.addAction(title).setEnabled(False)         # the style does not show the title of a section
        for name, label, why in kinds:
            action = menu.addAction(label)
            action.setToolTip(why)
            if why:
                action.setEnabled(False)
                continue
            action.setData(name)
            action.setCheckable(True)
            action.setChecked(name == (choice or NONE))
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
