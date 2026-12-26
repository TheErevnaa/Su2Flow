#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Parallel > Environment: the number of processes of an SU2 run on this computer."""

import os

from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (QButtonGroup, QDialog, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QRadioButton, QVBoxLayout, QWidget)
from widgets.async_message_box import plainTitle



class ParallelEnvironmentDialog(QDialog):
    """``accepted`` is emitted by Apply with a valid count in processCount(). The dialog stays open."""

    def __init__(self, parent, environment):
        from su2flow_ui.coredb.app_settings import AppSettings, coreLimitLabel
        super().__init__(parent)
        self.setObjectName('parallelEnvironmentDialog')
        self.setWindowTitle(self.tr('Parallel Environment'))
        self.setMinimumWidth(480)
        limit = AppSettings.getMaxCores()
        self._maxProcesses = max(1, int(os.cpu_count() or 1))
        if limit is not None:
            self._maxProcesses = max(1, min(self._maxProcesses, limit))
        self._last = min(max(2, environment.np()), self._maxProcesses)

        mode = QGroupBox(self.tr('Execution Mode'), self)
        self._serial = QRadioButton(self.tr('Serial \u2014 one process'), mode)
        self._serial.setObjectName('typeSerial')
        self._local = QRadioButton(self.tr('Local MPI \u2014 multiple processes on this workstation'), mode)
        self._local.setObjectName('typeLocalMachine')
        if self._maxProcesses < 2:
            self._local.setEnabled(False)
            self._local.setToolTip(self.tr('Local MPI requires at least two cores.'))
        group = QButtonGroup(self)
        group.addButton(self._serial)
        group.addButton(self._local)

        self._countRow = QWidget(mode)
        row = QHBoxLayout(self._countRow)
        row.setContentsMargins(24, 0, 0, 0)
        row.addWidget(QLabel(self.tr('MPI processes (parts of the mesh solved at once)'), self._countRow))
        self._count = QLineEdit(self._countRow)
        self._count.setObjectName('numberOfCores')
        self._count.setValidator(QIntValidator(1, self._maxProcesses, self))
        row.addWidget(self._count)
        self._coreLimitLabel = QLabel(coreLimitLabel(), self._countRow)
        self._coreLimitLabel.setObjectName('coreLimitLabel')
        self._coreLimitLabel.setVisible(limit is not None)
        row.addWidget(self._coreLimitLabel)

        scope = QLabel(self.tr('The solver partitions the mesh with ParMETIS when a run starts. On Windows, the solver and mpirun '
                               'run inside the WSL distribution.'), mode)
        scope.setWordWrap(True)
        modeLayout = QVBoxLayout(mode)
        for widget in (self._serial, self._local, self._countRow, scope):
            modeLayout.addWidget(widget)

        self._message = QLabel(self)
        self._message.setWordWrap(True)
        self._apply = QPushButton(self.tr('Apply'), self)
        self._apply.setObjectName('applyButton')
        close = QPushButton(self.tr('Close'), self)
        close.setObjectName('closeButton')
        buttons = QHBoxLayout()
        buttons.addWidget(self._message, 1)
        buttons.addWidget(self._apply)
        buttons.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(mode)
        layout.addStretch()
        layout.addLayout(buttons)

        parallel = environment.np() > 1 and self._maxProcesses > 1
        (self._local if parallel else self._serial).setChecked(True)
        self._count.setText(str(self._last))
        self._sync()
        self._local.toggled.connect(self._sync)
        self._apply.clicked.connect(self.apply)
        close.clicked.connect(self.close)

    def _sync(self, _checked=False):
        self._countRow.setVisible(self._local.isChecked())
        self._message.setText(self.tr('Apply stores the process count for runs.'))

    def processCount(self) -> int:
        return int(self._count.text()) if self._local.isChecked() else 1

    def showMessage(self, text) -> None:
        self._message.setText(text)

    def apply(self):
        if self._local.isChecked():
            try:
                count = int(self._count.text())
            except ValueError:
                count = 0
            if not 2 <= count <= self._maxProcesses:
                QMessageBox.critical(self, plainTitle('Input Error'),
                                     self.tr('Enter 2 to {0} MPI processes.').format(self._maxProcesses))
                return
        self.accepted.emit()
