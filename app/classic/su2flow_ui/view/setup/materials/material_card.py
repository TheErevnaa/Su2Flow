#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""One card of the Materials page: the material of one SU2 configuration."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QHBoxLayout, QWidget

from su2flow_ui.coredb.project import Project
from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
from su2flow.plain_names import name as plain
from widgets.themed_icon import load_themed_icon
from .material_card_ui import Ui_MaterialCard


class MaterialCard(QWidget):
    editClicked = Signal(str)

    def __init__(self, scope: str):
        super().__init__()
        self._ui = Ui_MaterialCard()
        self._ui.setupUi(self)
        self._ui.edit.setIcon(load_themed_icon(':/icons/create-outline.svg'))
        self.scope = scope
        self.rows = {}
        self._ui.edit.setToolTip(self.tr('Edit the values of this material in a window'))
        self._ui.edit.clicked.connect(lambda: self.editClicked.emit(self.scope))
        self._ui.edit.setAutoDefault(True)      # Enter presses it, as Space does
        Project.instance().solverStatusChanged.connect(self._updateEnabled)
        self._updateEnabled()

    def load(self, name: str, kind: str, rows):
        self._ui.name.setText(name)
        name_of_kind = next((plain(key, kind) for key, _, value, _ in rows if value == kind), kind)
        self._ui.phase.setText(f'({name_of_kind})' if kind else '')
        self._ui.phase.setToolTip('SU2 name: ' + kind if name_of_kind != kind else '')
        for key, label, value, isSet in rows:
            line = QWidget(self._ui.widget_6)
            box = QHBoxLayout(line)
            box.setContentsMargins(-1, 6, -1, 0)
            shown = plain(key, value)
            title, text = QLabel(label, line), QLabel(shown, line)
            title.setWordWrap(True)
            text.setWordWrap(True)
            text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            tip = ('' if isSet else self.tr('Default') + '\n') + 'SU2 name: ' + key + (' = ' + value if shown != value else '')
            title.setToolTip(tip)
            text.setToolTip(tip)
            box.addWidget(title, 1)
            box.addWidget(text, 1)
            self._ui.verticalLayout.addWidget(line)
            self.rows[key] = text

    def _updateEnabled(self):
        self._ui.edit.setEnabled(not WorkflowAPIFacade.instance().is_solver_active())
