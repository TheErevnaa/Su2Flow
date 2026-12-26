"""One line directly below the row of a box that is wrong. It is there only while something is wrong.

``say(box)`` is called by field_errors.state. The boxes of one row share one line, and each message names its box.
"""
from PySide6.QtCore import QTimer,Qt
from PySide6.QtWidgets import QBoxLayout,QFormLayout,QGridLayout,QLabel,QLayout,QLineEdit
from shiboken6 import isValid

ERROR,WARNING='#d9534f','#f0ad4e'


class BoxNote(QLabel):
    def __init__(self,parent):
        super().__init__(parent)
        self.setObjectName('su2_box_note')
        self.setWordWrap(True)
        self.setTextFormat(Qt.PlainText)
        self.said={}            # box -> (message, is an error)

    def tell(self,box,message,error):
        self.said={b:v for b,v in self.said.items() if isValid(b) and b is not box}
        if message:
            self.said[box]=(message,error)
        rows=sorted(self.said.items(),key=lambda x:x[0].objectName())
        self.setText('\n'.join(dict.fromkeys(m for _,(m,_) in rows)))
        self.setStyleSheet('color: '+(ERROR if any(e for _,(_,e) in rows) else WARNING)+';')


def _holder(layout,item):
    """The layout in ``layout`` that holds this widget or layout itself."""
    if layout is None:
        return None
    if layout.indexOf(item)>=0:
        return layout
    return next((found for part in layout.children() if isinstance(part,QLayout)
                 for found in [_holder(part,item)] if found is not None),None)


def _place(box):
    """(layout, item): the nearest layout that can take a line below ``item``, which holds the box."""
    item=box
    while True:
        parent=item.parentWidget()
        if parent is None or not isinstance(item,QLayout) and item.isWindow():
            return None
        layout=item.parent() if isinstance(item,QLayout) and isinstance(item.parent(),QLayout) else \
            None if isinstance(item,QLayout) else _holder(parent.layout(),item)
        if layout is None:
            if not isinstance(item,QLayout):
                return None                 # a cell of a table, a page of a tab: the window tells it
            item=parent
            continue
        if isinstance(layout,(QFormLayout,QGridLayout)) or \
                isinstance(layout,QBoxLayout) and layout.direction()==QBoxLayout.TopToBottom:
            return layout,item
        item=layout


def _note(layout,item,create):
    """The line below the row of ``item``."""
    parent=layout.parentWidget()
    if isinstance(layout,QFormLayout):
        row=(layout.getLayoutPosition(item) if isinstance(item,QLayout) else layout.getWidgetPosition(item))[0]
        cell=layout.itemAt(row+1,QFormLayout.FieldRole) if row+1<layout.rowCount() else None
        found=cell.widget() if cell is not None else None
        if not isinstance(found,BoxNote) and create:
            found=BoxNote(parent)
            layout.insertRow(row+1,'',found)
    elif isinstance(layout,QGridLayout):
        row,_,high,_=layout.getItemPosition(layout.indexOf(item))
        row+=high
        while True:                         # the captions of the boundary window stand below the boxes
            cells=[layout.itemAtPosition(row,c) for c in range(layout.columnCount())]
            found=next((c.widget() for c in cells if c is not None and isinstance(c.widget(),BoxNote)),None)
            if found is not None or not any(cells):
                break
            row+=1
        if found is None and create:
            found=BoxNote(parent)
            layout.addWidget(found,row,0,1,max(1,layout.columnCount()))
    else:
        at=layout.indexOf(item)+1
        cell=layout.itemAt(at) if at<layout.count() else None
        found=cell.widget() if cell is not None else None
        if not isinstance(found,BoxNote) and create:
            found=BoxNote(parent)
            layout.insertWidget(at,found)
    return found if isinstance(found,BoxNote) else None


def drop(layout):
    """Take the lines out of a layout whose boxes are placed anew."""
    for at in reversed(range(layout.count())):
        widget=layout.itemAt(at).widget()
        if isinstance(widget,BoxNote):
            layout.removeWidget(widget)
            widget.hide()
            widget.deleteLater()


def told(box):
    """The message of this box stands on a line below it. A cell of a table has no such line."""
    place=_place(box)
    note=place and _note(*place,False)
    return bool(note and box in note.said)


def _begun(box,text):
    from .field_errors import BEGUN
    return box.hasFocus() and text and BEGUN.fullmatch(text)


def say(box):
    """Make the line below the box agree with its marks."""
    if not isValid(box) or not isinstance(box,QLineEdit):
        return
    error=box.property('su2_error') or ''
    message=error or box.property('su2_warning') or ''
    if message and not box.property('su2_noted'):
        box.setProperty('su2_noted',True)
        box.editingFinished.connect(lambda:say(box))
    place=_place(box)
    if place is None:
        if message and box.parentWidget() is None:
            QTimer.singleShot(0,box,lambda:say(box))        # the row is not on its page yet
        return
    note=_note(*place,False)
    if error and note is None and _begun(box,box.text().strip()):
        return
    if note is None and not message or note is not None and note.said.get(box)==((message,bool(error)) if message else None):
        return
    from .keep_place import hold
    hold(box)
    note=note or _note(*place,True)
    note.tell(box,message,bool(error))
    if not note.said:
        layout=place[0]
        note.hide()
        if isinstance(layout,QFormLayout):
            layout.removeRow(note)
        else:
            layout.removeWidget(note)
            note.deleteLater()
