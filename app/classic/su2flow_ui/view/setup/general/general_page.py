#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""General setup page: solver, forces and operating conditions of the SU2 case, and a read-only summary.

The page only builds the controls. su2flow.desktop_general and su2flow.desktop_forces fill them
from the open SU2 configuration and write each edit back to it.
"""
from types import SimpleNamespace

import qasync
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QRadioButton, QToolButton, QVBoxLayout, QWidget,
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
        page.addWidget(self._physicsGroup())
        page.addWidget(self._solverGroup())
        for name, text in (('gravity', self.tr('Gravity and Buoyancy')),
                           ('groupBox_2', self.tr('Operating Conditions'))):
            group = QGroupBox(text, self)
            group.setObjectName(name)
            setattr(self._ui, name, group)
            page.addWidget(group)
        self._ui.formLayout = QFormLayout(self._ui.gravity)
        self._ui.formLayout_2 = QFormLayout(self._ui.groupBox_2)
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

    def _physicsGroup(self):
        from su2flow.physics_choice import PHYSICS
        group = QGroupBox(self.tr('Kind of Physics'), self)
        form = QFormLayout(group)
        self.su2_physics = self._combo(group, 'physics')
        for choice, text in PHYSICS:
            self.su2_physics.addItem(self.tr(text), choice)
        self.su2_physics.setPlaceholderText(self.tr('Not chosen'))
        self.su2_physics.setAccessibleName(self.tr('Physics'))
        self.su2_physics.setToolTip(self.tr('What the case solves. A change lists the settings it removes.'))
        form.addRow(self.tr('Physics'), self.su2_physics)
        return group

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
        from su2flow.keep_place import HeldButton
        from su2flow.desktop_general import Links
        self.flow_note = Links()                 # why the flow type is not open, with the way there
        self.flow_note.setObjectName('generalFlowNote')
        self.flow_refused = QLabel(group)           # what the solver refuses after a change of the flow type
        self.flow_refused.setObjectName('generalFlowRefused')
        self.flow_refused.setTextFormat(Qt.TextFormat.PlainText)
        self.flow_refused.setWordWrap(True)
        self.flow_choose = Links()
        self.flow_choose.setObjectName('generalFlowChoose')
        self.flow_defaults = HeldButton(self.tr('Use defaults for these'), group)
        self.flow_defaults.setObjectName('generalFlowDefaults')
        self.flow_keep = HeldButton(self.tr('Keep'), group)
        self.flow_keep.setObjectName('generalFlowKeep')
        self.flow_keep.setToolTip(self.tr('Change nothing and hide this list.'))
        row = QHBoxLayout()
        row.addWidget(self.flow_defaults)
        row.addWidget(self.flow_keep)
        row.addStretch(1)
        for widget in (self.flow_note, self.flow_refused, self.flow_choose):
            layout.addWidget(widget)
        layout.addLayout(row)
        for button in (self.flow_defaults, self.flow_keep):
            button.setAutoDefault(False)
            button.hide()
        for widget in (self.flow_note, self.flow_refused, self.flow_choose):
            widget.hide()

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
            self.tr('Case settings as text (SU2 8.6.0, read-only)'), 'generalSolverPreview', self)
        group.setToolTip(self.tr('What the current case settings will run.'))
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
                        lambda: f'color: {status_colors.primary()}; padding: 0 2px;')
            form.addRow(text, value)
            self._readouts[name] = value
        # one height for every row, the name and its value on one line
        height = max(max(value.fontMetrics().height(), form.labelForField(value).fontMetrics().height())
                     for value in self._readouts.values()) + 4
        for value in self._readouts.values():
            name = form.labelForField(value)
            name.setMinimumHeight(height)
            value.floor = height
            value.setMinimumHeight(height)
            value.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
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
            return f'color: {status_colors.danger()}; font-weight: bold; padding: 0 2px;'
        return f'color: {status_colors.primary()}; padding: 0 2px;'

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

    def recolor(self, *_):
        self.reload()           # the links have the colour of the theme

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
