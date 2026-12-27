"""Native SU2 geometry for the original desktop actor and region services."""
import asyncio
from copy import deepcopy
from pathlib import Path
from typing import NamedTuple
import numpy as np
import qasync
from PySide6.QtWidgets import QFileDialog,QMessageBox
from vtkmodules.vtkCommonDataModel import vtkPolyData
from vtkmodules.vtkFiltersGeometry import vtkGeometryFilter
from core import load_trace,mesh_tools,source_store
from core.mesh_arrays import PointTable
from core import mesh_tools as native_mesh    # mesh_tools is replaced by the native FEM reader
from su2flow import planar_view,su2_reading
from su2flow_ui.base.region.regions_cache import regionCache
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.boundary_db import GeometricalType
from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
from su2flow_ui.mesh import mesh_model
from su2flow_ui.mesh.mesh_model import ActorInfo
from su2flow_ui.mesh.polymesh_loader import PolyMeshLoader,defaultBoundaryType
from su2flow_ui.coredb.project import Project
from su2flow_ui.services.region.region_service import RegionService

async def _unless(stop,work,*args):
    """Result of ``work`` from a worker thread. After Cancel the caller goes on at once and the worker,
    which only has private data, ends at its next check."""
    task=asyncio.ensure_future(asyncio.to_thread(work,*args))
    task.add_done_callback(lambda t:t.cancelled() or t.exception())      # read here, also when nobody waits
    while not (await asyncio.wait([task],timeout=.02))[0]:
        source_store.check_cancel(stop.is_set)
    source_store.check_cancel(stop.is_set)
    return task.result()


async def load(window, path):
    if coredb.CoreDB().hasMesh():
        import su2_results
        if su2_results.active(window):
            from su2flow.desktop_replace import browse
            return await browse(window,path)
        raise ValueError('Open an empty project before importing another mesh.')
    from su2flow.load_progress import loading
    project=Project.instance().path
    preview=Preview(window)
    raw=None
    try:
        # Everything up to install_mesh works on a private copy. The open project is untouched.
        with loading(window,'Mesh',f'Reading {Path(path).name}…') as (stop,progress):
            raw=await _unless(stop,source_store.hold,path,stop.is_set)
            names=await _unless(stop,su2_reading.review,raw.stored.path,stop.is_set,Path(path).name)
            first=None
            if len(raw)>=PREVIEW_BYTES:
                first=await _unless(stop,boundary_preview,raw.stored,stop.is_set)
                preview.show(first)
                cells=first and any(map(planar_view.only_lines,first.surfaces.values()))
                progress.setLabelText(f'Checking {Path(path).name}…'+
                                      ('\nThe boundaries are shown now. The cells follow when the file has been read.' if cells else ''))
                for _ in range(3):      # the first frames are drawn before a worker competes with them
                    await asyncio.sleep(.01)
            mesh,_,reports=await _unless(stop,read_source,raw.stored.path,stop.is_set,first)
            built=await _unless(stop,apart(window,mesh,first,stop.is_set))
            if Project.instance().path!=project:
                raise ValueError('The project changed while the mesh was loading.')
        reports=await install_mesh(window,path,mesh,raw,reports,built,preview)
        for text in names:
            window.appendConsole(text+'\n')
        if any(not zone.markers for zone in mesh.zones):
            window.appendConsole(NO_BOUNDARIES+'\n')
        if names:
            reports[0]['reading']=names
        return reports
    except source_store.Cancelled:
        window.appendConsole(f'Loading {Path(path).name} was canceled. The project is unchanged.\n')
        return None
    except source_store.SourceChanged:
        raise ValueError('Mesh changed during import') from None
    except (ValueError,IndexError,KeyError) as exc:
        # the reader's own words ('list index out of range') say neither the file nor the line
        found='' if raw is None or isinstance(exc,su2_reading.MeshTextError) else su2_reading.broken(raw.stored.path,Path(path).name)
        if found:
            raise ValueError(found) from exc
        raise
    finally:
        preview.clear()


#: smaller files appear at once, so a separate boundary pass would only add time
PREVIEW_BYTES=64*1024*1024


def read_source(path,cancelled=None,first=None):
    """Parse and verify a private copy. Native FEM files keep their own reader.

    What ``boundary_preview`` read from the same copy is not read again."""
    from su2flow.fem_mesh import encoded
    with Path(path).open('rb') as stream:
        special=encoded(stream)
    return mesh_tools.load(path) if special else native_mesh.load(path,cancelled,first and first.known)


class First(NamedTuple):
    """The markers of a file before its volume is read."""
    surfaces: dict          # (zone ID, marker name) to its surface
    known: object=None      # what the full read may take over


def boundary_preview(staged,cancelled=None):
    """Marker surfaces for a first look, or None when the file needs the full reader."""
    from core.multizone_mesh import parse_su2_boundaries,read_surfaces
    from su2flow.fem_mesh import encoded
    with staged.path.open('rb') as stream:
        if encoded(stream):
            return None
    try:
        with load_trace.stage('boundary preview'):
            known=read_surfaces(staged.path,cancelled)
            mesh=known.mesh if known else parse_su2_boundaries(staged.path,cancelled)
            result={}
            for zone in mesh.zones:
                for marker in zone.markers:
                    source_store.check_cancel(cancelled)
                    if not marker.cells or (zone.zone_id,marker.name) in result:
                        continue
                    if known:
                        data=first_surface(zone,marker)
                    else:
                        ids=native_mesh.marker_points(marker)
                        if ids[0]<0 or ids[-1]>=zone.npoints:
                            return None
                        data=surface(mesh,zone,marker)
                    data.GetBounds()        # later the window draws it while a worker reads it
                    result[zone.zone_id,marker.name]=data
            return First(result,known)
    except (ValueError,IndexError):
        return None     # the full read reports the fault


def first_surface(zone,marker):
    """``surface`` from the few points that the first look has read."""
    used,ids=marker.cells.compact()
    held=zone.points
    return outer(native_mesh.unstructured(held.coords[np.searchsorted(held.ids,used)],marker.cells,ids))


def verified(mesh,first):
    """The first surfaces that equal those of the fully read and checked mesh."""
    if first is None or first.known is None or len(first.known.mesh.zones)!=len(mesh.zones):
        return {}
    result={}
    for zone,early in zip(mesh.zones,first.known.mesh.zones):
        # the line parser may have had to read the volume, and then nothing is shared
        if not isinstance(zone.points,PointTable) or not np.array_equal(zone.points.array[early.points.ids],early.points.coords):
            continue
        for marker,seen in zip(zone.markers,early.markers):
            key=zone.zone_id,marker.name
            if marker.cells is seen.cells and key in first.surfaces:
                result[key]=first.surfaces[key]
    return result


class Preview:
    """Unverified marker surfaces on the canvas. They never enter the project.

    ``handover`` gives their actors to the finished mesh, so the graphics card gets each surface once."""
    def __init__(self,window):
        self.window=window
        self.infos={}

    def show(self,first):
        view=self.window.renderingView()
        self.infos={key:ActorInfo(data,lazy=True) for key,data in first.surfaces.items()} if first else {}
        for info in self.infos.values():
            mesh_model.dress(info.face,view)
            view.addActor(info.face)
        if self.infos:
            view.fitCamera()

    def handover(self,mesh,blocks):
        """Use the actors on the canvas for the surfaces that the finished mesh shares with them."""
        for zone,block in zip(mesh.zones,blocks.values(),strict=True):
            for name,info in block['boundary'].items():
                shown=self.infos.get((zone.zone_id,name))
                if shown is not None and shown.dataSet is info.dataSet:
                    if info.feature is not None:
                        shown.useFeature(info.feature)
                    block['boundary'][name]=shown

    def clear(self,blocks=None):
        """Take the preview away, except the actors that the installed mesh shows itself."""
        view=self.window.renderingView()
        kept=set()
        if (blocks is not None and view.isModelVisible()
                and view.renderingMode()!=mesh_model.DisplayMode.DISPLAY_MODE_FEATURE):
            kept={id(info) for block in blocks.values() for info in block['boundary'].values()}
        for info in self.infos.values():
            if id(info) not in kept:
                view.removeActor(info.face)
        self.infos={}


def apart(window,mesh,first=None,cancelled=lambda:False):
    """``build`` as a job for a worker thread. ``finish`` completes the result on the window thread."""
    from su2flow import import_worker
    import_worker._defer()
    edges=window.renderingView().renderingMode()==mesh_model.DisplayMode.DISPLAY_MODE_FEATURE
    def work():
        with import_worker.deferring(cancelled),load_trace.stage('actors'):
            blocks,boundaries=build(mesh,verified(mesh,first))
            for block in blocks.values():
                block['internalMesh'].dataSet.GetBounds()
                for item in block['boundary'].values():
                    source_store.check_cancel(cancelled)
                    item.dataSet.GetBounds()
                    if edges:
                        own=vtkPolyData()       # the window may draw the surface at the same time
                        own.ShallowCopy(item.dataSet)
                        item.options['featureEdges']=mesh_model.featureEdgesOf(own)
            return blocks,boundaries
    return work


async def build_apart(window,mesh):
    return await asyncio.to_thread(apart(window,mesh))


def finish(built):
    """(blocks, boundaries) of ``build_apart`` with their actors."""
    from su2flow.import_worker import realize
    realize([built[0]])
    return built


async def install_mesh(window,path,mesh,raw,reports,built=None,preview=None):
    if coredb.CoreDB().hasMesh():
        raise ValueError('Open an empty project before importing separate meshes.')
    if built is None:
        project=Project.instance().path
        built=await build_apart(window,mesh)
        if Project.instance().path!=project or coredb.CoreDB().hasMesh():
            raise ValueError('The project changed while the mesh was loading.')
    blocks,boundaries=finish(built)
    if preview is not None:
        preview.handover(mesh,blocks)
    before=deepcopy(regionCache)     # the loader clears the shared cache in place
    saved=deepcopy(coredb.CoreDB().getElement('/regions'))
    loader=PolyMeshLoader()
    try:
        with load_trace.stage('publish'):
            await loader._updateDBAsync(blocks,boundaries)
            await loader._updateMeshModel(blocks)
    except BaseException:
        # Leave the project as it was opened, without regions of a mesh that never arrived.
        with coredb.CoreDB():
            RegionService.commit((before,saved))
        raise
    if preview is not None:
        preview.clear(blocks)
    publish(window,path,mesh,blocks,raw)
    window.renderingView().fitCamera()
    window._navigatorView.updateEnabled()
    window._shell.refreshOutline()
    window.appendConsole(f'Loaded mesh {path}\n')
    check(window)
    return reports

def outer(data):
    geom=vtkGeometryFilter()
    geom.SetInputData(data)
    geom.Update()
    return geom.GetOutput()

def surface(mesh,zone,marker):
    return outer(native_mesh.grid(mesh,zone.zone_id,marker.name))

def build(mesh,ready={}):
    """Blocks and boundaries. ``ready`` holds surfaces of this mesh that exist already."""
    blocks={}
    boundaries={}
    for zone in mesh.zones:
        name=DEFAULT_REGION_NAME if len(mesh.zones)==1 else f'zone{zone.zone_id}'
        patches={}
        info={}
        offset=0
        for marker in zone.markers:
            patches[marker.name]=ActorInfo(ready.get((zone.zone_id,marker.name)) or surface(mesh,zone,marker),lazy=True)
            info[marker.name]=dict(type='patch',startFace=offset,nFaces=len(marker.cells),
                                  bctype=defaultBoundaryType(marker.name,GeometricalType.PATCH))
            offset+=len(marker.cells)
        blocks[name]=dict(internalMesh=ActorInfo(mesh_tools.grid(mesh,zone.zone_id),lazy=True),
                          boundary=patches,zones={'cellZones':{}})
        boundaries[name]=info
    return blocks,boundaries

def publish(window,path,mesh,blocks,raw):
    window.__dict__.pop('su2_quality_cache',None)
    window.su2_cell_menu.clear()
    window.su2_cell_field=None
    window.su2_transform=window.su2_transform_undo=window.su2_replacement=None
    if getattr(window,'su2_job',None):
        prior=getattr(window,'su2_raw_mesh',None)
        if prior is not None and prior!=raw:
            window.su2_job.mesh_changed()
        window.su2_job.zone_last=None
    window.su2_cell_sections=None
    window.su2_cgns_source=None
    window.su2_raw_mesh=raw
    window.su2_solution=None
    window.su2_zone_menu.clear()
    window.su2_zone_menu.menuAction().setVisible(False)
    window.__dict__.pop('su2_base',None)
    window.su2_geometry=(Project.instance().path,mesh,Path(path))
    from su2flow_ui.view.main_window.menu.mesh import check_mesh_parser
    from su2flow_ui.view.mesh_strip import MeshStrip
    check_mesh_parser.publishResult(None)       # the last check belongs to the mesh before
    for strip in window.findChildren(MeshStrip) if hasattr(window,'findChildren') else ():
        strip.refreshFromCase()
    import su2_results
    if len(mesh.zones)==1:
        window.su2_base=blocks[DEFAULT_REGION_NAME]['internalMesh'].dataSet
    su2_results.publish(window,blocks)

def check(window):
    root,mesh,path=window.su2_geometry
    if root!=Project.instance().path:
        raise ValueError('Mesh belongs to another project')
    reports=mesh_tools.check(mesh)
    for row in reports:
        window.appendConsole(f"Connectivity check · {path.name} · zone {row['zone']} · {row['points']} points · {row['cells']} elements · {len(row['markers'])} boundaries · {row['unused_points']} unused points · {row['coincident_points']} coincident points\n")
    return reports

NO_BOUNDARIES='The mesh has no boundaries (NMARK is missing or 0), so no boundary conditions can be set.'


def warn_no_boundaries(window,reports):
    """A box for a person who loaded the file. The console says it for every way of loading."""
    if reports and any(not row['markers'] for row in reports):
        QMessageBox.warning(window,'Mesh',NO_BOUNDARIES)

def install(cls):
    original=cls._runCheckMesh
    def run(window,*_):
        if not hasattr(window,'su2_geometry') or window.su2_geometry[0]!=Project.instance().path:
            return original(window)
        native_mesh.forget(window.su2_geometry[1])     # the person asked for a new traversal
        check(window)
        from su2flow_ui.view.main_window.menu.mesh.mesh_quality_dialog import openMeshQualityDialog
        window._dialog=openMeshQualityDialog(window)
    cls._runCheckMesh=run
    @qasync.asyncSlot()
    async def browse(window):
        path,_=QFileDialog.getOpenFileName(window,'Load mesh','','SU2 mesh (*.su2)')
        if path:
            try:
                warn_no_boundaries(window,await load(window,path))
            except Exception as exc:
                QMessageBox.warning(window,'Mesh',str(exc))
    init=cls.__init__
    def setup(window):
        init(window)
        if load_trace.enabled():
            from su2flow.load_heartbeat import start
            start(window)
        menu=window._ui.menuLoadMesh
        menu.addAction('SU2 mesh (*.su2)…',lambda:browse(window))
        from su2flow.desktop_cgns import browse as browse_cgns
        menu.addAction('Convert CGNS mesh (.su2)…',lambda:browse_cgns(window))
        from su2flow.desktop_zone_meshes import browse as browse_zones
        menu.addAction('Zone meshes…',lambda:browse_zones(window))
    cls.__init__=setup
