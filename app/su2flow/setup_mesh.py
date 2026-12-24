"""Take the SU2 mesh out of the open project. Its bytes are kept under SU2Inputs first."""
import asyncio
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path,PureWindowsPath

FOLDER='removed-mesh'
ATTRIBUTES=('su2_geometry','su2_base','su2_snapshot','su2_blocks','su2_solution','su2_raw_mesh','su2_cgns_source',
            'su2_cell_sections','su2_handoff','su2_transform','su2_transform_undo','su2_replacement','su2_relative',
            'su2_quality_cache','su2_frames','su2_corotating')


def _same(path,digest):
    value=sha256()
    with path.open('rb') as stream:
        while part:=stream.read(1<<22):
            value.update(part)
    return value.hexdigest()==digest


def keep(base,raw,name):
    """Write one source into its own checksum folder. An existing copy is verified, never overwritten."""
    name=PureWindowsPath(name).name or 'mesh.su2'
    digest=sha256(raw).hexdigest()
    folder=base/FOLDER/digest
    for part in (base,base/FOLDER,folder):
        if part.is_symlink():
            raise ValueError('Invalid SU2 inputs directory.')
        part.mkdir(exist_ok=True)
    if folder.resolve().parent.parent!=base.resolve():
        raise ValueError('Invalid SU2 inputs directory.')
    target=folder/name
    if not (target.exists() or target.is_symlink()):
        temp=folder/('.'+name+'.part')
        stream=temp.open('xb')
        try:
            with stream:
                view=memoryview(raw)
                try:
                    for start in range(0,len(view),1<<22):
                        stream.write(view[start:start+(1<<22)])
                finally:
                    view.release()
                stream.flush()
                os.fsync(stream.fileno())
            temp.rename(target)    # fails on Windows if the name appeared meanwhile
        except BaseException:
            temp.unlink(missing_ok=True)    # this call made it; a kept part would block every retry
            raise
    if target.is_symlink() or not _same(target,digest):
        raise ValueError(f'{target.name} in {FOLDER} does not match the mesh. The mesh stays in the project.')
    return digest,target


def saved_views():
    """Names of saved Results objects that need this mesh, and hidden display groups that do not count."""
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    from .replacement_surfaces import groups
    whole={g.record.uuid for g in groups() if g.whole}
    names=[str(r.name) for r in GraphicsDB().getVisualReports().values()]
    hidden=[]
    for key,record in ScaffoldsDB().getScaffolds().items():
        if key in whole:
            hidden.append(record)
        else:
            names.append(str(record.name))
    return names,hidden


async def delete_mesh(window):
    from su2flow_ui.app import app
    from su2flow_ui.base.monitor.monitor import MonitorManager
    from su2flow_ui.base.region.regions_cache import regionCache
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    from su2flow_ui.coredb.coredb import CoreDB
    from su2flow_ui.coredb.project import Project
    from su2flow_ui.case_io.case_reader import CaseReader
    from su2flow_ui.services.mesh_dataset_provider import MeshDatasetProvider
    from su2flow_ui.services.region.region_service import RegionService
    import su2_results
    from .desktop_handoff import root
    from .desktop_quality import highlight
    from .desktop_transform import current
    from .desktop_viewport import tools

    raw=current(window)        # refuses a running job, attached results, another edit and the surface view
    if app.window is not window:
        raise ValueError('Another project window is active.')
    names,hidden=saved_views()
    if names:
        raise ValueError('Remove the saved Results objects of this mesh first: '+', '.join(names)+'.')
    geometry,project=window.su2_geometry,Path(Project.instance().path).resolve()
    base,cgns=root(),getattr(window,'su2_cgns_source',None)
    name=geometry[2].name
    window.su2_transform_busy=True
    try:
        digest,target=await asyncio.to_thread(keep,base,raw,name)
        kept=[target]
        if cgns is not None:
            kept.append((await asyncio.to_thread(keep,base,cgns,Path(name).stem+'.cgns'))[1])
        if (window.su2_geometry is not geometry or Path(Project.instance().path).resolve()!=project
                or window.su2_job.active):
            raise ValueError('The project changed. The mesh was not deleted.')
        for record in hidden:
            await ScaffoldsDB().removeScaffold(record)
        before=deepcopy(regionCache)
        saved=deepcopy(CoreDB().getElement('/regions'))
        window.su2_job.mesh_changed()
        try:
            with CoreDB() as db:
                db.clearRegions()
                MonitorManager.clearMonitors()
            RegionService.clear()
        except BaseException:
            with CoreDB():
                RegionService.commit((before,saved))
            raise
        highlight(window,None,[])
        su2_results.show_field(window)
        try:
            controller=tools(window)
            controller.clearSelection()
            controller.clearMeasurements()
        except ValueError:
            pass
        app.updateMeshModel(None,{},{})
        MeshDatasetProvider().clear()
        window.su2_fields.clear()
        window.su2_zone_menu.clear()
        window.su2_zone_menu.menuAction().setVisible(False)
        window.su2_cell_menu.clear()
        window.su2_times.clear()
        for name_ in ATTRIBUTES:
            window.__dict__.pop(name_,None)
        window.su2_cell_field=None
        window.su2_job.last=window.su2_job.last_mesh_hash=None
        CaseReader()._needsSetup=True
        Project.fileDB()._modifiedAfterSaved=True
        # Rebuild the pages without the automatic save, so the saved project keeps its mesh until the user saves.
        held=getattr(window,'_suppressOriginalWrite',False)
        window._suppressOriginalWrite=True
        try:
            window.meshUpdated()
        finally:
            window._suppressOriginalWrite=held
    finally:
        window.su2_transform_busy=False
    files=[p.relative_to(project).as_posix() for p in kept]
    window.renderingView().refresh()
    window.appendConsole(f'Removed SU2 mesh {name} from the project. A copy is in {files[0]}. '
                         'The SU2 configuration is unchanged.\n')
    return dict(name=name,sha256=digest,kept=files,cleared_su2flow_monitors=True)
