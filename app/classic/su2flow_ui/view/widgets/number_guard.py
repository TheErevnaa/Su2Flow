#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""One rule for every number box of the window, whatever the language of the computer (``su2flow_core.number_text``).

Qt reads a number box in the language of the computer. With English (US) it takes a comma for a group sign and drops
it, so 0,5 became 5. With German it does the same with the point. A box that only refuses the comma is no better: the
next key still makes 05 of it. So such text now stays in the box, marked, with the text to type instead, and is
never used as a number.

``install`` sets the number format for all boxes. A box is prepared when it gets the keyboard, so no form has to do
anything: line edits with a number validator, and spin boxes. A spin box keeps the value it had before.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QLocale, QObject, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QDoubleValidator, QFocusEvent, QIntValidator, QRegularExpressionValidator, QValidator
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QDoubleSpinBox, QLineEdit, QPushButton,
                               QSpinBox)

from su2flow_core.number_text import numberHint

from .inline_number_check import _NumberCheck

_ENTER = (Qt.Key.Key_Return, Qt.Key.Key_Enter)
_STEP = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown)
_installed = []


def numberLocale() -> QLocale:
    """Decimal point, and no comma as group sign: Qt's C and US formats drop a comma even when told to refuse it."""
    locale = QLocale(QLocale.Language.English, QLocale.Country.Switzerland)
    locale.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator | QLocale.NumberOption.RejectGroupSeparator)
    return locale


def _accepts(validator, text) -> bool:
    return validator.validate(text, len(text))[0] == QValidator.State.Acceptable


def _wholeOf(validator):
    """True for a box of whole numbers, False for decimal numbers, None for a box that takes other text."""
    if isinstance(validator, QIntValidator):
        return True
    if isinstance(validator, QDoubleValidator):
        return False
    if isinstance(validator, QRegularExpressionValidator) and _accepts(validator, '15') \
            and not any(_accepts(validator, text) for text in ('a', '1,5', '1 5')):
        return not _accepts(validator, '1.5')
    return None


class _KeepText(QValidator):
    """The box's own rule, but a comma or a group sign stays in the text. Nothing is rewritten on leaving the box."""

    def __init__(self, edit, rule, whole):
        super().__init__(edit)
        self._rule, self.whole = rule, whole

    def validate(self, text, pos):
        if numberHint(text, self.whole):
            return QValidator.State.Intermediate, text, pos
        return self._rule.validate(text, pos)


class _KeepSpinText(QValidator):
    """The same for a spin box. Meanwhile Qt must not read the text after each key."""

    def __init__(self, spin):
        super().__init__(spin.lineEdit())
        self.whole = isinstance(spin, QSpinBox)
        self._tracking = None

    def validate(self, text, pos):
        spin = self.parent().parent()
        if numberHint(plainText(spin, text), self.whole):
            if self._tracking is None:
                self._tracking = spin.keyboardTracking()
                spin.setKeyboardTracking(False)
            return QValidator.State.Intermediate, text, pos
        if self._tracking is not None:
            spin.setKeyboardTracking(self._tracking)
            self._tracking = None
        return spin.validate(text, pos)


def plainText(spin, text: str) -> str:
    """``text`` of ``spin`` without its prefix and suffix."""
    return text.removeprefix(spin.prefix()).removesuffix(spin.suffix())


class _SpinKeeper(QObject):
    """Refused text of a spin box stays, and the box keeps the value from before the typing."""

    def __init__(self, spin):
        super().__init__(spin)
        self._spin, self._edit, self._watched = spin, spin.lineEdit(), []
        self._typing = self._refused = False
        self._leaving = QTimer(self, singleShot=True, interval=0)
        self._leaving.timeout.connect(self._left)
        self._remember()
        # Qt reports a key first as edited text, then sets the value, then reports the changed text to us.
        self._edit.textEdited.connect(lambda *_: setattr(self, '_typing', True))
        self._edit.textChanged.connect(self._textChanged)
        spin.valueChanged.connect(lambda *_: self._typing or self._remember())
        spin.editingFinished.connect(self._remember)
        spin.installEventFilter(self)

    def _remember(self):
        spin = self._spin
        self._before = spin.value()
        special = spin.specialValueText() if self._before == spin.minimum() else ''
        spin.setProperty('keptNumber', special or spin.textFromValue(self._before))

    def _look(self) -> bool:
        """Is the text refused now?"""
        text = plainText(self._spin, self._edit.text()).strip()
        self._refused = bool(numberHint(text, isinstance(self._spin, QSpinBox)))
        return self._refused

    def _textChanged(self, *_):
        self._typing = False
        if not self._look():
            return
        if self._spin.value() != self._before:      # the first keys changed it already
            typed, cursor = self._edit.text(), self._edit.cursorPosition()
            with QSignalBlocker(self._edit):
                self._spin.setValue(self._before)
                self._edit.setText(typed)
                self._edit.setCursorPosition(cursor)
                self._edit.validator().validate(typed, cursor)
            self._edit.textChanged.emit(typed)
        self._watchDialog()

    def _putBack(self):
        """The value of the box, also in its text."""
        self._spin.setValue(self._before)
        self._edit.validator().validate(self._edit.text(), 0)
        self._edit.textChanged.emit(self._edit.text())      # Qt fills the box without a word

    def _say(self):
        if self._look():
            self._edit.inputRejected.emit()     # the box and its form say why

    def _watchDialog(self):
        """OK does not close a dialog over refused text."""
        dialog = self._spin.window()
        if not isinstance(dialog, QDialog):
            return
        accepting = [button for button in dialog.findChildren(QPushButton) if button.isDefault()]
        for box in dialog.findChildren(QDialogButtonBox):
            accepting += [b for b in box.buttons() if box.buttonRole(b) == QDialogButtonBox.ButtonRole.AcceptRole]
        for target in (dialog, *accepting):
            if target not in self._watched:
                target.installEventFilter(self)
                self._watched.append(target)

    def eventFilter(self, obj, event):
        kind = event.type()
        key = event.key() if kind == QEvent.Type.KeyPress else None
        if obj is not self._spin:
            pressed = kind == QEvent.Type.MouseButtonPress and obj is not self._spin.window()
            if (pressed or key in _ENTER) and self._spin.isVisible() and self._look():
                self._spin.setFocus()
                self._say()
                return True
            return False
        if kind in (QEvent.Type.FocusOut, QEvent.Type.Hide):
            # Qt would read the text here. It also sends these while it deletes the box, when nothing of the box may
            # be touched any more.
            if self._refused:
                self._leaving.start()
            return self._refused
        if kind == QEvent.Type.FocusIn:
            if not self._look():
                self._remember()
        elif kind == QEvent.Type.Show:
            if self._look():        # typed before the box was hidden
                self._putBack()
        elif key in _ENTER:
            if self._look():
                self._say()
                return True
        elif key in _STEP or kind in (QEvent.Type.MouseButtonPress, QEvent.Type.Wheel):
            if self._look():        # a step starts from the value of the box
                self._putBack()
        return False

    def _left(self):
        """After the focus left refused text."""
        if self._spin.hasFocus() or not self._spin.isVisible():
            return
        QApplication.sendEvent(self._edit, QFocusEvent(QEvent.Type.FocusOut))      # ends the text cursor
        self._say()


def prepare(box) -> None:
    """Give ``box`` the rule, once, when it is a number box."""
    spin = isinstance(box, (QSpinBox, QDoubleSpinBox))
    edit = box.lineEdit() if spin else box
    if not isinstance(edit, QLineEdit) or isinstance(edit.validator(), (_KeepText, _KeepSpinText)):
        return
    if spin:
        edit.setValidator(_KeepSpinText(box))
        _SpinKeeper(box)
        whole = isinstance(box, QSpinBox)
    else:
        whole = _wholeOf(edit.validator())
        if whole is None:
            return
        edit.setValidator(_KeepText(edit, edit.validator(), whole))
    if not box.property('numberCheck'):
        _NumberCheck(box, 'Only a whole number can be typed here.' if whole
                     else 'Only a number can be typed here, such as 1.5 or 2e-3.', lambda text: numberHint(text, whole))


def install(application=None) -> None:
    """Set the number format and watch the keyboard focus, once, before the first window is made."""
    application = application or QApplication.instance()
    if application is None or _installed:
        return
    QLocale.setDefault(numberLocale())
    application.focusChanged.connect(lambda _old, now: prepare(now))
    _installed.append(application)
