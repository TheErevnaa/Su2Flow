"""The SU2 entries of the File menu stand above the line before Exit, so Exit stays last."""
from PySide6.QtGui import QAction


def add(window, text, callback):
    menu = window._ui.menuFile
    action = QAction(text, menu)
    action.triggered.connect(lambda _=False: callback())
    actions = menu.actions()
    at = actions.index(window._ui.actionExit)
    if at and actions[at-1].isSeparator():
        at -= 1
    menu.insertAction(actions[at], action)
    return action
