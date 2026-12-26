"""Where a page shows a setting that is set on another page: its value and a link there."""
from html import escape

from PySide6.QtWidgets import QFormLayout, QGroupBox, QVBoxLayout

from .native_pages import LINKS, PAGE_TITLES
from .plain_names import NAMES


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


def rows(session, ident, scope):
    """(group, page of the setting, key) of each setting of this page that acts or is set."""
    active = session.active[scope]
    return [(title, home, key) for title, home, keys in LINKS.get(ident, ()) for key in keys
            if key in active or session.case.is_set(key, scope)]


def menu_of(page):
    return ('MENU_SETUP_' if page in ('reference_values', 'dynamic_mesh') else 'MENU_SOLUTION_') + page.upper()


def add(panel, body, scope):
    """The lines under the groups of a page. True when there is one."""
    from .optimization_pages import LinkLine, open_key
    session, found = panel.document.session, False
    column = body.layout()
    widgets = [column.itemAt(i).widget() for i in range(column.count())]
    groups = {box.title(): box for box in widgets if isinstance(box, QGroupBox)}       # a title stands on a page once
    for title, home, key in rows(session, panel.ident, scope):
        if title not in groups:
            groups[title] = QGroupBox(title)
            QVBoxLayout(groups[title])
            column.addWidget(groups[title])
        label = session.nav.item(key).label or key
        line = LinkLine()
        line.setObjectName('su2_link_' + key)
        line.setText(f'{escape(label)}: {escape(shown_value(session, key, scope))} · '
                     f'<a href="#">Set under {escape(PAGE_TITLES[home])}</a>')
        line.linkActivated.connect(lambda _, k=key, h=home: open_key(panel.page.window(), k, scope, menu_of(h)))
        rest = groups[title].layout()
        rest.addRow(line) if isinstance(rest, QFormLayout) else rest.addWidget(line)
        found = True
    return found
