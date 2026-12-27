#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Results > Images: what is folded and what is open.

The preview stands fixed below the list. In a window too low for a list and a preview the preview folds to its
heading by itself; opened by hand it then takes the place of the list, and the filters of the list go with it.
The export settings open beside the list when there is room, else in their own window; the list stays.
The fold of the export settings is kept with the saved export settings of the page.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QScrollArea, QToolButton, QVBoxLayout, QWidget

FOLD = 'settingsOpen'       # beside the export settings in the store
LIST_ROOM = 188             # one whole row of cards with their names; the preview shrinks to keep it
LIST_LEAST = 24             # while a message or the button below it needs a line more
CANVAS = 170
CANVAS_SHRUNK = 90          # the preview gives this much way to the list before it folds
CANVAS_LEAST = 40           # the preview in place of the list in a very low window
SIDE_FROM = 720             # a page this wide has room for the settings beside the cards
SIDE_WIDTH = 340


def foldButton(text: str, name: str) -> QToolButton:
    """A heading that opens and closes what belongs to it."""
    button = QToolButton()
    button.setObjectName(name)
    button.setText(text)
    button.setAutoRaise(True)
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    button.setStyleSheet('QToolButton { font-weight: bold; }')
    return button


def setFold(button: QToolButton, opened: bool, what: str) -> None:
    button.setArrowType(Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow)
    button.setToolTip(f'{"Close" if opened else "Open"} {what}')


def _column() -> tuple:
    """A scroll area and the layout the export settings stand in."""
    area, body = QScrollArea(), QWidget()
    lay = QVBoxLayout(body)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addStretch(1)
    area.setWidget(body)
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return area, lay


def _height(item, width: int) -> int:
    return item.heightForWidth(width) if item.hasHeightForWidth() else item.sizeHint().height()


class ImagesFolds(QObject):
    """Shows and hides the three parts of one Images page."""

    def __init__(self, page):
        super().__init__(page)
        self._page = page
        self.low = False
        self._previewChoice = None          # the user's own choice for this window height; None: by itself
        self.settingsOpen = False
        outer = page.layout()
        self._beside(page, outer)
        page.exportBox.layout().removeWidget(page.preview)
        at = outer.indexOf(self.holder) + 1
        outer.insertWidget(at, page.preview)
        page.settingsFold = foldButton('Export settings', 'results.images.settingsFold')
        outer.insertWidget(at + 1, page.settingsFold, 0, Qt.AlignmentFlag.AlignLeft)
        page.scroll.setMinimumHeight(LIST_LEAST)
        page.setTabOrder(page.preview.copyButton, page.settingsFold)
        page.preview.foldButton.clicked.connect(lambda: self.openPreview(not self.previewOpen()))
        page.settingsFold.clicked.connect(lambda: self.openSettings(not self.settingsOpen))
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.fit)
        page.installEventFilter(self)
        self.restore()

    def _beside(self, page, outer) -> None:
        """The list with a column beside it for the export settings, and their window for a narrow page."""
        at = outer.indexOf(page.scroll)
        outer.removeWidget(page.scroll)
        self.holder = QWidget()
        row = QHBoxLayout(self.holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(page.scroll, 1)
        self.side, self._sideColumn = _column()
        self.side.setObjectName('results.images.settingsSide')
        self.side.setFixedWidth(SIDE_WIDTH)
        row.addWidget(self.side)
        outer.insertWidget(at, self.holder, 1)
        self.window = QDialog(page)
        self.window.setObjectName('results.images.settingsWindow')
        self.window.setWindowTitle('Export settings')
        area, self._windowColumn = _column()
        QVBoxLayout(self.window).addWidget(area)
        self.window.resize(SIDE_WIDTH + 60, 560)
        self.window.finished.connect(lambda _result: self.openSettings(False))
        self.wide = False

    # ---- state
    def previewOpen(self) -> bool:
        return self._previewChoice if self._previewChoice is not None else not self.low

    def openPreview(self, on: bool = True) -> None:
        self._previewChoice = bool(on)
        self._apply()

    def openSettings(self, on: bool = True) -> None:
        self.settingsOpen = bool(on)
        self._apply()

    def showList(self) -> None:
        """The scroll area is needed: the recipe of a file opens in it."""
        if self._page.scroll.isHidden():
            self._previewChoice = None
            self._apply()

    def restore(self) -> None:
        """The fold as it was saved with the export settings; closed in a project that has none."""
        self.settingsOpen = bool((self._page.savedSettings() or {}).get(FOLD))
        self._apply()

    # ---- the room there is
    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Show):
            self._timer.start(0)
        elif event.type() == QEvent.Type.Hide:
            self.window.hide()                  # it belongs to the page
        return False

    def _size(self) -> None:
        """The preview takes what the list does not need, between its shrunk and its usual height."""
        page = self._page
        spare = page.height() - self.needed()
        if not page.statusLabel.isHidden():     # a message takes from the preview before the list
            width = page.width() - 2 * page.layout().contentsMargins().left()
            spare -= _height(page.layout().itemAt(page.layout().indexOf(page.statusLabel)), width) + page.layout().spacing()
        page.preview.canvas.setMinimumHeight(
            CANVAS_LEAST if self.low else max(CANVAS_SHRUNK, min(CANVAS, CANVAS_SHRUNK + spare)))

    def fit(self) -> None:
        low = self._page.height() < self.needed()
        if low != self.low:
            self.low = low
            self._previewChoice = None
            self._apply()
            return
        self._size()
        if self.settingsOpen and ((self._page.width() >= SIDE_FROM) != self.wide
                                    or (not self.wide and self.window.isHidden() and self._page.isVisible())):
            self._apply()

    def needed(self) -> int:
        """The height for everything with the preview open and a short list. The same whatever is open now."""
        page, outer = self._page, self._page.layout()
        margins = outer.contentsMargins()
        width = page.width() - margins.left() - margins.right()
        passing = (self.holder, page.preview, page.statusLabel)
        rows = [outer.itemAt(i) for i in range(outer.count())]
        heights = [_height(item, width) for item in rows
                   if item.widget() is not None and item.widget() not in passing and not item.widget().isHidden()]
        if page._chipHolder.isHidden():
            heights.append(page._chipHolder.heightForWidth(width))
        heights += [page.preview.openHeight(width, CANVAS_SHRUNK), LIST_ROOM]
        return sum(heights) + outer.spacing() * (len(heights) - 1) + margins.top() + margins.bottom()

    def _apply(self) -> None:
        page, outer = self._page, self._page.layout()
        preview = self.previewOpen()
        alone = self.low and preview
        self._size()
        page.preview.setOpen(preview)
        self.wide = page.width() >= SIDE_FROM
        column = self._sideColumn if self.wide else self._windowColumn
        if column.indexOf(page.exportBox) < 0:
            column.insertWidget(0, page.exportBox)
        page.exportBox.setVisible(self.settingsOpen)
        self.side.setVisible(self.settingsOpen and self.wide)
        self.window.setVisible(self.settingsOpen and not self.wide and page.isVisible())
        page.scroll.setVisible(not alone)
        self.holder.setVisible(not alone)
        page._chipHolder.setVisible(not (self.low and preview))
        outer.setStretchFactor(self.holder, 0 if alone else 1)
        outer.setStretchFactor(page.preview, 1 if alone else 0)
        setFold(page.settingsFold, self.settingsOpen, 'the size, format, crop and background of the files')
