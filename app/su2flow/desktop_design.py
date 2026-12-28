"""Lists and forms of the design records, and undo of SU2 edits."""
import math
import re
from PySide6.QtCore import QRect,Qt,QTimer,Signal
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QGridLayout,
    QScrollArea,QWidget,QTableWidget,QTableWidgetItem,QAbstractItemView,QPushButton,
    QComboBox,QLabel,QLineEdit,QMessageBox,
    QDialogButtonBox,QHeaderView,QSizePolicy,QApplication,QStyle,QFileDialog)
from .boundary_names import shown
from .box_captions import BoxCaption,BoxGrid
from .design_variables import movement,rename,schema as variable_schema,summary,unchanged_value,value_label,whole
from . import ffd_boxes,target_names
from .setting_combo import SearchCombo
from .own_style import setOwnStyle
from su2flow_ui.view.widgets.screen_of import screenOf

TABLES={
    'Objective':('Objectives',('side','name','weight','scale','op','value')),
    'Constraint':('Constraints',('name','op','value','scale')),
    'DesignVariable':('Design variables',('side','kind','markers','params','value','scale')),
    'FFDBox':('FFD boxes',('tag','coords','degree')),
}
LABELS={'side':'Used for','tag':'Box name','op':'Operator','coords':'Coordinates','params':'Parameters','markers':'Boundaries'}
ONE={'Objective':'Objective','Constraint':'Constraint','DesignVariable':'Design Variable','FFDBox':'FFD Box'}


def side_choices(kind):
    """(words, side) of the runs that can use a record."""
    other='Mesh deformation and gradient runs' if kind=='DesignVariable' else 'Single adjoint run'
    return [('Optimization run','optimizer'),(other,'solver')]

def fmt(value):
    if value is None:
        return ''
    if isinstance(value,(list,tuple)):
        return ', '.join(map(str,value))
    return str(value)

def fields_for(kind,side):
    if side=='both':
        return tuple(dict.fromkeys((*fields_for(kind,'solver'),*fields_for(kind,'optimizer'))))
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

    def __init__(self,names,spec,known=()):
        super().__init__()
        self.spec=spec
        self.known=dict.fromkeys(known,'')          # the boundaries of the loaded mesh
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
        from .name_picker import offer
        offer(box,self.known,'Choose a boundary of the mesh',more=lambda names:[self.append(x) for x in names])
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
        from .name_picker import unknown
        box=self.sender()
        self.feedback(box,unknown(box.text(),self.known))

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
        self.setWindowTitle(('Add ' if index is None else 'Edit ')+ONE[kind])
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
                    scope=parent.scope.currentData()
                    case=parent.session.case
                    system=case.get('FFD_COORD_SYSTEM',scope).value
                    from su2flow_ui.app import app
                    from . import ffd_preview
                    window=getattr(app,'window',None)
                    unit='in' if case.get('SYSTEM_MEASUREMENTS',scope).value=='US' else 'm'
                    self.box=BoxFields(self.old,self.numeric,system,case.mesh_dimension(scope)==3,unit,
                                       ffd_preview.boundaries(window),lambda name:ffd_preview.boundary_points(window,name),
                                       design_surfaces(parent.session,scope))
                    self.drawn=ffd_preview.Preview(window)
                    self.finished.connect(lambda _:self.drawn.clear())
                    for cell in self.box.points+self.box.degrees:
                        cell.textChanged.connect(self.draw_box)
                    self.box.dimension.currentIndexChanged.connect(self.draw_box)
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
                from .page_hints import mesh_markers
                field=MarkerInputs(self.old.get('markers'),parent.session.case.table.get('DV_MARKER'),
                                   mesh_markers(parent.session,'master'))
                field.feedbackChanged.connect(self.marker_feedback)
            elif key=='side':
                field=QComboBox()
                field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                field.setMinimumContentsLength(10)
                for words,side in side_choices(kind)+([('Both','both')] if index is None else []):
                    field.addItem(words,side)
                if value:
                    field.setCurrentIndex(field.findData(value))
                    field.setEnabled(False)
                field.currentIndexChanged.connect(self.update_fields)
            elif key in ('name','op') and kind in ('Objective','Constraint'):
                field=SearchCombo() if key=='name' else QComboBox()
                field.setObjectName('design.'+key)
                field.setAccessibleName(LABELS.get(key,key.title()))
                field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                field.setMinimumContentsLength(10)
                if key=='name':
                    field.setEditText(value)
                    field.lineEdit().setPlaceholderText('Search by name')
                    field.editTextChanged.connect(self.clear_parameter_error)
                else:
                    field.addItems(['','<','=','>'])
                    field.setCurrentText(value)
                    field.currentTextChanged.connect(self.clear_parameter_error)
                    field.setToolTip('Choose <, = or > for a target.' if kind=='Constraint'
                                     else 'Leave blank for an ordinary objective. Choose a comparison for a penalty.')
            elif key=='kind':
                field=SearchCombo()
                field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                field.setMinimumContentsLength(8)
                field.setEditText(value)
            else:
                if key=='scale' and kind=='DesignVariable' and index is None:
                    value='1.0'                         # the optimizer needs one
                field=QLineEdit(value)
                if key in ('scale','weight','value'):
                    field.setAccessibleName(key.title())
                    field.textChanged.connect(self.clear_parameter_error)
                field.setPlaceholderText({
                    'op':'Comparison operator','kind':'Example  HICKS_HENNE','name':'Example  DRAG','weight':'1'}.get(key,''))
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
            name.editTextChanged.connect(lambda _:notice.setVisible(name.currentText()==OBJECTIVE))
            self.gradient_notice=QLabel(wordWrap=True)
            self.gradient_notice.setObjectName('design.gradientNotice')
            layout.addWidget(self.gradient_notice)
            name.editTextChanged.connect(lambda _:self.update_gradient_notice(name.currentText()))

        if kind=='FFDBox':
            self.align_boxes()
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
            self.draw_box()

    def align_boxes(self):
        """The box name stands in one column with the boxes below it, which have their own grid."""
        label=self.form.labelForField(self.controls['tag'])
        grid=self.box.layout()
        width=max(w.sizeHint().width() for w in [label,*(grid.itemAtPosition(row,0).widget()
                  for row in range(grid.rowCount()) if grid.itemAtPosition(row,0) is not None
                  and grid.itemAtPosition(row,0).widget() is not None and grid.itemAtPosition(row,0).widget() is not self.box.note)])
        label.setMinimumWidth(width)
        grid.setColumnMinimumWidth(0,width)
        grid.setHorizontalSpacing(self.form.horizontalSpacing())

    def draw_box(self,*_):
        """The box in the view, as soon as every box has a number."""
        try:
            values=self.box.values()
        except ValueError:
            self.drawn.clear()
            return
        self.drawn.show(values['coords'],values['degree'],self.box.dimension.currentIndex()==0)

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
        # A form that scrolls has its scroll bar beside the row.
        edges=self.form.contentsMargins()
        room=self.width()-48-edges.left()-edges.right()-self.record_scroll.verticalScrollBar().sizeHint().width()
        width=min(longest+48, max(0,room))
        if width!=combo.minimumWidth():
            combo.setMinimumWidth(width)
            # Qt keeps the row on one line, too wide for the form, until the layout is asked again.
            QTimer.singleShot(0,self.form,self.form.invalidate)
        if self.width()<367:
            QTimer.singleShot(0,self.fit_record)

    def fit_record(self, *_):
        # Keep ordinary dialogs tall enough for the full form where it fits.
        width=max(180,self.width()-32)
        height=max(self.form.minimumSize().height(),self.form.heightForWidth(width))
        available=screenOf(self).availableGeometry().height()-80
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
        self.side=self.controls['side'].currentData() if 'side' in self.controls else None
        self.both=self.side=='both'
        for key,field in self.controls.items():
            self.form.setRowVisible(field,key=='side' or key in fields_for(self.kind,self.side))
        if self.kind=='Objective':
            for key,text in (('op','Penalty operator'),('value','Penalty value'),
                             ('weight','Weight (solver)' if self.both else 'Weight'),
                             ('scale','Scale (optimizer)' if self.both else 'Scale')):
                self.form.labelForField(self.controls[key]).setText(text)
        if self.both:
            self.side='solver'                  # the boxes of the solver; the scale of the optimizer is one more box
            self.form.setRowVisible(self.controls['scale'],True)

        if self.kind in ('Objective','Constraint'):
            data=self.host.session.design_targets(self.kind,self.side or 'optimizer',self.host.scope.currentData())
            if self.both:
                other=self.host.session.design_targets(self.kind,'optimizer',self.host.scope.currentData())
                data=dict(data,names=[name for name in data['names'] if name in other['names']],
                          gradient_restrictions=other['gradient_restrictions'],
                          unavailable={**data['unavailable'],**other['unavailable']})
            combo=self.controls['name']
            previous=combo.currentText()
            combo.blockSignals(True)
            combo.fill(data['names'],target_names.of(self.kind,(*data['names'],previous)),previous)
            combo.setCurrentIndex(combo.findData(previous))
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
            kinds=variable_schema(self.side)['kinds']
            if self.both:
                kinds=[name for name in kinds if name in variable_schema('optimizer')['kinds']]
            combo.fill(kinds,target_names.of(self.kind,(*kinds,previous)),previous)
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
        if self.both:
            fields.append(self.controls['scale'])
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
        previous=(self.old.get('params') or ()) if name==self.old.get('kind') else ()     # a file can lack DV_PARAM
        values=self.drafts.get(self.current_kind,previous or ())
        parts=rename(name,variable_schema(self.side,name)['parameters'],self.ffd_system)
        self.trailing=list(previous[len(parts):])
        self.unasked=[(i,part['fill']) for i,part in enumerate(parts) if 'fill' in part]     # always the last ones
        self.unasked_old=previous
        parts=[part for part in parts if 'fill' not in part]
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
            value=whole(part['name'],value)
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
        if self.isVisible():
            pair=getattr(self,'pair',None)
            # The form shows a new row only at its next turn. Until then the Tab key would pass over it.
            for box in self.parts:
                self.form.labelForField(pair or box).show()
                (pair or box).show()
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
        values+=self.written_unasked()
        return self.host.session.design_variables(*self.current_kind,values,self.host.scope.currentData())

    def written_unasked(self):
        """The numbers that SU2 needs and never reads: the stored one, else the scale of the variable."""
        scale=self.controls['scale'].text().strip()
        scale=float(scale) if self.numeric(scale) else 1.0
        old=self.unasked_old
        return [old[i] if i<len(old) else scale if fill=='scale' else fill for i,fill in self.unasked]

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
        one=value_label(self.current_kind[1]) if self.count==1 else 'Value'
        title=self.form.labelForField(self.amount_row)
        title.setText('Value (mesh units)' if vector else one)
        title.setWordWrap(title.fontMetrics().horizontalAdvance(title.text())>150)
        title.setMinimumWidth(130 if title.wordWrap() else 0)
        written=self.host.session.case.get('DV_VALUE',self.host.scope.currentData()).value
        for box in self.amounts:            # an empty box is written so when other variables have a value
            box.setPlaceholderText(f'{unchanged_value(self.current_kind[1]):g}' if written else '')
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
        return result+self.written_unasked()+self.trailing

    def add_both(self):
        """One record for SU2_CFD or SU2_DEF and one for the optimizer, in one step of Undo."""
        records={}
        for side in ('solver','optimizer'):
            fields=records[side]=dict(side=side)
            for k in fields_for(self.kind,side):
                if k in ('markers','params','value') and self.kind=='DesignVariable':
                    value=self.components(k)
                    if value is not None:
                        fields[k]=value
                    continue
                field=self.controls[k]
                text=(field.currentText() if isinstance(field,QComboBox) else field.text()).strip()
                if k in ('scale','weight','value') and text and not self.numeric(text):
                    self.parameter_error(field,k.title()+' needs one finite number.')
                if k=='name' and field.findData(text)<0:
                    self.parameter_error(field,'Choose a name from the list.')
                if text:
                    fields[k]=parse(self.kind,k,text)
        if self.kind=='Objective' and bool(records['optimizer'].get('op'))!=('value' in records['optimizer']):
            self.parameter_error(self.controls['op'],'Choose a comparison and enter its value, or leave both empty.')
        problem=self.limits().get('problem') if self.kind=='DesignVariable' else None
        if problem and problem['kind']=='hard' and problem['parameter']<len(self.parts):
            self.parameter_error(self.parts[problem['parameter']],problem['message'])
        if self.kind=='DesignVariable':
            self.need_optimizer()
        scope=self.host.scope.currentData()
        self.host.session.apply_plan([dict(do='add',type=self.kind,scope=scope,fields=records[side])
                                      for side in ('solver','optimizer')])
        self.host.reload()
        self.accept()
        self.host.changed()

    def need_optimizer(self):
        """A variable of the optimizer has a boundary and a scale."""
        markers=self.controls['markers']
        if not markers.values():
            box=markers.rows[0]
            markers.feedback(box,'Enter a boundary under Boundaries.')
            box.setFocus()
            raise ValueError(box.accessibleDescription())
        if not self.controls['scale'].text().strip():
            self.parameter_error(self.controls['scale'],'Enter a number under Scale.')

    def commit(self):
        try:
            fields={}
            if self.both:
                return self.add_both()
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
                if name.findData(text)<0 and (not text or text!=self.old.get('name')):
                    self.parameter_error(name,'Choose a name from the list.')
                if self.side!='solver':
                    op=self.controls['op']
                    target=self.controls['value']
                    if not op.currentText() and (self.kind=='Constraint' or target.text().strip()):
                        self.parameter_error(op,'Choose <, = or > for the target value.')
                    if op.currentText() and not target.text().strip():
                        self.parameter_error(target,'Enter the target value for this comparison.')
            if self.kind=='DesignVariable' and self.side=='optimizer':
                self.need_optimizer()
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
                self.host.changed()
                return
            self.accept()
        except Exception as exc:
            self.error.setText(shown(exc))

# The columns of a list, for a settings column of 330 px. The tooltip of a row holds the complete record.
COLUMNS={
    'Objective':('name','target','factor'),
    'Constraint':('name','target','factor'),
    'DesignVariable':('kind','markers','params'),
    'FFDBox':('tag','layout','degree'),
}
HEADS={'factor':'Scale','kind':'Variable','tag':'Box'}
HEAD_TIPS={
    ('Objective','name'):'(solver) marks an objective of the single adjoint run. The optimization run uses the others.',
    ('Objective','factor'):'Scale of an optimizer objective, or weight of a solver objective.',
    ('Objective','target'):'Comparison and value of a penalty.',
    ('DesignVariable','kind'):'(solver) marks a variable of the mesh deformation and gradient runs. The optimization run uses the others.',
    ('DesignVariable','params'):'In the order that the solver reads. Point at a row for the name of each value.',
}
TEXT=('name','kind','markers','params','tag')           # they share the room and can take several lines
EMPTY={'Objective':'Objectives','Constraint':'Constraints','DesignVariable':'Design variables','FFDBox':'FFD boxes'}


def design_surfaces(session,scope):
    """The boundaries that an FFD box is usually drawn around: the design surfaces first, then the walls."""
    names=[name for record in session.objects('DesignVariable',scope) for name in record['fields'].get('markers') or ()]
    names+=session.case.get('DV_MARKER',scope).value or ()
    names+=[r['fields']['marker'] for r in session.objects('Boundary',scope) if 'wall' in str(r['fields']['kind'])]
    return list(dict.fromkeys(names))


def short(value):
    """A number without the digits that say nothing."""
    return f'{value:.6g}' if isinstance(value,float) else str(value)


def cell(kind,key,fields):
    """What one cell of a list shows."""
    solver=fields.get('side')=='solver'
    if key in ('name','kind'):
        text=target_names.shown(kind,fmt(fields.get(key)))
        return text+' (solver)' if solver else text
    if key=='target':
        value=fields.get('value')
        return f"{fields.get('op') or ''} {'' if value is None else short(value)}".strip()
    if key=='factor':
        value=fields.get('weight' if solver else 'scale')
        return '' if value is None else short(value)
    if key=='layout':
        return fmt(fields.get('layout')).upper()
    value=fields.get(key)
    if key=='params':
        return summary(fields)
    if key=='markers' and len(value or ())>2:
        return f'{value[0]} and {len(value)-1} more'
    if key=='degree':
        return ' × '.join(map(short,value or ()))
    return ', '.join(map(short,value)) if isinstance(value,(list,tuple)) else fmt(value)


def details(kind,fields):
    """Every value of a record, one per line, for the tooltip."""
    side=fields.get('side')
    lines=['Used for: '+dict((b,a) for a,b in side_choices(kind))[side]] if side else []
    for key in TABLES[kind][1]:
        value=fields.get(key)
        if key=='side' or value is None or value=='' or value==[]:
            continue
        if key in ('name','kind'):
            text=target_names.shown(kind,str(value))
            lines.append(text if text==value else f'{text} ({value})')
        elif key=='params':
            try:
                parts=variable_schema(side or 'optimizer',fields.get('kind'))['parameters']
            except ValueError:
                parts=[]
            names=[part['label'] for part in parts]
            lines+=[f"{names[i] if i<len(names) else 'Further value'}: {whole(parts[i]['name'],part) if i<len(parts) else part}" for i,part in enumerate(value)]
        elif key=='coords':
            lines+=[f'Corner {i//3+1}: '+', '.join(map(short,value[i:i+3])) for i in range(0,min(24,len(value)),3)]
        else:
            lines.append(LABELS.get(key,key.title())+': '+fmt(value))
    return lines


class RecordTable(QTableWidget):
    """A list that fits a narrow page: long texts take several lines, and no column is lost behind the edge."""
    ROOM=320                                            # px, a longer list scrolls

    def __init__(self,keys):
        super().__init__(0,len(keys))
        self.keys=keys
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setWordWrap(True)
        self.setMinimumWidth(0)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.horizontalHeader().setMinimumSectionSize(30)
        self.horizontalHeader().setHighlightSections(False)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignLeft|Qt.AlignVCenter)
        self.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.verticalHeader().setDefaultAlignment(Qt.AlignRight|Qt.AlignVCenter)
        self.empty=QLabel(self.viewport(),wordWrap=True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setAttribute(Qt.WA_TransparentForMouseEvents)

    def head(self,column):
        """The width that the title of a column needs."""
        return self.horizontalHeader().fontMetrics().horizontalAdvance(self.horizontalHeaderItem(column).text())+18

    def wanted(self,column):
        """The width of a column with every text on one line."""
        return max(self.sizeHintForColumn(column)+4,self.head(column))

    def tall(self,row,edge):
        """The height of a row with all lines of its texts. Qt forgets the padding of the theme and cuts the last one."""
        lines=[self.fontMetrics().boundingRect(QRect(0,0,max(20,self.columnWidth(c)-edge[row,c]),10000),
                                               Qt.TextWordWrap,self.item(row,c).text()).height()
               for c in range(self.columnCount()) if not self.isColumnHidden(c)]
        return max(lines)+12

    def fit(self):
        """Share the width: short columns get what they need, the texts share the rest."""
        room=self.viewport().width()
        columns=[c for c in range(self.columnCount()) if not self.isColumnHidden(c)]
        if room<60 or not columns:
            return
        # A row that wraps reports its wrapped width, so ask without wrapping.
        self.setWordWrap(False)
        want={c:self.wanted(c) for c in columns}
        # What a cell needs beside its text: padding and the warning sign.
        edge={(r,c):self.sizeHintForIndex(self.model().index(r,c)).width()
              -self.fontMetrics().horizontalAdvance(self.item(r,c).text()) for r in range(self.rowCount()) for c in columns}
        self.setWordWrap(True)
        width={c:want[c] for c in columns if self.keys[c] not in TEXT}
        left=[c for c in columns if c not in width]
        rest=room-sum(width.values())
        if sum(want[c] for c in left)<=rest:
            width.update({c:want[c] for c in left})
        else:
            # At least the head of each column, then room by the length of the texts.
            least={c:min(self.head(c),rest//len(left)) for c in left}
            more=rest-sum(least.values())
            need={c:max(0,want[c]-least[c]) for c in left}
            width.update({c:least[c]+more*need[c]//sum(need.values()) for c in left})
        spare=room-sum(width.values())
        if spare>0:
            width[columns[0]]+=spare
        for c in columns:
            self.setColumnWidth(c,width[c])
        for row in range(self.rowCount()):
            self.setRowHeight(row,self.tall(row,edge))
        rows=sum(self.rowHeight(r) for r in range(self.rowCount()))
        head=self.horizontalHeader().sizeHint().height()+2*self.frameWidth()
        height=head+min(self.ROOM,max(rows,64)) if self.rowCount() else head+64
        if height!=self.height() or height!=self.minimumHeight():
            self.setFixedHeight(height)
        self.empty.setGeometry(self.viewport().rect().adjusted(8,0,-8,0))
        self.empty.setVisible(not self.rowCount())

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if event.size().width()!=event.oldSize().width():
            QTimer.singleShot(0,self,self.fit)


class Records(QWidget):
    """The list of one kind of design record with Add, Edit and Remove."""
    def __init__(self,session,kind,can_edit=None,changed=None):
        super().__init__()
        self.can_edit=can_edit or (lambda:True)
        self.changed=changed or (lambda:None)           # called after a record was written or removed
        self.document=None                              # page_visits: the SU2 document keeps these values, not the page
        self.session=session
        self.kind=kind
        self.columns=COLUMNS[kind]
        layout=QVBoxLayout(self)
        self.scope=QComboBox()
        self.scope.setAccessibleName('Configuration or zone')
        self.scope.activated.connect(self.reload)
        layout.addWidget(self.scope)
        self.table=RecordTable(self.columns)
        self.table.setAccessibleName(EMPTY[kind])
        self.table.empty.setText(EMPTY[kind]+' that you add appear here.')
        self.table.cellDoubleClicked.connect(lambda *_:self.edit())
        for i,key in enumerate(self.columns):
            item=QTableWidgetItem(HEADS.get(key,LABELS.get(key,key.title())))
            item.setToolTip(HEAD_TIPS.get((kind,key),''))
            self.table.setHorizontalHeaderItem(i,item)
        layout.addWidget(self.table)
        row=QHBoxLayout()
        self.buttons=[]
        for label,callback in [('Add…',self.add_record),('Edit…',self.edit),('Remove…',self.remove)]:
            button=QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            row.addWidget(button)
            self.buttons.append(button)
        row.addStretch()
        layout.addLayout(row)
        self.copy_button=None
        if kind=='DesignVariable':
            self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
            more=QHBoxLayout()
            for label,callback,tip in [('Add Series…',self.add_series,'Add many variables from a few values'),
                    ('Copy',self.copy_rows,'Add the marked rows once more'),
                    ('Import…',self.import_file,'Add the design variables of a configuration file')]:
                button=QPushButton(label)
                button.setAutoDefault(False)
                button.setToolTip(tip)
                button.clicked.connect(callback)
                more.addWidget(button)
                if label=='Copy':
                    self.copy_button=button
            more.addStretch()
            layout.addLayout(more)
        self.mesh_list=None
        if kind=='FFDBox':
            self.mesh_title=QLabel('From the mesh (read only)',wordWrap=True)
            self.mesh_list=QComboBox()
            self.mesh_list.setObjectName('design.meshBoxes')
            self.mesh_list.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self.mesh_list.setMinimumContentsLength(8)
            self.mesh_copy=QPushButton('Copy to the project')
            self.mesh_copy.setAutoDefault(False)
            self.mesh_copy.clicked.connect(self.copy_mesh_box)
            for widget in (self.mesh_title,self.mesh_list,self.mesh_copy):
                layout.addWidget(widget)
        self.table.itemSelectionChanged.connect(self.selected)
        self.reload()

    def reload_mesh_boxes(self):
        try:
            self.from_mesh=self.session.mesh_ffd_boxes(self.scope.currentData())
        except Exception:                       # a mesh that cannot be read has no boxes to list
            self.from_mesh=[]
        self.mesh_list.clear()
        for box in self.from_mesh:
            self.mesh_list.addItem(f"{box['tag']} · {box['layout'].upper()} · degree "
                                   +' × '.join(str(n) for n in box['degree'][:2 if box['layout']=='2d' else 3]))
        for widget in (self.mesh_title,self.mesh_list,self.mesh_copy):
            widget.setVisible(bool(self.from_mesh))
        held={r['fields'].get('tag') for r in self.records}
        def state(row):
            box=self.from_mesh[row] if 0<=row<len(self.from_mesh) else None
            why=('' if box is None else 'The mesh does not hold its corners.' if not box['coords']
                 else 'The project has this box.' if box['tag'] in held else '')
            self.mesh_copy.setEnabled(box is not None and not why)
            self.mesh_copy.setToolTip(why or 'Add this box to the project, to change it')
        if getattr(self,'mesh_state',None) is not None:
            self.mesh_list.currentIndexChanged.disconnect(self.mesh_state)
        self.mesh_state=state
        self.mesh_list.currentIndexChanged.connect(state)
        state(self.mesh_list.currentIndex())

    def copy_mesh_box(self):
        row=self.mesh_list.currentIndex()
        if row<0 or not self.can_edit():
            return
        box=self.from_mesh[row]
        try:
            self.session.put(self.kind,dict(tag=box['tag'],coords=box['coords'],degree=box['degree']),None,
                             self.scope.currentData())
        except Exception as exc:
            QMessageBox.warning(self,'Copy to the project',shown(exc))
            return
        self.reload()
        self.changed()

    def add_series(self):
        if self.can_edit():
            from .series_form import SeriesDialog
            dialog=SeriesDialog(self)
            dialog.exec()
            dialog.deleteLater()

    def marked(self):
        return sorted({index.row() for index in self.table.selectionModel().selectedRows()})

    def add_steps(self,title,make):
        try:
            self.session.apply_plan(make()['steps'])
        except Exception as exc:
            QMessageBox.warning(self,title,shown(exc))
            return
        self.reload()
        self.changed()

    def copy_rows(self):
        from .design_series import copies
        rows=self.marked()
        if rows and self.can_edit():
            self.add_steps('Copy',lambda:copies([self.records[i] for i in rows],self.scope.currentData()))

    def import_file(self):
        if not self.can_edit():
            return
        path,_=QFileDialog.getOpenFileName(self,'Import design variables','','Case settings (*.cfg);;All files (*)')
        if path:
            self.import_path(path)

    def import_path(self,path):
        from pathlib import Path
        self.add_steps('Import design variables',lambda:self.session.design_import(
            Path(path).read_text(encoding='utf-8-sig',errors='replace'),self.scope.currentData()))

    def selected(self):
        on=self.table.currentRow()>=0 and bool(self.table.selectedItems())
        for button,tip in zip(self.buttons[1:],('Change the selected entry','Remove the selected entry')):
            button.setEnabled(on)
            button.setToolTip(tip if on else 'Select an entry first.')
        if self.copy_button is not None:
            self.copy_button.setEnabled(bool(self.marked()))
            if len(self.marked())>1:
                self.buttons[1].setEnabled(False)
                self.buttons[1].setToolTip('Mark one entry to change it.')
                self.buttons[2].setToolTip('Remove the marked entries')

    def open_form(self,index=None):
        dialog=RecordDialog(self,self.kind,index)
        dialog.exec()
        dialog.deleteLater()                            # the list stays, a closed form must not pile up behind it

    def add_record(self):
        if self.can_edit():
            self.open_form()

    def edit(self):
        index=self.table.currentRow()
        if index>=0 and self.can_edit():
            self.open_form(index)

    def remove(self):
        index=self.table.currentRow()
        rows=self.marked() if self.copy_button is not None else []
        several=len(rows)>1
        what=f'{len(rows)} rows' if several else f'row {index+1}'
        if index>=0 and self.can_edit() and QMessageBox.question(self,'Remove record',f'Remove {what} from the document?',
                                             QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            try:
                scope=self.scope.currentData()
                if several:                             # one step of Undo
                    def drop(case):
                        for row in reversed(rows):
                            case.remove(case.objects(self.kind,scope)[row])
                    self.session.edit(self.kind,drop)
                else:
                    self.session.delete(self.kind,index,scope,True)
                self.reload()
                self.changed()
            except Exception as exc:
                QMessageBox.warning(self,'Remove record',shown(exc))

    def zones(self):
        """The configurations of the open case. The present choice stays."""
        wanted=[('Whole case','master')]+[(name,ident) for ident,name in self.session.zones().items()]
        if wanted!=[(self.scope.itemText(i),self.scope.itemData(i)) for i in range(self.scope.count())]:
            held=self.scope.currentData()
            self.scope.clear()
            for name,ident in wanted:
                self.scope.addItem(name,ident)
            self.scope.setCurrentIndex(max(0,self.scope.findData(held)))
        self.scope.setVisible(self.scope.count()>1)

    def reload(self,*_):
        self.zones()
        self.records=self.session.objects(self.kind,self.scope.currentData())
        table=self.table
        table.setRowCount(len(self.records))
        for row,record in enumerate(self.records):
            fields=record['fields']
            problem=self.problem(fields) if self.kind=='DesignVariable' else ''
            tip='\n'.join([f'Row {row+1}',*details(self.kind,fields),*([problem] if problem else [])])
            for col,key in enumerate(self.columns):
                item=QTableWidgetItem(cell(self.kind,key,fields))
                item.setToolTip(tip)
                if problem and key=='params':
                    item.setIcon(self.style().standardIcon(QStyle.SP_MessageBoxWarning))
                table.setItem(row,col,item)
        if self.kind=='Objective':                      # a penalty is rare
            table.setColumnHidden(self.columns.index('target'),not any(r['fields'].get('op') for r in self.records))
        table.fit()
        if self.mesh_list is not None:
            self.reload_mesh_boxes()
        self.selected()

    def problem(self,fields):
        """Why a stored design variable does not fit SU2 or the FFD boxes the run uses."""
        from .value_ranges import design_problem
        found=design_problem(self.session.case,self.scope.currentData(),str(fields.get('kind')),
                             tuple(fields.get('params') or ()),fields.get('side')=='optimizer')
        return found[1] if found else ''

def step_history(doc,redo=False):
    """Take back or repeat one applied SU2 edit and bring the shared widgets in line."""
    from .desktop_config import apply_widgets,decode
    if doc.pending:
        raise ValueError('Apply or revert your changes before you use Undo or Redo.')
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
            from .undo_keys import may_step
            try:
                if not may_step(window,window.su2_document):
                    return
                step_history(window.su2_document,redo)
            except Exception as exc:
                QMessageBox.warning(window,'Case settings',shown(exc))
        menu=window._ui.menuCaseTools
        undo=menu.addAction('Undo edit',lambda:step(False))
        redo=menu.addAction('Redo edit',lambda:step(True))
        from .undo_keys import bind
        renew=bind(window,undo,redo)
        def update():
            try:
                window.su2_document.sync()
            except ValueError:
                pass                            # Undo itself shows the reason
            renew(True)
        menu.aboutToShow.connect(update)
    cls.__init__=setup
