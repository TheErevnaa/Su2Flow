#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The screen a widget is on, asked in a way that does not end the screen.

``QWidget.screen()`` of PySide makes the screen object a child of the widget. When Python then collects a closed
dialog, the screen goes with it and the next dialog that asks for its size ends the program (heap corruption).
"""
from PySide6.QtGui import QGuiApplication


def screenOf(widget=None):
    """The QScreen under the middle of ``widget``; a dialog that is not shown yet takes that of its parent."""
    while widget is not None and not widget.isVisible() and widget.parentWidget() is not None:
        widget = widget.parentWidget()
    found = None
    if widget is not None and widget.isVisible():
        found = QGuiApplication.screenAt(widget.mapToGlobal(widget.rect().center()))
    return found or QGuiApplication.primaryScreen()
