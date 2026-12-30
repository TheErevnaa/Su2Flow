"""Wall formulas in the retained SU2 boundary settings."""
from PySide6.QtCore import Qt
from .boundary_names import shown
from .desktop_boundary_functions import attach
from PySide6.QtWidgets import (QCheckBox,QDialog,QDialogButtonBox,QGridLayout,QLabel,
    QLineEdit,QPushButton,QScrollArea,QVBoxLayout,QWidget)


class ThermalDialog(QDialog):
    def __init__(self,document):
        super().__init__(document.window)
        self.document=document
        self.session=document.current()
        self.original=self.session.case
        self.setWindowTitle('Thermal boundary formulas')
        self.resize(540,420)
        form=QVBoxLayout(self)
        form.setContentsMargins(6,11,6,11)
        form.addWidget(QLabel('Select walls to override their numeric values during a direct heat run. '
                              'Use x, y and z in meters, t in seconds and pi.',wordWrap=True))
        data=self.session.thermal_formulas()
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        panel=QWidget()
        scroll.setWidget(panel)
        form.addWidget(scroll)
        grid=QGridLayout(panel)
        grid.setColumnStretch(1,1)
        self.fields={}
        old={(r['marker'],r['key']):r['formula'] for r in data['rows']}
        walls={(w['marker'],w['key']):w['unit'] for w in data['walls']}
        for i,pair in enumerate(dict.fromkeys([*old,*walls])):
            marker,key=pair
            use=QCheckBox(marker.replace('&','&&'))
            use.setToolTip(marker)
            use.setChecked(pair in old)
            field=QLineEdit(old.get(pair,''))
            field.setAccessibleName(marker+' '+key)
            field.setPlaceholderText('Temperature' if key=='MARKER_ISOTHERMAL' else 'Normal heat flux')
            field.setToolTip('Available functions  '+', '.join(data['functions']))
            attach(field)
            field.setEnabled(use.isChecked())
            use.toggled.connect(field.setEnabled)
            grid.addWidget(use,2*i,0,1,3)
            grid.addWidget(field,2*i+1,0,1,2)
            grid.addWidget(QLabel(walls.get(pair,'Missing wall')),2*i+1,2)
            self.fields[pair]=(use,field)
        if not self.fields:
            grid.addWidget(QLabel('Set a wall with a heat flux or a temperature on the Boundary Conditions page first.',wordWrap=True),0,0,1,3)
        grid.setRowStretch(2*len(self.fields)+1,1)
        form.addWidget(QLabel('Sample point and time'))
        self.point={}
        point=QGridLayout()
        form.addLayout(point)
        for i,name in enumerate('xyzt'):
            row,col=divmod(i,2)
            label=name+(' (s)' if name=='t' else ' (m)')
            box=QLineEdit('0')
            box.setAccessibleName(label)
            self.point[name]=box
            point.addWidget(QLabel(label),row,2*col)
            point.addWidget(box,row,2*col+1)
        self.feedback=QLabel(wordWrap=True)
        self.feedback.setTextFormat(Qt.PlainText)
        form.addWidget(self.feedback)
        buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel)
        self.preview=buttons.addButton('Preview',QDialogButtonBox.ActionRole)
        self.preview.clicked.connect(lambda:self.process(False))
        buttons.accepted.connect(lambda:self.process(True))
        buttons.rejected.connect(self.reject)
        form.addWidget(buttons)

    def process(self,save):
        try:
            if (self.session is not self.document.session or self.session.case is not self.original
                    or self.document.pending):
                raise ValueError('The configuration changed. Reopen the thermal formulas.')
            rows=[dict(marker=m,key=k,formula=box.text()) for (m,k),(use,box) in self.fields.items()
                  if use.isChecked()]
            if save:
                self.session.thermal_apply(rows)
                self.document.refresh()
                self.accept()
            else:
                from .thermal_driver import number
                values=self.session.thermal_preview(rows,**{k:number(float(b.text())) for k,b in self.point.items()})
                self.feedback.setText('  ·  '.join(f"{v['marker']}  {v['value']:.9g} {v['unit']}" for v in values)
                                    or 'No overrides selected.')
        except (ValueError,ArithmeticError) as exc:
            self.feedback.setText(shown(exc))

