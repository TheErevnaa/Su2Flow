"""Labeled input rows for SU2Flow task forms."""
import math
import re
from PySide6.QtCore import QTimer,Signal
from PySide6.QtWidgets import QWidget,QGridLayout,QLineEdit,QLabel,QPushButton,QVBoxLayout,QHBoxLayout
from .box_captions import BoxCaption,word_width
from .field_errors import mark,problem


def shown_number(value):
    """The text of a box. A number of the case is a float that also holds its text, and str() gives its Python form (F282)."""
    if isinstance(value,float):
        return format(float(value),'.15g')
    return str(int(value)) if isinstance(value,int) and not isinstance(value,bool) else str(value)


class Components(QWidget):
    changed=Signal()

    def __init__(self,labels=()):
        super().__init__()
        self.grid=QGridLayout(self)
        self.grid.setContentsMargins(0,0,0,0)
        self.grid.setVerticalSpacing(2)
        self.fields=[]
        self.build(labels)

    def build(self,labels,values=()):
        while self.grid.count():
            old=self.grid.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        self.fields=[]
        self.captions=[]
        for i,label in enumerate(labels):
            box=QLineEdit()
            box.setAccessibleName(label)
            box.setToolTip(label)
            box.setMinimumWidth(35)
            if i<len(values):
                box.setText(shown_number(values[i]))
            box.textChanged.connect(lambda _:self.changed.emit())
            self.fields.append(box)
            caption=BoxCaption(label,box)
            caption.setMinimumWidth(word_width(caption))        # a longer name beside it takes no room from its longest word
            self.captions.append(caption)
            self.grid.addWidget(caption,0,i)
            self.grid.addWidget(box,1,i)
            self.grid.setColumnStretch(i,1)

    def texts(self):
        return [box.text().strip() for box in self.fields]

    def fill(self,values):
        if len(values)!=len(self.fields):
            raise ValueError('Incorrect component count.')
        for box,value in zip(self.fields,values):
            box.setText(shown_number(value))

    def numbers(self):
        found=[self.problem(box) for box in self.fields]
        if any(found) or any(box.property('su2_error') for box in self.fields):
            mark(self.fields,found,self.problem)
        for box,message in zip(self.fields,found):
            if message:
                box.setFocus()
                raise ValueError(message)
        return [float(text) for text in self.texts()]

    @staticmethod
    def problem(box):
        text,name=box.text().strip(),box.accessibleName()
        if (re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?',text)
                and math.isfinite(float(text))):
            return ''
        detail=problem(name,text) if text else ''
        return 'Enter one finite number for '+name+'.'+(' '+detail if detail else '')


class ExtraFiles(QWidget):
    def __init__(self):
        super().__init__()
        self.rows=[]
        self.column=QVBoxLayout(self)
        self.column.setContentsMargins(0,0,0,0)
        self.add()

    def add(self):
        row=QWidget()
        layout=QHBoxLayout(row)
        layout.setContentsMargins(0,0,0,0)
        path=QLineEdit(placeholderText='Relative path')
        path.setAccessibleName('Additional input file')
        self.rows.append(path)
        layout.addWidget(path)
        for label,slot in [('Add',self.add),('Remove',lambda:self.remove(path,row))]:
            button=QPushButton(label)
            button.clicked.connect(slot)
            layout.addWidget(button)
        self.column.addWidget(row)

    def remove(self,path,row):
        if len(self.rows)==1:
            path.clear()
        else:
            self.rows.remove(path)
            self.column.removeWidget(row)
            row.hide()
            row.deleteLater()

    def values(self):
        return [p.text().strip() for p in self.rows if p.text().strip()]


class BoundaryValues(Components):
    """The values of one SU2 condition in the FoamMesh form, with the captions and units of the main form."""
    def __init__(self,condition,initial,session,marker,kind=''):
        super().__init__()
        self.session,self.marker=session,marker
        self.type=None
        self.drafts={condition.currentData():(list(initial),kind)}
        self.key=None
        self.select(condition.currentData())
        condition.currentIndexChanged.connect(lambda _:self.select(condition.currentData()))

    def kind(self):
        """Type of an incompressible inlet or outlet. SU2 pairs it with the marker."""
        return self.type.currentText() if self.type is not None else ''

    def select(self,key):
        if self.key is not None:
            self.drafts[self.key]=self.texts(),self.kind()
        self.key=key
        self.place(*self.drafts.get(key,((),'')))

    def place(self,values,kind):
        from . import boundary_form as form
        from .mesh_setup import WIDTHS
        self.type,known=None,form.KIND_BY_KEY.get(key:=self.key)
        cells,choice=[],None
        if key in WIDTHS and known:
            choice=form.aligned(self.session,'master',known.name)
            index=form.row(self.session,'master',key,self.marker)[0]
            cells=form.boxes(self.session,'master',key,index,(self.marker,*values),kind if choice else None)
        self.build([cell[0] for cell in cells],values)
        if choice:
            from .plain_names import of
            from .setting_combo import SettingCombo
            self.type=SettingCombo('',of(choice[1]))
            self.type.setAccessibleName('Type')
            self.type.addItems(choice[2])
            self.type.setPlaceholderText('Type: select…')
            self.type.setCurrentIndex(self.type.findText(kind) if kind else -1)
            # Captions follow the type. Numbers stay as typed.
            self.type.activated.connect(lambda _:QTimer.singleShot(0,self,lambda:self.place(self.texts(),self.kind())))
            self.grid.addWidget(self.type,2,0,1,len(cells))
        elif key and key not in WIDTHS:
            self.grid.addWidget(QLabel('Edit its values in Boundary Conditions.',wordWrap=True),0,0)
        self.changed.emit()
