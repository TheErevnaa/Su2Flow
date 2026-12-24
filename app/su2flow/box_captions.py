"""Captions of value boxes: above the box, smaller and muted. The place below the box is free for a message."""
import re
from PySide6.QtCore import QEvent,Qt
from PySide6.QtWidgets import QGridLayout
from .desktop_flame_labels import ScalarCaption

AXIS=re.compile(r'(.*?)\b([XYZ])\b(.*)')
STYLE='font-size: 9pt;'                 # font.size.sm of both themes, 12 px on a screen with 96 dpi


class BoxCaption(ScalarCaption):
    """Name of one box. It keeps the height of its wrapped text and follows a change of theme."""
    def __init__(self,text='',box=None):
        super().__init__(text)
        self.setAlignment(Qt.AlignLeft|Qt.AlignBottom)      # one line beside two lines still stands on its box
        if box is not None:
            self.setBuddy(box)
        try:
            from su2flow_ui.view.setup.themed_style import mutedStyle
        except ImportError:                                 # a form without the program window, such as in an audit
            self.setStyleSheet(STYLE)
        else:
            mutedStyle(self,STYLE)

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange,QEvent.StyleChange):
            self._measure()


def vector(labels,at=0):
    """(name, unit) when the three labels from ``at`` on differ only in X, Y and Z, else None."""
    found=[AXIS.fullmatch(text) for text in labels[at:at+3]]
    if len(found)<3 or not all(found) or [m[2] for m in found]!=list('XYZ') or len({(m[1],m[3]) for m in found})>1:
        return None
    return found[0][1].rstrip(' ·'),found[0][3].strip()


def lines(labels,wide=(),vector_name=''):
    """[(title, [(index, caption), ...]), ...] from top to bottom: a vector under one title, other values two to a row."""
    found,at=[],0
    while at<len(labels):
        parts=vector(labels,at)
        if parts:
            name,unit=parts[0] or vector_name,parts[1]
            title=' '.join(filter(None,(name,unit))) if name else ''
            found.append((title,[(at+i,axis if title else labels[at+i]) for i,axis in enumerate('XYZ')]))
        elif at in wide or at+1==len(labels) or at+1 in wide or vector(labels,at+1):
            found.append(('',[(at,labels[at])]))
        else:
            found.append(('',[(at,labels[at]),(at+1,labels[at+1])]))
        at+=len(found[-1][1])
    return found


class BoxGrid(QGridLayout):
    """Boxes in the order of SU2 with their captions above. ``wide`` names the boxes that take a whole row."""
    def __init__(self,parent=None,wide=(),vector_name=''):
        super().__init__(parent)
        self.setVerticalSpacing(2)
        self.wide,self.vector_name=wide,vector_name
        self.boxes,self.captions,self.titles=[],[],[]
        self.shape=None
        for column in range(6):
            self.setColumnStretch(column,1)

    @staticmethod
    def _drop(widgets):
        for widget in widgets:
            widget.hide()
            widget.deleteLater()

    def clear(self):
        for widget in (*self.boxes,*self.captions,*self.titles):
            self.removeWidget(widget)
        self._drop((*self.boxes,*self.captions,*self.titles))
        self.boxes,self.captions,self.titles=[],[],[]
        self.shape=None

    def place(self,boxes,labels):
        """Show ``labels`` at ``boxes``. Boxes that are already here keep their text and the focus."""
        plan=lines(labels,self.wide,self.vector_name)
        shape=[(bool(title),[at for at,_ in cells]) for title,cells in plan]
        if shape!=self.shape or boxes!=self.boxes:
            self._arrange(list(boxes),shape)
        titles=iter(self.titles)
        for title,cells in plan:
            if title:
                next(titles).setText(title)
            for at,text in cells:
                self.captions[at].setText(text)

    def _arrange(self,boxes,shape):
        for widget in (*self.boxes,*self.captions,*self.titles):
            self.removeWidget(widget)
        self._drop((*self.captions,*self.titles))
        self.boxes,self.shape=boxes,shape
        self.captions,self.titles=[BoxCaption(box=box) for box in boxes],[]
        for n,(titled,cells) in enumerate(shape):
            gap=4 if n else 0                               # more room between two rows than between a caption and its box
            if titled:
                title=ScalarCaption('')
                title.setContentsMargins(0,gap,0,0)
                self.titles.append(title)
                self.addWidget(title,3*n,0,1,6)
                gap=0
            span=6 if len(boxes)==1 or cells[0] in self.wide else 2 if len(cells)==3 else 3
            for column,at in enumerate(cells):
                self.captions[at].setContentsMargins(0,gap,0,0)
                self.addWidget(self.captions[at],3*n+1,column*span,1,span)
                # a list with a long choice takes two lines, and the box beside it stays at its caption
                self.addWidget(boxes[at],3*n+2,column*span,1,span,Qt.AlignTop)
