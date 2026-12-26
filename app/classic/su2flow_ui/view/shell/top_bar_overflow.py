#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The >> button of the bar above the picture: the tools that do not fit beside the others are in its menu.

The same way as the output panel's row (output_strip.SQUEEZE_ORDER). Whole groups step aside, so the tools that stay
keep their place, and they come back when there is room.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QAbstractButton, QComboBox, QMenu, QToolButton

#: which group steps aside first; the camera stays longest
SQUEEZE_ORDER = ('BG', 'Measure', 'Display', 'Show', 'Camera')
#: the separator before a group
_RULE = {'Camera': 'show', 'Measure': 'camera', 'Display': 'measure'}
_BAR_ORDER = ('Show', 'Camera', 'Measure', 'Display', 'BG')


class TopBarOverflow(QObject):
    def __init__(self, chrome):
        super().__init__(chrome)
        self._chrome = chrome
        self._seen = None
        self.hidden: tuple = ()
        b = self.button = QToolButton()
        b.setObjectName('shell.bar.top.more')
        b.setText('»')
        b.setToolTip(chrome.tr('More picture tools'))
        b.setAccessibleName(chrome.tr('More picture tools'))
        b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.menu = QMenu(b)
        self.menu.setObjectName('shell.bar.top.more.menu')
        self.menu.aboutToShow.connect(self.fill)
        b.setMenu(self.menu)
        b.hide()
        self._again = QTimer(self)
        self._again.setSingleShot(True)
        self._again.timeout.connect(self._grown)
        chrome.bar('top')._content.installEventFilter(self)

    def eventFilter(self, _obj, event) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:
            self._again.start(0)
        return False

    def _grown(self) -> None:
        """A tool or its text came or grew after the bar was laid out: lay it out again, once per new size."""
        chrome, bar = self._chrome, self._chrome.bar('top')
        if chrome._regions is None or getattr(chrome, '_dead', False):
            return
        now = bar.contentLayout().sizeHint().width() + 2, bar.width(), chrome._regions.tbTop.w
        if now[0] > now[1] and now != self._seen:
            self._seen = now
            chrome.applyRegions(chrome._regions)

    # -- what fits ------------------------------------------------------------
    def _width(self, name: str) -> int:
        space = self._chrome.bar('top').contentLayout().spacing()
        rule = self._chrome._seps[_RULE[name]].width() + space if name in _RULE else 0
        return self._chrome.group(name).sizeHint().width() + space + rule

    def extra(self) -> int:
        """The width that the bar would take more if every group were on it."""
        if not self.hidden:
            return 0
        space = self._chrome.bar('top').contentLayout().spacing()
        return sum(map(self._width, self.hidden)) - self.button.sizeHint().width() - space

    def fit(self, room: int) -> None:
        """Put as many groups in the menu as it takes to stay within ``room`` (0: not known yet)."""
        lay = self._chrome.bar('top').contentLayout()
        self.button.ensurePolished()
        self.apply()
        lay.invalidate()
        need = lay.sizeHint().width() + 2 + self.extra()
        hidden = []
        if 0 < room < need:
            need += self.button.sizeHint().width() + lay.spacing()
            for name in SQUEEZE_ORDER:
                if need <= room:
                    break
                need -= self._width(name)
                hidden.append(name)
        if tuple(hidden) != self.hidden:
            self.hidden = tuple(hidden)
            self.apply()
            lay.invalidate()
        while hidden and lay.sizeHint().width() + 2 > room and len(hidden) < len(SQUEEZE_ORDER):
            hidden.append(SQUEEZE_ORDER[len(hidden)])      # the bar is wider than its parts told
            self.hidden = tuple(hidden)
            self.apply()
            lay.invalidate()

    def apply(self) -> None:
        first = True
        for name in _BAR_ORDER:
            on = name not in self.hidden
            self._chrome.group(name).setVisible(on)
            if name in _RULE:
                self._chrome._seps[_RULE[name]].setVisible(on and not first)
            first = first and not on
        self.button.setVisible(bool(self.hidden))

    # -- the menu -------------------------------------------------------------
    def fill(self) -> None:
        self.menu.clear()
        for name in _BAR_ORDER:
            if name not in self.hidden:
                continue
            if self.menu.actions():
                self.menu.addSeparator()
            row = self._chrome.group(name).row
            for i in range(row.count()):
                w = row.itemAt(i).widget()
                if w is not None and not w.isHidden():
                    self._entry(w)

    def _entry(self, w) -> None:
        text = (w.toolTip() or w.text()) if isinstance(w, QAbstractButton) else ''
        if isinstance(w, QComboBox):
            sub = self.menu.addMenu(self._chrome.tr('Display style'))
            for i in range(w.count()):
                a = sub.addAction(w.itemText(i))
                a.setCheckable(True)
                a.setChecked(i == w.currentIndex())
                a.triggered.connect(lambda _c=False, i=i: w.setCurrentIndex(i))
            return
        if not isinstance(w, QAbstractButton):
            return
        act = QAction(w.icon(), text, self.menu)
        act.setEnabled(w.isEnabled())
        own = w.menu() if hasattr(w, 'menu') else None
        if own is not None:
            act.setMenu(own)
        else:
            act.setCheckable(w.isCheckable())
            act.setChecked(w.isChecked())
            act.triggered.connect(lambda _c=False: w.click())
        self.menu.addAction(act)
