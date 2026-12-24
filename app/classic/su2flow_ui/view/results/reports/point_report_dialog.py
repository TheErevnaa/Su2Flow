#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging

logger = logging.getLogger(__name__)

import math
from typing import Optional

import qasync
from PySide6.QtWidgets import QDialog

from su2flow_ui.base.field import Field
from su2flow_core.mesh import Bounds
from su2flow_ui.view.results.reports.report_runner import ReportError, formatValue
from widgets.async_message_box import AsyncMessageBox
from widgets.progress_dialog import ProgressDialog
from widgets.rendering.point_widget import PointWidget
from widgets.selector_dialog import SelectorDialog

from su2flow_ui.app import app
from su2flow_ui.coredb import coredb_reader
from su2flow_ui.coredb.boundary_db import BoundaryDB
from su2flow_ui.mesh import volume_locate
from su2flow_ui.services.results.active_pick_service import ActivePickService
from su2flow_ui.view.results.reports import report_units
from su2flow_ui.view.results.reports.report_export import attachExportButtons
from su2flow_ui.view.results.reports.report_definition_adapter import saveReportDefinitionOptions
from su2flow_ui.view.widgets.post_field_selector import connectFieldsToComponents
from su2flow_ui.view.widgets.post_field_selector import loadPostProcessReportFieldsComboBox as loadFieldsComboBox
from .point_report_dialog_ui import Ui_PointReportDialog


async def _getRegionForPointAsync(coordinate: [float, float, float]) -> Optional[str]:
    """The region whose mesh holds ``coordinate``: the ``locate.point`` request
    where the mesh is held (R11.14 A2.4 P4; FRZ-01 kept it off the GUI thread)."""
    regions = coredb_reader.CoreDBReader().getRegions() if app.internalMeshActorsLoaded() else ()
    return await volume_locate.regionForPoint(coordinate, regions)


class PointReportDialog(QDialog):
    TEXT_FOR_NONE_BOUNDARY = 'None'

    def __init__(self, parent):
        super().__init__(parent)

        self._ui = Ui_PointReportDialog()
        self._ui.setupUi(self)

        self._snapOntoBoundary = None
        self._lastRows = []

        self._renderingView = ActivePickService().view()
        self._bounds = (Bounds(*self._renderingView.getBounds())
                        if self._renderingView is not None else None)
        self._pointWidget = (PointWidget(self._renderingView)
                             if self._renderingView is not None else None)

        loadFieldsComboBox(self._ui.field)

        if self._pointWidget is not None:
            self._pointWidget.outlineOff()
            self._pointWidget.setBounds(self._bounds)
            self._pointWidget.pointMoved.connect(self._pointMoved)
        self.finished.connect(self._cleanupPointWidget)

        self._connectSignalsSlots()
        attachExportButtons(self, self._ui.horizontalLayout_2,
                            self.tr('Export Point Report'),
                            self._exportHeaders, self._exportRows)

        self._load()

    def _connectSignalsSlots(self):
        self._ui.select.clicked.connect(self._selectSnapOntoBoundary)
        self._ui.coordinateX.editingFinished.connect(self._movePointWidget)
        self._ui.coordinateY.editingFinished.connect(self._movePointWidget)
        self._ui.coordinateZ.editingFinished.connect(self._movePointWidget)
        self._ui.compute.clicked.connect(self._compute)
        self._ui.close.clicked.connect(self._accept)

        connectFieldsToComponents(self._ui.field, self._ui.fieldComponent)

    def _load(self):
        from ...widgets.inline_number_check import installNumberCheck
        for axis in 'XYZ':
            installNumberCheck(getattr(self._ui, f'coordinate{axis}'), self.tr('Enter one finite number for {0}.').format(axis))
        self._ui.coordinateX.setText('0')
        self._ui.coordinateY.setText('0')
        self._ui.coordinateZ.setText('0')

        self._setSnapOntoBoundary(None)

        self._movePointWidget()
        if self._pointWidget is not None:
            self._pointWidget.on()

    @qasync.asyncSlot()
    async def _accept(self):
        self.accept()

    def _cleanupPointWidget(self, *_):
        if self._pointWidget is not None:
            self._pointWidget.close()
            self._pointWidget = None

    def _pointMoved(self, point):
        self._ui.coordinateX.setText(f'{point[0]:.9g}')
        self._ui.coordinateY.setText(f'{point[1]:.9g}')
        self._ui.coordinateZ.setText(f'{point[2]:.9g}')

    def _setSnapOntoBoundary(self, bcid):
        self._snapOntoBoundary = bcid
        if bcid is None:
            self._ui.snapOntoBoundary.setText(self.TEXT_FOR_NONE_BOUNDARY)
        else:
            self._ui.snapOntoBoundary.setText(BoundaryDB.getBoundaryText(bcid))

    def _selectSnapOntoBoundary(self):
        self._dialog = SelectorDialog(self, self.tr("Select Boundary"), self.tr("Select Boundary"),
                                      BoundaryDB.getBoundarySelectorItems(), self.TEXT_FOR_NONE_BOUNDARY)
        self._dialog.accepted.connect(self._snapOntoBoundaryChanged)
        self._dialog.open()

    def _snapOntoBoundaryChanged(self):
        self._setSnapOntoBoundary(self._dialog.selectedItem())

    def _movePointWidget(self):
        if self._pointWidget is None or self._bounds is None:
            return
        try:
            point = (
                float(self._ui.coordinateX.text()),
                float(self._ui.coordinateY.text()),
                float(self._ui.coordinateZ.text())
            )

            if self._bounds.includes(point):
                self._pointWidget.setPosition(*point)
                self._pointWidget.on()
            else:
                self._pointWidget.off()

        except Exception:
            logger.exception('Failed to parse point coordinates for point widget')
            self._pointWidget.off()

    def _exportHeaders(self):
        """Columns of the export; x/y/z and value are floats (D-27)."""
        return ['x', 'y', 'z', 'field', 'component', 'boundary', 'value', 'unit']

    def _exportRows(self):
        """The last computed row, or nothing after a failed Compute."""
        return list(self._lastRows)

    def applyReportDefinitionOptions(self, options: dict):
        for key, widget in (('x', self._ui.coordinateX),
                            ('y', self._ui.coordinateY),
                            ('z', self._ui.coordinateZ)):
            if key in options:
                widget.setText(str(options[key]))
        self._setSnapOntoBoundary(options.get('snapBoundary') or None)
        self._setFieldCombo(self._ui.field, options.get('fieldCategory'),
                            options.get('fieldCodeName'))
        component = options.get('fieldComponent')
        if component:
            self._setComboByName(self._ui.fieldComponent, component)
        self._movePointWidget()

    def reportDefinitionOptions(self) -> dict:
        field: Field = self._ui.field.currentData()
        component = self._ui.fieldComponent.currentData()
        return {
            'x': self._ui.coordinateX.text(),
            'y': self._ui.coordinateY.text(),
            'z': self._ui.coordinateZ.text(),
            'snapBoundary': self._snapOntoBoundary or '',
            'fieldCategory': getattr(getattr(field, 'category', None), 'value', ''),
            'fieldCodeName': getattr(field, 'codeName', ''),
            'fieldComponent': getattr(component, 'name', str(component)),
        }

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
        for i in range(combo.count()):
            data = combo.itemData(i)
            if getattr(data, 'name', str(data)) == name:
                combo.setCurrentIndex(i)
                return

    def _noRegionMessage(self):
        # With no mesh actors loaded _getRegionForPoint walks nothing; say so (FF-H1047).
        if not app.internalMeshActorsLoaded():
            return self.tr('No mesh loaded. Open or load a mesh first.')
        return self.tr('The point is not in the mesh.')

    def _coordinateMessage(self):
        # W2-H: a blank or non-numeric coordinate is refused before any compute.
        return self.tr('Enter a finite number for each of X, Y and Z.')


def _parseCoordinate(x: str, y: str, z: str) -> Optional[list]:
    """The three coordinate texts as floats, or None if any is not a finite number."""
    try:
        values = [float(x), float(y), float(z)]
    except (TypeError, ValueError):
        return None
    return values if all(math.isfinite(v) for v in values) else None






# P3 REP-10 (label): after the "point is not in the mesh" refusal the result
# label kept the .ui placeholder 0 (or the previous value), read as a result.
def _refusedBeforeRun(self):
    """Compute was refused before any run: re-enable it and clear the shown value."""
    self._ui.compute.setEnabled(True)
    self._ui.resultValue.setText('-')
    self._lastRows = []


PointReportDialog._refusedBeforeRun = _refusedBeforeRun


from su2flow_ui.view.results.reports.surface_report_dialog import (  # noqa: E402
    computeThroughOperation, operationErrorText, resultNumber)

async def _computeThroughOperation(self):
    saveReportDefinitionOptions(self)
    self._ui.compute.setEnabled(False)
    field = self._ui.field.currentData()
    fieldComponent = self._ui.fieldComponent.currentData()
    coordinate = _parseCoordinate(self._ui.coordinateX.text(),
                                  self._ui.coordinateY.text(),
                                  self._ui.coordinateZ.text())  # None: not a number
    rname = await _getRegionForPointAsync(coordinate) if coordinate is not None else None
    if rname is None:
        self._refusedBeforeRun()
        await AsyncMessageBox().information(
            self, self.tr('Input Error'),
            self._noRegionMessage() if coordinate is not None else self._coordinateMessage())
        return
    self._ui.resultValue.setText('Calculating...')
    progressDialog = ProgressDialog(self, self.tr('Point Report'), openDelay=500)
    progressDialog.setLabelText(self.tr('Generating Report...'))
    progressDialog.open()
    try:
        result = await computeThroughOperation('point', self.reportDefinitionOptions())
        value = resultNumber(result, 0, 1)
    except Exception as e:
        if not isinstance(e, ReportError):
            logger.info('point report refused: %s', e)
        progressDialog.abort(self.tr('Computing failed'))
        self._ui.resultValue.setText('')
        self._lastRows = []
        self._ui.compute.setEnabled(True)
        await AsyncMessageBox().warning(self, self.tr('Computing failed'), operationErrorText(e))
        return
    unit = report_units.resultUnit(result)
    self._ui.resultValue.setText(report_units.withUnit(formatValue(value), unit))
    self._lastRows = [[coordinate[0], coordinate[1], coordinate[2],
                       field.text,
                       getattr(fieldComponent, 'name', str(fieldComponent)),
                       self._ui.snapOntoBoundary.text(),
                       value, unit]]
    progressDialog.finish(self.tr('Calculation Completed'))
    self._ui.compute.setEnabled(True)


PointReportDialog._compute = qasync.asyncSlot()(_computeThroughOperation)
from su2flow_ui.view.results.reports.d1_guard import guardComputeSlot  # noqa: E402

guardComputeSlot(PointReportDialog, '_compute', 'point report')


from su2flow_ui.view.results.reports import report_regroup as _gw6Regroup  # noqa: E402

_gw6Regroup.install(PointReportDialog)
