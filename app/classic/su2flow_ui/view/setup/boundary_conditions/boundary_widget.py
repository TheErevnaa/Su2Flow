#!/usr/bin/env python
# -*- coding: utf-8 -*-


from PySide6.QtWidgets import QWidget
from PySide6.QtCore import Qt, Signal, QPoint

from .boundary_widget_ui import Ui_BoundaryWidget


class BoundaryWidget(QWidget):
    rightClicked = Signal(int, QPoint)

    def __init__(self, rname, bcid, bcname):
        super().__init__()
        self._ui = Ui_BoundaryWidget()
        self._ui.setupUi(self)

        self._rname = rname
        self._bcid = bcid
        self._line = ''         # a resize can come before the line is known

        self._ui.name.setText(bcname)
        self._showType()

        self.setContextMenuPolicy(Qt.CustomContextMenu)

        self._connectSignalsSlots()

    @property
    def rname(self):
        return self._rname

    @property
    def bcid(self):
        return self._bcid

    def bcname(self):
        return self._ui.name.text()

    def _showType(self):
        from su2flow.desktop_boundary import line
        self._line, tip = line(self._rname, self.bcname())
        self._fit()
        self._ui.type.setToolTip(tip)
        self._ui.name.setToolTip(tip)

    def text(self):
        """The whole line below the name, also when the list is narrow."""
        return self._line

    def _fit(self):
        from su2flow.type_menu import fit
        margins = self.layout().contentsMargins()
        fit(self._ui.type, self._line, self.width() - margins.left() - margins.right())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _connectSignalsSlots(self):
        self.customContextMenuRequested.connect(self._popupRequested)

    def _popupRequested(self, point):
        self.rightClicked.emit(self._bcid, self.mapToGlobal(point))
