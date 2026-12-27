"""Inlet formula overrides inside the existing boundary task group."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox,QComboBox,QDialog,QDialogButtonBox,QGridLayout,
    QGroupBox,QLabel,QLineEdit,QScrollArea,QVBoxLayout,QWidget)
from .boundary_names import shown
from .field_errors import corrections,mark,state
from .inlet_driver import LABELS,FieldError,expression
from .desktop_boundary_functions import attach


class InletDialog(QDialog):
    def __init__(self,document):
        super().__init__(document.window)
        self.document=document
        self.session=document.current()
        self.original=self.session.case
        self.setWindowTitle('Inlet formulas')
        self.resize(540,445)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(6,11,6,11)
        layout.addWidget(QLabel('Select values to override during a direct run. Unchecked values use the '
                                'numeric inlet settings. Use x, y, z in meters and t in seconds.',wordWrap=True))
        data=self.session.inlet_formulas()
        self.scroll=scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        panel=QWidget()
        scroll.setWidget(panel)
        layout.addWidget(scroll)
        column=QVBoxLayout(panel)
        old={(r['marker'],r['kind']):r for r in data['rows']}
        known={(r['marker'],r['kind']):r for r in data['inlets']}
        self.entries={}
        for pair in dict.fromkeys([*old,*known]):
            name,kind=pair
            info=known.get(pair)
            current=old.get(pair,{})
            group=QGroupBox(name.replace('&','&&')+'  ·  '+kind.replace('_',' ').title())
            column.addWidget(group)
            grid=QGridLayout(group)
            fields=self.entries[pair]={}
            for i,key in enumerate(('first','second','direction')):
                allowed=info and info.get(key+'_active',True)
                if not allowed and key not in current:
                    continue
                title=LABELS[kind][i] if i<2 else 'Direction'
                use=QCheckBox(title)
                use.setChecked(key in current)
                grid.addWidget(use,2*i,0,1,2 if i==2 else 1)        # the row between is for box_notes
                boxes=[]
                if i==2:
                    vector=QGridLayout()
                    grid.addLayout(vector,2*i+1,0,1,2)
                fields[key]=(use,boxes)
                for j in range(3 if i==2 else 1):
                    initial=current.get(key)
                    if i==2 and initial is not None:
                        initial=initial[j]
                    box=QLineEdit(initial or '')
                    box.setAccessibleName(name+' '+title+(' XYZ'[j+1] if i==2 else ''))
                    box.setToolTip('Available functions  '+', '.join(data['functions']))
                    attach(box)
                    if info:
                        box.setPlaceholderText(str(info['defaults'][i+j]))
                    box.setProperty('su2_help',box.toolTip())
                    box.textEdited.connect(lambda _:self.feedback.clear())
                    use.toggled.connect(lambda on,box=box:self.unused(box,on))
                    box.setEnabled(use.isChecked())
                    use.toggled.connect(box.setEnabled)
                    boxes.append(box)
                    if i==2:
                        vector.addWidget(box,0,j)
                        vector.addWidget(QLabel('XYZ'[j]),1,j)
                    else:
                        grid.addWidget(box,2*i,1)
                if not allowed:
                    grid.addWidget(QLabel('Assignment changed. Clear this override or restore its inlet settings.',
                                          wordWrap=True),i+7,0,1,2)
        if not self.entries:
            column.addWidget(QLabel('Assign an inlet and its type before adding formulas.',wordWrap=True))
        column.addStretch()
        sample=QGridLayout()
        layout.addLayout(sample)
        self.dimension=QComboBox()
        self.dimension.addItems(['2D','3D'])
        mesh=getattr(document.window,'su2_geometry',None)
        if mesh and len(mesh[1].zones)==1:
            self.dimension.setCurrentIndex(mesh[1].zones[0].ndime-2)
            self.dimension.setEnabled(False)
        sample.addWidget(QLabel('Sample point and time'),0,0,1,2)
        sample.addWidget(self.dimension,0,3)
        self.point={}
        for i,name in enumerate('xyzt'):
            box=self.point[name]=QLineEdit('0')
            label=name+(' (s)' if name=='t' else ' (m)')
            box.setAccessibleName(label)
            r,c=divmod(i,2)
            sample.addWidget(QLabel(label),r+1,2*c)
            sample.addWidget(box,r+1,2*c+1)
        self.feedback=QLabel(wordWrap=True)
        self.feedback.setTextFormat(Qt.PlainText)
        layout.addWidget(self.feedback)
        buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel)
        self.preview=buttons.addButton('Preview',QDialogButtonBox.ActionRole)
        self.preview.clicked.connect(lambda:self.process(False))
        buttons.accepted.connect(lambda:self.process(True))
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def unused(self,box,on):
        """A value that is not overridden asks for nothing."""
        self.feedback.clear()
        if not on and box.property('su2_error'):
            state(box)

    @staticmethod
    def problem(box):
        try:
            expression(box.text())
        except ValueError as exc:
            return box.accessibleName()+' / '+shown(exc)
        return ''

    def correct(self,boxes):
        self.feedback.setText(corrections(len(boxes)))
        self.scroll.ensureWidgetVisible(boxes[0])
        boxes[0].setFocus()
        boxes[0].selectAll()

    def process(self,save):
        used=[box for entries in self.entries.values() for use,boxes in entries.values() if use.isChecked() for box in boxes]
        found=[self.problem(box) for box in used]
        mark(used,found,self.problem)
        if any(found):
            self.correct([box for box,text in zip(used,found) if text])
            return
        try:
            if (self.session is not self.document.session or self.session.case is not self.original
                    or self.document.pending):
                raise ValueError('The configuration changed. Reopen the inlet formulas.')
            rows=[]
            for (name,kind),entries in self.entries.items():
                row={}
                for key,(use,boxes) in entries.items():
                    if use.isChecked():
                        row[key]=[b.text() for b in boxes] if key=='direction' else boxes[0].text()
                if row:
                    rows.append(dict(marker=name,kind=kind,**row))
            if save:
                self.session.inlet_apply(rows,dimension=self.dimension.currentIndex()+2)
                self.document.refresh()
                self.accept()
                return
            values=self.session.inlet_preview(rows,dimension=self.dimension.currentIndex()+2,
                                              **{k:float(v.text()) for k,v in self.point.items()})
            messages=[]
            for v in values:
                parts=[label+' '+format(v[key],'.8g') for key,label in zip(('first','second'),v['labels'])
                       if v[key] is not None]
                if v['direction']:
                    parts.extend(f'{axis} {a:.6g}' for axis,a in zip('XYZ',v['direction']))
                messages.append('  ·  '.join([v['marker'],*parts]))
            self.feedback.setText(shown('\n'.join(messages) or 'No overrides selected.'))
        except (ValueError,ArithmeticError) as exc:
            self.feedback.setText(shown(exc))
            if isinstance(exc,FieldError):
                box=self.entries[exc.pair][exc.key][1][exc.index]
                mark([box],[shown(exc)],self.problem)
                self.correct([box])

