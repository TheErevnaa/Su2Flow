"""Captions of value boxes: above the box, smaller and muted. The place below the box is free for a message."""
import re
from PySide6.QtCore import QEvent,QSize,QTimer,Qt
from PySide6.QtWidgets import QGridLayout
from . import box_notes
from .box_need import BOX_WIDTH,box_need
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
        self.room=0                         # the width at the last count of the boxes per row
        self.parts=()
        for column in range(6):
            self.setColumnStretch(column,1)

    @staticmethod
    def _drop(widgets):
        for widget in widgets:
            widget.hide()
            widget.deleteLater()

    def clear(self):
        box_notes.drop(self)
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
        box_notes.drop(self)
        for widget in (*self.boxes,*self.captions,*self.titles):
            self.removeWidget(widget)
        if boxes!=self.boxes or shape!=self.shape:
            self._drop((*self.captions,*self.titles))
            self.captions,self.titles=[BoxCaption(box=box) for box in boxes],[ScalarCaption('') for titled,_ in shape if titled]
        self.boxes,self.shape=boxes,shape
        self.parts=self.fitting(self.room)
        titles,n=iter(self.titles),0
        for (titled,cells),part in zip(shape,self.parts):
            gap=4 if n else 0                               # more room between two rows than between a caption and its box
            if titled:
                title=next(titles)
                title.setContentsMargins(0,gap,0,0)
                self.addWidget(title,4*n,0,1,6)
                gap=0
            span=6 if len(boxes)==1 or cells[0] in self.wide else 6//part if len(cells)>1 else 3
            for start in range(0,len(cells),part):
                for column,at in enumerate(cells[start:start+part]):
                    self.captions[at].setContentsMargins(0,gap,0,0)
                    self.addWidget(self.captions[at],4*n+1,column*span,1,span)
                    # a list with a long choice takes two lines, and the box beside it stays at its caption
                    self.addWidget(boxes[at],4*n+2,column*span,1,span,Qt.AlignTop)     # row 4n+3 is for box_notes
                gap=0
                n+=1
        for box in boxes:
            box_notes.say(box)

    def fitting(self,width):
        """How many boxes of each line stand side by side. Fewer than usual where a stored text or a name has no room."""
        found=[]
        for _,cells in self.shape or ():
            part=len(cells)
            if width>0 and part>1:
                need=max(max(BOX_WIDTH,box_need(self.boxes[at]),word_width(self.captions[at])) for at in cells)
                while part>1 and (width-(part-1)*max(0,self.horizontalSpacing()))/part<need:
                    part-=1
            found.append(part)
        return tuple(found)

    def minimumSize(self):
        """A narrow page is no wider for this row: its boxes then stand in more rows."""
        least=super().minimumSize()
        one=max((max(box.minimumWidth(),box.minimumSizeHint().width()) for box in self.boxes),default=0)
        margins=self.contentsMargins()
        return QSize(min(least.width(),one+margins.left()+margins.right()),least.height())

    def setGeometry(self,rect):
        super().setGeometry(rect)
        if rect.width()!=self.room:             # by the width alone, never while the user types
            self.room=rect.width()
            if self.boxes and self.fitting(self.room)!=self.parts:
                QTimer.singleShot(0,self,self.again)

    def again(self):
        if self.boxes and self.fitting(self.room)!=self.parts:
            self._arrange(self.boxes,self.shape)


def word_width(label):
    label.ensurePolished()
    return max((label.fontMetrics().horizontalAdvance(word) for word in label.text().split()),default=0)+2
