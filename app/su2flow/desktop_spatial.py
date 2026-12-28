"""Use mesh-aligned SU2 arrays in the native plot editor and desktop API."""
from decimal import Decimal
from pathlib import Path
import numpy as np
from su2flow.late_imports import pd
from vtkmodules.util.numpy_support import vtk_to_numpy
from su2flow_ui.app import app
from su2flow_ui.base.plot import plot_builder as builder,plot_paths
from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
from su2flow_ui.services.results import result_files
from su2flow_ui.services.results_api import _plot_frames
from su2flow_ui.volume_ops import job
import su2_results
from .cell_sizes import averages,sizes
from .series import time_key

def ready(window):
    return su2_results.active(window) and bool(getattr(window,'su2_solution',None))

def source(window,time=None,region=''):
    if not ready(window):
        raise ValueError('Load a point solution first.')
    if time is None:
        blocks=window.su2_blocks
    else:
        requested=Decimal(time_key(time))
        series=getattr(window,'su2_frames',None)
        if series:
            blocks=next((v for k,v in series.items() if Decimal(k)==requested),None)
        else:
            blocks=window.su2_blocks if requested==0 else None
        if blocks is None:
            raise ValueError(f'No loaded frame at {time}.')
    key=region or su2_results.region(window)
    if key not in blocks:
        raise ValueError(f'No loaded zone {key!r} at this time. Choose a loaded zone.')
    return blocks[key]

def grid(window,time=None,region=''):
    return source(window,time,region)['internalMesh'].dataSet

def _dimension(window,region):
    zones=window.su2_geometry[1].zones
    if len(zones)==1:
        return zones[0].ndime
    key=region or su2_results.region(window)
    for zone in zones:
        if key==f'zone{zone.zone_id}':
            return zone.ndime
    raise ValueError(f'No loaded zone {key!r}.')

def quantities(dataset):
    data=dataset.GetPointData()
    fields={}
    for i in range(data.GetNumberOfArrays()):
        array=data.GetArray(i)
        key=array.GetName()
        n=array.GetNumberOfComponents()
        if n==1:
            fields[key]=key
        elif n in (2,3):
            fields[f'mag({key})']=f'{key} magnitude'
            for axis in 'xyz'[:n]:
                fields.setdefault(key+'_'+axis,key+'_'+axis)
    return list(fields.items())

def cell_data(dataset,*quantities):
    """Cell values of the arrays these quantities need."""
    return averages(dataset,[builder.baseField(q) for q in quantities])

def measure(dataset,dim):
    name='Area' if dim==2 else 'Volume'
    values=np.abs(sizes(dataset,dim))
    if not np.isfinite(values).all() or not values.sum()>0:
        raise ValueError(f'No valid cell {name.lower()} for this histogram.')
    return values

def histogram(window,field,bins=32,weight='measure',time=None,region=''):
    if type(bins) is not int or not 1<=bins<=10000 or weight not in ('measure','count'):
        raise ValueError('Use 1 to 10000 bins and measure or count weighting.')
    dim=_dimension(window,region)
    data=grid(window,time,region)
    cells=cell_data(data,field)
    weights=measure(data,dim) if weight=='measure' else None
    frame=builder.histogramFrame(cells,field,bins,'vol' if weights is not None else 'count',weights)
    if frame is None:
        raise ValueError(f'No cell values for {field}.')
    if dim==2 and weights is not None:
        frame.columns=[c.replace('volume fraction','area fraction') for c in frame.columns]
    return frame

def scatter(window,x,y,time=None,region=''):
    frame=builder.scatterFrame(cell_data(grid(window,time,region),x,y),x,y)
    if frame is None:
        raise ValueError('Choose two available quantities.')
    return frame

def chain(poly):
    """Traverse a single line marker without joining separate components."""
    adj={}
    for i in range(poly.GetNumberOfCells()):
        cell=poly.GetCell(i)
        if cell.GetNumberOfPoints()!=2:
            raise ValueError('Expected a two-node boundary edge.')
        a,b=cell.GetPointId(0),cell.GetPointId(1)
        if a==b or b in adj.get(a,()):
            raise ValueError('Repeated or degenerate boundary edge.')
        adj.setdefault(a,[]).append(b)
        adj.setdefault(b,[]).append(a)
    if not adj or any(len(v)>2 for v in adj.values()):
        raise ValueError('Select a non-branching boundary.')
    first=next((k for k,v in adj.items() if len(v)==1),next(iter(adj)))
    order=[first]
    while adj[order[-1]]:
        a=order[-1]
        b=adj[a].pop()
        adj[b].remove(a)
        order.append(b)
    if len(order)!=poly.GetNumberOfCells()+1:
        raise ValueError('The boundary contains separate edge chains.')
    return order

def wall2d(poly,start,direction,axis,fields):
    ids=chain(poly)
    coords=vtk_to_numpy(poly.GetPoints().GetData())[ids]
    lookup={tuple(p):i for p,i in zip(coords,ids)}
    if len(lookup)!=len(set(ids)):
        raise ValueError('Coincident boundary points have ambiguous samples.')
    ordered,axes=plot_paths.wallPath(coords,2,start,direction)
    plot_paths.checkWallAxis(axes,axis)
    indices=[lookup[tuple(p)] for p in ordered]
    data={}
    for name in fields:
        values=builder.fieldValues(poly,name,cells=False)
        if values is None:
            raise ValueError(f'No wall data for {name}.')
        data[name]=values[indices]
    frame=pd.DataFrame(data,index=pd.Index(axes[axis],name=axis))
    frame.attrs['points']=ordered
    return frame

def xyz(value, name):
    """Apply the plot editor's finite-coordinate checks to structured API values."""
    from su2flow_ui.services.results_api.plots import parse_vec3
    if not isinstance(value,(list,tuple,np.ndarray)):
        raise ValueError(f'{name} requires an array of three coordinates.')
    errors=[]
    try:
        point=parse_vec3(name,value,errors)
    except OverflowError as exc:
        raise ValueError(f'{name} contains an out-of-range coordinate.') from exc
    if errors:
        raise ValueError(errors[0]['message'])
    return point

def wall(window,patch,fields,time=None,axis='s',start='front',direction='top',normal=2,origin=(0,0,0),region=''):
    patches=source(window,time,region)['boundary']
    if patch not in patches:
        raise ValueError('Choose an available boundary.')
    if axis not in ('s','sL','theta','x','xc') or direction not in ('top','bottom'):
        raise ValueError('Unknown wall axis or traversal direction.')
    origin=xyz(origin,"origin")
    if type(normal) is not int or normal not in (0,1,2):
        raise ValueError('Specify a cut-plane axis and finite origin.')
    if not isinstance(start,str) or start not in ('front','rear'):
        start=xyz(start,"start")
    poly=patches[patch].dataSet
    if _dimension(window,region)==2:
        if normal!=2 or origin[2]!=0:
            raise ValueError('A 2D boundary lies in the XY plane. Select normal Z at Z = 0.')
        return wall2d(poly,start,direction,axis,fields)
    frame=_plot_frames.wall_frame(poly,patch,normal,origin,start,direction,axis,builder.seriesFields(fields))
    if frame is None:
        raise ValueError('No wall intersection at this plane.')
    return builder.seriesColumns(frame,fields)

def path_sample(window,points,fields,samples=200,shape='poly',time=None):
    if type(samples) is not int or not 2<=samples<=100000 or shape not in ('poly','arc','spline'):
        raise ValueError('Use 2 to 100000 samples and a poly, arc or spline path.')
    if not isinstance(points,(tuple,list,np.ndarray)) or len(points)<2:
        raise ValueError('Provide at least two XYZ path coordinates.')
    coords=np.array([xyz(row,f'points[{i}]') for i,row in enumerate(points)])
    pts,s=plot_paths.curvePoints(coords,shape,samples)
    frame=_plot_frames.probe_frame(grid(window,time),pts,s,'distance',builder.seriesFields(fields))
    return builder.seriesColumns(frame,fields)

async def behind(window,fn,*args,current=False):
    """``fn(window,*args)`` on the VTK worker, with the data the window holds now.

    A cancelled task or data that changed meanwhile gives no result."""
    from .volume_service import Frozen,work
    return await work(window,fn,Frozen(window),*args,current=current)

def plain(values,step=200000):
    """The numbers as a list. A number that is not finite becomes None. One long tolist holds the window."""
    result=[]
    for start in range(0,len(values),step):
        part=np.asarray(values[start:start+step])
        rows=part.tolist()
        if part.dtype.kind=='f' and not np.isfinite(part).all():
            rows=[v if np.isfinite(v) else None for v in rows]
        result+=rows
        job.current().checkpoint()
    return result


def payload(frame):
    return dict(axis=frame.index.name,index=frame.index.tolist() if frame.index.dtype==object else
                [v for part in (frame.index[i:i+200000].tolist() for i in range(0,len(frame),200000)) for v in part],
                columns={key:plain(frame[key].to_numpy()) if frame[key].dtype!=object else
                         [None if isinstance(v,float) and not np.isfinite(v) else v for v in frame[key].tolist()]
                         for key in frame},
                note=frame.attrs.get('note',''))


def install():
    from su2flow_ui.view.widgets import chart_wigdet as chart
    from .plot_range import install as install_range
    install_range(chart)
    from su2flow_ui.view.results.plots import plots_page as pp,plot_editor_builder as editor
    from .desktop_series import times
    options=builder.caseFieldOptions
    def choices(caseRoot=None,time=None):
        if ready(app.window) and (not caseRoot or Path(caseRoot)==Path(result_files.case_root())):
            return quantities(grid(app.window,time))
        return options(caseRoot,time)
    builder.caseFieldOptions=choices
    _plot_frames._VTK_COMPONENTS[2]=('x','y')
    cls=pp.PlotEditor
    current=cls._currentTime
    def active_time(self):
        if ready(app.window):
            return times(app.window)['selected'] or '0'
        return current(self)
    cls._currentTime=active_time
    from .plot_volume import install as install_volume
    install_volume(pp)
    from .plot_regions import install_regions
    install_regions(pp,editor)
    from .plot_reference import install as install_reference
    install_reference(pp,builder)
    from .plot_cancel import install as install_cancel
    install_cancel(pp,editor)
    from .plot_saved import install as install_saved
    install_saved(pp)
    from .report_views import install as install_report_views
    install_report_views()
    sample=cls._sampleAt
    async def at(self,kind,time):
        window=app.window
        if not ready(window):
            return await sample(self,kind,time)
        region=editor._currentRegion(self)
        series=[q for q in self._series.series() if q]
        if kind=='hist':
            tab=self.tab(kind)
            q=series[0] if series else tab._field.text().strip()
            weight='measure' if self._weight.currentData()=='vol' else 'count'
            return editor._collectNote(self,await behind(window,histogram,q,tab._bins.value(),weight,time,region),time)
        if kind=='scatter':
            if not series:
                raise ValueError('Choose a Y field.')
            return await behind(window,scatter,self._scatter.xQuantity(),series[0],time,region)
        if kind=='wall':
            tab=self.tab(kind)
            names=series or [q for q,_ in quantities(grid(window,time,region))]
            frame=await behind(window,wall,tab._patch.currentText().strip(),names,time,tab._xAxis.currentData(),
                       tab.startSpec(),tab._dir.currentData(),tab._normal.currentData(),pp._vec3(tab._origin.text()),region)
            # The editor owns geometry. pandas compares attrs on concatenation,
            # which is undefined for multi-element NumPy arrays.
            self._wallPoints,self._wallPointsKey=frame.attrs.pop('points',None),editor._wallSampleKey(self)
            self._updateWetted()
            return frame
        return await sample(self,kind,time)
    cls._sampleAt=at

def spatial_series(window, sample, time, times, stat, time_from, time_to):
    """Share the editor's exact time resolution, overlays and fluctuation statistics."""
    from .desktop_series import times as loaded
    from .plot_times import _single

    if stat not in ('off','mean','rms','both'):
        raise ValueError('Choose off, mean, rms or both.')
    if stat == 'off' and (time_from is not None or time_to is not None):
        raise ValueError('Time bounds apply to statistics only.')
    if times is None:
        if stat != 'off':
            raise ValueError('Select multiple times to compute statistics.')
        return payload(sample(None if time is None else time_key(_single(time))))
    if time is not None:
        raise ValueError('Supply either time or times.')
    available = loaded(window)['seconds']
    if not available:
        raise ValueError('Load a solution time series first.')
    if times == 'all':
        selected = list(available)
    elif isinstance(times, list) and times:
        tokens = ' '.join(time_key(_single(value)) for value in times)
        selected = builder.timesFor('list', tokens, available, None)
    else:
        raise ValueError('Supply a nonempty list of times or all.')
    bounds = tuple(None if t is None else float(_single(t)) for t in (time_from,time_to))
    if stat != 'off':
        if len(selected) < 2:
            raise ValueError('Choose at least two distinct solution times for statistics.')
        lo, hi = bounds
        if lo is not None and hi is not None and lo > hi:
            raise ValueError('The averaging end time precedes the start time.')
    frames = []
    for stamp in selected:
        frame = sample(stamp)
        frame.attrs.pop('points', None)
        frames.append((stamp,frame))
    result = builder.combineTimes(frames, stat=stat, window=bounds)
    if result is None or result.empty:
        raise ValueError('No samples in the selected time window.')
    # Moving meshes can leave holes in an exact join across different X axes. payload writes them as None.
    output = payload(result)
    # combineTimes drops empty frames from overlays. A fixed path can be
    # entirely outside a translated grid for just part of the requested run.
    represented = [t for t,f in frames if not f.empty]
    output.update(times=result.attrs.get('times', represented), stat=stat)
    notes = []
    lo, hi = bounds
    for stamp, frame in frames:
        if (lo is not None and float(stamp)<lo) or (hi is not None and float(stamp)>hi):
            continue
        note = frame.attrs.get('note')
        if note or frame.empty:
            notes.append(f"{stamp} s - {note or 'No spatial samples.'}")
    if notes:
        output['note'] = ' '.join(notes[:5])
        if len(notes)>5:
            output['note'] += f' Plus {len(notes)-5} other affected frames.'
    if stat in ('both','rms') and (notes or len(output['times'])==1):
        output['note'] = (output['note']+' A location sampled only once has zero RMS fluctuation.').strip()
    return output
