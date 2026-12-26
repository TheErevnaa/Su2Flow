"""Ctrl+Z and Ctrl+Y for the SU2 edits, with entries that name what they take back.

A text box keeps both keys for its own typed text: Qt gives them to the box before the menu."""
from PySide6.QtCore import QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QMessageBox

from .boundary_names import shown


def changed_keys(first, second):
    """(scope, key) of every setting that differs between two states of a case."""
    def values(case, scope):
        if scope not in case.scopes():
            return {}
        return {key: case.get(key, scope).raw for key in case.keys(scope) if case.is_set(key, scope)}
    found = []
    for scope in dict.fromkeys((*first.scopes(), *second.scopes())):
        a, b = values(first, scope), values(second, scope)
        found.extend((scope, key) for key in dict.fromkeys((*a, *b)) if a.get(key) != b.get(key))
    return found


def title(session, key):
    item, spec = session.nav.item(key), session.schema.get(key)
    return (getattr(item, 'label', None) or getattr(spec, 'label', None) or key).rstrip(' :')


def entry(session, redo=False):
    """Text of the Undo or Redo entry."""
    word = 'Redo' if redo else 'Undo'
    stack = session.redo_stack if redo else session.undo_stack
    if not stack:
        return word + ' edit'
    keys = list(dict.fromkeys(key for _, key in changed_keys(session.case, stack[-1])))
    if not keys:
        return word + ' edit'
    text = f'{word}: {title(session, keys[0])}'
    if len(keys) > 1:
        text += f' and {len(keys) - 1} more'
    return text.replace('&', '&&')


def may_step(window, document):
    """Ask what becomes of a value that is not applied yet. True when Undo or Redo can go on."""
    if not document.pending:
        return True
    box = QMessageBox(window)
    box.setWindowTitle('Value not applied')
    box.setText('A value is not applied yet. What should happen to it?')
    apply = box.addButton('Apply it', QMessageBox.AcceptRole)
    drop = box.addButton('Discard it and go on', QMessageBox.DestructiveRole)
    box.addButton(QMessageBox.Cancel)
    box.setDefaultButton(QMessageBox.Cancel)
    box.exec()
    chosen = box.clickedButton()
    box.deleteLater()
    if chosen is apply:
        try:
            document.current()
        except Exception as exc:
            QMessageBox.warning(window, 'Case settings', shown(exc))
    elif chosen is drop:
        document.pending.clear()
        document.refresh()
        return True
    return False


def bind(window, undo, redo):
    """Give both actions their keys and keep their names and grey state up to date after each edit."""
    undo.setShortcut(QKeySequence('Ctrl+Z'))
    redo.setShortcut(QKeySequence('Ctrl+Y'))
    seen = [None]

    def update(force=False):
        document = getattr(window, 'su2_document', None)
        session = getattr(document, 'session', None)
        if session is None:
            undo.setEnabled(False)
            redo.setEnabled(False)
            return
        mark = (id(session), len(session.events), len(session.undo_stack), len(session.redo_stack))
        if mark == seen[0] and not force:
            return
        seen[0] = mark
        for action, again in ((undo, False), (redo, True)):
            action.setText(shown(entry(session, again)))
            action.setEnabled(bool(session.redo_stack if again else session.undo_stack))

    timer = QTimer(window)
    timer.timeout.connect(update)
    timer.start(300)
    return update
