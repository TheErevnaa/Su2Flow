#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Visible feedback for refused input in the Results workspace (P3 VT-07/VT-08).

A plain QSpinBox clamps or reverts out-of-range text without a word.  These
helpers keep the previous value but say so: a red frame plus a tooltip with the
reason, cleared by the next good entry.  Same look as the section panel's
``_CompactSpin`` / ``_CountSpin`` (section_panel._INVALID_STYLE).
"""
from __future__ import annotations

import math
import re

from PySide6.QtCore import Signal
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QDoubleSpinBox, QSpinBox
from su2flow.own_style import setOwnStyle
from su2flow_ui.base.graphic.props_xml import numberText

INVALID_STYLE = 'border: 2px solid #d32f2f;'
_TIP = '_validTip'


def _isWidget(widget) -> bool:
    return hasattr(widget, 'property') and hasattr(widget, 'setStyleSheet')


def markInvalid(widget, text: str) -> None:
    """Red frame + the reason as tooltip; the widget's own tooltip comes back later."""
    if not _isWidget(widget):
        return
    if not widget.property('invalid'):
        widget.setProperty(_TIP, widget.toolTip())
    widget.setStyleSheet(INVALID_STYLE)
    widget.setToolTip(text)
    widget.setProperty('invalid', True)


def clearInvalid(widget) -> None:
    if _isWidget(widget) and widget.property('invalid'):
        setOwnStyle(widget, '')
        widget.setToolTip(widget.property(_TIP) or '')
        widget.setProperty('invalid', False)


def isInvalid(widget) -> bool:
    return _isWidget(widget) and bool(widget.property('invalid'))


def _strip(box, text: str) -> str:
    raw = text.strip()
    prefix, suffix = box.prefix().strip(), box.suffix().strip()
    if prefix and raw.startswith(prefix):
        raw = raw[len(prefix):].strip()
    if suffix and raw.endswith(suffix):
        raw = raw[:-len(suffix)].strip()
    return raw


class _Checked:
    """Mixin: accept any text while typing, parse it on commit, refuse visibly.
    The concrete classes declare ``inputRejected(str)`` / ``inputAccepted()``."""

    def _setUpChecked(self):
        self.editingFinished.connect(self._showKeptValue)

    def validate(self, text, pos):
        return QValidator.State.Acceptable, text, pos

    def _parse(self, raw):          # -> value; ValueError(message) when refused
        raise NotImplementedError

    def _fmt(self, value) -> str:
        return self.textFromValue(value)

    def valueFromText(self, text):
        kept = self.value()
        try:
            value = self._parse(_strip(self, text))
            if not (self.minimum() <= value <= self.maximum()):
                raise ValueError(f'{self._fmt(value)} is outside the allowed range '
                                 f'{self._fmt(self.minimum())} to {self._fmt(self.maximum())}: '
                                 f'{self._fmt(kept)} is kept.')
        except ValueError as exc:
            markInvalid(self, str(exc))
            self.inputRejected.emit(str(exc))
            return kept
        clearInvalid(self)
        self.inputAccepted.emit()
        return value

    def _showKeptValue(self):
        """After a refused commit show the kept value (the frame and tip stay)."""
        if isInvalid(self):
            shown = self.prefix() + self.textFromValue(self.value()) + self.suffix()
            if self.lineEdit().text() != shown:
                self.lineEdit().setText(shown)


class CheckedSpinBox(_Checked, QSpinBox):
    inputRejected = Signal(str)
    inputAccepted = Signal()

    def __init__(self, parent=None):
        QSpinBox.__init__(self, parent)
        self._setUpChecked()

    def _parse(self, raw):
        if not re.fullmatch(r'[+-]?\d+', raw):
            raise ValueError(f"Cannot read '{raw}' as a whole number: "
                             f'{self.value()} is kept.')
        return int(raw)


class CheckedDoubleSpinBox(_Checked, QDoubleSpinBox):
    inputRejected = Signal(str)
    inputAccepted = Signal()

    def __init__(self, parent=None, decimals=None, minimum=None, maximum=None):
        QDoubleSpinBox.__init__(self, parent)
        if decimals is not None:
            self.setDecimals(decimals)
        if minimum is not None:
            self.setMinimum(minimum)
        if maximum is not None:
            self.setMaximum(maximum)
        self._setUpChecked()

    def _fmt(self, value) -> str:
        return f'{value:g}'

    def _parse(self, raw):
        try:
            value = float(raw)
        except ValueError:
            raise ValueError(f"Cannot read '{raw}' as a number: "
                             f'{self._fmt(self.value())} is kept.') from None
        if not math.isfinite(value):
            raise ValueError(f"'{raw}' is not a finite number: "
                             f'{self._fmt(self.value())} is kept.')
        return value


class ExactSpinBox(QDoubleSpinBox):
    """A number box that keeps and shows every digit of its value.

    A plain QDoubleSpinBox rounds to its decimals, also a value nobody edited: 3.3e-07 became 0.
    ``decimals`` only sets how wide the box asks to be. 1.8e-05 can be typed. With ``shown`` the text has that many
    digits, and text that nobody changed stands for the full number."""

    def __init__(self, parent=None, decimals=6, shown=None, **options):
        super().__init__(parent)
        self._shown = shown
        self._sizeDecimals, self._sizing = decimals, False
        super().setDecimals(323)        # the most Qt takes: its own rounding changes nothing
        for name, value in options.items():
            getattr(self, f'set{name[0].upper()}{name[1:]}')(value)

    def textFromValue(self, value):
        if self._sizing:
            return f'{value:.{self._sizeDecimals}f}'
        text = numberText(value) if self._shown is None else f'{value:.{self._shown}g}'
        return text.replace('.', self.locale().decimalPoint())

    def _number(self, text):
        return float(_strip(self, text).replace(self.locale().decimalPoint(), '.'))

    def valueFromText(self, text):
        if self._shown is not None and _strip(self, text) == self.textFromValue(self.value()):
            return self.value()
        try:
            return self._number(text)
        except ValueError:
            return self.value()

    def validate(self, text, pos):
        State = QValidator.State
        raw = _strip(self, text).replace(self.locale().decimalPoint(), '.')
        if not re.fullmatch(r'[+-]?\d*\.?\d*([eE][+-]?\d*)?', raw) or (raw.startswith('-') and self.minimum() >= 0):
            return State.Invalid, text, pos
        try:
            value = float(raw)
        except ValueError:
            return State.Intermediate, text, pos
        if self.minimum() <= value <= self.maximum():
            return State.Acceptable, text, pos
        beyond = value > max(self.maximum(), 0) or value < min(self.minimum(), 0)
        return (State.Invalid if beyond else State.Intermediate), text, pos

    def stepBy(self, steps):
        self.interpretText()
        step = self.singleStep()
        if self.stepType() == QDoubleSpinBox.StepType.AdaptiveDecimalStepType:     # a tenth of the first digit
            size = abs(self.value())/(1.01 if self.value()*steps < 0 else 1)
            step = 10.0**(math.floor(math.log10(size)) - 1) if size else 1e-6
        self.setValue(float(f'{self.value() + steps * step:.12g}'))    # 0.1 + 0.05 is 0.15
        self.selectAll()

    def _asked(self, hint):
        self._sizing = True
        try:
            return hint()
        finally:
            self._sizing = False

    def sizeHint(self):
        return self._asked(super().sizeHint)

    def minimumSizeHint(self):
        return self._asked(super().minimumSizeHint)


def checkedFloat(text: str):
    """A finite float from ``text``, else None (the Classic dialog rule plus finiteness)."""
    try:
        value = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None
