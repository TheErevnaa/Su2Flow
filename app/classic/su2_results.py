"""Expose a loaded SU2 snapshot as the named VTK blocks used by FoamFlow Results."""
from collections.abc import Mapping
from pathlib import Path
import qasync
from PySide6.QtWidgets import QFileDialog,QMessageBox
from vtkmodules.vtkCommonDataModel import vtkMultiBlockDataSet,vtkCompositeDataSet
from vtkmodules.vtkCommonCore import vtkDoubleArray
from core import load_trace,mesh_tools as native_mesh,result_data,source_store
from su2flow_ui.app import app
from su2flow_ui.coredb.project import Project
from su2flow_ui.case_io.case_reader import CaseReader,FileSystem,TimeMismatch
from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
from su2flow_ui.mesh.mesh_model import ActorInfo

def group(items):
    result=vtkMultiBlockDataSet()
    for i,(key,block) in enumerate(items):
        result.SetBlock(i,block)
        result.GetMetaData(i).Set(vtkCompositeDataSet.NAME(),key)
    return result

def display(blocks):
    """Named VTK blocks of one frame. Volumes are shared with ``blocks``."""
    from su2flow.surface_fields import for_display
    regions=[]
    for name,data in blocks.items():
        patches=group((n,for_display(actor.dataSet)) for n,actor in data['boundary'].items())
        parts=[('internalMesh',for_display(data['internalMesh'].dataSet)),('boundary',patches)]
        regions.append((name,group(parts)))
    return regions[0][1] if len(regions)==1 else group(regions)

class DisplayFrames(Mapping):
    """Time in seconds to display blocks, built on request from a frame store or a plain dict."""
    def __init__(self,source):
        self.source=source
        self.keys_={float(key):key for key in source}
        self.built={}

    def __getitem__(self,time):
        key=self.keys_[time]
        if hasattr(self.source,'derive'):
            return self.source.derive(key,'display',display)
        if key not in self.built:
            self.built[key]=display(self.source[key])
        return self.built[key]

    def __contains__(self,time):
        return time in self.keys_

    def __iter__(self):
        return iter(self.keys_)

    def __len__(self):
        return len(self.keys_)

class Snapshot:
    """A single snapshot has no physical time inferred from an iteration number."""
    def __init__(self,blocks):
        self.frames={0.:display(blocks)}
        self.time=0.

    @property
    def data(self):
        return self.GetOutput()

    def GetOutput(self):
        return self.frames[self.time]

    def GetTimeValues(self):
        values=vtkDoubleArray()
        for t in self.frames:
            values.InsertNextValue(t)
        return values

    def GetTimeValue(self):
        return self.time

    def SetTimeValue(self,t):
        if t not in self.frames:
            raise TimeMismatch(f'No data for {t}.')
        self.time=t

    def Update(self):
        # Materialized snapshots require no pipeline execution.
        return self.GetOutput()

    def Modified(self):
        self.GetOutput().Modified()

def active(window):
    return (window is not None and hasattr(window,'su2_geometry') and
            Project.loaded() and Project.instance().path==window.su2_geometry[0])

def publish(window,blocks):
    from su2flow.desktop_sensitivity import clear
    clear(window)
    window.su2_blocks=blocks
    window.su2_snapshot=Snapshot(blocks)
    CaseReader()._needsSetup=True
    from su2flow.desktop_general import mesh_loaded
    mesh_loaded(window)

async def load(window,path):
    """Copy and hash off the window thread, then publish. Cancel returns None and changes nothing."""
    import asyncio
    from tempfile import TemporaryDirectory
    from su2flow.desktop_series import indexed
    from su2flow.external_volume import materialize
    from su2flow.load_progress import loading
    from su2flow import import_worker,plot_histories
    check_target(window)
    settings=import_worker.state(window)[1:]
    geometry=window.su2_geometry
    name=Path(path).name
    try:
        # The settings of the project are read here, the file and its fields in a worker.
        host=import_worker.Host(window)
        host.su2_is_series=False
        with loading(window,'Result',f'Reading {name}…') as (stop,progress):
            with TemporaryDirectory(prefix='su2flow-convert-') as folder:
                # PVTU and SZPLT become one private VTU in mesh order before staging.
                source=await asyncio.to_thread(materialize,indexed(window,path),window.su2_base,
                                               geometry[1].zones[0].ndime,folder)
                staged=await asyncio.to_thread(source_store.stage,source,stop.is_set)
            found=await import_worker.in_worker(lambda *_:prepare_host(host,staged.path),stop,progress)
    except source_store.Cancelled:
        window.appendConsole(f'Loading {name} was canceled. The current result is unchanged.\n')
        return None
    except source_store.SourceChanged:
        raise ValueError('Solution changed during import') from None
    if not active(window) or window.su2_geometry is not geometry:
        raise ValueError('The mesh changed while the solution was loading.')
    for message in host.messages:
        window.appendConsole(message)
    if settings!=import_worker.state(window)[1:]:   # another view or configuration was chosen meanwhile
        shown=load_snapshot(window,staged.path)
        plot_histories.loaded(window,path)
        return shown
    import_worker.realize([found[0]])
    plot_histories.loaded(window,path)
    return load_snapshot(window,staged.path,found=found)

def region(window):
    from su2flow.project_store import ZoneSnapshot
    solution=getattr(window,'su2_solution',None)
    return solution.selected if isinstance(solution,ZoneSnapshot) else DEFAULT_REGION_NAME


def check_target(window):
    if not active(window):
        raise ValueError('Open a matching mesh first.')
    zone=window.su2_geometry[1].zones
    if len(zone)!=1:
        raise ValueError('Use Load point solution to assign one file per zone.')
    return zone[0]


def prepare(window,path):
    return prepare_region(window,path,check_target(window),DEFAULT_REGION_NAME,window.su2_base)


def prepare_host(host,path):
    """prepare for the detached copy of the window in a worker."""
    blocks,raw=prepare_region(host,path,host.su2_geometry[1].zones[0],DEFAULT_REGION_NAME,host.su2_base)
    if not isinstance(raw,bytes):   # a staged copy: keep its content and digest together
        raw=source_store.HashedBytes(raw,raw.digest,raw)
    return blocks,raw


def prepare_region(window,path,zone,name,base,moving=False):
    if Path(path).suffix.lower() not in ('.dat','.csv','.vtk','.vtu','.cgns'):
        raise ValueError('Expected a point CSV, restart, Tecplot ASCII, CGNS or serial VTK volume.')
    original=window.su2_blocks[name]
    # A staged frame is private and verified. Any other file is read once and compared afterwards.
    raw,digest=source_store.read(path)
    doc=getattr(window,'su2_document',None)
    def attach_to(base,zone):
        if Path(path).suffix.lower() in ('.vtk','.vtu'):
            from su2flow.volume_solution import attached
            return attached(path,base,moving=moving)
        if moving:
            raise ValueError('Moving mesh results require serial VTK or VTU volumes with connectivity.')
        from su2flow import tecplot_volume
        if Path(path).suffix.lower()=='.cgns':
            from su2flow import cgns_volume
            if len(window.su2_geometry[1].zones)!=1:
                raise ValueError('CGNS volume solutions require a single-zone project.')
            return cgns_volume.attached(raw,base,zone,doc.session.case.get('SOLVER').value if doc else None)
        if tecplot_volume.recognized(path,raw):
            return tecplot_volume.attached(raw,base,zone,doc.session.case.get('SOLVER').value if doc else None)
        if (doc and doc.session.case.get('SOLVER').value in ('FEM_LES','FEM_NAVIER_STOKES','FEM_EULER')
                and Path(path).suffix.lower()=='.dat'):
            from su2flow.dg_results import vertex_fields,attach
            corners={}
            columns=result_data.restart_columns(path)
            if len(next(iter(columns.values())))==sum(len(e)-1 for e in zone.elements) or len(next(iter(columns.values())))!=len(zone.points):
                columns=vertex_fields(zone,columns,corners=corners)
                window.appendConsole('DG Results · Element fields retain separate corner samples. Mean and range summarize incident elements.\n')
            data=result_data.attach_fields(base,columns,zone.ndime)
            if corners:
                attach(data,corners,zone)
            return data
        return result_data.read_solution(path,base,zone.ndime)
    from su2flow import mesh_scale
    # A saved result was accepted when it was loaded, whatever the unit system is now.
    us=None if doc is None or getattr(window,'su2_held',False) else mesh_scale.zone_us(doc.session.case,zone)
    data=mesh_scale.read(base,zone,attach_to,us=us,moving=moving)
    from su2flow.desktop_rotating import add
    data=add(window,data,len(window.su2_geometry[1].zones))
    # Map each compact patch through the original SU2 point indices.
    from vtk.util.numpy_support import vtk_to_numpy,numpy_to_vtk
    patches={}
    for marker in zone.markers:
        ids=native_mesh.marker_points(marker)
        old=original['boundary'][marker.name].dataSet
        poly=old.NewInstance()
        poly.CopyStructure(old)
        import numpy as np
        coords=vtk_to_numpy(data.GetPoints().GetData())[ids]
        before=vtk_to_numpy(old.GetPoints().GetData())
        rescaled=before.shape==coords.shape and any(
            np.array_equal(a/mesh_scale.INCHES,b) for a,b in ((before,coords),(coords,before)))
        if moving or rescaled or getattr(getattr(window,'su2_solution',None),'moving',False):
            from vtkmodules.vtkCommonCore import vtkPoints
            if len(ids)!=old.GetNumberOfPoints():
                raise ValueError('Cannot map the moving boundary '+marker.name)
            points=vtkPoints()
            points.SetData(numpy_to_vtk(coords,deep=True))
            poly.SetPoints(points)
        elif not np.array_equal(before,coords):
            raise ValueError('Cannot align boundary '+marker.name+' with the original point IDs.')
        for i in range(data.GetPointData().GetNumberOfArrays()):
            array=data.GetPointData().GetArray(i)
            field=numpy_to_vtk(vtk_to_numpy(array)[ids],deep=True)
            field.SetName(array.GetName())
            poly.GetPointData().AddArray(field)
        patches[marker.name]=ActorInfo(poly,lazy=True)
    blocks={name:dict(original,internalMesh=ActorInfo(data,lazy=True),boundary=patches)}
    source_store.unchanged(path,raw,digest,'Solution changed during import')
    if getattr(window,'su2_quality_cache',None):
        from su2flow.desktop_quality_fields import attach
        attach(blocks,window.su2_quality_cache)
    return blocks,raw

def load_snapshot(window,path,restore=False,found=None):
    """Publish a solution. ``found`` is what a worker has read from ``path``."""
    from su2flow_ui.services.mesh_dataset_provider import MeshDatasetProvider
    from su2flow_ui.services.results.results_service import ResultsService
    with load_trace.stage('solution',file=Path(path).name):
        blocks,raw=found if found is not None else prepare(window,path)
    data=blocks[DEFAULT_REGION_NAME]['internalMesh'].dataSet
    window.su2_times.clear()
    window.__dict__.pop('su2_frames',None)
    if not restore:
        MeshDatasetProvider().replace(blocks)
        ResultsService.instance().invalidate('Result loaded')
    if not isinstance(raw,bytes):   # a staged copy: keep its content and digest together
        raw=source_store.HashedBytes(raw,raw.digest,raw)
    window.su2_solution=(Path(path).suffix.lower(),raw)
    publish(window,blocks)
    window.appendConsole(f'Loaded {Path(path).name} · {data.GetPointData().GetNumberOfArrays()} point arrays\n')
    fields(window,data)
    return data

def install(cls):
    from su2flow import surface_fields
    surface_fields.install()
    from su2flow import surface_output
    surface_output.install()
    from su2flow import desktop_surface_vectors
    desktop_surface_vectors.install()
    from su2flow import desktop_surface_output
    desktop_surface_output.install()
    from su2flow import desktop_iso_values
    desktop_iso_values.install()
    from su2flow import desktop_series
    desktop_series.install(cls)
    from su2flow import desktop_images
    desktop_images.install()
    from su2flow import desktop_rotating
    desktop_rotating.install(cls)
    original_setup=CaseReader.setupReader
    async def setup(reader,source=None):
        if not active(app.window):
            return await original_setup(reader,source)
        if not reader._acquired:
            raise RuntimeError('Reader requires the Results lock')
        reader._caseRoot=FileSystem.caseRoot()
        reader._reader=app.window.su2_snapshot
        reader._source=source or 'su2'
        reader._needsSetup=reader._needsRefresh=False
        reader._infoGeneration=reader._cacheGeneration()
    CaseReader.setupReader=setup
    def route(method):
        async def invoke(reader,*args,**kwargs):
            if isinstance(reader._reader,Snapshot) and active(app.window):
                reader._reader=app.window.su2_snapshot
                reader._needsRefresh=False
                reader._infoGeneration=reader._cacheGeneration()
                return
            return await method(reader,*args,**kwargs)
        return invoke
    for method in ('_refreshInformation','updateMeshOnly','update'):
        setattr(CaseReader,method,route(getattr(CaseReader,method)))
    @qasync.asyncSlot()
    async def browse(window):
        if active(window) and len(window.su2_geometry[1].zones)>1:
            from su2flow.desktop_zone_results import browse as choose_zones
            choose_zones(window)
            return
        from su2flow.desktop_series import start_folder
        path,_=QFileDialog.getOpenFileName(window,'Load point solution',start_folder(window),'Result files (*.dat *.csv *.vtk *.vtu *.pvtu *.szplt *.vtm *.cgns)')
        if path:
            try:
                await load(window,path)
            except Exception as exc:
                QMessageBox.warning(window,'Result',str(exc))
    original=cls.__init__
    def init(window):
        original(window)
        from su2flow.desktop_sensitivity import clear as restore_view
        window._ui.menuView.addAction('Restore project view',lambda:restore_view(window))
        window.su2_zone_menu=window._ui.menuView.addMenu('Result zone')
        window.su2_zone_menu.menuAction().setVisible(False)
        window.su2_fields=window._ui.menuView.addMenu('Point field')
        from su2flow import file_menu
        file_menu.add(window,'Load point solution…',lambda:browse(window))
    cls.__init__=init
    reset=cls._resetForReload
    def clear(window,*args,**kwargs):
        from su2flow.desktop_sensitivity import clear as restore_view
        restore_view(window)
        if hasattr(window,'su2_geometry'):
            from su2flow.desktop_quality import highlight
            highlight(window,None,[])
            show_field(window)
            window.su2_fields.clear()
            window.su2_zone_menu.clear()
            window.su2_zone_menu.menuAction().setVisible(False)
            window.su2_cell_menu.clear()
            window.__dict__.pop('su2_quality_cache',None)
            window.su2_times.clear()
            window.__dict__.pop('su2_frames',None)
            for attr in ('su2_geometry','su2_base','su2_snapshot','su2_blocks','su2_solution','su2_raw_mesh','su2_cgns_source','su2_cell_sections','su2_handoff','su2_transform','su2_transform_undo','su2_replacement','su2_result_folder','su2_relative'):
                window.__dict__.pop(attr,None)
            CaseReader()._needsSetup=True
        return reset(window,*args,**kwargs)
    cls._resetForReload=clear

def scalar_actor(window,key,cell):
    from vtkmodules.vtkRenderingCore import vtkActor,vtkDataSetMapper
    from vtkmodules.vtkCommonCore import vtkLookupTable
    data=window.su2_blocks[region(window)]['internalMesh'].dataSet
    from su2flow import dg_results
    if not cell and key in dg_results.names(data):
        data=dg_results.element_grid(data,key)
    field=(data.GetCellData() if cell else data.GetPointData()).GetArray(key)
    if not field or field.GetNumberOfComponents()!=1:
        raise ValueError('Select a scalar field in the current snapshot.')
    mapper=vtkDataSetMapper()
    mapper.SetInputData(data)
    if cell:
        mapper.SetScalarModeToUseCellFieldData()
    else:
        mapper.SetScalarModeToUsePointFieldData()
    mapper.SelectColorArray(key)
    lut=vtkLookupTable()
    lut.SetHueRange(.667,0)
    lut.SetNumberOfTableValues(256)
    lut.Build()
    mapper.SetLookupTable(lut)
    limits=field.GetFiniteRange()
    if region(window)!=DEFAULT_REGION_NAME and getattr(window,'su2_frames',None):
        from su2flow.desktop_zone_results import scalar_range
        limits=scalar_range(window,region(window),key,cell)
        if limits is None:
            raise ValueError('The selected field has no finite values in this series.')
    held=getattr(window,'su2_film_range',None)      # a time film keeps one range (su2flow/desktop_series.py)
    if held and held[0]==(region(window),key,cell):
        limits=held[1]
    mapper.SetScalarRange(*limits)
    lut.SetTableRange(*limits)
    actor=vtkActor()
    actor.SetMapper(mapper)
    return actor,lut


def bar_title(window,key,cell,lut):
    """(title, table) of the colour bar of one field: its shown name and unit, and in a scaled run the
    numbers in real units. The 3D view and the exported field pictures both write this."""
    zone=region(window)
    table=lut
    if cell:
        from su2flow.desktop_quality_fields import label
        text=label(key).replace(' [','\n[')
    else:
        from su2flow.field_names import shown as words
        from su2flow.scaled_results import shown
        dg=key.startswith(('DG element ','DG range ','DG mean '))
        name=key.split(' ',2)[2] if dg else key
        found=shown(window,name,zone)
        unit=found.unit
        if found.factor!=1.0:                   # a scaled run in real units: only the numbers beside the bar
            from su2flow_ui.view.results.graphics import legend_units
            table=type(lut)()
            legend_units.copyScaled(lut,table,found.factor)
        text=key if dg else words(key)
        if unit:
            text=f'{text}\n[{unit}]'
    title=text if zone==DEFAULT_REGION_NAME else f'{zone}\n{text}'
    if getattr(getattr(window,'su2_solution',None),'moving',False):
        title=f"{zone} · moving\n{text.replace('_',' ')}"
    if zone!=DEFAULT_REGION_NAME and getattr(window,'su2_frames',None):
        title+=f'\n{window.su2_solution.time} s'
    return title,table


def show_field(window,key=None,cell=False):
    """Draw a named scalar on the shared canvas, without changing the camera.

    The new overlay is built first, so a field that fails leaves the view as it was."""
    from su2flow.desktop_sensitivity import clear
    props=[]
    if key is not None:
        from vtkmodules.vtkRenderingAnnotation import vtkScalarBarActor
        actor,lut=scalar_actor(window,key,cell)
        legend=vtkScalarBarActor()
        legend.SetLookupTable(lut)
        title,table=bar_title(window,key,cell,lut)
        legend.SetLookupTable(table)
        legend.SetTitle(title)
        legend.SetVerticalTitleSeparation(14)       # else the title lies on the top number
        legend.SetNumberOfLabels(5)
        legend.SetPosition(.85,.24)
        legend.SetWidth(.11)
        legend.SetHeight(.52)
        legend.UnconstrainedFontSizeOn()
        for text in (legend.GetTitleTextProperty(),legend.GetLabelTextProperty()):
            text.SetFontSize(18)
            text.ItalicOff()
            text.BoldOff()
            text.ShadowOff()
            text.SetBackgroundColor(.04,.06,.09)
            text.SetBackgroundOpacity(.78)
        from su2flow.field_bar import dress
        dress(window.renderingView(),legend,actor)
        props=[actor,legend]
    clear(window)
    view=window.renderingView()
    for prop in getattr(window,'su2_props',()):
        view.removeActor(prop)
    window.su2_props=props
    for prop in props:
        view.addActor(prop)
    window.su2_field=None if cell else key
    window.su2_cell_field=key if cell else None
    view.refresh()
    from su2flow.desktop_series import refresh_status
    refresh_status(window)

def fields(window,data):
    menu=window.su2_fields
    menu.clear()
    menu.addAction('Clear field',lambda:show_field(window))
    names=[]
    for i in range(data.GetPointData().GetNumberOfArrays()):
        array=data.GetPointData().GetArray(i)
        if array.GetNumberOfComponents()==1:
            name=array.GetName()
            names.append(name)
            menu.addAction(name,lambda checked=False,key=name:show_field(window,key))
    from su2flow import dg_results
    for name in dg_results.names(data):
        names.append(name)
        menu.addAction(name,lambda checked=False,key=name:show_field(window,key))
    from su2flow.run_volumes import left_out
    missing,note=left_out(window,region(window))
    if missing:     # a line to read, not a field: lists of fields skip disabled actions
        line=menu.addAction('Not in this compact restart: '+', '.join(missing))
        line.setEnabled(False)
        line.setToolTip(note)
        menu.setToolTipsVisible(True)
    selected=getattr(window,'su2_field',None)
    cell=getattr(window,'su2_cell_field',None)
    try:
        if cell and data.GetCellData().HasArray(cell):
            show_field(window,cell,cell=True)
        else:
            show_field(window,selected if selected in names else None)
    except Exception:
        show_field(window)      # the old overlay belongs to other data now
        raise
    from su2flow import quantity_annotations, quantity_state
    quantity_annotations.refresh()
    quantity_state.refresh(window)
    return names
