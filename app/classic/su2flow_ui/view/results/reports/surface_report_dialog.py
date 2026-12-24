#!/usr/bin/env python
# -*- coding: utf-8 -*-
import uuid

import qasync
from PySide6.QtWidgets import QDialog
from su2flow_ui.view.results.reports.report_runner import ReportError, errorText, formatValue
from widgets.async_message_box import AsyncMessageBox
from widgets.progress_dialog import ProgressDialog
from widgets.selector_dialog import SelectorDialog, SelectorItem

from su2flow_ui.base.constants import FieldType, VectorComponent
from su2flow_ui.base.field import VELOCITY, Field
from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
from su2flow_ui.coredb.boundary_db import BoundaryDB
from su2flow_ui.coredb.monitor_db import MonitorDB
import logging
from su2flow_ui.case_io.report_types import sampledSurfaceRefusal, singleValueSurfaceReportTypes  # noqa: E501 AK P303
from su2flow_ui.case_io.report_types import SurfaceReportType
from su2flow_ui.case_io.report_types import isScaffoldReportable
logger = logging.getLogger(__name__)
from su2flow_ui.view.results.reports import report_units
from su2flow_ui.view.results.reports.report_export import attachExportButtons
from su2flow_ui.view.results.reports.report_definition_adapter import saveReportDefinitionOptions
from su2flow_ui.view.widgets.post_field_selector import connectFieldsToComponents
from su2flow_ui.view.widgets.post_field_selector import loadPostProcessReportFieldsComboBox as loadFieldsComboBox

from .surface_report_dialog_ui import Ui_SurfaceReportDialog


class SurfaceReportDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)

        self._ui = Ui_SurfaceReportDialog()
        self._ui.setupUi(self)

        self._surface = None
        self._lastRows = []

        for t in singleValueSurfaceReportTypes():  # AK P303: this dialog shows one value per surface
            text: str = MonitorDB.surfaceReportTypeToText(t) or ''
            self._ui.reportType.addItem(text, t)

        loadFieldsComboBox(self._ui.field)

        self._ui.field.setCurrentIndex(0)

        field: Field = self._ui.field.currentData()
        if field.type == FieldType.VECTOR:
            self._ui.fieldComponent.setEnabled(True)
            self._ui.fieldComponent.setCurrentIndex(0)
        else:
            self._ui.fieldComponent.setEnabled(False)

        self._connectSignalsSlots()
        attachExportButtons(self, self._ui.horizontalLayout_2,
                            self.tr('Export Surface Report'),
                            self._exportHeaders, self._exportRows)

        self._load()

    def _connectSignalsSlots(self):
        self._ui.select.clicked.connect(self._selectSurface)
        self._ui.reportType.currentIndexChanged.connect(self._updateInputFields)
        self._ui.field.currentIndexChanged.connect(self._updateInputFields)
        self._ui.compute.clicked.connect(self._compute)
        self._ui.close.clicked.connect(self._accept)

        connectFieldsToComponents(self._ui.field, self._ui.fieldComponent)

    def _load(self):
        pass

    @qasync.asyncSlot()
    async def _accept(self):
        self.accept()

    def _inputRefusal(self, reportType):
        """Why Compute cannot run on the selection, or None (GFX-019; W1-A sampled gate)."""
        if not self._surface:
            return self.tr('Select Surface.')
        kind, ident = self._surface
        if kind == 'boundary':
            return None
        if ScaffoldsDB().findScaffold(ident) is None:
            return self.tr('The selected surface no longer exists. Select another one.')
        refusal = sampledSurfaceRefusal(reportType, '') or (
            None if isScaffoldReportable(ScaffoldsDB().findScaffold(ident)) else 'this surface cannot be sampled')
        if refusal:
            return (self.tr('This report type cannot run on this surface: ')
                    + refusal)
        return None

    def _scaffoldName(self, ident) -> str:
        """The scaffold's name, or a marker once it has been deleted (GFX-019)."""
        scaffold = ScaffoldsDB().findScaffold(ident)
        return scaffold.name if scaffold is not None else self.tr('(deleted surface)')

    def _exportHeaders(self):
        return ['surface', 'reportType', 'field', 'component', 'value', 'unit']

    def _exportRows(self):
        return list(self._lastRows)

    def _setSurface(self, surface):
        self._surface = surface; _offerRunnableTypes(self)   # the list holds only the types that run on this surface
        self._ui.surface.setText(self._surfaceLabel())

    def _surfaceLabel(self) -> str:
        if not self._surface:
            return ''
        kind, ident = self._surface
        if kind == 'boundary':
            return BoundaryDB.getBoundaryText(ident)
        return self._scaffoldName(ident)

    def _selectSurface(self):
        items = [SelectorItem(item.label, item.text, ('boundary', item.data))
                 for item in BoundaryDB.getBoundarySelectorItems()]
        for scaffold in ScaffoldsDB().getScaffolds().values():
            if isScaffoldReportable(scaffold):
                items.append(SelectorItem(scaffold.name, scaffold.name,
                                          ('scaffold', scaffold.uuid)))
        self._dialog = SelectorDialog(self, self.tr("Select Surface"), self.tr("Select Surface"),
                                      items)
        self._dialog.accepted.connect(self._surfaceChanged)
        self._dialog.open()

    def _surfaceChanged(self):
        self._setSurface(self._dialog.selectedItem())

    def _updateInputFields(self):
        reportType: SurfaceReportType = self._ui.reportType.currentData()

        if reportType in [SurfaceReportType.MASS_FLOW_RATE, SurfaceReportType.VOLUME_FLOW_RATE]:
            self._ui.field.setEnabled(False)
            index = self._ui.field.findData(VELOCITY)
            self._ui.field.setCurrentIndex(index)

            self._ui.fieldComponent.setEnabled(False)
            index = self._ui.fieldComponent.findData(VectorComponent.MAGNITUDE)
            self._ui.fieldComponent.setCurrentIndex(index)

        else:
            self._ui.field.setEnabled(True)
            field: Field = self._ui.field.currentData()

            if field.type == FieldType.VECTOR:
                self._ui.fieldComponent.setEnabled(True)
            else:
                self._ui.fieldComponent.setEnabled(False)

    def applyReportDefinitionOptions(self, options: dict):
        kind = options.get('surfaceKind')
        ident = options.get('surfaceId')
        if kind and ident:
            if kind == 'scaffold':
                try:
                    ident = uuid.UUID(str(ident))
                except Exception:
                    pass
            self._setSurface((kind, ident))
        self._setComboByValue(self._ui.reportType, options.get('reportType'))
        self._setFieldCombo(self._ui.field, options.get('fieldCategory'),
                            options.get('fieldCodeName'))
        self._setComboByName(self._ui.fieldComponent,
                             options.get('fieldComponent'))
        self._updateInputFields()

    def reportDefinitionOptions(self) -> dict:
        field: Field = self._ui.field.currentData()
        component = self._ui.fieldComponent.currentData()
        kind, ident = self._surface if self._surface else ('', '')
        reportType = self._ui.reportType.currentData()
        return {
            'surfaceKind': kind,
            'surfaceId': str(ident),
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






def _offerRunnableTypes(dialog) -> None:
    """The report types for the selected surface; a cut surface has no face flux."""
    combo = dialog._ui.reportType
    onScaffold = bool(dialog._surface) and dialog._surface[0] != 'boundary'
    wanted = [t for t in singleValueSurfaceReportTypes() if not (onScaffold and sampledSurfaceRefusal(t, ''))]
    if [combo.itemData(i) for i in range(combo.count())] == wanted:
        return
    current = combo.currentData()
    blocked = combo.blockSignals(True)
    combo.clear()
    for t in wanted:
        combo.addItem(MonitorDB.surfaceReportTypeToText(t) or '', t)
    combo.setCurrentIndex(wanted.index(current) if current in wanted else 0)
    combo.blockSignals(blocked)
    dialog._updateInputFields()


async def computeThroughOperation(kind: str, options: dict):
    """results.reports.compute of ``{'kind', 'options'}`` (the options the dialog
    saves), awaited to its ReportResult."""
    from su2flow_ui.commands import session
    spec = {'kind': kind, 'options': {str(k): v for k, v in (options or {}).items() if v is not None}}
    return await session().call_async('results.reports.compute', {'id_or_spec': spec}, raw=True)


def operationErrorText(exc) -> str:
    """The reason a refused or failed operation gives (each refused field's message),
    as the dialogs show a failure."""
    from su2flow_ui.commands import CommandError
    from su2flow_ui.view.results.reports.report_runner import boundedText
    if isinstance(exc, CommandError):
        errors = (getattr(exc, 'details', None) or {}).get('errors') or ()
        text = '\n'.join(str(e.get('message')) for e in errors if isinstance(e, dict) and e.get('message'))
        return boundedText(text or exc.message or exc.code)
    return errorText(exc)


def resultNumber(result, row: int = -1, column: int = 1):
    """The value of a ReportResult cell, or ReportError with the result's notes when
    the report gave none (a surface, volume or point the run wrote no number for)."""
    import numbers
    try:
        value = result.rows[row][column]
    except (IndexError, TypeError):
        value = None
    if isinstance(value, numbers.Real) and not isinstance(value, bool):
        return float(value)
    notes = [str(n) for n in (result.notes or ()) if n]
    raise ReportError('\n'.join(notes) or f'the report gave no value ({value!r})')


async def _computeThroughOperation(self):
    saveReportDefinitionOptions(self)
    self._ui.compute.setEnabled(False)
    reportType = self._ui.reportType.currentData()
    field = self._ui.field.currentData()
    fieldComponent = self._ui.fieldComponent.currentData()
    if refusal := self._inputRefusal(reportType):
        await AsyncMessageBox().information(self, self.tr("Input Error"), refusal)
        self._ui.compute.setEnabled(True)
        return
    progressDialog = ProgressDialog(self, self.tr('Surface Report'), openDelay=500)
    progressDialog.setLabelText(self.tr('Generating Report...'))
    progressDialog.open()
    try:
        result = await computeThroughOperation('surface', self.reportDefinitionOptions())
        value = resultNumber(result)            # the Total row: the surface's value, shown as displayed
    except Exception as e:
        if not isinstance(e, ReportError):
            logger.info('surface report refused: %s', e)
        progressDialog.abort(self.tr('Computing failed'))
        self._ui.resultValue.setText('')
        self._lastRows = []
        self._ui.compute.setEnabled(True)
        await AsyncMessageBox().warning(self, self.tr('Computing failed'), operationErrorText(e))
        return
    unit = report_units.resultUnit(result, -1)
    self._ui.resultValue.setText(report_units.withUnit(formatValue(value), unit))
    self._lastRows = [[self._surfaceLabel(),
                       MonitorDB.surfaceReportTypeToText(reportType) or reportType.value,
                       field.text,
                       getattr(fieldComponent, 'name', str(fieldComponent)),
                       value, unit]]
    progressDialog.finish(self.tr('Calculation Completed'))
    self._ui.compute.setEnabled(True)


SurfaceReportDialog._compute = qasync.asyncSlot()(_computeThroughOperation)
from su2flow_ui.view.results.reports.d1_guard import guardComputeSlot  # noqa: E402

guardComputeSlot(SurfaceReportDialog, '_compute', 'surface report')


from su2flow_ui.view.results.reports import report_regroup as _gw6Regroup  # noqa: E402

_gw6Regroup.install(SurfaceReportDialog)
