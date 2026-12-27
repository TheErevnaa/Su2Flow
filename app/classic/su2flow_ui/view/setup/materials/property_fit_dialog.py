#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The "Fit ..." dialog of the Materials page: temperature data to a property model of SU2 8.6.0.

Data: a library entry's property curves, or a pasted / CSV table. Forms: those that the current SU2
models take (su2flow.desktop_material_page.fits). "Use in Case" writes the SU2 settings as one step
that can be undone. "Save to My Library" keeps the fit and the user's data points.
"""
from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

import pyqtgraph as pg

from su2flow_ui.base.material import case_library, fitting
from su2flow_ui.base.material.library import DataPoints, UserMaterialSpec
from su2flow_ui.view.theming import chart_style, status_colors
from su2flow import material_units
from su2flow.unit_label import with_unit

logger = logging.getLogger(__name__)

SOURCE_LIBRARY, SOURCE_TABLE = 'library', 'table'
COEFFICIENTS = 5        # SU2 8.6.0 CConfig.cpp: five polynomial coefficients
FORM_LABELS = {'polynomial': 'Polynomial (up to 5 coefficients)', 'Boussinesq': 'Boussinesq (linear in T)',
               'const': 'Constant', 'sutherland': 'Sutherland'}


class PropertyFitDialog(QDialog):
    usedInCase = Signal(str, object)        # property, FitResult

    def __init__(self, parent, document, scope: str, prop: str, catalog):
        from su2flow import desktop_material_page as materials
        super().__init__(parent)
        self.setObjectName('propertyFitDialog')
        self._materials = materials
        self._document, self._session, self._scope = document, document.session, scope
        self._case = document.session.case
        self._prop, self._catalog = prop, catalog
        label, unit = case_library.PROPERTY_LABELS[prop]
        self._label, self._unit = label, unit
        self.setWindowTitle(self.tr('Fit {0}').format(label))
        self.resize(900, 640)
        self._entry = None
        self._T = None
        self._y = None
        self._dataSource = ''
        self._sourceText = ''
        self.saveDialog = None
        self.result: fitting.FitResult | None = None

        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        layout.addLayout(top, 1)

        # ------------------------------------------------------------- data
        left = QVBoxLayout()
        top.addLayout(left, 2)
        dataBox = QGroupBox(self.tr('Data'))
        dl = QVBoxLayout(dataBox)
        self._sourceCombo = QComboBox()
        self._sourceCombo.setObjectName('fitSource')
        self._sourceCombo.addItem(self.tr('Library entry'), SOURCE_LIBRARY)
        self._sourceCombo.addItem(self.tr('Pasted or CSV table'), SOURCE_TABLE)
        dl.addWidget(self._sourceCombo)
        self._stack = QStackedWidget()
        dl.addWidget(self._stack)

        lib = QWidget()
        lf = QFormLayout(lib)
        lf.setContentsMargins(0, 0, 0, 0)
        self._entryEdit = QLineEdit()
        self._entryEdit.setObjectName('fitEntry')
        self._entryEdit.setPlaceholderText(self.tr('type a name or id'))
        self._entryStrings = {f'{item.name}  [{item.id}]': item for item in catalog.items()}
        completer = QCompleter(sorted(self._entryStrings), self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._entryEdit.setCompleter(completer)
        completer.activated.connect(self._entryPicked)
        self._entryEdit.returnPressed.connect(lambda: self._entryPicked(self._entryEdit.text()))
        self._curveCombo = QComboBox()
        self._curveCombo.setObjectName('fitCurve')
        lf.addRow(self.tr('Entry'), self._entryEdit)
        lf.addRow(self.tr('Curve'), self._curveCombo)
        self._stack.addWidget(lib)

        tab = QWidget()
        tl = QVBoxLayout(tab)
        tl.setContentsMargins(0, 0, 0, 0)
        self._tableEdit = QPlainTextEdit()
        self._tableEdit.setObjectName('fitTable')
        self._tableEdit.setPlaceholderText(self.tr('T [K] and {0} [{1}], one point per line, e.g.\n'
                                                   '300  1.2\n350  1.1\n(tab, comma, semicolon or spaces)')
                                           .format(label, unit))
        tl.addWidget(self._tableEdit)
        csv = QPushButton(self.tr('Load CSV…'))
        csv.setObjectName('fitLoadCsv')
        csv.clicked.connect(lambda: self.loadCsv())
        tl.addWidget(csv, 0, Qt.AlignmentFlag.AlignLeft)
        self._stack.addWidget(tab)
        left.addWidget(dataBox)

        # ------------------------------------------------------------- form
        fitBox = QGroupBox(self.tr('Fit'))
        ff = QFormLayout(fitBox)
        self._formCombo = QComboBox()
        self._formCombo.setObjectName('fitForm')
        self._formCombo.setToolTip(self.tr('The models that the current case takes. Choose another model '
                                           'under More settings to fit it here.'))
        for form in materials.fits(self._session, scope).get(prop, ()):
            self._formCombo.addItem(self.tr(FORM_LABELS[form]), form)
        self._ncoSpin = QSpinBox()
        self._ncoSpin.setObjectName('fitCoefficients')
        self._ncoSpin.setRange(1, COEFFICIENTS)
        self._ncoSpin.setValue(COEFFICIENTS)
        self._ncoSpin.setToolTip(self.tr('Most coefficients allowed; the lowest order that meets the tolerance is used.'))
        self._tolSpin = QDoubleSpinBox()
        self._tolSpin.setObjectName('fitTolerance')
        self._tolSpin.setRange(0.001, 50.0)
        self._tolSpin.setDecimals(3)
        self._tolSpin.setSingleStep(0.1)
        self._tolSpin.setValue(100.0 * fitting.DEFAULT_TOL)
        ff.addRow(self.tr('Form'), self._formCombo)
        ff.addRow(self.tr('Max. coefficients'), self._ncoSpin)
        ff.addRow(with_unit(self.tr('Tolerance'), '%'), self._tolSpin)
        self._fitForm = ff
        self._fitButton = QPushButton(self.tr('Fit'))
        self._fitButton.setObjectName('fitRun')
        ff.addRow('', self._fitButton)
        left.addWidget(fitBox)

        resBox = QGroupBox(self.tr('Result'))
        rl = QVBoxLayout(resBox)
        self._errorLabel = QLabel(self.tr('No fit yet.'))
        self._errorLabel.setObjectName('fitError')
        # one line per fact, never wrapped: a wrapped label is cut when the dialog is low
        self._coeffText = QPlainTextEdit()
        self._coeffText.setObjectName('fitCoefficientsText')
        self._coeffText.setReadOnly(True)
        self._coeffText.setMaximumHeight(110)
        rl.addWidget(self._errorLabel)
        rl.addWidget(self._coeffText)
        left.addWidget(resBox)
        left.addStretch()

        # ------------------------------------------------------------- plot
        self._plot = pg.PlotWidget()
        self._plot.setObjectName('fitPlot')
        self._plot.setMinimumWidth(380)
        self._plot.addLegend()
        self._dataItem = self._plot.plot([], [], pen=None, symbol='o', symbolSize=5, name=self.tr('data'))
        self._fitItem = self._plot.plot([], [], name=self.tr('fit'))
        top.addWidget(self._plot, 3)
        chart_style.bindChart(self, self._applyChartTheme)

        # ------------------------------------------------------------- buttons
        self._status = QLabel()
        self._status.setObjectName('fitStatus')
        self._status.setWordWrap(True)
        layout.addWidget(self._status)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self._useButton = QPushButton(self.tr('Use in Case'))
        self._useButton.setObjectName('fitUseInCase')
        self._saveButton = QPushButton(self.tr('Save to My Library…'))
        self._saveButton.setObjectName('fitSaveToLibrary')
        close = QPushButton(self.tr('Close'))
        for b in (self._useButton, self._saveButton, close):
            buttons.addWidget(b)
        layout.addLayout(buttons)

        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)        # Enter in a box must not press a button
        self._sourceCombo.currentIndexChanged.connect(self._stack.setCurrentIndex)
        for changed in (self._sourceCombo.currentIndexChanged, self._curveCombo.currentIndexChanged,
                        self._tableEdit.textChanged, self._formCombo.currentIndexChanged,
                        self._ncoSpin.valueChanged, self._tolSpin.valueChanged):
            changed.connect(self._discard)
        self._tableEdit.textChanged.connect(self._forgetFile)
        self._formCombo.currentIndexChanged.connect(self._formChanged)
        self._fitButton.clicked.connect(lambda: self.runFit())
        self._useButton.clicked.connect(lambda: self.useInCase())
        self._saveButton.clicked.connect(lambda: self.requestSave())
        close.clicked.connect(self.reject)
        self._formChanged()
        self._updateButtons()

    # ------------------------------------------------------------------ helpers
    def forms(self) -> list[str]:
        return [self._formCombo.itemData(i) for i in range(self._formCombo.count())]

    def setForm(self, form: str) -> bool:
        i = self._formCombo.findData(form)
        if i >= 0:
            self._formCombo.setCurrentIndex(i)
        return i >= 0

    def setTableText(self, text: str):
        self._sourceCombo.setCurrentIndex(self._sourceCombo.findData(SOURCE_TABLE))
        self._tableEdit.setPlainText(text)

    def _setError(self, text):
        self._status.setStyleSheet(f'color: {status_colors.danger()};')
        self._status.setText(text)

    def _setInfo(self, text):
        self._status.setStyleSheet(f'color: {status_colors.success()};')
        self._status.setText(text)

    def _applyChartTheme(self):
        chart_style.stylePlotWidget(self._plot, xLabel='T (K)', yLabel=f'{self._label} ({self._unit})',
                                    gridAlpha=0.4)
        reference = chart_style.referenceColor()
        self._dataItem.setSymbolBrush(pg.mkBrush(reference))
        self._dataItem.setSymbolPen(pg.mkPen(reference))
        self._fitItem.setPen(chart_style.seriesPen(0))

    def _formChanged(self, *_):
        self._fitForm.setRowVisible(self._ncoSpin, self._formCombo.currentData() == 'polynomial')

    def _forgetFile(self):
        self._dataSource = ''

    def _discard(self, *_):
        """The result belongs to the data and choices it was made with."""
        if self.result is None:
            return
        self.result = None
        self._fitItem.setData([], [])
        self._dataItem.setData([], [])
        self._coeffText.clear()
        self._status.clear()
        self._errorLabel.setStyleSheet('')
        self._errorLabel.setText(self.tr('The data or the fit settings changed. Fit again.'))
        self._updateButtons()

    def _updateButtons(self):
        none = '' if self.result is not None else self.tr('Run a fit first.')
        refused = none or self._materials.refusal(self._session, self._scope, self.result)
        for button, reason in ((self._useButton, refused), (self._saveButton, none)):
            button.setEnabled(not reason)
            button.setToolTip(reason)
        if refused and not none and not self._status.text():
            self._setError(self.tr('Not for this case: {0}').format(refused))

    def _solid(self) -> bool:
        return self._case.get('SOLVER', self._scope).value == 'HEAT_EQUATION'

    # ------------------------------------------------------------------ library source
    def _entryPicked(self, text):
        item = self._entryStrings.get(text)
        if item is None and text.strip():
            key = text.strip()
            item = self._catalog.get(key) or next(iter(self._catalog.search(key)), None)
        if item is None:
            self._setError(self.tr('No library entry "{0}".').format(text))
            return
        self.setEntry(item.id, source=item.source)

    def setEntry(self, entry_id: str, source: str | None = None) -> bool:
        try:
            self._entry = self._catalog.load_entry(entry_id, source=source)
        except Exception as ex:     # a damaged entry must not close the dialog
            logger.warning('Could not read library entry %s', entry_id, exc_info=True)
            self._entry = None
            self._setError(self.tr('Cannot read library entry "{0}": {1}').format(entry_id, ex))
            return False
        self._discard()
        self._sourceCombo.setCurrentIndex(self._sourceCombo.findData(SOURCE_LIBRARY))
        self._entryEdit.setText(f'{self._entry.name}  [{self._entry.id}]')
        self._curveCombo.clear()
        field = case_library.ISOBAR_FIELD[self._prop]
        for info in self._entry.isobars:
            try:
                values = self._entry.isobar(info.p, info.phase).get(field)
            except ValueError:
                continue
            if values is None or np.count_nonzero(np.isfinite(values)) < 2:
                continue
            self._curveCombo.addItem(self.tr('{0}, p = {1:g} Pa, T {2:g} .. {3:g} K').format(
                info.phase, info.p, info.T_range[0], info.T_range[1]), ('isobar', info.p, info.phase))
        func = (self._entry.functions or {}).get(field)
        if isinstance(func, dict) and isinstance(func.get('values'), list) and len(func['values']) >= 2:
            self._curveCombo.addItem(self.tr('Source table'), ('function', field, None))
            if self._solid():
                self._curveCombo.setCurrentIndex(self._curveCombo.count() - 1)
        if self._curveCombo.count() == 0:
            self._setError(self.tr('"{0}" has no {1} curve to fit.').format(self._entry.name, self._label.lower()))
            return False
        self._status.clear()
        return True

    # ------------------------------------------------------------------ data
    def loadCsv(self, path: str | Path | None = None) -> bool:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, self.tr('Load data'), '',
                                                  self.tr('Tables (*.csv *.txt *.dat);;All files (*)'))
            if not path:
                return False
        try:
            text = Path(path).read_text(encoding='utf-8-sig')
        except (OSError, UnicodeDecodeError) as ex:
            self._setError(str(ex))
            return False
        self.setTableText(text)
        self._dataSource = Path(path).name
        return True

    def data(self):
        """(T, y, source description) of the selected source. Raises FitError."""
        if self._sourceCombo.currentData() == SOURCE_TABLE:
            T, y = fitting.xy_from_text(self._tableEdit.toPlainText())
            return T, y, self._dataSource or 'pasted table'
        if self._entry is None:
            raise fitting.FitError(self.tr('Pick a library entry first.'))
        curve = self._curveCombo.currentData()
        if curve is None:
            raise fitting.FitError(self.tr('The entry has no curve for this property.'))
        if curve[0] == 'isobar':
            _, p, phase = curve
            d = self._entry.isobar(p, phase)
            T, y = d['T'], d[case_library.ISOBAR_FIELD[self._prop]]
            m = np.isfinite(T) & np.isfinite(y)
            return T[m], y[m], f'library {self._entry.id} {phase} at p = {p:g} Pa'
        values = np.asarray(self._entry.functions[curve[1]]['values'], float)
        return values[:, 0], values[:, 1], f'library {self._entry.id} source table'

    # ------------------------------------------------------------------ fit
    @Slot()
    def runFit(self) -> fitting.FitResult | None:
        self.result = None
        self._updateButtons()
        form = self._formCombo.currentData()
        if form is None:
            return None
        try:
            T, y, text = self.data()
            options = {'nco': self._ncoSpin.value()} if form == 'polynomial' else {}
            result = fitting.fit(form, T, y, tol=self._tolSpin.value() / 100.0, **options)
        except (fitting.FitError, ValueError) as ex:
            self._setError(str(ex))
            self._dataItem.setData([], [])
            self._fitItem.setData([], [])
            self._coeffText.clear()
            self._errorLabel.setStyleSheet('')
            self._errorLabel.setText(self.tr('No fit yet.'))
            return None
        self._T, self._y, self._sourceText = np.asarray(T, float), np.asarray(y, float), text
        self.result = result
        self._showResult()
        self._updateButtons()
        return result

    def _showResult(self):
        r, T = self.result, self._T
        self._dataItem.setData(T, self._y)
        Td = np.linspace(T.min(), T.max(), 300) if T.size > 1 else T
        self._fitItem.setData(Td, np.asarray(r.evaluate(Td), float))
        ok = r.meets_tolerance
        self._errorLabel.setText('\n'.join((
            self.tr('Meets the tolerance') if ok else self.tr('Does NOT meet the tolerance'),
            self.tr('Max. error {0:.3g} %, rms {1:.3g} %').format(100 * r.max_rel_err, 100 * r.rms_rel_err),
            self.tr('T from {0:g} to {1:g} K').format(*r.T_range))))
        self._errorLabel.setStyleSheet(f'color: {status_colors.success() if ok else status_colors.warning()};')
        try:
            values = self._materials.fitted(self._session, self._scope, self._prop, r)
            lines = []
            for key, value in values.items():
                if isinstance(value, list):
                    lines += [f'{key} · power {i}: {v:.9g}' for i, v in enumerate(value)]
                else:
                    unit = material_units.unit(self._session.case, self._scope, key, '')     # named in a US case only
                    lines.append(f'{key}: {value:.9g} {unit}'.rstrip())
            self._coeffText.setPlainText('\n'.join(lines))
            self._status.clear()
        except ValueError as ex:
            self._coeffText.clear()
            self._setError(str(ex))

    # ------------------------------------------------------------------ actions
    @Slot()
    def useInCase(self) -> dict | None:
        if self.result is None:
            return None
        try:
            if (self._document.session is not self._session or self._session.case is not self._case
                    or self._document.pending):
                raise ValueError(self.tr('The configuration changed. Reopen this dialog.'))
            values = self._materials.use(self._session, self._scope, self._prop, self.result)
        except ValueError as ex:
            self._setError(self.tr('Not written: {0}').format(ex))
            return None
        self._case = self._session.case
        self._document.refresh()
        self._setInfo(self.tr('Written: {0}').format(', '.join(values)))
        self.usedInCase.emit(self._prop, self.result)
        return values

    def dataPoints(self) -> list:
        """The user's own data. Library data are not copied."""
        if self.result is None or self._sourceCombo.currentData() != SOURCE_TABLE:
            return []
        return [DataPoints(name=f'{self._prop}_data', property=self._prop, T=self._T, values=self._y,
                           unit=self._unit, source=self._dataSource or 'pasted table')]

    def phases(self) -> tuple:
        """The library entry names the phase. For a table the case may leave two, and then the user chooses."""
        if self._solid():
            return ('solid',)
        if self._sourceCombo.currentData() == SOURCE_LIBRARY:
            curve = self._curveCombo.currentData()
            if curve[2]:
                return (curve[2],)
            if len(self._entry.phases) == 1:
                return tuple(self._entry.phases)
        from su2flow.selection import selection
        model = self._case.get('FLUID_MODEL', self._scope)
        # SU2 replaces the fluid model when the density is constant
        fluid = selection(self._session, 'FLUID_MODEL', self._scope, model)['effective'] or model.value
        return ('gas', 'liquid') if fluid == 'CONSTANT_DENSITY' else ('gas',)

    @Slot()
    def requestSave(self):
        from .user_library_dialog import SaveToLibraryDialog
        if self.result is None:
            return
        specs = {}
        for phase in self.phases():
            try:
                key, model = case_library.libraryModelFromFit(self._prop, phase, self.result, source=self._sourceText)
            except case_library.CaseLibraryError as ex:
                self._setError(str(ex))
                return
            specs[phase] = UserMaterialSpec(
                name=self.tr('{0} fit').format(self._label), phases=[phase],
                category='solid' if phase == 'solid' else 'fluid/pure', models={key: model},
                data_points=self.dataPoints(), origin=dict(source='SU2Flow fit'))
        spec = specs if len(specs) > 1 else next(iter(specs.values()))
        self.saveDialog = SaveToLibraryDialog(self, spec, self._catalog)
        self.saveDialog.open()
