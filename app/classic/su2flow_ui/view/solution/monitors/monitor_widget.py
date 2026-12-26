#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""One row of the Monitors list: the name, one line in words, and a box that switches the monitor off."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QWidget

from su2flow_ui.view.widgets.narrow_widgets import ElidedLabel
from .monitor_widget_ui import Ui_MonitorWidget


class MonitorWidget(QWidget):
    switched = Signal(bool)

    def __init__(self, monitor: dict, text: str, name: str = '', tip: str = ''):
        super().__init__()
        self._ui = Ui_MonitorWidget()
        self._ui.setupUi(self)
        self.monitor = monitor
        for label in ('name', 'type'):
            short = ElidedLabel(parent=self._ui.widget)
            short.setObjectName(label)
            if label == 'type':
                short.setProperty('tone', 'muted')
            self._ui.verticalLayout.replaceWidget(getattr(self._ui, label), short)
            getattr(self._ui, label).deleteLater()
            setattr(self._ui, label, short)
        self._ui.name.setText(name or monitor['id'])
        self._ui.type.setText(text)
        self._ui.horizontalLayout_2.setStretchFactor(self._ui.widget, 1)
        self.setToolTip('\n'.join(filter(None, (text, tip, monitor['history_note']))))
        self.enabled = QCheckBox(self.tr('Enabled'), self)
        self.enabled.setObjectName('monitorEnabled')
        self.enabled.setAccessibleName(self.tr('Enabled') + ' ' + (name or monitor['id']))
        self.enabled.setToolTip(self.tr('Off: the values are not printed, written or plotted. The monitor stays.'))
        self.enabled.setChecked(monitor.get('enabled', True))
        self._ui.horizontalLayout_2.addWidget(self.enabled)
        self.enabled.toggled.connect(self.switched)

    def lock(self, reason: str):
        self.enabled.setEnabled(False)
        self.enabled.setToolTip(reason)

    @property
    def name(self):
        return self.monitor['id']
