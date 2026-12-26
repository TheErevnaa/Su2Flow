"""The Tab key goes through a page as it is read: from top to bottom, and in a row of value boxes from left to right.

Qt goes by the time at which a widget was made. A page whose rows were built again so sent the Tab key to its lower
headings first, to "Add" before the next value, and past "More settings". Here the next field is looked up when the key
is pressed, from the layouts on screen. Nothing has to be put in order when a page is built, and Qt's own order stays."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout, QDialog, QFormLayout, QGridLayout, QLayout, QStackedLayout, QTableView, QWidget

from su2flow_ui.view.widgets.tab_order import kept, ring


def _lines(parts, box):
    """``parts`` line by line. ``box`` gives the rectangle of one. A part starts a line when it lies below the middle of the last."""
    found, middle = [], None
    for part in sorted(parts, key=lambda p: box(p).top()):
        area = box(part)
        if middle is None or area.top() > middle:
            found.append([])
            middle = area.center().y()
        found[-1].append(part)
    return [part for line in found for part in sorted(line, key=lambda p: box(p).left())]


def _place(layout, index):
    if isinstance(layout, QGridLayout):
        return tuple(layout.getItemPosition(index)[:2])
    if isinstance(layout, QFormLayout):
        row, role = layout.getItemPosition(index)
        return row, role.value
    return (index,)


def _laid(layout, widgets):
    """The ``widgets`` that are in ``layout`` or in a layout inside it. They are taken out of the list.

    Only the numbers of the layout items are asked for: while a page is built again PySide can hold items that are gone."""
    if not isinstance(layout, (QBoxLayout, QGridLayout, QFormLayout, QStackedLayout)):      # a layout of the program itself
        inside = [w for w in widgets if layout.indexOf(w) >= 0]
        widgets[:] = [w for w in widgets if w not in inside]
        return _lines(inside, QWidget.geometry)
    placed, rest = [], []
    for widget in widgets:
        index = layout.indexOf(widget)
        if index < 0:
            rest.append(widget)
        else:
            placed.append((_place(layout, index), widget))
    widgets[:] = rest
    placed += [(_place(layout, layout.indexOf(x)), x) for x in layout.children() if isinstance(x, QLayout)]
    found = []
    for _, part in sorted(placed, key=lambda x: x[0]):
        found += _laid(part, widgets) if isinstance(part, QLayout) else [part]
    return found


def parts(widget):
    """The shown widgets directly inside ``widget`` in the order in which they are read."""
    inside = [w for w in widget.children() if isinstance(w, QWidget) and not w.isWindow() and not w.isHidden()]
    if len(inside) < 2:
        return inside
    layout = widget.layout()
    found = _laid(layout, inside) if layout is not None else []
    return found + _lines(inside, QWidget.geometry)       # without a layout: tabs, splitters, item views


def takes(widget):
    """The Tab key stops here."""
    if not widget.focusPolicy() & Qt.FocusPolicy.TabFocus or not widget.isEnabled():
        return False
    proxy = widget.focusProxy()
    return proxy is None or not kept(proxy)


def end_of(widget, forward=True):
    """The first field in ``widget``, or the last one."""
    if widget.isHidden() or not widget.isEnabled():
        return None
    if forward and takes(widget):
        return widget
    inside = parts(widget)
    for part in inside if forward else reversed(inside):
        found = end_of(part, forward)
        if found is not None:
            return found
    return widget if not forward and takes(widget) else None


def beside(root, at, forward=True):
    """The field after ``at`` inside ``root``, or before it. None at the end."""
    if forward:
        for part in parts(at):
            found = end_of(part)
            if found is not None:
                return found
    while at is not root:
        above = at.parentWidget()
        row = parts(above)
        place = row.index(at) if at in row else len(row)
        for part in row[place+1:] if forward else reversed(row[:place]):
            found = end_of(part, forward)
            if found is not None:
                return found
        if not forward and above is not root and takes(above):
            return above
        at = above
    return None


def around(window, page, at, forward=True):
    """The field after ``at`` in the order of Qt, with ``page`` as one stop at the place where it was made."""
    order = ring(window)
    own = set(page.findChildren(QWidget))
    order = [w for w in order if w not in own]
    place = order.index(at) if at in order else 0
    turn = order[place+1:]+order[:place] if forward else order[:place][::-1]+order[:place:-1]
    for one in turn:
        if one is page:
            found = end_of(page, forward) if page.isVisibleTo(window) else None
        else:
            found = one if one is not window and takes(one) and one.isVisibleTo(window) else None
        if found is not None:
            return found
    return None


def following(window, page, forward=True):
    """The field that the Tab key takes next in ``window``."""
    at = window.focusWidget()
    if at is None:
        return around(window, page, window, forward)
    kept(at)
    if at is not page and page.isAncestorOf(at):
        found = beside(page, at, forward)
        if found is not None:
            return found
        at = page
    return around(window, page, at, forward)


def _go(found, forward):
    if isinstance(found, QTableView) and found.editTriggers() == QTableView.EditTrigger.NoEditTriggers:
        found.setTabKeyNavigation(False)        # nothing to fill in, and its cells would keep the key for ever
    found.setFocus(Qt.FocusReason.TabFocusReason if forward else Qt.FocusReason.BacktabFocusReason)
    return True


def install(cls):
    """``cls`` is the main window, whose ``_ui.formView`` holds the pages. The dialogs of the program follow the same rule."""
    def focusNextPrevChild(self, forward):
        page = self._ui.formView
        found = following(self, page, forward) if page.window() is self else None
        return super(cls, self).focusNextPrevChild(forward) if found is None else _go(found, forward)
    cls.focusNextPrevChild = focusNextPrevChild
    if hasattr(QDialog.focusNextPrevChild, 'qt'):
        return
    qt = QDialog.focusNextPrevChild

    def in_dialog(self, forward):
        # a dialog that became a part of another window leaves the key to that window
        if type(self).__module__.startswith('PySide6') or not self.isWindow():
            return qt(self, forward)
        at = self.focusWidget()
        if at is not None and not at.isVisible():
            return qt(self, forward)        # not the key: a wizard hides its page for a moment while its buttons change
        found = beside(self, kept(at), forward) if at is not None and at is not self else None
        found = found or end_of(self, forward)
        return qt(self, forward) if found is None else _go(found, forward)
    in_dialog.qt = qt
    QDialog.focusNextPrevChild = in_dialog      # in one place, because most dialogs are loaded when they are opened
