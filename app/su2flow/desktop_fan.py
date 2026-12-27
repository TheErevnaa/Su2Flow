"""Fan settings for a verified pair in the retained FoamMesh dialog."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox,QDialog,QFormLayout,QLabel,QPushButton,
                               QVBoxLayout,QMessageBox)
from .boundary_names import shown
from .component_inputs import Components
from .handoff_fan import Fan


class FanDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('FoamMesh · Fan settings')
        self.resize(535,360)
        self.window=parent.window
        self.api=Fan(self.window)
        self.pair=self.api.info()
        self.source=self.window.su2_handoff
        self.case=self.window.su2_document.session.case
        self.cache={}
        self.previous=None
        layout=QVBoxLayout(self)
        normal='   '.join(f'{k}  {x:.6g}' for k,x in zip('XYZ',self.pair['normal']))
        layout.addWidget(QLabel('Exported normal    '+normal))
        form=QFormLayout()
        layout.addLayout(form)
        self.flow=QComboBox()
        self.flow.addItem('Confirm flow direction',None)
        for value in ('along','against'):
            a,b=self.pair['inlet'],self.pair['outlet']
            if value=='against':
                a,b=b,a
            self.flow.addItem(f'{value.title()} normal · {a} → {b}',value)
        form.addRow('Flow',self.flow)
        self.mode=QComboBox()
        self.mode.addItem('Select jump definition',None)
        self.mode.addItem('Total ratios · outlet / inlet','RATIO')
        self.mode.addItem('Static differences · outlet minus inlet','DIFFERENCE')
        form.addRow('Jump definition',self.mode)
        self.low=Components()
        self.high=Components()
        form.addRow('Mach < 0.5',self.low)
        form.addRow('Mach ≥ 0.5',self.high)
        self.form=form
        self.note=QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.PlainText)
        layout.addWidget(self.note)
        self.error=QLabel()
        self.error.setWordWrap(True)
        self.error.setTextFormat(Qt.PlainText)
        layout.addWidget(self.error)
        apply=QPushButton('Apply fan settings')
        layout.addWidget(apply)
        apply.clicked.connect(self.apply)
        self.mode.currentIndexChanged.connect(self.rebuild)
        self.rebuild()
        values=self.pair['current']
        if values:
            self.flow.setCurrentIndex(self.flow.findData(values['direction']))
            self.mode.setCurrentIndex(self.mode.findData(values['mode']))
            self.low.fill(values['low'])
            self.high.fill(values['high'])

    def rebuild(self):
        if self.previous:
            self.cache[self.previous]=(self.low.texts(),self.high.texts())
        mode=self.mode.currentData()
        self.previous=mode
        self.error.clear()
        self.form.setRowVisible(2,bool(mode))
        self.form.setRowVisible(3,bool(mode))
        if not mode:
            self.note.setText('Check upstream and downstream boundaries before entering operating values. No fan law is inferred.')
            return
        ratio=mode=='RATIO'
        labels=('Pressure ratio','Temperature ratio') if ratio else ('Pressure (Pa)','Temperature (K)')
        for group,values in zip((self.low,self.high),self.cache.get(mode,((),()))):
            group.build(labels,values)
        self.note.setText(('Ratios must be positive.' if ratio else 'Use nonnegative differences. The solver clamps negative values.')+
                          ' the solver selects one row from the freestream Mach number. RPM is unused for variable jumps.')

    def apply(self):
        try:
            doc=self.window.su2_document
            if doc.pending or self.source is not self.window.su2_handoff or self.case is not doc.session.case:
                raise ValueError('Settings changed. Reopen the fan dialog.')
            mode=self.mode.currentData()
            if not self.flow.currentData() or not mode:
                raise ValueError('Choose a flow direction and a jump definition.')
            for group in (self.low,self.high):
                for field,v in zip(group.fields,group.numbers()):
                    if v<0 or (mode=='RATIO' and v==0):
                        field.setFocus()
                        field.selectAll()
                        raise ValueError('Use positive ratios or nonnegative differences.')
            self.api.apply(self.flow.currentData(),mode,self.low.numbers(),self.high.numbers())
            doc.refresh()
            self.accept()
        except ValueError as exc:
            self.error.setText(shown(exc))


def open_fan(parent):
    try:
        if parent.window.su2_document.pending:
            raise ValueError('Apply or revert pending configuration edits first.')
        parent.fan_dialog=FanDialog(parent)
        parent.fan_dialog.finished.connect(parent.fan_dialog.deleteLater)
        parent.fan_dialog.open()
    except ValueError as exc:
        QMessageBox.warning(parent,'Fan settings',shown(exc))
