#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The Tab key order of a window put together from its holders down.

Qt appends the fields of a widget to the order when the widget enters a window. A page filled first and put into its
window afterwards so follows all fields already there. A page put into the window empty needs ``last`` for the same
order, because its fields may come from another part of the window and then keep their old place."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget


def kept(widget):
    """``widget``, owned by its real parent again.

    PySide makes a widget that it returns a child of the one that was asked. nextInFocusChain() so hangs every widget of
    a window on the one before it, and the window on the last. When one of them goes, everything behind it counts as
    deleted: menus, actions, the whole window. Qt itself does nothing here, because the parent stays the same."""
    QWidget.setParent(widget, widget.parentWidget())
    return widget


def ring(window) -> list:
    """The widgets of ``window`` in the Tab order, ``window`` first. Use this, never nextInFocusChain() itself."""
    found, at = [window], kept(window.nextInFocusChain())
    while at is not window:
        found.append(at)
        at = kept(at.nextInFocusChain())
    return found


def last(*widgets) -> None:
    """Each of ``widgets``, followed by the fields in it as Qt orders them when it enters a window, becomes the end of the Tab order."""
    widgets = [w for w in widgets if w is not None]
    if not widgets:
        return
    window = widgets[0].window()
    order = ring(window)
    place, n = {one: at for at, one in enumerate(order)}, len(order)
    # setTabOrder does nothing after a widget without focus
    end = next((one for one in reversed(order) if one is window or one.focusPolicy() != Qt.FocusPolicy.NoFocus))
    for widget in widgets:
        if widget is window or widget not in place:
            continue
        start = place[widget]           # Qt walks the ring from the widget on: what was made after it comes first
        inside = sorted((w for w in widget.findChildren(QWidget) if w in place), key=lambda w: (place[w]-start) % n)
        for one in (widget, *inside):
            if one.focusPolicy() != Qt.FocusPolicy.NoFocus and one is not end:
                QWidget.setTabOrder(end, one)
                end = one
