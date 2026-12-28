"""Windows of their own for groups of SU2 settings (see WINDOWS in native_pages).

A window shows the same rows as the page, for the same document: a typed value is one draft in both places, and Apply is
one undo step. Closing a window keeps the drafts.
"""
from itertools import combinations

from PySide6.QtCore import QEvent,QSize,QTimer,Qt
from PySide6.QtWidgets import (QDialog,QGroupBox,QHBoxLayout,QPushButton,QSizePolicy,QVBoxLayout,QWidget)
from shiboken6 import isValid
from su2flow_ui.view.widgets.dialog_helper import closeDialog,findOpenEditor,showModelessEditor
from su2flow_ui.view.widgets.layout_sizing import FormColumns,VScrollArea

from .box_captions import BoxCaption
from .desktop_native import NativePanel
from .native_pages import WINDOWS,window_of
from su2flow_ui.view.widgets.screen_of import screenOf

COLUMN=310          # the narrowest column in which every row stays readable, as in the settings sheet at 330 px
WISH=380            # the width of a column in a window that opens for the first time
MOST=3
GAP=10


def split(heights,columns,gap=GAP):
    """How many groups go into each column, in reading order, so that the longest column is as short as possible."""
    count=len(heights)
    columns=max(1,min(columns,count))
    def tall(cuts):
        edges=(0,*cuts,count)
        return max(sum(heights[a:b])+gap*(b-a-1) for a,b in zip(edges,edges[1:]))
    cuts=min(combinations(range(1,count),columns-1),key=tall)
    edges=(0,*cuts,count)
    return [b-a for a,b in zip(edges,edges[1:])],tall(cuts)


class Columns(QWidget):
    """Group boxes side by side, one below the other in a narrow window."""
    def __init__(self):
        super().__init__()
        self.boxes,self.sizes=[],[]
        self.row=QHBoxLayout(self)
        self.row.setContentsMargins(0,0,0,0)
        self.row.setSpacing(GAP)
        self.row.setProperty('su2_columns',True)
        self.columns=[]
        for _ in range(MOST):
            column=QVBoxLayout()
            column.setSpacing(GAP)
            self.row.addLayout(column)
            self.columns.append(column)

    def add(self,box):
        box.setParent(self)
        policy=box.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)     # the columns stay equally wide
        box.setSizePolicy(policy)
        self.boxes.append(box)

    def heights(self,width):
        for box in self.boxes:
            box.ensurePolished()
        return [box.heightForWidth(width) if box.hasHeightForWidth() else box.sizeHint().height() for box in self.boxes]

    def height_at(self,columns):
        return split(self.heights(WISH),columns)[1] if self.boxes else 0

    def arrange(self,width):
        if not self.boxes:
            return
        count=max(1,min(MOST,len(self.boxes),(width+GAP)//(COLUMN+GAP)))
        if count==len(self.sizes):
            return
        sizes,_=split(self.heights((width-GAP*(count-1))//count),count)
        self.sizes=sizes
        for column in self.columns:
            for box in self.boxes:
                column.removeWidget(box)        # takeAt leaves the box its old item, and Qt never measures it again
            while column.count():
                column.removeItem(column.itemAt(0))
        rest=iter(self.boxes)
        for at,column in enumerate(self.columns):
            for _ in range(sizes[at] if at<count else 0):
                column.addWidget(next(rest))
            if at<count:
                column.addStretch(1)
            self.row.setStretch(at,1 if at<count else 0)
        self.row.setSpacing(GAP if count>1 else 0)
        self.updateGeometry()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.arrange(event.size().width())
        if event.size().width()!=event.oldSize().width():
            QTimer.singleShot(0,self,self.settle)

    def column_width(self):
        count=max(1,len(self.sizes))
        return (self.width()-GAP*(count-1))//count

    def settle(self):
        """Names of boxes keep the height of their last width. Measure them at the new width, so that no box covers one."""
        for name in self.findChildren(BoxCaption):
            if name.width()>0:
                name.setMinimumHeight(0)
                name.setMinimumHeight(max(0,name.heightForWidth(name.width())))

    def minimumSizeHint(self):
        return QSize(COLUMN,super().minimumSizeHint().height())


class WindowPanel(NativePanel):
    """The rows of one window. The message and the buttons stand below the rows, so nothing moves while the user types."""
    NOTHING='None of these settings act in the current case.'

    def __init__(self,page,document,name):
        self.name=name
        super().__init__(page,document,WINDOWS[name][0])
        self.setObjectName('su2_native_window_'+name)
        self.area=VScrollArea(self,contentMaxWidth=16777215)
        self.column.removeItem(self.actions)
        self.column.insertWidget(1,self.area,1)
        self.close_box=QPushButton('Close')
        self.close_box.setObjectName('su2_window_close')
        self.close_box.setToolTip('Values that wait for Apply are kept and stay visible on the page.')
        self.footer.bar.addWidget(self.close_box)

    def footing(self,page):
        super().footing(None)               # a line of its own, not the one of the page

    def groups(self):
        return WINDOWS[self.name][2]

    def change_scope(self,*_):
        self.reload()

    def swap(self,old,body):
        old=self.area.takeWidget()          # setWidget would delete it at once, also while a box still handles Enter
        if old is not None:
            old.hide()
            old.deleteLater()
        self.area.setWidget(body)

    def fill(self,body,sections,scope):
        layout=QVBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        columns=Columns()
        for title,rows in sections:
            box=QGroupBox(title)
            self.rows(box,rows,scope)
            columns.add(box)
        layout.addWidget(columns)
        layout.addStretch(1)
        self.cells=columns
        columns.arrange(self.area.viewport().width())
        FormColumns.of(columns,self.names(scope),columns.column_width)
        columns.installEventFilter(self)

    def eventFilter(self,watched,event):
        if event.type()==QEvent.LayoutRequest and isinstance(window:=self.window(),SettingsWindow):
            QTimer.singleShot(0,window,window.grow)
        return super().eventFilter(watched,event)

    def row(self,key):
        return self.container.findChild(QWidget,'su2_'+key) if self.container is not None else None


class SettingsWindow(QDialog):
    def __init__(self,page,document,name,scope='master'):
        super().__init__(page)
        self.setObjectName('su2_native_dialog_'+name)
        self.setWindowTitle(WINDOWS[name][1])
        self.setWindowFlag(Qt.WindowMaximizeButtonHint,True)
        self.name=name
        self.needed=self.wide=0
        layout=QVBoxLayout(self)
        self.panel=WindowPanel(page,document,name)
        layout.addWidget(self.panel)
        self.panel.close_box.clicked.connect(self.reject)
        self.panel.build()
        self.choose_scope(scope)

    def choose_scope(self,scope):
        combo=self.panel.scope
        index=combo.findData(scope)
        if index>=0 and index!=combo.currentIndex():
            combo.setCurrentIndex(index)
            self.panel.build()

    def sizeHint(self):
        """Two columns, or three when two are taller than the screen."""
        cells=self.panel.cells
        room=screenOf(self).availableGeometry().height()-80
        extra=self.minimumSizeHint().height()-self.panel.area.minimumSizeHint().height()+4
        wide=max(1,min(2,len(cells.boxes)))
        if len(cells.boxes)>wide and cells.height_at(wide)+extra>room:
            wide+=1
        return QSize(wide*(WISH+GAP)+50,min(room,cells.height_at(wide)+extra))

    def grow(self):
        """Make room for an added row or a message, up to the lower edge of the screen. Beyond that the rows scroll.

        A window that the user makes narrower keeps the height that the user gives it."""
        area=self.panel.area
        body=area.widget()
        if body is None or not self.isVisible():
            return
        width=area.viewport().width()
        needed=max(body.minimumSizeHint().height(),body.heightForWidth(width) if body.hasHeightForWidth() else 0)
        more=needed-area.viewport().height()
        if needed>self.needed and self.needed and self.width()==self.wide and more>0 and not self.isMaximized() and not self.isFullScreen():
            room=screenOf(self).availableGeometry().bottom()-self.frameGeometry().bottom()
            before=self.height()
            self.resize(self.width(),before+max(0,min(more,room)))
            placed=getattr(self,'_placedGeometry',None)
            if placed is not None:              # not a choice of the user
                placed.setHeight(placed.height()+self.height()-before)
        self.needed,self.wide=needed,self.width()

    def showEvent(self,event):
        super().showEvent(event)
        QTimer.singleShot(0,self,self.grow)

    def keyPressEvent(self,event):
        """Enter applies the box it is typed in. It never presses a button of the window."""
        if event.key() in (Qt.Key_Return,Qt.Key_Enter):
            event.accept()
            return
        super().keyPressEvent(event)

    def done(self,result):
        pending=self.panel.document.pending
        super().done(result)
        if pending:
            from .field_errors import counted
            from .save_notice import tell
            tell(counted(pending))


def opener(panel,name):
    """The button of the page that opens this window."""
    from .desktop_native import WINDOW_BUTTONS
    found=next((button for _,button,window in WINDOW_BUTTONS.get(panel.ident,()) if window==name),None)
    return found and panel.findChild(QPushButton,'su2_native_'+found)


def show(panel,name,key=None):
    """Open the window of a page panel, or bring it to the front, for the configuration chosen on the page.

    Returns the window. None when no row, or not the wanted one, acts in this configuration."""
    page,scope=panel.page,panel.scope.currentData() or 'master'
    probe=[row for _,rows in panel.sections(scope,WINDOWS[name][2]) for row,_ in rows]
    if not probe or key is not None and key not in probe:
        return None
    window=findOpenEditor(page,name)
    if window is None:
        window=showModelessEditor(page,SettingsWindow(page,panel.document,name,scope),'su2.'+name,name,opener(panel,name))
    else:
        window.choose_scope(scope)
        if window.isMinimized():
            window.showNormal()
        window.raise_()
        window.activateWindow()
    if key is not None:
        from .keep_place import show as scroll
        target=window.panel.row(key)
        target.setFocus()
        scroll(window.panel.area,target)
    return window


def find(page,scope,key):
    """(panel, editor) of a key that has a row in a window of this page. Opens the window. None for other keys."""
    panel=getattr(page,'su2_native',None)
    if panel is None or not isValid(panel) or window_of(panel.ident,key) is None:
        return None
    index=panel.scope.findData(scope)
    if index<0:
        return None
    if index!=panel.scope.currentIndex():
        panel.scope.setCurrentIndex(index)
        panel.change_scope()
    window=show(panel,window_of(panel.ident,key),key)
    return (window.panel,window.panel.row(key)) if window is not None else None


def close_all(page):
    """Close the windows of a page whose document is replaced."""
    for window in page.findChildren(SettingsWindow):
        closeDialog(window)
