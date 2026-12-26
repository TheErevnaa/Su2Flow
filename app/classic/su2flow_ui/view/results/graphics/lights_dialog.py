#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The graphic view's Lights dialog with light colour and position (P4 GFX-31).

Same keys and object names as the original R5-T5 dialog (headlight intensity,
ambient level) plus ``lights.color`` / ``lights.elevation`` /
``lights.azimuth`` (``su2flow_ui.base.render.scene_lighting``).
"""
from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QCheckBox, QLabel, QMessageBox)

from su2flow_ui.base.graphic import props_xml as P
from su2flow_ui.base.render import scene_lighting as L
from su2flow_ui.view.widgets.colour_field import ColourField
from su2flow.unit_label import with_unit


class LightsDialog(QDialog):
    def __init__(self, parent, renderOptions):
        super().__init__(parent)
        self.setWindowTitle(self.tr('Lights'))
        self._options = renderOptions
        form = QFormLayout(self)
        what = QLabel(self.tr('Acts on surfaces in one colour and on the mesh. Coloured fields are drawn '
                              'without light, so that they fit the colour bar'), self)
        what.setObjectName('openLightsDialogWhat')
        what.setProperty('role', 'caption')
        what.setWordWrap(True)
        form.addRow(what)
        self.head = QDoubleSpinBox(decimals=2, minimum=0.0, maximum=2.0)
        self.head.setObjectName('openLightsDialogHead')
        self.head.setValue(P.getFloat(renderOptions, 'lights.headlight', 1.0))
        form.addRow(self.tr('Headlight intensity'), self.head)
        self.color = ColourField(P.getStr(renderOptions, L.COLOR, '#ffffff') or '#ffffff',
                                 self, name='openLightsDialogColor')
        form.addRow(self.tr('Light colour'), self.color)
        self.elevation = QDoubleSpinBox(decimals=1, minimum=-90.0, maximum=90.0)
        self.elevation.setObjectName('openLightsDialogElevation')
        self.elevation.setValue(P.getFloat(renderOptions, L.ELEVATION, 0.0))
        self.elevation.setToolTip(self.tr('0 / 0 = headlight (from the camera)'))
        form.addRow(with_unit(self.tr('Light elevation'), 'deg'), self.elevation)
        self.azimuth = QDoubleSpinBox(decimals=1, minimum=-180.0, maximum=180.0)
        self.azimuth.setObjectName('openLightsDialogAzimuth')
        self.azimuth.setValue(P.getFloat(renderOptions, L.AZIMUTH, 0.0))
        form.addRow(with_unit(self.tr('Light azimuth'), 'deg'), self.azimuth)
        # GW.6 (results/10): the hint is a visible line under azimuth, and the
        # ambient level comes last so the four rows of the one light stay together.
        hint = QLabel(self.tr('0 / 0 = headlight (from the camera)'), self)
        hint.setObjectName('openLightsDialogHeadlightHint')
        hint.setProperty('role', 'caption')
        form.addRow('', hint)
        self.ambient = QDoubleSpinBox(decimals=2, minimum=0.0, maximum=1.0)
        self.ambient.setObjectName('openLightsDialogAmbient')
        self.ambient.setValue(P.getFloat(renderOptions, 'lights.ambient', 0.0))
        form.addRow(self.tr('Ambient level'), self.ambient)
        self.coloured = QCheckBox(self.tr('Light on coloured fields too'), self)
        self.coloured.setObjectName('openLightsDialogColoured')
        self.coloured.setChecked(P.getBool(renderOptions, 'lights.coloured'))
        form.addRow(self.coloured)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def accept(self):
        if not QColor(self.color.text().strip() or '#ffffff').isValid():
            QMessageBox.warning(self, self.tr('Lights'),
                                self.tr('Light colour "{}" is not a colour (#rrggbb)')
                                .format(self.color.text()))
            return
        super().accept()

    def write(self):
        o = self._options
        o['lights.headlight'] = str(self.head.value())
        o['lights.ambient'] = str(self.ambient.value())
        if self.coloured.isChecked() or 'lights.coloured' in o:
            o['lights.coloured'] = 'true' if self.coloured.isChecked() else 'false'
        colour = QColor(self.color.text().strip() or '#ffffff').name()
        for key, value, default in ((L.COLOR, colour, '#ffffff'),
                                    (L.ELEVATION, str(self.elevation.value()), '0.0'),
                                    (L.AZIMUTH, str(self.azimuth.value()), '0.0')):
            if value != default or key in o:
                o[key] = value


def openLightsDialog(view) -> bool:
    """Replacement for VisualReportView._openLightsDialog (same keys + more)."""
    # S6A: persisted through the command layer (results.graphic_edit.save)
    dialog = LightsDialog(view, view._graphic.renderOptions)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return False
    dialog.write()
    _gfx.save(view._graphic)
    view._applyLights()
    view._view.refresh()
    return True


# S6A (S6-3): the graphic's persists go through the command layer
# (results.graphic_edit.*).
from su2flow_ui.commands.results_graphics import client as _gfx  # noqa: E402
