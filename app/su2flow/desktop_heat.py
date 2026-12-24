"""Volumetric source controls in the existing Radiation model column."""
from PySide6.QtWidgets import QCheckBox,QFormLayout,QGroupBox,QHBoxLayout,QLabel,QLineEdit,QWidget
from .boundary_names import shown
from .mesh_scale import computed
from .heat_source import CENTER,AXES,ANGLE,POWER,LIMIT,loaded_zone,number,coverage,parameters


class HeatGroup(QGroupBox):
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
        def field(key,value,component=''):
            box=QLineEdit(str(value))
            box.setObjectName(key+component)
            box.setAccessibleName(key+' '+component)
            box.setMinimumWidth(44)
            box.setToolTip(key+' '+component)
            self.fields.setdefault(key,[]).append(box)
            box.textChanged.connect(self.invalidate)
            return box
        si=case.get('SYSTEM_MEASUREMENTS').value=='SI'
        rows.addRow('Strength (W/m³)' if si and case.get('INC_NONDIM').value=='DIMENSIONAL'
                    else 'Strength (solver units)',field(POWER,self.values[POWER]))
        count=2 if self.zone and self.zone.ndime==2 else 3
        for key,label in ((CENTER,'Center'),(AXES,'Radii')):
            line=QHBoxLayout()
            for axis,value in zip('XYZ'[:count],self.values[key]):
                caption=QLabel(axis)
                box=field(key,value,axis)
                caption.setBuddy(box)
                line.addWidget(caption)
                line.addWidget(box,1)
            rows.addRow(label+(' (m)' if si else ' (ft)'),line)
        rows.addRow('Z rotation (°)',field(ANGLE,self.values[ANGLE]))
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
            result=[]
            for box in boxes:
                try:
                    result.append(number(key,box.text()))
                except ValueError:
                    self.invalid=box
                    raise
            values[key]=result+self.values[key][len(result):] if key in (CENTER,AXES) else result[0]
        return values

    def report(self,case):
        if not self.switch.isChecked():
            return ''
        zone=loaded_zone(self.window_ref)
        if zone is None or case.zone_scopes():
            message='Load a single-zone SU2 mesh for source coverage.'
        else:
            result=coverage(computed(zone,case),parameters(case))
            message=f"Loaded mesh · {result['inside']} of {result['total']} points inside the source."
        self.summary.setText(shown(message))
        return message

