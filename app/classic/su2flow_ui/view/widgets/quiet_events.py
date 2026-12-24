#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Application-wide event filters that rest while a window is put together.

A filter on the application is a Python call for every event of every widget. Building one graphic editor sends about
35,000 events (style, font, parent), so two filters that only wait for the mouse took half of the opening time.
Building runs in one piece: no mouse event can arrive before it ends. Only a filter that needs nothing but mouse, wheel
and leave events may be installed here.
"""
from __future__ import annotations

from contextlib import contextmanager

import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

_filters: list = []
_depth = 0
_part = False


def install(eventFilter) -> None:
    """Install ``eventFilter`` on the application. It rests inside ``building``."""
    if eventFilter not in _filters:
        _filters.append(eventFilter)
    if not _depth:
        QApplication.instance().installEventFilter(eventFilter)


def remove(eventFilter) -> None:
    if eventFilter in _filters:
        _filters.remove(eventFilter)
    app = QApplication.instance()
    if app is not None and shiboken6.isValid(eventFilter):
        app.removeEventFilter(eventFilter)


@contextmanager
def part():
    """The next dialog made here is a part of another window from its start (``becomePart``). Turned into one when it
    is full, all its fields are styled a second time."""
    global _part
    _part = True
    try:
        yield
    finally:
        _part = False


def becomePart(dialog) -> None:
    """First line of a dialog after its base: no window of its own when made inside ``part``."""
    global _part
    if _part:
        _part = False       # a dialog it opens itself stays a dialog
        dialog.setWindowFlags(Qt.WindowType.Widget)


@contextmanager
def building(root=None):
    """The filters rest until the end of the block. ``root``: the new widget, for what the wheel guard sets on its boxes."""
    global _depth
    app = QApplication.instance()
    if app is None:
        yield
        return
    _depth += 1
    if _depth == 1:
        for one in _filters:
            if shiboken6.isValid(one):
                app.removeEventFilter(one)
    try:
        yield
    finally:
        _depth -= 1
        if not _depth:
            _filters[:] = [one for one in _filters if shiboken6.isValid(one)]
            for one in _filters:
                app.installEventFilter(one)
        if root is not None and shiboken6.isValid(root):
            from .wheel_guard import settle
            settle(root)
