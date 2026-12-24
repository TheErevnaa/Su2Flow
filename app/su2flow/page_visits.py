"""Whether a settings page was loaded and edited since it was opened.

A page reads its values when it is first shown. With the settings sheet minimised, or hidden by
the Focus layout, a page can be current without having been shown. Its boxes are then empty and
must not be saved. An edited page that is hidden and shown again must not be read afresh, because
that would discard the edits.
"""
from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QComboBox, QGroupBox, QLineEdit,
                               QPlainTextEdit, QTableWidget, QTextEdit, QTreeWidget, QWidget)
from shiboken6 import isValid

RESULTS = 'su2flow_ui.view.results'


def _own(widget, page):
    """False for the SU2 groups. Their edits are kept by the SU2 document, not by the page."""
    while widget is not None and widget is not page:
        if widget.objectName().startswith(('su2_native', 'su2_parameters')) or (
                hasattr(widget, 'document') and not isinstance(widget, (QPlainTextEdit, QTextEdit))):
            return False
        widget = widget.parentWidget()
    return True


def _tree(item):
    texts = tuple(item.text(c) for c in range(item.columnCount()))
    return texts, tuple(_tree(item.child(i)) for i in range(item.childCount()))


def values(page):
    """What the page's own controls hold now."""
    out = []
    for w in page.findChildren(QWidget):
        if isinstance(w, QLineEdit):
            value = w.text()
        elif isinstance(w, QComboBox):
            value = w.currentIndex(), w.currentText()
        elif isinstance(w, QAbstractSpinBox):
            value = w.text()
        elif isinstance(w, (QPlainTextEdit, QTextEdit)):
            value = w.toPlainText()
        elif isinstance(w, (QAbstractButton, QGroupBox)):
            if not w.isCheckable():
                continue
            value = w.isChecked()
        elif isinstance(w, QTableWidget):
            value = tuple(tuple(i.text() if (i := w.item(r, c)) else None for c in range(w.columnCount()))
                          for r in range(w.rowCount()))
        elif isinstance(w, QTreeWidget):
            value = _tree(w.invisibleRootItem())
        else:
            continue
        if _own(w, page):
            out.append((id(w), value))
    return out


class Visit(QObject):
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.begin()
        page.installEventFilter(self)

    def begin(self):
        self.shown = False
        self.loaded = None

    def settle(self):
        """Take the present values as the saved ones."""
        if isValid(self) and isValid(self.page) and self.shown:
            self.loaded = values(self.page)

    def edited(self):
        return self.shown and self.loaded is not None and values(self.page) != self.loaded

    def eventFilter(self, page, event):
        if event.type() == QEvent.Type.Show and not event.spontaneous():
            if self.edited():
                return True         # the page keeps its edits instead of reading the values again
            self.shown = True
            self.loaded = None
            QTimer.singleShot(0, self, self.settle)
        return False


def begin(page):
    """The page became the current one. Call before it is shown."""
    if page is None or type(page).__module__.startswith(RESULTS):
        return
    visit = getattr(page, 'su2_visit', None)
    if visit is None:
        visit = page.su2_visit = Visit(page)
    visit.begin()
    if page.isVisible():
        visit.shown = True
        QTimer.singleShot(0, visit, visit.settle)


def has_nothing_to_save(page):
    """True when the page never read its values, or is hidden without edits."""
    visit = getattr(page, 'su2_visit', None)
    return visit is not None and (not visit.shown or (not page.isVisible() and not visit.edited()))


def reveal(page):
    """Open the settings sheet again so that a refused value can be corrected."""
    host = page
    while host is not None and not hasattr(host, 'toggleMinimised'):
        host = host.parentWidget()
    if host is not None and host.mode() == 'min':
        host.toggleMinimised()


async def leave(page, quitting=False):
    """Save the page if it holds something to save. False when it must stay open."""
    if has_nothing_to_save(page):
        return True
    if not await page.save() or (quitting and not page.checkToQuit()):
        reveal(page)
        return False
    visit = getattr(page, 'su2_visit', None)
    if visit is not None and isValid(visit):
        visit.settle()
    return True
