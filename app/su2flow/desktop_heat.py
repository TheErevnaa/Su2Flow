"""Volumetric source controls in the existing Radiation model column."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox,QFormLayout,QGridLayout,QGroupBox,QLabel,QLineEdit,QWidget
from .boundary_names import shown
from .field_errors import watch
from .mesh_scale import computed
from .value_ranges import box_problem
from .heat_source import CENTER,AXES,ANGLE,POWER,LIMIT,loaded_zone,number,coverage,parameters


class HeatGroup(QGroupBox):
    edited=Signal()
    def __init__(self,doc):
        super().__init__('Volumetric heat source')
        case=doc.session.case
        self.window_ref=doc.window
        self.zone=loaded_zone(doc.window) if not case.zone_scopes() else None
        self.values=parameters(case,validate=False)
        self.fields={}
        form=QFormLayout(self)
        self.switch=QCheckBox('Enable heat source')
        self.switch.setObjectName('HEAT_SOURCE')
        self.switch.setChecked(bool(case.get('HEAT_SOURCE').value))
        form.addRow(self.switch)
        body=QWidget()
        rows=QFormLayout(body)
        rows.setContentsMargins(0,0,0,0)
        form.addRow(body)
        def field(key,value,component='',name=''):
            box=QLineEdit(str(value))
            box.setObjectName(key+component)
            box.setAccessibleName((name+' '+component).strip())
            box.setMinimumWidth(44)
            watch(box,'SU2 name: '+(key+' '+component).strip(),limits=lambda text:box_problem(case,key,'master','XYZ'.find(component or 'X'),text))
            self.fields.setdefault(key,[]).append(box)
            box.textChanged.connect(self.invalidate)
            box.textEdited.connect(lambda _:self.edited.emit())
            return box
        si=case.get('SYSTEM_MEASUREMENTS').value=='SI'
        rows.addRow('Strength (W/m³)' if si and case.get('INC_NONDIM').value=='DIMENSIONAL'
                    else 'Strength (solver units)',field(POWER,self.values[POWER],name='Strength'))
        count=2 if self.zone and self.zone.ndime==2 else 3
        for key,label in ((CENTER,'Center'),(AXES,'Radii')):
            line=QGridLayout()              # the row below is for box_notes
            for n,axis,value in zip((0,2,4),'XYZ'[:count],self.values[key]):
                caption=QLabel(axis)
                box=field(key,value,axis,label)
                caption.setBuddy(box)
                line.addWidget(caption,0,n)
                line.addWidget(box,0,n+1)
                line.setColumnStretch(n+1,1)
            rows.addRow(label+(' (m)' if si else ' (ft)'),line)
        rows.addRow('Z rotation (°)',field(ANGLE,self.values[ANGLE],name='Z rotation'))
        if count==3:
            limitation=QLabel(LIMIT)
            limitation.setWordWrap(True)
            rows.addRow(limitation)
        self.summary=QLabel()
        self.summary.setWordWrap(True)
        rows.addRow(self.summary)
        body.setVisible(self.switch.isChecked())
        self.switch.toggled.connect(body.setVisible)
        self.switch.toggled.connect(self.invalidate)
        self.invalidate()

    def invalidate(self):
        self.summary.setText('Open Checks to check coverage on the loaded mesh.')

    def read(self):
        values={}
        for key,boxes in self.fields.items():
            result=[number(key,box.text()) for box in boxes]
            values[key]=result+self.values[key][len(result):] if key in (CENTER,AXES) else result[0]
        return values

    def report(self,case):
        if not self.switch.isChecked():
            return ''
        zone=loaded_zone(self.window_ref)
        if zone is None or case.zone_scopes():
            message='Load a single-zone mesh for source coverage.'
        else:
            result=coverage(computed(zone,case),parameters(case))
            message=f"Loaded mesh · {result['inside']} of {result['total']} points inside the source."
        self.summary.setText(shown(message))
        return message

