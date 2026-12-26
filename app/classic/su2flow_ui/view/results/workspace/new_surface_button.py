#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The button "New surface..." beside "Select..." in the forms of the graphics that are drawn on surfaces.

It opens the surface form of ``guided_surface``. The surface made there is added to the surfaces chosen in the
graphic form; nothing else in that form is touched. Closing the surface form changes nothing.
"""
from __future__ import annotations

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QPushButton, QWidget
from shiboken6 import isValid

NAME = 'newSurface'


class Adding:
    """The graphic form that gets the surface; it takes the place of ``guided_surface.Waiting`` for the form."""

    def __init__(self, page, data):
        self.page, self.data = page, data
        self.window = self.note = None

    def reason(self) -> str:
        return ''

    def forget(self) -> None:
        """The surface form was closed: nothing to take back."""

    def surfaceSaved(self, scaffold) -> None:
        if not isValid(self.data):      # the graphic was cancelled in the meantime; the surface stays
            return
        chosen = list(self.data._selectedScaffolds)
        if scaffold.uuid not in chosen:
            self.data._setScaffolds(chosen + [scaffold.uuid])
        window = self.data._ui.scaffolds.window()
        if window.isVisible():
            window.raise_()
            window.activateWindow()


def pageOf(widget):
    """The Results page the form of ``widget`` belongs to, or None."""
    while widget is not None and not (hasattr(widget, '_userSurfaceCount') and hasattr(widget, '_showEditor')):
        widget = widget.parentWidget()
    return widget


def openFor(data) -> bool:
    """Open the surface form for the graphic form ``data``; an open one comes to the front."""
    from . import guided_surface as guided
    page = pageOf(data._ui.scaffolds)
    if page is None:
        return False
    before = getattr(data, '_addingSurface', None)
    if before is not None and before.window is not None and isValid(before.window) and before.window.isVisible():
        before.window.raise_()
        before.window.activateWindow()
        return True
    adding = data._addingSurface = Adding(page, data)
    kind, scaffold = guided.suggestedScaffold(data._kind())
    if scaffold is None:
        from .scaffold_actions import newScaffold
        kind, scaffold = 'plane', newScaffold('plane')
    return guided._openForm(page, adding, kind, scaffold)


def buttonRow(*buttons) -> QWidget:
    """The buttons side by side; one that does not fit goes to the next line."""
    from su2flow_ui.view.widgets.narrow_widgets import WrapBox, WrapRowLayout
    row = WrapBox()
    row.setObjectName('results.graphicEditor.surfaceButtons')
    line = WrapRowLayout(row, spacing=6)
    for button in (b for b in buttons if b is not None):
        line.addWidget(button)
        button.setVisible(True)
    return row


def install(Dialog) -> None:
    before = Dialog._connectSignalsSlots

    def _connectSignalsSlots(self):
        before(self)
        select = self._ui.select
        button = self._ui.newSurface = QPushButton(
            QCoreApplication.translate('GraphicDialog', 'New surface…'), select.parentWidget())
        button.setObjectName(NAME)
        button.setAutoDefault(False)
        button.setToolTip(QCoreApplication.translate('GraphicDialog', 'Create a surface and add it to this graphic'))
        button.clicked.connect(lambda *_: openFor(self))
        select.parentWidget().layout().addWidget(button)
    _connectSignalsSlots.__wrapped__ = before
    _connectSignalsSlots.__qualname__ = 'GraphicDialog._connectSignalsSlots'
    Dialog._connectSignalsSlots = _connectSignalsSlots
