"""The Expressions page on the loaded SU2 solution.

Names already resolve to the loaded solution (see result_expressions.install). This adds what the
user reads: the field names, the reason of a refusal, and Add as a field, which adds the expression as
a field of the loaded solution.
"""
from functools import wraps
import re

from PySide6.QtCore import QStringListModel, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QCompleter

from . import result_expressions as rx, result_expressions_field as shown

MATERIALIZE_TIP = ("Adds the selected expression as a field of the loaded solution, so graphics, plots and reports "
                   'can use it. It is computed for every loaded time. No file is written and its unit is unknown.')
REMOVE = 'Remove from Results'
_WORD = re.compile(r'[A-Za-z_][A-Za-z0-9_]*$')


def field_names(frame, region=''):
    """(names a formula can use with their kind, names that are not plain identifiers)."""
    try:
        fields = frame.fields(region)
    except ValueError:
        return {}, []
    usable = {name: ('vector' if array.GetNumberOfComponents() > 1 else 'scalar')+f', {place}s'
              for name, (array, place) in sorted(fields.items()) if name.isidentifier() and name.isascii()}
    return usable, sorted(set(fields)-set(usable))


def field_tip(frame, region=''):
    usable, other = field_names(frame, region)
    if not usable and not other:
        return rx.NO_FIELDS
    lines = ['Fields of the loaded result (Ctrl+Space lists them):',
             *(f'{name} ({kind})' for name, kind in usable.items())]
    if other:
        lines.append('Not usable in a formula because of their names: '+', '.join(other))
    return '\n'.join(lines)


class FieldCompleter(QCompleter):
    """Completes the word before the cursor and leaves the rest of the formula alone."""

    def __init__(self, box):
        super().__init__(QStringListModel(box), box)
        self.box, self._base = box, ('', 0)
        self.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        box.setCompleter(self)
        self.activated.connect(self._placed)
        shortcut = QShortcut(QKeySequence('Ctrl+Space'), box)
        shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        shortcut.activated.connect(self.offer)

    def splitPath(self, path):
        cursor = self.box.cursorPosition() if path == self.box.text() else len(path)
        self._base = path, cursor
        word = _WORD.search(path[:cursor])
        return [word.group() if word else '\0']     # no word, no popup while typing operators

    def pathFromIndex(self, index):
        text, cursor = self._base
        word = _WORD.search(text[:cursor])
        return text[:word.start() if word else cursor]+index.data()+text[cursor:]

    def _placed(self, text):
        base, cursor = self._base
        QTimer.singleShot(0, self.box, lambda: self.box.setCursorPosition(len(text)-len(base)+cursor))

    def offer(self):
        """All names, whatever stands before the cursor."""
        self._base = self.box.text(), self.box.cursorPosition()
        word = _WORD.search(self._base[0][:self._base[1]])
        base = self._base
        self.setCompletionPrefix(self._base[0])
        if word is None or not self.completionCount():
            self.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self._base = base
        self.complete()
        self.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)


def _dialog(cls):
    init, revalidate = cls.__init__, cls._revalidate

    @wraps(init)
    def setup(self, *args, **kwargs):
        # One frame for the life of the dialog. Units are then looked up once, not for every key.
        window = rx.su2_window()
        self._su2_frame = rx._frame(window, False) if window is not None else None
        init(self, *args, **kwargs)
        if self._su2_frame is None:
            return
        self._su2_completer = FieldCompleter(self.expression)
        self.region.textChanged.connect(lambda *_: _list_fields(self))
        _list_fields(self)

    @wraps(revalidate)
    def check(self, *args):
        if self._su2_frame is None:
            return revalidate(self)
        with rx.using(self._su2_frame):
            return revalidate(self)
    cls.__init__, cls._revalidate = setup, check


def _list_fields(dialog):
    region = dialog.region.text().strip()
    dialog._su2_completer.model().setStringList(list(field_names(dialog._su2_frame, region)[0]))
    dialog.expression.setToolTip(field_tip(dialog._su2_frame, region))


def _selected(page):
    return page.selected()


def _say(page, text, colour):
    page.showStatus(text, colour)


def materialize(page):
    """The Add as a field button for a loaded SU2 solution."""
    from su2flow_ui.view.theming import status_colors
    expression = _selected(page)
    if expression is None:
        _say(page, 'Select an expression to add as a field.', status_colors.danger())
        return None
    try:
        row = shown.show(rx.su2_window(), expression.uuid)
    except Exception as exc:    # noqa: BLE001 - shown to the user
        _say(page, f'✗ {exc}', status_colors.danger())
        return None
    text = f"✓ {row['field']} is a field in Results at every loaded time. Unit unknown. No file was written."
    bad, total = shown.not_finite(rx.su2_window(), row['expression_id'])
    if bad:
        text += f' {bad} of {total} values are not finite numbers (for example from a division by zero).'
    _say(page, text, status_colors.warning() if bad else status_colors.success())
    return row


def remove(page):
    from su2flow_ui.view.theming import status_colors
    expression = _selected(page)
    if expression is None:
        return
    try:
        shown.hide(rx.su2_window(), expression.uuid)
    except Exception as exc:    # noqa: BLE001 - shown to the user
        _say(page, f'✗ {exc}', status_colors.danger())
        return
    _say(page, f'{expression.name} was removed from Results. The expression is kept.', status_colors.muted())


def _page(cls):
    init, load = cls.__init__, cls._load

    @wraps(init)
    def setup(self, *args, **kwargs):
        init(self, *args, **kwargs)
        if rx.su2_window() is None:
            return
        self._materialize.setToolTip(MATERIALIZE_TIP)
        action = self._su2_remove = QAction(REMOVE, self._list)
        action.triggered.connect(lambda: remove(self))
        self._list.addAction(action)
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)

    @wraps(load)
    def reload(self):
        load(self)
        _follow(self)
    cls.__init__, cls._load = setup, reload


def _follow(page):
    """After a record changed: update the shown fields and name those that no longer work."""
    window = rx.su2_window()
    if window is None or not shown._state(window).ids:
        return
    shown.follow(window)
    problems = [row['problem'] for row in shown.shown(window) if row['problem']]
    if problems and getattr(page, '_materializeStatus', None) is not None:
        from su2flow_ui.view.theming import status_colors
        _say(page, '⚠ Not shown in Results: '+' '.join(problems), status_colors.warning())


def _functions(cls):
    load = cls.load

    @wraps(load)
    def reload(self, *args, **kwargs):
        load(self, *args, **kwargs)
        window = rx.su2_window()
        if window is not None:
            shown.follow(window)
    cls.load = reload


def _refusals():
    from su2flow_ui.commands.expressions import rules
    from su2flow_ui.view.solution.expressions import function_editor
    original = rules.describe_refusal

    @wraps(original)
    def describe(exc):
        window = rx.su2_window()
        text = original(exc)
        return text if window is None else rx.explain(text, not isinstance(rx._frame(window, False), rx._Unloaded))
    rules.describe_refusal = function_editor.describe_refusal = describe


def install():
    from su2flow_ui.view.solution.expressions import expressions_page, function_editor
    if getattr(expressions_page.ExpressionDialog, '_su2_fields', False):
        return
    rx.install()
    _refusals()
    _dialog(expressions_page.ExpressionDialog)
    _page(expressions_page.ExpressionsPage)
    _functions(function_editor.FunctionsGroup)
    expressions_page.ExpressionDialog._su2_fields = True
