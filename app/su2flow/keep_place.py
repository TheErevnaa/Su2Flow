"""Keep a long settings page where the user left it."""
from PySide6.QtCore import QEvent,QObject,QPoint,Qt,QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication,QLabel,QPushButton,QScrollArea,QWidget


def area_of(widget):
    """The scroll area around ``widget``, or None."""
    node=widget.parentWidget()
    while node is not None and not isinstance(node,QScrollArea):
        node=node.parentWidget()
    return node


def settle():
    """Give new rows their size now. Nested groups each ask their parent once more."""
    for _ in range(8):
        QApplication.sendPostedEvents(None,QEvent.Type.LayoutRequest)


def show(area,target):
    """Scroll to a row, also when its group has only just been opened."""
    def go():
        settle()
        area.ensureWidgetVisible(target,8,40)
    QTimer.singleShot(0,target,go)


def _top(widget):
    return widget.mapToGlobal(QPoint(0,0)).y()


def _rows(group):
    """The rows of a settings group that are on the page now."""
    return [w for w in group.container.findChildren(QWidget) if w.objectName().startswith('su2_')
            and not w.objectName().startswith('su2_group_') and w.isVisible()] if group.container is not None else []


class Keeper(QObject):
    """Keeps the row under the pointer, or else with the focus, at its height on the screen while the page changes."""
    def __init__(self,area):
        super().__init__(area)
        self.area,self.place,self.value,self.said=area,None,0,[]
        self.room=self.margin=0         # blank points below a page that is too short to scroll, and its own margin
        self.timer=QTimer(self,singleShot=True,interval=0)
        self.timer.timeout.connect(self.back)

    def hold(self,line=None):
        """Call before the change. Several changes in one go count as one."""
        if not self.area.isVisible():
            self.blank(0)
            return
        if not self.timer.isActive():
            self.place,self.value,self.said=self.find(),self.area.verticalScrollBar().value(),[]
            self.area.setUpdatesEnabled(False)      # no picture of the page between the change and the scrolling
        if line is not None:
            self.said.append(line)
        self.timer.start()

    def find(self):
        """(widget, its height, group, name of the nearest row, its height), or None when nobody is on the page."""
        content,view=self.area.widget(),self.area.viewport()
        if content is None:
            return None
        found=[(QApplication.widgetAt(QCursor.pos()),QCursor.pos().y()),(self.area.window().focusWidget(),None)]
        if self.area.verticalScrollBar().value():
            middle=view.rect().center()
            found.append((content.childAt(content.mapFrom(view,middle)),view.mapToGlobal(middle).y()))
        other=None
        for widget,y in found:
            if widget is None or widget is content or not content.isAncestorOf(widget):
                continue
            y=_top(widget) if y is None else y
            group=widget
            while group is not content and not hasattr(group,'container'):
                group=group.parentWidget()
            if group is content:
                other=other or (widget,_top(widget),None,'',0)      # not in a settings group: only when no row is there
                continue
            rows=_rows(group)
            if rows and y>=_top(group.container):
                row=min(rows,key=lambda w:abs(_top(w)+w.height()/2-y))
                return widget,_top(widget),group,row.objectName(),_top(row)
        return other

    def moved(self):
        """How far the row is from its old height. None when it is gone."""
        from shiboken6 import isValid
        widget,y,group,name,row=self.place
        if isValid(widget) and widget.isVisible():
            return _top(widget)-y
        if group is not None and isValid(group):
            return next((_top(w)-row for w in _rows(group) if w.objectName()==name),None)
        return None

    def blank(self,points):
        layout=self.area.widget().layout() if self.area.widget() is not None else None
        if layout is None or points==self.room:
            return
        left,top,right,bottom=layout.getContentsMargins()
        if not self.room:
            self.margin=bottom
        self.room=points
        layout.setContentsMargins(left,top,right,self.margin+points)

    def back(self):
        try:
            bar=self.area.verticalScrollBar()
            self.blank(0)
            settle()
            for _ in range(3):          # a scroll bar that appears can wrap a line
                delta=self.moved() if self.place else None
                wanted=self.value if delta is None else bar.value()+delta
                if delta is not None and wanted>bar.maximum():
                    page=self.area.widget()
                    needs=page.heightForWidth(page.width()) if page.hasHeightForWidth() else page.minimumSizeHint().height()
                    self.blank(max(0,wanted+self.area.viewport().height()-needs+self.room))
                    settle()
                bar.setValue(wanted)
                if not delta:
                    break
        finally:
            self.area.setUpdatesEnabled(True)
        self.tell()

    def tell(self):
        """A new message that ended up out of sight goes to the status bar too."""
        from shiboken6 import isValid
        lines=[line for line in self.said if isValid(line) and line.isVisible() and line.text()]
        # a strip of a few points is no text that anybody can read
        if self.place and lines and all(line.visibleRegion().boundingRect().height()<line.fontMetrics().height() for line in lines):
            from .save_notice import tell
            tell(lines[0].text())


def hold(widget,line=None):
    """Keep the rows of the page around ``widget`` in place during the change that follows."""
    area=area_of(widget)
    if area is not None:
        keeper=area.findChild(Keeper,options=Qt.FindDirectChildrenOnly) or Keeper(area)
        keeper.hold(line)


class HeldButton(QPushButton):
    """A button that comes and goes without moving the row the user is at."""
    def setVisible(self,on):
        if on==self.isHidden():
            hold(self)
        super().setVisible(on)


class HeldLine(QLabel):
    """A message line that comes, goes and grows without moving the row the user is at."""
    def __init__(self):
        super().__init__(wordWrap=True)

    def setVisible(self,on):
        if on==self.isHidden():
            hold(self,self if on else None)
        super().setVisible(on)

    def setText(self,text):
        if text!=self.text() and not self.isHidden():
            hold(self,self)
        super().setText(text)


def _path(group):
    """The name of the row and the position in it of the widget with the keyboard focus, or None."""
    focus=QApplication.focusWidget()
    if focus is None or not group.isAncestorOf(focus):
        return None
    node=focus
    while node is not group:
        name=node.objectName()
        if name.startswith('su2_') and not name.startswith('su2_group_'):
            if node is focus:
                return name,None
            inside=[w for w in node.findChildren(QWidget) if w.focusPolicy()!=Qt.NoFocus]
            return (name,inside.index(focus)) if focus in inside else (name,None)
        node=node.parentWidget()
    return None


def _focus(group,name,position):
    target=group.findChild(QWidget,name)
    if target is not None and position is not None:
        inside=[w for w in target.findChildren(QWidget) if w.focusPolicy()!=Qt.NoFocus]
        target=inside[position] if position<len(inside) else target
    if target is not None and target.isVisible() and target.isEnabled():
        target.setFocus(Qt.OtherFocusReason)


class Places:
    """Holds the visible pages around ``widgets``, and the row with the focus, before they are built again."""
    def __init__(self,widgets):
        self.widgets=[w for w in widgets if w.isVisible()]
        found=[(g,*path) for g in widgets if g.isVisible() for path in [_path(g)] if path]
        # A page holds the settings group, which is in the list too. The innermost one knows the row.
        self.focus=next((row for row in found if not any(row[0].isAncestorOf(other[0]) and row[0] is not other[0]
                                                    for other in found)),None)
        for widget in self.widgets:
            hold(widget)

    def restore(self):
        if self.focus:
            group,name,position=self.focus
            before=QApplication.focusWidget()
            def back():
                now=QApplication.focusWidget()
                settle()
                if now is None or now is before or not now.isVisible() or group.isAncestorOf(now):
                    _focus(group,name,position)     # nobody has moved on to another box or window
            QTimer.singleShot(0,group,back)
        for widget in self.widgets:
            hold(widget)                    # again, so that the new rows are on the page before the scrolling
