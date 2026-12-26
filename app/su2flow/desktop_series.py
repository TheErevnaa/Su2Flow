"""Time-resolved SU2 data behind the original Results service and shared viewport."""
from decimal import Decimal
from pathlib import Path
from PySide6.QtWidgets import (QDialogButtonBox,QDialog,QFileDialog,QLabel,QLineEdit,
    QMessageBox,QPushButton,QTableWidget,QTableWidgetItem,QVBoxLayout,QHBoxLayout)
from PySide6.QtCore import QTimer,Qt
from su2flow_ui.app import app
from su2flow_ui.services.mesh_dataset_provider import MeshDatasetProvider
from su2flow_ui.services.results.results_context import ResultsContext,SERIAL,TimeUnavailable
from su2flow_ui.services.results.results_service import ResultsService
from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
import su2_results as results
from core import load_trace,source_store
from core.frame_cache import FrameError, finite_range
from .boundary_names import shown
from .series import Series,timeline,time_key
from .project_store import ZoneSnapshot
from . import import_worker,tecplot_volume

class Context(ResultsContext):
    def _value_has_fields(self,value):
        return value in self.serial

    def has_solved_result(self):
        return bool(self.serial)

    def resolve(self,time,region=None):
        if region and region not in app.window.su2_blocks:
            raise TimeUnavailable(f'Unknown region {region}')
        return super().resolve(time)

def times(window):
    solution=getattr(window,'su2_solution',None)
    if isinstance(solution,ZoneSnapshot) and solution.frames and results.active(window):
        return dict(seconds=list(window.su2_frames),selected=solution.time)
    if not isinstance(solution,Series) or not results.active(window):
        return dict(seconds=[],selected=None)
    return dict(seconds=list(window.su2_frames),selected=solution.selected)

def resolve(window,key):
    """The frame itself. A frame that cannot be read leaves the current time in place."""
    frames=window.su2_frames
    if not hasattr(frames,'select'):
        return frames[key]
    try:
        return frames.select(key)
    except FrameError as exc:
        window.appendConsole(shown(f'Result time not shown · {exc}\n'))
        raise

WORKER_ABOVE=4*1024**2      # bytes of the files of one time. Smaller ones are read at once.


def waiting(window,time):
    """(frames, key, prepare) when a worker has to read this time first, else None."""
    from . import time_surface
    frames=getattr(window,'su2_frames',None)
    if not hasattr(frames,'fetch') or not results.active(window):
        return None
    key=next((k for k in times(window)['seconds'] if Decimal(k)==Decimal(time_key(time))),None)
    if key is None:
        return None
    ready,prepare=time_surface.preparing(window)
    held=frames.held(key)
    row=frames.info(key)
    if held is not None and 'display' in held.derived and ready(held) or row['state']=='failed':
        return None
    return None if sum(s['bytes'] for s in row['sources'])<=WORKER_ABOVE else (frames,key,prepare)


async def ready(window,time,wanted=lambda:True):
    """Read a time in a worker, so that select() only exchanges the arrays. The shown time stays until then.

    False when ``wanted()`` ends or another result was loaded. One time is read at once."""
    import asyncio
    while wanted():
        need=waiting(window,time)
        if need is None:
            return True
        frames,key,_=need
        lock=frames.__dict__.setdefault('_su2_reading',asyncio.Lock())
        async with lock:
            need=waiting(window,time)
            if need is None or need[0] is not frames or not wanted():
                continue
            prepare=need[2]
            held=frames.held(key)
            if held is not None:
                await asyncio.to_thread(frames.derive,key,'display',results.display)
                await asyncio.to_thread(prepare,held)
                frames.recount(key)
                continue
            def display(blocks):
                blocks.derived['display']=results.display(blocks)
                prepare(blocks)
            fetched=await import_worker.reading(frames.fetch,key,display)
            if getattr(window,'su2_frames',None) is not frames:
                return False
            if not isinstance(fetched[2],Exception):
                import_worker.realize([fetched[2][0]])
            try:
                kept=frames.adopt(fetched)      # noqa: F841 - alive until the next check
            except FrameError:
                return True                     # select() tells the person why
    return False


async def range_of_times(window,key,cell=False,wanted=lambda:True):
    """The range of a plain field over every time of the series that can be read, or None."""
    import asyncio
    frames,zone=window.su2_frames,results.region(window)
    limits=[]
    for time in frames:
        try:
            if hasattr(frames,'range'):         # kept per time, so a volume is read once
                if frames.info(time)['regions'] is None:
                    await ready(window,time,wanted)
                found=frames.range(time,zone,key,cell)
                if found is None and not cell:  # a DG field has its own points in every element
                    found=next((f['range'] for f in frames.fields(time,zone)
                                if f['association']=='corner' and f['name']==key),None)
            else:
                data=frames[time][zone]['internalMesh'].dataSet
                found=finite_range((data.GetCellData() if cell else data.GetPointData()).GetArray(key))
        except FrameError:                      # a film that reaches this time stops there and says why
            continue
        if found is not None:
            limits.append(found)
        await asyncio.sleep(0)
        if not wanted() or getattr(window,'su2_frames',None) is not frames:
            return None
    return (min(a for a,_ in limits),max(b for _,b in limits)) if limits else None


def choose(window,time):
    """Menu action. The person sees why a late frame was refused."""
    import asyncio
    def ticks():
        for action in window.su2_times.actions():
            action.setChecked(action.data()==times(window)['selected'])
    def show():
        try:
            return select(window,time)
        except Exception as exc:
            ticks()
            QMessageBox.warning(window,'Times',shown(exc))
    choice=window._su2_time_choice=object()     # the last choice wins
    try:
        asyncio.get_running_loop()
        need=waiting(window,time)
    except (RuntimeError,ArithmeticError,ValueError):
        need=None
    if need is None:
        return show()
    ticks()
    async def later():
        if await ready(window,time,lambda:window._su2_time_choice is choice):
            show()
    from su2flow_ui.core_utils.tasks import spawn
    spawn(later(),name='su2-time')

def select(window,time,restore=False):
    wanted=Decimal(time_key(time))
    key=next((k for k in times(window)['seconds'] if Decimal(k)==wanted),None)
    if key is None:
        raise ValueError(f'No imported solution at {time} s.')
    blocks=resolve(window,key)
    from .desktop_sensitivity import clear
    clear(window)
    solution=window.su2_solution
    window.su2_solution=(solution._replace(time=key) if isinstance(solution,ZoneSnapshot)
                         else solution._replace(selected=key))
    window.su2_blocks=blocks
    window.su2_snapshot.SetTimeValue(float(key))
    if not restore:
        from .desktop_motion import bind_patches
        bind_patches(window,blocks,solution.moving,same_series=True)
        MeshDatasetProvider().replace(blocks)
    results.fields(window,blocks[results.region(window)]['internalMesh'].dataSet)
    if not restore:
        from .desktop_selection import follow_frame
        follow_frame(window)
    for action in window.su2_times.actions():
        action.setChecked(action.data()==key)
    if not restore:
        from . import time_sync
        time_sync.selected(window)
    return times(window)

def run_series(window,frames):
    from .desktop_zone_results import run_paths
    if not isinstance(frames,list) or not frames or not all(
            isinstance(f,dict) and set(f)=={'time','file'} for f in frames):
        raise ValueError('Provide a time and one run filename per frame.')
    paths=run_paths(window,{i:f['file'] for i,f in enumerate(frames)})
    if len(set(paths.values()))!=len(frames):
        raise ValueError('Use a distinct solution file for each time.')
    return [(f['time'],paths[i]) for i,f in enumerate(frames)]


async def series_from_run(window,frames,time=None,moving=False):
    if await import_series(window,run_series(window,frames),selected=time,moving=moving) is None:
        raise ValueError('The import was cancelled. The current result is unchanged.')
    return dict(times(window),moving=moving)


def ordered_series(window,rows,selected,moving):
    """Rows in time order and the key of the frame to show."""
    if type(moving) is not bool:
        raise ValueError('Use a boolean for moving geometry.')
    if moving and (not results.active(window) or len(window.su2_geometry[1].zones)!=1):
        raise ValueError('Open a matching single-zone mesh first.')
    if not results.active(window):
        raise ValueError('Open a matching mesh first.')
    if len(window.su2_geometry[1].zones)!=1:
        raise ValueError('Use Load point solution to assign one file per zone.')
    ordered=timeline(rows)
    if selected is None:
        return ordered,ordered[-1][0]
    wanted=Decimal(time_key(selected))
    selected=next((key for key,_ in ordered if Decimal(key)==wanted),None)
    if selected is None:
        raise ValueError('Unknown initial frame')
    return ordered,selected


def staged_rows(rows,bases,dimensions,moving,check,cancelled=None,say=None):
    """[(time, [(region, StoredBytes)])]. Each frame is converted, copied and checked on its own."""
    from . import frame_series
    from .external_volume import prepared
    staged=[]
    for i,(time,paths) in enumerate(rows,1):
        source_store.check_cancel(cancelled)
        if say:
            say(f'Reading {time} s · {i} of {len(rows)}…')
        try:
            with prepared([(time,paths)],bases,dimensions,moving) as found:
                staged.extend(frame_series.stage(found,cancelled))
            check(time,paths,staged[-1][1])
        except ValueError as exc:
            if len(bases)==1:
                raise
            raise ValueError(f'{time} s · {exc}') from exc
    if say:
        say(f'Checking {len(rows)} solutions…')
    return staged


def read_series(source,ordered,selected,moving,volume_checks,cancelled=None,say=None):
    """(frame store, Series). ``source`` is the window, or its detached copy in a worker."""
    from . import frame_series
    bases={DEFAULT_REGION_NAME:source.su2_base}
    dimensions={DEFAULT_REGION_NAME:source.su2_geometry[1].zones[0].ndime}
    def check(time,paths,entries):
        path=paths[DEFAULT_REGION_NAME]
        raw=entries[0][1]
        if volume_checks:
            from .multiblock import verify
            verify(path,volume_checks,raw)
        tecplot_volume.check_time(path,raw,time)
    with load_trace.stage('series',frames=len(ordered)):
        staged=staged_rows([(time,{DEFAULT_REGION_NAME:path}) for time,path in ordered],
                           bases,dimensions,moving,check,cancelled,say)
        frames=frame_series.build(source,staged,bases,moving=moving,selected=selected)
    sources=tuple((time,raw.path.suffix.lower(),raw) for time,[(_,raw)] in staged)
    return frames,Series(selected,sources,moving)


def load_series(window,rows,selected=None,restore=False,*,moving=False,volume_checks=None):
    ordered,selected=ordered_series(window,rows,selected,moving)
    frames,solution=read_series(window,ordered,selected,moving,volume_checks)
    with import_worker.publishing(window,not restore):
        publish_series(window,frames,selected,solution,restore)


async def import_series(window,rows,selected=None,*,moving=False,volume_checks=None,stop=None):
    """load_series with the files read in a worker. Cancel returns None and changes nothing."""
    ordered,selected=ordered_series(window,rows,selected,moving)
    def work(host,cancelled,say):
        frames,solution=read_series(host,ordered,selected,moving,volume_checks,cancelled,say)
        host.keep(frames)
        return frames,solution
    try:
        frames,solution=await import_worker.run(window,'Time series',f'Reading {len(ordered)} solutions…',work,stop)
    except source_store.Cancelled:
        return import_worker.cancelled(window,'the time series')
    import_worker.realize(frames.resident().values())
    with import_worker.publishing(window):
        publish_series(window,frames,selected,solution,False)
    from .plot_histories import loaded
    loaded(window,ordered[0][1])
    return times(window)


class SeriesSnapshot(results.Snapshot):
    """Reader source for a time series. Each time is built when the reader asks for it."""
    def __init__(self,frames,selected):
        self.frames=results.DisplayFrames(frames)
        self.time=float(selected)


def time_menu(window):
    """One action per time of the current result."""
    menu=window.su2_times
    menu.clear()
    series=times(window)
    for key in series['seconds']:
        item=menu.addAction(f'{key} s',lambda checked=False,t=key:choose(window,t))
        item.setCheckable(True)
        item.setData(key)
        item.setChecked(key==series['selected'])


def publish_series(window,frames,selected,solution,restore):
    snapshot=SeriesSnapshot(frames,selected)
    snapshot.GetOutput()    # the first display must succeed before anything is replaced
    from .desktop_sensitivity import clear
    clear(window)
    window._su2_motion_scope=object()
    window.su2_frames=frames
    window.su2_solution=solution
    window.su2_snapshot=snapshot
    results.CaseReader()._needsSetup=True
    time_menu(window)
    select(window,selected,restore)
    ResultsService.instance().invalidate('Time series loaded')
    if not restore:
        from . import time_sync
        time_sync.selected(window)
    if not restore:     # the pages of Setup do not change, so say it where every page shows it
        say_loaded(window,frames)
    window.appendConsole(f'Loaded {len(frames)} results from {next(iter(frames))} to {next(reversed(frames))} s.\n')
    if hasattr(frames,'states'):
        from .frame_series import note
        window.appendConsole(note(frames))

def say_loaded(window,frames):
    """On a Setup page the mesh strip covers the message. The list of notifications keeps it, with its count."""
    text=(f'{len(frames)} solution time{"s" if len(frames)!=1 else ""} loaded, '
          f'{next(iter(frames))} s to {next(reversed(frames))} s. Open Results to see them.')
    window.statusBar().showMessage(text,8000)
    widgets=getattr(window,'_statusWidgets',None)
    if widgets is not None:
        widgets.notify(text)


def start_folder(window):
    """Where a file dialog for results opens: the run of this session or the newest run.

    Without a run the dialog opens where the last one was, as Qt does for an empty name."""
    folder=getattr(getattr(window,'su2_job',None),'folder',None)
    if folder and Path(folder).is_dir():
        return str(folder)
    project=getattr(getattr(window,'_project',None),'path',None)
    if not project:
        return ''
    try:
        runs=[p for p in (Path(project)/'SU2Runs').iterdir() if p.is_dir()]
    except OSError:
        runs=[]
    return str(max(runs,key=lambda p:p.name,default=''))


def indexed(window,path,time=None):
    """The volume named by a multiblock index, or the path itself."""
    if Path(path).suffix.lower()!='.vtm':
        return path
    from .external_volume import check_time,expand
    check_time(path,time)
    zones,notes=expand(path,window.su2_geometry[1])
    for note in notes:
        window.appendConsole(f'{Path(path).name} · {note}\n')
    return zones['zone0']


def browse(window):
    if results.active(window) and len(window.su2_geometry[1].zones)>1:
        from .desktop_zone_series import browse as browse_zones
        browse_zones(window)
        return
    paths,_=QFileDialog.getOpenFileNames(window,'Load time series',start_folder(window),'Result files (*.dat *.csv *.vtk *.vtu *.pvtu *.szplt *.vtm *.cgns *.pvd *.series)')
    if not paths:
        return
    paths=list(paths)
    listed=None
    if any(Path(p).suffix.lower() in ('.pvd','.series') for p in paths):
        from .series_index import rows as index_rows
        try:
            listed=[(time,str(zones[0])) for time,zones in index_rows(paths,1)]
        except (ArithmeticError,OSError,ValueError) as exc:
            QMessageBox.warning(window,'Series',shown(exc))
            return
        paths=[path for _,path in listed]
    else:
        from .restart_series import iteration
        try:
            paths=sorted(paths,key=iteration)       # a file dialog may return them in the order of the clicks
        except ValueError:
            pass            # names without an iteration stay as chosen
    from .run_times import interval,suggested
    from .import_dialog import ImportDialog,show as open_dialog
    dialog=ImportDialog(window)
    geometry=window.su2_geometry if results.active(window) else None
    dialog.setWindowTitle('Result times')
    layout=QVBoxLayout(dialog)
    layout.addWidget(QLabel('Enter seconds per file or fill a regular interval. Frames load on demand within a memory budget.'))
    if listed:
        layout.addWidget(QLabel('Check that the times of the .pvd or .series file are seconds.'))
    row=QHBoxLayout()
    start,step=QLineEdit(),QLineEdit()
    start.setPlaceholderText('First time (s)')
    step.setPlaceholderText('Interval (s)')
    fill=QPushButton('Fill times')
    joining=QPushButton('Join restarted runs…')
    for w in (start,step,fill,joining):
        row.addWidget(w)
    layout.addLayout(row)
    table=QTableWidget(0,2)
    table.setHorizontalHeaderLabels(['File','Time (s)'])
    notes=[]
    def show(rows):
        table.setRowCount(len(rows))
        for i,(time,path) in enumerate(rows):
            item=QTableWidgetItem(Path(path).name)
            item.setToolTip(str(path))
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            table.setItem(i,0,item)
            table.setItem(i,1,QTableWidgetItem(time))
        table.resizeColumnsToContents()
    step.setText('' if listed else interval(paths[0]))
    show(listed or [(suggested(path),path) for path in paths])
    table.horizontalHeader().setStretchLastSection(True)
    layout.addWidget(table)
    from .desktop_zone_results import motion_option
    moving=motion_option()
    layout.addWidget(moving)
    buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
    layout.addWidget(buttons)
    def populate():
        try:
            first=Decimal(time_key(start.text()))
            dt=Decimal(time_key(step.text()))
            if dt<=0:
                raise ValueError('Interval must be positive.')
            for i in range(len(paths)):
                table.item(i,1).setText(str(first+dt*i))
        except ArithmeticError:
            QMessageBox.warning(dialog,'Times','Invalid time range.')
        except ValueError as exc:
            QMessageBox.warning(dialog,'Times',shown(exc))
    def join_runs():
        from .desktop_restart_series import RestartedRuns
        runs=RestartedRuns(dialog,paths,step.text())
        if runs.exec()!=QDialog.Accepted:
            return
        paths[:]=[str(path) for _,path in runs.joined.rows]
        show([(time,path) for time,path in runs.joined.rows])
        notes[:]=[*runs.joined.notes,*(f'Not used: {path}' for path in runs.joined.replaced)]
    def warn(text):
        # After the import task has ended, so the message box can run its own event loop.
        QTimer.singleShot(0,lambda:QMessageBox.warning(dialog,'Series',text))
    def accept():
        async def work(stop):
            if geometry is not None and getattr(window,'su2_geometry',None) is not geometry:
                raise ValueError('The mesh changed. Reopen the series dialog.')
            times_=[table.item(i,1).text() for i in range(len(paths))]
            rows=[(time,indexed(window,path,time)) for time,path in zip(times_,paths)]
            done=await import_series(window,rows,moving=moving.isChecked(),stop=stop)
            if done is not None:
                for note in notes:
                    window.appendConsole(f'Restarted runs · {note}\n')
            return done
        dialog.begin(work,warn)
    fill.clicked.connect(populate)
    joining.clicked.connect(join_runs)
    buttons.accepted.connect(accept)
    buttons.rejected.connect(dialog.reject)
    open_dialog(window,dialog)

def refresh_status(window):
    page=getattr(window,'_visualResultsPage',None)
    if page and page.isCreated() and page.widget.isVisibleTo(window):
        page.widget._updateStatusStrip()
        view=page.widget._viewport
        known=bool(page.widget._meshAndResultTimes()[1])
        if view.currentGraphicUid is None and known==(getattr(view,'_cardState',None) in ('no-results','no-mesh')):
            page.widget._populate()     # as its Refresh button: the card says whether there are results


def strip_text(text,values):
    """Set parts by label. FoamFlow 1.1.7 leaves out the parts it has no value for."""
    parts=text.split(' | ') if text else []
    known=('Case time: ','Times: ','Active: ','Field: ','Cells: ','Surfaces: ','Items: ','Visible: ')
    if parts and not any(part.startswith(known) for part in parts):
        return text
    position=0
    for label,value in values:
        index=next((i for i,part in enumerate(parts) if part.startswith(label+': ')),None)
        if index is None:
            parts.insert(position,f'{label}: {value}')
            index=position
        else:
            parts[index]=f'{label}: {value}'
        position=index+1
    return ' | '.join(parts)


def install(cls):
    from . import desktop_motion
    desktop_motion.install(results)
    from .view_entries import install as view_entries_install
    view_entries_install()
    from su2flow_ui.view.results.workspace.results_workspace_page import ResultsWorkspacePage
    status=ResultsWorkspacePage._updateStatusStrip

    def update_status(page,surfaceCount=None):
        status(page,surfaceCount)
        window=app.window
        if not results.active(window):
            return
        strip=page._statusStrip
        text=strip.text()
        series=times(window)
        zone=results.region(window)
        blocks=getattr(window,'su2_blocks',{})
        if zone not in blocks:
            return
        if series['seconds']:
            time=series['selected']+' s'
            summary=f"{len(series['seconds'])}, latest {series['seconds'][-1]} s"
        elif getattr(window,'su2_solution',None) is not None:
            time,summary='steady','1'
        else:
            time,summary='mesh only','0'
        values=[('Case time',time),('Times',summary)]
        if not page._viewport.activeGraphicUids():
            from .desktop_quality_fields import label
            key=getattr(window,'su2_field',None) or label(getattr(window,'su2_cell_field',None))
            cells=blocks[zone]['internalMesh'].dataSet.GetNumberOfCells()
            values+=[('Active','Whole case' if zone==DEFAULT_REGION_NAME else zone),
                     ('Field',key or '-'),('Cells',f'{cells:,}')]
        from .run_result_card import on_screen,run_label,update_line
        if run:=on_screen(window):
            values.append(('Run',run_label(run)))
        update_line(page)
        text=strip_text(text,values)
        strip.setText(text)
        strip.setToolTip(text)
        strip.setAccessibleDescription(text)
    ResultsWorkspacePage._updateStatusStrip=update_status
    init=cls.__init__
    def setup(window):
        init(window)
        window.su2_times=window._ui.menuView.addMenu('Result time')
        from .button_state import action_state
        from . import view_entries
        def times_state():
            view_entries.view_menu(window)
            action_state(window.su2_times.menuAction(),
                         '' if window.su2_times.actions() else 'No result with several times is loaded.')
        window._ui.menuView.aboutToShow.connect(times_state)
        times_state()
        from . import file_menu
        file_menu.add(window,'Load time series…',lambda:browse(window))
    cls.__init__=setup
    original=ResultsService.context
    refresh=ResultsService.refresh_context
    def current(service,root):
        if not results.active(app.window) or not getattr(app.window,'su2_frames',None):
            return None
        path=service._currentRoot()
        if path is None or (root is not None and Path(root)!=Path(path)):
            return None
        mapping={Decimal(t):(t,) for t in app.window.su2_frames}
        return Context(Path(path),str(path),service._generation,('su2',id(app.window.su2_frames)),
                       SERIAL,serial=mapping,serial_mesh=True)
    def context(service,root=None):
        return current(service,root) or original(service,root)
    async def update(service,root=None):
        return current(service,root) or await refresh(service,root)
    ResultsService.context=context
    ResultsService.refresh_context=update

    from su2flow_ui.view.results.workspace.animations_page import WorkspaceBackend
    from su2flow_ui.view.results.workspace.animations_page import AnimationsPage
    original_name=WorkspaceBackend.fieldName
    original_chips=AnimationsPage._rebuildChips

    def overlay(backend):
        window=app.window
        if not window or not getattr(window,'su2_props',None) or backend._view() is not window.renderingView():
            return ''
        return getattr(window,'su2_field',None) or getattr(window,'su2_cell_field',None) or ''

    def field_name(backend):
        import re
        return original_name(backend) or re.sub(r'[^a-zA-Z0-9._-]+','_',overlay(backend)).strip(' .')

    def rebuild(page,selected):
        from .desktop_quality_fields import label
        original_chips(page,selected)
        if not page._graphics and isinstance(page._backend,WorkspaceBackend):
            active=overlay(page._backend)
            page._noChips.setWordWrap(True)
            page._noChips.setTextFormat(Qt.PlainText)
            page._noChips.setText('Field · '+label(active) if active else page.tr('No Graphics objects yet'))

    from su2flow_ui.view.results.workspace import scene_montage
    original_stamp=WorkspaceBackend.stampText
    original_caption=scene_montage.captionFor

    def shown_time(window):
        key=times(window)['selected']
        return '' if key is None else f't = {key}'

    def stamp_text(backend):
        text=original_stamp(backend)
        if backend._controller() is None and overlay(backend):      # no graphic, so no clock of the Results
            text=f'{text}  {shown_time(app.window)}'.strip()
        return text

    def caption(view):
        from .desktop_quality_fields import label
        text=original_caption(view)
        window=app.window
        if text or not window or view is not window.renderingView() or not getattr(window,'su2_props',None):
            return text
        field=getattr(window,'su2_field',None) or getattr(window,'su2_cell_field',None)
        return f'{label(field)}  {shown_time(window)}'.strip() if field else ''

    WorkspaceBackend.stampText=stamp_text
    scene_montage.captionFor=caption
    WorkspaceBackend.fieldName=field_name
    AnimationsPage._rebuildChips=rebuild
    original_times=WorkspaceBackend.times
    begin=WorkspaceBackend.begin
    prepare=WorkspaceBackend.prepareFrame
    capture=WorkspaceBackend.beforeCapture
    end=WorkspaceBackend.end
    def scalar_bar(backend):
        window=app.window
        props=getattr(window,'su2_props',())
        if not props or backend._view() is not window.renderingView():
            return None
        return next((p for p in props if p.IsA('vtkScalarBarActor')),None)
    def start(backend,recipe,plan):
        bar=scalar_bar(backend)
        prior=bar.GetVisibility() if bar is not None else None
        pending=begin(backend,recipe,plan)
        if prior is not None:
            backend._state['su2_legend']=(app.window.su2_geometry,prior)
        if recipe.type=='time' and overlay(backend) and times(app.window)['seconds']:
            return one_range(backend,pending)
        return pending
    async def one_range(backend,pending):
        """The colours of the plain field mean the same in every frame, as those of a graphic do."""
        if hasattr(pending,'__await__'):
            await pending
        window,state=app.window,backend._state
        name,cell=overlay(backend),not getattr(window,'su2_field',None)
        limits=await range_of_times(window,name,cell,lambda:backend._state is state)
        if limits and backend._state is state:
            window.su2_film_range=(results.region(window),name,cell),limits
    def apply_legend(backend,visible):
        # Changing SU2 solution time creates a fresh scalar bar outside the
        # graphic's overlay registry. Resolve it again after the scene settles.
        bar=scalar_bar(backend)
        if bar is not None and bar.GetVisibility()!=visible:
            bar.SetVisibility(visible)
            backend._view().refresh()
    def before_capture(backend,recipe,k,plan):
        capture(backend,recipe,k,plan)
        legend=backend._state.get('su2_legend')
        if legend and legend[0] is getattr(app.window,'su2_geometry',None):
            apply_legend(backend,bool(recipe.legend))
    def available(backend):
        seconds=times(app.window)['seconds']
        if seconds:
            return [float(t) for t in seconds]
        return original_times(backend)
    def frame(backend,recipe,k,plan):
        current=times(app.window)
        if recipe.type=='time' and current['seconds']:
            backend._state.setdefault('su2_selection',(app.window.su2_frames,current['selected']))
            key=current['seconds'][plan[k]]
            controller=backend._controller()
            if controller is not None:
                if list(map(float,controller.times()))!=available(backend):
                    controller.refreshAvailableTimes()
                if list(map(float,controller.times()))!=available(backend):
                    raise ValueError('The Results clock is out of sync with the series.')
            if waiting(app.window,key) is None:
                select(app.window,key)
                if controller is None and overlay(backend):
                    return None     # the SU2 field itself changes with time
            else:
                return late(backend,recipe,k,plan,key,controller)
        return prepare(backend,recipe,k,plan)
    async def late(backend,recipe,k,plan,key,controller):
        """The same frame after a worker has read its time."""
        frames=app.window.su2_frames
        if not await ready(app.window,key) or getattr(app.window,'su2_frames',None) is not frames:
            raise ValueError('The series changed during the export.')
        select(app.window,key)
        if controller is None and overlay(backend):
            return
        pending=prepare(backend,recipe,k,plan)
        if hasattr(pending,'__await__'):
            await pending
    def finish(backend):
        if app.window:
            app.window.su2_film_range=None
        previous=backend._state.get('su2_selection')
        legend=backend._state.get('su2_legend')
        try:
            return end(backend)
        finally:
            try:
                if previous and previous[0] is getattr(app.window,'su2_frames',None):
                    select(app.window,previous[1])
                    controller=backend._controller()
                    if controller is not None:
                        controller.setIndex(list(previous[0]).index(previous[1]))
            finally:
                if legend and legend[0] is getattr(app.window,'su2_geometry',None):
                    apply_legend(backend,legend[1])
    shows=getattr(WorkspaceBackend,'showsGraphic',None)
    if shows is not None:       # FoamFlow 1.1.7 refuses a time film of a standing picture
        WorkspaceBackend.showsGraphic=lambda backend: shows(backend) or bool(
            overlay(backend) and times(app.window)['seconds'])
    WorkspaceBackend.times=available
    WorkspaceBackend.begin=start
    WorkspaceBackend.prepareFrame=frame
    WorkspaceBackend.beforeCapture=before_capture
    WorkspaceBackend.end=finish
