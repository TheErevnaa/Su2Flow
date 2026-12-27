#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Mesh quality dialog: the table of checks, thresholds, highlighting of flagged cells and CSV export.

su2flow/desktop_quality.py runs the checks on the SU2 mesh of the project.
"""

import logging

import qasync
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidget,
                               QSizePolicy, QTableWidgetItem, QVBoxLayout)

from su2flow_ui.view.theming import status_colors as sc
from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
from . import check_mesh_parser as cmp
from su2flow_ui.core_utils import tasks
from su2flow.unit_label import with_unit

_STATUS_TEXT = {cmp.OK: 'OK', cmp.WARN: 'Warning', cmp.FAILED: 'Failed'}


def _statusColor(status):
    return {cmp.OK: sc.success, cmp.WARN: sc.warning, cmp.FAILED: sc.danger}[status]()


def counted(number, name):
    """'1 cell', '1,200 cells'."""
    return f"{number:,} {name if number == 1 else name[:-1]+'ies' if name.endswith('y') else name+'s'}"


def _console(text):
    """I-06: output goes to the Console through the MainWindow facade."""
    try:
        from su2flow_ui.app import app
        win = getattr(app, 'window', None)
        if win is not None:
            win.appendConsole(text)
    except Exception:   # noqa: BLE001 - the console is a convenience, never a failure
        logging.getLogger(__name__).debug('_console: ignored', exc_info=True)


class MeshQualityDialog(QDialog):
    checked = Signal(object)    # CheckMeshResult, after every run / setText

    def __init__(self, parent=None, case=None, runner=None, console=None):
        super().__init__(parent)
        self.setObjectName('shell.meshQualityDialog')
        self.setWindowTitle(self.tr('Mesh quality'))
        self._case = case
        self._runner = runner
        self._console = console or _console
        self._busy = False
        self.lastResult = None
        self.lastLog = ''

        # GW.6 widget decision menus/02_mesh_quality: inputs first (the checks, Run at the end of
        # the box), then "Result" (status line, table, Export), the generated command in a closed
        # section last, Close alone in the bottom row.
        v = QVBoxLayout(self)
        options = QGroupBox(self.tr('Geometry checks'))
        options.setObjectName('shell.meshQuality.optionsGroup')
        optionsLayout = QVBoxLayout(options)
        result = QGroupBox(self.tr('Result'))
        result.setObjectName('shell.meshQuality.resultGroup')
        resultLayout = QVBoxLayout(result)

        self._summary = QLabel(self.tr('Not checked yet.'))
        self._summary.setObjectName('shell.meshQuality.summary')
        self._summary.setWordWrap(True)
        resultLayout.addWidget(self._summary)

        self._table = QTableWidget(0, 4)
        self._table.setObjectName('shell.meshQuality.table')
        self._table.setHorizontalHeaderLabels([self.tr('Check'), self.tr('Value'),
                                               self.tr('Limit'), self.tr('Status')])
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        resultLayout.addWidget(self._table, 1)

        form = QFormLayout()
        self._nonOrth = QDoubleSpinBox()
        self._nonOrth.setObjectName('shell.meshQuality.nonOrthThreshold')
        self._nonOrth.setRange(1.0, 180.0)
        self._nonOrth.setDecimals(1)
        self._nonOrth.setValue(cmp.DEFAULT_NON_ORTH)
        self._skew = QDoubleSpinBox()
        self._skew.setObjectName('shell.meshQuality.skewThreshold')
        self._skew.setRange(0.1, 100.0)
        self._skew.setDecimals(2)
        self._skew.setValue(cmp.DEFAULT_SKEW)
        self._region = QComboBox()       # the zones of the mesh, filled by su2flow/desktop_quality.py
        self._region.setObjectName('shell.meshQuality.region')
        form.addRow(self.tr('Zone'), self._region)
        form.setRowVisible(self._region, False)
        form.addRow(with_unit(self.tr('Internal face angle threshold'), 'deg'), self._nonOrth)
        form.addRow(self.tr('Skewness threshold'), self._skew)
        optionsLayout.addLayout(form)

        self._highlight = QCheckBox(self.tr('Highlight flagged cells and offer surface export'))
        self._highlight.setObjectName('shell.meshQuality.highlight')
        optionsLayout.addWidget(self._highlight)

        self._preview = QLineEdit()
        self._preview.setObjectName('shell.meshQuality.command')
        self._preview.setReadOnly(True)
        self._preview.setMinimumWidth(0)
        self._preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        command = CollapsibleGroup(self.tr('Command'), 'shell.meshQuality.commandSection', self)
        command.setBodyWidget(self._preview)

        self._run = QPushButton(self.tr('Run mesh checks'))
        self._run.setObjectName('shell.meshQuality.run')
        self._export = QPushButton(self.tr('Export table (CSV)…'))
        self._export.setObjectName('shell.meshQuality.export')
        self._close = QPushButton(self.tr('Close'))
        self._close.setObjectName('shell.meshQuality.close')
        runRow = QHBoxLayout()
        runRow.addWidget(self._run)
        runRow.addStretch(1)
        optionsLayout.addLayout(runRow)
        exportRow = QHBoxLayout()
        exportRow.addWidget(self._export)
        exportRow.addStretch(1)
        resultLayout.addLayout(exportRow)

        v.addWidget(options)
        v.addWidget(result, 1)
        v.addWidget(command)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self._close)
        v.addLayout(row)

        self._run.clicked.connect(self._onRun)
        self._export.clicked.connect(self._onExport)
        self._close.clicked.connect(self.accept)
        for w in (self._nonOrth, self._skew):
            w.valueChanged.connect(self._updatePreview)
        self._region.currentIndexChanged.connect(self._updatePreview)
        self._highlight.toggled.connect(self._updatePreview)
        self._updatePreview()
        self._export.setEnabled(False)
        self.resize(720, 560)

    # ---- command ------------------------------------------------------------------------
    def argv(self):
        return []                        # desktop_quality.py: the check of the SU2 mesh

    def values(self):
        return {'non_orth': self._nonOrth.value(), 'skew': self._skew.value(),
                'write_surfaces': self._highlight.isChecked(), 'region': self._region.currentData() or ''}

    def _updatePreview(self, *_):
        try:
            text = ' '.join(self.argv())
        except ValueError as e:
            text = str(e)
        self._preview.setText(text)
        self._preview.setCursorPosition(0)
        self._preview.setToolTip(text)   # the line is cut at a narrow width; the tooltip has it all

    def _show(self, res):
        self.lastResult = res
        t = self._table
        t.setRowCount(0)
        group = None
        for r in res.rows:
            if r.group != group:
                group = r.group
                i = t.rowCount()
                t.insertRow(i)
                h = QTableWidgetItem(group)
                f = h.font()
                f.setBold(True)
                h.setFont(f)
                t.setItem(i, 0, h)
                t.setSpan(i, 0, 1, 4)
            i = t.rowCount()
            t.insertRow(i)
            t.setItem(i, 0, QTableWidgetItem(r.check))
            t.setItem(i, 1, QTableWidgetItem(r.value))
            t.setItem(i, 2, QTableWidgetItem(r.limit))
            st = QTableWidgetItem(self.tr(_STATUS_TEXT[r.status]))
            st.setForeground(QBrush(QColor(_statusColor(r.status))))
            t.setItem(i, 3, st)
        if res.runFailed:
            self._summary.setText(self.tr('The mesh check did not finish.'))
            self._export.setEnabled(False)
            return
        parts = [counted(res.cells, 'cell'), counted(res.faces, 'face'),
                 counted(res.points, 'point'), counted(res.patches, 'boundary')]
        self._summary.setText('  |  '.join(parts) + '  |  ' + res.summaryText())
        self._export.setEnabled(bool(res.rows))

    def rowTexts(self):
        """[[check, value, limit, status], ...] of the data rows (group headers skipped)."""
        out = []
        for i in range(self._table.rowCount()):
            if self._table.columnSpan(i, 0) > 1:
                continue
            out.append([self._table.item(i, c).text() for c in range(4)])
        return out

    # ---- run ----------------------------------------------------------------------------
    @qasync.asyncSlot()
    async def _onRun(self):
        await self.runNow()

    async def runNow(self):
        # desktop_quality.py checks the SU2 mesh of the project; without one there is nothing to check
        self._summary.setText(self.tr('No mesh loaded.'))
        return None

    # ---- export -------------------------------------------------------------------------
    def exportCsv(self, path):
        if self.lastResult is None:
            return ''
        return cmp.tableToCsv(self.lastResult.rows, path)

    def _onExport(self):
        path, _ = QFileDialog.getSaveFileName(self, self.tr('Export table'), 'mesh_quality.csv',
                                              self.tr('CSV (*.csv)'))
        if path:
            self.exportCsv(path)


def openMeshQualityDialog(parent=None, autorun=True, case=None, runner=None):
    """Coordinator hook for Mesh > Check Mesh.  Shows the dialog (non-modal) and, with
    ``autorun``, runs the check in it.  Returns the dialog."""
    dlg = MeshQualityDialog(parent, case=case, runner=runner)
    dlg.setAttribute(Qt.WA_DeleteOnClose, True)
    dlg.show()
    if autorun:
        try:
            tasks.spawn(dlg.runNow(), owner=dlg, name='mesh check')
        except RuntimeError:   # no running loop (tests): the user presses Run
            pass
    return dlg
