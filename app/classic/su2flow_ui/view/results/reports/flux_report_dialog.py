#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Flux report (R6-T8, Fluent 'Flux Reports' parity).

One click computes the flux (the surface sum of the flux field, phi by default)
through every boundary, shows a table with a net-imbalance row and
exports CSV / markdown / clipboard (R6-T9 export buttons).
"""
import logging

import qasync
from PySide6.QtWidgets import (QCheckBox, QDialog, QFormLayout, QHBoxLayout,
                               QLineEdit, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from widgets.async_message_box import AsyncMessageBox
from widgets.progress_dialog import ProgressDialog

from su2flow_ui.coredb.boundary_db import BoundaryDB
from su2flow_ui.services.results_api._quantity import carriesNoFlux
from su2flow_ui.view.results.reports.report_runner import ReportError, boundedText, formatValue
from su2flow_ui.view.results.reports.report_export import copyRows, exportRows
from su2flow_ui.view.results.reports.report_definition_adapter import (
    saveReportDefinitionOptions)

logger = logging.getLogger(__name__)
# A boundary that wrote no value is shown as failed
# and named; the net imbalance is then withheld instead of summed over the rest.

class FluxReportDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(self.tr('Flux Report (all boundaries)'))
        self.resize(520, 420)

        layout = QVBoxLayout(self)
        self._table = QTableWidget(0, 3)
        # GH UA U-3: the value column names what is summed (mass or volume
        # flux, from the field's dimensions); set again on every Compute
        self._valueTitle = self.tr('Flux')
        self._table.setHorizontalHeaderLabels(
            [self.tr('Zone'), self.tr('Boundary'), self._valueTitle])
        self._table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self._table)

        form = QFormLayout()
        self._field = QLineEdit('auto')
        self._field.setObjectName('field')
        form.addRow(self.tr('Flux field'), self._field)
        self._regionFilter = QLineEdit()
        self._regionFilter.setObjectName('regionFilter')
        self._regionFilter.setPlaceholderText(self.tr('empty = all zones'))
        form.addRow(self.tr('Zone filter'), self._regionFilter)
        self._includeNet = QCheckBox(self.tr('Include net imbalance row'))
        self._includeNet.setObjectName('includeNet')
        self._includeNet.setChecked(True)
        form.addRow('', self._includeNet)
        layout.addLayout(form)

        buttons = QHBoxLayout()
        self._computeButton = QPushButton(self.tr('Compute'))
        self._computeButton.setObjectName('computeButton')
        self._computeButton.clicked.connect(self._compute)
        buttons.addWidget(self._computeButton)
        copyButton = QPushButton(self.tr('Copy'))
        copyButton.setObjectName('initCopyButton')
        copyButton.clicked.connect(self._copy)
        buttons.addWidget(copyButton)
        csvButton = QPushButton(self.tr('Export CSV'))
        csvButton.setObjectName('initCsvButton')
        csvButton.clicked.connect(lambda: self._export('csv'))
        buttons.addWidget(csvButton)
        mdButton = QPushButton(self.tr('Export Markdown'))
        mdButton.setObjectName('initMdButton')
        mdButton.clicked.connect(lambda: self._export('md'))
        buttons.addWidget(mdButton)
        buttons.addStretch()
        closeButton = QPushButton(self.tr('Close'))
        closeButton.setObjectName('initCloseButton')
        closeButton.clicked.connect(self.reject)
        buttons.addWidget(closeButton)
        layout.addLayout(buttons)

        self._rows = []     # (region, boundary, value or None, error or None)

    def _setValueTitle(self, result):
        """'Mass flow [kg/s]' or 'Volume flow [m³/s]', as the computed report names it."""
        unit = str(result.units[1] or '') if len(result.units or ()) > 1 else ''
        self._valueTitle = str(result.headers[1]) + (f' [{unit}]' if unit else '')
        self._table.setHorizontalHeaderLabels([self.tr('Zone'), self.tr('Boundary'), self._valueTitle])

    def _failedRows(self):
        return [row for row in sorted(self._rows) if row[2] is None]

    def _regions(self):
        return sorted({rname for rname, _, _, _ in self._rows})

    def _net(self, rname=None):
        """The net imbalance of ``rname`` (every row when None), or None when any
        of its boundaries has no value (never a partial sum).

        GFX-FU-019: each region conserves mass on its own, so the dialog shows one
        net per region; a sum over regions could cancel two imbalances, and a solid
        zone without a flow field voided the fluid's net."""
        rows = [row for row in self._rows if rname is None or row[0] == rname]
        if not rows or any(value is None for _, _, value, _ in rows):
            return None
        return sum(value for _, _, value, _ in rows)

    def _fillTable(self):
        rows = sorted(self._rows)
        regions = self._regions() if rows and self._includeNet.isChecked() else []
        self._table.setRowCount(len(rows) + len(regions))
        for r, (rname, name, value, error) in enumerate(rows):
            self._table.setItem(r, 0, QTableWidgetItem(rname))
            self._table.setItem(r, 1, QTableWidgetItem(name))
            item = QTableWidgetItem(self.tr('failed') if value is None else formatValue(value))
            if error:
                item.setToolTip(boundedText(error, 600))
            self._table.setItem(r, 2, item)
        for r, rname in enumerate(regions, len(rows)):
            net = self._net(rname)
            self._table.setItem(r, 0, QTableWidgetItem(rname))
            self._table.setItem(r, 1, QTableWidgetItem(self.tr('NET (imbalance)')))
            self._table.setItem(r, 2, QTableWidgetItem(
                self.tr('incomplete') if net is None else formatValue(net)))

    # ------------------------------------------------------------------ #
    def _exportRows(self):
        """Region, boundary, flux as a float (D-27; None for a failed boundary)."""
        rows = [[rname, name, value] for rname, name, value, _ in sorted(self._rows)]
        if rows and self._includeNet.isChecked():
            rows.extend([rname, 'NET', self._net(rname)] for rname in self._regions())
        return rows

    def _copy(self):
        copyRows(['zone', 'boundary', self._valueTitle], self._exportRows())

    def _export(self, kind):
        if not self._rows:
            return
        exportRows(self, self.tr('Export Flux Report'),
                   ['Zone', 'Boundary', self._valueTitle],
                   self._exportRows(), kind)

    def applyReportDefinitionOptions(self, options: dict):
        field = str(options.get('field') or 'auto')
        self._field.setText('auto' if field == 'phi' else field)
        self._regionFilter.setText(str(options.get('region', '') or ''))
        self._includeNet.setChecked(str(options.get('includeNet', True)).strip().lower() in _TRUE)

    def reportDefinitionOptions(self) -> dict:
        return {
            'field': self._field.text().strip() or 'auto',
            'region': self._regionFilter.text().strip(),
            'includeNet': self._includeNet.isChecked(),
        }

# Saved options come back as strings: bool('False') is True (WP-F integration).
_TRUE = ('true', '1', 'yes', 'on')


from su2flow_ui.view.results.reports.surface_report_dialog import (  # noqa: E402
    computeThroughOperation, operationErrorText)


def _fluxBoundaries(dialog):
    """(rname, name) of the boundaries Compute sums: the dialog's own selection."""
    regionFilter = dialog._regionFilter.text().strip()
    out = []
    for item in BoundaryDB.getBoundarySelectorItems():
        bcid = item.data
        if carriesNoFlux(bcid):
            continue
        rname = BoundaryDB.getBoundaryRegion(bcid)
        if regionFilter and rname != regionFilter:
            continue
        out.append((rname, BoundaryDB.getBoundaryName(bcid)))
    return out


def _operationFluxRows(result, boundaries):
    """The dialog's rows from the operation's: (region or 'default', boundary,
    value or None, error or None); the Net rows are the dialog's own sums."""
    byLabel = {}
    for rname, name in boundaries:
        byLabel.setdefault(name, (rname, name))
    for rname, name in boundaries:
        byLabel[f'{rname or ""}:{name}'] = (rname, name)   # a multi-region label wins
    notes = [str(n) for n in (result.notes or ())]
    rows = []
    for row in result.rows or ():
        label, value = str(row[0]), row[1]
        if label == 'Net' or label.startswith('Net ('):
            continue
        rname, name = byLabel.get(label, ('', label))
        region = rname or 'default'
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            rows.append((region, name, float(value), None))
            continue
        prefix = f'{region}/{name}: '
        error = next((n[len(prefix):] for n in notes if n.startswith(prefix)), str(value))
        rows.append((region, name, None, error))
    return rows


async def _computeThroughOperation(self):
    saveReportDefinitionOptions(self)
    self._computeButton.setEnabled(False)
    boundaries = _fluxBoundaries(self)
    if not boundaries:
        await AsyncMessageBox().information(self, self.tr('Flux Report'),
                                            self.tr('No boundaries found.'))
        self._computeButton.setEnabled(True)
        return
    progressDialog = ProgressDialog(self, self.tr('Flux Report'), openDelay=500)
    progressDialog.setLabelText(self.tr('Computing fluxes for {} boundaries...')
                                .format(len(boundaries)))
    progressDialog.open()
    self._rows = []
    try:
        result = await computeThroughOperation('flux', self.reportDefinitionOptions())
    except Exception as e:
        if not isinstance(e, ReportError):
            logger.info('flux report refused: %s', e)
        progressDialog.abort(self.tr('Computing failed'))
        self._fillTable()
        self._computeButton.setEnabled(True)
        await AsyncMessageBox().warning(self, self.tr('Computing failed'), operationErrorText(e))
        return
    self._rows = _operationFluxRows(result, boundaries)
    self._setValueTitle(result)
    self._fillTable()
    progressDialog.finish(self.tr('Calculation Completed'))
    self._computeButton.setEnabled(True)
    failed = self._failedRows()
    if failed:
        await AsyncMessageBox().warning(
            self, self.tr('Flux Report'),
            boundedText(self.tr('No flux was computed for {} boundaries; the net imbalance '
                                'of their zone is not shown:\n').format(len(failed))
                        + '\n'.join(f'{rname}/{name}: {error}' for rname, name, _, error in failed)))


FluxReportDialog._compute = qasync.asyncSlot()(_computeThroughOperation)
from su2flow_ui.view.results.reports.d1_guard import guardComputeSlot  # noqa: E402

guardComputeSlot(FluxReportDialog, '_compute', 'flux report')


from su2flow_ui.view.results.reports import report_regroup as _gw6Regroup  # noqa: E402

_gw6Regroup.install(FluxReportDialog)
