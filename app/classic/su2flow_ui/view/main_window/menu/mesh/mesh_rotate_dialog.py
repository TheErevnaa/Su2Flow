#!/usr/bin/env python
# -*- coding: utf-8 -*-

from PySide6.QtWidgets import QDialog

from su2flow import transform_entries

from .mesh_rotate_dialog_ui import Ui_MeshRotateDialog


class MeshRotateDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self._ui = Ui_MeshRotateDialog()
        self._ui.setupUi(self)
        self.setWindowTitle(self.tr('Mesh Rotate'))
        transform_entries.prepare(self, 'rotate')

    def accept(self):
        if transform_entries.right(self, 'rotate'):
            super().accept()

    def data(self):
        return ((self._ui.originX.text(), self._ui.originY.text(), self._ui.originZ.text()),
                (self._ui.axisX.text(), self._ui.axisY.text(), self._ui.axisZ.text()),
                self._ui.rotationAngle.text())

    def values(self):
        """The plain dict of ``mesh.transform.*`` (kind rotate)."""
        origin, axis, angle = self.data()
        return {'origin': list(origin), 'axis': list(axis), 'angle': angle}
