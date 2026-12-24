"""Repeatable text and arrow entries with separate, validated components."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from .boundary_names import shown
from .scene_annotations import CORNERS, validate
from .own_style import setOwnStyle


def _button(title, slot):
    button=QPushButton(title)
    button.setAutoDefault(False)
    button.clicked.connect(slot)
    return button


class Entry(QGroupBox):
    def __init__(self, kind, item, remove):
        super().__init__()
        self.kind=kind
        self.item=item
        self.inputs={}
        form=QFormLayout(self)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.label=self.field("text", item.get("text",""))
        form.addRow(self.tr("Text" if kind=="texts" else "Label"),self.label)
        if kind=="texts":
            self.corner=QComboBox()
            self.corner.setObjectName("corner")
            self.corner.addItem(self.tr("Pixel position"),"")
            self.corner.addItem(self.tr("Position in the view"),"at")
            for key in CORNERS:
                self.corner.addItem(self.tr(key.replace("-"," ").capitalize()),key)
            place="at" if "at" in item else item.get("corner","")
            self.corner.setCurrentIndex(max(0,self.corner.findData(place)))
            form.addRow(self.tr("Placement"),self.corner)
            coords=self.pair("position",[item.get("x",20),item.get("y",40)],"0–20480 px")
            form.addRow(coords)
            view=self.pair("at",item.get("at",[0.05,0.95]),"0–1")
            form.addRow(view)
            def places(_index=0):
                form.setRowVisible(coords,self.corner.currentData()=="")
                form.setRowVisible(view,self.corner.currentData()=="at")
            self.corner.currentIndexChanged.connect(places)
            places()
            form.addRow(self.tr("Size (1–500)"),self.field("size",item.get("size",18)))
        else:
            for key,title,default in (("from","Tail",[0.2,0.2]),("to","Head",[0.45,0.5])):
                form.addRow(self.tr(title),self.pair(key,item.get(key,default),"0–1"))
        self.error=QLabel()
        self.error.setTextFormat(Qt.PlainText)
        self.error.setWordWrap(True)
        self.error.hide()
        form.addRow(self.error)
        form.addRow(_button(self.tr("Remove"),lambda:remove(self)))

    def field(self,name,value):
        box=QLineEdit(str(value))
        box.setObjectName(name)
        if name != "text":
            # At narrow widths keep the sign and decimal point visible on reopen.
            box.setCursorPosition(0)
            box.setToolTip(box.text())
            box.textChanged.connect(box.setToolTip)
            box.editingFinished.connect(lambda:box.setCursorPosition(0))
        box.setMinimumWidth(56)
        box.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        box.textChanged.connect(lambda:setOwnStyle(box,""))
        self.inputs[name]=box
        return box

    def pair(self,key,values,units):
        panel=QWidget()
        layout=QHBoxLayout(panel)
        layout.setContentsMargins(0,0,0,0)
        for axis,value in zip(("X","Y"),values,strict=True):
            col=QVBoxLayout()
            title=QLabel(f"{axis} ({units})")
            title.setWordWrap(True)
            box=self.field(key+"."+axis,value)
            title.setBuddy(box)
            box.setAccessibleName(f"{key} {axis} ({units})")
            col.addWidget(title)
            col.addWidget(box)
            layout.addLayout(col,1)
        return panel

    def fail(self,key,message):
        box=self.inputs[key]
        box.setStyleSheet("border:1px solid #e06658")
        self.error.setText(message)
        self.error.show()
        box.setFocus()
        raise ValueError(message)

    def number(self,key,high):
        raw=self.inputs[key].text().strip()
        try:
            value=float(raw) if "_" not in raw else None
        except (ValueError,OverflowError):
            value=None
        low=1 if key=="size" else 0
        if value is None or not low<=value<=high or (key=="size" and not value.is_integer()):
            if key=="size":
                self.fail(key,self.tr("Enter a whole size from 1 to 500."))
            label,axis=key.split(".")
            part={"from":"tail","to":"head"}.get(label,"position")
            self.fail(key,self.tr("Enter only the {0} {1} value from 0 to {2}.").format(part,axis,high))
        return int(value) if key=="size" else value

    def value(self):
        self.error.hide()
        data=dict(self.item,text=self.label.text())
        if self.kind=="texts":
            if not data["text"].strip():
                self.fail("text",self.tr("Enter the display text or remove this row."))
            for key in ("x","y","at","corner"):
                data.pop(key,None)
            if self.corner.currentData()=="at":
                data["at"]=[self.number("at."+axis,1) for axis in ("X","Y")]
            elif self.corner.currentData():
                data["corner"]=self.corner.currentData()
            else:
                data.update(x=self.number("position.X",20480),y=self.number("position.Y",20480))
            data["size"]=self.number("size",500)
        else:
            for key in ("from","to"):
                data[key]=[self.number(key+"."+axis,1) for axis in ("X","Y")]
        return data


class Editor(QDialog):
    def __init__(self,page,kind,rows,commit):
        super().__init__(page)
        self.kind=kind
        self.commit=commit
        self.rows=[]
        self.setWindowTitle(self.tr("Text annotations" if kind=="texts" else "Arrows"))
        self.resize(370,450)
        layout=QVBoxLayout(self)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        body=QWidget()
        self.stack=QVBoxLayout(body)
        self.stack.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(body)
        layout.addWidget(self.scroll)
        self.add_button=_button(self.tr("Add text" if kind=="texts" else "Add arrow"),lambda:self.add({}))
        layout.addWidget(self.add_button)
        self.message=QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        self.message.hide()
        layout.addWidget(self.message)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for row in rows or [{}]:
            self.add(row)
        self.rows[0].label.setFocus()

    def add(self,row):
        box=Entry(self.kind,row,self.remove)
        self.rows.append(box)
        self.stack.addWidget(box)
        box.show()
        box.label.setFocus()
        self.number_rows()

    def number_rows(self):
        for i,row in enumerate(self.rows,1):
            row.setTitle(self.tr("Text {0}" if self.kind=="texts" else "Arrow {0}").format(i))

    def remove(self,box):
        self.rows.remove(box)
        self.stack.removeWidget(box)
        box.hide()
        box.deleteLater()
        self.number_rows()

    def accept(self):
        self.message.hide()
        values=[]
        for box in self.rows:
            try:
                values.append(box.value())
            except ValueError:
                self.scroll.ensureWidgetVisible(box)
                return
        try:
            validate(self.kind,values)
            self.commit(values)
        except ValueError as exc:
            self.message.setText(shown(exc))
            self.message.show()
            return
        super().accept()
