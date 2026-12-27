"""Names are chosen from the list window of the shell (search box, chosen names on the right). Typing stays possible."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QLineEdit, QMessageBox

from .output_choices import Names

LOAD_MESH = 'Load the mesh to choose.'
MONITORED = ('CONV_FIELD', 'CONV_WINDOW_FIELD')
ARROW_MARGIN = 0.17                 # of the icon on each side


def monitored(case, scope, key='CONV_FIELD'):
    """The single history fields of this case. Groups and counters cannot be monitored. In a time-dependent run the
    box of CONV_WINDOW_FIELD offers the time averages first."""
    from . import output_choices as out
    from .monitor_options import timed
    groups = {*out.RESIDUAL_GROUPS, *out.HISTORY_GROUPS, 'ITER', 'INNER_ITER', 'TIME_ITER', 'OUTER_ITER'}
    fields = {name: text for name, text in out.suggestions(case, scope, 'HISTORY_OUTPUT').items() if name not in groups}
    named = out.named(case, scope, fields, groups=False)
    if key != 'CONV_WINDOW_FIELD' or not timed(case, scope):
        return named
    averages = {'TAVG_' + name: 'Time average: ' + fields[name] for name in out.coefficients(fields)}
    result = out.Names({**averages, **fields})
    result.also, result.lacking = named.also, named.lacking
    return result


def unknown(name, choices):
    """The note at a box, or ''. Own names stay possible."""
    name = str(name).strip()
    if not name or not choices or name in choices or name in getattr(choices, 'also', ()):
        return ''
    if name in getattr(choices, 'lacking', ()):
        return choices.lacking[name]
    return f'{name} is not in the list for this case. Check the spelling.'


def choose(parent, title, choices, chosen=()):
    """The chosen names, or None when the window was closed without OK."""
    from su2flow_ui.base.selector_item import SelectorItem
    from su2flow_ui.view.widgets.multi_selector_dialog import MultiSelectorDialog
    items = [SelectorItem(name, f'{name} {text}', name) for name, text in choices.items()]
    dialog = MultiSelectorDialog(parent, title, items, [name for name in chosen if name in choices],
                                 single=getattr(choices, 'single', False),
                                 heading=getattr(choices, 'heading', '') or 'Available')
    for at, text in enumerate(choices.values()):
        dialog._ui.list.item(at).setToolTip(text)
    try:
        return dialog.selectedItems() if dialog.exec() else None
    finally:
        dialog.deleteLater()


def arrow():
    """The arrow of a box, as small as the arrow of the drop-down lists."""
    from widgets.themed_icon import PaintedIconEngine, load_themed_icon
    full = load_themed_icon(':/icons/chevron-down-outline.svg')

    def draw(painter, rect, mode, state):
        dx, dy = rect.width() * ARROW_MARGIN, rect.height() * ARROW_MARGIN
        full.paint(painter, rect.adjusted(dx, dy, -dx, -dy).toRect())
    return QIcon(PaintedIconEngine(draw))


def offer(field, choices, title, empty=LOAD_MESH, more=None):
    """An arrow in the box that opens the list. ``more`` takes the names after the first. Without it the window
    takes one name, which replaces the value."""
    button = field.addAction(arrow(), QLineEdit.TrailingPosition)
    button.setText(title)
    button.setToolTip(title + ' (Ctrl+Space)')
    button.setShortcut('Ctrl+Space')
    button.setShortcutContext(Qt.WidgetShortcut)

    def pick():
        if not choices:
            QMessageBox.information(field, title, empty)
            return
        listed = Names(choices)
        listed.single = more is None
        listed.heading = 'Boundaries of the mesh' if 'boundary' in title else ''
        names = choose(field.window(), title, listed, [field.text().strip()])
        if not names:
            return
        first = field.text().strip() if field.text().strip() in names else names[0]
        field.selectAll()
        field.insert(first)             # as typed, so the editor takes it over
        field.setFocus()
        rest = [name for name in names if name != first]
        if rest and more:
            more(rest)
    button.triggered.connect(pick)
    return button


def offer_fields(field):
    """Colour By of vectors: the point fields of the loaded result, and 'fixed' for the colour of the item."""
    from su2flow_ui.app import app
    menu = getattr(app.window, 'su2_fields', None)
    names = [a.text() for a in menu.actions() if a.isEnabled() and a.text() != 'Clear field'] if menu else []
    choices = dict.fromkeys(names, '')
    if choices:
        choices['fixed'] = 'The colour of the item'
    return offer(field, choices, 'Choose the field to colour by', empty='Load a result to choose.')
