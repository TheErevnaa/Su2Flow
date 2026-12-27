"""Structured numeric fields in the original SU2 settings groups."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget,QLineEdit,QLabel,QPushButton,QVBoxLayout,QBoxLayout
from su2flow_ui.view.widgets.flow_layout import FlowLayout
from .box_need import BOX_WIDTH
from .box_captions import BoxGrid,vector
from .numeric_fields import FIXED,NumericDraft,components,caption,moving


class NumericEditor(QWidget):
    changed=Signal(object)
    accepted=Signal()

    def __init__(self,session,key,scope,source):
        super().__init__()
        self.session,self.key,self.scope=session,key,scope
        spec=session.case.table.get(key)
        item=session.nav.item(key)
        self.limit=spec.arity
        self.step=len(item.parts) if isinstance(item.repeat,dict) else 1
        self.variable=not self.limit and key not in FIXED
        self.allow_empty=spec.value_type in ('int_list','double_list')
        self.example=components(session.schema.get(key).template_example)
        self.fields=[]
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        self.unit=self.shared_unit(len(item.parts or ()))
        self.grid=BoxGrid()
        self.grid.setContentsMargins(0,0,0,0)
        self.flat=False                     # one value: its name holds the unit, see one_line
        self.line=QBoxLayout(QBoxLayout.TopToBottom)
        self.line.addLayout(self.grid,1)
        layout.addLayout(self.line)
        values=source.entries if isinstance(source,NumericDraft) else components(source)
        from .heat_guidance import single
        self.reason=single(session.case,scope,key)
        count=1 if self.reason else len(item.parts) if item.parts and not item.repeat else 0
        if count and self.variable:          # SU2 reads a known number of values: no buttons for them
            self.variable=len(values)>count  # extra entries stay, with a line, and can be taken away
            self.reason=self.reason or f'The solver reads {count} values here.'
        if self.variable:
            actions=FlowLayout()                 # in a narrow column the second button goes below the first
            self.line.addLayout(actions)
            self.add=QPushButton('Add')
            self.remove=QPushButton('Remove last')
            self.add.clicked.connect(self.append)
            self.remove.clicked.connect(self.drop)
            actions.addWidget(self.add)
            actions.addWidget(self.remove)
        self.error=QLabel(wordWrap=True)
        self.error.hide()
        layout.addWidget(self.error)
        if not self.variable:
            minimum=self.limit or count or len(item.parts)
        elif source and not values and self.allow_empty:
            minimum=0
        else:
            minimum=self.step
        if minimum:                                   # not for a list that the file holds as NONE
            minimum=max(minimum,self.step*len(moving(session,key,scope)))    # one row for each moving boundary
        if key in ('SPECIES_CLIPPING_MIN','SPECIES_CLIPPING_MAX'):   # one limit for each transported species
            minimum=max(minimum,len(session.case.get('SPECIES_INIT',scope).value or ()))
        values=list(values)+['']*max(0,minimum-len(values))
        self.build(values)
        if isinstance(source,NumericDraft):
            self.validate()

    def shared_unit(self,parts):
        """The unit of a setting that is one vector X, Y, Z. The label of the setting shows it, not each box."""
        found=vector([caption(self.session,self.key,self.scope,i) for i in range(3)]) if parts==3 else None
        marks=moving(self.session,self.key,self.scope)
        return found[1] if found and (not found[0] or found[0].isdigit() or found[0] in marks) else ''

    def build(self,values):
        self.grid.clear()
        self.fields=[]
        labels=[]
        for index,text in enumerate(values):
            label=caption(self.session,self.key,self.scope,index,len(values))
            labels.append(label.removesuffix(' '+self.unit) if self.unit else label)
            field=QLineEdit(text)
            field.setObjectName(f'su2_{self.key}_{index}')
            field.setAccessibleName(label)
            field.setToolTip(label)
            field.setMinimumWidth(BOX_WIDTH)
            from .generator_overlay import grey
            field.setPlaceholderText(grey(self.session.case,self.scope,self.key,index,
                                          self.example[index] if index<len(self.example) else ''))
            field.setProperty('su2_checked',True)       # validate asks again on every edit
            field.textEdited.connect(self.edited)
            field.returnPressed.connect(self.accepted.emit)
            self.fields.append(field)
        self.grid.place(self.fields,labels)
        if self.variable:
            self.remove.setEnabled(len(values)>(0 if self.allow_empty else self.step))
            self.add.setVisible(not self.reason)
            if self.reason:
                self.remove.setEnabled(len(values)>1)
                self.error.setText(self.reason+' The other entries are kept until you remove them.')
                self.error.show()
        self.arrange()

    def one_line(self,label):
        """A single value has no caption above it. `label`, the name on the left, takes the unit."""
        self.flat,self.label,self.name=True,label,label.text()
        self.arrange()

    def arrange(self):
        if not self.flat:
            return
        single=len(self.fields)==1
        for text in self.grid.captions:
            text.setVisible(not single)
        found=self.fields[0].accessibleName() if single else ''
        unit=found[found.index(' ('):] if ' (' in found else ''
        if unit in self.name:
            unit=''
        if self.label.text()!=self.name+unit:
            self.label.setText(self.name+unit)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.arrange()

    def draft(self):
        return NumericDraft(tuple(f.text() for f in self.fields))

    def validate(self):
        from .field_errors import mark,plain,problem
        integer=self.session.case.table.get(self.key).value_type in ('int_array','int_list')
        first=mark(self.fields,[problem(f.accessibleName(),f.text(),integer=integer) for f in self.fields])
        from .value_ranges import mark_boxes
        first=mark_boxes(self.fields,self.session.case,self.key,self.scope,integer) or first
        try:
            if not self.draft().blank:                  # all boxes empty: the SU2 default
                self.draft().serialize(self.session,self.key,self.scope)
            text=''
        except ValueError as exc:
            text=plain(exc)
        self.error.setText('' if first else text)       # a wrong box has its own line
        self.error.setVisible(bool(self.error.text()))

    def edited(self):
        self.changed.emit(self.draft())
        self.validate()

    def append(self):
        old=self.draft().entries
        self.build([*old,*(['']*(self.step-len(old)%self.step))])
        self.fields[len(old)].setFocus()
        self.edited()

    def drop(self):
        old=self.draft().entries
        self.build(old[:-(len(old)%self.step or self.step)])
        self.edited()

