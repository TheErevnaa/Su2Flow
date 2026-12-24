#!/usr/bin/env python
# -*- coding: utf-8 -*-

import qasync
from PySide6.QtWidgets import QDialog
from su2flow_ui.view.results.reports.report_runner import ReportError, formatValue
from widgets.async_message_box import AsyncMessageBox
from widgets.progress_dialog import ProgressDialog
from widgets.selector_dialog import SelectorDialog

from su2flow_ui.base.field import Field
from su2flow_ui.coredb.cell_zone_db import CellZoneDB
from su2flow_ui.coredb.monitor_db import MonitorDB
import logging
from su2flow_ui.case_io.report_types import VolumeReportType
logger = logging.getLogger(__name__)
from su2flow_ui.view.results.reports import report_units
from su2flow_ui.view.results.reports.report_export import attachExportButtons
from su2flow_ui.view.results.reports.report_definition_adapter import saveReportDefinitionOptions
from su2flow_ui.view.widgets.post_field_selector import connectFieldsToComponents
from su2flow_ui.view.widgets.post_field_selector import loadPostProcessReportFieldsComboBox as loadFieldsComboBox
from .volume_report_dialog_ui import Ui_VolumeReportDialog


class VolumeReportDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)

        self._ui = Ui_VolumeReportDialog()
        self._ui.setupUi(self)

        self._volume = None
        self._lastRows = []

        for t in VolumeReportType:
            self._ui.reportType.addItem(MonitorDB.volumeReportTypeToText(t), t)

        loadFieldsComboBox(self._ui.fieldVariable)

        self._connectSignalsSlots()
        attachExportButtons(self, self._ui.horizontalLayout_3,
                            self.tr('Export Volume Report'),
                            self._exportHeaders, self._exportRows)

        self._load()

    def _connectSignalsSlots(self):
        # self._ui.reportType.currentIndexChanged.connect(self._updateInputFields)
        self._ui.select.clicked.connect(self._selectVolumes)
        self._ui.compute.clicked.connect(self._compute)
        self._ui.close.clicked.connect(self._accept)

        connectFieldsToComponents(self._ui.fieldVariable, self._ui.fieldComponent)

    def _load(self):
        pass

    @qasync.asyncSlot()
    async def _accept(self):
        self.accept()

    def _inputRefusal(self, reportType):
        """Why Compute cannot run on the selection, or None (W1-A weighting gate)."""
        if not self._volume:
            return self.tr('Select Volume.')
        return None

    def _exportHeaders(self):
        """D-21: the location columns stay empty for the non-location report types."""
        return ['volume', 'reportType', 'field', 'component', 'value',
                'locationX', 'locationY', 'locationZ', 'cell', 'unit']

    def _exportRows(self):
        return list(self._lastRows)

    def _setVolume(self, volume):
        self._volume = volume
        self._ui.volume.setText(CellZoneDB.getCellZoneText(volume))

    def _selectVolumes(self):
        self._dialog = SelectorDialog(self, self.tr("Select Cell Zone"), self.tr("Select Cell Zone"),
                                      CellZoneDB.getCellZoneSelectorItems())
        self._dialog.open()
        self._dialog.accepted.connect(self._volumeChanged)

    def _volumeChanged(self):
        self._setVolume(self._dialog.selectedItem())

    def applyReportDefinitionOptions(self, options: dict):
        if options.get('volumeId'):
            self._setVolume(options.get('volumeId'))
        self._setComboByValue(self._ui.reportType, options.get('reportType'))
        self._setFieldCombo(self._ui.fieldVariable, options.get('fieldCategory'),
                            options.get('fieldCodeName'))
        self._setComboByName(self._ui.fieldComponent,
                             options.get('fieldComponent'))

    def reportDefinitionOptions(self) -> dict:
        field: Field = self._ui.fieldVariable.currentData()
        component = self._ui.fieldComponent.currentData()
        reportType = self._ui.reportType.currentData()
        return {
            'volumeId': self._volume or '',
            'reportType': getattr(reportType, 'value', str(reportType)),
            'fieldCategory': getattr(getattr(field, 'category', None), 'value', ''),
            'fieldCodeName': getattr(field, 'codeName', ''),
            'fieldComponent': getattr(component, 'name', str(component)),
        }

    @staticmethod
    def _setComboByValue(combo, value):
        if not value:
            return
        for i in range(combo.count()):
            data = combo.itemData(i)
            if getattr(data, 'value', str(data)) == value:
                combo.setCurrentIndex(i)
                return

    @staticmethod
    def _setFieldCombo(combo, category, codeName):
        if not category or not codeName:
            return
        for i in range(combo.count()):
            field = combo.itemData(i)
            if (getattr(getattr(field, 'category', None), 'value', '') == category
                    and getattr(field, 'codeName', '') == codeName):
                combo.setCurrentIndex(i)
                return

    @staticmethod
    def _setComboByName(combo, name):
        if not name:
            return
        for i in range(combo.count()):
            data = combo.itemData(i)
            if getattr(data, 'name', str(data)) == name:
                combo.setCurrentIndex(i)
                return



def _resultText(value, location, cell, unit='') -> str:
    """The displayed result: the value with its unit, and where a min/max-location
    type found it (D-21)."""
    text = report_units.withUnit(formatValue(value), unit)
    if location is None:
        return text
    where = ' '.join(formatValue(c) for c in location)
    return f'{text} at ({where})' + ('' if cell is None else f', cell {int(cell)}')






from su2flow_ui.view.results.reports.surface_report_dialog import (  # noqa: E402
    computeThroughOperation, operationErrorText, resultNumber)


def _operationLocation(result):
    """((x, y, z), cell) of the operation's min/max-location row, or (None, None):
    the same pair _location reads from the run's row."""
    headers = list(result.headers or ())
    row = result.rows[0]
    if 'Location x' not in headers:
        return None, None
    at = headers.index('Location x')
    location = tuple(float(c) for c in row[at:at + 3])
    cell = float(row[headers.index('Cell')]) if 'Cell' in headers else None
    return location, cell


async def _computeThroughOperation(self):
    saveReportDefinitionOptions(self)
    self._ui.compute.setEnabled(False)
    reportType = self._ui.reportType.currentData()
    field = self._ui.fieldVariable.currentData()
    fieldComponent = self._ui.fieldComponent.currentData()
    if refusal := self._inputRefusal(reportType):
        await AsyncMessageBox().information(self, self.tr('Input Error'), refusal)
        self._ui.compute.setEnabled(True)
        return
    self._ui.resultValue.setText('Calculating...')
    progressDialog = ProgressDialog(self, self.tr('Volume Report'), openDelay=500)
    progressDialog.setLabelText(self.tr('Generating Report...'))
    progressDialog.open()
    try:
        result = await computeThroughOperation('volume', self.reportDefinitionOptions())
        value = resultNumber(result, 0, 1)
        location, cell = _operationLocation(result)
    except Exception as e:
        if not isinstance(e, ReportError):
            logger.info('volume report refused: %s', e)
        progressDialog.abort(self.tr('Computing failed'))
        self._ui.resultValue.setText('')
        self._lastRows = []
        self._ui.compute.setEnabled(True)
        await AsyncMessageBox().warning(self, self.tr('Computing failed'), operationErrorText(e))
        return
    unit = report_units.resultUnit(result)
    self._ui.resultValue.setText(_resultText(value, location, cell, unit))
    self._lastRows = [[CellZoneDB.getCellZoneText(self._volume),
                       MonitorDB.volumeReportTypeToText(reportType) or reportType.value,
                       field.text,
                       getattr(fieldComponent, 'name', str(fieldComponent)),
                       value, *(location or (None, None, None)), cell, unit]]
    progressDialog.finish(self.tr('Calculation Completed'))
    self._ui.compute.setEnabled(True)


VolumeReportDialog._compute = qasync.asyncSlot()(_computeThroughOperation)
from su2flow_ui.view.results.reports.d1_guard import guardComputeSlot  # noqa: E402

guardComputeSlot(VolumeReportDialog, '_compute', 'volume report')


from su2flow_ui.view.results.reports import report_regroup as _gw6Regroup  # noqa: E402

_gw6Regroup.install(VolumeReportDialog)
