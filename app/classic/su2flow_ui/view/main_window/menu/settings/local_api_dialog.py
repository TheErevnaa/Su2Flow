# -*- coding: utf-8 -*-
"""Settings > Local API, on at every start: the switch of the local API (off by default).

The row (``su2flow_ui.view.widgets_local_api.settings_row.LocalApiSettingsRow``)
stores the setting and starts or stops the API itself; this dialog only holds it."""

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout

from su2flow_ui.view.widgets_local_api.settings_row import LocalApiSettingsRow


class LocalApiDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('localApiDialog')
        self.setWindowTitle(self.tr('Local API, on at every start'))

        layout = QVBoxLayout(self)
        self.row = LocalApiSettingsRow(self)
        layout.addWidget(self.row)

        self.buttonBox = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.buttonBox.setObjectName('localApiDialog.buttons')
        self.buttonBox.rejected.connect(self.reject)
        layout.addWidget(self.buttonBox)
