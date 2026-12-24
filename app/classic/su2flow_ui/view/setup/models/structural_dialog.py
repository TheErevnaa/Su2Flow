#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The Structural Mechanics form. su2flow.desktop_structural loads and saves it."""

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from su2flow_ui.view.setup.models.themed_style import themedStyle
from su2flow_ui.view.theming import status_colors

ANALYSES = {'thermal': 'Solid (HEAT_EQUATION)', 'structural': 'Structural solid (ELASTICITY)'}


class AnalysisCombo(QComboBox):
    """``currentText`` gives the key of the analysis. The list shows its SU2 solver."""

    def relabel(self, labels: dict):
        for i in range(self.count()):
            self.setItemText(i, labels.get(self.itemData(i), self.itemText(i)))

    def currentText(self):                              # noqa: N802 - Qt name
        return self.currentData() or ''


class StructuralDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Structural Mechanics Settings"))
        self.resize(360, 200)
        self._multiRegion = False
        self._build()
        self._load()

    def _build(self):
        layout = QVBoxLayout(self)
        self.multi_region_note = QLabel()
        self.multi_region_note.setObjectName('multi_region_note')
        self.multi_region_note.setWordWrap(True)
        self.open_cell_zones_btn = QPushButton(self.tr("Open Zone Conditions"))
        self.open_cell_zones_btn.setObjectName('open_cell_zones_btn')
        self.open_cell_zones_btn.clicked.connect(self._openCellZoneConditions)
        layout.addWidget(self.multi_region_note)
        layout.addWidget(self.open_cell_zones_btn)

        form = QFormLayout()
        self.analysis_combo = AnalysisCombo()
        self.analysis_combo.setObjectName('analysis_combo')
        for key, label in ANALYSES.items():
            self.analysis_combo.addItem(label, key)
        self.analysis_combo.currentIndexChanged.connect(self._toggle_analysis)
        form.addRow(self.tr("Analysis type"), self.analysis_combo)
        self.settings_group = QGroupBox(self.tr("Structural Analysis Options"))
        options = QVBoxLayout(self.settings_group)
        self.thermal_stress_cb = QCheckBox(self.tr("Thermal stress"))
        self.thermal_stress_cb.setObjectName('thermal_stress_cb')
        self.plane_stress_cb = QCheckBox(self.tr("Plane stress"))
        self.plane_stress_cb.setObjectName('plane_stress_cb')
        options.addWidget(self.thermal_stress_cb)
        options.addWidget(self.plane_stress_cb)
        form.addRow(self.settings_group)
        layout.addLayout(form)

        self.warning_label = QLabel()
        themedStyle(self.warning_label, lambda: f"color: {status_colors.danger()}; font-weight: bold;")
        self.warning_label.setWordWrap(True)
        layout.addWidget(self.warning_label)

        row = QHBoxLayout()
        row.addStretch()
        self.ok_btn = QPushButton(self.tr("OK"))
        self.ok_btn.setObjectName('ok_btn')
        self.ok_btn.setToolTip(self.tr('Write the analysis chosen above. Choose one first.'))
        self.ok_btn.clicked.connect(self._accept)
        self.cancel_btn = QPushButton(self.tr("Cancel"))
        self.cancel_btn.setObjectName('cancel_btn')
        self.cancel_btn.clicked.connect(self.reject)
        self.close_btn = QPushButton(self.tr("Close"))
        self.close_btn.setObjectName('close_btn')
        self.close_btn.clicked.connect(self.accept)
        for button in (self.ok_btn, self.cancel_btn, self.close_btn):
            row.addWidget(button)
        layout.addLayout(row)
        # A case with several zones shows these three in place of the form.
        for widget in (self.multi_region_note, self.open_cell_zones_btn, self.close_btn):
            widget.hide()

    def _load(self):
        raise NotImplementedError

    def _toggle_analysis(self, *_):
        raise NotImplementedError

    def _accept(self):
        raise NotImplementedError

    def _openCellZoneConditions(self):
        from su2flow_ui.app import app
        navigate = getattr(getattr(app, 'window', None), 'navigateToMenu', None)
        if navigate is not None:
            navigate('MENU_SETUP_CELL_ZONE_CONDITIONS')
        self.accept()
