# -*- coding: utf-8 -*-
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


import qasync
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from su2flow_ui.base.report.report import FunctionObjectReportConfiguration, ReportManager
from su2flow_ui.base.expression.expression import ExpressionManager
from su2flow_ui.base.xml_helper import Vector
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.boundary_db import BoundaryDB
from su2flow_ui.case_io.expression_resolver import expression_field_name
from su2flow_ui.services.results_api._quantity import functionSpecs
from su2flow_ui.view.results.reports.report_export import attachExportButtons
from su2flow_ui.view.widgets.region_objects_selector import BoundariesSelector
from su2flow_ui.view.results.reports.report_runner import formatValue
from su2flow_core.pfloat import PFloat
from widgets.async_message_box import AsyncMessageBox, plainTitle


class FunctionObjectReportDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(self.tr('Function Report'))
        self._patches: list[str] = []
        self._expressionRefs: list[str] = []
        self._lastStatus = self.tr('Not run')
        self._dialog = None

        self._functionObject = QComboBox(self)
        self._functionObject.setObjectName('functionObject')
        self._savedReports = QComboBox(self)
        self._savedReports.setObjectName('savedReports')
        self._name = QLineEdit(self)
        self._name.setObjectName('name')
        self._region = QComboBox(self)
        self._region.setObjectName('region')
        self._fields = QLineEdit(self)
        self._fields.setObjectName('fields')
        self._fieldSelector = QComboBox(self)
        self._fieldSelector.setObjectName('fieldSelector')
        self._addField = QPushButton(self.tr('Add Field'), self)
        self._addField.setObjectName('addField')
        self._expressionSelector = QComboBox(self)
        self._expressionSelector.setObjectName('expressionSelector')
        self._addExpression = QPushButton(self.tr('Add Expression'), self)
        self._addExpression.setObjectName('addExpression')
        self._expressionRefsLabel = QLabel(self.tr('None'), self)
        self._direction = QLineEdit('1 0 0', self)
        self._direction.setObjectName('direction')
        self._layers = QLineEdit('3', self)
        self._layers.setObjectName('layers')
        self._patchesLabel = QLabel(self.tr('None'), self)
        self._selectPatches = QPushButton(self.tr('Select'), self)
        self._selectPatches.setObjectName('selectPatches')
        self._description = QLabel(self)
        self._description.setWordWrap(True)

        # Read-only preview of what the report reads from the loaded results.
        self._previewGroup = QGroupBox(self.tr('Function (preview)'), self)
        _previewForm = QFormLayout(self._previewGroup)
        self._previewType = QLabel(self)
        self._previewRegion = QLabel(self)
        self._previewFields = QLabel(self)
        self._previewFields.setWordWrap(True)
        self._previewPatches = QLabel(self)
        self._previewPatches.setWordWrap(True)
        self._previewOutput = QLabel(self)
        self._previewOutput.setWordWrap(True)
        self._previewTiming = QLabel(self)
        _previewForm.addRow(self.tr('Type:'), self._previewType)
        _previewForm.addRow(self.tr('Zone:'), self._previewRegion)
        _previewForm.addRow(self.tr('Fields:'), self._previewFields)
        _previewForm.addRow(self.tr('Markers:'), self._previewPatches)
        _previewForm.addRow(self.tr('Output:'), self._previewOutput)
        _previewForm.addRow(self.tr('Time:'), self._previewTiming)

        self._compute = QPushButton(self.tr('Compute'), self)
        self._compute.setObjectName('compute')
        self._save = QPushButton(self.tr('Save'), self)
        self._save.setObjectName('save')
        self._delete = QPushButton(self.tr('Delete'), self)
        self._delete.setObjectName('delete')
        self._close = QPushButton(self.tr('Close'), self)
        self._close.setObjectName('close')

        self._loadFunctionObjects()
        self._loadRegions()
        self._loadFields()
        self._loadExpressions()
        self._loadSavedReports()

        patchLayout = QHBoxLayout()
        patchLayout.addWidget(self._patchesLabel, 1)
        patchLayout.addWidget(self._selectPatches)

        form = QFormLayout()
        form.addRow(self.tr('Saved'), self._savedReports)
        form.addRow(self.tr('Name'), self._name)
        form.addRow(self.tr('Function'), self._functionObject)
        form.addRow(self.tr('Zone'), self._region)
        form.addRow(self.tr('Boundaries'), patchLayout)
        form.addRow(self.tr('Fields'), self._fields)
        fieldLayout = QHBoxLayout()
        fieldLayout.addWidget(self._fieldSelector, 1)
        fieldLayout.addWidget(self._addField)
        form.addRow(self.tr('Available Fields'), fieldLayout)
        expressionLayout = QHBoxLayout()
        expressionLayout.addWidget(self._expressionSelector, 1)
        expressionLayout.addWidget(self._addExpression)
        form.addRow(self.tr('Saved Expressions'), expressionLayout)
        form.addRow(self.tr('Expression Fields'), _expressionRefsRow(self))   # FA-A78-20: + Remove
        form.addRow(self.tr('Direction'), self._direction)
        form.addRow(self.tr('Layers'), self._layers)

        group = QGroupBox(self.tr('Report'), self)
        group.setLayout(form)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self._save)
        buttons.addWidget(self._delete)
        buttons.addWidget(self._compute)
        buttons.addWidget(self._close)
        attachExportButtons(self, buttons,
                            self.tr('Export Function Report'),
                            self._exportHeaders, self._exportRows,
                            insertIndex=3)

        layout = QVBoxLayout(self)
        layout.addWidget(group)
        from su2flow_ui.view.widgets.xyz_boxes import replaceField
        replaceField(self._direction, separator=' ')       # it needs the layout of the dialog
        layout.addWidget(self._description)
        layout.addWidget(self._previewGroup)
        layout.addLayout(buttons)

        self._region.currentIndexChanged.connect(self._updatePreview)
        self._fields.textChanged.connect(self._updatePreview)
        self._functionObject.currentIndexChanged.connect(self._updateFunctionObjectUi)
        self._savedReports.currentIndexChanged.connect(self._savedReportChanged)
        self._addField.clicked.connect(self._addSelectedField)
        self._addExpression.clicked.connect(self._addSelectedExpression)
        self._selectPatches.clicked.connect(self._selectBoundaries)
        self._save.clicked.connect(self._saveReport)
        self._delete.clicked.connect(self._deleteReport)
        self._compute.clicked.connect(self._computeReport)
        self._close.clicked.connect(self.close)
        self._updateFunctionObjectUi()

    def _loadFunctionObjects(self):
        # Plan R2: group report-capable specs by category with disabled header
        # rows, so the (previously flat) selector is discoverable. by_workflow
        # already returns specs sorted by (category, display_name).
        for key, name in functionSpecs():
            self._functionObject.addItem(name, key)

    def _loadRegions(self):
        self._region.addItem('', '')
        if coredb.loaded():
            for rname in CoreDBReader().getRegions():
                self._region.addItem(rname or self.tr('Default zone'), rname)

    def _loadFields(self):
        self._fieldSelector.clear()

    def _loadExpressions(self):
        self._expressionSelector.clear()
        for expression in ExpressionManager.getExpressions():
            self._expressionSelector.addItem(expression.name, expression)

    def _loadSavedReports(self):
        self._savedReports.blockSignals(True)
        self._savedReports.clear()
        self._savedReports.addItem(self.tr('New Report'), None)
        for report in ReportManager.getFunctionObjectReports():
            self._savedReports.addItem(report.name, report)
        self._savedReports.blockSignals(False)
        self._name.setText(ReportManager.newName())

    def _savedReportChanged(self):
        report = self._savedReports.currentData()
        if report is None:
            self._name.setText(ReportManager.newName())
            self._setExpressionRefs([])
            return
        self._name.setText(report.name)
        self._functionObject.setCurrentIndex(self._functionObject.findData(report.functionObjectKey))
        self._region.setCurrentIndex(max(0, self._region.findData(report.region)))
        self._fields.setText(' '.join(report.fields))
        self._setExpressionRefs(report.expressionRefs)
        self._direction.setText(' '.join(str(v) for v in report.direction.toFloatList()))
        self._layers.setText(str(report.layerCount))
        self._patches = report.patches
        self._patchesLabel.setText(', '.join(BoundaryDB.getBoundaryText(bcid) for bcid in self._patches)
                                   if self._patches else self.tr('None'))

    def _updateFunctionObjectUi(self):
        self._updatePreview()

    def _updatePreview(self):
        """``su2flow.quantity_function_form`` fills the preview for the open SU2 project."""

    def _exportHeaders(self):
        return ['key', 'value']

    def _exportRows(self):
        rows = [
            ['name', self._name.text().strip()],
            ['function', self._functionObject.currentText()],
            ['region', self._region.currentData()],
            ['patches', ', '.join(BoundaryDB.getBoundaryText(bcid)
                                  for bcid in self._patches)],
            ['fields', self._fields.text().strip()],
            ['expressions', self._expressionRefsLabel.text()],
            ['direction', self._direction.text().strip()],
            ['layers', self._layers.text().strip()],
            ['lastStatus', self._lastStatus],
        ]
        return rows + self._resultRows()

    def _currentReportConfig(self) -> FunctionObjectReportConfiguration:
        report = self._savedReports.currentData()
        direction = [float(item) for item in self._direction.text().replace(',', ' ').split()]
        data = report or FunctionObjectReportConfiguration.new(self._functionObject.currentData())
        data.name = self._name.text().strip() or ReportManager.newName()
        data.functionObjectKey = self._functionObject.currentData()
        data.region = self._region.currentData()
        data.patches = list(self._patches)
        data.fields = [item for item in self._fields.text().replace(',', ' ').split() if item]
        data.expressionRefs = list(self._expressionRefs)
        data.direction = Vector(*(PFloat(str(item)) for item in direction))
        data.layerCount = int(self._layers.text())
        return data

    def _missingRequiredInput(self):
        """The first missing or wrong input as text, or None; Compute and Save ask it."""
        if self._functionObject.currentData() is None:
            return self.tr('Select a function.')
        return self._invalidLayersOrDirectionMessage() or _blankRegionMessage(self) or self._regionMixMessage()

    def _saveReport(self):
        # Plan R2: gate save on required inputs (compute was already gated).
        message = self._missingRequiredInput()
        if message:
            QMessageBox.warning(self, plainTitle('Input Error'), message)
            return
        data = self._currentReportConfig()
        if self._savedReports.currentData() is None:
            _stored('fo_report_save', _reportDict(data), 'add')
        else:
            _stored('fo_report_save', _reportDict(data), 'update')
        self._loadSavedReports()
        self._savedReports.setCurrentIndex(self._savedReports.findText(data.name))

    def _deleteReport(self):
        report = self._savedReports.currentData()
        if report is None:
            return
        _stored('fo_report_delete', str(report.uuid))
        self._loadSavedReports()

    def _selectBoundaries(self):
        self._dialog = BoundariesSelector(self, self._patches)
        self._dialog.accepted.connect(self._boundariesChanged)
        self._dialog.open()

    def _addSelectedField(self):
        fieldName = self._fieldSelector.currentData()
        if not fieldName:
            return
        fields = [item for item in self._fields.text().replace(',', ' ').split() if item]
        if fieldName not in fields:
            fields.append(fieldName)
        self._fields.setText(' '.join(fields))

    def _addSelectedExpression(self):
        expression = self._expressionSelector.currentData()
        if expression is None:
            return
        ref = str(expression.uuid)
        if ref not in self._expressionRefs:
            self._expressionRefs.append(ref)
        fields = [item for item in self._fields.text().replace(',', ' ').split() if item]
        fieldName = expression_field_name(expression)
        if fieldName not in fields:
            fields.append(fieldName)
        self._fields.setText(' '.join(fields))
        self._updateExpressionRefsLabel()

    def _setExpressionRefs(self, refs: list[str]):
        self._expressionRefs = list(refs)
        self._updateExpressionRefsLabel()

    def _updateExpressionRefsLabel(self):
        expressions = {str(expression.uuid): expression.name for expression in ExpressionManager.getExpressions()}
        names = [expressions.get(ref, ref) for ref in self._expressionRefs]
        self._expressionRefsLabel.setText(', '.join(names) if names else self.tr('None'))

    def _boundariesChanged(self):
        self._patches = self._dialog.selectedItems()
        if not self._patches:
            self._patchesLabel.setText(self.tr('None'))
        else:
            self._patchesLabel.setText(', '.join(BoundaryDB.getBoundaryText(bcid) for bcid in self._patches))
        region = self._dialog.region()
        if region is not None:
            index = self._region.findData(region)
            if index >= 0:
                self._region.setCurrentIndex(index)
        self._updatePreview()

    # -- W2-A (GFX-027 / D-29): the report shows what the function object wrote --

    def _invalidLayersOrDirectionMessage(self):
        """Direction and layer count are parsed by compute AND save; reject bad text first."""
        try:
            direction = [float(item) for item in self._direction.text().replace(',', ' ').split()]
        except ValueError:
            return self.tr('Direction must contain 3 numbers, e.g. "1 0 0".')
        if len(direction) != 3:
            return self.tr('Direction must contain 3 values.')
        try:
            layers = int(self._layers.text().strip())
        except ValueError:
            return self.tr('Layers must be a whole number, e.g. 3.')
        if layers < 1:
            return self.tr('Layers must be at least 1.')
        return None

    def _regionMixMessage(self):
        """GFX-FU-019: one report runs in ONE region.  The region combo can be
        changed after patches were picked, and an expression keeps its own
        region; either would emit a report for one region over patches or a
        field of another, so the selection is refused before anything runs."""
        from su2flow_ui.case_io.expression_resolver import expressions_by_uuid
        region = self._region.currentData() or ''
        shown = region or self.tr('Default zone')
        foreign = [f'{BoundaryDB.getBoundaryRegion(bcid) or ""}:{BoundaryDB.getBoundaryName(bcid)}'
                   for bcid in self._patches if (BoundaryDB.getBoundaryRegion(bcid) or '') != region]
        if foreign:
            return self.tr('The selected boundaries are not in zone "{}": {}. '
                           'Select boundaries of that zone, or change the zone.').format(
                shown, ', '.join(foreign))
        foreign = [f'{expression.name} ({expression.region})'
                   for expression in expressions_by_uuid(self._expressionRefs)
                   if expression.region and expression.region != region]
        if foreign:
            return self.tr('The selected expressions are defined in another zone than "{}": {}.').format(
                shown, ', '.join(foreign))
        return None

    def _resultRows(self):
        return [[f'{fileName}: {quantity}', value]
                for fileName, quantity, value in getattr(self, '_resultRowsData', [])]


from su2flow_ui.coredb.coredb_reader import CoreDBReader  # noqa: E402  W3-B


def _blankRegionMessage(dialog) -> str | None:
    """GFX-FU-033: the blank region entry means the default (unnamed) region.
    A multi-region case has none, so a region must be chosen."""
    if dialog._region.currentData():
        return None
    try:
        regions = CoreDBReader().getRegions()
    except Exception:
        return None
    if regions and '' not in regions:
        return dialog.tr('Select a zone.')
    return None


# ---------------------------------------------------------------------------
# W4 REP unique report names (S-OVR at EOF): ReportManager now refuses a
# name another saved report uses; the Save button shows that refusal
# instead of letting it escape the Qt slot.
_w4OriginalSaveReport = FunctionObjectReportDialog._saveReport


def _w4SaveReport(self):
    from su2flow_ui.base.report.report import DuplicateReportName
    try:
        return _w4OriginalSaveReport(self)
    except DuplicateReportName as exc:
        QMessageBox.warning(self, plainTitle('Input Error'), str(exc))
        return None


_w4SaveReport.__wrapped__ = _w4OriginalSaveReport
FunctionObjectReportDialog._saveReport = _w4SaveReport




# W4 REP Phase F: renaming a saved report here (edit Name, Save) refuses an
# empty name the way results().reports.rename does ('a report name is
# required'); before, a blank Name silently renamed the report to a generated
# 'report-N'.  A NEW report with a blank Name still takes the generated name,
# as reports.create does.
_saveReportAnyName = FunctionObjectReportDialog._saveReport


def _saveReportNamed(self):
    if self._savedReports.currentData() is not None and not self._name.text().strip():
        QMessageBox.warning(self, plainTitle('Input Error'), self.tr('a report name is required'))
        return None
    return _saveReportAnyName(self)


_saveReportNamed.__wrapped__ = _saveReportAnyName
FunctionObjectReportDialog._saveReport = _saveReportNamed


_missingRequiredInputAnyExpression = FunctionObjectReportDialog._missingRequiredInput


def _missingRequiredInputKnownExpressions(self):
    from su2flow_ui.services.results_api import _quantity as qc
    missing = qc.missingExpressionRefs(self._expressionRefs)
    if missing:
        return str(qc.ExpressionRefRefusal(missing))
    return _missingRequiredInputAnyExpression(self)


FunctionObjectReportDialog._missingRequiredInput = _missingRequiredInputKnownExpressions


# P3 REP-09: a saved Results-workspace definition (kind 'functionObject') is
# applied when the dialog opens and written back on Compute, as the force and
# surface dialogs do (report_definition_adapter).  The options are the
# Quantities form's (quantities_page._foOptions): key, region, patches (bcids),
# fields, expressionRefs, dirX/dirY/dirZ, layerCount.
from su2flow_ui.view.results.reports.report_definition_adapter import saveReportDefinitionOptions  # noqa: E402


def _applyReportDefinitionOptions(self, options: dict):
    key = options.get('key') or options.get('functionObjectKey')
    if key:
        index = self._functionObject.findData(key)
        if index >= 0:
            self._functionObject.setCurrentIndex(index)
    if 'region' in options:
        self._region.setCurrentIndex(max(0, self._region.findData(options.get('region') or '')))
    patches = options.get('patches')
    if patches is not None:
        self._patches = [str(p) for p in (patches.split() if isinstance(patches, str) else patches) if p]
        self._patchesLabel.setText(', '.join(BoundaryDB.getBoundaryText(bcid) for bcid in self._patches)
                                   if self._patches else self.tr('None'))
    fields = options.get('fields')
    if fields is not None:
        self._fields.setText(fields if isinstance(fields, str) else ' '.join(fields))
    refs = options.get('expressionRefs')
    if refs is not None:
        self._setExpressionRefs(refs.split() if isinstance(refs, str) else list(refs))
    direction = [options.get(k) for k in ('dirX', 'dirY', 'dirZ')]
    if all(v not in (None, '') for v in direction):
        self._direction.setText(' '.join(str(v) for v in direction))
    elif options.get('direction'):
        value = options['direction']
        self._direction.setText(value if isinstance(value, str) else ' '.join(str(v) for v in value))
    if options.get('layerCount') not in (None, ''):
        self._layers.setText(str(options['layerCount']))
    self._updatePreview()


def _reportDefinitionOptions(self) -> dict:
    direction = self._direction.text().replace(',', ' ').split()
    direction = (direction + ['', '', ''])[:3] if len(direction) <= 3 else [' '.join(direction), '', '']
    return {'key': self._functionObject.currentData() or '',
            'region': self._region.currentData() or '',
            'patches': ' '.join(str(p) for p in self._patches),
            'fields': ' '.join(f for f in self._fields.text().replace(',', ' ').split() if f),
            'expressionRefs': ' '.join(self._expressionRefs),
            'dirX': direction[0], 'dirY': direction[1], 'dirZ': direction[2],
            'layerCount': self._layers.text().strip()}


FunctionObjectReportDialog.applyReportDefinitionOptions = _applyReportDefinitionOptions
FunctionObjectReportDialog.reportDefinitionOptions = _reportDefinitionOptions

def _expressionRefsRow(dialog):
    """FA-A78-20: the Expression Fields row: the linked expressions and a
    Remove button that unlinks them all and takes their fields out of Fields
    (before, only New Report cleared them and Compute merged them back in)."""
    from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget
    row = QWidget(dialog)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(dialog._expressionRefsLabel, 1)
    remove = QPushButton(dialog.tr('Remove'), row)
    remove.setObjectName('removeExpressions')
    remove.clicked.connect(lambda: _removeExpressionRefs(dialog))
    layout.addWidget(remove)
    dialog._removeExpressions = remove
    return row


def _removeExpressionRefs(dialog):
    from su2flow_ui.case_io.expression_resolver import expressions_by_uuid as _byUuid
    try:
        names = {expression_field_name(x) for x in _byUuid(dialog._expressionRefs)}
    except Exception:   # noqa: BLE001 - an expression already deleted: its ref goes anyway
        names = set()
    fields = [f for f in dialog._fields.text().replace(',', ' ').split() if f and f not in names]
    dialog._fields.setText(' '.join(fields))
    dialog._setExpressionRefs([])


# ---------------------------------------------------------------------------
# Save and Delete write through ``commands.results_reports.ops``
# (fo_report_save / fo_report_delete), one transaction each.
# A refusal reaches the slot -- and the W4 wrapper above that shows a
# duplicate name -- as the store's own exception, as before.
def _stored(name, *args):
    from su2flow_ui.commands import CommandError
    from su2flow_ui.commands.results_reports import ops
    try:
        return getattr(ops, name)(*args)
    except CommandError as exc:
        raise (exc.cause or exc) from None


def _reportDict(data) -> dict:
    """The report the dialog holds, as the operation's plain dict."""
    return {'uuid': str(data.uuid), 'name': data.name, 'functionObjectKey': data.functionObjectKey,
            'region': data.region, 'patches': list(data.patches), 'fields': list(data.fields),
            'expressionRefs': list(data.expressionRefs),
            'direction': [float(data.direction.x), float(data.direction.y), float(data.direction.z)],
            'layerCount': data.layerCount, 'lastValue': data.lastValue}


# ---------------------------------------------------------------------------
from su2flow_ui.view.results.reports.surface_report_dialog import (  # noqa: E402
    computeThroughOperation, operationErrorText)

def _showResultRows(self, rows):
    """Fill the results table from (file, quantity, value) rows."""
    from PySide6.QtWidgets import QTableWidget, QTableWidgetItem
    rows = [tuple(r) for r in (rows or ())]
    if getattr(self, '_results', None) is None:
        self._results = QTableWidget(0, 3, self)
        self._results.setObjectName('results')
        self._results.setHorizontalHeaderLabels([self.tr('File'), self.tr('Quantity'), self.tr('Value')])
        self._results.horizontalHeader().setStretchLastSection(True)
        self.layout().insertWidget(self.layout().count() - 1, self._results)
    self._resultRowsData = rows
    self._results.setRowCount(len(rows))
    for row, (fileName, quantity, value) in enumerate(rows):
        for column, text in enumerate((fileName, quantity, formatValue(value))):
            self._results.setItem(row, column, QTableWidgetItem(text))
    self._results.resizeColumnsToContents()


FunctionObjectReportDialog._showResultRows = _showResultRows

async def _computeReportThroughOperation(self):
    message = self._missingRequiredInput()
    if message:
        await AsyncMessageBox().information(self, self.tr('Input Error'), message)
        return
    self._compute.setEnabled(False)
    try:
        result = await computeThroughOperation('functionObject', self.reportDefinitionOptions())
    except Exception as e:
        logger.info('function report refused: %s', e)
        self._lastStatus = self.tr('Failed')
        self._showResultRows([])
        await AsyncMessageBox().warning(self, self.tr('Computing failed'), operationErrorText(e))
        return
    finally:
        self._compute.setEnabled(True)
    self._lastStatus = self.tr('Completed')
    self._showResultRows(getattr(result, 'file_rows', ()) or ())


_computeReportUnsaved = _computeReportThroughOperation


@qasync.asyncSlot()
async def _computeReport(self, *_signalArgs):
    saveReportDefinitionOptions(self)
    return await _computeReportUnsaved(self)


FunctionObjectReportDialog._computeReport = _computeReport
from su2flow_ui.view.results.reports.d1_guard import guardComputeSlot  # noqa: E402

guardComputeSlot(FunctionObjectReportDialog, '_computeReport', 'function report')


from su2flow_ui.view.results.reports import report_regroup as _gw6Regroup  # noqa: E402

_gw6Regroup.install(FunctionObjectReportDialog)
