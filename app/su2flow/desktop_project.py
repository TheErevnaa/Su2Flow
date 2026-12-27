"""Extend the original FileDB snapshot and project load sequence."""
import asyncio
import copy
import logging
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox
from su2flow_ui.app import app
from su2flow_ui.coredb.project import Project, _Project
from su2flow_ui.coredb.filedb import FileDB, ProjectSaveError
from su2flow_ui.mesh.polymesh_loader import PolyMeshLoader
import su2_results
from .boundary_names import shown as plain_text
from . import project_store as store
from .desktop_api import project_changed

def state(window):
    doc=window.su2_document
    if not (doc.loaded or doc.session.case.modified or doc.pending or su2_results.active(window)):
        return None
    from .desktop_quality_fields import names
    from .collateral_publication import persistent_display
    display=persistent_display(window)
    if names(window):
        display=dict(point=display,cell=window.su2_cell_field,quality=names(window))
        if window.su2_quality_reoriented:
            display['qualityReoriented']=window.su2_quality_reoriented
    if getattr(window,'su2_replacement',None) and not getattr(window,'su2_transform',None):
        if not isinstance(display,dict):
            display=dict(point=display)
        display['replacement']=window.su2_replacement
    if getattr(window,'su2_relative',False):
        if not isinstance(display,dict):
            display=dict(point=display)
        display['relative']=True
    if getattr(window,'su2_corotating',False):
        if not isinstance(display,dict):
            display=dict(point=display)
        display['corotating']=True
    handoff=getattr(window,'su2_handoff',None)
    if handoff and '_revision_digest' in handoff:
        if not isinstance(display,dict):
            display=dict(point=display)
        display['handoff_revision']=handoff['_revision_digest']
        display['handoff_transformed']=bool(getattr(window,'su2_transform',None))
    from .setup_charts import saved as chart_record
    display=chart_record(window,display)
    raw=getattr(window,'su2_raw_mesh',None)
    source=getattr(window,'su2_cgns_source',None)
    if source is not None:
        from .cgns_sections import items
        if not items(window):
            source=None
    return (store.configs(doc.session.case),raw,
            getattr(window,'su2_solution',None),display,source)

def held(window):
    """``state`` for a file written later: no edit in the window changes it any more."""
    data=state(window)
    if data is None:
        return None
    records,mesh,solution,display,source=data
    return records,mesh,solution,copy.deepcopy(display),source

def replay(window,solution,folder,restore):
    """Decode the held solution again on this thread. desktop_restore.replay does it in a worker."""
    from . import desktop_restore,import_worker
    data=desktop_restore.decode(window,solution)
    with import_worker.publishing(window,not restore):
        desktop_restore.show(window,data,restore)

LOADING='The project is still loading.'
CLOSED='This project is closed. Its saved file is unchanged. Open the project again to go on.'
LOST=('The project file has no mesh and no case settings any more. Saving is disabled and the file is unchanged.')

def closed():
    """The window is emptied for the next project. Until that one is open, nothing may be saved."""
    if Project.loaded() and getattr(Project.instance(),'_fileDB',None) is not None:
        Project.fileDB().su2_error=CLOSED

def command_running(window):
    host=getattr(window,'_windowCommandHost',None)
    return host is not None and host._state.get('state') in ('running','switching')

def not_restored(window,db,text,box=True):
    """Leave the project without SU2 data. Saving stays off, so the file keeps what it holds."""
    note=getattr(getattr(window,'_project',None),'notReopenedNote',None)
    text=(note() if note else '')+text      # after Save As: the files are saved
    db.su2_error=text
    window.appendConsole(plain_text(text+'\n'))
    host=getattr(window,'_windowCommandHost',None)
    told=host is not None and host.takesError('Project',text)     # an API command reads it there
    window.hideLoadingOverlay()
    if told:
        if host._state.get('state')!='running':       # Save As decides its own end state
            host._state={**host._state,'state':'failed','reason':'not_restored'}
    elif box:
        QMessageBox.critical(window,'Project',plain_text(text))

def rediscover(window):
    """Runs are matched to the mesh, so look again now that it is there."""
    job=getattr(window,'su2_job',None)
    if job is None or job.active:
        return
    from . import desktop_console,desktop_residuals
    job.discover()
    desktop_console.restore(window)
    asyncio.ensure_future(desktop_residuals.refresh(job,restore=True))

def lighten(db):
    """The window holds the SU2 data now. Without it in the working copy, an edit does not copy the mesh each time."""
    try:
        db.dropFromWorkingCopy(store.ROOT)
    except Exception:       # the working copy stays as it was
        logging.getLogger(__name__).warning('Could not reduce the working copy',exc_info=True)

KEEP=' Saving is disabled and the file is unchanged. Open the project again to load it.'

async def failed(window,db,project,exc):
    """The SU2 data of the project file could not be read. A whole configuration.h5.bak is offered in its place."""
    keep=KEEP
    text=f"Cannot restore embedded data. {str(exc).rstrip('.')}."
    from . import project_backup
    saved=await asyncio.to_thread(project_backup.whole,project)
    if saved:
        db.su2_error=text+keep
        if not command_running(window):
            # After this task has ended, so the question can close and open projects.
            QTimer.singleShot(0,lambda:asyncio.ensure_future(project_backup.offer(window,db,project,text,saved,text+keep)))
            return
        text+=f' {project_backup.NAME} in the project folder is whole. Open the project by hand to restore it.'
    text+=keep
    if command_running(window):      # no box: the command reads it in its status
        not_restored(window,db,text)
        return
    # After this task has ended, so the message box can run its own event loop.
    QTimer.singleShot(0,lambda:not_restored(window,db,text))
    db.su2_error=text

async def restore(window,db,source,project,opened):
    """Load the embedded project in a worker, then continue the original opening sequence."""
    from core.source_store import Cancelled
    from .desktop_restore import load
    try:
        shown=await load(window,db,source,project)
        if shown:
            window.su2_transform_busy=True
            await asyncio.to_thread(lighten,db)
    except Cancelled:
        not_restored(window,db,'Loading the project was cancelled.'+KEEP,box=False)
        return
    except Exception as exc:
        logging.getLogger(__name__).exception('Could not restore the project')
        await failed(window,db,project,exc)
        return
    finally:
        window.su2_transform_busy=False
    if not shown:
        return      # another project is open by now
    del db.su2_error
    task=opened(window)
    rediscover(window)
    if task is not None:
        await task

def install(cls):
    from su2flow_ui.core_utils import project_path_check as paths
    from .project_paths import check_spaces
    if not getattr(paths.checkProjectPath,'su2_spaces',False):
        original_check=paths.checkProjectPath
        def check_path(path):
            return check_spaces(path,original_check)
        check_path.su2_spaces=True
        paths.checkProjectPath=check_path
    from su2flow_ui.coredb import temp_project
    temp_project.TEMP_PREFIX='su2flow_tmp_'
    temp_project.TEMP_SUFFIX='.su2flow'
    temp_project.MARKER_NAME='.su2flow_temp_project'
    temp_project.LOCK_NAME='.su2flow_temp_project.lock'
    matches=temp_project._hasAppName
    def is_temp_name(name):
        if not matches(name):
            return False
        folder=temp_project.tempRoot()/name
        marker=folder/temp_project.MARKER_NAME
        return not folder.is_symlink() and marker.is_file() and not marker.is_symlink()
    temp_project._hasAppName=is_temp_name
    has_work=cls._tempProjectHasWorkToSave
    def check_work(window):
        if hasattr(window,'su2_document') and state(window) is not None:
            return True
        return has_work(window)
    cls._tempProjectHasWorkToSave=check_work
    from su2flow_ui.services.autosave import AutosaveService
    from .recovery import snapshot as recovery_snapshot,write_recovery
    original_stamp=AutosaveService._stamp
    original_write=AutosaveService._write

    def stamp(service,db):
        base=original_stamp(service,db)
        window=app.window
        data=None
        if (window is not None and Project.loaded() and db is Project.fileDB()
                and hasattr(window,'su2_document')):
            data=recovery_snapshot(held(window),window.su2_document.pending)
        from . import report_fields,shown_view
        title_page=report_fields.kept() if data is not None else None
        # The camera moves all the time: a new view alone writes no new copy, so it is not in the stamp.
        service.su2_view=shown_view.capture(window) if data is not None else None
        return base,db.recoveryEpoch,data,title_page

    async def write(service,db,xml,epoch,stamp):
        if stamp[2] is None:
            return await original_write(service,db,xml,epoch,stamp)
        view=service.su2_view
        class Recovery:
            recoveryPath=db.recoveryPath
            def writeRecovery(self,xml,epoch):
                return write_recovery(db,stamp[2],xml,epoch,stamp[3],view)
        return await original_write(service,Recovery(),xml,epoch,stamp)

    AutosaveService._stamp=stamp
    AutosaveService._write=write
    blocked=cls._autosaveBlocked
    cls._autosaveBlocked=lambda w:blocked(w) or getattr(w,'su2_transform_busy',False)
    reopen = _Project._reopenAt
    async def reopen_saved(project, new_path):
        previous = project.path
        result = await reopen(project, new_path)
        window = app.window
        if getattr(window, '_project', None) is project:
            if getattr(window, 'su2_api', None) is not None:
                window.su2_api.root = Path(project.path).resolve()
            handler = getattr(window, '_handler', None)
            filename = getattr(handler, 'baseFilename', None)
            if filename and Path(filename).parent == previous and previous != project.path:
                window._swapLogHandler()
        return result
    _Project._reopenAt = reopen_saved

    from su2flow_ui.base.region import regions_cache
    def boundaries(region):
        window=app.window
        if su2_results.active(window):
            for name,zone in zip(window.su2_blocks,window.su2_geometry[1].zones):
                if name==region:
                    result={}
                    offset=0
                    for marker in zone.markers:
                        result[marker.name]=dict(startFace=offset,nFaces=len(marker.cells),type='patch')
                        offset+=len(marker.cells)
                    return result
        raise ValueError(f'No region named {region!r}')
    regions_cache.boundaryFaces=boundaries
    opened=cls._projectOpened
    async def notes(window,db,task):
        from .unused_settings import tell
        from .desktop_old_fits import tell as tell_fits
        first=not getattr(db,'su2_unused_told',False)
        await tell(window,db,task)
        if first and Project.loaded() and Project.fileDB() is db and not hasattr(db,'su2_error'):
            document=window.su2_document
            if getattr(document,'su2_asked',None) is not document.session:      # asked when the configuration was opened
                tell_fits(document,box=not command_running(window))
            document.tell_unknown()
    def follow(window):
        task=load(window)
        host=getattr(window,'_windowCommandHost',None)
        if task is not None and host is not None:
            host.loadStarted(task)
        window.su2_unused_note=asyncio.ensure_future(notes(window,Project.fileDB(),task))
        return task
    def load(window):
        db=Project.fileDB()
        window.su2_last_view=None    # A26: the view of another project
        window.su2_report_title={}
        source=db.workingCopyPath
        try:
            if not (source.is_file() and store.embedded(source)):
                from . import run_rebuild
                return run_rebuild.opened_without(window,db,opened,follow_restore)
        except Exception as exc:
            db.su2_error=f'Cannot restore embedded data. {exc} Saving is disabled.'
            return asyncio.ensure_future(damaged(window,db,exc))
        return asyncio.ensure_future(follow_restore(window,db))
    def follow_restore(window,db):
        """The coroutine that reads the working copy. Nothing may save, edit or run until it has."""
        project_changed(window)
        db.su2_error=LOADING
        window.su2_transform_busy=True
        return restored(window,db)
    async def damaged(window,db,exc):
        await failed(window,db,Project.instance().path,exc)
    async def restored(window,db):
        from . import run_rebuild
        await restore(window,db,db.workingCopyPath,Project.instance().path,opened)
        asyncio.ensure_future(run_rebuild.offer(window,db,quiet=command_running(window)))
    cls._projectOpened=follow

    load_vtk=PolyMeshLoader.loadVtk
    async def vtk(loader):
        window=app.window
        if not su2_results.active(window):
            return await load_vtk(loader)
        await loader._updateMeshModel(window.su2_blocks)
        if getattr(getattr(window,'su2_solution',None),'moving',False):
            from .desktop_motion import bind_patches
            bind_patches(window,window.su2_blocks,True)
        db=Project.fileDB()
        key=getattr(db,'su2_display',None)
        if window.su2_cell_field:
            su2_results.show_field(window,window.su2_cell_field,cell=True)
        elif key:
            su2_results.show_field(window,key)
        db.su2_saved=state(window)
        window.appendConsole('Restored viewport.\n')
    PolyMeshLoader.loadVtk=vtk
    load_at_open=PolyMeshLoader.loadAtOpen
    async def at_open(loader,load_graphics,run_cancelable):
        if not su2_results.active(app.window):
            return await load_at_open(loader,load_graphics,run_cancelable)
        # The mesh is embedded in the project. There is no OpenFOAM boundary or time cache to read.
        await load_graphics()
        return await run_cancelable(loader.loadVtk())
    PolyMeshLoader.loadAtOpen=at_open

    snapshot=FileDB._snapshot
    def capture(db,path):
        window=app.window
        if not (Project.loaded() and db is Project.fileDB() and hasattr(window,'su2_document')):
            return snapshot(db,path)
        if getattr(db,'su2_moving',False) and getattr(window,'su2_transform_busy',False):
            raise ProjectSaveError('Wait for Save As to finish before saving.')
        if getattr(window,'su2_transform_busy',False):
            raise ProjectSaveError('Wait for the mesh update to finish before saving.')
        if hasattr(db,'su2_error'):
            raise ProjectSaveError(db.su2_error)
        if state(window) is None:
            return snapshot(db,path)
        try:
            window.su2_document.current()
            data=held(window)
            from . import shown_view
            view=shown_view.capture(window)
            from . import report_fields
            title_page=report_fields.kept()
            def finish(target):
                try:
                    store.append(target,*data)
                    shown_view.write(target,view)
                    report_fields.write(target,title_page)
                except Exception as exc:
                    raise ProjectSaveError(f'Cannot save project. {exc}') from exc
            job=snapshot(db,path)
            job.finish,job.held=finish,data
            return job
        except Exception as exc:
            raise ProjectSaveError(f'Cannot save project. {exc}') from exc
    FileDB._snapshot=capture
    saved=FileDB._markSaved
    def mark(db,job):
        saved(db,job)
        if job.held is not None:
            db.su2_saved=job.held
        saved_mark.saved(app.window)
    FileDB._markSaved=mark
    from . import saved_mark
    start=cls.__init__
    def with_saved_mark(window,*args,**kwargs):
        start(window,*args,**kwargs)
        saved_mark.attach(window)
    cls.__init__=with_saved_mark
    changed=FileDB.changedSince
    def changed_since(db,job):
        window=app.window
        return changed(db,job) or (job.held is not None and
            (bool(window.su2_document.pending) or getattr(window,'su2_transform_busy',False)
                 or saved_mark.settings_of(state(window))!=saved_mark.settings_of(job.held)))
    FileDB.changedSince=changed_since
    save_as=FileDB.saveAsInBackground
    written=FileDB._written
    async def save_as_beside(db,directory):
        # The window moves to the copy next. Mesh edits, runs, closing and a second Save As wait for it.
        db.su2_moving=True
        try:
            return await save_as(db,directory)
        finally:
            del db.su2_moving
    async def write(db,future):
        if not getattr(db,'su2_moving',False) or not hasattr(app.window,'su2_document'):
            return await written(db,future)
        window=app.window
        window.su2_transform_busy=True
        try:
            return await written(db,future)
        finally:
            window.su2_transform_busy=False
    FileDB.saveAsInBackground=save_as_beside
    FileDB._written=write

    modified=_Project.isModified.fget
    def dirty(project):
        # A project that did not load cannot be saved, so leaving it asks nothing.
        error=getattr(getattr(project,'_fileDB',None),'su2_error',LOADING)
        if error not in (LOADING,CLOSED):
            return project.isTempProject        # leaving a temporary one removes its folder: that is asked
        if modified(project):
            return True
        window=app.window
        if not (getattr(project,'_fileDB',None) and project is getattr(window,'_project',None)
                and hasattr(window,'su2_document')):
            return False
        data=state(window)
        return bool(window.su2_document.pending or (project.isTempProject and data is not None)
                    or saved_mark.settings_of(data)
                    !=saved_mark.settings_of(getattr(project._fileDB,'su2_saved',None)))
    _Project.isModified=property(dirty)
