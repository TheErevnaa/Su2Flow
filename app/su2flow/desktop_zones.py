"""Linked SU2 configurations for the existing File menu and settings panel."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,
    QLineEdit,QPushButton,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QFileDialog,
    QMessageBox,QDialogButtonBox)
from PySide6.QtCore import Qt
from pathlib import Path
from .boundary_names import shown
from .desktop_api import Commands
from .desktop_config import solver_choices,missing_zone_solver
from .model import zone_there
from .plain_names import name as plain
from .setting_combo import SettingCombo
from su2flow_ui.view.widgets.screen_of import screenOf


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
        self.setWindowTitle('Zones and meshes')
        self.api=Commands(window)
        self.history=[]
        layout=QVBoxLayout(self)
        self.about=QLabel(wordWrap=True)
        layout.addWidget(self.about)
        self.files=QTableWidget(0,4)
        self.files.setHorizontalHeaderLabels(('Zone','Solver','Mesh file','Browse'))
        self.files.verticalHeader().hide()
        for column in (0,1):
            self.files.horizontalHeader().setSectionResizeMode(column,QHeaderView.ResizeToContents)
        self.files.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
        self.files.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.files.setSelectionMode(QAbstractItemView.SingleSelection)
        self.files.setEditTriggers(QAbstractItemView.NoEditTriggers)
        room=screenOf(window).availableGeometry().size() if window is not None else None
        self.resize(*((940,560) if room is None else (min(940,room.width()-40),min(560,room.height()-60))))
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
        self.solver.setPlaceholderText('Choose a solver')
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
            button.setAutoDefault(False)        # no button stands out, Enter in the filename box adds the zone
            row.addWidget(button)
        self.notice=QLabel(wordWrap=True)
        layout.addWidget(self.notice)
        close=QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        close.button(QDialogButtonBox.Close).setAutoDefault(False)
        self.filename.returnPressed.connect(self.create)
        layout.addWidget(close)
        self.files.itemSelectionChanged.connect(lambda:self.remove.setEnabled(self.chosen_row()>=0))
        self.add.clicked.connect(self.create)
        self.remove.clicked.connect(self.unlink)
        self.undo.clicked.connect(lambda:self.change('history.undo'))
        self.reload()

    def reload(self):
        self.version=self.api.session.case
        self.scopes=self.api.session.zones()
        self.files.setRowCount(0)
        from .page_hints import zone_lines
        lines,note=zone_lines(self.mesh_zones(),len(self.scopes))
        for line,(scope,name) in zip(lines,self.scopes.items()):
            solver=self.version.get('SOLVER',scope).value or 'Inherited'
            missing=missing_zone_solver(self.version,scope)
            physics=plain('SOLVER',solver)+('\nSolver required' if missing else '')
            own='MESH_FILENAME' in self.version.keys(scope)
            mesh=str(self.version.get('MESH_FILENAME',scope).value) if own else 'not set'
            row=self.files.rowCount()
            self.files.insertRow(row)
            for column,text in enumerate((name+(f'\n{line}' if line else ''),physics,mesh)):
                self.files.setItem(row,column,QTableWidgetItem(text))
                if missing:
                    self.files.item(row,column).setToolTip(
                        f'{name} inherits MULTIPHYSICS. Choose Physics in General → More settings → Solver.')
            browse=QPushButton('Browse…')
            browse.setAutoDefault(False)
            browse.setAccessibleName('Browse for the mesh of '+name)
            browse.clicked.connect(lambda _=False,n=name:self.choose_mesh(n))
            self.files.setCellWidget(row,3,browse)
        self.files.resizeRowsToContents()
        self.remove.setEnabled(False)
        self.undo.setEnabled(bool(self.history))
        self.about.setText(shown('Each zone has its own case settings file. Export the main case settings file to write '
                                 'them all.'+(' '+note if note else '')))
        self.notice.clear()

    def mesh_zones(self):
        import su2_results
        window=self.parent()
        return window.su2_geometry[1].zones if su2_results.active(window) else []

    def change(self,operation,**params):
        try:
            if self.api.session.case is not self.version:
                raise ValueError('The configuration changed. Reopen Zones and meshes.')
            if operation=='history.undo' and (not self.history or not self.api.session.undo_stack
                    or self.api.session.undo_stack[-1] is not self.history[-1]):
                raise ValueError('The last edit has changed. Reopen Zones and meshes.')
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
            self.files.selectRow(self.files.rowCount()-1)
            if there:
                self.notice.setText(f'{name} was beside the main case settings file. Its settings were read'+
                                    (f' and its solver set to {choice}.' if choice else '.'))

    def chosen_row(self):
        """The row that the person chose, or -1. A current row without a selection is not chosen."""
        rows=self.files.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def choose_mesh(self,name):
        """Write the mesh file of one zone. The file stands in the folder of the case."""
        if not self.version.path:
            self.notice.setText('Save the configuration first, then choose the mesh files of its zones.')
            return
        root=Path(self.version.path).resolve().parent
        path,_=QFileDialog.getOpenFileName(self,'Mesh of '+name,str(root),'SU2 mesh (*.su2);;All files (*)')
        if not path:
            return
        path=Path(path).resolve()
        if not path.is_relative_to(root):
            self.notice.setText(f'Put the mesh file of {name} in the folder of the case: {root}')
            return
        self.change('plan.apply',steps=[dict(do='set',scope=name,key='MESH_FILENAME',
                                             value=path.relative_to(root).as_posix())])

    def unlink(self):
        index=self.chosen_row()
        if index<0:
            return
        scope=list(self.scopes)[index]
        if QMessageBox.question(self,'Unlink zone',
                f'Unlink {self.scopes[scope]} from this case? The file on disk will remain.',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.change('zones.remove',scope=scope,confirm=True)

