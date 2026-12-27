"""CGNS conversion in the existing Load Mesh workflow, for one zone or several."""
import asyncio
from core.source_store import digest_of
from pathlib import Path
from threading import Event
import qasync
from PySide6.QtWidgets import QFileDialog,QMessageBox,QProgressDialog
from su2flow_ui.coredb.coredb import CoreDB
from su2flow_ui.coredb.project import Project
import su2_mesh
from .boundary_names import shown
from . import cgns_zones
from .cgns import convert,NOTICE
from .import_cancel import running
from .mesh_replace import Upload,filename


async def load(w,name,data,token,commit):
    if CoreDB().hasMesh():
        raise ValueError('Open an empty project before importing CGNS geometry.')
    if w.su2_job.active or getattr(w,'su2_transform_busy',False):
        raise ValueError('Finish the mesh operation or run first.')
    doc=w.su2_document
    if doc.pending:
        raise ValueError('Apply or revert pending edits before importing CGNS geometry.')
    session=doc.current()
    case=session.case
    project=Project.instance()
    w.su2_transform_busy=True
    with running(w,data.name if isinstance(data,Path) else name,token) as record:
        return await _load(w,name,data,token,commit,record,doc,session,case,project)


async def _load(w,name,data,token,commit,record,doc,session,case,project):
    try:
        if isinstance(data,Path):
            data=await asyncio.to_thread(data.read_bytes)
        zones=await asyncio.to_thread(cgns_zones.names,data)
        notes,binding,separate=[],None,bool(case.zone_scopes())
        if separate:
            if len(zones)<2:
                raise ValueError('This CGNS file has one Zone. Use a single-zone configuration, or one file with '
                                 'every zone of the linked configuration.')
            raw,mesh,reports,notes=await asyncio.to_thread(cgns_zones.linked,data,case,token)
            name='SU2Flow_zones.su2'
        elif len(zones)>1:
            raw,mesh,reports,notes=await asyncio.to_thread(cgns_zones.join,data,token)
        else:
            raw,mesh,reports,binding=await asyncio.to_thread(convert,data,token,with_sections=True)
            notes=reports[0].get('cgns_conditions',[])
        if token.is_set():
            raise ValueError('CGNS conversion cancelled.')
        if (Project.instance() is not project or w.su2_document is not doc or doc.session is not session
                or session.case is not case or doc.pending or w.su2_job.active or CoreDB().hasMesh()):
            raise ValueError('Project or configuration changed during CGNS conversion.')
        commit()
        record.hold()
        await su2_mesh.install_mesh(w,name,mesh,raw,reports)
        if binding is not None:
            w.su2_cell_sections=binding
            w.su2_cgns_source=data
            w.appendConsole(f'Verified {len(binding.sections)} CGNS volume sections. The project includes the source CGNS file.\n')
        if not separate:   # linked zones already name their own SU2 meshes
            session.apply_fields([dict(key='MESH_FORMAT',value='SU2'),dict(key='MESH_FILENAME',value=name)])
        doc.loaded=True
        Project.fileDB()._modifiedAfterSaved=True
        doc.refresh()
        w.appendConsole('CGNS conversion · '+NOTICE+'\n')
        for note in notes:
            w.appendConsole(shown('CGNS · '+note+'\n'))
        if reports[0]['cgns_zone_type']=='Structured':
            w.appendConsole('Structured CGNS converted to the solver. Boundary order can affect solver results. Review '
                            + ' → '.join(reports[0]['markers'])+'\n')
        return dict(name=name,source=digest_of(data),target=digest_of(raw),
                    zones=reports,notice=NOTICE,notes=notes,source_embedded=binding is not None)
    finally:
        w.su2_transform_busy=False


class Import:
    def __init__(self,w):
        self.w=w
        self.upload=Upload()
        self.token=None
        self.committing=False

    def cancel(self):
        if self.committing:
            raise ValueError('The converted mesh is already being installed.')
        if self.token:
            self.token.set()
        return self.upload.cancel()

    def commit(self):
        self.committing=True

    def append(self,name,offset,data):
        if not isinstance(name,str) or not name.lower().endswith('.cgns'):
            raise ValueError('Use a .cgns filename.')
        result=self.upload.append(name[:-5]+'.su2',offset,data)
        return dict(result,name=name)

    async def apply(self,target):
        name,data=self.upload.finish(target)
        self.token=Event()
        try:
            result=await load(self.w,name,data,self.token,self.commit)
            self.upload.cancel()
            return result
        finally:
            self.committing=False
            self.token=None


@qasync.asyncSlot()
async def browse(w,path=''):
    if CoreDB().hasMesh():          # before any file or question: a CGNS file cannot replace a mesh
        if QMessageBox.question(w,'Convert CGNS geometry','A CGNS file needs a new project, one without a mesh. '
                                'Start a new project now?')==QMessageBox.Yes:
            w._newProject()
        return
    if not path:
        path,_=QFileDialog.getOpenFileName(w,'Convert CGNS mesh to a solver mesh (.su2)','','CGNS (*.cgns)')
    if not path:
        return
    try:
        source=Path(path)
        try:
            name=filename(source.stem+'.su2')
        except ValueError:
            name='converted.su2'
        if QMessageBox.question(w,'Convert CGNS geometry',
                f'Import {source.name} as {name} and update the mesh format and filename?\n\n'
                f'{NOTICE}\n\nProjects with named volume sections include a copy of the entire '
                'CGNS file to verify cell membership on reopen. The original file will remain unchanged.')!=QMessageBox.Yes:
            return
        token=Event()
        progress=QProgressDialog('Converting CGNS geometry…','Cancel',0,0,w)
        progress.setWindowTitle('CGNS conversion')
        progress.canceled.connect(token.set)
        progress.show()
        try:
            await load(w,name,source,token,progress.hide)
        except ValueError:
            if not token.is_set():
                raise
        finally:
            progress.hide()
            progress.deleteLater()
    except Exception as exc:
        QMessageBox.warning(w,'CGNS conversion',shown(exc))

