"""Model-backed design records and local package preparation in an original-style task dialog."""
from pathlib import Path
import math
import re
from PySide6.QtCore import Qt,QTimer,Signal
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QGridLayout,QTabWidget,
    QScrollArea,QWidget,QTableWidget,QTableWidgetItem,QAbstractItemView,QPushButton,
    QComboBox,QSpinBox,QLabel,QLineEdit,QPlainTextEdit,QFileDialog,QMessageBox,
    QDialogButtonBox,QHeaderView,QSizePolicy,QApplication,QCheckBox,QStyle)
from .boundary_names import shown
from .box_captions import BoxCaption,BoxGrid
from .design_variables import movement,rename,schema as variable_schema
from . import ffd_boxes,input_folder
from .staging import GRADIENTS,OPTIMIZERS,MODES,method_guidance
from .own_style import setOwnStyle

TABLES={
    'Objective':('Objectives',('side','name','weight','scale','op','value')),
    'Constraint':('Constraints',('name','op','value','scale')),
    'DesignVariable':('Design variables',('side','kind','markers','params','value','scale')),
    'FFDBox':('FFD boxes',('tag','coords','degree')),
}
LABELS={'side':'Used by','op':'Operator','coords':'Coordinates','params':'Parameters','markers':'Boundaries'}

def fmt(value):
    if value is None:
        return ''
    if isinstance(value,(list,tuple)):
        return ', '.join(map(str,value))
    return str(value)

def fields_for(kind,side):
    if kind=='DesignVariable':
        return ('kind','markers','params','value' if side=='solver' else 'scale')
    if kind=='Objective':
        return ('name','weight') if side=='solver' else ('name','op','value','scale')
    return TABLES[kind][1]

def parse(kind,key,text):
    if key in ('weight','scale') or (key=='value' and kind!='DesignVariable'):
        return float(text)
    return text

class MarkerInputs(QScrollArea):
    """Edit an ordered marker list without requiring solver delimiters."""
    feedbackChanged=Signal(str,str)
    rowsChanged=Signal()

    def __init__(self,names,spec):
        super().__init__()
        self.spec=spec
        self.rows=[]
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        content=QWidget()
        self.column=QVBoxLayout(content)
        self.column.setContentsMargins(0,0,0,0)
        self.column.setSizeConstraint(QVBoxLayout.SetMinAndMaxSize)
        self.setWidget(content)
        for name in names or ['']:
            self.append(name)

    def append(self,name=''):
        row=QWidget()
        layout=QHBoxLayout(row)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(4)
        box=QLineEdit(name)
        box.textChanged.connect(self.clear_feedback)
        box.setPlaceholderText('Boundary name')
        box.setMinimumWidth(55)
        layout.addWidget(box,1)
        add=QPushButton('Add')
        remove=QPushButton('Remove')
        for button in (add,remove):
            button.setAutoDefault(False)
            button.setMinimumWidth(button.fontMetrics().horizontalAdvance(button.text())+10)
            layout.addWidget(button)
        add.clicked.connect(self.add_marker)
        remove.clicked.connect(lambda:self.drop(box))
        self.column.addWidget(row)
        self.rows.append(box)
        self.refresh()

    def refresh(self):
        for i,box in enumerate(self.rows,1):
            box.setAccessibleName(f'Boundary {i}')
            if box.accessibleDescription():
                self.feedback(box,self.message(i))
        height=self.rows[0].parentWidget().sizeHint().height()
        self.setMinimumWidth(self.rows[0].parentWidget().minimumSizeHint().width()
                             +self.verticalScrollBar().sizeHint().width())
        self.setFixedHeight(height*min(3,len(self.rows))+self.column.spacing()*min(2,len(self.rows)-1))

        self.rowsChanged.emit()

    def add_marker(self):
        self.append()
        box=self.rows[-1]
        box.setFocus()
        # Wait for the new row and scroll range to be laid out.
        QTimer.singleShot(0,box,lambda:self.verticalScrollBar().setValue(self.verticalScrollBar().maximum()))

    def drop(self,box):
        self.feedback(box,'')
        if len(self.rows)==1:
            box.clear()
            return
        row=box.parentWidget()
        self.rows.remove(box)
        self.column.removeWidget(row)
        row.hide()
        row.deleteLater()
        self.refresh()

    @staticmethod
    def message(index):
        return f'Boundary {index} needs one name without spaces or separators.'

    def clear_feedback(self):
        self.feedback(self.sender(),'')

    def feedback(self,box,message):
        previous=box.accessibleDescription()
        if previous!=message:
            box.setAccessibleDescription(message)
            box.setToolTip(message)
            if previous:
                self.feedbackChanged.emit(previous,message)

    def values(self):
        from core.su2model.codecs import encode,CodecError
        names=[box.text().strip() for box in self.rows]
        if names==['']:
            return []
        for i,(box,name) in enumerate(zip(self.rows,names),1):
            try:
                encode(self.spec,[name])
                if '|' in name:
                    raise ValueError()
            except (ValueError,CodecError):
                self.feedback(box,self.message(i))
                box.setFocus()
                self.ensureWidgetVisible(box)
                raise ValueError(self.message(i)) from None
        return names


class ParameterCaption(QLabel):
    """Keep the complete label visible when Qt changes the available width."""
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.wordWrap() and self.width() > 0:
            needed = self.heightForWidth(self.width())
            if needed != self.minimumHeight():
                self.setMinimumHeight(needed)


class RecordDialog(QDialog):
    def __init__(self,parent,kind,index=None):
        super().__init__(parent)
        self.host=parent
        self.kind=kind
        self.index=index
        self.old={} if index is None else parent.records[index]['fields']
        self.setWindowTitle(('Add ' if index is None else 'Edit ')+TABLES[kind][0])
        self.resize(520,300)
        layout=QVBoxLayout(self)
        self.record_scroll=QScrollArea(widgetResizable=True)
        self.record_scroll.setFrameShape(QScrollArea.NoFrame)
        self.record_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.record_scroll.setFocusPolicy(Qt.NoFocus)
        body=QWidget()
        stack=QVBoxLayout(body)
        stack.setContentsMargins(0,0,0,0)
        self.form=QFormLayout()
        stack.addLayout(self.form)
        stack.addStretch()
        self.form.setContentsMargins(0,0,0,0)
        self.form.setFormAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.record_scroll.setWidget(body)
        layout.addWidget(self.record_scroll,1)
        QApplication.instance().focusChanged.connect(self.reveal_input)
        self.controls={}
        for key in TABLES[kind][1]:
            if kind=='FFDBox' and key in ('coords','degree'):
                if key=='coords':
                    from .desktop_ffd import BoxFields
                    system=parent.session.case.get('FFD_COORD_SYSTEM',parent.scope.currentData()).value
                    self.box=BoxFields(self.old,self.numeric,system)
                    for cell in self.box.points+self.box.degrees:
                        cell.textChanged.connect(self.clear_parameter_error)
                    self.box.dimension.currentIndexChanged.connect(self.clear_parameter_error)
                    self.form.addRow(self.box)
                continue
            value=fmt(self.old.get(key))
            if kind=='DesignVariable' and key=='params':
                self.part_row=self.form.rowCount()
                self.parts=[]
                continue
            if kind=='DesignVariable' and key=='value':
                self.amounts=[]
                self.amount_labels=[]
                self.amount_row=QWidget()
                grid=QGridLayout(self.amount_row)
                grid.setContentsMargins(0,0,0,0)
                grid.setHorizontalSpacing(8)
                grid.setVerticalSpacing(3)
                self.form.addRow('Value',self.amount_row)
                for i,axis in enumerate('XYZ'):
                    box=QLineEdit()
                    box.setMinimumWidth(35)
                    box.setObjectName('design.value_'+axis.lower())
                    box.textChanged.connect(self.clear_parameter_error)
                    caption=BoxCaption(box=box)
                    grid.addWidget(caption,0,i)
                    grid.addWidget(box,1,i)
                    self.amounts.append(box)
                    self.amount_labels.append(caption)
                for box,v in zip(self.amounts,self.old.get('value') or ()):
                    box.setText(str(v))
                for box in self.amounts:
                    box.textChanged.connect(self.refresh_values)
                continue
            if key=='markers':
                field=MarkerInputs(self.old.get('markers'),parent.session.case.table.get('DV_MARKER'))
                field.feedbackChanged.connect(self.marker_feedback)
            elif key=='side':
                field=QComboBox()
                field.addItems(['optimizer','solver'])
                if value:
                    field.setCurrentText(value)
                    field.setEnabled(False)
                field.currentIndexChanged.connect(self.update_fields)
            elif key in ('name','op') and kind in ('Objective','Constraint'):
                field=QComboBox()
                field.setObjectName('design.'+key)
                field.setAccessibleName(LABELS.get(key,key.title()))
                field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                field.setMinimumContentsLength(10)
                if key=='name':
                    field.setEditable(True)
                    field.setInsertPolicy(QComboBox.NoInsert)
                    field.setEditText(value)
                    field.completer().setFilterMode(Qt.MatchContains)
                    field.lineEdit().setPlaceholderText('Search by name')
                    field.editTextChanged.connect(self.clear_parameter_error)
                else:
                    field.addItems(['','<','=','>'])
                    field.setCurrentText(value)
                    field.currentTextChanged.connect(self.clear_parameter_error)
                    field.setToolTip('Choose <, = or > for a target.' if kind=='Constraint'
                                     else 'Leave blank for an ordinary objective. Choose a comparison for a penalty.')
            elif key=='kind':
                field=QComboBox()
                field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                field.setMinimumContentsLength(8)
                field.setEditable(True)
                field.currentTextChanged.connect(field.setToolTip)
                field.setInsertPolicy(QComboBox.NoInsert)
                field.setEditText(value)
            else:
                field=QLineEdit(value)
                if key in ('scale','weight','value'):
                    field.setAccessibleName(key.title())
                    field.textChanged.connect(self.clear_parameter_error)
                field.setPlaceholderText({
                    'op':'Comparison operator','kind':'Example  HICKS_HENNE','name':'Example  DRAG'}.get(key,''))
            self.form.addRow(LABELS.get(key,key.title()),field)
            self.controls[key]=field
        if kind=='DesignVariable':
            self.drafts={}
            self.draft_errors={}
            self.current_kind=None
            self.guidance=QLabel(wordWrap=True)
            layout.addWidget(self.guidance)
            self.controls['kind'].currentTextChanged.connect(self.refresh_parameters)
        if kind in ('Objective','Constraint'):
            from .inverse_heat import NOTICE,OBJECTIVE
            notice=QLabel(NOTICE,wordWrap=True)
            notice.setObjectName('su2_inverse_heat_warning')
            layout.addWidget(notice)
            name=self.controls['name']
            notice.setVisible(name.currentText().strip()==OBJECTIVE)
            name.editTextChanged.connect(lambda text:notice.setVisible(text.strip()==OBJECTIVE))
            self.gradient_notice=QLabel(wordWrap=True)
            self.gradient_notice.setObjectName('design.gradientNotice')
            layout.addWidget(self.gradient_notice)
            name.editTextChanged.connect(self.update_gradient_notice)

        self.update_fields()
        self.error=QLabel(wordWrap=True)
        layout.addWidget(self.error)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.commit)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        if kind=='DesignVariable':
            self.dialog_buttons=buttons
            self.controls['markers'].rowsChanged.connect(self.tab_sequence)
            self.tab_sequence()
            if self.current_kind:
                self.show_limits()
        self.fit_record()
        if kind == 'FFDBox':
            self.box.dimension.currentIndexChanged.connect(self.fit_record)

    def marker_feedback(self,previous,message):
        if self.error.text()==previous:
            self.error.setText(shown(message))

    def reveal_input(self, previous, current):
        if current is None or not self.record_scroll.widget().isAncestorOf(current):
            return
        # Validation can also expand the message area below this form.
        QTimer.singleShot(0,current,lambda: self.record_scroll.ensureWidgetVisible(current,4,12)
                          if current.hasFocus() else None)

    def fit_caption(self, caption):
        natural = caption.fontMetrics().horizontalAdvance(caption.text()) + 3
        width = min(natural, max(86, self.width()-244))
        caption.setWordWrap(natural > width)
        caption.setFixedWidth(width)
        caption.setMinimumHeight(caption.heightForWidth(width) if natural > width else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_target()
        for label in self.findChildren(ParameterCaption, 'design.parameterCaption'):
            self.fit_caption(label)

    def fit_target(self):
        if self.kind not in ('Objective','Constraint'):
            return
        combo=self.controls['name']
        metrics=combo.lineEdit().fontMetrics()
        longest=max((metrics.horizontalAdvance(combo.itemText(i))
                     for i in range(combo.count())), default=0)
        # Let only the long row span both columns when a prefix would clip.
        self.form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        combo.setMinimumWidth(min(longest+48, max(0,self.width()-48)))
        if self.width()<367:
            QTimer.singleShot(0,self.fit_record)

    def fit_record(self, *_):
        # Keep ordinary dialogs tall enough for the full form where it fits.
        width=max(180,self.width()-32)
        height=max(self.form.minimumSize().height(),self.form.heightForWidth(width))
        available=self.screen().availableGeometry().height()-80
        note=getattr(self,'guidance',None)
        lines=max(0,note.heightForWidth(width)) if note is not None and not note.isHidden() else 0
        target=min(available,height+110+lines)
        if self.kind in ('Objective','Constraint') and self.width()<367:
            target=min(available,height+145+max(0,self.gradient_notice.heightForWidth(width)))
        if target>self.height():
            self.resize(self.width(),target)

    def update_gradient_notice(self,text):
        info=self.gradient_restrictions.get(text.strip())
        self.gradient_notice.setText(shown(info['message'] if info else ''))
        self.gradient_notice.setVisible(bool(info))
        if info and self.width()<367:
            QTimer.singleShot(0,self.fit_record)

    def update_fields(self,*_):
        self.side=self.controls['side'].currentText() if 'side' in self.controls else None
        for key,field in self.controls.items():
            self.form.setRowVisible(field,key=='side' or key in fields_for(self.kind,self.side))

        if self.kind in ('Objective','Constraint'):
            data=self.host.session.design_targets(self.kind,self.side or 'optimizer',self.host.scope.currentData())
            combo=self.controls['name']
            previous=combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(data['names'])
            combo.setCurrentIndex(combo.findText(previous))
            combo.setEditText(previous)
            combo.setToolTip(data['guidance'])
            combo.blockSignals(False)
            self.gradient_restrictions={**data['gradient_restrictions'],**data['unavailable']}
            self.update_gradient_notice(previous)
            self.fit_target()
        if self.kind=='DesignVariable':
            combo=self.controls['kind']
            previous=combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(variable_schema(self.side)['kinds'])
            combo.setEditText(previous)
            combo.blockSignals(False)
            self.refresh_parameters()

    @staticmethod
    def numeric(text):
        # Validate on submit. Filtering keystrokes can turn a decimal comma into a different number.
        return bool(re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?',
                                 str(text).strip())) and math.isfinite(float(text))

    def entries(self):
        return [box.text().strip() for box in self.parts]

    def tab_sequence(self):
        # Marker rows and parameter boxes can be created after OK and Cancel.
        markers=self.controls['markers']
        fields=[markers]
        for box in markers.rows:
            fields.append(box)
            fields.extend(box.parentWidget().findChildren(QPushButton))
        fields.extend(self.parts)
        fields.extend(self.amounts if self.side=='solver' else [self.controls['scale']])
        fields.extend(self.dialog_buttons.button(role) for role in (QDialogButtonBox.Ok,QDialogButtonBox.Cancel))
        for left,right in zip(fields,fields[1:]):
            QWidget.setTabOrder(left,right)

    def refresh_parameters(self):
        if self.current_kind:
            self.drafts[self.current_kind]=[box.text() for box in self.parts]
            self.draft_errors[self.current_kind]=[box.accessibleDescription() for box in self.parts]
        if hasattr(self,'error'):
            for box in [*self.parts,*self.amounts,self.controls['scale']]:
                if box.accessibleDescription() and self.error.text()==box.accessibleDescription():
                    self.error.clear()
        if getattr(self,'pair',None) is not None:
            self.form.removeRow(self.pair)
            self.pair=None
        else:
            for box in self.parts:
                self.form.removeRow(box)
        self.parts=[]
        self.captions=[]
        self.limited=None
        self.current_kind=None
        self.trailing=[]
        self.form.setRowVisible(self.amount_row,False)
        name=self.controls['kind'].currentText().strip()
        if name not in variable_schema(self.side)['kinds']:
            self.guidance.setText('Choose a design variable to see its parameters.')
            self.guidance.show()
            if hasattr(self,'dialog_buttons'):
                self.tab_sequence()
            return
        self.current_kind=(self.side,name)
        self.ffd_system=self.host.session.case.get('FFD_COORD_SYSTEM',self.host.scope.currentData()).value or 'CARTESIAN'
        previous=self.old.get('params') if name==self.old.get('kind') else ()
        values=self.drafts.get(self.current_kind,previous or ())
        parts=rename(name,variable_schema(self.side,name)['parameters'],self.ffd_system)
        self.trailing=list(previous[len(parts):])
        if len(parts)==2:
            self.pair=QWidget()
            self.pair.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Maximum)
            row=BoxGrid(self.pair)
            row.setContentsMargins(0,0,0,0)
            row.setHorizontalSpacing(8)
            self.form.insertRow(self.part_row,'Parameters',self.pair)
        for i,part in enumerate(parts):
            value=values[i] if i<len(values) else ''
            label=part['label']
            if part['name']=='surface':
                label='Surface (0 lower, 1 upper)'
                if value in (0,1):
                    value=int(value)
            box=QLineEdit(str(value))
            box.setPlaceholderText(part['name'])
            box.setAccessibleName(label)
            box.setToolTip(label)
            box.textChanged.connect(self.read_parameters)
            box.textChanged.connect(self.clear_parameter_error)
            box.setObjectName('design.'+part['name'])
            box.setProperty('parameterType',part['type'])
            if len(parts)!=2:
                display=label
                if name in ('FFD_CONTROL_POINT','FFD_CONTROL_POINT_2D'):
                    display=display.replace('Control point index','Index').replace('Displacement','Direction')
                caption=ParameterCaption(display)
                caption.setObjectName('design.parameterCaption')
                self.fit_caption(caption)
                caption.setToolTip(label)
                caption.setBuddy(box)
                self.captions.append((caption,display))
                self.form.insertRow(self.part_row+i,caption,box)
            self.parts.append(box)
        if len(parts)==2:
            labels=[box.accessibleName() for box in self.parts]
            row.place(self.parts,labels)
            self.captions=list(zip(row.captions,labels))
        if hasattr(self,'dialog_buttons'):
            self.tab_sequence()
            for box,message in zip(self.parts,self.draft_errors.get(self.current_kind,())):
                if message:
                    box.setAccessibleDescription(message)
                    box.setToolTip(message)
        self.read_parameters()
        if hasattr(self,'error'):
            active=self.amounts if self.side=='solver' else [self.controls['scale']]
            for box in [*self.parts,*active]:
                if box.accessibleDescription() and not self.error.text():
                    self.error.setText(box.accessibleDescription())
            self.fit_record()
            QTimer.singleShot(0,self,self.fit_record)        # the new rows count once Qt shows them

    def clear_parameter_error(self):
        box=self.sender()
        if box.accessibleDescription():
            if self.error.text()==box.accessibleDescription():
                self.error.clear()
            box.setAccessibleDescription('')
            box.setToolTip(box.accessibleName())

    @staticmethod
    def parameter_error(box,message):
        box.setAccessibleDescription(message)
        box.setToolTip(message)
        box.setFocus()
        raise ValueError(message)

    def read_parameters(self):
        data=variable_schema(*self.current_kind,self.entries())
        note=data.get('warning','')
        self.count=data.get('value_count',0)
        self.refresh_values()
        if 'zero_direction_count' in data:
            note=f"A zero direction uses {data['zero_direction_count']} values. Other directions use one."
            if self.side=='optimizer' and self.count:
                note=('The optimizer varies one amplitude along this direction.' if self.count==1 else
                      f'The optimizer varies {self.count} components independently because the direction is zero.')
        if self.trailing:
            note+=f' Keeping {len(self.trailing)} additional imported values. Review them in the configuration editor.'
        note=' '.join(filter(None,(note.strip(),self.show_limits())))
        self.guidance.setText(shown(note))
        self.guidance.setVisible(bool(note))

    def limits(self):
        """The schema with the point numbers of the FFD boxes, and the problem of the entered values."""
        values=[float(text) if box.property('parameterType')=='number' and text and self.numeric(text) else text
                for box,text in zip(self.parts,self.entries())]
        return self.host.session.design_variables(*self.current_kind,values,self.host.scope.currentData())

    def show_limits(self):
        """Put the index range of the named box in the captions and mark the box that is outside it."""
        data=self.limits()
        for (caption,text),part in zip(self.captions,data['parameters']):
            text+=f" (0 to {part['high']})" if 'high' in part else ''
            if caption.text()!=text:
                caption.setText(text)
                if caption.objectName()=='design.parameterCaption':
                    self.fit_caption(caption)
                    caption.setToolTip(text+('. -1 selects all points.' if part.get('all_points') else ''))
        note=data.get('boxes_notice','')
        if not hasattr(self,'error'):
            return note                          # the dialog is still being built
        if self.limited is not None:
            box,message=self.limited
            self.limited=None
            setOwnStyle(box,'')
            if box.accessibleDescription()==message:
                box.setAccessibleDescription('')
                box.setToolTip(box.accessibleName())
            if self.error.text()==message:
                self.error.clear()
        problem=data.get('problem')
        if problem and problem['parameter']<len(self.parts):
            box,message=self.parts[problem['parameter']],problem['message']
            hard=problem['kind']=='hard'
            box.setStyleSheet('border: 1px solid '+('#d9534f' if hard else '#f0ad4e'))
            box.setAccessibleDescription(message)
            box.setToolTip(message)
            self.limited=(box,message)
            if hard:
                self.error.setText(shown(message))
            else:
                note=' '.join(filter(None,(note,message)))
        return note

    def refresh_values(self):
        if not self.current_kind or self.side!='solver':
            return
        self.form.setRowVisible(self.amount_row,True)
        names=movement(self.current_kind[1],self.ffd_system)
        names+=movement('FFD_CONTROL_POINT',self.ffd_system)[len(names):]       # a box left from a kind with three values
        vector=self.count==3 and self.ffd_system=='CARTESIAN'                   # one label with the unit for X, Y and Z
        self.form.labelForField(self.amount_row).setText('Value (mesh units)' if vector else 'Value')
        for i,(box,caption) in enumerate(zip(self.amounts,self.amount_labels)):
            used=i<self.count
            show=used or bool(box.text().strip())
            component=names[i]
            if not used:
                component='Unused '+component
            elif self.count==1:
                component=''
            elif self.ffd_system=='CARTESIAN':
                component+=' (mesh units)'
            name=('Value '+component).strip() if used else component
            if name!=box.accessibleName():
                if box.accessibleDescription() and hasattr(self,'error') and self.error.text()==box.accessibleDescription():
                    self.error.clear()
                box.setAccessibleDescription('')
                box.setAccessibleName(name)
                box.setToolTip(name)
            self.amount_row.layout().setColumnStretch(i,int(show))
            box.setVisible(show)
            caption.setText(names[i] if vector else component)
            caption.setVisible(show and bool(component))

    def components(self,key):
        if key=='markers':
            return self.controls[key].values()
        if key=='value':
            for box in self.amounts[self.count:]:
                if box.text().strip():
                    self.parameter_error(box,'Clear '+box.accessibleName()+' or restore the previous direction.')
            active=self.amounts[:self.count]
            if not any(box.text().strip() for box in active):
                return None
            for box in active:
                if not self.numeric(box.text()):
                    self.parameter_error(box,'Enter one finite number for '+box.accessibleName()+'.')
            return [float(box.text()) for box in active]
        result=[]
        for box,text in zip(self.parts,self.entries()):
            if text is None or text=='' or (box.property('parameterType')=='number' and not self.numeric(text)):
                self.parameter_error(box,'Check '+box.accessibleName()+'. Enter one value per field and use a decimal point.')
            if box.objectName()=='design.surface' and float(text) not in (0,1):
                self.parameter_error(box,'Enter 0 for the lower surface or 1 for the upper surface.')
            if box.property('parameterType')=='text':
                if ',' in text or len(text.split())!=1:
                    self.parameter_error(box,'Enter one box tag.')
                result.append(text)
            else:
                result.append(float(text))
        return result+self.trailing

    def commit(self):
        try:
            fields={}
            if self.side and self.index is None:
                fields['side']=self.side
            if self.kind=='FFDBox':
                from .desktop_ffd import ComponentError
                try:
                    values=self.box.values()
                except ComponentError as exc:
                    self.parameter_error(exc.field,str(exc))
                fields.update({k:v for k,v in values.items() if v!=(self.old.get(k) or [])[:24]})     # SU2 reads 24
            if self.kind in ('Objective','Constraint'):
                name=self.controls['name']
                text=name.currentText().strip()
                if name.findText(text)<0 and (not text or text!=self.old.get('name')):
                    self.parameter_error(name,'Choose an available SU2 name for this record.')
                if self.side!='solver':
                    op=self.controls['op']
                    target=self.controls['value']
                    if not op.currentText() and (self.kind=='Constraint' or target.text().strip()):
                        self.parameter_error(op,'Choose <, = or > for the target value.')
                    if op.currentText() and not target.text().strip():
                        self.parameter_error(target,'Enter the target value for this comparison.')
            for k in fields_for(self.kind,self.side):
                if self.kind=='FFDBox' and k in ('coords','degree'):
                    continue
                if self.kind=='DesignVariable' and k in ('markers','params','value'):
                    value=self.components(k)
                    if value!=self.old.get(k) or (k=='params' and 'kind' in fields):
                        fields[k]=value
                        problem=self.limits().get('problem') if k=='params' else None
                        if problem and problem['kind']=='hard' and problem['parameter']<len(self.parts):
                            self.parameter_error(self.parts[problem['parameter']],problem['message'])
                    continue
                field=self.controls[k]
                text=(field.currentText() if isinstance(field,QComboBox) else field.text()).strip()
                if k in ('scale','weight','value') and text and not self.numeric(text):
                    self.parameter_error(field,k.title()+' needs one finite number.')
                if k=='kind':
                    variable_schema(self.side,text)
                if text!=fmt(self.old.get(k)):
                    fields[k]=parse(self.kind,k,text) if text else None
            if fields or self.index is None:
                self.host.session.put(self.kind,fields,self.index,self.host.scope.currentData())
                self.host.reload()
            self.accept()
        except Exception as exc:
            self.error.setText(shown(exc))

class Records(QWidget):
    def __init__(self,session,kind,can_edit=None):
        super().__init__()
        self.can_edit=can_edit or (lambda:True)
        self.session=session
        self.kind=kind
        layout=QVBoxLayout(self)
        self.scope=QComboBox()
        self.scope.addItem('Master','master')
        for ident,name in session.zones().items():
            self.scope.addItem(name,ident)
        self.scope.setVisible(self.scope.count()>1)
        self.scope.activated.connect(self.reload)
        layout.addWidget(self.scope)
        self.table=QTableWidget()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.cellDoubleClicked.connect(lambda *_:self.edit())
        keys=TABLES[kind][1]
        self.table.setColumnCount(len(keys))
        self.table.setHorizontalHeaderLabels([LABELS.get(k,k.title()) for k in keys])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        row=QHBoxLayout()
        for label,callback in [('Add…',self.add_record),('Edit…',self.edit),('Remove…',self.remove)]:
            button=QPushButton(label)
            button.clicked.connect(callback)
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)
        self.reload()

    def add_record(self):
        if self.can_edit():
            RecordDialog(self,self.kind).exec()

    def edit(self):
        index=self.table.currentRow()
        if index>=0 and self.can_edit():
            RecordDialog(self,self.kind,index).exec()

    def remove(self):
        index=self.table.currentRow()
        if index>=0 and self.can_edit() and QMessageBox.question(self,'Remove record',f'Remove row {index+1} from the SU2 document?',
                                             QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            try:
                self.session.delete(self.kind,index,self.scope.currentData(),True)
                self.reload()
            except Exception as exc:
                QMessageBox.warning(self,'Remove record',shown(exc))

    def reload(self,*_):
        self.records=self.session.objects(self.kind,self.scope.currentData())
        self.table.setRowCount(len(self.records))
        for row,record in enumerate(self.records):
            problem=self.problem(record['fields']) if self.kind=='DesignVariable' else ''
            for col,key in enumerate(TABLES[self.kind][1]):
                value=fmt(record['fields'].get(key))
                item=QTableWidgetItem(value)
                item.setToolTip(value)
                if problem and key=='params':
                    item.setIcon(self.style().standardIcon(QStyle.SP_MessageBoxWarning))
                    item.setToolTip(value+'\n'+problem)
                self.table.setItem(row,col,item)

    def problem(self,fields):
        """Why a stored design variable does not fit SU2 or the FFD boxes the run uses."""
        from .value_ranges import design_problem
        found=design_problem(self.session.case,self.scope.currentData(),str(fields.get('kind')),
                             tuple(fields.get('params') or ()),fields.get('side')=='optimizer')
        return found[1] if found else ''

class Package(QWidget):
    def __init__(self,doc):
        super().__init__()
        self.doc=doc
        layout=QVBoxLayout(self)
        form=QFormLayout()
        layout.addLayout(form)
        self.mode=QComboBox()
        self.mode.addItems(MODES)
        self.ranks=QSpinBox()
        self.ranks.setRange(1,100000)
        from .run_control import project_ranks
        self.ranks.setValue(project_ranks())
        self.gradient=QComboBox()
        self.gradient.addItems(GRADIENTS)
        self.followed=self.stored_gradient()
        self.gradient.setCurrentText(self.followed)
        self.optimizer=QComboBox()
        self.optimizer.addItems(OPTIMIZERS)
        self.mode.currentTextChanged.connect(lambda mode:self.options(mode))
        from .component_inputs import ExtraFiles
        self.extras=ExtraFiles()
        self.launcher=QComboBox()
        self.launcher.addItems(['Automatic','mpirun','mpiexec'])
        self.launcher.setToolTip('Automatic uses mpirun, then mpiexec. The run stops if the chosen one is not installed.')
        self.threads=QSpinBox()
        self.threads.setRange(0,1024)
        self.threads.setSpecialValueText('SU2 default')
        self.threads.setToolTip('More than one thread needs an SU2 build with OpenMP. The run stops otherwise.')
        self.oversubscribe=QCheckBox('Allow more ranks than cores (Open MPI)')
        for label,field in [('Workflow',self.mode),('MPI ranks',self.ranks),('MPI launcher',self.launcher),
                            ('',self.oversubscribe),('Threads per rank',self.threads),('Gradient',self.gradient),
                            ('Optimizer',self.optimizer),('Additional files',self.extras)]:
            form.addRow(label,field)
        self.form=form
        self.ranks.valueChanged.connect(self.rank_options)
        self.rank_options()
        self.guidance=QLabel(wordWrap=True)
        self.guidance.setTextFormat(Qt.PlainText)
        layout.addWidget(self.guidance)
        for field in (self.gradient,self.optimizer):
            field.currentTextChanged.connect(lambda _:self.options(self.mode.currentText()))
        self.options(self.mode.currentText())
        self.report=QPlainTextEdit(readOnly=True)
        self.report.setMinimumHeight(2*self.report.fontMetrics().lineSpacing()+18)
        layout.setSpacing(4)
        form.setVerticalSpacing(5)
        layout.addWidget(self.report)
        row=QHBoxLayout()
        for title,callback in [('Review inputs',self.review),('Create solver package…',self.export)]:
            button=QPushButton(title)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        launch=QPushButton('Run locally')
        launch.clicked.connect(self.launch)
        row.addWidget(launch)

    def launch(self):
        if not self.review():
            return
        from .desktop_run import invoke
        initial=Path(self.doc.session.case.path or '.').resolve().parent
        geometry=getattr(self.doc.window,'su2_geometry',None)
        if geometry and geometry[2].is_file():
            initial=geometry[2].parent
        root=QFileDialog.getExistingDirectory(self,'Case input folder',str(input_folder.initial(self.doc.window,initial)))
        if root and invoke(self,source=root,chosen=True,**self.launch_params()):
            self.report.appendPlainText('SU2 job started. Follow the project console.')

    def options(self,mode):
        for field in (self.gradient,self.optimizer):
            self.form.setRowVisible(field,mode=='optimization')
        self.guidance.setVisible(mode in ('optimization','deformation','adjoint'))
        if mode=='adjoint':
            self.guidance.setText('An adjoint run starts from a finished direct run. MATH_PROBLEM selects SU2_CFD_AD for '
                                  'DISCRETE_ADJOINT and SU2_CFD for CONTINUOUS_ADJOINT. '
                                  'The case input folder must hold the solution files named by SOLUTION_FILENAME. Review lists them.')
        elif mode=='deformation':
            self.guidance.setText('SU2_DEF writes a separate mesh. Check DV_VALUE and OPT_RELAX_FACTOR. Set MESH_OUT_FILENAME to a new .su2 file. Review the result in Case Tools.')
        else:
            self.guidance.setText(shown(method_guidance(self.optimizer.currentText(),self.gradient.currentText(),
                                                  self.doc.session.case if mode=='optimization' else None)))
        if hasattr(self,'report'):
            self.report.clear()

    def rank_options(self,*_):
        for field in (self.launcher,self.oversubscribe):
            self.form.setRowVisible(field,self.ranks.value()>1)

    def stored_gradient(self):
        return self.doc.session.case.get('GRADIENT_METHOD').raw or GRADIENTS[0]

    def follow_gradient(self):
        """Take a new GRADIENT_METHOD, unless another gradient was chosen here."""
        stored=self.stored_gradient()
        if stored!=self.followed:
            if self.gradient.currentText()==self.followed:
                self.gradient.setCurrentText(stored)
            self.followed=stored

    def params(self):
        return dict(mode=self.mode.currentText(),ranks=self.ranks.value(),gradient=self.gradient.currentText(),
                    optimizer=self.optimizer.currentText(),extras=self.extras.values())

    def launch_params(self):
        options={}
        if self.threads.value():
            options['threads']=self.threads.value()
        if self.ranks.value()>1:
            if self.launcher.currentIndex():
                options['launcher']=self.launcher.currentText()
            if self.oversubscribe.isChecked():
                options['oversubscribe']=True
        return dict(self.params(),launch=options)

    def review(self):
        try:
            from .desktop_zone_meshes import preflight
            self.doc.current()
            self.follow_gradient()
            if self.mode.currentText()=='optimization':
                self.options('optimization')
            report=preflight(self.doc.window,**self.params())
            lines=['WSL or native Linux · SU2 8.6.0 · offline review',' '.join(report['argv']),'','Required inputs']
            embedded={item['filename']:item['zone'] for item in report.get('zone_files',[])}
            lines.extend(f'{name} · embedded {embedded[name]}' if name in embedded else name
                         for name in report['inputs'])
            if report['errors']:
                lines[1:1]=['Error · '+e for e in report['errors']]
            if 'targets' in report:
                from .design_targets import review_lines
                lines.extend(review_lines(report['targets']))
            if settings:=report.get('slsqp'):
                lines.extend(['','SLSQP after scaling',f"Lower bound   {settings['lower']:.12g}",
                              f"Upper bound   {settings['upper']:.12g}",
                              f"Requested accuracy   {settings['accuracy']:.12g}",''])
            folder=input_folder.folder(self.doc.window)
            absent=[name for name,reasons in report['inputs'].items() if folder is not None and name not in embedded and
                    'master mesh' not in reasons and not input_folder.has(folder,name)]
            if absent:
                lines.extend(['',f"Missing in {folder} · {', '.join(absent)}",''])
            lines.extend('Warning · '+w for w in report['warnings'])
            self.report.setPlainText(shown('\n'.join(lines)))
            return not report['errors']
        except Exception as exc:
            self.report.setPlainText(shown(exc))
            return False

    def export(self):
        if not self.review():
            return
        initial=Path(self.doc.session.case.path or '.').resolve().parent
        window=self.doc.window
        if getattr(window,'su2_handoff',None) and getattr(window,'su2_geometry',None):
            initial=window.su2_geometry[2].parent
        root=QFileDialog.getExistingDirectory(self,'Case input folder',str(input_folder.initial(window,initial)))
        if not root:
            return
        path,_=QFileDialog.getSaveFileName(self,'New solver package','su2-case.zip','Zip (*.zip)')
        if path:
            try:
                from .desktop_transform import solver_mesh
                from .staging import export
                export(self.doc.session,path,root,active_mesh=solver_mesh(window,self.doc.session.case,root,True),**self.launch_params())
                input_folder.remember(self.doc.session.case,root,chosen=True)
                self.report.appendPlainText('\nCreated '+path)
            except FileNotFoundError as exc:
                try:
                    name=Path(exc.filename).relative_to(Path(root).resolve()).as_posix()
                except (TypeError,ValueError):
                    name=''
                self.report.appendPlainText(shown(f'Missing case input {name}. Looked in {root}. No package was created.'
                                            if name not in ('','.') else str(exc)))
            except Exception as exc:
                self.report.appendPlainText(shown(exc))

class DesignDialog(QDialog):
    def __init__(self,window):
        super().__init__(window)
        self.setWindowTitle('SU2 design and solver package')
        self.resize(880,610)
        self.doc=window.su2_document
        # Serializing a pending design field here can prevent reopening the
        # only form where the user can correct it.
        pages=self.doc.session.nav.section('design').pages
        page_for={entry.key:page.id for page in pages for panel in page.panels
                  for group in panel.groups for entry in group.items}
        resume=next(((scope,key) for scope,key in self.doc.pending if key in page_for),None)
        session=self.doc.session if resume else self.doc.current()
        layout=QVBoxLayout(self)
        self.tabs=QTabWidget()
        # A fixed minimum derived from the full tab titles prevents the
        # native compact-label controller from ever seeing a narrow width.
        self.tabs.setMinimumWidth(560)
        layout.addWidget(self.tabs)
        self.records={}
        for kind,(name,_) in TABLES.items():
            self.records[kind]=Records(session,kind,self.can_edit_records)
            self.tabs.addTab(self.records[kind],name)
        scroll=QScrollArea(widgetResizable=True)
        body=QWidget()
        column=QVBoxLayout(body)
        groups={}
        for page in pages:
            if not page.panels:
                continue
            from .desktop_fields import ParameterGroup
            group=ParameterGroup(body,self.doc,page.id)
            groups[page.id]=group
            group._title=page.title
            group._elideTitle()
            column.addWidget(group)
        column.addStretch()
        scroll.setWidget(body)
        self.tabs.addTab(scroll,'Design settings')
        self.package=Package(self.doc)
        self.tabs.addTab(self.package,'Solver package')
        from .desktop_tables import Tables
        self.results=Tables(window)
        self.tabs.addTab(self.results,'Run tables')
        from su2flow_ui.view.widgets.layout_sizing import configure_responsive_tabs
        labels = ['Objectives', 'Constraints', 'Variables', 'FFD boxes', 'Settings', 'Package', 'Tables']
        controller = configure_responsive_tabs(self.tabs, labels)
        # Include the bold active title and the original themed tab margins.
        controller._HORIZONTAL_CHROME = 16
        self.tabs.currentChanged.connect(self.reload)
        self.status=QLabel('Record changes apply to the open document. Save the configuration separately.',wordWrap=True)
        layout.addWidget(self.status)
        row=QHBoxLayout()
        for title,callback in [('Undo',lambda:self.history(False)),('Redo',lambda:self.history(True)),
                               ('Save configuration as…',self.doc.save_dialog),('Close',self.accept)]:
            button=QPushButton(title)
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        if resume:
            scope,key=resume
            self.tabs.setCurrentWidget(scroll)
            group=groups[page_for[key]]
            group.setCollapsed(False)
            index=group.scope.findData(scope)
            if index>=0 and group.scope.currentIndex()!=index:
                group.scope.setCurrentIndex(index)
                group.reload()
            self.status.setText('Review pending design edits. Apply or revert them before editing records.')
            target=group.container.findChild(QWidget,'su2_'+key)
            if target is not None:
                QTimer.singleShot(0,target,lambda:scroll.ensureWidgetVisible(target))

    def can_edit_records(self):
        if self.doc.pending:
            self.status.setText('Apply or revert pending SU2 edits in Design settings before editing records.')
            return False
        self.status.setText('Record changes apply to the open document. Save the configuration separately.')
        return True

    def reload(self,*_):
        widget=self.tabs.currentWidget()
        if isinstance(widget,Records):
            widget.reload()
        elif widget is self.results:
            self.results.latest()
        elif widget is self.package:
            self.package.review()
        else:
            self.doc.refresh()

    def history(self,redo):
        try:
            step_history(self.doc,redo)
            self.reload()
            self.status.setText('Redone' if redo else 'Undone')
        except Exception as exc:
            self.status.setText(shown(exc))

def step_history(doc,redo=False):
    """Take back or repeat one applied SU2 edit and bring the shared widgets in line."""
    from .desktop_config import apply_widgets,decode
    if doc.pending:
        raise ValueError('Apply pending SU2 edits before changing history.')
    doc.sync()                                  # a choice that still waits is an edit of its own
    doc.session.history(redo)
    state=decode(doc.session.case)
    if state!=doc.bound:
        apply_widgets(doc.window,state)
        doc.bound=state
    doc.refresh()

def loaded_mesh(window):
    """File name and text of the mesh loaded in the window, or None."""
    import su2_results
    raw=getattr(window,'su2_raw_mesh',None)
    return (window.su2_geometry[2].name,raw) if raw is not None and su2_results.active(window) else None


def install(cls):
    init=cls.__init__
    def setup(window):
        init(window)
        ffd_boxes.loaded_mesh=lambda:loaded_mesh(window)
        from . import loaded_mesh as checks
        checks.current=lambda:checks.of(window)
        def step(redo):
            try:
                step_history(window.su2_document,redo)
            except Exception as exc:
                QMessageBox.warning(window,'SU2 configuration',shown(exc))
        menu=window._ui.menuCaseTools
        undo=menu.addAction('Undo SU2 edit',lambda:step(False))
        redo=menu.addAction('Redo SU2 edit',lambda:step(True))
        def update():
            try:
                window.su2_document.sync()
            except ValueError:
                pass                            # Undo itself shows the reason
            session=window.su2_document.session
            undo.setEnabled(bool(session and session.undo_stack))
            redo.setEnabled(bool(session and session.redo_stack))
        menu.aboutToShow.connect(update)
        def show():
            try:
                dialog=DesignDialog(window)
                dialog.exec()
                dialog.deleteLater()
                window.su2_document.refresh()
            except Exception as exc:
                QMessageBox.warning(window,'SU2 design',shown(exc))
        window._ui.menuCaseTools.addAction('SU2 design and solver package…',show)
    cls.__init__=setup
