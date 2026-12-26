"""Optional controls embedded in the existing FoamMesh dialog."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox,QFormLayout,QHBoxLayout,QLabel,QLineEdit,QWidget
from .boundary_names import shown
from .handoff_motion import preview


class Motion(QWidget):
    def __init__(self, window, rows):
        super().__init__()
        self.window = window
        self.rows = rows
        form = QFormLayout(self)
        form.setContentsMargins(0,0,0,0)
        self.model = QComboBox()
        self.model.addItem('Keep current motion', None)
        self.model.addItem('Rotating frame · whole zone', 'ROTATING_FRAME')
        self.model.addItem('Rigid grid · whole zone', 'RIGID_MOTION')
        self.model.addItem('Moving walls · named surfaces', 'MOVING_WALL')
        form.addRow('Motion', self.model)
        line = QHBoxLayout()
        self.speed = QLineEdit()
        self.speed.setAccessibleName('Signed angular speed')
        self.unit = QComboBox()
        self.unit.addItems(['rad/s','rpm'])
        self.unit.setAccessibleName('Angular speed unit')
        line.addWidget(self.speed)
        line.addWidget(self.unit)
        form.addRow('Signed speed', line)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(self.note.fontMetrics().lineSpacing()*3)
        self.note.setTextFormat(Qt.PlainText)
        form.addRow(self.note)
        self.form = form
        self.model.currentIndexChanged.connect(self.update_preview)
        self.speed.textChanged.connect(self.update_preview)
        self.unit.currentIndexChanged.connect(self.update_preview)
        for box,_ in rows.values():
            box.currentTextChanged.connect(self.update_preview)
        self.update_preview()

    def result(self, case, *, draft=False):
        model = self.model.currentData()
        if not model:
            return None
        if getattr(self.window,'su2_transform',None):
            raise ValueError('Review the transformed axis and origin on the Dynamic Mesh page.')
        if self.window.su2_job.active:
            raise ValueError('Finish the active solver run before changing mesh motion.')
        raw = self.speed.text().strip()
        try:
            if '_' in raw:
                raise ValueError()
            speed = float(raw)
        except ValueError:
            raise ValueError('Enter one signed speed in the selected unit.') from None
        choices = {k:b.currentData() for k,(b,_) in self.rows.items() if b.currentData()} if draft else None
        return preview(self.window.su2_handoff,case,model,speed,self.unit.currentText(),draft_walls=choices)

    def update_preview(self):
        self.form.setRowVisible(1, bool(self.model.currentData()))
        try:
            result = self.result(self.window.su2_document.session.case, draft=True)
            if result:
                rates = '    '.join(f'{key}  {v:.7g}' for key,v in zip('XYZ',result['rate_rad_s']))
                self.note.setText(rates+'    rad/s\n'+result['notice'])
            else:
                self.note.clear()
        except ValueError as error:
            self.note.setText(shown(error))
        self.note.setVisible(bool(self.note.text()))
