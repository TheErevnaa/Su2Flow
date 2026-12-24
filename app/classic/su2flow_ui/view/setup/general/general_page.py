#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""General setup page: solver, forces and operating conditions of the SU2 case, and a read-only summary.

The page only builds the controls. su2flow.desktop_general and su2flow.desktop_forces fill them
from the open SU2 configuration and write each edit back to it.
"""
from types import SimpleNamespace

import qasync
from PySide6.QtCore import QSize
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QRadioButton,
    QToolButton, QVBoxLayout, QWidget,
)

from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.general_db import GeneralDB
from su2flow_ui.coredb.project import Project
from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
from su2flow_ui.view.setup.fit_label import FitLabel
from su2flow_ui.view.setup.themed_style import themedStyle
from su2flow_ui.view.theming import status_colors
from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
from su2flow_ui.view.widgets.content_page import ContentPage


class GeneralPage(ContentPage):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName('GeneralPage')
        self._execFailed = False
        page = QVBoxLayout(self)
        title = QLabel(self.tr('General'), self)
        title.setObjectName('title')
        title.setProperty('role', 'heading')
        title.setMinimumSize(QSize(0, 24))
        page.addWidget(title)
        line = QFrame(self)
        line.setObjectName('line')
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        page.addWidget(line)

        self._ui = SimpleNamespace(title=title, line=line)
        page.addWidget(self._solverGroup())
        for name, text in (('gravity', self.tr('Gravity and Buoyancy')),
                           ('groupBox_2', self.tr('Operating Conditions'))):
            group = QGroupBox(text, self)
            group.setObjectName(name)
            setattr(self._ui, name, group)
            page.addWidget(group)
        self._ui.formLayout = QFormLayout(self._ui.gravity)
        self._ui.formLayout_2 = QFormLayout(self._ui.groupBox_2)
        from su2flow.keep_place import HeldButton
        self.revert = HeldButton(self.tr('Revert pending edits…'), self)
        self.revert.setObjectName('generalRevert')
        self.revert.hide()
        page.addWidget(self.revert)
        page.addWidget(self._summaryGroup())
        page.addStretch(1)

        from su2flow.desktop_general import bind
        bind(self)
        Project.instance().solverStatusChanged.connect(self._updateEnabled)
        self._updateEnabled()
        self._load()

    def _combo(self, parent, name):
        from su2flow.plain_names import of
        from su2flow.setting_combo import SettingCombo
        key = name.removeprefix('general_')
        box = SettingCombo('', of(key)) if key != name else QComboBox(parent)
        box.setObjectName(name)
        # the longest item must not set the width of the settings sheet
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        box.setMinimumContentsLength(12)
        return box

    def _solverGroup(self):
        self._solverFormulationGroup = group = QGroupBox(self.tr('Solver'), self)
        layout = QVBoxLayout(group)
        self.su2_form = form = QFormLayout()
        self._flowTypeCombo = self._combo(group, 'flowType')
        self._flowTypeCombo.addItem(self.tr('Incompressible'), 'incompressible')
        self._flowTypeCombo.addItem(self.tr('Compressible'), 'compressible')
        form.addRow(self.tr('Flow Type'), self._flowTypeCombo)
        self.su2_mach = QLineEdit(group)
        self.su2_mach.setObjectName('general_MACH_NUMBER')
        self.su2_mach.setAccessibleName(self.tr('Mach Number'))
        form.addRow(self.tr('Mach Number'), self.su2_mach)

        time = QWidget(group)
        row = QHBoxLayout(time)
        row.setContentsMargins(0, 0, 0, 0)
        self._ui.steady = QRadioButton(self.tr('Steady'), time)
        self._ui.steady.setObjectName('steady')
        self._ui.transient_ = QRadioButton(self.tr('Transient'), time)
        self._ui.transient_.setObjectName('transient_')
        row.addWidget(self._ui.steady)
        row.addWidget(self._ui.transient_)
        row.addStretch(1)
        form.addRow(self.tr('Time'), time)

        self.su2_algorithm = self._combo(group, 'general_KIND_INCOMP_SYSTEM')
        form.addRow(self.tr('Solver Algorithm'), self.su2_algorithm)
        self.su2_scheme = self._combo(group, 'general_CONV_NUM_METHOD_FLOW')
        form.addRow(self.tr('Review Flow Scheme'), self.su2_scheme)
        layout.addLayout(form)

        self._advancedSolverGroup = CollapsibleGroup(self.tr('Advanced'), 'generalAdvancedSolver', group)
        body = QWidget(self._advancedSolverGroup.body())
        advanced = QFormLayout(body)
        self.su2_problem = self._combo(body, 'general_MATH_PROBLEM')
        advanced.addRow(self.tr('Math Problem'), self.su2_problem)
        self._advancedSolverGroup.setBodyWidget(body)
        layout.addWidget(self._advancedSolverGroup)
        return group

    def _summaryGroup(self):
        self._solverPreview = group = CollapsibleGroup(
            self.tr('Generated SU2 8.6.0 Case Settings (read-only)'), 'generalSolverPreview', self)
        group.setToolTip(self.tr('What the current SU2 configuration will run.'))
        body = QWidget(group.body())
        form = QFormLayout(body)
        # in a narrow settings sheet the values go under their labels
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self._readouts = {}
        for name, text in (('execution', self.tr('Execution:')), ('solver', self.tr('Solver:')),
                           ('application', self.tr('Application:')), ('family', self.tr('Flow Family:')),
                           ('time', self.tr('Time Mode:')), ('algorithm', self.tr('Solver Algorithm:')),
                           ('problem', self.tr('Math Problem:')), ('zones', self.tr('Zones / Fluid Model:')),
                           ('turbulence', self.tr('Turbulence:'))):
            value = FitLabel('', body)
            value.setFont(QFont('Consolas', 10))
            themedStyle(value, self._readoutStyle if name == 'execution' else
                        lambda: f'color: {status_colors.primary()}; padding: 2px;')
            form.addRow(text, value)
            self._readouts[name] = value
        self._moduleLabel = self._readouts['solver']
        group.setBodyWidget(body)
        self._solverPreviewSummary = summary = QLabel(group)
        summary.setObjectName('generalSolverPreviewSummary')
        summary.setWordWrap(True)
        summary.setStyleSheet('padding-left: 20px;')
        group.layout().insertWidget(1, summary)
        group.findChild(QToolButton, 'generalSolverPreview_toggle').toggled.connect(summary.setHidden)
        return group

    def _readoutStyle(self):
        if self._execFailed:
            return f'color: {status_colors.danger()}; font-weight: bold; padding: 2px;'
        return f'color: {status_colors.primary()}; padding: 2px;'

    def _load(self):
        transient = GeneralDB.isTimeTransient()
        (self._ui.transient_ if transient else self._ui.steady).setChecked(True)
        self._flowTypeCombo.setCurrentIndex(self._flowTypeCombo.findData(
            'compressible' if GeneralDB.isCompressible() else 'incompressible'))
        self.reload()

    def reload(self):
        if not coredb.loaded():     # a delayed update after the project was closed
            return
        from su2flow.desktop_general import preview
        preview(self)

    def keep(self):
        """Keep the flow type and time mode for the other pages; the configuration has the rest."""
        with coredb.CoreDB() as db:
            if self._flowTypeCombo.currentData():       # nothing is chosen before a solver is
                GeneralDB.setFlowType(self._flowTypeCombo.currentData() == 'compressible', db)
            db.setValue('/general/timeTransient', 'true' if self._ui.transient_.isChecked() else 'false')

    @qasync.asyncSlot()
    async def save(self):
        self.keep()
        self.reload()
        return True

    def _updateEnabled(self):
        self.setEnabled(not WorkflowAPIFacade.instance().is_solver_active())

    def showEvent(self, ev):
        if not ev.spontaneous():
            self.su2_operating.look()
            self._load()
        return super().showEvent(ev)
