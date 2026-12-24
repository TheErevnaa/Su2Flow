#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""One row of the Monitors list."""
from PySide6.QtWidgets import QWidget

from .monitor_widget_ui import Ui_MonitorWidget


class MonitorWidget(QWidget):
    def __init__(self, monitor: dict, text: str):
        super().__init__()
        self._ui = Ui_MonitorWidget()
        self._ui.setupUi(self)
        self.monitor = monitor
        self._ui.name.setText(monitor['id'])
        self._ui.type.setText(text)
        self.setToolTip(monitor['history_note'])

    @property
    def name(self):
        return self.monitor['id']
