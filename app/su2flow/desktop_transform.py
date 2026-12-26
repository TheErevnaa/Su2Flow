"""Route the original mesh dialogs through a checked SU2 coordinate edit."""
import asyncio
import os
from hashlib import sha256
from core.source_store import digest_of
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import qasync
from PySide6.QtWidgets import QMessageBox,QFileDialog,QWidget
from core import mesh_tools
from su2flow_ui.coredb.project import Project
import su2_mesh
import su2_results
from .boundary_names import shown
from .mesh_transform import transform
from . import transform_review


def export_mesh(window,path):
    """Write the mesh beside its target, then replace the target. The save dialog has asked about replacing."""
    source=(getattr(window,'su2_geometry',None) or (None,)*3)[2]
    if source and path.exists() and Path(source).exists() and path.samefile(source):
        raise OSError('This is the source file of the open mesh. Choose another name.')
    with TemporaryDirectory(dir=path.parent,prefix='.su2flow-') as folder:
        draft=Path(folder)/'mesh.su2'
        from .zone_meshes import combined
        raw=window.su2_raw_mesh
        with draft.open('wb') as stream,memoryview(raw) as view:
            stream.write(view[raw.find(b'\n')+1 if combined(raw) else 0:])     # without the private first line
        os.replace(draft,path)
from .desktop_handoff import root

NOTICE=('Review dimensional inputs, reference lengths and areas, periodic transforms, '
        'probe positions, motion and design settings. These configuration values stay unchanged.')
OWN='SU2Flow accepts restart files that a finished run of this project on the present mesh wrote.'


def notice(kind):
    if kind=='rotate':
        return ('Mesh rotation leaves prescribed directions unchanged. Review inlet directions, '
                'the initial velocity and other vectors in each zone. '
                + NOTICE)
    return NOTICE


def extra(report):
    """Notes about the mesh file itself."""
    notes=[]
    if report.get('zones',1)>1:
        notes.append(f"All {report['zones']} zones move together, so matching zone interfaces stay matched.")
    if report.get('angle_offsets') and report['kind']=='rotate':
        notes.append('The mesh file adds '+', '.join(report['angle_offsets'])+' to the flow angles. These lines stay unchanged.')
    return notes


def dependent(w,kind,values,report):
    """Settings of the open case that depend on the coordinates."""
    doc=getattr(w,'su2_document',None)
    if doc is None:
        return []
    return transform_review.review(doc.session.case,kind,values,report['dimension'])


def current(w):
    if not su2_results.active(w):
        raise ValueError('Load a mesh first.')
    if w.su2_job.active or getattr(w,'su2_transform_busy',False):
        raise ValueError('Finish the current mesh edit or solver run first.')
    if w.su2_solution or getattr(w,'su2_frames',None):
        raise ValueError('This mesh has attached results. Use a mesh-only project to preserve them.')
    if getattr(w,'su2_surface_view',None):
        raise ValueError('Restore the project view before editing its mesh.')
    return w.su2_raw_mesh


def restarts_from_this_mesh(w,case,source=None,chosen=False):
    """True when every restart file SU2 would read was written by a finished run of this project on the present mesh."""
    from . import input_folder,job_files
    from .package_checks import restart_names
    from .run_discovery import attempts
    names=[]
    for scope in case.zone_scopes() or ['master']:
        if case.get('RESTART_SOL',scope).value:
            found=restart_names(case,scope)
            if not found:
                return False
            names.extend(found)
    project=Path(Project.instance().path).resolve()
    paths=[path for name in names for path in
           input_folder.candidates(case,name,source or input_folder.beside(w),chosen and source is not None,project) or [None]]
    base=project/'SU2Runs'
    if not names or None in paths or not base.is_dir():
        return False
    raw=w.su2_raw_mesh
    runs=[]
    for folder,_,report in attempts(base):
        try:
            if report and (job_files.matching_zones(report,raw) if report.get('boundary_check',{}).get('zones')
                           else job_files.is_mesh_of(report,digest_of(raw))):
                runs.append((folder,report))
        except (KeyError,TypeError,ValueError,AttributeError):
            continue
    def written(path):
        size,digest=path.stat().st_size,None
        for folder,report in runs:
            for file in folder.rglob('*'+path.suffix):
                if file.is_file() and file.stat().st_size==size and job_files.is_output(folder,report,file):
                    digest=digest or job_files.digest(path)
                    if job_files.digest(file)==digest:
                        return True
        return False
    return all(map(written,paths))


def solver_mesh(w,case,source=None,chosen=False,resume=False):
    """``source`` and ``chosen`` as in job_files.freeze. ``resume``: Continue has compared the mesh with its run."""
    if not su2_results.active(w):
        return None
    edit=getattr(w,'su2_transform',None) or getattr(w,'su2_replacement',None)
    metadata=getattr(w.su2_geometry[1].zones[0],'su2_fem',None)
    if metadata:
        from .fem_mesh import validate
        name=edit.get('filename',edit.get('name')) if edit else None
        validate(case,Path(name) if name else w.su2_geometry[2],w.su2_raw_mesh,metadata)
        if not edit:
            return w.su2_raw_mesh
    from .zone_meshes import combined,unpack
    if combined(w.su2_raw_mesh):
        unpack(w.su2_raw_mesh,case)
        if (edit and not resume and any(case.get('RESTART_SOL',s).value for s in case.scopes())
                and not restarts_from_this_mesh(w,case,source,chosen)):
            raise ValueError('Use a cold start for all regions after editing their meshes. '+OWN)
        return w.su2_raw_mesh
    if not edit:
        return None
    if case.get('MESH_FORMAT').value!='SU2' or case.zone_scopes() and not case.get('MULTIZONE_MESH').value:
        raise ValueError('Review the edited mesh and use one mesh file for all zones.')
    if case.is_set('MESH_FILENAME') and Path(case.get('MESH_FILENAME').value).name!=edit.get('filename',edit.get('name')):
        raise ValueError('MESH_FILENAME differs from the edited mesh. Review the mesh selection.')
    if (not resume and any(case.get('RESTART_SOL',s).value for s in case.scopes())
            and not restarts_from_this_mesh(w,case,source,chosen)):
        raise ValueError('Use a cold start after editing the mesh. Review RESTART_SOL. '+OWN)
    return w.su2_raw_mesh


def preview(w,kind,values):
    raw=current(w)
    _,report=transform(raw,kind,values)
    rows=dependent(w,kind,values,report)
    return dict(report,notice=notice(kind),notes=extra(report),configuration=rows,edits=transform_review.edits(rows))


def derived_folder(digest):
    base=root()/'Transforms'
    if base.is_symlink() or base.resolve().parent!=root():
        raise ValueError('Invalid mesh transform folder.')
    folder=base/digest
    if folder.is_symlink() or folder.resolve().parent!=base:
        raise ValueError('Invalid transformed mesh location.')
    return folder


def restore(w,raw,revision=None):
    folder=derived_folder(digest_of(raw))
    meta=folder/'transform.json'
    if not meta.is_file() or meta.is_symlink():
        return
    record=json.loads(meta.read_text(encoding='utf8'))
    if record['target']!=folder.name:
        raise ValueError('Transformed mesh hash mismatch.')
    path=folder/'mesh.su2'
    if path.is_symlink() or path.read_bytes()!=raw:
        raise ValueError('Transformed mesh does not match the saved project.')
    if record.get('handoff'):
        from .desktop_handoff import restore_source
        restore_source(w,record['handoff'],revision)
    w.su2_transform=record
    w.su2_geometry=(*w.su2_geometry[:2],path)


def history(w):
    """Texts of the coordinate edits between the imported mesh and the one shown, oldest first."""
    record,seen,rows=getattr(w,'su2_transform',None),set(),[]
    while record and record.get('target') not in seen:
        seen.add(record.get('target'))
        rows.append(described(record.get('kind'),record.get('values') or {}))
        try:
            meta=derived_folder(record['source'])/'transform.json'
            record=None if meta.is_symlink() else json.loads(meta.read_text(encoding='utf8'))
        except (KeyError,OSError,ValueError):
            break
    return rows[::-1]


def described(kind,values):
    def text(v):
        return format(v,'.12g') if isinstance(v,float) else str(v)
    def triple(name):
        return '('+', '.join(map(text,values[name]))+')'
    if kind=='rotate' and {'origin','axis','angle'}<=set(values):
        return f"Rotate by {text(values['angle'])} degrees about axis {triple('axis')} through {triple('origin')}"
    return str(kind).capitalize()+' by '+', '.join(f'{k.upper()} {text(v)}' for k,v in values.items())


def prepare(raw,kind,values,undo):
    if undo:
        data,report=undo
    else:
        data,report=transform(raw,kind,values)
        report.update(values=values)
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/'mesh.su2'
        path.write_bytes(data)
        from .fem_mesh import load
        mesh,_,_=load(path)
    return data,report,mesh


async def apply(w,kind,values,source,target,settings=()):
    """settings holds the review rows that the user accepted. The API leaves them to fields.apply."""
    raw=current(w)
    if source!=digest_of(raw):
        raise ValueError('The mesh changed. Review the new mesh first.')
    undo=None
    rows=[]
    settings=[dict(row) for row in settings]
    previous=getattr(w,'su2_transform',None)
    replacement=getattr(w,'su2_replacement',None)
    if kind=='undo':
        undo=getattr(w,'su2_transform_undo',None)
        if not undo or not previous or previous['target']!=source:
            raise ValueError('There is no mesh transform to undo in this session.')
    old=w.su2_geometry
    old_blocks=w.su2_blocks
    w.su2_transform_busy=True
    try:
        data,record,mesh=await asyncio.to_thread(prepare,raw,kind,values,undo)
        built=await su2_mesh.build_apart(w,mesh)
        if target!=digest_of(data):
            raise ValueError('Preview the requested transform before applying it.')
        if target==source:
            raise ValueError('The transform does not change the mesh.')
        if (not su2_results.active(w) or w.su2_geometry is not old or w.su2_solution or w.su2_job.active):
            raise ValueError('The active case changed during the edit.')
        if not undo:
            rows=dependent(w,kind,values,record)
            if any(row not in rows or row['proposed'] is None for row in settings):
                raise ValueError('The settings changed during the edit. Review the transform again.')
        blocks,_=su2_mesh.finish(built)
        if undo:
            path=record['path']
            new_record=record['previous']
        else:
            info=getattr(w,'su2_handoff',None)
            handoff=info['manifest']['mesh']['files'][info['filename']]['sha256'] if info else None
            folder=derived_folder(target)
            folder.mkdir(parents=True,exist_ok=True)
            path=folder/'mesh.su2'
            meta=folder/'transform.json'
            if path.is_symlink() or meta.is_symlink():
                raise ValueError('Invalid transform files.')
            if path.exists():
                if path.read_bytes()!=data:
                    raise ValueError('Existing mesh hash mismatch.')
            else:
                with path.open('xb') as f:
                    f.write(data)
            new_record=dict(record,handoff=handoff,filename=previous['filename'] if previous else old[2].name)
            if meta.exists():
                prior=json.loads(meta.read_text(encoding='utf8'))
                if prior.get('handoff')!=handoff or prior.get('target')!=target:
                    raise ValueError('Existing transform belongs to another source.')
            else:
                with meta.open('x',encoding='utf8') as f:
                    json.dump(new_record,f)
        from .desktop_quality import highlight
        from .desktop_viewport import tools
        from .desktop_quality_fields import names,generate
        quality=names(w)
        loader=su2_mesh.PolyMeshLoader()
        try:
            await loader._updateMeshModel(blocks)
        except Exception:
            await loader._updateMeshModel(old_blocks)
            raise
        highlight(w,None,[])
        su2_results.show_field(w)
        original_source=getattr(w,'su2_cgns_source',None)
        original_sections=getattr(w,'su2_cell_sections',None)
        from .input_folder import pin
        pin(w)          # the edited mesh lies in the project, the other input files do not
        su2_mesh.publish(w,path,mesh,blocks,data)
        if undo:
            w.su2_cgns_source=record.get('cgns_source')
            w.su2_cell_sections=record.get('sections')
        w.su2_transform=new_record
        w.su2_replacement=replacement
        changed=undo[1].get('settings',[]) if undo else settings
        w.su2_transform_undo=None if undo else (raw,dict(path=old[2],previous=previous,quality=quality,settings=settings,
                                                        cgns_source=original_source,sections=original_sections))
        w.su2_job.last=w.su2_job.last_mesh_hash=None
        Project.fileDB()._modifiedAfterSaved=True
        w.renderingView().fitCamera()
        try:
            controller=tools(w)
            controller.clearSelection()
            controller.clearMeasurements()
        except ValueError:
            pass
        if undo and record['quality']:
            generate(w,fields=record['quality'])
        w.appendConsole(f'Mesh {kind} · {notice(kind)}\n')
        if settings and not undo:
            try:
                write_settings(w,transform_review.edits(settings))
            except (KeyError,ValueError) as e:
                w.su2_transform_undo[1]['settings']=changed=settings=[]
                w.appendConsole(f'Mesh edit · the mesh moved, but no setting was changed: {e}\n')
        left=[row for row in rows if row not in settings]
        for text in ([] if undo else extra(record))+transform_review.summary(left):
            w.appendConsole('Mesh edit · '+text+'\n')
        if undo and changed:
            w.appendConsole(shown('Mesh undo · settings changed with this edit: '+', '.join(r['scope']+' '+r['key'] for r in changed)+'\n'))
        return dict(kind=kind,source=source,target=target,notice=notice(kind),configuration=left,
                    changed_settings=changed,checks=su2_mesh.check(w))
    finally:
        w.su2_transform_busy=False


def write_settings(w,fields):
    """One undo step in the configuration history."""
    doc=w.su2_document
    doc.session.apply_fields(fields)
    doc.refresh()


def restore_settings(w,rows):
    """Put back the texts from before the edit. Absent keys become absent again."""
    doc=w.su2_document
    def change(case):
        for row in rows:
            if row.get('absent'):
                case.unset(row['key'],row['scope'])
            else:
                case.set_raw(row['key'],row['current'],row['scope'])
    doc.session.edit('undo mesh settings',change)
    doc.refresh()


async def revert(w,source):
    saved=getattr(w,'su2_transform_undo',None)
    if not saved:
        raise ValueError('No transformation available to undo.')
    return await apply(w,'undo',{},source,digest_of(saved[0]))


def install(cls):
    from . import fem_mesh
    fem_mesh.install()
    def routed(kind,original):
        @qasync.asyncSlot()
        async def run(w):
            if not su2_results.active(w):
                return await original(w)
            dialog=w._dialog
            try:
                values=dialog.values()
                raw=current(w)
                _,report=await asyncio.to_thread(transform,raw,kind,values)
                if current(w) is not raw:
                    raise ValueError('The mesh changed. Reopen the transform dialog.')
                rows=dependent(w,kind,values,report)
                message=(f"Transform {report['points']:,} mesh points and {report['ffd_controls']:,} FFD controls? "
                         "The imported file stays unchanged. A new edit replaces the previous undo step.\n\n"+'\n'.join([notice(kind),*extra(report)]))
                if rows:
                    from .desktop_transform_review import Review
                    review=Review(w,message,rows)
                    if not review.exec():
                        return
                    accepted=review.accepted_rows()
                elif QMessageBox.question(w,'Mesh',shown(message),QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
                    accepted=[]
                else:
                    return
                await apply(w,kind,values,report['source'],report['target'],accepted)
            except Exception as exc:
                QMessageBox.warning(w,'Mesh',shown(exc))
                dialog.open()       # with everything that was typed
                if isinstance(dialog,QWidget):     # the keys are here again, so Escape closes it
                    dialog.activateWindow()
                    dialog.setFocus()
        return run
    for kind in ('scale','translate','rotate'):
        name='_'+kind+'Mesh'
        setattr(cls,name,routed(kind,getattr(cls,name)))
    init=cls.__init__
    @qasync.asyncSlot()
    async def undo(w):
        try:
            result=await revert(w,digest_of(current(w)))
            if not result['changed_settings']:
                return
            back,kept=transform_review.revert(w.su2_document.session.case,result['changed_settings'])
            for row in kept:
                w.appendConsole(shown(f"Mesh undo · {row['scope']} {row['key']} was edited later and stays unchanged\n"))
            text='\n'.join(f"{r['scope']} · {r['key']}: {r['proposed']} → {'absent' if r.get('absent') else r['current']}" for r in back)
            if back and QMessageBox.question(w,'Mesh',shown('Also restore these settings?\n\n'+text))==QMessageBox.Yes:
                restore_settings(w,back)
        except Exception as exc:
            QMessageBox.warning(w,'Mesh',shown(exc))
    def export(w):
        if not su2_results.active(w):
            return
        name,_=QFileDialog.getSaveFileName(w,'Export mesh','mesh.su2','SU2 mesh (*.su2)')
        if name:
            try:
                export_mesh(w,Path(name))
                w.appendConsole('Exported mesh '+name+'\n')
            except OSError as exc:
                QMessageBox.warning(w,'Export mesh',shown(exc))
    def asked(original):
        def open_window(w):
            """Say before the window opens why the mesh cannot be changed."""
            try:
                if su2_results.active(w):
                    current(w)
            except ValueError as exc:
                box=QMessageBox(QMessageBox.Warning,'Mesh',shown(exc),QMessageBox.Close,w)
                save=(box.addButton('Save Setup As New Project...',QMessageBox.ActionRole)
                      if w.su2_solution or getattr(w,'su2_frames',None) else None)
                box.exec()
                if save and box.clickedButton() is save:
                    w._saveAs()
                return
            original(w)
        return open_window
    for kind in ('Scale','Translate','Rotate'):
        name=f'_openMesh{kind}Dialog'
        if hasattr(cls,name):
            setattr(cls,name,asked(getattr(cls,name)))
    def setup(w):
        init(w)
        menu=w._ui.menuMesh
        undo_action=menu.addAction('Undo mesh transform',lambda:undo(w))
        save=menu.addAction('Export mesh…',lambda:export(w))
        def update():
            active=su2_results.active(w)
            from .button_state import action_state
            action_state(save,'' if active else 'Load a mesh first.')
            action_state(undo_action,'' if active and getattr(w,'su2_transform_undo',None)
                         else 'No mesh transform was made in this session.')
        menu.aboutToShow.connect(update)
    cls.__init__=setup

