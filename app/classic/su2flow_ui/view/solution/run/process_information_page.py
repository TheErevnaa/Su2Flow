#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Run page: start, stop and follow SU2 runs, and run batches of cases.

The run actions themselves (start, run a saved configuration, continue, stop, generate and validate the
configuration) and the live status are set by su2flow.desktop_run, su2flow.desktop_batch and su2_adapter.
"""

import logging
from enum import Enum, auto

import qasync
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QFileDialog, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from widgets.async_message_box import AsyncMessageBox
from widgets.list_table import ListItem
from widgets.progress_dialog import ProgressDialog

from su2flow_ui.commands.run import rules as _run
from su2flow_ui.coredb.project import Project
from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
from su2flow_ui.view.widgets.content_page import ContentPage
from .batch_case_list import BatchCaseList
from .batch_cases_import_dialog import BatchCasesImportDialog
from .doe_dialog import DoEDialog
from .process_information_page_ui import Ui_ProcessInformationPage
from .user_parameters_dialog import UserParametersDialog


logger = logging.getLogger(__name__)

SAVED_CONFIGURATION_NOTE = ('Runs a saved case settings file (.cfg) as it is. The settings of the open project '
                            'are not used and not changed.')


class RunningMode(Enum):
    LIVE_RUNNING_MODE = auto()
    BATCH_RUNNING_MODE = auto()


class ProcessInformationPage(ContentPage):
    def __init__(self, parent):
        super().__init__(parent)
        self._ui = Ui_ProcessInformationPage()
        self._ui.setupUi(self)

        self._batchCaseList = BatchCaseList(self, self._ui.batchCaseList)
        self._project = Project.instance()
        self._dialog = None
        self._runningMode = None
        self._userParameters = None
        self._facade = WorkflowAPIFacade.instance()

        self._ui.generateAndRun.setDefault(True)

        self.statusTable = QTableWidget()
        self.statusTable.setColumnCount(3)
        self.statusTable.setHorizontalHeaderLabels(["Item", "Status", "Details"])
        self.statusTable.horizontalHeader().setStretchLastSection(True)
        self.statusTable.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.statusTable.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.statusTable.setMinimumHeight(180)

        self.btn_generate_config = QPushButton(self.tr('Generate'))
        self.btn_generate_config.setObjectName('btn_generate_config')
        self.btn_generate_config.setToolTip(self.tr('Write the case settings file (.cfg) of the open project.'))
        self.btn_show_config = QPushButton(self.tr('Show'))
        self.btn_show_config.setObjectName('btn_show_config')
        self.btn_show_config.setToolTip(self.tr('Show the case settings that a run would use.'))
        self.btn_validate_config = QPushButton(self.tr('Validate'))
        self.btn_validate_config.setObjectName('btn_validate_config')
        self.btn_validate_config.setToolTip(self.tr('Check the settings of the open project.'))

        self.batchDesignRecord = QLabel(self._ui.batchCases)
        self.batchDesignRecord.setObjectName('batchDesignRecord')
        self.batchDesignRecord.setWordWrap(True)
        self.batchDesignRecord.setMinimumWidth(0)
        self.batchDesignRecord.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.batchDesignRecord.setVisible(False)
        self._ui.verticalLayout_2.insertWidget(1, self.batchDesignRecord)

        self._fit420()
        self._arrange()
        self._connectSignalsSlots()
        self._setRunningMode(RunningMode.LIVE_RUNNING_MODE)

    def showEvent(self, ev):
        if not ev.spontaneous():
            self._load()

        return super().showEvent(ev)

    def _load(self):
        marked = {name for name, item in self._batchCaseList._items.items() if item.isScheduled()}
        self._batchCaseList.clear()
        self._batchCaseList.load()
        for name, item in self._batchCaseList._items.items():
            if name in marked:
                item.scheduleCalculation()
        name = self._facade.get_current_case_name()
        if name:
            self._batchCaseList.setCurrentCase(name)

        self._statusChanged(self._facade.get_case_status(), None, False)
        self._updateUserParameters()
        self._updateStatusTable()

    def _connectSignalsSlots(self):
        self._ui.generateAndRun.clicked.connect(self._startCalculationClicked)
        self._ui.startBatchCalculation.clicked.connect(self._startCalculationClicked)
        self._ui.runSolverOnly.clicked.connect(self._runSolverOnlyClicked)
        self._ui.continueFromLatest.clicked.connect(self._continueSimulationClicked)
        self._ui.cancelCalculation.clicked.connect(self._cancelCalculationClicked)
        self._ui.saveAndStopCalculation.clicked.connect(self._saveAndStopCalculationClicked)
        self._ui.userParametersGroup.toggled.connect(self._toggleUserParameters)
        self._ui.editUserParametrer.clicked.connect(self._editUserParameters)
        self._ui.toLiveMode.clicked.connect(self._toLiveMode)
        self._ui.toBatchMode.clicked.connect(self._toBatchMode)
        self._ui.generateSamples.clicked.connect(self._openDoEDialog)
        self._ui.exportBatchCase.clicked.connect(self._openExportDialog)
        self._ui.importBatchCases.clicked.connect(self._openImportDialog)

        self.btn_generate_config.clicked.connect(self._generateConfigClicked)
        self.btn_show_config.clicked.connect(self._showConfigClicked)
        self.btn_validate_config.clicked.connect(self._validateConfigClicked)

        self._batchCaseList.designRecordChanged.connect(self._showDesignRecord)
        self._project.solverStatusChanged.connect(self._statusChanged)
        self._facade.case_loaded.connect(self._caseLoaded)

    def _disconnectSignalsSlots(self):
        self._project.solverStatusChanged.disconnect(self._statusChanged)
        self._facade.case_loaded.disconnect(self._caseLoaded)

    def _setRunningMode(self, mode):
        live = mode == RunningMode.LIVE_RUNNING_MODE
        self._runningMode = mode
        self._startGroup.setVisible(live)
        self._ui.batchCases.setVisible(not live)
        self._ui.toLiveMode.setChecked(live)
        self._ui.toBatchMode.setChecked(not live)

    # ---- set by su2flow.desktop_run, su2flow.desktop_batch and su2_adapter ----
    def _startCalculationClicked(self, *_):
        raise NotImplementedError

    def _runSolverOnlyClicked(self, *_):
        raise NotImplementedError

    def _continueSimulationClicked(self, *_):
        raise NotImplementedError

    def _cancelCalculationClicked(self, *_):
        raise NotImplementedError

    def _saveAndStopCalculationClicked(self, *_):
        raise NotImplementedError

    def _generateConfigClicked(self, *_):
        raise NotImplementedError

    def _validateConfigClicked(self, *_):
        raise NotImplementedError

    def _updateStatusTable(self):
        """The rows are the SU2 run's (su2flow.desktop_run) or the batch's (su2flow.desktop_batch)."""
        self.statusTable.setRowCount(0)
    # ---------------------------------------------------------------------------

    def _showConfigClicked(self, *_):
        from su2flow_ui.app import app
        app.window._openDictPreview()

    def _toggleUserParameters(self, checked):
        self._ui.userParameters.setVisible(checked)

    def _editUserParameters(self):
        self._dialog = UserParametersDialog(self, self._userParameters)
        self._dialog.accepted.connect(self._updateUserParameters)
        self._dialog.open()

    @qasync.asyncSlot()
    async def _toLiveMode(self):
        if self._runningMode == RunningMode.LIVE_RUNNING_MODE:
            return
        self._setRunningMode(RunningMode.LIVE_RUNNING_MODE)

        progressDialog = ProgressDialog(self, self.tr('Case Loading'))
        progressDialog.setLabelText(self.tr('Loading Live Case…'))
        progressDialog.open()

        try:
            await self._facade.load_live_case()
        finally:
            progressDialog.close()

    @qasync.asyncSlot()
    async def _toBatchMode(self):
        if self._runningMode != RunningMode.BATCH_RUNNING_MODE:
            self._setRunningMode(RunningMode.BATCH_RUNNING_MODE)

    @qasync.asyncSlot()
    async def _openDoEDialog(self):
        if not self._userParameters:
            await AsyncMessageBox().information(self, self.tr('Generate Samples'),
                                                self.tr('No batch parameter is defined.'))
            return

        maxDoeIndex = -1
        if self._batchCaseList is not None:
            # the next sample names continue after the largest case_<n> of the
            # list (su2flow_ui/commands/run/rules.max_doe_index); names that are
            # not case_<n> do not count
            maxDoeIndex = _run.max_doe_index(self._batchCaseList._cases.keys())

        self._dialog = DoEDialog(self, self._userParameters, maxDoeIndex)
        self._dialog.samplesGenerated.connect(self._onSamplesGenerated)
        self._dialog.open()

    @qasync.asyncSlot()
    async def _openExportDialog(self):
        if not self._userParameters:
            await AsyncMessageBox().information(
                self, self.tr('Export Batch Cases'), self.tr('No batch parameter is defined.'))
            return

        from su2flow.file_places import EXPORT, remember, start
        filters = self.tr('Excel (*.xlsx);; CSV (*.csv)')
        self._dialog = QFileDialog(self, self.tr('Export Batch Parameters'), start(self, '', EXPORT, filters), filters)
        self._dialog.fileSelected.connect(lambda p: remember(p, EXPORT, filters))
        self._dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        self._dialog.fileSelected.connect(self._exportBatchCase)
        self._dialog.open()

    def _openImportDialog(self):
        self._dialog = BatchCasesImportDialog(self, self._batchCaseList.parameters())
        self._dialog.accepted.connect(self._importBatchCase)
        self._dialog.open()

    @qasync.asyncSlot()
    async def _statusChanged(self, status, name=None, liveStatusChanged=False):
        if self._runningMode == RunningMode.BATCH_RUNNING_MODE:
            if name:        # a run without a name is not a row of the table
                self._batchCaseList.updateStatus(status, name)
            self._updateStatus(status)
        else:
            self._updateStatus(status)

    def _updateStatus(self, status):
        active = _run.is_active(status)
        self._ui.status.setText(self.tr(_run.status_text(status)))
        self._ui.id.setText('-')
        self._ui.createTime.setText('-')
        self._ui.cancelCalculation.setVisible(active)
        self._stopGroup.setVisible(active)
        self._ui.saveAndStopCalculation.setEnabled(active)
        for widget in (self._ui.userParametersGroup, self._ui.batchCases, self._ui.runningMode):
            widget.setDisabled(active)
        for button in (self._ui.generateAndRun, self._ui.runSolverOnly, self._ui.continueFromLatest,
                       self._ui.startBatchCalculation, self.btn_generate_config):
            button.setDisabled(active)
        reason = self.tr(_run.SOLVER_ACTIVE) if active else ''
        for button in (self._ui.generateAndRun, self._ui.runSolverOnly, self._ui.continueFromLatest,
                       self._ui.startBatchCalculation):
            button.setToolTip(reason)
        self._updateStatusTable()

    @qasync.asyncSlot()
    async def _caseLoaded(self, name):
        self._batchCaseList.setCurrentCase(name)

    def _updateUserParameters(self):
        self._userParameters = _run.user_parameters()
        self._noParameters.setVisible(not self._userParameters)

        self._ui.userParameterList.clear()
        for name, data in self._userParameters.items():
            item = ListItem(name, [f'{name} ({data["usages"]})', data['value']])
            for label in item.widgets():
                label.setWordWrap(True)
                label.setMinimumWidth(0)
                label.setToolTip(label.text())
            self._ui.userParameterList.addItem(item)

    @qasync.asyncSlot()
    async def _onSamplesGenerated(self, df):
        # the whole import is checked and planned before the list changes
        from .batch_import_plan import importBatchCases
        await importBatchCases(self, self._batchCaseList, df, self._dialog.isClearChecked(),
                               design=_designOf(self._dialog, df))

    def _exportBatchCase(self, file):
        """Write the stored batch table (run.batch.export, the operation an API client calls)."""
        from su2flow_ui.commands import session
        from su2flow_ui.commands.errors import CommandError
        try:
            session().call('run.batch.export', {'dest': file})
        except CommandError as exc:
            cause = getattr(exc, 'cause', None)
            if isinstance(cause, BaseException):
                raise cause from exc
            raise

    @qasync.asyncSlot()
    async def _importBatchCase(self):
        # AJ BA P0-02 / P2-01: validate, confirm replacements, then commit; the list
        # is kept on any refusal or failure
        from .batch_import_plan import importBatchCases
        await importBatchCases(self, self._batchCaseList, self._dialog.cases(), self._dialog.isClearChecked(),
                               self._facade.load_live_case)

    def _showDesignRecord(self, record):
        """How the batch was made (method, seed, samples), as one read-only line above the list."""
        from .batch_design_record import designLine
        self.batchDesignRecord.setText(designLine(record))
        self.batchDesignRecord.setVisible(bool(self._batchCaseList._cases))

    def closeEvent(self, event):
        self._disconnectSignalsSlots()
        self._batchCaseList.close()

        super().closeEvent(event)

    def _fit420(self):
        """Fit the fixed 420 px panel, with the shell's one scroll bar."""
        from su2flow_ui.view.solution.panel_fit import ExpandTableButton, fitPanel, fitTable, inlineScrollArea
        inlineScrollArea(self._ui)
        self._ui.calculation.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._ui.horizontalLayout_4.setStretch(0, 1)
        self._ui.horizontalLayout_4.setStretch(1, 0)
        self._ui.runSolverOnlyFootnote.setWordWrap(True)
        self._ui.runSolverOnlyFootnote.setMinimumWidth(0)
        self._ui.saveAndStopCalculation.setToolTip(
            self.tr('Stop the run. The checkpoints that the solver has already written are kept.'))
        self.statusTable.setObjectName('statusTable')
        fitTable(self.statusTable)
        self.expandStatusTable = ExpandTableButton(self.statusTable, self.tr('Item / Status / Details'), self)
        fitPanel(self, self._ui)

    def _arrange(self):
        """Running mode, Process, Start (or Batch Cases), Stop, User Parameters, Configuration tools."""
        from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
        ui = self._ui
        column = ui.verticalLayout_9
        outer = ui.verticalLayout_7

        # Running mode, at the top (disabled while a run is active)
        modeRow = ui.horizontalLayout_3
        while modeRow.count():
            modeRow.takeAt(0)
        caption = QLabel(self.tr('Running mode'), ui.runningMode)
        caption.setObjectName('gw6RunningModeLabel')
        modeRow.addWidget(caption)
        self._modeGroup = QButtonGroup(self)
        self._modeGroup.setExclusive(True)
        for button in (ui.toLiveMode, ui.toBatchMode):
            button.setCheckable(True)
            button.setAutoDefault(False)
            self._modeGroup.addButton(button)
            modeRow.addWidget(button)
        modeRow.addStretch(1)
        ui.toLiveMode.setToolTip(self.tr('Run the open case (Generate & Run, Continue, Run Solver Only).'))
        ui.toBatchMode.setToolTip(self.tr('Run a list of cases built from the user parameters.'))
        outer.removeWidget(ui.runningMode)
        outer.insertWidget(0, ui.runningMode)

        # Process: the run and its steps
        ui.groupBox_2.setTitle(self.tr('Process'))
        ui.label_2.setText(self.tr('ID'))
        ui.label_3.setText(self.tr('Started'))
        ui.label_4.setText(self.tr('Status'))
        expandRow = QHBoxLayout()
        expandRow.addStretch(1)
        expandRow.addWidget(self.expandStatusTable)
        ui.verticalLayout_5.addLayout(expandRow)
        ui.verticalLayout_5.addWidget(self.statusTable)

        # Start, with Run Solver Only in a closed Advanced section
        start = ui.groupBox_3
        start.setTitle(self.tr('Start'))
        startBox = ui.verticalLayout_6
        for w in (ui.cancelCalculation, ui.saveAndStopCalculation, ui.userParametersGroup,
                  ui.runSolverOnly, ui.runSolverOnlyFootnote):
            startBox.removeWidget(w)
        ui.generateAndRun.setText(self.tr('Generate && Run'))
        ui.runSolverOnly.setText(self.tr('Run Solver Only'))
        ui.runSolverOnlyFootnote.setText(self.tr(SAVED_CONFIGURATION_NOTE))
        advanced = CollapsibleGroup(self.tr('Advanced'), 'gw6RunAdvanced', start)
        body = QWidget(advanced)
        bodyBox = QVBoxLayout(body)
        bodyBox.setContentsMargins(0, 0, 0, 0)
        bodyBox.addWidget(ui.runSolverOnly)
        bodyBox.addWidget(ui.runSolverOnlyFootnote)
        advanced.setBodyWidget(body)
        advanced.setCollapsed(True)
        startBox.addWidget(advanced)
        self._startGroup = start

        # Batch Cases, in place of Start
        outer.removeWidget(ui.batchCases)
        column.insertWidget(column.indexOf(start) + 1, ui.batchCases)

        # Stop
        stop = QGroupBox(self.tr('Stop'), ui.calculation)
        stop.setObjectName('gw6StopGroup')
        self._stopGroup = stop      # an empty frame without a run, see _updateStatus
        stop.hide()
        stopRow = QHBoxLayout(stop)
        ui.saveAndStopCalculation.setText(self.tr('Save and Stop') + chr(10) + self.tr('(keep completed checkpoints)'))
        ui.cancelCalculation.setText(self.tr('Cancel Calculation') + chr(10) + self.tr('(as soon as possible)'))
        for w in (ui.saveAndStopCalculation, ui.cancelCalculation):
            stopRow.addWidget(w, 1)
        column.insertWidget(column.indexOf(ui.batchCases) + 1, stop)

        # User Parameters (its check box shows and hides the table)
        self._noParameters = QLabel(self.tr('Edit adds parameters.'), ui.userParameters, wordWrap=True)
        self._noParameters.setObjectName('noUserParameters')
        ui.verticalLayout_3.addWidget(self._noParameters)
        column.insertWidget(column.indexOf(stop) + 1, ui.userParametersGroup)

        # Configuration tools
        tools = QGroupBox(self.tr('Configuration tools'), ui.calculation)
        tools.setObjectName('gw6ConfigTools')
        toolsRow = QHBoxLayout(tools)
        for button in (self.btn_generate_config, self.btn_show_config, self.btn_validate_config):
            toolsRow.addWidget(button, 1)
        column.insertWidget(column.indexOf(ui.userParametersGroup) + 1, tools)


def _designOf(dialog, df):
    """The record that Generate Samples built for the design just imported."""
    info = {}
    try:
        info = dialog.designInfo()
    except Exception:  # noqa: BLE001 - fall back to the record on the table
        logger.debug('No design record from the dialog', exc_info=True)
    return info or dict(getattr(df, 'attrs', {}).get('doe', {}) or {}) or None
