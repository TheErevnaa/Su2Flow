"""Python wrapper formulas with one labelled box per component."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox,QComboBox,QDialog,QDialogButtonBox,QGridLayout,QLabel,
    QLineEdit,QScrollArea,QVBoxLayout,QWidget)
from .boundary_names import shown
from . import wrapper
from .desktop_boundary_functions import attach

TITLES={'TEMPERATURE':'Wall temperature','HEAT_FLUX':'Wall heat flux','SCALAR':'Wall species',
        'DISPLACEMENT':'Mesh displacement','FEA_LOAD':'Structural load','SOURCE_HEAT':'Heat source',
        'SOURCE_SPECIES':'Species source','SOURCE_MOMENTUM':'Momentum source','FARFIELD_ANGLE':'Far-field angles',
        'FRAME_TRANSLATION':'Frame velocity','FRAME_ROTATION':'Frame rotation','MARKER_TRANSLATION':'Surface velocity',
        'MARKER_ROTATION':'Surface rotation','HEAT_SOURCE_POSITION':'Heat source position'}


class WrapperDialog(QDialog):
    def __init__(self,document):
        super().__init__(document.window)
        self.document=document
        self.session=document.current()
        self.original=self.session.case
        self.setWindowTitle('Python wrapper formulas')
        self.resize(620,560)
        column=QVBoxLayout(self)
        column.setContentsMargins(6,11,6,11)
        column.addWidget(QLabel('Select what the Python wrapper sets at each node. Use x, y and z in meters, '
                                't in seconds and pi.',wordWrap=True))
        data=wrapper.describe(self.session.case)
        old={(r['kind'],r['target']):r['formulas'] for r in data['rows']}
        targets={(o['kind'],o['target']):o for o in data['targets']}
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        panel=QWidget()
        scroll.setWidget(panel)
        column.addWidget(scroll)
        grid=QGridLayout(panel)
        grid.setColumnStretch(1,1)
        self.fields={}
        line=0
        for pair in dict.fromkeys([*old,*targets]):
            kind,target=pair
            option,saved=targets.get(pair),old.get(pair,[])
            # Keep every saved formula visible, even when the species count has changed.
            count=max(len(option['labels']) if option else 0,len(saved))
            use=QCheckBox(f'{TITLES[kind]} · {target}'.replace('&','&&'))
            use.setChecked(pair in old)
            if not option:
                use.setToolTip('This target is no longer available in the case.')
            grid.addWidget(use,line,0,1,3)
            line+=1
            boxes=[]
            for i in range(count):
                text=wrapper.label(kind,i)
                box=QLineEdit(saved[i] if i<len(saved) else '')
                box.setAccessibleName(f'{TITLES[kind]} {target} {text}')
                box.setToolTip(('Use t only. ' if kind in wrapper.TIME_ONLY else '')+'Available functions  '+', '.join(data['functions']))
                box.setEnabled(use.isChecked())
                attach(box)
                use.toggled.connect(box.setEnabled)
                grid.addWidget(QLabel(text,wordWrap=True),line,0)
                grid.addWidget(box,line,1)
                grid.addWidget(QLabel(wrapper.KINDS[kind][1] if option else 'Missing target',wordWrap=True),line,2)
                boxes.append(box)
                line+=1
            self.fields[pair]=(use,boxes)
        if not self.fields:
            grid.addWidget(QLabel('This case has nothing the wrapper can set. Assign a heated wall, wall species, '
                                  'deforming boundary, structural load, far field or surface motion first.',wordWrap=True),0,0,1,3)
        grid.setRowStretch(line+1,1)
        column.addWidget(QLabel('Sample point and time'))
        point=QGridLayout()
        column.addLayout(point)
        self.point={}
        for i,name in enumerate('xyzt'):
            text=name+(' (s)' if name=='t' else ' (m)')
            box=QLineEdit('0')
            box.setAccessibleName(text)
            row,place=divmod(i,2)
            point.addWidget(QLabel(text),row,2*place)
            point.addWidget(box,row,2*place+1)
            self.point[name]=box
        self.dimension=QComboBox()
        self.dimension.addItem('2D',2)
        self.dimension.addItem('3D',3)
        mesh=getattr(document.window,'su2_geometry',None)
        dimensions={zone.ndime for zone in mesh[1].zones} if mesh else set()
        if len(dimensions)==1:                      # as the loaded mesh, like the inlet formulas window
            self.dimension.setCurrentIndex(self.dimension.findData(dimensions.pop()))
            self.dimension.setEnabled(False)
        point.addWidget(QLabel('Mesh'),2,0)
        point.addWidget(self.dimension,2,1)
        self.feedback=QLabel(wordWrap=True)
        self.feedback.setTextFormat(Qt.PlainText)
        column.addWidget(self.feedback)
        buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel)
        self.preview=buttons.addButton('Preview',QDialogButtonBox.ActionRole)
        self.preview.clicked.connect(lambda:self.process(False))
        buttons.accepted.connect(lambda:self.process(True))
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)

    def sample_point(self):
        values={}
        for name,box in self.point.items():
            try:
                values[name]=float(box.text())
            except ValueError:
                box.setFocus()
                raise ValueError(f'{box.accessibleName()} needs one number. Use a separate box for each value.') from None
        return values

    def process(self,save):
        try:
            if (self.session is not self.document.session or self.session.case is not self.original
                    or self.document.pending):
                raise ValueError('The configuration changed. Reopen the wrapper formulas.')
            rows=[dict(kind=k,target=t,formulas=[b.text() for b in boxes])
                  for (k,t),(use,boxes) in self.fields.items() if use.isChecked()]
            if save:
                self.session.edit('wrapper formulas',lambda case:wrapper.updated(case,rows))
                self.document.refresh()
                self.accept()
                return
            values=wrapper.preview(self.session.case,rows,**self.sample_point(),dimension=self.dimension.currentData())
            self.feedback.setText('\n'.join(f"{TITLES[r['kind']]} · {r['target']}  "
                +', '.join(f"{v['label']} {v['value']:.9g}" for v in r['values'])+f" {r['unit']}" for r in values)
                or 'No formulas selected.')
        except (ValueError,ArithmeticError) as exc:
            if isinstance(exc,wrapper.FieldError) and exc.pair in self.fields:
                self.fields[exc.pair][1][exc.index].setFocus()
            self.feedback.setText(shown(exc))
