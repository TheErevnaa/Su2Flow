#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Keep a dialog high enough for its rows.

A window's own minimum height ignores that a wrapped label needs more lines, and
rows added after ``resize`` squeeze the others. Both cut text.
"""
from PySide6.QtCore import QEvent, QObject
from su2flow_ui.view.widgets.screen_of import screenOf


def neededHeight(dialog) -> int:
    layout = dialog.layout()
    layout.activate()
    height = layout.sizeHint().height()
    if layout.hasHeightForWidth():
        height = max(height, layout.totalHeightForWidth(max(dialog.width(), dialog.minimumWidth())))
    screen = screenOf(dialog)
    return min(height, int(0.92 * screen.availableGeometry().height())) if screen else height


class _Watch(QObject):
    def __init__(self, dialog):
        super().__init__(dialog)
        self._dialog = dialog
        dialog.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Show, QEvent.Type.LayoutRequest):
            self.fit()
        return False

    def fit(self):
        height = neededHeight(self._dialog)
        if self._dialog.minimumHeight() != height:
            self._dialog.setMinimumHeight(height)


def fitHeight(dialog) -> None:
    """The dialog is never lower than its rows, also after a text in it changed."""
    _Watch(dialog).fit()
