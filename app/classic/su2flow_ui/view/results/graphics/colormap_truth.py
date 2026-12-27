"""The colour editor shows what the legend will show: a checked Log scale, present values and a true preview."""
from __future__ import annotations

import numpy as np
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from su2flow_ui.base.render import colormap_options as O
from su2flow_ui.view.results.graphics import colormap_range_modes as RM
from su2flow_ui.view.results.graphics import legend_units
from su2flow_ui.view.results.graphics.field_in_editor import shown


def loadedValues(graphic) -> np.ndarray:
    """The finite values of the field on the surfaces of the graphic, in stored units; empty when not loaded."""
    from su2flow_ui.view.results.graphics.colormap_extras import graphicValues
    values = np.asarray(graphicValues(graphic), dtype=float)
    return values[np.isfinite(values)]


def showData(dialog) -> None:
    graphic = shown(dialog)
    values = loadedValues(graphic)
    ui = dialog._ui
    if values.size:
        RM.showNow(ui.rangeMin, ui.rangeMax,
                   legend_units.shownRange(graphic, float(values.min()), float(values.max())))
    elif getattr(dialog._graphic, 'displayItems', None):       # loaded streamlines keep their own range
        for edit in (ui.rangeMin, ui.rangeMax):
            edit.setProperty('number', None)
            edit.clear()


def lowEnd(dialog):
    """Where the colour range starts, in the shown unit; None when unknown."""
    ui = dialog._ui
    text = ui.customRangeMin.text() if ui.useCustomRange.isChecked() else RM.nowTexts(ui.rangeMin, ui.rangeMax)[0]
    try:
        return float(text)
    except ValueError:
        return None


def smallestAboveZero(dialog):
    graphic = shown(dialog)
    values = loadedValues(graphic)
    if not values.size:
        return None
    least = legend_units.shownRange(graphic, float(values.min()), float(values.min()))[0]
    if least > 0:
        return float(least)
    factor = legend_units.graphicDisplay(graphic).factor
    positive = values[values * factor > 0] * factor
    return float(positive.min()) if positive.size else None


def refusal(dialog) -> str:
    """Why a Log scale is not possible for the present range; '' when it is."""
    low = lowEnd(dialog)
    if low is None or low > 0:
        return ''
    text = dialog.tr('Log scale needs a range above 0.')
    least = smallestAboveZero(dialog)
    if least is not None:
        text += ' ' + dialog.tr('Smallest value above 0: {}').format(f'{least:.2g}')
    return text


def _say(dialog, text) -> None:
    dialog._logNote.setText(text)
    dialog._logNote.setHidden(not text)
    least = smallestAboveZero(dialog) if text else None
    dialog._logUse.setHidden(least is None)
    if least is not None:
        dialog._logUse.setText(dialog.tr('Use {}').format(f'{least:.2g}'))


def _ticked(dialog, on) -> None:
    if not on:
        return
    text = refusal(dialog)
    if text:
        dialog._logScale.blockSignals(True)
        dialog._logScale.setChecked(False)
        dialog._logScale.blockSignals(False)
    _say(dialog, text)


def useSmallest(dialog) -> None:
    """A custom range from the smallest value above 0, then the Log scale."""
    ui = dialog._ui
    least = smallestAboveZero(dialog)
    if least is None:
        return
    high = ui.customRangeMax.text() if ui.useCustomRange.isChecked() else RM.nowTexts(ui.rangeMin, ui.rangeMax)[1]
    try:
        top = float(high)
    except ValueError:
        top = least
    if not top > least:
        top = least * 10
    ui.useCustomRange.setChecked(True)
    ui.customRangeMin.setText(f'{least:.12g}')
    ui.customRangeMax.setText(f'{top:.12g}')
    _say(dialog, '')
    dialog._logScale.setChecked(True)


def stripColours(dialog, scheme, count: int) -> list:
    """The colours of the legend for this scheme: the number of colours, Reverse, centre and opacity."""
    from vtkmodules.vtkCommonCore import vtkLookupTable
    from su2flow_ui.base.graphic.color_scheme import getColorTable
    try:
        levels = max(1, min(256, int(dialog._ui.numberOfLevels.text())))
    except ValueError:
        levels = count
    table = getColorTable(scheme, levels)
    lut = vtkLookupTable()
    lut.SetNumberOfTableValues(levels)
    for i in range(levels):
        lut.SetTableValue(i, table[3 * i], table[3 * i + 1], table[3 * i + 2])
    extras = getattr(dialog, '_p4Extras', None)
    if extras is not None:
        ui = dialog._ui
        low = lowEnd(dialog)
        try:
            high = float(ui.customRangeMax.text() if ui.useCustomRange.isChecked()
                         else RM.nowTexts(ui.rangeMin, ui.rangeMax)[1])
        except ValueError:
            high = None
        O.applyLookupTableOptions(lut, {O.REVERSE: 'true' if extras.reverse.isChecked() else 'false',
                                        O.CENTER: extras.centre.text(), O.OPACITY: extras.opacity.text()},
                                  0.0 if low is None or high is None else low,
                                  1.0 if low is None or high is None else high)
    return [lut.GetTableValue(i) for i in range(levels)]


def _strip(dialog) -> None:
    bar = getattr(dialog, '_colorbarWidget', None)
    if bar is not None:
        bar.look = lambda scheme, count: stripColours(dialog, scheme, count)
        bar.update()


def install(dialog) -> None:
    box = dialog._logScale
    row = QWidget()
    layout = QVBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    dialog._logNote = QLabel()
    dialog._logNote.setObjectName('logScaleNote')
    dialog._logNote.setProperty('role', 'caption')
    dialog._logNote.setWordWrap(True)
    dialog._logUse = QPushButton()
    dialog._logUse.setObjectName('logScaleUseMin')
    dialog._logUse.setAutoDefault(False)
    dialog._logUse.clicked.connect(lambda: useSmallest(dialog))
    host = box.parentWidget()
    if host is not None and host.layout() is not None:
        host.layout().replaceWidget(box, row)
    layout.addWidget(box)
    layout.addWidget(dialog._logNote)
    layout.addWidget(dialog._logUse)
    dialog._logRow = row
    showData(dialog)
    _say(dialog, refusal(dialog) if box.isChecked() else '')       # a saved tick stays, with the reason
    box.toggled.connect(lambda on: _ticked(dialog, on))
    ui = dialog._ui
    changed = [ui.numberOfLevels.textChanged]
    extras = getattr(dialog, '_p4Extras', None)
    if extras is not None:
        changed += [extras.reverse.toggled, extras.centre.textChanged, extras.opacity.textChanged]
    for signal in changed:
        signal.connect(lambda *_: _strip(dialog))
    _strip(dialog)
