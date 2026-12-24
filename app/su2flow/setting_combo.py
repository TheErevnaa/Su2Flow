"""Lists of SU2 options with plain names, in the native wrapped task forms.

The text of an entry stays the SU2 name, so the saved value, the API and every reader of the list keep it. Only the painted
text, the search and the accessible text use the plain names of plain_names.py.
"""
import re
import time
import unicodedata
from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QColor, QFontDatabase, QFontMetrics
from PySide6.QtWidgets import (QApplication, QComboBox, QStyle, QStyledItemDelegate, QStyleOptionComboBox,
                               QStyleOptionViewItem, QStylePainter)

GAP = 24                                # between the plain name and the SU2 name of the open list
_typed = {'where': None, 'text': '', 'at': 0.}      # one keyboard. A choice can build the form and its boxes anew between two letters


def _plain(text):
    """Letters as a keyboard gives them: no accents, no long dashes, no capitals."""
    text = unicodedata.normalize('NFKD', text.replace('–', '-').replace('—', '-'))
    return ''.join(c for c in text if not unicodedata.combining(c)).casefold()


def search(entries, typed, current=-1):
    """The row that the typed text finds, or -1. ``entries`` holds (name, SU2 name), or None for a row that cannot be chosen.

    The text is the start of any word of the name or the start of the SU2 name. The first letter looks behind the current row,
    each further letter keeps the row while it fits, and the same letter again goes to the next row.
    """
    typed = _plain(typed)

    def fits(entry, text):
        name = _plain(entry[0])
        return _plain(entry[1]).startswith(text) or any(name.startswith(text, m.start()) for m in re.finditer(r'\w+', name))

    def find(text, start):
        rows = [(start+i) % len(entries) for i in range(len(entries))]
        return next((r for r in rows if entries[r] and fits(entries[r], text)), -1)
    if not entries or not typed:
        return -1
    row = find(typed, max(current, 0) if len(typed) > 1 else current+1)
    if row < 0 and len(typed) > 1 and len(set(typed)) == 1:
        row = find(typed[0], current+1)
    return row


def _small_font(font):
    try:
        from su2flow_ui.view.theming.fonts import monoFont
        return monoFont('font.size.xs')
    except ImportError:                 # a form that is built without the shell
        mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        mono.setPointSizeF(max(6., font.pointSizeF()-1))
        return mono


def _muted(palette, enabled=True):
    try:
        from su2flow_ui.view.theming import status_colors
        return QColor(status_colors.token('status.muted.text' if enabled else 'text.disabled'))
    except ImportError:
        return palette.placeholderText().color()


class NameDelegate(QStyledItemDelegate):
    """One row of the open list: the plain name on the left, the SU2 name on the right, smaller and muted."""

    def _width(self, box, row):
        return QFontMetrics(_small_font(box.font())).horizontalAdvance(box.su2(row))+GAP if box.named(row) else 0

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.text = self.parent().shown(index.row())

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        return QSize(size.width()+self._width(self.parent(), index.row()), size.height())

    def paint(self, painter, option, index):
        box, row = self.parent(), index.row()
        if not box.named(row):
            return super().paint(painter, option, index)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()
        area = style.subElementRect(QStyle.SE_ItemViewItemText, opt, opt.widget).adjusted(3, 0, -3, 0)
        opt.text = opt.fontMetrics.elidedText(opt.text, Qt.ElideRight, area.width()-self._width(box, row))
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
        marked = index.data(Qt.ForegroundRole)
        painter.save()
        painter.setFont(_small_font(opt.font))
        enabled = bool(opt.state & QStyle.State_Enabled)
        painter.setPen(QColor(marked) if marked is not None and enabled else _muted(opt.palette, enabled))
        painter.drawText(area, Qt.AlignRight | Qt.AlignVCenter, box.su2(row))
        painter.restore()


class SettingCombo(QComboBox):
    # Leave the existing form in charge of row placement. Reserve space
    # for the selected method only, never force a wider settings panel.
    _cap = 256

    def __init__(self, help_text, names=None):
        """``names`` maps the SU2 names of the options to plain names (plain_names.of)."""
        super().__init__()
        self._help = help_text
        self._names = names or {}
        self._delegate = None
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(7)
        self._given = 0     # the width that the form gave this box, once it is wider than its own hint
        self.currentTextChanged.connect(self._changed)
        self._changed()

    def su2(self, row):
        """The SU2 name of a row. A list with its own labels keeps it in the data."""
        value = self.itemData(row)
        return value if isinstance(value, str) else self.itemText(row)

    def named(self, row):
        return self.su2(row) in self._names

    def shown(self, row):
        """The painted text of a row."""
        return self._names.get(self.su2(row)) or self.itemText(row)

    def setToolTip(self, text):
        self._help = text
        self._changed()

    def _changed(self, *_):
        row = self.currentIndex()
        value = self.su2(row) if row >= 0 else ''
        text = self._help+('\n' if self._help and value else '')+value
        super().setToolTip(text)
        self.setAccessibleDescription(f'{self.shown(row)}, {text}' if row >= 0 and self.named(row) else '')
        self.updateGeometry()

    def retain(self, text, reason):
        """Show a previously saved unavailable option without offering it anew."""
        from .quantity_choices import mark
        index = self.findText(text)
        if index >= 0:
            mark(self, index, reason)

    def initStyleOption(self, option):
        super().initStyleOption(option)
        if self.currentIndex() >= 0:
            option.currentText = self.shown(self.currentIndex())

    def _space(self, width):
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        opt.rect.setWidth(width)
        area = self.style().subControlRect(QStyle.CC_ComboBox, opt, QStyle.SC_ComboBoxEditField, self)
        return max(1, area.width() - 6)

    def lines(self, width):
        text = self.shown(self.currentIndex()) if self.currentIndex() >= 0 else ''
        measure = self.fontMetrics().horizontalAdvance
        space = self._space(width)
        lines = []
        while text and measure(text) > space:
            end = len(text)
            while end > 1 and measure(text[:end].rstrip()) > space:
                end -= 1
            cut = max(text.rfind(c, 0, end) for c in '_ -–/') + 1 or end
            lines.append(text[:cut])
            text = text[cut:]
        return lines + [text]

    def minimumSizeHint(self):
        base = super().minimumSizeHint()
        fm = self.fontMetrics()
        extra = self._cap - self._space(self._cap)
        # WrapLongRows can deduct the form gap after testing the row width.
        gap = max(0, self.style().pixelMetric(QStyle.PM_LayoutHorizontalSpacing, None, self))
        text = self.shown(self.currentIndex()) if self.currentIndex() >= 0 else ''
        width = min(self._cap, fm.horizontalAdvance(text) + extra + gap + 2)
        width = max(base.width(), width)
        return QSize(width, base.height() + (len(self.lines(max(width, self._given))) - 1) * fm.lineSpacing())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        old, self._given = self._given, self.width()
        if len(self.lines(old or self._cap)) != len(self.lines(self._given)):
            self.updateGeometry()       # a name that fits on one line needs the height of one line

    def sizeHint(self):
        return super().sizeHint().expandedTo(self.minimumSizeHint())

    def paintEvent(self, event):
        lines = self.lines(self.width())
        if len(lines) == 1:
            return super().paintEvent(event)
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        painter = QStylePainter(self)
        try:
            painter.drawComplexControl(QStyle.CC_ComboBox, opt)
            opt.currentText = '\n'.join(line.strip() for line in lines)
            painter.drawControl(QStyle.CE_ComboBoxLabel, opt)
        finally:
            painter.end()

    def _find(self, event, current):
        """The row for one more typed letter. None: the key is no text, so Qt handles it."""
        text, now = event.text(), time.monotonic()
        where = self.objectName() or id(self)
        running = _typed['where'] == where and now-_typed['at'] <= QApplication.keyboardInputInterval()/1000
        if not text or not text.isprintable() or text == ' ' and not running:
            return None
        text = _typed['text']+text if running else text
        rows = range(self.count())
        model, column = self.model(), self.modelColumn()
        entries = [(self.shown(r), self.su2(r)) if model.flags(model.index(r, column)) & Qt.ItemIsEnabled else None for r in rows]
        row = search(entries, text, current)
        _typed.update(where=where, text=text, at=time.monotonic())
        return row

    def keyPressEvent(self, event):
        row = self._find(event, self.currentIndex())
        if row is None:
            return super().keyPressEvent(event)
        if row >= 0 and row != self.currentIndex():
            self.setCurrentIndex(row)
            self.activated.emit(row)
            self.textActivated.emit(self.itemText(row))
            _typed['at'] = time.monotonic()         # the time that the choice took is no pause of the typist

    def eventFilter(self, watched, event):
        """Letters typed in the open list."""
        if event.type() == QEvent.KeyPress and self._delegate is not None and watched is self.view():
            row = self._find(event, self.view().currentIndex().row())
            if row is not None:
                if row >= 0:
                    self.view().setCurrentIndex(self.model().index(row, self.modelColumn(), self.rootModelIndex()))
                return True
        return super().eventFilter(watched, event)

    def showPopup(self):
        view = self.view()
        if self._delegate is None:
            self._delegate = NameDelegate(self)
            self.setItemDelegate(self._delegate)
            view.installEventFilter(self)
        for row in range(self.count()):
            if self.named(row):
                self.setItemData(row, f'{self.shown(row)}, {self.su2(row)}', Qt.AccessibleTextRole)
        # The list keeps full, unchanged tokens on single lines.
        view.setMinimumWidth(view.sizeHintForColumn(0) + self.style().pixelMetric(QStyle.PM_ScrollBarExtent) + 8)
        super().showPopup()
