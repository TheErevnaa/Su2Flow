"""Import one SU2 grid per linked configuration using the native mesh loader."""
import asyncio
from pathlib import Path

import qasync
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QDialogButtonBox,QFileDialog,QHeaderView,QLabel,QLineEdit,
    QMessageBox,QPushButton,QTableWidget,QTableWidgetItem,QVBoxLayout)
from core.su2model.package import mesh_file_name
from su2flow_ui.coredb.coredb import CoreDB
from su2flow_ui.coredb.project import Project
import su2_mesh
from .boundary_names import shown
from .zone_meshes import build,describe,layout,mesh_names


def refuse_loaded():
    if CoreDB().hasMesh():
        raise ValueError('Open an empty project before importing separate zone meshes.')


async def load(window,folder,expected=None):
    refuse_loaded()
    if window.su2_job.active or getattr(window,'su2_transform_busy',False):
        raise ValueError('Finish the active mesh operation or solver run first.')
    doc=window.su2_document
    if doc.pending:
        raise ValueError('Apply or revert pending settings before importing zone meshes.')
    case=doc.session.case
    pairs=layout(case)
    project=Project.instance()
    window.su2_transform_busy=True
    try:
        raw,mesh,reports=await asyncio.to_thread(build,folder,pairs)
        files=describe(raw)
        if expected is not None and any(expected.get(f['filename'])!=f['sha256'] for f in files):
            raise ValueError('A zone mesh differs from the input verified for this run.')
        if (Project.instance() is not project or window.su2_document is not doc
                or doc.session.case is not case or doc.pending or window.su2_job.active):
            raise ValueError('Project or settings changed during import. Review the linked configurations.')
        await su2_mesh.install_mesh(window,'SU2Flow_zones.su2',mesh,raw,reports)
        for item in files:
            window.appendConsole(f"{item['zone']} · {item['filename']} · {item['bytes']} bytes\n")
        return files
    finally:
        window.su2_transform_busy=False


async def load_run(window):
    job=window.su2_job
    if job.active or not job.folder or not job.files:
        raise ValueError('Choose a finished SU2Flow run with staged meshes.')
    report=job.files.report
    checks=report.get('sha256',{})
    for _,name in layout(window.su2_document.session.case):
        if name not in checks or not any(s.endswith(' mesh') for s in report['inputs'].get(name,[])):
            raise ValueError('The chosen zone files do not match the staged run.')
    return await load(window,job.folder,checks)


class ZoneMeshTable(QDialog):
    """One row for each zone: its configuration, its mesh file and Browse."""
    def __init__(self,window,case):
        super().__init__(window)
        self.setWindowTitle('Zone meshes')
        self.case,self.scopes=case,case.zone_scopes()
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel('Choose the mesh file of each zone. They are loaded in this order.',wordWrap=True))
        self.table=QTableWidget(len(self.scopes),3)
        self.table.setHorizontalHeaderLabels(('Configuration','Mesh file','Browse'))
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
        self.boxes=[]
        for row,scope in enumerate(self.scopes):
            item=QTableWidgetItem(case.zone_filename(scope))
            item.setFlags(Qt.ItemIsEnabled)
            self.table.setItem(row,0,item)
            box=QLineEdit(mesh_entry(case,scope))
            box.setAccessibleName('Mesh file of '+case.zone_filename(scope))
            self.table.setCellWidget(row,1,box)
            button=QPushButton('Browse…')
            button.setAutoDefault(False)
            button.setAccessibleName('Browse for the mesh of '+case.zone_filename(scope))
            button.clicked.connect(lambda _=False,b=box:self.choose(b))
            self.table.setCellWidget(row,2,button)
            self.boxes.append(box)
        layout.addWidget(self.table)
        self.notice=QLabel(wordWrap=True)
        layout.addWidget(self.notice)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(640,320)

    def folder(self):
        return Path(self.case.path).parent if self.case.path else ''

    def choose(self,box):
        from .input_folder import initial as remembered
        path,_=QFileDialog.getOpenFileName(self,'Mesh of the zone',str(remembered(self.parent(),self.folder())),
                                           'SU2 mesh (*.su2);;All files (*)')
        if path:
            box.setText(path)

    def chosen(self):
        return {scope:box.text() for scope,box in zip(self.scopes,self.boxes)}

    def accept(self):
        try:
            self.result_names=mesh_names(self.case,self.chosen())
        except ValueError as exc:
            self.notice.setText(shown(exc))
            return
        super().accept()


def mesh_entry(case,scope):
    """The mesh file that the zone names, or ''."""
    if 'MESH_FILENAME' not in case.keys(scope):
        return ''
    return mesh_file_name(case.get('MESH_FILENAME',scope).value,'SU2')


async def apply_names(window,case,folder,names):
    """Write the mesh name of each zone, in one step of Undo, and load the meshes."""
    doc=window.su2_document
    if case is not doc.session.case:
        raise ValueError('Configuration changed. Review the zone list again.')
    refuse_loaded()                     # before anything is written
    rows=[dict(key='MESH_FILENAME',scope=scope,value=name) for scope,name in names.items()
          if mesh_entry(case,scope)!=name]
    if rows:
        doc.session.apply_fields(rows)
        doc.refresh()
    return await load(window,folder)


@qasync.asyncSlot()
async def browse(window):
    try:
        refuse_loaded()                 # before the window opens and takes files
        case=window.su2_document.current().case
        if len(case.zone_scopes())<2:
            layout(case)
        dialog=ZoneMeshTable(window,case)
        if dialog.exec()==QDialog.Accepted:
            await apply_names(window,case,*dialog.result_names)
    except Exception as exc:
        QMessageBox.warning(window,'Zone meshes',shown(exc))


def project_folder(window,value):
    """A folder of the open project, named by a relative path. '.' is the project folder itself."""
    root=Path(window._project.path).resolve(strict=True)
    if not isinstance(value,str) or not value or ':' in value or '\0' in value or value.startswith(('/','\\')):
        raise ValueError('Supply a folder path relative to the project folder.')
    path=(root/value).resolve()
    if not path.is_dir() or not path.is_relative_to(root):
        raise ValueError('That folder is not in the project folder.')
    return path


def commands(window):
    """The File menu's separate zone meshes, for a caller that names the folder."""
    from .original_commands_more import mesh_info,ready_for_mesh
    from .setup_ops import CONFIRM,confirmed,contract,result
    rows=dict(type='array',items=dict(type='object'))

    async def run(folder='.',confirm=False):
        confirmed(confirm)
        place=project_folder(window,folder)
        ready_for_mesh(window)
        files=await load(window,place)
        # As one loaded mesh: the open project now differs from its file.
        Project.fileDB()._modifiedAfterSaved=True
        return dict(mesh_info(window),files=files)

    return {'mesh.import.zones':contract(run,result(
        'The meshes now in the project, one for each linked configuration, in configuration order.',
        has_mesh=dict(type='boolean'),name=dict(type='string',nullable=True),
        regions={**rows,'description':'One row for each zone: region, dimension, points, cells, boundaries and boundary_faces.'},
        files={**rows,'description':'One row for each file: zone, filename, bytes and sha256.'}),
        folder=dict(type='string',nullable=False,description=(
            'Folder with the mesh files that MESH_FILENAME names in each zone, relative to the project folder.')),
        confirm={**CONFIRM,'description':'Set true to load the meshes into the open project, which must have none.'})}


def preflight(window,mode='check',ranks=1,gradient=None,optimizer='SLSQP',extras=None,start_from=None):
    import su2_results
    from .zone_meshes import combined
    from .desktop_transform import solver_mesh
    session=window.su2_document.session
    report=session.preflight(mode,ranks,gradient,optimizer,extras)
    if isinstance(ranks,int) and ranks>1:
        from . import solver_build
        if solver_build.one_rank_only():       # the run would be refused at its start
            report['errors'].append(solver_build.ONE_RANK)
    if su2_results.active(window) and combined(window.su2_raw_mesh):
        try:
            raw=solver_mesh(window,session.case)
            report['zone_files']=describe(raw)
        except ValueError as exc:
            report['errors'].append(str(exc))
    if mode=='adjoint' or start_from is not None:
        from . import adjoint_start
        from su2flow_ui.coredb.project import Project
        raw=window.su2_raw_mesh if su2_results.active(window) else None
        try:
            adjoint_start.attach(report,session,Project.instance().path if Project.loaded() else None,raw,
                                 adjoint_start.mesh_digest(raw),start_from)
        except ValueError as exc:
            report['errors'].append(str(exc))
    return report

