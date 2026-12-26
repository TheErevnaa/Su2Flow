#!/usr/bin/env python
# -*- coding: utf-8 -*-


import qasync

from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import QDialog

from su2flow_ui.base.base import DirectionSpecificationMethod
from su2flow_ui.coredb.boundary_db import BoundaryDB
from su2flow_ui.coredb.coredb_reader import CoreDBReader
from su2flow_ui.view.widgets.region_objects_selector import BoundariesSelector
from su2flow_ui.view.results.reports.report_export import attachExportButtons
from su2flow_ui.view.results.reports.report_definition_adapter import saveReportDefinitionOptions

from widgets.async_message_box import AsyncMessageBox

from .force_report_dialog_ui import Ui_ForceReportDialog
from su2flow.own_style import setOwnStyle
from su2flow_core.number_text import numberHint


class ForceReportDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)

        self._ui = Ui_ForceReportDialog()
        self._ui.setupUi(self)

        self._rname = None
        self._boundaries = None
        self._lastRows = []

        self._db = CoreDBReader()

        self._ui.specificationMethod.addEnumItems({
            DirectionSpecificationMethod.DIRECT: self.tr('Direct'),
            DirectionSpecificationMethod.AOA_AOS: self.tr('AOA and AOS')
        })

        self._setupValidators()

        self._setBoundaries([])

        self._connectSignalsSlots()
        attachExportButtons(self, self._ui.horizontalLayout_2,
                            self.tr('Export Force Report'),
                            self._exportHeaders, self._exportRows)

        self._ui.specificationMethod.setCurrentData(DirectionSpecificationMethod.DIRECT)

    def _connectSignalsSlots(self):
        self._ui.specificationMethod.currentDataChanged.connect(self._specificationMethodChanged)
        self._ui.select.clicked.connect(self._selectBoundaries)
        self._ui.compute.clicked.connect(self._compute)
        self._ui.close.clicked.connect(self.close)

    def _setupValidators(self):


        self._ui.AoA.setValidator(QDoubleValidator(-90, 90, 1000))
        self._ui.AoS.setValidator(QDoubleValidator(-90., 90, 1000))
        self._addPitchAxisRow()  # W2-C (GFX-006 handoff): pitch axis row, defined at the end of the class

    def _setBoundaries(self, boundaries):
        self._boundaries = boundaries

        self._ui.boundaries.clear()
        for bcid in boundaries:
            self._ui.boundaries.addItem(BoundaryDB.getBoundaryText(bcid))

    def _selectBoundaries(self):
        self._dialog = BoundariesSelector(self, self._boundaries)
        self._dialog.accepted.connect(self._boundariesChanged)
        self._dialog.open()

    def _boundariesChanged(self):
        self._rname = self._dialog.region()
        self._setBoundaries(self._dialog.selectedItems())

    def _specificationMethodChanged(self, method):
        if method == DirectionSpecificationMethod.DIRECT:
            self._ui.direction.setTitle(self.tr('Direction'))
            self._ui.angles.hide()
        else:
            self._ui.direction.setTitle(self.tr('Direction at zero angle of attack and sideslip'))
            self._ui.angles.show()

    def _exportHeaders(self):
        return ['section', 'quantity', 'x', 'y', 'z']

    def _exportRows(self):
        return list(self._lastRows)

    def _collectRows(self):
        return [
            ['coefficients', 'Cd', self._ui.drag.text(), '', ''],
            ['coefficients', 'Cl', self._ui.lift.text(), '', ''],
            ['coefficients', 'Cm', self._ui.moment.text(), '', ''],
            ['force', 'total', self._ui.total_force_x.text(),
             self._ui.total_force_y.text(), self._ui.total_force_z.text()],
            ['force', 'pressure', self._ui.pressure_force_x.text(),
             self._ui.pressure_force_y.text(), self._ui.pressure_force_z.text()],
            ['force', 'viscous', self._ui.viscous_force_x.text(),
             self._ui.viscous_force_y.text(), self._ui.viscous_force_z.text()],
            ['moment', 'total', self._ui.total_moment_x.text(),
             self._ui.total_moment_y.text(), self._ui.total_moment_z.text()],
            ['moment', 'pressure', self._ui.pressure_moment_x.text(),
             self._ui.pressure_moment_y.text(), self._ui.pressure_moment_z.text()],
            ['moment', 'viscous', self._ui.viscous_moment_x.text(),
             self._ui.viscous_moment_y.text(), self._ui.viscous_moment_z.text()],
        ]

    def applyReportDefinitionOptions(self, options: dict):
        self._rname = options.get('region') or self._rname
        boundaries = [str(item) for item in options.get('boundaries', '').split()
                      if item]
        if boundaries:
            self._setBoundaries(boundaries)
        widgets = {
            'centerX': self._ui.centerOfRotationX,
            'centerY': self._ui.centerOfRotationY,
            'centerZ': self._ui.centerOfRotationZ,
            'dragX': self._ui.dragDirectionX,
            'dragY': self._ui.dragDirectionY,
            'dragZ': self._ui.dragDirectionZ,
            'liftX': self._ui.liftDirectionX,
            'liftY': self._ui.liftDirectionY,
            'liftZ': self._ui.liftDirectionZ,
            'AoA': self._ui.AoA,
            'AoS': self._ui.AoS,
        }
        for key, widget in widgets.items():
            if key in options:
                widget.setText(str(options[key]))
        for key, widget in self._pitchAxisWidgets().items():
            if key in options:
                widget.setText(str(options[key]))
        method = options.get('specificationMethod')
        if method:
            try:
                self._ui.specificationMethod.setCurrentData(
                    DirectionSpecificationMethod(method))
            except Exception:
                pass

    def reportDefinitionOptions(self) -> dict:
        return {
            'region': self._rname or '',
            'boundaries': ' '.join(self._boundaries or []),
            'specificationMethod': self._ui.specificationMethod.currentData().value,
            'centerX': self._ui.centerOfRotationX.text(),
            'centerY': self._ui.centerOfRotationY.text(),
            'centerZ': self._ui.centerOfRotationZ.text(),
            'dragX': self._ui.dragDirectionX.text(),
            'dragY': self._ui.dragDirectionY.text(),
            'dragZ': self._ui.dragDirectionZ.text(),
            'liftX': self._ui.liftDirectionX.text(),
            'liftY': self._ui.liftDirectionY.text(),
            'liftZ': self._ui.liftDirectionZ.text(),
            'AoA': self._ui.AoA.text(),
            'AoS': self._ui.AoS.text(),
            **{key: widget.text() for key, widget in self._pitchAxisWidgets().items()},
        }

    def _setResults(self, texts: dict):
        for key, text in texts.items():
            getattr(self._ui, key).setText(text)

    def _addPitchAxisRow(self):
        """Pitch axis X/Y/Z beside drag and lift; empty = unit(drag x lift)."""
        from PySide6.QtWidgets import QLabel, QLineEdit
        self._ui.gridLayout.addWidget(QLabel(self.tr('Pitch Axis')), 3, 0)
        for column, axis in enumerate('XYZ', start=1):
            edit = QLineEdit(self)
            edit.setObjectName(f'pitchAxis{axis}')
            edit.setPlaceholderText(self.tr('auto'))
            self._ui.gridLayout.addWidget(edit, 3, column)
            setattr(self, f'_pitchAxis{axis}', edit)

    def _pitchAxisWidgets(self) -> dict:
        return {f'pitch{axis}': getattr(self, f'_pitchAxis{axis}') for axis in 'XYZ'}

# --------------------------------------------------------------------------- #
# W2-C module helpers (end of file so the register's line pins above hold).
# --------------------------------------------------------------------------- #
import logging  # noqa: E402


logger = logging.getLogger(__name__)

FAILED_TEXT = 'failed'

# The 21 result line edits, in the order of the dialog.
FORCE_RESULT_FIELDS = (
    'drag', 'lift', 'moment',
    'total_force_x', 'total_force_y', 'total_force_z',
    'pressure_force_x', 'pressure_force_y', 'pressure_force_z',
    'viscous_force_x', 'viscous_force_y', 'viscous_force_z',
    'total_moment_x', 'total_moment_y', 'total_moment_z',
    'pressure_moment_x', 'pressure_moment_y', 'pressure_moment_z',
    'viscous_moment_x', 'viscous_moment_y', 'viscous_moment_z',
)

_ERROR_LIMIT = 1500


class ForceReportError(RuntimeError):
    """The force report could not produce its values; the text says why."""


def _bounded(exc) -> str:
    text = str(exc).strip() or type(exc).__name__
    return text if len(text) <= _ERROR_LIMIT else text[:_ERROR_LIMIT] + ' ...'




# --------------------------------------------------------------------------- #
# P3 REP-18 (dialog half): QDoubleValidator leaves an out-of-range number
# (AoA 95 on -90..90, 1e400) as Intermediate, so it stayed in the box with no
# message and was computed.  Every numeric box now shows why its text is not
# usable (red border + tooltip) as it is typed, and Compute refuses with that
# message before anything runs.
# --------------------------------------------------------------------------- #
import math  # noqa: E402

_INVALID_STYLE = 'QLineEdit { border: 1px solid #d32f2f; }'


def numberProblem(text: str, name: str, bottom=None, top=None, optional=False):
    """Why `text` is not a usable number for `name`, or None."""
    text = (text or '').strip()
    if not text:
        return None if optional else f'{name} is required.'
    try:
        value = float(text)
    except ValueError:
        return f'{name}: ' + (numberHint(text) or f'"{text}" is not a number.')
    if not math.isfinite(value):
        return f'{name}: "{text}" is not a finite number.'
    if bottom is not None and value < bottom or top is not None and value > top:
        return f'{name} must be between {bottom:g} and {top:g} (got {value:g}).'
    return None


def _numericChecks(dialog):
    ui = dialog._ui
    checks = []
    for label, prefix in (('Drag direction', 'dragDirection'), ('Lift direction', 'liftDirection'),
                          ('Center of rotation', 'centerOfRotation')):
        for axis in 'XYZ':
            checks.append((getattr(ui, f'{prefix}{axis}'), f'{label} {axis}', None, None, False))
    checks.append((ui.AoA, 'Angle of attack', -90.0, 90.0, False))
    checks.append((ui.AoS, 'Angle of sideslip', -90.0, 90.0, False))
    for axis, edit in zip('XYZ', dialog._pitchAxisWidgets().values()):
        checks.append((edit, f'Pitch axis {axis}', None, None, True))
    return checks


def _showProblem(edit, problem):
    setOwnStyle(edit, _INVALID_STYLE if problem else '')
    edit.setToolTip(problem or '')


def _forceInputProblem(self):
    """The first numeric-input problem of the dialog (only the angles when AOA/AOS is used)."""
    aoa = self._ui.specificationMethod.currentData() == DirectionSpecificationMethod.AOA_AOS
    for edit, name, bottom, top, optional in _numericChecks(self):
        if edit in (self._ui.AoA, self._ui.AoS) and not aoa:
            continue
        problem = numberProblem(edit.text(), name, bottom, top, optional)
        if problem:
            return problem
    return None


_setupValidatorsPlain = ForceReportDialog._setupValidators


def _setupValidatorsWithFeedback(self):
    _setupValidatorsPlain(self)
    for edit, name, bottom, top, optional in _numericChecks(self):
        def check(_text=None, edit=edit, name=name, bottom=bottom, top=top, optional=optional):
            _showProblem(edit, numberProblem(edit.text(), name, bottom, top, optional))
        edit.textChanged.connect(check)


ForceReportDialog._setupValidators = _setupValidatorsWithFeedback
ForceReportDialog.inputProblem = _forceInputProblem

from su2flow_ui.view.results.reports.surface_report_dialog import (  # noqa: E402
    computeThroughOperation, operationErrorText)

_FORCE_ROW_KEYS = {'F': 'force', 'M': 'moment'}


def operationForceValues(result) -> dict:
    """The 21 dialog values from the operation's ReportResult (Cd, Cl, Cm and the
    x/y/z force and moment rows); ForceReportError when one is missing."""
    values = {}
    for label, key in (('Cd', 'drag'), ('Cl', 'lift'), ('Cm', 'moment')):
        row = next((r for r in result.prefix_rows or () if r and r[0] == label), None)
        if row is None:
            raise ForceReportError(f'the force report gave no {label}')
        values[key] = float(row[1])
    for row in result.rows or ():
        head = str(row[0]).split(' ')[0] if row else ''
        if len(head) == 2 and head[0] in _FORCE_ROW_KEYS and head[1] in 'xyz':
            label = _FORCE_ROW_KEYS[head[0]]
            for part, value in zip(('total', 'pressure', 'viscous'), row[1:4]):
                values[f'{part}_{label}_{head[1]}'] = float(value)
    missing = [f for f in FORCE_RESULT_FIELDS if f not in values]
    if missing:
        raise ForceReportError(f'the force report gave no {", ".join(missing)}')
    return values


async def _computeThroughOperation(self):
    saveReportDefinitionOptions(self)   # the one save per Compute (D-25)
    if not self._boundaries:
        await AsyncMessageBox().warning(self, self.tr('Warning'), self.tr('Select Boundaries'))
        return
    self._ui.compute.setEnabled(False)
    self._setResults({field: 'Calculating...' for field in FORCE_RESULT_FIELDS})
    self._lastRows = []
    try:
        result = await computeThroughOperation('force', self.reportDefinitionOptions())
        values = operationForceValues(result)
    except Exception as exc:  # noqa: BLE001 -- every failure is shown, none as a zero
        logger.warning('force report failed: %s', exc)
        self._setResults({field: FAILED_TEXT for field in FORCE_RESULT_FIELDS})
        self._ui.compute.setEnabled(True)
        text = operationErrorText(exc) if not isinstance(exc, ForceReportError) else _bounded(exc)
        await AsyncMessageBox().warning(self, self.tr('Warning'), self.tr('Computing failed') + f'\n\n{text}')
        return
    self._ui.compute.setEnabled(True)
    self._setResults({key: str(value) for key, value in values.items()})
    self._lastRows = self._collectRows()


async def _computeRouted(self, *_signalArgs):
    problem = self.inputProblem()
    if problem:
        await AsyncMessageBox().warning(self, self.tr('Input Error'), problem)
        return None
    return await _computeThroughOperation(self)


ForceReportDialog._compute = qasync.asyncSlot()(_computeRouted)
from su2flow_ui.view.results.reports.d1_guard import guardComputeSlot  # noqa: E402

guardComputeSlot(ForceReportDialog, '_compute', 'force report')


from su2flow_ui.view.results.reports import report_regroup as _gw6Regroup  # noqa: E402

_gw6Regroup.install(ForceReportDialog)


from su2flow_ui.services.results_api import _quantity as _qc  # noqa: E402

_addPitchAxisRowWithoutNote = ForceReportDialog._addPitchAxisRow


def _addPitchAxisRowWithNote(self):
    from PySide6.QtWidgets import QLabel
    _addPitchAxisRowWithoutNote(self)
    note = QLabel(self)
    note.setObjectName('pitchAxisNote')
    note.setWordWrap(True)
    note.setProperty('role', 'caption')
    self._ui.gridLayout.addWidget(note, 4, 0, 1, 4)
    self._pitchAxisNote = note
    ui = self._ui
    for edit in (ui.dragDirectionX, ui.dragDirectionY, ui.dragDirectionZ, ui.liftDirectionX, ui.liftDirectionY,
                 ui.liftDirectionZ, ui.AoA, ui.AoS, *self._pitchAxisWidgets().values()):
        edit.textChanged.connect(lambda _text, dialog=self: _showPitchAxisUsed(dialog))
    ui.specificationMethod.currentDataChanged.connect(lambda _method, dialog=self: _showPitchAxisUsed(dialog))
    _showPitchAxisUsed(self)


def _pitchAxisOptions(self) -> dict:
    ui = self._ui
    method = ui.specificationMethod.currentData()
    options = {k: w.text() for k, w in (('dragX', ui.dragDirectionX), ('dragY', ui.dragDirectionY),
                                        ('dragZ', ui.dragDirectionZ), ('liftX', ui.liftDirectionX),
                                        ('liftY', ui.liftDirectionY), ('liftZ', ui.liftDirectionZ),
                                        ('AoA', ui.AoA), ('AoS', ui.AoS))}
    options.update({k: w.text() for k, w in self._pitchAxisWidgets().items()})
    options['specificationMethod'] = method.value if method is not None else 'direct'
    return options


def _showPitchAxisUsed(self):
    note = getattr(self, '_pitchAxisNote', None)
    if note is not None:
        note.setText(self.tr(_qc.pitchAxisStatement(_pitchAxisOptions(self))))


_addPitchAxisRowWithNote.__wrapped__ = _addPitchAxisRowWithoutNote
ForceReportDialog._addPitchAxisRow = _addPitchAxisRowWithNote

_collectRowsWithoutPitchAxis = ForceReportDialog._collectRows


def _collectRowsWithPitchAxis(self):
    rows = _collectRowsWithoutPitchAxis(self)
    try:
        axis, how = _qc.pitchAxisUsed(_pitchAxisOptions(self))
    except ValueError:
        return rows
    how = 'drag x lift' if how.startswith('drag x lift') else 'entered, turned with AoA / AoS' \
        if 'turned' in how else 'as entered'
    return rows + [['pitch axis', how] + [_qc.fmt(float(c), 6) for c in axis]]


_collectRowsWithPitchAxis.__wrapped__ = _collectRowsWithoutPitchAxis
ForceReportDialog._collectRows = _collectRowsWithPitchAxis
