"""Unsaved work is a dot before the project name in the title; a saved project says when (A43)."""
import logging
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel

DOT = '\u25cf '
SEPARATOR = ' \u2014 '


def settings_of(data):
    """The saved state without the field the view shows: looking is not a change."""
    if data is None:
        return None
    records, mesh, solution, display, source = data
    if isinstance(display, dict):
        display = {k: v for k, v in display.items() if k not in ('point', 'cell')} or None
    else:
        display = None
    return records, mesh, solution, display, source


def titled(title, modified):
    head, separator, name = title.partition(SEPARATOR)
    if not separator:
        return title
    name = name.removeprefix(DOT)
    return head + separator + (DOT if modified else '') + name


def refresh(window):
    project = getattr(window, '_project', None)
    try:
        modified = bool(project is not None and project.isModified)
    except Exception:       # noqa: BLE001 - a project being closed
        logging.getLogger(__name__).debug('no saved mark', exc_info=True)
        return
    title = titled(window.windowTitle(), modified)
    if title != window.windowTitle():
        window.setWindowTitle(title)
    at = getattr(window, 'su2_saved_at', '')
    if modified:
        window.su2_saved_at = at = ''
    window.su2_saved_label.setText(f'Saved {at}' if at else '')


def saved(window):
    if hasattr(window, 'su2_saved_label'):
        window.su2_saved_at = time.strftime('%H:%M')
        refresh(window)


def attach(window):
    window.su2_saved_label = QLabel()
    window.statusBar().addPermanentWidget(window.su2_saved_label)
    timer = window.su2_saved_timer = QTimer(window)
    timer.timeout.connect(lambda: refresh(window))
    timer.start(1500)
