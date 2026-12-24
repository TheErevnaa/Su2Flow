# -*- coding: utf-8 -*-
"""3D view preferences (GH S12): anti-aliasing, transparency, graphics processor."""

import os

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QGroupBox, QLabel, QMessageBox, QVBoxLayout)

from su2flow_ui.base.render import gpu_select, quality
from su2flow_ui.tools import gpu_preference
from widgets.rendering.rendering_widget import viewportQualitySettings


class ViewportQualityDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.tr('3D view quality'))

        layout = QVBoxLayout(self)

        group = QGroupBox(self.tr('Display'), self)
        form = QFormLayout(group)

        self.antiAliasing = QComboBox(group, objectName='antiAliasing')
        for mode in quality.AA_MODES:
            self.antiAliasing.addItem(self.tr(quality.AA_LABELS[mode]), mode)
        form.addRow(self.tr('Anti-aliasing'), self.antiAliasing)

        self.betterTransparency = QCheckBox(self.tr('Better transparency'), group)
        self.betterTransparency.setToolTip(
            self.tr('Draws overlapping see-through surfaces in the right order. Used only while a '
                    'surface is see-through, with FXAA smoothing.'))
        form.addRow('', self.betterTransparency)

        hint = QLabel(self.tr('FXAA is the fastest smoothing. MSAA gives sharper edges and costs more '
                              'on large screens. Changes apply to open views at once.'), group)
        hint.setWordWrap(True)
        form.addRow(hint)
        layout.addWidget(group)

        gpuGroup = QGroupBox(self.tr('Graphics processor'), self)
        gpuForm = QFormLayout(gpuGroup)
        self.gpu = QComboBox(gpuGroup, objectName='gpu')
        for value in gpu_select.PREFERENCES:
            self.gpu.addItem(self.tr(gpu_select.PREF_LABELS[value]), value)
        gpuForm.addRow(self.tr('Use'), self.gpu)
        gpuHint = QLabel(gpuGroup, objectName='gpuHint')
        gpuHint.setWordWrap(True)
        self._describeGpu(gpuGroup, gpuHint)
        gpuForm.addRow(gpuHint)
        layout.addWidget(gpuGroup)

        self.buttonBox = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        layout.addWidget(self.buttonBox)
        self.buttonBox.accepted.connect(self.accept)
        self.buttonBox.rejected.connect(self.reject)

        mode, transparency = viewportQualitySettings()
        index = self.antiAliasing.findData(quality.normaliseMode(mode))
        self.antiAliasing.setCurrentIndex(max(0, index))
        self.betterTransparency.setChecked(transparency)
        self._gpuPreference = gpu_preference.preference()
        self.gpu.setCurrentIndex(max(0, self.gpu.findData(self._gpuPreference)))

    def _describeGpu(self, group, hint):
        if not gpu_preference.available():
            group.setEnabled(False)
            hint.setText(self.tr('Only on Windows. On Linux the system chooses the graphics processor.'))
            return
        exe = gpu_select.runningExecutable()
        name = os.path.basename(exe)
        text = self.tr('Saved in the graphics settings of Windows. Applies the next time SU2Flow starts. '
                       'System default leaves the choice to Windows.')
        if name.lower().startswith('python'):
            text += ' ' + self.tr('SU2Flow runs in {0} here, so the choice also applies to other programs '
                                  'that use this file.').format(name)
        hint.setText(text)
        hint.setToolTip(exe)

    def values(self) -> dict:
        """The form as the plain dict of app_settings.viewport_quality.set. The graphics
        processor is apart: it changes a setting of Windows, which no command may do."""
        return {'anti_aliasing': self.antiAliasing.currentData(),
                'better_transparency': self.betterTransparency.isChecked()}

    def accept(self):
        """OK. When something is refused the dialog stays open and says why."""
        from su2flow_ui.commands import session
        from su2flow_ui.commands.errors import CommandError
        try:
            choice = self.gpu.currentData()
            if choice != self._gpuPreference:       # untouched: nothing is written to Windows
                gpu_preference.setPreference(choice)
                self._gpuPreference = choice
            session().call('app_settings.viewport_quality.set', {'values': self.values()})
        except (gpu_preference.ChoiceError, CommandError) as exc:
            QMessageBox.warning(self, self.tr('3D view quality'), getattr(exc, 'message', None) or str(exc))
            return
        super().accept()
