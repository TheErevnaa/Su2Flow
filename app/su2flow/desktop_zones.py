"""Linked SU2 configurations for the existing File menu and settings panel."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,
    QLineEdit,QPushButton,QListWidget,QMessageBox,QDialogButtonBox)
from .boundary_names import shown
from .desktop_api import Commands
from .desktop_config import solver_choices,missing_zone_solver
from .model import zone_there
from .plain_names import name as plain
from .setting_combo import SettingCombo


def zone_steps(filename,choice,there=False):
    if there and not choice:
        return [dict(do='zone',file=filename)]      # the file names its solver
    if choice=='MULTIPHYSICS' or choice not in solver_choices():
        raise ValueError('Choose a solver for this zone.')
    solver,_,turb=choice.partition(' / ')
    steps=[dict(do='zone',file=filename),
           dict(do='set',scope=filename,key='SOLVER',value=solver)]
    if turb:
        steps.append(dict(do='set',scope=filename,key='KIND_TURB_MODEL',value=turb))
    return steps


class Zones(QDialog):
    def __init__(self,window):
        super().__init__(window)
        self.setWindowTitle('Manage SU2 zones')
        self.api=Commands(window)
        self.history=[]
        layout=QVBoxLayout(self)
        self.about=QLabel(wordWrap=True)
        layout.addWidget(self.about)
        self.files=QListWidget()
        layout.addWidget(self.files)
        form=QFormLayout()
        self.filename=QLineEdit()
        self.filename.setPlaceholderText('fluid.cfg')
        names={}
        for choice in solver_choices():
            solver,_,turb=choice.partition(' / ')
            names[choice]=plain('SOLVER',solver)+(', '+plain('KIND_TURB_MODEL',turb) if turb else '')
        self.solver=SettingCombo('Solver of the new zone',names)
        self.solver.addItems([c for c in names if c!='MULTIPHYSICS'])
        self.solver.setCurrentIndex(-1)
        form.addRow('Zone filename',self.filename)
        form.addRow('Solver',self.solver)
        layout.addLayout(form)
        row=QHBoxLayout()
        layout.addLayout(row)
        self.add=QPushButton('Add zone')
        self.remove=QPushButton('Unlink selected')
        self.undo=QPushButton('Undo')
        for button in (self.add,self.remove,self.undo):
            row.addWidget(button)
        self.notice=QLabel(wordWrap=True)
        layout.addWidget(self.notice)
        close=QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)
        self.files.currentRowChanged.connect(lambda i:self.remove.setEnabled(i>=0))
        self.add.clicked.connect(self.create)
        self.remove.clicked.connect(self.unlink)
        self.undo.clicked.connect(lambda:self.change('history.undo'))
        self.reload()

    def reload(self):
        self.version=self.api.session.case
        self.scopes=self.api.session.zones()
        self.files.clear()
        from .page_hints import zone_lines
        lines,note=zone_lines(self.mesh_zones(),len(self.scopes))
        for line,(scope,name) in zip(lines,self.scopes.items()):
            solver=self.version.get('SOLVER',scope).value or 'Inherited'
            text=f'{name}    {solver}'+(f'\n{line}' if line else '')
            missing=missing_zone_solver(self.version,scope)
            if missing:
                text+='\nSolver required'
            self.files.addItem(text)
            if missing:
                self.files.item(self.files.count()-1).setToolTip(
                    f'{name} inherits MULTIPHYSICS. Choose Solver Type in General → SU2 settings → Solver.')
        self.remove.setEnabled(False)
        self.undo.setEnabled(bool(self.history))
        self.about.setText(shown('Each zone has its own configuration. Save the master to write the linked files.'+
                           (' '+note if note else '')))
        self.notice.clear()

    def mesh_zones(self):
        import su2_results
        window=self.parent()
        return window.su2_geometry[1].zones if su2_results.active(window) else []

    def change(self,operation,**params):
        try:
            if self.api.session.case is not self.version:
                raise ValueError('The configuration changed. Reopen Manage SU2 zones.')
            if operation=='history.undo' and (not self.history or not self.api.session.undo_stack
                    or self.api.session.undo_stack[-1] is not self.history[-1]):
                raise ValueError('The last edit has changed. Reopen Manage SU2 zones.')
            before=self.api.session.case
            self.api.execute(operation,**params)
        except Exception as exc:
            self.notice.setText(shown(exc))
            return False
        if operation=='history.undo':
            self.history.pop()
        elif self.api.session.case is not before:
            self.history.append(self.api.session.undo_stack[-1])
            self.history=self.history[-50:]
        self.reload()
        return True

    def create(self):
        name,choice=self.filename.text().strip(),self.solver.currentText()
        there=zone_there(self.version,name)
        try:
            steps=zone_steps(name,choice,there)
        except ValueError as exc:
            self.notice.setText(shown(exc))
            return
        if self.change('plan.apply',steps=steps):
            self.filename.clear()
            self.files.setCurrentRow(self.files.count()-1)
            if there:
                self.notice.setText(f'{name} was beside the master. Its settings were read'+
                                    (f' and its solver set to {choice}.' if choice else '.'))

    def unlink(self):
        index=self.files.currentRow()
        if index<0:
            return
        scope=list(self.scopes)[index]
        if QMessageBox.question(self,'Unlink zone',
                f'Unlink {self.scopes[scope]} from this case? The file on disk will remain.',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.change('zones.remove',scope=scope,confirm=True)

