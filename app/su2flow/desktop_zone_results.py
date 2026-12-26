"""Load all regions atomically and select the active scalar overlay."""
from pathlib import Path
from PySide6.QtWidgets import (QDialogButtonBox,QFileDialog,QFormLayout,
                               QHBoxLayout,QLabel,QLineEdit,QPushButton,QCheckBox)
from PySide6.QtCore import Qt
from su2flow_ui.services.mesh_dataset_provider import MeshDatasetProvider
from su2flow_ui.services.results.results_service import ResultsService
from core import load_trace,mesh_tools,source_store
import su2_results as results
from .boundary_names import shown
from . import import_worker
from .project_store import ZoneSnapshot


def scalar_range(window,name,key,cell=False):
    import math
    frames=getattr(window,'su2_frames',None) or {'':window.su2_blocks}
    limits=[]
    if hasattr(frames,'range'):     # kept per frame, so evicted volumes are not read again
        limits=[v for v in (frames.range(k,name,key,cell) for k in frames) if v is not None]
        frames={}
    for blocks in frames.values():
        data=blocks[name]['internalMesh'].dataSet
        arrays=data.GetCellData() if cell else data.GetPointData()
        field=arrays.GetArray(key)
        if field is not None and field.GetNumberOfComponents()==1:
            low,high=field.GetFiniteRange()
            if low<=high and math.isfinite(low) and math.isfinite(high):
                limits.append((low,high))
    if limits:
        return min(a for a,_ in limits),max(b for _,b in limits)
    return None


def info(window):
    snapshot=getattr(window,'su2_solution',None)
    if not results.active(window) or not isinstance(snapshot,ZoneSnapshot):
        return dict(selected=None,zones={})
    zones={}
    for name,block in window.su2_blocks.items():
        grid=block['internalMesh'].dataSet
        arrays=grid.GetPointData()
        zones[name]=dict(points=grid.GetNumberOfPoints(),cells=grid.GetNumberOfCells(),
                         fields=[arrays.GetArrayName(i) for i in range(arrays.GetNumberOfArrays())
                                 if arrays.GetArray(i).GetNumberOfComponents()==1])
    return dict(selected=snapshot.selected,zones=zones,time=snapshot.time,moving=snapshot.moving,
                ranges={key:scalar_range(window,snapshot.selected,key)
                        for key in zones[snapshot.selected]['fields']})


def fit(window):
    zone=info(window)['selected']
    if zone is None:
        raise ValueError('Choose a loaded result zone.')
    grid=window.su2_blocks[zone]['internalMesh'].dataSet
    renderer=window.renderingView()._view.renderer()
    bounds=grid.GetBounds()
    if window.su2_solution.moving:
        from vtkmodules.vtkCommonDataModel import vtkBoundingBox
        box=vtkBoundingBox()
        box.AddBounds(bounds)
        frames=getattr(window,'su2_frames',{})
        for key in frames:
            box.AddBounds(frames.bounds(key,zone) if hasattr(frames,'bounds') else
                          frames[key][zone]['internalMesh'].dataSet.GetBounds())
        index=list(window.su2_blocks).index(zone)
        from .mesh_scale import matching
        box.AddBounds(matching(mesh_tools.grid(window.su2_geometry[1],index),grid).GetBounds())
        box.Inflate(box.GetDiagonalLength()*.06)
        bounds=[0.]*6
        box.GetBounds(bounds)
    renderer.ResetCamera(bounds)
    renderer.ResetCameraClippingRange()
    renderer.GetRenderWindow().Render()
    return zone


def select(window,zone):
    if zone not in info(window)['zones']:
        raise ValueError('Choose a loaded result zone.')
    from .desktop_sensitivity import clear
    clear(window)
    if window.su2_solution.selected != zone:
        from .desktop_selection import reset_zone
        reset_zone(window)
    window.su2_solution=window.su2_solution._replace(selected=zone)
    for action in window.su2_zone_menu.actions():
        action.setChecked(action.data()==zone)
    data=window.su2_blocks[zone]['internalMesh'].dataSet
    results.fields(window,data)
    ResultsService.instance().invalidate('Result zone selected')
    # The editor can remain open while the viewport changes via the menu or API.
    from su2flow_ui.view.results.plots.plots_page import PlotEditor
    for editor in window.findChildren(PlotEditor):
        if editor.isVisibleTo(window):
            editor.refreshFieldOptions()
    window.appendConsole(f'Result zone · {zone} · {data.GetNumberOfPoints()} points\n')
    return info(window)


def assignment(window,paths,selected=None,moving=False):
    """Check one file per zone. Returns zone names in mesh order and the selected zone."""
    if type(moving) is not bool:
        raise ValueError('Use a boolean for moving geometry.')
    if not results.active(window) or len(window.su2_geometry[1].zones)<2:
        raise ValueError('Load a shared multizone mesh first.')
    mesh=window.su2_geometry[1]
    names=[f'zone{zone.zone_id}' for zone in mesh.zones]
    if names!=[f'zone{i}' for i in range(len(names))] or set(paths)!=set(names):
        raise ValueError('Provide one solution per zone in consecutive mesh order.')
    if selected is None:
        selected=names[0]
    if selected not in names:
        raise ValueError('Unknown result zone.')
    if len({Path(path).resolve() for path in paths.values()})!=len(names):
        raise ValueError('Choose a separate file for each zone.')
    return names,selected


def prepare(source,names,paths,moving=False,digests=None,structural_zones=(),cancelled=None,say=None):
    """(blocks, sources). ``source`` is the window, or its detached copy in a worker."""
    from contextlib import nullcontext
    from .external_volume import needs,prepared
    mesh=source.su2_geometry[1]
    blocks={}
    sources=[]
    for zone,name in zip(mesh.zones,names):
        original=Path(paths[name])
        source_store.check_cancel(cancelled)
        if say:
            say(f'Reading {name} · {original.name}…')
        base=mesh_tools.grid(mesh,zone.zone_id)
        rows=[(None,{name:original})]
        convert=digests is None and needs(original)
        with (prepared(rows,{name:base},{name:zone.ndime},moving) if convert else nullcontext(rows)) as rows:
            path=rows[0][1][name]
            try:
                if cancelled is not None:       # read a private copy that cannot change meanwhile
                    staged=source_store.stage(path,cancelled)
                    path=staged.path
                region,raw=results.prepare_region(source,path,zone,name,base,moving=moving)
                if digests is not None:
                    from .multiblock import verify
                    if original not in digests:
                        raise ValueError('The record of the zone files is missing. Run the case again.')
                    verify(original,digests,raw)
                if zone.zone_id in structural_zones:
                    from .zone_multiblock import check_displacement
                    from .mesh_scale import matching
                    volume=region[name]['internalMesh'].dataSet
                    check_displacement(matching(base,volume),volume)
            except source_store.Cancelled:
                raise
            except Exception as exc:
                raise ValueError(f'{name} · {original.name} · {exc}') from exc
        if not isinstance(raw,bytes):   # a staged copy: keep its content and digest together
            raw=source_store.HashedBytes(raw,raw.digest,raw)
        blocks.update(region)
        sources.append((name,path.suffix.lower(),raw))
    return blocks,tuple(sources)


def publish(window,blocks,sources,selected,moving,restore=False):
    if not restore:
        from .desktop_sensitivity import clear
        clear(window)
        from .desktop_motion import bind_patches
        bind_patches(window,blocks,moving)
        MeshDatasetProvider().replace(blocks)
    window.su2_solution=ZoneSnapshot(selected,tuple(sources),moving=moving)
    window.su2_times.clear()
    window.__dict__.pop('su2_frames',None)
    results.publish(window,blocks)
    return zone_menu(window,selected)


def load(window,paths,selected=None,restore=False,moving=False):
    names,selected=assignment(window,paths,selected,moving)
    blocks,sources=prepare(window,names,paths,moving,getattr(paths,'digests',None),
                           getattr(paths,'structural_zones',()))
    with import_worker.publishing(window,not restore):
        return publish(window,blocks,sources,selected,moving,restore)


async def import_zones(window,paths,selected=None,moving=False,stop=None):
    """load with the files read in a worker. Cancel returns None and changes nothing."""
    names,selected=assignment(window,paths,selected,moving)
    def work(host,cancelled,say):
        return prepare(host,names,paths,moving,getattr(paths,'digests',None),
                       getattr(paths,'structural_zones',()),cancelled,say)
    try:
        blocks,sources=await import_worker.run(window,'Result',f'Reading {len(names)} zones…',work,stop)
    except source_store.Cancelled:
        return import_worker.cancelled(window,'the zone solutions')
    import_worker.realize([blocks])
    from .plot_histories import loaded
    loaded(window,paths[names[0]])
    with import_worker.publishing(window):
        return publish(window,blocks,sources,selected,moving)


def zone_menu(window,selected):
    names=window.su2_blocks
    menu=window.su2_zone_menu
    menu.clear()
    menu.menuAction().setVisible(True)
    for name in names:
        action=menu.addAction(name,lambda checked=False,key=name:select(window,key))
        action.setCheckable(True)
        action.setData(name)
    menu.addSeparator()
    menu.addAction('Fit selected zone',lambda:fit(window))
    return select(window,selected)


def run_paths(window,files):
    root=window.su2_job.folder
    if root is None or window.su2_job.active or not isinstance(files,dict):
        raise ValueError('Select zone files from a finished run.')
    root=Path(root).resolve(strict=True)
    paths={}
    for zone,name in files.items():
        if not isinstance(name,str) or Path(name).name!=name or '/' in name or '\\' in name or ':' in name:
            raise ValueError('Use local run filenames only.')
        path=root/name
        if path.is_symlink() or not path.is_file() or path.resolve().parent!=root:
            raise ValueError('Select existing files inside the run folder.')
        paths[zone]=path
    return paths


def finished(details):
    if details is None:
        raise ValueError('The import was cancelled. The current result is unchanged.')
    return details


async def from_run(window,files,selected=None,moving=False):
    return finished(await import_zones(window,run_paths(window,files),selected,moving=moving))


async def series_from_run(window,frames,selected=None,time=None,moving=False):
    if not isinstance(frames,list) or not all(isinstance(f,dict) and set(f)=={'time','files'} for f in frames):
        raise ValueError('Provide a time and zone files for every frame.')
    rows=[(f['time'],run_paths(window,f['files'])) for f in frames]
    return finished(await import_timeline(window,rows,selected,time,moving=moving))


def ordered_timeline(window,rows,selected,time,moving):
    """(rows in time order, time to show, selected zone) after the checks that need no file content."""
    from .series import timeline,time_key
    from decimal import Decimal
    if not results.active(window) or len(window.su2_geometry[1].zones)<2:
        raise ValueError('Load a shared multizone mesh first.')
    ordered=timeline(rows)
    if time is None:
        key=ordered[-1][0]
    else:
        wanted=Decimal(time_key(time))
        key=next((k for k,_ in ordered if Decimal(k)==wanted),None)
        if key is None:
            raise ValueError('Choose an imported time.')
    seen=set()
    files=[]
    for stamp,paths in ordered:
        found={Path(p).resolve() for p in paths.values()}
        if seen.intersection(found):
            raise ValueError(f'{stamp} s · A solution file was assigned to more than one time.')
        seen.update(found)
        try:
            names,selected=assignment(window,paths,selected,moving)
            files.append((stamp,{name:Path(paths[name]) for name in names}))
        except ValueError as exc:
            raise ValueError(f'{stamp} s · {exc}') from exc
    return files,key,selected


def read_timeline(source,files,key,selected,moving,digests,structural_zones,cancelled=None,say=None,restore=False):
    """(frame store, ZoneSnapshot). ``source`` is the window, or its detached copy in a worker."""
    from . import frame_series,tecplot_volume
    from .desktop_series import staged_rows
    from .multiblock import verify
    mesh=source.su2_geometry[1]
    bases={f'zone{z.zone_id}':mesh_tools.grid(mesh,z.zone_id) for z in mesh.zones}
    dimensions={f'zone{z.zone_id}':z.ndime for z in mesh.zones}
    def check(stamp,paths,entries):
        if digests is None:
            for name,raw in () if restore else entries:     # an older project keeps the times it was saved with
                try:
                    tecplot_volume.check_time(paths[name],raw,stamp)
                except ValueError as exc:
                    raise ValueError(f'{name} · {exc}') from None
            return
        for name,raw in entries:
            if paths[name] not in digests:
                raise ValueError(f'{name} · {raw.name} · The record of the zone files is missing. Run the case again.')
            verify(paths[name],digests,raw)
    with load_trace.stage('series',frames=len(files),zones=len(bases)):
        staged=staged_rows(files,bases,dimensions,moving,check,cancelled,say)
        frames=frame_series.build(source,staged,bases,moving=moving,structural_zones=structural_zones,selected=key)
    sources=[(stamp,tuple((name,raw.path.suffix.lower(),raw) for name,raw in entries)) for stamp,entries in staged]
    return frames,ZoneSnapshot(selected,(),tuple(sources),key,moving)


def publish_timeline(window,frames,solution,restore=False):
    from .desktop_series import publish_series,times
    publish_series(window,frames,solution.time,solution,restore)
    details=zone_menu(window,solution.selected)
    details['times']=times(window)
    return details


def load_timeline(window,rows,selected=None,time=None,restore=False,moving=False,digests=None,structural_zones=()):
    files,key,selected=ordered_timeline(window,rows,selected,time,moving)
    frames,solution=read_timeline(window,files,key,selected,moving,digests,structural_zones,restore=restore)
    with import_worker.publishing(window,not restore):
        return publish_timeline(window,frames,solution,restore)


async def import_timeline(window,rows,selected=None,time=None,moving=False,digests=None,structural_zones=(),stop=None):
    """load_timeline with the files read in a worker. Cancel returns None and changes nothing."""
    files,key,selected=ordered_timeline(window,rows,selected,time,moving)
    def work(host,cancelled,say):
        frames,solution=read_timeline(host,files,key,selected,moving,digests,structural_zones,cancelled,say)
        host.keep(frames)
        return frames,solution
    try:
        frames,solution=await import_worker.run(window,'Time series',f'Reading {len(files)} times…',work,stop)
    except source_store.Cancelled:
        return import_worker.cancelled(window,'the time series')
    import_worker.realize(frames.resident().values())
    from .plot_histories import loaded
    loaded(window,files[0][1])
    with import_worker.publishing(window):
        return publish_timeline(window,frames,solution)


def motion_option():
    option=QCheckBox('Use moving geometry from VTK or VTU volumes')
    option.setToolTip('Select matching volumes in mesh order. Uses the solver coordinates and applies structural displacement to reference points. Mesh inputs stay unchanged.')
    return option


def browse(window):
    from .import_dialog import ImportDialog,show as open_dialog
    dialog=ImportDialog(window)
    geometry=window.su2_geometry if results.active(window) else None
    dialog.setWindowTitle('Load point solution')
    dialog.resize(560,180)
    form=QFormLayout(dialog)
    form.addRow(QLabel('Choose one matching point solution for each mesh zone.',wordWrap=True))
    moving=motion_option()
    form.addRow(moving)
    inputs={}
    from .desktop_series import start_folder
    def choose(field):
        path,_=QFileDialog.getOpenFileName(dialog,'Zone solution',field.text() or start_folder(window),'Result files (*.dat *.csv *.vtk *.vtu *.pvtu *.szplt)')
        if path:
            field.setText(path)
    def choose_index():
        path,_=QFileDialog.getOpenFileName(dialog,'Multiblock index',start_folder(window),'Multiblock index (*.vtm)')
        if not path:
            return
        try:
            from .external_volume import expand
            found,notes=expand(path,window.su2_geometry[1])
            for name,file in found.items():
                inputs[name].setText(str(file))
            warning.setText(shown('\n'.join(notes)))
        except (OSError,ValueError) as exc:
            warning.setText(shown(exc))
    index=QPushButton('Choose index…')
    index.setAutoDefault(False)
    index.setToolTip('Fill the zone files from a PARAVIEW_MULTIBLOCK index (.vtm).')
    index.clicked.connect(choose_index)
    form.addRow('All zones',index)
    for name in window.su2_blocks:
        row=QHBoxLayout()
        field=inputs[name]=QLineEdit()
        row.addWidget(field)
        button=QPushButton('Browse…')
        button.clicked.connect(lambda checked=False,f=field:choose(f))
        row.addWidget(button)
        form.addRow(name,row)
    warning=QLabel(wordWrap=True)
    warning.setTextFormat(Qt.PlainText)
    form.addRow(shown(warning))
    buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
    def accept():
        async def work(stop):
            if geometry is not None and getattr(window,'su2_geometry',None) is not geometry:
                raise ValueError('The mesh changed. Reopen this dialog.')
            return await import_zones(window,{k:f.text().strip() for k,f in inputs.items()},
                                      moving=moving.isChecked(),stop=stop)
        warning.clear()
        dialog.begin(work,warning.setText)
    buttons.accepted.connect(accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    open_dialog(window,dialog)
