"""Structured numeric fields in the original SU2 settings groups."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget,QLineEdit,QLabel,QPushButton,QVBoxLayout,QHBoxLayout
from .boundary_names import shown
from .box_captions import BoxGrid,vector
from .numeric_fields import FIXED,NumericDraft,components,caption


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
        layout.addLayout(self.grid)
        if self.variable:
            actions=QHBoxLayout()
            layout.addLayout(actions)
            self.add=QPushButton('Add')
            self.remove=QPushButton('Remove last')
            self.add.clicked.connect(self.append)
            self.remove.clicked.connect(self.drop)
            actions.addWidget(self.add)
            actions.addWidget(self.remove)
            actions.addStretch()
        self.error=QLabel(wordWrap=True)
        self.error.hide()
        layout.addWidget(self.error)
        values=source.entries if isinstance(source,NumericDraft) else components(source)
        if not self.variable:
            minimum=self.limit or len(item.parts)
        elif source and not values and self.allow_empty:
            minimum=0
        else:
            minimum=self.step
        values=list(values)+['']*max(0,minimum-len(values))
        self.build(values)
        if isinstance(source,NumericDraft):
            self.validate()

    def shared_unit(self,parts):
        """The unit of a setting that is one vector X, Y, Z. The label of the setting shows it, not each box."""
        found=vector([caption(self.session,self.key,self.scope,i) for i in range(3)]) if parts==3 else None
        return found[1] if found and (not found[0] or found[0].isdigit()) else ''

    def build(self,values):
        self.grid.clear()
        self.fields=[]
        labels=[]
        for index,text in enumerate(values):
            label=caption(self.session,self.key,self.scope,index)
            labels.append(label.removesuffix(' '+self.unit) if self.unit else label)
            field=QLineEdit(text)
            field.setObjectName(f'su2_{self.key}_{index}')
            field.setAccessibleName(label)
            field.setToolTip(label)
            field.setMinimumWidth(52)
            from .generator_overlay import grey
            field.setPlaceholderText(grey(self.session.case,self.scope,self.key,index,
                                          self.example[index] if index<len(self.example) else ''))
            field.textEdited.connect(self.edited)
            field.returnPressed.connect(self.accepted.emit)
            self.fields.append(field)
        self.grid.place(self.fields,labels)
        if self.variable:
            self.remove.setEnabled(len(values)>(0 if self.allow_empty else self.step))
            from .heat_guidance import single
            reason=single(self.session.case,self.scope,self.key)
            self.add.setEnabled(not reason)
            self.add.setToolTip(reason)
            if reason and len(values)<=1:       # stored extra entries can still be removed
                self.remove.setEnabled(False)
            self.remove.setToolTip(reason if not self.remove.isEnabled() else '')

    def draft(self):
        return NumericDraft(tuple(f.text() for f in self.fields))

    def validate(self):
        from .field_errors import mark,problem
        integer=self.session.case.table.get(self.key).value_type in ('int_array','int_list')
        first=mark(self.fields,[problem(f.accessibleName(),f.text(),integer=integer) for f in self.fields])
        from .value_ranges import mark_boxes
        first=mark_boxes(self.fields,self.session.case,self.key,self.scope,integer) or first
        try:
            self.draft().serialize(self.session,self.key,self.scope)
            self.error.setText(first)
            self.error.setVisible(bool(first))
        except ValueError as exc:
            self.error.setText(shown(first or str(exc)))
            self.error.show()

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

