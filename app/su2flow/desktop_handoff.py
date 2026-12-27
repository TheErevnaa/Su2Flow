"""Import the current FoamMesh export into a native SU2Flow project."""
from pathlib import Path
from tempfile import mkdtemp
import hashlib
import math
import shutil
import qasync
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QPushButton,QTableWidget,
    QTableWidgetItem,QLineEdit,QComboBox,QMessageBox,QFileDialog,QPlainTextEdit)
from PySide6.QtCore import Qt
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.project import Project
from core import load_trace,source_store
from .boundary_names import label,shown
from .mesh_handoff import read,topology,grade
from .mesh_setup import edits,WIDTHS,tokens_for,revision_changes,cleared_roles,imported_uses
from .model import Session
import su2_mesh
import su2_results

def summary(info):
    m=info['manifest']
    region=m['regions'][0]
    check=m.get('meshDetails',{}).get('checkMesh',{})
    counts=region['counts']
    sizes=region.get('cellSize')
    if isinstance(sizes,dict):
        sizes=' · '.join(f'{k} {v:.6g}' if isinstance(v,(int,float)) else f'{k} {v}'
                         for k,v in sizes.items())
    rated=grade(m)
    quality=f" · mesh quality {rated['level']}" if rated else ''
    lines=[f"FoamMesh {m['producer'].get('version','')} · {info['filename']}",
           f"Case {info['provenance']['caseId']} · revision {m['mesh']['revision']}",
           f"{counts['cells']} cells · {counts['points']} points · {region.get('fluidSolid','unknown')} · {m['mesh'].get('lengthUnit','')}",
           f"Validation {m['validation']['status']}{quality} · mesh readiness {check.get('meshOk','unknown')}",
           'A FoamMesh file holds one Gmsh zone with linear elements. It cannot hold conjugate heat transfer or a '
           'rotating stage of several zones. Region names are not carried.',
           'Readiness excludes non-orthogonality and skewness. Run Mesh Quality to measure them in SU2Flow.',
           f"Cell sizes · {sizes or 'unavailable'}",
           'Review the smallest spacing before choosing CFL.',
           'Applied fields  '+', '.join(info['written'])]
    if rated and rated['level']!='good' and rated['text']:
        lines.append('FoamMesh on this mesh: '+rated['text'])
    lines.extend(m['validation'].get('warnings') or [])
    lines.extend(row.get('reason',str(row)) if isinstance(row,dict) else row for row in m.get('unsupported',[]))
    lines.extend(info['notes'])
    return '\n'.join(map(str,lines))

def root():
    project=Path(Project.instance().path).resolve()
    base=project/'SU2Inputs'
    if base.resolve().parent!=project or base.is_symlink():
        raise ValueError('Invalid inputs directory.')
    return base

def restore(window,raw,revision=None,transformed=False):
    digest=source_store.digest_of(raw)
    window.su2_handoff=None
    if not transformed:
        restore_source(window,digest,revision)
    if not window.su2_handoff:
        from .desktop_transform import restore as restore_transform
        restore_transform(window,raw,revision)
        if revision is not None and not window.su2_handoff:
            raise ValueError('Missing FoamMesh source for the saved transform.')

def restore_source(window,digest,revision=None):
    from .handoff_revision import read_summary
    key=digest if revision is None else revision
    stored=read_summary(root(),key,digest,required=revision is not None)
    window.su2_handoff=stored
    if stored:
        window.su2_geometry=(*window.su2_geometry[:2],root()/key/stored['filename'])

class RevisionReview(QDialog):
    def __init__(self,window,info):
        from PySide6.QtWidgets import QDialogButtonBox
        super().__init__(window)
        self.setWindowTitle('FoamMesh · Review mesh revision')
        self.resize(740,465)
        layout=QVBoxLayout(self)
        review=info['revision_review']
        heading=QLabel(f"Case {review['case_id']}   ·   {review['before']} → {review['after']}")
        heading.setTextFormat(Qt.PlainText)
        heading.setWordWrap(True)
        layout.addWidget(heading)
        rows=[]
        for key in ('added','retained','removed'):
            names=review[key]
            rows.append(f"{key.title()} ({len(names)})   {', '.join(names) or '—'}")
        rows.extend(['','Renames appear as a removal and an addition. Check old references before running.',''])
        rows.extend(info['notes'])
        rows.extend(['','Proposed configuration changes'])
        rows.extend(f'{key} = {value}' for key,value in info['written'].items())
        self.details=QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlainText('\n'.join(rows))
        layout.addWidget(self.details)
        from .replacement_surfaces import add_controls
        self.surface_assignments=[]
        add_controls(self,layout,info.get('surface_markers',[]))
        self.buttons=QDialogButtonBox(QDialogButtonBox.Apply|QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Apply).setText('Import revision')
        self.buttons.button(QDialogButtonBox.Apply).clicked.connect(self.accept)
        self.buttons.button(QDialogButtonBox.Cancel).setDefault(True)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def accept(self):
        from .replacement_surfaces import selections
        self.surface_assignments=selections(self)
        seen=set()
        for mapping,(_,combo) in zip(self.surface_assignments,self.marker_rows):
            key=(mapping['surface'],mapping['region'],mapping['replacement'])
            if not key[-1] or key in seen:
                QMessageBox.information(self,'Results boundaries',
                    'Choose a distinct boundary for every missing group entry, or cancel and edit the group first.')
                combo.setFocus()
                return
            seen.add(key)
        super().accept()

    async def confirm(self):
        import asyncio
        done=asyncio.get_running_loop().create_future()
        self.finished.connect(lambda code: done.set_result(code==QDialog.Accepted) if not done.done() else None)
        self.open()
        try:
            return await done
        finally:
            self.close()
            self.deleteLater()


def receive(path,original):
    """Copy the encrypted source once, then authenticate and decode only that copy."""
    from .mesh_handoff import AGAIN,require
    from .open_window import SUFFIXES
    require(path.suffix.lower() in SUFFIXES,'Select a saved FoamMesh project.')
    try:
        source_store.copy(path,original)
    except source_store.SourceChanged:
        raise ValueError('The FoamMesh file changed while SU2Flow read it. '+AGAIN) from None
    with load_trace.stage('foammesh'):
        return read(original)


async def load(window,path):
    """The import record, or None after Cancel. Cancel leaves the project as it was."""
    from threading import Event
    from .import_cancel import running
    stop=Event()
    with running(window,Path(path).name,stop) as record:
        try:
            return await _load(window,path,stop,record)
        except source_store.Cancelled:
            window.appendConsole(f'Loading {Path(path).name} was canceled. The project is unchanged.\n')
            return None


async def _load(window,path,stop,record):
    import asyncio
    if getattr(window,'su2_transform_busy',False) or window.su2_job.active:
        raise ValueError('Finish the current mesh edit or solver run before importing a revision.')
    path=Path(path)
    def active_handoff():
        previous=getattr(window,'su2_handoff',None) if su2_results.active(window) else None
        if coredb.CoreDB().hasMesh() and not previous:
            raise ValueError('This project already has another mesh. Close the project, then open the FoamMesh file in an empty one.')
        return previous
    async def background(work,*args):
        """Run file work off the window thread, then confirm the same project is still open."""
        window.su2_transform_busy=True
        try:
            result=await (work(*args) if asyncio.iscoroutinefunction(work) else asyncio.to_thread(work,*args))
        finally:
            window.su2_transform_busy=False
        if root()!=base or active_handoff() is not previous or window.su2_job.active:
            raise ValueError('The project changed during import. Reopen the FoamMesh file.')
        source_store.check_cancel(stop.is_set)
        return result
    def unpack(target):
        # Hashed here, off the window thread. No staged copy: plaintext stays in SU2Inputs.
        data['raw']=source_store.HashedBytes(data['raw'])
        target.write_bytes(data['raw'])
        return topology(data,target)
    previous=active_handoff()
    base=root()
    fresh=not base.exists()
    base.mkdir(exist_ok=True)
    temp=Path(mkdtemp(dir=base))
    try:
        data=await background(receive,path,temp/'source.foammesh')
        if previous:
            from .handoff_revision import same_revision
            if same_revision(previous,data):
                window.appendConsole('This FoamMesh revision is already loaded. Settings retained.\n')
                return previous
            if window.su2_solution:
                raise ValueError('The active solution belongs to the old mesh. Save it and open a new project before replacing this mesh.')
        name=data['filename']
        mesh,reports=await background(unpack,temp/name)
        built=await background(su2_mesh.build_apart,window,mesh)
        record.hold()       # the open document is used from here on
        doc=window.su2_document
        if previous:
            from copy import copy
            from .desktop_config import widgets
            original_case=doc.session.case
            pending=dict(doc.pending)
            state=widgets(window)
            preview=copy(doc)
            preview.session=Session()
            preview.session.replace(original_case)
            preview.pending=dict(pending)
            session=preview.current(publish=False)
        elif not doc.loaded and not doc.pending and doc.bound is None:
            from .desktop_config import MODELS,widgets
            if widgets(window)[2] not in MODELS:
                session=doc.session
            else:
                session=doc.current()
        else:
            session=doc.current()
        values,roles,notes=edits(data,session.case,previous,zone=mesh.zones[0])
        if not session.case.is_set('SOLVER','master'):
            notes.append('Select a solver and turbulence model before running. No physics inferred from the mesh.')
        changes=[dict(key=k,value=v,raw=True) for k,v in values.items()]
        from copy import deepcopy
        draft=deepcopy(session.case,{id(session.case.table):session.case.table})
        for change in changes:
            Session.write_field(draft,**change)
        info={k:v for k,v in data.items() if k!='raw'}
        info['cleared']=cleared_roles(previous,session.case,roles)
        info['uses']=imported_uses(previous,values)
        info.update(roles=roles,notes=notes,written={k:draft.get(k,'master').raw for k in values})
        from .handoff_revision import withdrawn_values
        withdrawn=withdrawn_values(previous or {},values,session.case)
        def reset_reference(case):
            for key in withdrawn:
                case.unset(key,'master')
        reset_reference(draft)
        if previous:
            info['revision_review']=revision_changes(previous,data,session.case)
            info['revision_review']['reset_fields']=withdrawn
            from .desktop_transform import history
            moved=history(window)
            if moved:
                notes.insert(0,'You changed the mesh in SU2Flow after the last import: '+'; '.join(moved)+'. '
                             'The new mesh comes without this change. Repeat it from the Mesh menu if you still need it, '
                             'and check the settings that belong to it, such as the reference values and the motion origin.')
            if previous['manifest']['mesh']['revision']==data['manifest']['mesh']['revision']:
                notes.append(('FoamMesh exported the same mesh as before.' if moved else 'The mesh is the same.')
                             +' Only its description in FoamMesh changed.')
            for key in withdrawn:
                notes.append(f'{key} · reset to solver default. This revision omits the previous automatic value.')
            from .replacement_surfaces import review
            requests=review(mesh)
            dialog=RevisionReview(window,dict(info,surface_markers=requests))
            record.hold('The import waits in its review window. Cancel it there.')
            if not await dialog.confirm():
                return None
            record.hold()
            if (window.su2_document is not doc or doc.session.case is not original_case
                    or doc.pending!=pending or state!=widgets(window)
                    or window.su2_handoff is not previous or window.su2_solution or root()!=base
                    or window.su2_job.active or getattr(window,'su2_transform_busy',False)):
                raise ValueError('The project changed during review. Reopen the FoamMesh file.')
            session=doc.session
        message=summary(info)
        from .handoff_revision import stage,read_summary
        revision=stage(temp,info)
        dest=base/revision
        info['_revision_digest']=revision
        blocks,boundaries=su2_mesh.finish(built)
        created=None
        if dest.exists():
            read_summary(base,revision,source_store.digest_of(data['raw']),required=True)
        else:
            created=temp.stat()
            temp.rename(dest)
        window.su2_transform_busy=True
        try:
            if previous:
                from .desktop_replace import update_model
                await update_model(window,blocks,boundaries,requests,dialog.surface_assignments)
            else:
                loader=su2_mesh.PolyMeshLoader()
                await loader._updateDBAsync(blocks,boundaries)
                await loader._updateMeshModel(blocks)
        except BaseException:
            # Only undo the directory published by this attempt.
            from os.path import samestat
            if created and not dest.is_symlink() and samestat(created,dest.stat()):
                dest.rename(temp)
            raise
        finally:
            window.su2_transform_busy=False
        if previous:
            from .desktop_quality import highlight
            highlight(window,None,[])
            su2_results.show_field(window)
            window.su2_job.last=window.su2_job.last_mesh_hash=None
            session=doc.current()
        session.apply_checked_fields(changes,reset_reference)
        doc.loaded=True
        doc.refresh()
        su2_mesh.publish(window,dest/name,mesh,blocks,data['raw'])
        window.su2_handoff=info
        Project.fileDB()._modifiedAfterSaved=True
        window.renderingView().fitCamera()
        window._navigatorView.updateEnabled()
        window._shell.refreshOutline()
        window.appendConsole(shown(message+'\n'))
        su2_mesh.check(window)
        return info
    finally:
        if temp.exists():
            shutil.rmtree(temp)
        if fresh and base.is_dir() and not any(base.iterdir()):
            base.rmdir()

class Settings(QDialog):
    def __init__(self,window):
        super().__init__(window)
        self.setWindowTitle('FoamMesh · boundary settings')
        self.resize(780,490)
        layout=QVBoxLayout(self)
        self.window=window
        info=window.su2_handoff
        text=QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(summary(info))
        layout.addWidget(text)
        from .component_inputs import BoundaryValues
        from . import boundary_form as form
        layout.addWidget(QLabel('Select a type. Enter each value separately using the configured inlet or outlet type.'))
        table=QTableWidget(len(info['roles']),4)
        table.setHorizontalHeaderLabels(['Boundary','Faces','Type','Values'])
        layout.addWidget(table)
        self.rows={}
        counts={p['name']:p['nFaces'] for p in info['manifest']['patches']}
        for i,(name,key) in enumerate(info['roles'].items()):
            for j,value in enumerate((name,str(counts[name]))):
                item=QTableWidgetItem(value)
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                table.setItem(i,j,item)
            box=QComboBox()
            for each in ('','MARKER_EULER','MARKER_HEATFLUX','MARKER_ISOTHERMAL','MARKER_INLET',
                         'MARKER_OUTLET','MARKER_SYM','MARKER_FAR'):
                box.addItem(label(each) if each else '',each)
                box.setItemData(box.count()-1,each,Qt.ToolTipRole)
            box.setCurrentIndex(max(box.findData(key),0))
            initial=[]
            kind=''
            case=window.su2_document.session.case
            for field,width in WIDTHS.items():
                entries=tokens_for(case,field)
                for j in range(0,len(entries),width):
                    if entries[j]==name:
                        box.setCurrentIndex(box.findData(field))
                        initial=entries[j+1:j+width]
            held=form.condition(window.su2_document.session,'master',name)[1] or {}
            known=form.KIND_BY_NAME.get(held.get('kind'))
            if known and known.key not in WIDTHS:
                box.addItem(label(known.key),known.key)
                box.setItemData(box.count()-1,known.key,Qt.ToolTipRole)
                box.setCurrentIndex(box.count()-1)
                initial=[]
            for field,(_,primary) in form.ALIGNED.items():
                if known and primary==known.key:
                    kind=held.get(field) or ''
            params=BoundaryValues(box,initial,window.su2_document.session,name,kind)
            box.currentTextChanged.connect(self.review)
            params.changed.connect(self.fit)
            table.setCellWidget(i,2,box)
            table.setCellWidget(i,3,params)
            self.rows[name]=(box,params)
        table.resizeColumnsToContents()
        table.setColumnWidth(3,360)
        table.horizontalHeader().setStretchLastSection(True)
        self.table=table
        self.notice=QLabel(wordWrap=True)
        self.notice.hide()
        layout.addWidget(self.notice)
        self.fit()
        from .handoff_fan import relations
        if relations(info):
            from .desktop_fan import open_fan
            self.fan_button=QPushButton('Fan pressure and temperature…')
            self.fan_button.clicked.connect(lambda:open_fan(self))
            layout.addWidget(self.fan_button)
        self.motion=None
        if len((info['manifest'].get('setup') or {}).get('rotatingParts') or [])==1:
            from .desktop_handoff_motion import Motion
            self.resize(780,680)
            text.setMaximumHeight(185)
            self.motion=Motion(window,self.rows)
            layout.addWidget(self.motion)
        button=QPushButton('Apply edited boundaries')
        button.clicked.connect(self.apply)
        layout.addWidget(button)
        self.initial=self.state()
    def showEvent(self,event):
        super().showEvent(event)
        self.fit()
    def fit(self,*_):
        """Give each row the height its wrapped captions need."""
        if not hasattr(self,'table'):
            return
        for i,(_,params) in enumerate(self.rows.values()):
            width=self.table.columnWidth(3)-10      # the padding of a cell takes 9 px of the width and 7 px of the height
            self.table.setRowHeight(i,max(64,params.layout().heightForWidth(width))+8)
    def review(self,*_):
        """Name what the pending changes remove before Apply."""
        from . import boundary_form as form
        session,text=self.window.su2_document.session,[]
        for name,(box,_) in self.rows.items():
            if not hasattr(self,'initial') or box.currentData()==self.initial[name][0]:
                continue
            known=form.KIND_BY_KEY.get(box.currentData())
            kind=known.name if known else None
            lost=form.consequences(session,'master',name,kind)
            if lost:
                text.append(f'{name}: this change also removes '+', '.join(lost)+'. You can undo it with Ctrl+Z.')
            text+=form.notes(session,'master',name,kind)
        self.notice.setText(shown('\n'.join(text)))
        self.notice.setVisible(bool(text))
    def state(self):
        return {name:(box.currentData(),line.texts(),line.kind()) for name,(box,line) in self.rows.items()}
    def apply(self):
        try:
            doc=self.window.su2_document
            session=doc.current()
            state=self.state()
            changes=[]
            for name,(key,params,kind) in state.items():
                if (key,params,kind)==self.initial[name]:
                    continue
                values=params if key else []
                required={'MARKER_HEATFLUX':1,'MARKER_ISOTHERMAL':1,'MARKER_OUTLET':1,'MARKER_INLET':5}.get(key,0)
                if len(values)!=required:
                    raise ValueError(f'{name} needs {required} separate values.')
                self.rows[name][1].numbers()
                if self.rows[name][1].type is not None and not kind:
                    self.rows[name][1].type.setFocus()
                    raise ValueError(f'Choose the type of {name}. The solver reads one for each incompressible inlet and outlet.')
                changes.append((name,key,values,kind))
            updates,gone=boundary_updates(session.case,changes) if changes else ([],[])
            if self.motion and self.motion.model.currentData():
                draft=boundary_draft(session.case,changes)
                try:
                    updates.extend(self.motion.result(draft)['fields'])
                except ValueError:
                    self.motion.speed.setFocus()
                    self.motion.speed.selectAll()
                    raise
            if not updates and not gone:
                self.notice.setText('Nothing to apply. No boundary was changed.')
                self.notice.show()
                return
            def finish(case):
                for key in gone:
                    case.unset(key)
            if updates:
                session.apply_checked_fields(updates,finish)
            else:
                session.edit('FoamMesh boundaries',finish)
            self.initial=state
            doc.refresh()
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self,'Boundaries',shown(exc))

def boundary_draft(case,changes):
    """A copy of the case with each (marker, key, values, type) written as the main boundary form writes it."""
    from copy import deepcopy
    from . import boundary_form as form
    draft=deepcopy(case,{id(case.table):case.table})
    # Markers that lose their condition go first, so a marker can take the place of another one.
    for name,key,values,kind in sorted(changes,key=lambda row:bool(row[1])):
        known=form.KIND_BY_KEY[key] if key else None
        record=form.named(known.name,[float(v) for v in values]) if known else {}
        for field,(_,primary) in form.ALIGNED.items():
            if primary==key and kind:
                record[field]=kind
        form.write(draft,'master',name,known.name if known else None,record)
    return draft

def boundary_updates(case,changes):
    """(field edits, keys to unset) for one transaction."""
    draft=boundary_draft(case,changes)
    before,after=set(case.keys('master')),set(draft.keys('master'))
    edits=[dict(key=key,value=draft.get(key,'master').raw,raw=True) for key in draft.keys('master')
           if key not in before or draft.get(key,'master').raw!=case.get(key,'master').raw]
    return edits,sorted(before-after)

def show(window):
    if not su2_results.active(window) or not getattr(window,'su2_handoff',None):
        QMessageBox.information(window,'FoamMesh','Import a FoamMesh project first.')
        return
    window._dialog=Settings(window)
    window._dialog.open()

async def open_file(window,path):
    try:
        if await load(window,path) is not None:
            show(window)
    except Exception as exc:
        refused(window,exc)

def refused(window,exc):
    """Every refusal in the window, with what to do. The details of an unexpected one go to the log."""
    import logging
    from .mesh_handoff import AGAIN,DAMAGE
    logging.getLogger(__name__).warning('FoamMesh file not opened',exc_info=exc)
    if isinstance(exc,FileNotFoundError):
        text='The FoamMesh file is not there any more. Save the project in FoamMesh, then press Open in SU2Flow again.'
    elif isinstance(exc,PermissionError):
        text='The FoamMesh file cannot be read now. Another program may be saving it. Wait a moment. '+AGAIN
    elif isinstance(exc,OSError):
        text=f'The FoamMesh file could not be read or copied. {exc.strerror or exc}'
    else:
        text=str(exc) if isinstance(exc,ValueError) and str(exc) else DAMAGE
    QMessageBox.warning(window,'FoamMesh',shown(text))

def install(cls):
    init=cls.__init__
    @qasync.asyncSlot()
    async def browse(window):
        path,_=QFileDialog.getOpenFileName(window,'Load FoamMesh','','FoamMesh (*.foammesh *.foamesh)')
        if path:
            await open_file(window,path)
    def setup(window):
        init(window)
        window._ui.menuLoadMesh.addAction('FoamMesh (.foammesh)…',lambda:browse(window))
        window._ui.menuCaseTools.addAction('FoamMesh boundary settings…',lambda:show(window))
    cls.__init__=setup
