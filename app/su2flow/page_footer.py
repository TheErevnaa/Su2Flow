"""The fixed line below a settings page: what waits, Revert and Apply. It is always there, so no row ever moves for it.

A page of the main window has one, below its scrolled part. The rows of a window of their own have one at the end.
"""
import re

from PySide6.QtCore import QRect,QSize,Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QComboBox,QHBoxLayout,QLabel,QLineEdit,QPushButton,QWidget
from shiboken6 import isValid

from .field_errors import counted

APPLY_TIP=('Writes the values you typed into the configuration. Enter in a box does the same.\n'
           'Lists and check boxes act at once. Save the configuration to keep the changes on disk.')
REVERT_TIP='Discards the values you typed that are not applied yet, on all pages. You are asked first.'
NOTHING='Nothing waits. Every value you typed is applied.'
NAMES=3             # so many settings are named after Apply


class FooterLine(QLabel):
    """A message of at most two lines. A longer one ends in three dots, and the hint has all of it."""
    def __init__(self):
        super().__init__()
        self.setObjectName('su2_footer_line')
        self.setTextFormat(Qt.PlainText)

    def setText(self,text):
        super().setText(text)
        self.setToolTip(text)
        self.setAccessibleDescription(text)

    def shown(self):
        """The text as it fits into the line."""
        text,metrics=self.text(),self.fontMetrics()
        room=QRect(0,0,max(1,self.width()),2*metrics.lineSpacing()+1)
        def fits(part):
            return metrics.boundingRect(room,int(Qt.TextWordWrap),part).height()<=room.height()
        if fits(text):
            return text
        words=text.split()
        while words and not fits(' '.join(words)+'…'):
            words.pop()
        return ' '.join(words)+'…'

    def minimumSizeHint(self):
        return QSize(60,2*self.fontMetrics().lineSpacing())

    def sizeHint(self):
        return self.minimumSizeHint()

    def paintEvent(self,_):
        painter=QPainter(self)
        painter.setPen(self.palette().windowText().color())
        painter.drawText(self.rect(),int(Qt.TextWordWrap|Qt.AlignLeft|Qt.AlignVCenter),self.shown())


class PageFooter(QWidget):
    def __init__(self,document,parent=None,name='su2_footer'):
        super().__init__(parent)
        self.setObjectName(name)
        self.rows=[]
        self.line=FooterLine()
        policy=self.line.sizePolicy()
        policy.setRetainSizeWhenHidden(True)        # the buttons stay at the right end
        self.line.setSizePolicy(policy)
        self.revert=QPushButton('Revert')
        self.revert.setObjectName('su2_revert')
        self.revert.clicked.connect(lambda:self.document.revert_pending())
        self.apply_box=QPushButton('Apply')
        self.apply_box.setObjectName('su2_apply')
        self.apply_box.clicked.connect(self.apply)
        self.bar=QHBoxLayout(self)
        self.bar.setContentsMargins(6,4,6,4)
        self.bar.addWidget(self.line,1)
        for button in (self.revert,self.apply_box):
            button.setAutoDefault(False)            # Enter belongs to the boxes
            self.bar.addWidget(button)
        self.document=None
        self.follow(document)

    def follow(self,document):
        """The document whose edits wait here. It comes before the pages in the list, so that their words stay."""
        if document is not self.document:
            self.document,self.rows=document,[]
            document.groups.insert(0,self)
            self.reload()

    def add(self,rows):
        """Rows whose boxes Apply asks first."""
        self.rows.append(rows)

    def reload(self,*_):
        self.pending_changed()

    def pending_changed(self):
        pending=self.document.pending
        self.line.setText(counted(pending))
        self.line.setVisible(bool(pending))
        for button,tip in ((self.revert,REVERT_TIP),(self.apply_box,APPLY_TIP)):
            button.setEnabled(bool(pending))
            button.setToolTip(tip if pending else NOTHING+'\n'+tip)

    def apply(self):
        """Once for all rows of the page. A page with a refused box shows that box."""
        from .field_errors import wrong
        rows=[r for r in self.rows if isValid(r)]
        shown=[r for r in rows if r.isVisible()]
        first=next((r for r in shown if any(wrong(e) for _,e in r.editors())),None) or next(iter(shown or rows),None)
        if first is not None:
            first.apply()


def footer_of(page,document):
    """The footer of a page of the main window. None for rows that stand in a window or a test of their own."""
    from su2flow_ui.view.widgets.content_page import ContentPage
    if not isinstance(page,ContentPage):
        return None
    footer=getattr(page,'su2_footer',None)
    if footer is None or not isValid(footer):
        footer=page.su2_footer=PageFooter(document,page)
        place(page)
    footer.follow(document)
    return footer


def place(page):
    """Below the scrolled part, or at the end of a page that is not in the main window yet."""
    footer=getattr(page,'su2_footer',None)
    if footer is None or not isValid(footer):
        return
    from .keep_place import area_of
    area=area_of(page)
    holder=area.parentWidget() if area is not None else page.parentWidget()
    column=(holder if holder is not None and holder.property('su2_page') else page).layout()
    if column is not None:
        column.addWidget(footer)


def said(pending):
    """What Apply wrote, in the words of the pages."""
    from .boundary_names import label
    names=list(dict.fromkeys(label(key) for _,key in pending))
    if not names:
        return 'Nothing to apply.'
    return 'Applied: '+', '.join(names)+'.' if len(names)<=NAMES else f'{len(names)} changes applied.'


# ---------------------------------------------------------------- boxes that wait
def _boxes(editor):
    if isinstance(editor,(QLineEdit,QComboBox)):
        return [editor]
    return [box for box in editor.findChildren(QLineEdit) if not isinstance(box.parentWidget(),QComboBox)]


def mark(editor,key,draft=None,saved=None):
    """A coloured edge at the boxes whose text is not applied. Without a draft nothing waits."""
    from .field_errors import edge
    boxes=_boxes(editor)
    waits=[draft is not None]*len(boxes)
    entries,old=getattr(draft,'entries',None),getattr(saved,'entries',None)
    if entries is not None and old is not None:
        if re.fullmatch('REF_ORIGIN_MOMENT_[XYZ]',key) and getattr(editor,'boxes',None):
            boxes=[line['XYZ'.index(key[-1])] for line in editor.boxes]
        else:
            boxes=list(getattr(editor,'fields',boxes))
        waits=[text.strip()!=(old[i] if i<len(old) else '').strip()
               for i,text in enumerate((*entries,*['']*len(boxes))[:len(boxes)])]
    for box,on in zip(boxes,waits):
        if bool(box.property('su2_waiting'))!=on:
            box.setProperty('su2_waiting',on)
            edge(box)
