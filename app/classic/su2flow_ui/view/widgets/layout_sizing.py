#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Helpers that work around two QStackedWidget / QScrollArea sizing quirks.

VScrollArea
    Scrolls only vertically. A plain ``widgetResizable`` QScrollArea drops the inner
    widget's minimum *width*, so a form pane can shrink below the width its content
    needs and clip it (or demand a horizontal scrollbar). This keeps the width floor
    — forms stay fully visible without resizing the window — while letting tall
    content scroll vertically instead of forcing the window past the screen.

makeStackSizeToCurrentPage
    A QStackedWidget reports its size hints as the max over *all* pages, so it is as
    tall as its tallest (often hidden) page. This makes a stack size to its *current*
    page instead, by marking non-current pages' vertical size policy Ignored — so a
    short page (e.g. Dynamic Mesh "None") doesn't inherit a tall sibling's height and
    show a needless scrollbar / empty space.
"""

import re

import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QRect, QSize, QTimer, Qt
from PySide6.QtGui import QCursor, QPainter
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QAbstractScrollArea, QAbstractSpinBox, QApplication, QBoxLayout, QComboBox, QFormLayout, QFrame, QGridLayout, QLabel, QLayout, QLineEdit, QScrollArea,
    QSizePolicy, QStackedWidget, QStyle, QStyleOptionFrame, QTabWidget, QToolTip, QVBoxLayout, QWidget,
)

from su2flow.box_need import box_need
from su2flow_ui.view.widgets.screen_of import screenOf

# Uniform maximum width for form-page content. Without a cap, widgetResizable stretches
# every field to the full pane width, so forms look sparse and "extremely wide". Capping
# keeps fields compact and the pane narrow (it also leaves more room for the 3D view).
# Tune this single value to scale all form pages together.
FORM_CONTENT_MAX_WIDTH = 560
NUMERICAL_CONTENT_MAX_WIDTH = 720

DIALOG_MARGIN = 12
SECTION_SPACING = 10
GROUP_MARGIN = 10
FORM_ROW_SPACING = 6
COMPACT_SPACING = 4
STANDARD_INPUT_HEIGHT = 28
SELECTION_INDICATOR_SIZE = 16
MIN_CLICK_TARGET = 24
NUMERIC_FIELD_MIN_WIDTH = 72
NUMERIC_FIELD_MAX_WIDTH = 120


class VScrollArea(QScrollArea):
    def __init__(self, parent=None, contentMaxWidth=FORM_CONTENT_MAX_WIDTH):
        super().__init__(parent)
        self._contentMaxWidth = int(contentMaxWidth)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def setWidget(self, widget):
        # Cap content width so fields don't stretch across a wide pane. Left-aligned
        # (the scroll area pins its widget top-left), so capped content hugs the left.
        if widget is not None:
            widget.setMaximumWidth(self._contentMaxWidth)
        super().setWidget(widget)

    def setContentMaxWidth(self, width):
        self._contentMaxWidth = max(1, int(width))
        if self.widget() is not None:
            self.widget().setMaximumWidth(self._contentMaxWidth)
        self.updateGeometry()

    def contentMaxWidth(self):
        return self._contentMaxWidth

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        widget = self.widget()
        if widget is not None:
            width = widget.minimumSizeHint().width()
            if width <= 0:
                width = widget.sizeHint().width()
            width = min(width, self._contentMaxWidth)
            width += self.verticalScrollBar().sizeHint().width()
            hint.setWidth(width)
        return hint


def configure_form_layout(layout: QFormLayout, *, wrap=False):
    """Apply consistent margins, spacing, alignment, and field growth."""
    layout.setContentsMargins(GROUP_MARGIN, GROUP_MARGIN, GROUP_MARGIN, GROUP_MARGIN)
    layout.setHorizontalSpacing(SECTION_SPACING)
    layout.setVerticalSpacing(FORM_ROW_SPACING)
    layout.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    layout.setRowWrapPolicy(
        QFormLayout.RowWrapPolicy.WrapLongRows
        if wrap else QFormLayout.RowWrapPolicy.DontWrapRows
    )
    return layout


LABEL_SHARE = 0.45                  # the most that the names of a page take of its width
FIELD_ROOM = 150                    # what a narrow page keeps for the boxes: two buttons side by side


class FormColumns(QObject):
    """One line for the boxes of all forms of a page or window.

    Every form of its own would measure only its own names. This gives all of them one start for the boxes, counted from
    the edge of ``root``, and one right edge. The names take the width of the longest one, but at most LABEL_SHARE of the
    page: a longer name breaks into lines. A box never goes below its name.

    ``names`` are the names that the page can show at some time, so a choice that adds a row moves no box.
    ``width`` returns the width of the page. The default is the width of ``root``. A window with columns gives one column.
    """

    def __init__(self, root, names=(), width=None):
        super().__init__(root)
        self.root, self.names, self.width = root, set(names), width or self.shown_width
        self.widest = 0
        self.told = False
        root.installEventFilter(self)

    @staticmethod
    def of(root, names=(), width=None):
        """The object of this page or window. Its boxes are on one line when this returns."""
        found = root.findChild(FormColumns, options=Qt.FindChildOption.FindDirectChildrenOnly) or FormColumns(root)
        found.names.update(names)
        found.width = width or found.width
        found.arrange()
        return found

    @staticmethod
    def again(widget, names=()):
        """Rows below ``widget`` are new: measure the page around it again. ``names`` are the names it can show."""
        while widget is not None:
            found = widget.findChild(FormColumns, options=Qt.FindChildOption.FindDirectChildrenOnly)
            if found is not None:
                found.names.update(names)
                return found.arrange()
            widget = widget.parentWidget()

    def shown_width(self):
        """The width of the page, but no more than its scroll area shows. A page that is wider only because of its own
        names would else change the names, and these the page again, without an end."""
        view = self.root.parentWidget()
        area = view.parentWidget() if view is not None else None
        if isinstance(area, QScrollArea) and area.viewport() is view and view.width() > 0:
            return min(self.root.width(), view.width())
        return self.root.width()

    def _tell(self, form):
        """New widths count for everything around the form at once, not one event later."""
        layout = form
        while isinstance(layout, QLayout):
            layout.invalidate()
            layout = layout.parent()
        widget = form.parentWidget()
        while widget is not None and widget is not self.root:
            widget.updateGeometry()
            widget = widget.parentWidget()

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Show) and not self.told:
            self.told = True            # the new widths ask for one more layout, not for one more measurement
            try:
                self.arrange()
            finally:
                self.told = False
        elif kind in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self.widest = 0
        return False

    def forms(self):
        """(form, room at the left, room at the right, holds other forms) of each form of this page."""
        found, outer = [], []
        for form in self.root.findChildren(QFormLayout):
            around = []
            place = self._edges(form, around)
            if place is not None and form.rowCount():
                found.append((form, *place))
                outer += around
        return [(form, left, right, form in outer) for form, left, right in found]

    def _edges(self, form, around_it):
        """What stands between the edges of the page and a form, from the margins alone: a folded group has no place yet."""
        host = form.parentWidget()
        if host is None:
            return None
        margins = form.contentsMargins()
        left, right = margins.left(), margins.right()-(form.property('su2_right') or 0)
        layout = form
        while isinstance(layout.parent(), QLayout):
            layout = layout.parent()
            left += layout.contentsMargins().left()
            right += layout.contentsMargins().right()
            if isinstance(layout, QFormLayout):
                around_it.append(layout)
        widget = host
        while True:
            edges = widget.contentsMargins()
            left += edges.left()
            right += edges.right()
            if widget is self.root:
                return left, right
            if widget.isWindow() or isinstance(widget, (QAbstractScrollArea, FreeForm)):
                return None                     # a dialog of the page and a table are pages of their own
            holder = widget.parentWidget()
            if holder is None:
                return None
            around = holder.layout()
            around = layout_of(around, widget) if around is not None else None
            inner = widget
            while isinstance(around, QLayout):
                if beside(around, inner):
                    return None                 # something stands at its left or right: no form of the full width
                left += around.contentsMargins().left()
                right += around.contentsMargins().right()
                if isinstance(around, QFormLayout):
                    around_it.append(around)
                inner, around = around, around.parent()
            widget = holder

    @staticmethod
    def _names(form):
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            label = item.widget() if item is not None else None
            if isinstance(label, QLabel):
                yield row, label

    def arrange(self):
        forms = self.forms()
        page = self.width()
        for box in self.root.findChildren(QLineEdit):
            if not box.property('su2_whole') and not isinstance(box.parent(), (QComboBox, QAbstractSpinBox)):
                WholeText.of(box)
        if not forms or page <= 0:
            return
        need = word = 0
        texts = []
        gap = max(max(form.horizontalSpacing(), 0) for form, *_ in forms)
        for form, left, *_ in forms:
            for _, label in self._names(form):
                label.ensurePolished()
                need = max(need, left+text_width(label))
                word = max(word, left+text_width(label, True))
                texts.append((left, label.text()))
        forms_left = max(left for _, left, *_ in forms)
        metrics = self.root.fontMetrics()
        texts += [(forms_left, name) for name in self.names]
        need = max([need, *(forms_left+metrics.horizontalAdvance(name)+4 for name in self.names)])
        self.widest = max(self.widest, need)
        edge = max(right for _, _, right, _ in forms)
        room = page-edge-gap-FIELD_ROOM
        end = int(max(min(self.widest, page*LABEL_SHARE, room), min(word, page*.55)))
        cuts = [(left+metrics.horizontalAdvance(text[:text.rindex('/')+1]), left+metrics.horizontalAdvance(text)+2)
                for left, text in texts if re.search(r'\([^( ]*/[^( ]*\)$', text)]
        for cut, whole in sorted(cuts, reverse=True):
            if word < cut <= end < whole:
                end = cut-1                             # (kg/m³) stands on one line, a line break is possible behind /
        for form, left, right, holds in forms:
            if form.rowWrapPolicy() != QFormLayout.RowWrapPolicy.DontWrapRows:
                form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
            if form.horizontalSpacing() != gap:
                form.setHorizontalSpacing(gap)
            extra = 0 if holds else edge-right          # a margin here would move the forms inside as well
            if extra != (form.property('su2_right') or 0):
                margins = form.contentsMargins()
                margins.setRight(margins.right()-(form.property('su2_right') or 0)+extra)
                form.setProperty('su2_right', extra)
                form.setContentsMargins(margins)
            width, changed = max(20, end-left), False
            for row, label in self._names(form):
                if not label.wordWrap():
                    label.setWordWrap(True)
                if (label.minimumWidth(), label.maximumWidth()) != (width, width):
                    label.setFixedWidth(width)
                    changed = True
                high = label.heightForWidth(width)
                if label.minimumHeight() != high:
                    label.setMinimumHeight(high)        # every line of a long name
                    changed = True
                item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
                box = item.widget() if item is not None else None
                if isinstance(box, (QLineEdit, QComboBox, QAbstractSpinBox)) and box.maximumWidth() < 16777215:
                    box.setMaximumWidth(16777215)       # one width for all boxes that stand alone
                    policy = box.sizePolicy()
                    policy.setHorizontalPolicy(QSizePolicy.Policy.Expanding)
                    box.setSizePolicy(policy)
            if changed:
                self._tell(form)


class WholeText(QObject):
    """A box shows the start of its text. A text that is too long ends in three dots, and the hint has all of it."""

    @staticmethod
    def of(box):
        if box.property('su2_whole') or box.window() is box:
            return
        box.setProperty('su2_whole', True)
        watcher = WholeText(box)
        box.installEventFilter(watcher)
        box.textChanged.connect(lambda _: box.isModified() or watcher.back())     # never while somebody types
        watcher.back()

    def back(self, *_):
        box = self.parent()
        if not box.hasFocus() and box.cursorPosition():
            box.setCursorPosition(0)

    def eventFilter(self, box, event):
        kind = event.type()
        if kind == QEvent.Type.FocusOut:
            QTimer.singleShot(0, self, self.back)
        elif kind == QEvent.Type.ToolTip and box.text() and box_need(box) > box.width():
            QToolTip.showText(event.globalPos(), '\n'.join(filter(None, (box.text(), box.toolTip()))), box)
            return True
        elif (kind == QEvent.Type.Paint and not box.hasFocus() and box.text() and box_need(box) > box.width()
                and box.echoMode() == QLineEdit.EchoMode.Normal):
            QLineEdit.paintEvent(box, event)
            option = QStyleOptionFrame()
            box.initStyleOption(option)
            area = box.style().subElementRect(QStyle.SubElement.SE_LineEditContents, option, box)
            area.setRight(area.right()-sum(20 for action in box.actions() if not action.icon().isNull()))
            wide = box.fontMetrics().horizontalAdvance('…')+3
            area.setLeft(area.right()-wide)
            painter = QPainter(box)
            painter.fillRect(area, box.palette().base())
            painter.setPen(box.palette().text().color())
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, '…')
            painter.end()
            return True
        return False


class FreeForm(QWidget):
    """Holds a form that keeps its own widths."""


def beside(layout, item):
    """The item shares its row of ``layout`` with others. Columns of equal width (property su2_columns) do not count."""
    if layout.property('su2_columns'):
        return False
    if isinstance(layout, QBoxLayout):
        across = layout.direction() in (QBoxLayout.Direction.LeftToRight, QBoxLayout.Direction.RightToLeft)
        return across and sum(layout.itemAt(i).spacerItem() is None for i in range(layout.count())) > 1
    if isinstance(layout, QGridLayout):
        at = layout.indexOf(item)
        return at >= 0 and layout.getItemPosition(at)[3] < layout.columnCount()
    if isinstance(layout, QFormLayout):
        role = (layout.getLayoutPosition(item) if isinstance(item, QLayout) else layout.getWidgetPosition(item))[1]
        return role != QFormLayout.ItemRole.SpanningRole
    return False


def layout_of(layout, widget):
    """The layout in ``layout`` that holds ``widget`` itself."""
    if layout.indexOf(widget) >= 0:
        return layout
    for at in range(layout.count()):
        inner = layout.itemAt(at).layout()
        found = layout_of(inner, widget) if inner is not None else None
        if found is not None:
            return found
    return None


def text_width(label, word=False):
    """The width that the text of a label needs on one line, or its longest word."""
    text = label.text()
    if label.textFormat() != Qt.TextFormat.PlainText:
        text = re.sub('</?[a-zA-Z][^>]*>', '', text)
    parts = re.split(r'\s+|(?<=-)', text) if word else text.split('\n')
    margins = label.contentsMargins()
    metrics = label.fontMetrics()
    return max((metrics.horizontalAdvance(part) for part in parts), default=0)+margins.left()+margins.right()+2*label.margin()+4


def configure_numeric_field(widget: QLineEdit, minimum=NUMERIC_FIELD_MIN_WIDTH,
                            maximum=NUMERIC_FIELD_MAX_WIDTH):
    """Keep scalar fields compact so adjacent value columns cannot overflow."""
    widget.setMinimumWidth(int(minimum))
    widget.setMaximumWidth(int(maximum))
    widget.setMinimumHeight(STANDARD_INPUT_HEIGHT)
    policy = widget.sizePolicy()
    policy.setHorizontalPolicy(QSizePolicy.Policy.Preferred)
    widget.setSizePolicy(policy)
    return widget


def keep_combo_text_discoverable(combo: QComboBox):
    """Mirror the complete selected caption into a tooltip."""
    combo.setToolTip(combo.currentText())
    combo.currentTextChanged.connect(combo.setToolTip)
    policy = combo.sizePolicy()
    policy.setHorizontalPolicy(QSizePolicy.Policy.Expanding)
    combo.setSizePolicy(policy)
    combo.setMinimumHeight(STANDARD_INPUT_HEIGHT)
    return combo


class ResponsiveGridWidget(QWidget):
    """Reflow section widgets between one and two columns by available width."""
    def __init__(self, parent=None, breakpoint=760, columns=2,
                 independent_columns=False):
        super().__init__(parent)
        self._breakpoint = int(breakpoint)
        self._wideColumns = max(1, int(columns))
        self._independentColumns = bool(independent_columns)
        self._items = []
        self._columns = 0
        self._layout = QGridLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setHorizontalSpacing(SECTION_SPACING)
        self._layout.setVerticalSpacing(SECTION_SPACING)
        self._columnHosts = []
        self._columnLayouts = []
        if self._independentColumns:
            for column in range(self._wideColumns):
                host = QWidget(self)
                host_layout = QVBoxLayout(host)
                host_layout.setContentsMargins(0, 0, 0, 0)
                host_layout.setSpacing(SECTION_SPACING)
                host_policy = host.sizePolicy()
                host_policy.setHorizontalPolicy(QSizePolicy.Policy.Expanding)
                host_policy.setVerticalPolicy(QSizePolicy.Policy.Maximum)
                host.setSizePolicy(host_policy)
                self._layout.addWidget(
                    host, 0, column, Qt.AlignmentFlag.AlignTop)
                self._columnHosts.append(host)
                self._columnLayouts.append(host_layout)

    def addSection(self, widget):
        self._items.append(widget)
        if self._independentColumns:
            policy = widget.sizePolicy()
            policy.setHorizontalPolicy(QSizePolicy.Policy.Expanding)
            policy.setVerticalPolicy(QSizePolicy.Policy.Maximum)
            widget.setSizePolicy(policy)
        self._reflow(force=True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()

    def _reflow(self, force=False):
        columns = self._wideColumns if self.width() >= self._breakpoint else 1
        if not force and columns == self._columns:
            return
        self._columns = columns

        if self._independentColumns:
            for column_layout in self._columnLayouts:
                for widget in self._items:
                    column_layout.removeWidget(widget)
            for column, host in enumerate(self._columnHosts):
                host.setVisible(column < columns)
                self._layout.setColumnStretch(
                    column, 1 if column < columns else 0)
            for index, widget in enumerate(self._items):
                column = index % columns
                self._columnLayouts[column].addWidget(
                    widget, 0, Qt.AlignmentFlag.AlignTop)
            self.updateGeometry()
            return

        for widget in self._items:
            self._layout.removeWidget(widget)
        for index, widget in enumerate(self._items):
            self._layout.addWidget(widget, index // columns, index % columns)
        for column in range(self._wideColumns):
            self._layout.setColumnStretch(column, 1 if column < columns else 0)


class _ResponsiveTabLabelController(QObject):
    """Fit a complete tab set by preferring concise labels before arrows."""

    _HORIZONTAL_CHROME = 10  # 4px local padding per side + borders

    def __init__(self, tabs, compact_labels):
        super().__init__(tabs)
        self._tabs = tabs
        self._standard = [tabs.tabText(i) for i in range(tabs.count())]
        self._compact = list(compact_labels)
        if len(self._standard) != len(self._compact):
            raise ValueError('compact tab label count must match tab count')
        self._pending = False
        bar = tabs.tabBar()
        bar.setExpanding(False)
        bar.setUsesScrollButtons(False)
        tabs.setStyleSheet(
            'QTabBar::tab { padding: 6px 4px; } '
            'QTabBar::tab:selected { font-weight: bold; }'
        )
        tabs.installEventFilter(self)
        bar.installEventFilter(self)
        self._apply()

    def eventFilter(self, watched, event):
        if event.type() in (
            QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.LayoutRequest,
            QEvent.Type.FontChange, QEvent.Type.StyleChange,
        ):
            self._schedule()
        return super().eventFilter(watched, event)

    def _schedule(self):
        if self._pending:
            return
        self._pending = True
        QTimer.singleShot(0, self._apply)

    def _required_width(self, labels):
        metrics = self._tabs.tabBar().fontMetrics()
        return sum(
            metrics.horizontalAdvance(label) + self._HORIZONTAL_CHROME
            for label in labels
        )

    def _set_labels(self, labels):
        for index, label in enumerate(labels):
            if self._tabs.tabText(index) != label:
                self._tabs.setTabText(index, label)

    def _apply(self):
        self._pending = False
        # The relayout is deferred through a zero-timer, so the QTabWidget can be
        # destroyed between the schedule and the callback — closing a dialog that
        # owns tabs does exactly that. Touching the dead wrapper raised out of
        # QApplication.processEvents(), i.e. from whatever code happened to be
        # pumping events at the time, which is nowhere near the cause.
        if not shiboken6.isValid(self._tabs):
            return
        if self._tabs.count() != len(self._standard):
            return
        if not self._tabs.isVisible():
            self._set_labels(self._standard)
            self._tabs.tabBar().setUsesScrollButtons(False)
            return
        # A non-expanding QTabBar shrinks itself to its contents, so its own
        # width is not the available tab-row width and creates a one-pixel
        # feedback loop that keeps arrows enabled.  The QTabWidget owns the
        # actual row budget.
        available = max(1, self._tabs.width() - 2)
        if self._required_width(self._standard) <= available:
            labels = self._standard
        else:
            labels = self._compact
        self._set_labels(labels)
        self._tabs.tabBar().setUsesScrollButtons(
            self._required_width(labels) > available
        )


def configure_responsive_tabs(tabs: QTabWidget, compact_labels):
    """Keep all tabs reachable with full labels normally and concise labels compact.

    Existing rich tooltips are preserved. Tabs without a tooltip receive their
    complete caption as the tooltip before any compact caption is applied.
    """
    for index in range(tabs.count()):
        if not tabs.tabToolTip(index):
            tabs.setTabToolTip(index, tabs.tabText(index))
    controller = _ResponsiveTabLabelController(tabs, compact_labels)
    tabs._responsiveLabelController = controller
    return controller


def makeStackSizeToCurrentPage(stack: QStackedWidget):
    """Make `stack` size to its current page instead of the tallest page."""
    stackPolicy = stack.sizePolicy()
    stackPolicy.setVerticalPolicy(QSizePolicy.Policy.Maximum)
    stack.setSizePolicy(stackPolicy)

    def _apply(index):
        for i in range(stack.count()):
            page = stack.widget(i)
            policy = page.sizePolicy()
            policy.setHorizontalPolicy(
                QSizePolicy.Policy.Preferred if i == index else QSizePolicy.Policy.Ignored)
            policy.setVerticalPolicy(
                QSizePolicy.Policy.Preferred if i == index else QSizePolicy.Policy.Ignored)
            page.setSizePolicy(policy)
        current = stack.widget(index)
        if current is not None:
            current.adjustSize()
        stack.updateGeometry()

    stack.currentChanged.connect(_apply)
    _apply(stack.currentIndex())


# ---------------------------------------------------------------------- #
# the size and the place of a window that a page opens
# ---------------------------------------------------------------------- #
SCREEN_SHARE = 0.9                  # the most that a window takes of the free screen when it opens
WINDOW_EDGE = 12
WINDOW_WIDTH = 480
NARROWER = 0.75                     # a window gives up this much of its width to stand beside the page


def free_screen(widget):
    """The free part of the screen that shows ``widget``."""
    screen = screenOf(widget) or QApplication.primaryScreen()
    return screen.availableGeometry()


def _frame(window):
    """Width of the borders and height of the title row. A window that was never shown gets the usual ones."""
    if window.isVisible():
        whole, inner = window.frameGeometry(), window.geometry()
        return whole.width()-inner.width(), whole.height()-inner.height(), inner.left()-whole.left(), inner.top()-whole.top()
    return 16, 40, 8, 32


def hidden_height(window):
    """How much higher the window has to be so that none of its pages scrolls."""
    QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)      # rows that were added or changed just now
    window.grab(QRect(0, 0, 1, 1))          # Qt lays out a window that is not on the screen yet only for a picture
    return max((area.verticalScrollBar().maximum()-area.verticalScrollBar().minimum()
                for area in window.findChildren(QScrollArea) if area.isVisibleTo(window)), default=0)


def _to_content(window, width, height, most):
    """Give the window this width and the height of its content, at least ``height`` and at most ``most``."""
    window.resize(width, min(height, most))
    for _ in range(5):                      # two pages one above the other share the new height
        more = hidden_height(window)
        if more <= 0 or window.height() >= most:
            break
        window.resize(width, min(window.height()+more, most))


def _on_screen(widget, part=None):
    """The part of ``widget`` that the user sees, on the screen."""
    seen = widget.visibleRegion().boundingRect()
    if part is not None:
        seen = seen.intersected(part)
    return QRect(widget.mapToGlobal(seen.topLeft()), seen.size()) if not seen.isEmpty() else QRect()


def _opener(page):
    """Where on the screen the user pressed to open a window: a button or the chosen row of a list, or nothing."""
    if isinstance(page, QAbstractButton):
        return _on_screen(page)
    for widget in (QApplication.focusWidget(), QApplication.widgetAt(QCursor.pos())):
        if widget is None or not page.isAncestorOf(widget):
            continue
        if isinstance(widget, QAbstractButton):
            return _on_screen(widget)
        view = widget if isinstance(widget, QAbstractItemView) else widget.parentWidget()
        if isinstance(view, QAbstractItemView) and view.currentIndex().isValid():
            return _on_screen(view.viewport(), view.visualRect(view.currentIndex()))
    return QRect()


def _column(page):
    """The settings column that holds ``page``, on the screen."""
    node = page
    while node is not None and node.objectName() != 'shell.sheet':
        node = node.parentWidget()
    return _on_screen(node or page)


def _room_beside(room, widths, avoid):
    """(left edge, width) for a window beside one of ``avoid``, the first that leaves enough room, or None.
    ``widths`` go from the wish to the narrowest."""
    for wanted in widths:
        for rect in avoid:
            sides = ((rect.right()+1+WINDOW_EDGE, room.right()+1), (room.left(), rect.left()-WINDOW_EDGE))
            for left, right in sides if not rect.isEmpty() else ():
                if right-left >= wanted:
                    width = min(widths[0], right-left)
                    return (left if left > room.left() else right-width), width
    return None


def place_window(window, page=None, kept=None):
    """The size and the place of a window that ``page``, or a button of it, opens. Call it before the window is shown.

    The window gets the size of its content, up to SCREEN_SHARE of the free screen. It stands beside the settings column,
    or beside the button that opened it when the screen is too narrow for both. ``kept`` is a place that the user chose:
    it stays, but the window is moved onto the screen and grows when it is too low for its content."""
    seen = isinstance(page, QWidget) and page.isVisible()
    screen = free_screen(page if seen else window)
    wide, high, left, top = _frame(window)
    most = QSize(int(screen.width()*SCREEN_SHARE)-wide, int(screen.height()*SCREEN_SHARE)-high)
    room = screen.adjusted(WINDOW_EDGE, WINDOW_EDGE, -WINDOW_EDGE, -WINDOW_EDGE)
    if kept is not None:
        height = min(kept.height(), screen.height()-high)
        _to_content(window, min(kept.width(), screen.width()-wide), height, max(most.height(), height))
        at = QPoint(kept.x()-left, kept.y()-top)
        room = screen
    else:
        hint = window.sizeHint().expandedTo(window.minimumSizeHint())
        if hasattr(window, 'preferredSize'):
            hint = hint.expandedTo(window.preferredSize())
        if window.testAttribute(Qt.WidgetAttribute.WA_Resized):     # the size that the window gave itself
            hint = hint.expandedTo(window.size())
        wish = min(max(WINDOW_WIDTH, hint.width()), most.width())
        smallest = min(wish, max(window.minimumSizeHint().width(), window.minimumWidth()))
        widths = [w+wide for w in (wish, max(int(wish*NARROWER), smallest), smallest)]
        column, button = (_column(page), _opener(page)) if seen else (QRect(), QRect())
        inside = seen and page.window().inherits('QDialog')         # a window over a window stands in its middle
        beside = None if inside else _room_beside(room, widths, (column, button))
        width = beside[1]-wide if beside else wish
        _to_content(window, width, hint.height(), most.height())
        width = window.width()
        if beside:
            at = QPoint(beside[0], column.top())
        else:
            middle = (page.window().frameGeometry() if seen else screen).center()
            at = QPoint(middle.x()-(width+wide)//2, middle.y()-(window.height()+high)//2)
    at.setX(max(room.left(), min(at.x(), room.right()+1-window.width()-wide)))
    at.setY(max(room.top(), min(at.y(), room.bottom()+1-window.height()-high)))
    window.setGeometry(QRect(at+QPoint(left, top), window.size()))
    window._skipGeometryRestoreOnce = True          # a ResizableDialog keeps this size
    window._placedGeometry = window.geometry()
    QTimer.singleShot(0, window, lambda: _settled(window))


def open_beside(window, page):
    """Open a dialog of ``page`` at its place."""
    place_window(window, page)
    window.open()


def _settled(window):
    """The window is on the screen now, with its real title row, and lines that wrap have their height."""
    window._placedGeometry.moveTopLeft(window.geometry().topLeft())
    grow_window(window)


def grow_window(window):
    """Give a window more height when its content became longer. The size that the user gave it stays."""
    placed = getattr(window, '_placedGeometry', None)
    if placed is None or not window.isVisible() or window.size() != placed.size() or window.isMaximized() or window.isFullScreen():
        return
    screen, high = free_screen(window), _frame(window)[1]
    moved = window.geometry().topLeft()-placed.topLeft()            # by the user
    _to_content(window, window.width(), window.height(), max(window.height(), int(screen.height()*SCREEN_SHARE)-high))
    over = window.frameGeometry().bottom()-screen.bottom()
    if over > 0:
        up = min(over, max(0, window.y()-screen.top()))
        window.move(window.x(), window.y()-up)
        moved.setY(moved.y()+up if moved.y() else 0)
    window._placedGeometry = window.geometry().translated(-moved)


def chosen_by_user(window):
    """The user moved the window or changed its size after ``place_window``."""
    return getattr(window, '_placedGeometry', None) != window.geometry()


def rows_height(table, least=3, most=10):
    """Give a table the height of its rows: room for at least ``least`` of them, and it scrolls after ``most``."""
    rows = [table.rowHeight(row) for row in range(table.rowCount()) if not table.isRowHidden(row)]
    usual = table.verticalHeader().defaultSectionSize()
    height = sum(rows[:most])+usual*max(0, least-len(rows))+2*table.frameWidth()
    if not table.horizontalHeader().isHidden():
        height += table.horizontalHeader().sizeHint().height()
    table.setMinimumHeight(height+2)
