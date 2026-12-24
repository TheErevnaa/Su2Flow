"""Original whole-cell records evaluated on imported SU2 frames, without a case directory reader."""
from functools import wraps
from pathlib import Path
import numpy as np
from . import quantity_times as qt, quantity_volume as volume, run_units
from .vtk_compat import mesh_signature

PREFIX = 'results.cell_selections.'


def _available(window):
    import su2_results
    if not su2_results.active(window):
        raise ValueError('Load an SU2 mesh in this project first.')


def frames(window, times):
    _available(window)
    if times == 'all':
        return qt.frames(window, {}, overTime=qt._current(window) is not None)
    if isinstance(times,(list,tuple)):
        if not times or any(isinstance(t,(list,tuple,dict)) or t=='all' for t in times):
            raise ValueError('Choose one or more saved frame times.')
        found = [frames(window,t)[0] for t in times]
        if len({stamp for stamp,_ in found}) != len(found):
            raise ValueError('Select each time once.')
        return sorted(found, key=lambda row:float(row[0] or 0))
    if times is None:
        times='latest'
    if isinstance(times,bool) or not isinstance(times,(str,int,float)):
        raise ValueError('Select a saved SU2 frame.')
    mode = times if times in ('current','latest') else 'time'
    return qt.frames(window, dict(timeMode=mode,timeValue=times))


def _region(window, region):
    if not region and len(window.su2_blocks) != 1:
        raise ValueError('Select an explicit SU2 zone for this cell selection.')
    return qt.region(window, dict(region=region))


def _physical(window,region=None):
    return run_units.mesh_unit(window,region)=='m'


def sources(grid, physical):
    from su2flow_ui.services.results_api.cell_selections import ConditionSource, VECTOR_COMPONENTS
    out=[]
    if physical:
        out.append(ConditionSource('cellVolume','cell volume','Cell volume',('',),'m3','m3'))
    for point,data in ((True,grid.GetPointData()),(False,grid.GetCellData())):
        for i in range(data.GetNumberOfArrays()):
            arr=data.GetArray(i)
            if arr is None or not arr.GetName() or arr.GetNumberOfComponents() not in (1,3):
                continue
            name=arr.GetName()
            if (name.startswith('vtk') or (grid.GetPointData().HasArray(name)
                    and grid.GetCellData().HasArray(name))):
                continue
            comp=('',) if arr.GetNumberOfComponents()==1 else VECTOR_COMPONENTS
            out.append(ConditionSource('field',name,name,comp,'','',point_only=point,
                        note='Average SU2 point values to cells.' if point else 'SU2 cell values.'))
    return tuple(out)


def _grid(blocks,region):
    if region not in blocks:
        raise ValueError(f'Zone {region} is missing from the requested frame.')
    return blocks[region]['internalMesh'].dataSet


def _supports_volume(window,grid,region=None):
    b=grid.GetBounds()
    return _physical(window,region) and (b[4]!=b[5] or run_units.axisymmetric(window,region))


def _section(window,definition,region):
    if definition.scope.kind=='cellZone':
        from .cgns_sections import resolve
        return resolve(window,region,definition.scope.zone)
    if definition.scope.kind not in ('region','box'):
        raise ValueError('No verified SU2 cell groups. Choose a box, zone or verified CGNS section.')


def _validate_fields(definition, offered):
    lookup={s.name:s for s in offered if s.kind=='field'}
    for c in definition.conditions:
        q=c.quantity
        if q.kind=='expression':
            raise ValueError('Choose a recorded SU2 field. An expression cannot be inferred from its name.')
        if q.kind=='cellVolume':
            if not any(s.kind=='cellVolume' for s in offered):
                raise ValueError('Cell volume requires physical cubic metres.')
            continue
        spec=lookup.get(q.field)
        if spec is None:
            raise ValueError(f'Unknown or ambiguous SU2 field {q.field}.')
        if q.component not in spec.components:
            raise ValueError(f'Choose an applicable component for {q.field}.')
        if spec.point_only and definition.pointData!='average':
            raise ValueError(f'Choose average point values to cells for {q.field}.')


def _evaluate(window,definition,grid,stamp):
    from core.mesh_tools import grid as original_grid
    from su2flow_ui.base.selection import cell_selection as cs, cell_selection_eval as ev
    issues=cs.validate(definition)
    if issues:
        raise ValueError(' '.join(issues))
    region=_region(window,definition.region)
    mesh=window.su2_geometry[1]
    zones=mesh.zones
    zone=zones[0] if len(zones)==1 else next((z for z in zones if f'zone{z.zone_id}'==region),None)
    if zone is None:
        raise ValueError('Choose a matching SU2 mesh zone.')
    reference=original_grid(mesh,zone.zone_id)
    volume._check_frame(grid,reference,bool(getattr(window.su2_solution,'moving',False)),region,stamp)
    sizes,basis=volume._geometry(grid,run_units.axisymmetric(window,region))
    if basis=='area' or not _physical(window,region):
        raise ValueError(' '.join(['This editor reports cubic metres. Use an SI volume mesh or an axisymmetric case.',
                                   *run_units.axis_note(window,region,volume._dimension(grid))]))
    _validate_fields(definition,sources(grid,True))
    scope,mask=volume._selection_mask(definition,grid,sizes,True,_section(window,definition,region))
    ids=np.flatnonzero(mask)
    total=float(sizes[mask].sum())
    extent=float(sizes[scope].sum())
    notes=['Point values averaged to cells before selecting components.'] if definition.pointData=='average' else []
    return ev.SelectionEvaluation('ok' if len(ids) else 'empty',cellIds=ids,volumes=sizes[mask],
        scopedCount=int(scope.sum()),scopedVolume=extent,selectedCount=len(ids),selectedVolume=total,
        fraction=total/extent if extent else None,meshSignature=mesh_signature(grid),units=dict(ev.BASE_UNITS),
        definition=definition,text=cs.describe(definition),notes=notes,cellCount=len(sizes))


def _time(stamp):
    return ('snapshot',None) if stamp is None else (str(stamp),float(stamp))


def _single(window,service,target,time,include_ids):
    from su2flow_ui.services.results_api import cell_selections as api
    if type(include_ids) is not bool or isinstance(time,(list,tuple)) or time=='all':
        raise ValueError('Choose one time and a boolean include_ids value.')
    sid,defn=service._target(target)
    stamp,blocks=frames(window,time)[0]
    grid=_grid(blocks,_region(window,defn.region))
    ev=_evaluate(window,defn,grid,stamp)
    return api.CellSelectionEvaluation(sid,*_time(stamp),defn.region,ev.status,ev.reason,
        ev.selectedCount,ev.scopedCount,ev.selectedVolume,ev.scopedVolume,ev.fraction,
        api._percent(ev.fraction),ev.meshSignature,tuple(ev.notes),ev.text,dict(ev.units),
        tuple(map(int,ev.cellIds)) if include_ids else None)


def _fields(fields,region):
    from su2flow_ui.services.results_api import cell_selections as api
    if not isinstance(fields,(list,tuple)):
        raise ValueError('Supply a list of SU2 fields.')
    result=[]
    for i,item in enumerate(fields):
        if isinstance(item,dict):
            if 'name' not in item or item.keys()-{'name','component','region','phase','source','expression_id'}:
                raise ValueError('Use a field name with an optional vector component.')
            item=api.FieldRef(**item)
        if isinstance(item,api.FieldRef) and (item.region not in ('',region) or item.phase
                or item.source!='solver' or item.expression_id is not None):
            raise ValueError('Choose recorded fields in the saved SU2 zone without phase or expression overrides.')
        name,comp,expr=api._parse_field(item,i)
        if expr:
            raise ValueError('Select a recorded SU2 report field.')
        label=f'{name}.{comp}' if comp else name
        result.append(api.ReportField(label,name,comp,'','','',''))
    return tuple(result)


def _report(window,service,ident,fields,times):
    from su2flow_ui.services.results_api import cell_selections as api
    from su2flow_ui.base.selection import cell_selection_eval as evaluator
    sid,defn=service._target(ident)
    name=service._find(sid).name
    region=_region(window,defn.region)
    specs=_fields(fields,region)
    rows=[]
    for stamp,blocks in frames(window,times):
        grid=_grid(blocks,region)
        ev=_evaluate(window,defn,grid,stamp)
        offered={s.name:s for s in sources(grid,True) if s.kind=='field'}
        values=[]
        for f in specs:
            choice=offered.get(f.field)
            if choice is None or f.component not in choice.components:
                raise ValueError(f'Choose an available SU2 field and component for {f.label}.')
            reduction=evaluator.reduce(ev,grid,f.field,f.component)
            values.append(api.FieldValue(reduction.mean,reduction.integral,reduction.status,reduction.reason))
        rows.append(api.ReportRow(*_time(stamp),ev.status,ev.reason,ev.selectedCount,ev.scopedCount,
            ev.selectedVolume,ev.scopedVolume,ev.fraction,api._percent(ev.fraction),tuple(values),tuple(ev.notes)))
    return api.CellSelectionReport(sid,name,defn.region,api._describe(defn),specs,tuple(rows))


def _publish(staged, backup):
    """Commit only a fully evaluated series. Keep originals on a failed rename."""
    changed=[]
    try:
        for src,dest in staged:
            previous=None
            if dest.is_symlink() or (dest.exists() and not dest.is_file()):
                raise ValueError(f'Choose a regular VTU output file: {dest}')
            if dest.exists():
                previous=backup/dest.name
                dest.replace(previous)
            changed.append((dest,previous))
            src.replace(dest)
    except Exception:
        failures=[]
        for dest,previous in reversed(changed):
            try:
                if previous is None:
                    dest.unlink(missing_ok=True)
                else:
                    previous.replace(dest)
            except OSError:
                failures.append(dest.name)
        if failures:
            raise OSError(f'Check {failures} and recover original files from {backup}.')
        raise
    for _,previous in changed:
        if previous is not None:
            previous.unlink()


def _export(window,service,ident,path,time,all_times):
    from tempfile import TemporaryDirectory, mkdtemp
    from su2flow_ui.services.results_api import cell_selections as api
    from su2flow_ui.base.selection import cell_selection_export as writer
    sid,defn=service._target(ident)
    service._find(sid)
    if type(all_times) is not bool or isinstance(time,(tuple,list)) or time=='all':
        raise ValueError('Use all_times to export every frame.')
    requested=frames(window,'all' if all_times else time)
    from su2flow_ui.core_utils.file_names import withEnding
    base=Path(path)
    if base.suffix.lower()!='.vtu':
        base=withEnding(base,'.vtu')
    base.parent.mkdir(parents=True,exist_ok=True)
    receipts=[]
    staged=[]
    with TemporaryDirectory(dir=base.parent,prefix='.su2-cells-') as temp:
        for stamp,blocks in requested:
            grid=_grid(blocks,_region(window,defn.region))
            ev=_evaluate(window,defn,grid,stamp)
            target=writer.seriesPath(base,stamp) if all_times and stamp is not None else base
            r=writer.writeCellsVtu(grid,ev,Path(temp)/target.name,time=_time(stamp)[1],
                                   selectionId='scaffold:'+sid,units={})
            staged.append((r.path,target))
            receipts.append(api.ExportReceipt(target,r.sha256,r.rows,r.columns))
        backup=Path(mkdtemp(dir=base.parent,prefix='.su2-originals-'))
        try:
            _publish(staged,backup)
        except Exception:
            if not any(backup.iterdir()):
                backup.rmdir()
            raise
        backup.rmdir()
    return tuple(receipts)
 
def check_definition(data):
    """Reject lossy conversions before the original project decoder runs."""
    import math
    def keys(obj,allowed):
        if not isinstance(obj,dict):
            raise ValueError('Expected a structured selection object.')
        unknown=set(obj)-set(allowed.split())
        if unknown:
            raise ValueError('Unknown selection keys: '+', '.join(sorted(unknown)))
    def strings(obj,names):
        for key in names.split():
            if key in obj and not isinstance(obj[key],str):
                raise ValueError(f'{key} must be text.')
    def numeric(v):
        return type(v) in (int,float) and math.isfinite(v)
    keys(data,'v region scope conditions combine pointData')
    if type(data.get('v')) is not int:
        raise ValueError('Use an integer definition version.')
    strings(data,'region combine pointData')
    scope=data.get('scope',{})
    keys(scope,'kind zone cellSet boxMin boxMax')
    strings(scope,'kind zone cellSet')
    for key in ('boxMin','boxMax'):
        xyz=scope.get(key)
        if xyz is not None and (not isinstance(xyz,(list,tuple)) or len(xyz)!=3 or not all(map(numeric,xyz))):
            raise ValueError(f'{key} requires three finite coordinates.')
    rows=data.get('conditions',[])
    if not isinstance(rows,(tuple,list)):
        raise ValueError('Conditions must be a list.')
    for row in rows:
        keys(row,'quantity lower upper')
        q=row.get('quantity')
        keys(q,'kind field component expressionId')
        strings(q,'kind field component expressionId')
        for key in ('lower','upper'):
            bound=row.get(key)
            if bound is not None:
                keys(bound,'value inclusive shown')
                strings(bound,'shown')
                if not numeric(bound.get('value')) or type(bound.get('inclusive',True)) is not bool:
                    raise ValueError(f'{key} requires a finite number and a boolean inclusive flag.')


def install():
    from su2flow_ui.app import app
    from su2flow_ui.services.results_api import cell_selections as api
    from su2flow_ui.base.selection import derived_op
    import su2_results
    cls=api.CellSelectionsAPI
    if getattr(cls,'_su2_cells',False):
        return

    original_definition=api._definition

    @wraps(original_definition)
    def strict(value,path='definition'):
        if isinstance(value,(str,dict)):
            import json
            try:
                check_definition(json.loads(value) if isinstance(value,str) else value)
            except (ValueError,OverflowError) as exc:
                raise api.ValidationError(errors=[api._err(path,'format',str(exc))]) from exc
        return original_definition(value,path)

    api._definition=strict

    def choices(self,region='',time='latest'):
        self._require_case()
        w=app.window
        try:
            stamp,blocks=frames(w,time)[0]
            grid=_grid(blocks,_region(w,region))
        except ValueError:
            return ()
        return sources(grid,_supports_volume(w,grid,_region(w,region)))

    def problems(self,defn):
        w=app.window
        try:
            _available(w)
            region=_region(w,defn.region)
            _section(w,defn,region)
            grid=_grid(w.su2_blocks,region)
            if not _supports_volume(w,grid,region):
                raise ValueError(' '.join(['Use an SI volume mesh or an axisymmetric case for cubic metres.',
                                           *run_units.axis_note(w,region,volume._dimension(grid))]))
            _validate_fields(defn,sources(grid,True))
        except ValueError as exc:
            return [api._err('definition','invalid',str(exc))],[]
        return [],[]

    def job(self,code,fn,*args):
        ctx=self._guard_job(code,post_process=False)
        window=app.window
        frame=getattr(window,'su2_solution',None)
        async def produce(job):
            if getattr(window,'su2_solution',None) is not frame:
                raise ValueError('The active SU2 frame changed. Try again.')
            from .volume_service import Frozen,work
            return await work(window,fn,Frozen(window),self,*args,current=True)
        # A background scope count and a user's Evaluate can read the same
        # draft concurrently. Keep the original exclusion for writes.
        key=None if code=='CSL-11' else (code,str(args[0]))
        return api.start_job(code,ctx,produce,key=key)

    def evaluate(self,id_or_definition,*,time='latest',include_ids=False):
        return job(self,'CSL-11',_single,id_or_definition,time,include_ids)

    def report(self,id,*,fields=(),times='latest'):
        return job(self,'CSL-12',_report,id,fields,times)

    def export(self,id,path,*,time='latest',all_times=False):
        return job(self,'CSL-13',_export,id,path,time,all_times)

    previous=derived_op._request
    @wraps(previous)
    async def requested(kind,record,block):
        if not su2_results.active(app.window):
            return await previous(kind,record,block)
        from su2flow_ui.base.selection.cell_selection_eval import exterior, extract
        from su2flow_ui.volume_ops import result
        from .held_volume import complete_block, on_worker
        definition=derived_op.definitionOf(record)
        _,grid=derived_op.regionMesh(complete_block(block),definition.region)
        from .volume_service import Frozen, work
        found=await work(app.window,_evaluate,Frozen(app.window),definition,grid,'requested',current=False)
        if kind=='selection.surface':
            return result.polydata(await on_worker(exterior,grid,found),status=found.status)
        if kind=='selection.cells':
            return result.blocks({'cells':await on_worker(extract,grid,found)},status=found.status)
        raise ValueError(f'Unsupported SU2 cell selection request: {kind}')

    derived_op._request=requested
    cls.condition_sources=choices
    cls._context_problems=problems
    cls.evaluate=evaluate
    cls.report=report
    cls.export_cells=export
    from . import saved_views
    saved_views.install()
    cls._su2_cells=True


def commands(window):
    from su2flow_ui.commands import default_registry
    from su2flow_ui.services.results_api import results
    from su2flow_ui.services.results_api.errors import ResultsApiError
    from .desktop_surfaces import _route
    from tempfile import TemporaryDirectory
    import io, base64, hashlib, zipfile

    def session():
        _available(window)
        return results().cell_selections

    async def run(fn,*args):
        from .volume_service import Frozen, work
        try:
            return (await work(window,fn,Frozen(window),session(),*args,current=True)).to_json()
        except ResultsApiError as exc:
            raise ValueError(str(exc)) from exc

    async def evaluate(id_or_definition,time='latest',include_ids=False):
        return await run(_single,id_or_definition,time,include_ids)

    async def report(id,fields=(),times='latest'):
        return await run(_report,id,fields,times)

    def archive(folder,receipts):
        buf=io.BytesIO()
        names=[]
        with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
            for receipt in receipts:
                file=Path(receipt.path)
                if file.parent!=folder or file.name in names:
                    raise ValueError('Unexpected cell export member.')
                z.write(file,file.name)
                names.append(file.name)
                if buf.tell()>64*1024**2:
                    raise ValueError('Use desktop export for archives over 64 MiB.')
        data=buf.getvalue()
        return dict(files=names,size=len(data),sha256=hashlib.sha256(data).hexdigest(),
                    data=base64.b64encode(data).decode('ascii'))

    async def export_cells(id,time='latest',all_times=False):
        with TemporaryDirectory(prefix='su2-cells-') as temp:
            folder=Path(temp)
            try:
                from .volume_service import Frozen, work
                return archive(folder,await work(window,_export,Frozen(window),session(),id,folder/'cells.vtu',time,
                                                 all_times,current=True))
            except ResultsApiError as exc:
                raise ValueError(str(exc)) from exc

    def export_quantities(report,precision=6):
        with TemporaryDirectory(prefix='su2-reports-') as temp:
            folder=Path(temp)
            try:
                receipt=session().export_quantities(report,folder/'quantities.csv',precision=precision)
            except ResultsApiError as exc:
                raise ValueError(str(exc)) from exc
            return archive(folder,[receipt])

    names=('condition_sources','list','get','validate','create','set','rename','duplicate',
           'remove','references','describe')
    registry=default_registry()
    routes={PREFIX+n:_route(window,registry.operation(PREFIX+n)) for n in names}
    for fn in (evaluate,report,export_cells,export_quantities):
        routes[PREFIX+fn.__name__]=fn
    return routes
