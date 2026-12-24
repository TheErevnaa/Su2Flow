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
        text, tip = line(self._rname, self.bcname())
        self._ui.type.setText(text)
        self._ui.type.setToolTip(tip)

    def _connectSignalsSlots(self):
        self.customContextMenuRequested.connect(self._popupRequested)

    def _popupRequested(self, point):
        self.rightClicked.emit(self._bcid, self.mapToGlobal(point))
