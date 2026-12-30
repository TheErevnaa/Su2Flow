"""Where a page shows a setting that is set on another page: its value and a link there."""
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QGroupBox, QVBoxLayout

from .native_pages import LINKS, PAGES, PAGE_TITLES
from .plain_names import NAMES
from .value_names import unit_text


def shown_value(session, key, scope):
    """The present value in words."""
    value = session.case.get(key, scope).value
    words = NAMES.get(key, {})
    if value is None or value in ((), [], ''):
        return 'not set'
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    def text(one):
        if hasattr(one, 'expression'):          # a user-defined output: its name
            return str(one.name)
        if isinstance(one, (int, float)):
            return repr(float(one)) if isinstance(one, float) else str(int(one))
        return str(words.get(one, one))
    return ', '.join(map(text, value)) if isinstance(value, (tuple, list)) else text(value)


def with_unit(session, key, scope):
    """The present value in words, with its unit in the unit system of the case."""
    value, unit = shown_value(session, key, scope), session.schema.get(key).unit
    if value == 'not set' or not isinstance(unit, dict):
        return value
    system = 'us' if session.case.get('SYSTEM_MEASUREMENTS', scope).value == 'US' else 'si'
    return f'{value} {unit_text(unit[system])}' if unit.get(system) else value


def rows(session, ident, scope):
    """(group, page of the setting, key) of each setting of this page that acts or is set."""
    active = session.active[scope]
    return [(title, home, key) for title, home, keys in LINKS.get(ident, ()) for key in keys
            if key in active or session.case.is_set(key, scope)]


def menu_of(page):
    return ('MENU_SETUP_' if page in ('reference_values', 'dynamic_mesh') else 'MENU_SOLUTION_') + page.upper()


def add(panel, body, scope):
    """The lines under the groups of a page. True when there is one."""
    from . import far_field
    from .optimization_pages import LinkLine, open_key
    from .page_order import calculated
    session, found = panel.document.session, False
    own = calculated(session.case, scope)       # SU2 does not take the number of the case
    column = body.layout()
    widgets = [column.itemAt(i).widget() for i in range(column.count())]
    groups = {box.title(): box for box in widgets if isinstance(box, QGroupBox)}       # a title stands on a page once
    linked = set()          # one link for all lines of a group that are set on the same page
    there = far_field.elsewhere(panel.document, scope)
    order = [title for title, _ in PAGES.get(panel.ident, ())]
    stream = [(title, 'far_field', key) for title, key in far_field.rows(panel.document, panel.ident, scope)]
    for title, home, key in stream+[row for row in rows(session, panel.ident, scope) if row[2] not in there]:
        if title not in groups:
            groups[title] = QGroupBox(title)
            QVBoxLayout(groups[title])
            later = order[order.index(title)+1:] if title in order else []
            before = next((groups[name] for name in later if name in groups), None)     # its own place on the page
            column.insertWidget(column.indexOf(before) if before else -1, groups[title])
        label = session.nav.item(key).label or key
        line = LinkLine()
        line.setObjectName('su2_link_' + key)
        line.setText(f'{escape(label)}: {"calculated by the solver" if key in own else escape(with_unit(session, key, scope))}' + (
            '' if (title, home) in linked else f' · <a href="#">Set at the boundary {escape(there[key])}</a>' if home == 'far_field' else
            f' · <a href="#">Set under {escape(PAGE_TITLES[home])}</a>'))
        if (title, home) in linked:
            line.setFocusPolicy(Qt.FocusPolicy.NoFocus)      # no link in it, so no stop of the Tab key
        linked.add((title, home))
        line.linkActivated.connect(lambda _, k=key, h=home: far_field.open_window(panel.page.window(), scope) if h == 'far_field'
                                   else open_key(panel.page.window(), k, scope, menu_of(h)))
        rest = groups[title].layout()
        rest.addRow(line) if isinstance(rest, QFormLayout) else rest.addWidget(line)
        found = True
    return found
