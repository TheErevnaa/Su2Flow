"""Opt-in localhost API for the document currently being edited in the classic shell."""
import asyncio
from inspect import signature
from PySide6.QtWidgets import QApplication,QMessageBox
from .desktop_config import decode,apply_widgets
from .local_api import Bridge,Core
from .expressions import audit

# This endpoint is scoped to the current in-memory document. Disk access uses
# the desktop file dialogs or the separate CLI with explicit paths.
ALLOWED=frozenset({
    'inlet.formulas','inlet.preview','inlet.apply',
    'thermal.formulas','thermal.preview','thermal.apply',
    'catalogue.get','fields.get','fields.components','fields.apply','fields.set','fields.unset',
    'design.variables.schema','design.variables.series','design.variables.import','design.boxes.mesh','design.boxes.around','design.targets.schema','zones.list','zones.add','zones.remove','objects.list','objects.put',
    'objects.delete','objects.reorder','config.preview','config.validate',
    'changes.list','history.capacity','history.undo','history.redo','materials.list',
    'materials.liquid.list','materials.liquid.preview','materials.liquid.apply','materials.liquid.review',
    'materials.transport.list','materials.transport.review','materials.transport.preview','materials.transport.apply',
    'materials.properties','materials.solids.list','materials.solids.preview','materials.solids.apply','materials.preview','materials.apply','plan.apply','package.preflight',
})

# These read the library or a saved review. Operations that read the case itself keep the
# pending-edit guard, like thermal.preview, so they never describe an older case.
MATERIAL_READS=frozenset({
    'materials.fluid.list','materials.fluid.preview','materials.fluid.review',
    'materials.mixture.review','materials.compatibility',
    'materials.solution.list','materials.solution.preview','materials.solution.review',
})

class Commands:
    def __init__(self,window):
        self.w=window
        self.doc=window.su2_document
        self.session=self.doc.session
        self.ops={op:fn for op,fn in self.session.ops.items() if op in ALLOWED}
        self.ops.update({'run.start':self.start_run,'run.continue':self.continue_run,'run.cancel':self.cancel_run})
        from .heat_source import preview as heat_preview
        from .handoff_fan import Fan
        fan=Fan(self.w)
        self.ops.update({'mesh.fan.info':fan.info,'mesh.fan.preview':fan.preview,'mesh.fan.apply':fan.apply})
        from .handoff_motion import request
        self.ops['mesh.motion.preview']=lambda model,speed,unit='rad/s':request(self.w,model,speed,unit)
        self.ops['mesh.motion.apply']=lambda model,speed,unit='rad/s':request(self.w,model,speed,unit,apply=True)
        self.ops['mesh.heat_source']=lambda:heat_preview(self.w,self.session.case)
        self.ops.update({'mesh.info':self.info,'mesh.record_quality':self.record_quality,'mesh.quality_fields':self.quality_fields,'results.show_cell_field':self.cell_field,'mesh.quality':self.quality,'catalogue.get':self.catalogue,'expressions.check':audit,
                         'monitors.pressure':self.pressure_monitors,'mesh.orientation':self.orientation,'mesh.check':self.check,'results.fields':self.fields,
                         'run.acoustics':self.acoustics,'run.tables':self.tables,'run.table':self.table,'run.comparison':self.comparison,'run.convergence':self.convergence,'run.stations':self.stations,'run.sensitivity':self.sensitivity,'run.ffd':self.ffd,'run.status':self.w.su2_job.status,'run.console':self.console,'mesh.handoff':self.handoff,'mesh.nearest_point':self.nearest_point,'results.element_samples':self.element_samples,'results.probe':self.probe,'results.graphics.probe':self.graphics_probe,'results.pressure_spectrum':self.pressure_spectrum,
                         'results.path':self.path_sample,'results.wall':self.wall,'results.histogram':self.histogram,
                         'results.scatter':self.scatter,'results.times':self.times,'results.select_time':self.select_time,
                         'results.show_field':self.show,'viewport.fit':self.fit})

        from functools import partial as named
        wall=named(self.wall)
        from .result_contracts import describe
        given={k:dict(required=p.default is p.empty,default=None if p.default is p.empty else p.default)
               for k,p in signature(wall).parameters.items()}
        wall._su2_contract=dict(marker=dict(type='string',nullable=False,description='Boundary name.'),
                                **describe('results.wall',{k:v for k,v in given.items() if k!='marker'}))
        self.ops['results.wall']=wall
        from . import desktop_console
        self.ops.update(desktop_console.commands(window))
        from . import desktop_images,desktop_case_report
        self.ops.update(desktop_case_report.commands(window))
        from . import plot_experiment
        self.ops.update(plot_experiment.commands(window))
        from . import desktop_plot_api
        self.ops.update(desktop_plot_api.commands(window))
        from . import desktop_animation_api
        self.ops.update(desktop_animation_api.commands(window))
        from . import desktop_scene_api
        self.ops.update(desktop_scene_api.commands(window))
        from . import desktop_scene_tools
        self.ops.update(desktop_scene_tools.commands(window))
        from . import scene_annotations
        self.ops.update(scene_annotations.commands(window))
        from . import desktop_scene_repeats
        self.ops.update(desktop_scene_repeats.commands(window))
        from . import desktop_scene_export
        self.ops.update(desktop_scene_export.commands(window))
        from . import desktop_scene_3d
        self.ops.update(desktop_scene_3d.commands(window))
        from . import desktop_snapshot_context
        self.ops.update(desktop_snapshot_context.commands(window))
        from . import desktop_snapshot
        self.ops.update(desktop_snapshot.commands(window))
        from . import history_fft
        self.ops.update(history_fft.commands(window))
        from . import desktop_fft
        self.ops.update(desktop_fft.commands(window))
        from . import desktop_quantities
        self.ops.update(desktop_quantities.commands(window))
        from . import quantity_definitions
        self.ops.update(quantity_definitions.commands(window))
        from . import result_expressions
        self.ops.update(result_expressions.commands(window))
        from . import material_ops
        self.ops.update(material_ops.operations(self.session))
        from functools import partial
        self.ops.update({'images.gallery':partial(desktop_images.gallery,window),
                         'images.select':partial(desktop_images.choose,window),
                         'images.settings':partial(desktop_images.settings,window),
                         'images.recipe':lambda item:desktop_images.saved_recipe(window,item).toDict(),
                         'images.replay':partial(desktop_images.replay,window),
                         'images.export':partial(desktop_images.export,window)})
        from .desktop_zone_meshes import commands as zone_mesh_commands,load_run,preflight
        self.ops.update(zone_mesh_commands(window))
        self.ops['package.preflight']=partial(preflight,window)
        self.ops['mesh.load_zones']=partial(load_run,window)
        self.ops['results.load_latest']=self.load_latest
        from .desktop_series import series_from_run
        self.ops['results.load_series']=partial(series_from_run,window)
        from . import desktop_zone_results as zone_results
        from .desktop_view_switch import apply as relative_velocity, corotating
        self.ops['results.relative_velocity']=partial(relative_velocity,window)
        self.ops['results.corotating_view']=partial(corotating,window)
        self.ops.update({'results.zones':partial(zone_results.info,window),
                         'results.fit_zone':partial(zone_results.fit,window),
                         'results.select_zone':partial(zone_results.select,window),
                         'results.load_zone_series':partial(zone_results.series_from_run,window),
                         'results.load_zones':partial(zone_results.from_run,window)})
        from .desktop_cgns import Import
        cgns=Import(window)
        self.ops.update({'mesh.cgns.upload':cgns.append,'mesh.cgns.apply':cgns.apply,
                         'mesh.cgns.cancel':cgns.cancel})
        from .desktop_replace import Replacement
        replacement=Replacement(window)
        self.ops.update({'mesh.replace.upload':replacement.append,'mesh.replace.deformation':replacement.deformation,
                         'mesh.replace.preview':replacement.preview,'mesh.replace.apply':replacement.apply,
                         'mesh.replace.cancel':replacement.cancel})
        from . import desktop_transform as edit
        def transform(kind,values,source,target,confirm=False):
            if confirm is not True:
                raise ValueError('Set confirm=true to change the mesh.')
            return edit.apply(window,kind,values,source,target)
        self.ops.update({'mesh.transform.preview':lambda kind,values:edit.preview(window,kind,values),
                         'mesh.transform.apply':transform,
                         'mesh.transform.undo':lambda source:edit.revert(window,source),
                         'mesh.export':self.mesh_export})
        from .desktop_viewport import commands
        self.ops.update(commands(window))
        from .desktop_dock_exports import exports
        self.ops.update(exports(window))
        from . import desktop_tree
        self.ops.update(desktop_tree.commands(window))
        from . import desktop_surfaces
        self.ops.update(desktop_surfaces.commands(window))
        from . import desktop_cells
        self.ops.update(desktop_cells.commands(window))
        from . import surface_output
        self.ops.update(surface_output.commands(window))
        from . import desktop_graphic_api
        self.ops.update(desktop_graphic_api.commands(window))
        self.ops.update({'viewport.inspect':self.inspect_id,'viewport.surface_point':self.surface_point,'mesh.measure':self.measure,
                         'design.boxes.around':self.box_around})

        self.ops.update({'viewport.snapshot':self.snapshot,'viewport.select_polygon':self.select_polygon,
                         'viewport.selection.clear':self.clear_selection,
                         'viewport.measure':self.annotate,'viewport.measure.clear':self.clear_measure})
        from . import mesh_check_ops
        self.ops.update(mesh_check_ops.commands(window))
        from . import saved_views
        self.ops.update(saved_views.commands(window))
        from . import format_ops
        self.ops.update(format_ops.commands(window))
        from . import surface_solution
        self.ops.update(surface_solution.background(window))
        from . import setup_ops
        self.ops.update(setup_ops.commands(window))
        from . import chemistry_ops
        self.ops.update(chemistry_ops.commands(window))
        from . import companion_files
        self.ops.update(companion_files.commands(window))
        from . import run_control
        self.ops.update(run_control.commands(window))
        from . import input_folder
        self.ops.update(input_folder.commands(window))
        from . import check_list
        self.ops.update(check_list.commands(window))
        from . import import_cancel
        self.ops.update(import_cancel.commands(window))
        # Commands of the base shell last, and never over an existing operation.
        from . import desktop_project_commands
        self.ops.update(desktop_project_commands.commands(window))
        from . import desktop_classic_api
        for op,fn in desktop_classic_api.commands(window).items():
            self.ops.setdefault(op,fn)
        from . import results_ops
        for op,fn in results_ops.commands(window).items():
            self.ops.setdefault(op,fn)
        from . import desktop_batch_api
        for op,fn in desktop_batch_api.commands(window).items():
            self.ops.setdefault(op,fn)
        from . import user_materials
        for op,fn in user_materials.commands(window).items():
            self.ops.setdefault(op,fn)
        from . import original_commands
        for op,fn in original_commands.commands(window).items():
            self.ops.setdefault(op,fn)
        # Original names of operations that SU2Flow offers under another name. Last, so the first name wins.
        from . import original_aliases
        for op,fn in original_aliases.commands(window,self.execute).items():
            self.ops.setdefault(op,fn)
        from . import original_commands_more
        for op,fn in original_commands_more.commands(window).items():
            self.ops.setdefault(op,fn)
        from . import original_setup
        for op,fn in original_setup.commands(window).items():
            self.ops.setdefault(op,fn)
        from .optimization_mark import with_kind
        self.ops['models.summary']=with_kind(window,self.ops['models.summary'])
        from . import original_boundary
        for op,fn in original_boundary.commands(window).items():
            self.ops.setdefault(op,fn)
        from . import original_results
        for op,fn in original_results.commands(window,self.execute).items():
            self.ops.setdefault(op,fn)
        for old,new in original_aliases.OLD_IDS.items():
            if old in self.ops:
                self.ops[new]=self.ops.pop(old)

    async def load_latest(self,replace=False):
        if type(replace) is not bool:
            raise ValueError('Use a boolean for replace.')
        if await self.w.su2_job.import_result(**(dict(replace=True) if replace else {})) is None:
            raise ValueError('The import was cancelled. The current result is unchanged.')
        from .desktop_zone_results import info
        from .run_volumes import left_out
        missing,note=left_out(self.w)
        return dict(fields=self.fields(),shown=self.w.su2_job.shown(),missing_fields=list(missing),
                    note=note,**info(self.w))

    def mesh_export(self,offset=0,limit=1048576,zone=None):
        import su2_results,base64,hashlib
        if not su2_results.active(self.w):
            raise ValueError('Load a mesh first.')
        raw=self.w.su2_raw_mesh
        if zone is not None:
            from .zone_meshes import unpack
            files=unpack(raw)
            if zone not in self.w.su2_blocks:
                raise ValueError('Choose an available mesh zone.')
            raw=list(files.values())[list(self.w.su2_blocks).index(zone)]
        if type(offset) is not int or not 0<=offset<=len(raw) or type(limit) is not int or not 1<=limit<=1048576:
            raise ValueError('Specify a byte offset inside the mesh and a limit of 1 to 1048576 bytes.')
        piece=raw[offset:offset+limit]
        from core.source_store import digest_of
        return dict(sha256=digest_of(raw),offset=offset,total=len(raw),
                    data=base64.b64encode(piece).decode('ascii'))

    def snapshot(self,scale=1,transparent=False,white_paper=False,quality=95,dpi=0,
                 samples=0,include_legend=True,include_annotations=True,copy_to=None):
        from .desktop_viewport import snapshot
        return snapshot(self.w,dict(scale=scale,transparent=transparent,white_paper=white_paper,
            quality=quality,dpi=dpi,samples=samples,include_legend=include_legend,
            include_annotations=include_annotations),copy_to)

    def select_polygon(self,vertices,visible_only=False,add=False):
        from .desktop_viewport import polygon
        return polygon(self.w,vertices,visible_only,add)

    def clear_selection(self):
        from .desktop_viewport import tools
        tools(self.w).clearSelection()

    def annotate(self,points,kind='distance'):
        from .desktop_viewport import annotate
        return annotate(self.w,points,kind)

    def clear_measure(self):
        from .desktop_viewport import tools
        tools(self.w).clearMeasurements()

    def inspect_id(self,kind,index,highlight=False,centre=False):
        from .desktop_viewport import inspect_id
        return inspect_id(self.w,kind,index,highlight,centre)

    def surface_point(self,x,y):
        from .desktop_viewport import surface_point
        return surface_point(self.w,x,y)

    def box_around(self,marker,margin=0.0,planar=False):
        from math import isfinite
        from .ffd_preview import around,boundary_points
        try:
            size=float(margin)
        except (TypeError,ValueError):
            size=float('nan')
        if isinstance(margin,bool) or not isfinite(size):
            raise ValueError('Enter one finite number for the margin.')
        return dict(coords=around(boundary_points(self.w,marker),size,planar))

    def measure(self,points):
        from .desktop_viewport import measure
        return measure(self.w,points)

    def catalogue(self):
        result=self.session.catalogue()
        result['operations']={op:{key:{'required':v.default is v.empty,
            'default':None if v.default is v.empty else v.default}
            for key,v in signature(fn).parameters.items()} for op,fn in self.ops.items()}
        from .parameter_contracts import catalogue
        result['parameter_schemas'] = catalogue(self.ops, result['operations'])
        from .result_contracts import results
        result['result_schemas'] = results(self.ops)
        from su2flow_ui.commands import default_registry
        from .operation_descriptions import complete,describe
        complete(result['parameter_schemas'])
        result['descriptions'] = describe(result['operations'],result['result_schemas'],
            {op:command.description for op,command in default_registry().operations.items()})
        return result

    def check(self):
        import su2_mesh,su2_results
        if not su2_results.active(self.w):
            raise ValueError('Load a mesh first.')
        return su2_mesh.check(self.w)

    async def info(self):
        from .desktop_quality import info_behind
        result=await info_behind(self.w)
        from .cgns_sections import items
        result['cell_sections']=[dict(id=key,name=label) for key,label,_ in items(self.w)]
        from .zone_meshes import combined,describe
        if combined(self.w.su2_raw_mesh):
            result['zone_files']=describe(self.w.su2_raw_mesh)
        record=getattr(self.w,'su2_replacement',None)
        if record:
            from .mesh_replace import outstanding
            result['replacement']=dict(record)
            if record.get('zones'):
                try:
                    warnings=outstanding(record['zones'],self.w.su2_geometry[1],self.w.su2_document.session.case)
                except ValueError as exc:
                    warnings=dict(warning=str(exc))
                result['replacement'].update(warnings)
        return result

    def record_quality(self,apply=False):
        from .quality_fields import record
        return record(self.session,apply)

    async def quality_fields(self,fields=None):
        from .desktop_quality_fields import make
        return await make(self.w,fields)

    def cell_field(self,key=None):
        from .desktop_quality_fields import names
        from su2_results import show_field
        if key is not None and key not in names(self.w):
            raise ValueError('Generate the selected cell field first.')
        show_field(self.w,key,cell=True)
        return key

    async def quality(self,region='',non_orth=70.,skew=4.):
        from .desktop_quality import geometry,diagnostics
        from .desktop_orientation import options
        from .volume_service import beside
        settings,mesh=options(self.w,region),self.w.su2_geometry
        zone=geometry(self.w,region)[1]
        report=await beside(lambda:diagnostics(zone,non_orth,skew,**settings))
        if self.w.su2_geometry is not mesh or options(self.w,region)!=settings:
            raise ValueError('The mesh or its boundary settings changed during the check. Repeat it.')
        return report

    async def orientation(self,region='',marker=None,highlight=None,cells=None):
        from .desktop_orientation import show
        from .desktop_quality import highlight as clear
        if highlight is not None and type(highlight) is not bool:
            raise ValueError('Highlight must be a boolean.')
        report=(await self.quality(region))['orientation']
        if marker is not None and not any(m['name']==marker for m in report['markers']):
            raise ValueError('Unknown boundary marker.')
        if cells is not None and (marker is not None or cells not in ('flip','inconsistent','flat')):
            raise ValueError('Select a boundary or a cell test (flip, inconsistent or flat).')
        if highlight is True and cells is not None:
            from .desktop_quality import geometry
            name,_=geometry(self.w,region)
            selected=report['cells'][cells]
            clear(self.w,name,selected)
            report['highlighted']=len(selected)
        elif highlight is True:
            report['highlighted']=show(self.w,region,report,marker)
        elif highlight is False:
            clear(self.w,None,[])
            report['highlighted']=0
        return report

    def start_run(self, mode='direct', ranks=None, gradient=None, optimizer='SLSQP', extras=None, confirm=False,
                  launch=None, start_from=None):
        """Write a new run folder and start SU2 on this computer. Follow it with run.status."""
        if confirm is not True:
            raise ValueError('Set confirm=true to start a local run.')
        if reason:=project_busy(self.w):
            raise ValueError(reason)
        job=self.w.su2_job
        job.start(mode=mode,ranks=ranks,gradient=gradient,optimizer=optimizer,extras=extras,launch=launch,
                  **({} if start_from is None else dict(start_from=start_from)))
        return job.status()

    def continue_run(self, confirm=False):
        """Continue the last run in a new run folder, as the button of the Run page does."""
        if confirm is not True:
            raise ValueError('Set confirm=true to continue the local run.')
        if reason:=project_busy(self.w):
            raise ValueError(reason)
        job=self.w.su2_job
        if job.active:
            raise ValueError('A run is already active.')
        if self.doc.pending:
            raise ValueError('Apply or revert pending desktop edits first.')
        job.start(mode='direct',resume=True)
        return job.status()

    def cancel_run(self, confirm=False):
        """Request local cancellation and retain completed output files."""
        if confirm is not True:
            raise ValueError('Set confirm=true to request cancellation of the active local run.')
        job=self.w.su2_job
        requested=job.stop()
        if requested and job.folder and not (job.folder/'cancel.request').exists():
            raise ValueError('The stop request could not be written to the run folder. run.force_stop ends the solver.')
        return dict(requested=requested,reason=None if requested else job.why_not_stopped(),status=job.status())

    def acoustics(self, name, pressure, time=None, sample_rate=None, pressure_scale=None,
                  reference_pressure=20e-6, skip_samples=0, segment_length=None,
                  overlap=0.5, window='hann', detrend='mean', last_per_step=False,
                  custom_pressure_units=False):
        from .acoustics import analyze
        return analyze(self.w.su2_job.folder, name, pressure, time=time, sample_rate=sample_rate,
                       pressure_scale=pressure_scale, reference_pressure=reference_pressure,
                       skip_samples=skip_samples, segment_length=segment_length, overlap=overlap,
                       window=window, detrend=detrend, last_per_step=last_per_step,
                       custom_pressure_units=custom_pressure_units)

    def tables(self):
        from .run_tables import tables
        return tables(self.w.su2_job.folder)

    def table(self,name,offset=0,limit=500):
        from .run_tables import page
        return page(self.w.su2_job.folder,name,offset,limit)

    def sensitivity(self,name=None,field='Surface_Sensitivity',percentile=100,marker=None):
        from .desktop_sensitivity import clear,show
        if name is None:
            return dict(restored=clear(self.w))
        return show(self.w,self.w.su2_job.folder,name,field,percentile,marker)

    def ffd(self,name,show=False,percentile=100,field='GRADIENT'):
        if type(show) is not bool:
            raise ValueError('Show must be a boolean.')
        if show:
            from .desktop_sensitivity import ffd
            return ffd(self.w,self.w.su2_job.folder,name,percentile,field)
        from .ffd_results import load
        return load(self.w.su2_job.folder,name,field)

    def stations(self,name,baseline=None):
        from .run_tables import station_profile
        return station_profile(self.w.su2_job.folder,name,baseline)

    async def convergence(self):
        import asyncio
        from .solver_convergence import read
        return await asyncio.to_thread(read,self.w.su2_job.folder)

    def comparison(self,baseline=None,target=None):
        from .run_tables import comparison
        return comparison(self.w.su2_job.folder,baseline,target)

    def console(self):
        job=self.w.su2_job
        if job.tail or job.active or job.folder is not None or job.phase!='Idle':
            return list(job.tail)
        from .desktop_console import run_log
        from .run_status import saved_console_tail
        return saved_console_tail(run_log(self.w))

    def handoff(self):
        import su2_results
        if not su2_results.active(self.w) or not getattr(self.w,'su2_handoff',None):
            raise ValueError('Load a FoamMesh project first.')
        from .mesh_handoff import grade
        info=self.w.su2_handoff
        m=info['manifest']
        return dict(case_id=info['provenance']['caseId'],revision=m['mesh']['revision'],
                    filename=info['filename'],producer=m['producer'],regions=m['regions'],
                    patches=m['patches'],relations=m.get('relations',[]),roles=info['roles'],
                    applied=info['written'],notes=info['notes'],validation=m['validation'],mesh_grade=grade(m),
                    transform=getattr(self.w,'su2_transform',None),revision_review=info.get('revision_review'),
                    unsupported=m.get('unsupported',[]),setup=m.get('setup',{}))

    def pressure_monitors(self, probes, stride=1, apply=False):
        from .pressure_monitors import configure
        import su2_results
        if not su2_results.active(self.w) or len(self.w.su2_geometry[1].zones)!=1:
            raise ValueError('Load a single-zone mesh first.')
        return configure(self.session,self.w.su2_geometry[1].zones[0].ndime,probes,stride,apply)

    def nearest_point(self,coordinates):
        from .probes import nearest
        from .desktop_viewport import grid
        return nearest(grid(self.w),coordinates)

    def element_samples(self,point,field):
        from .desktop_probes import element_samples
        return element_samples(self.w,point,field)

    def graphics_probe(self, point, field, *, time='latest', region='', rctx=None):
        from .quantity_point import graphics_probe
        return graphics_probe(self.w, point, field, time=time, region=region, rctx=rctx)

    def probe(self,point,field,element=None):
        from .desktop_probes import trace
        return trace(self.w,point,field,element)

    def pressure_spectrum(self,point,pa_per_unit,reference_pa=None,element=None):
        from .probes import pressure
        return pressure(self.probe(point,'DG element Pressure' if element is not None else 'Pressure',element),pa_per_unit,reference_pa)

    async def path_sample(self,points,fields,samples=200,shape='poly',time=None,
                          times=None,stat='off',time_from=None,time_to=None):
        from .desktop_spatial import behind,path_sample,spatial_series
        return await behind(self.w,lambda w:spatial_series(w,lambda stamp:path_sample(w,points,fields,samples,shape,stamp),
                                                           time,times,stat,time_from,time_to),
                            current=time is None and times is None)

    async def wall(self,marker,fields,time=None,axis='s',start='front',direction='top',normal=2,origin=(0,0,0),
                   times=None,stat='off',time_from=None,time_to=None):
        from .desktop_spatial import behind,wall,spatial_series
        return await behind(self.w,lambda w:spatial_series(w,lambda stamp:wall(w,marker,fields,stamp,axis,start,direction,
                                                                              normal,origin),
                                                           time,times,stat,time_from,time_to),
                            current=time is None and times is None)

    async def histogram(self,field,bins=32,weight='measure',time=None):
        from .desktop_spatial import behind,histogram,payload
        return await behind(self.w,lambda w:payload(histogram(w,field,bins,weight,time)),current=time is None)

    async def scatter(self,x,y,time=None):
        from .desktop_spatial import behind,scatter,payload
        return await behind(self.w,lambda w:payload(scatter(w,x,y,time)),current=time is None)

    def times(self):
        from .desktop_series import times
        return times(self.w)

    async def select_time(self,time):
        from .desktop_series import ready,select,time_key
        time_key(time)
        await ready(self.w,time)
        return select(self.w,time)

    def fields(self):
        import su2_results
        if not su2_results.active(self.w):
            return []
        return [a.text() for a in self.w.su2_fields.actions()[1:] if a.isEnabled()]

    def show(self,key=None):
        from su2_results import show_field
        if key is not None and key not in self.fields():
            raise ValueError('Unknown point field.')
        show_field(self.w,key)
        return key

    def fit(self):
        self.w.renderingView().fitCamera()

    def execute(self,op,**params):
        if op=='window.project.status':     # answers while a project change replaces the document
            return self.ops[op](**params)
        if self.doc is not self.w.su2_document or self.session is not self.doc.session:
            if switching(self.w):
                raise ValueError('Wait for the project change to finish. Read window.project.status.')
            raise ValueError('This API session has expired.')
        from .original_aliases import OLD_IDS,arguments
        op=OLD_IDS.get(op,op)
        from .desktop_project_commands import refuse_window_only
        refuse_window_only(op)
        fn=self.ops[op]
        params=arguments(op,fn,params)
        signature(fn).bind(**params)
        from .run_control import DIRECT,STOPS
        # An alias calls execute again with its SU2 operation, which applies the rules below.
        if op=='run.cancel' or op in STOPS or getattr(fn,'_su2_alias',None) is True:
            return fn(**params)
        if getattr(self.w,'su2_transform_busy',False) and op not in ('run.status','run.console','mesh.cgns.cancel','mesh.import.cancel'):
            raise ValueError(project_busy(self.w) or 'Wait for the mesh transform to finish.')
        from .desktop_viewport import SHELL_ROUTES, GRAPHIC_ROUTES
        from .desktop_project_commands import DIRECT as PROJECT_DIRECT
        PROJECT_DIRECT={OLD_IDS.get(name,name) for name in PROJECT_DIRECT}
        from .original_boundary import DIRECT as BOUNDARY_READS
        if op in BOUNDARY_READS or op=='mesh.import.cancel':
            return fn(**params)
        from .original_commands_more import DIRECT as MORE_READS
        from .original_results import DIRECT as RESULT_READS
        if op in PROJECT_DIRECT or op in MORE_READS or op in RESULT_READS:
            return fn(**params)
        from .original_setup import DIRECT as SETUP_READS
        if op in SETUP_READS:
            return fn(**params)
        if op=='run.continue' or op in DIRECT:
            return fn(**params)
        from .desktop_classic_api import ROUTES,SYNCED
        from .result_expressions import NAMES as EXPRESSIONS
        from .results_ops import NAMES as RESULTS
        from .original_commands import DIRECT as ORIGINAL
        if op in ORIGINAL or op in EXPRESSIONS or op in RESULTS or (op in ROUTES and op not in SYNCED):
            return fn(**params)
        if op in ('results.graphic_view.rendering_mode_set','results.plots.list','results.plots.get') or op in GRAPHIC_ROUTES or op in SHELL_ROUTES or op.startswith(('console.', 'docks.', 'workspace.', 'results.scaffolds.', 'results.cell_selections.', 'results.graphics.flow.', 'results.graphics.contour.', 'results.scenes.')):
            return fn(**params)
        from .user_materials import LIBRARY_ONLY
        from .chemistry_ops import FILE_ONLY
        from .companion_files import FILE_ONLY as COMPANIONS
        if op in LIBRARY_ONLY or op in FILE_ONLY or op in COMPANIONS:
            return fn(**params)
        if op in MATERIAL_READS or op.startswith(('results.files.','mesh.from_','reports.quantity.','reports.case.','results.reports.case_report_template','images.','viewport.','mesh.transform.','mesh.replace.','mesh.cgns.')) or op in ('mesh.export','design.variables.schema','design.variables.series','design.variables.import','design.boxes.mesh','design.boxes.around','design.targets.schema') or op in ('mesh.measure','catalogue.get','expressions.check','materials.list','materials.properties',
                  'materials.liquid.list','materials.liquid.preview','materials.liquid.review',
                  'materials.transport.list','materials.transport.review','materials.transport.preview','materials.solids.preview','materials.solids.list','materials.preview','mesh.check','mesh.info','mesh.quality','mesh.quality_zones','mesh.interfaces','mesh.periodic','mesh.orientation','mesh.quality_fields','results.show_cell_field','run.acoustics','run.fft','run.tables','run.table','run.comparison','run.convergence','run.stations','run.sensitivity','run.ffd','run.status','run.console','run.batch.status','batch.stop','mesh.handoff','mesh.nearest_point','results.element_samples','results.probe','results.graphics.probe','results.experiment.import','results.fft','results.pressure_spectrum','results.wall','results.path','results.scatter','results.histogram','results.times','results.select_time','results.fields','results.show_field','results.zones','results.fit_zone','results.relative_velocity','results.corotating_view','results.load_latest','results.load_series','results.load_zone_series','results.load_zones','results.select_zone','viewport.fit','results.surface_files.list','results.surface_files.inspect','results.surface_files.compare','results.surface_files.values'):
            return fn(**params)
        if reason:=project_busy(self.w):       # an edit made now would be lost with the old document
            raise ValueError(reason)
        if self.doc.pending:
            raise ValueError('Apply or revert pending desktop edits first.')
        if op=='plan.apply' and params.get('check') is True:
            return fn(**params)                # a test on a copy: nothing is read from the window or written
        if self.doc.loaded or self.doc.bound is not None:
            self.doc.sync()
        elif op in ('config.preview','config.validate','fields.get','fields.components','package.preflight'):
            self.doc.sync()
        if op=='fields.apply':
            from .desktop_outputs import apply_outputs
            from functools import partial
            fn=partial(apply_outputs,self.w,self.session)
        if op=='fields.components' and params.get('key')=='CUSTOM_OUTPUTS':
            from .desktop_outputs import mesh_context
            from .custom_outputs import preview
            from .component_api import inspect
            from .model import plain
            scope=params.get('scope','master')
            result=plain(inspect(self.session,params['key'],scope,params.get('rows'),syntax_only=True))
            context=mesh_context(self.w,scope)
            if context:
                result['mesh_targets']=dict(dimension=context['dimension'],markers=sorted(context['markers']))
            from .output_symbols import contexts
            result['profiles']=contexts(self.session.case,scope,context.get('dimension'))
            if params.get('rows') is not None:
                _,result['warnings']=preview(self.session.case.table.get('CUSTOM_OUTPUTS'),result['rows'],
                                              profiles=result['profiles'],**context)
            return result
        before=self.session.case
        undo=self.session.undo_stack.copy()
        redo=self.session.redo_stack.copy()
        mark=len(self.session.events)
        bound=self.doc.bound
        def restore():
            self.session.case=before
            self.session.undo_stack,self.session.redo_stack=undo,redo
            del self.session.events[mark:]
            self.session.active={s:set(before.applicable(s)) for s in before.scopes()}
        try:
            result=fn(**params)
        except Exception:
            if self.session.case is not before:     # a later step failed: take the earlier ones back
                restore()
                if self.doc.bound is not bound and bound is not None:
                    self.doc.bound=bound
                    apply_widgets(self.w,bound)
            raise
        if self.session.case is not before:
            state=decode(self.session.case)
            if state!=self.doc.bound:
                try:
                    apply_widgets(self.w,state)
                except Exception:
                    restore()
                    raise
                self.doc.bound=state
            self.doc.loaded=True
            self.doc.refresh()
        return result

def switching(window):
    """True while a project change that an API command started is running."""
    host=getattr(window,'_windowCommandHost',None)
    state=host.status() if host is not None else {}
    return state.get('state') in ('running','switching') and state.get('action') in ('open','new','close','save_as')

def project_busy(window):
    """Why the document cannot be used now, or None. Also while the window reads a project a person opened."""
    if switching(window):
        return 'Wait for the project change to finish. Read window.project.status.'
    host=getattr(window,'_windowCommandHost',None)
    if host is not None and getattr(host,'loading',bool)():
        from su2flow_ui.view.main_window.window_host import LOADING
        return LOADING
    return None

def project_changed(window):
    """The document is being replaced. A change made by hand ends the API session.
    One that a confirmed API command started keeps it, bound again by switch_ended."""
    api=getattr(window,'su2_api',None)
    if api is not None and switching(window):
        api.interrupt()
    else:
        stop(window)

def switch_ended(window):
    api=getattr(window,'su2_api',None)
    if api is not None and api.commands.doc is not window.su2_document:
        api.rebind(Commands(window),window._project.path)

def hold(window):
    """The command core for Settings > Local API: the one of the document API, bound to the open document."""
    window.su2_api_held=True
    api=window.su2_api
    if api is None:
        api=window.su2_api=Core(Commands(window),window._project.path)
    elif not switching(window):
        doc=window.su2_document
        if api.commands.doc is not doc or api.commands.session is not doc.session:
            api.rebind(Commands(window),window._project.path)
    return api

def release(window):
    """Settings > Local API stopped. The core ends with it unless the document API still listens."""
    window.su2_api_held=False
    api=getattr(window,'su2_api',None)
    if api is not None and not api.listening:
        window.su2_api=None
        api.stop()

def stop(window):
    """End the document API session. The commands stay while Settings > Local API uses them."""
    api=getattr(window,'su2_api',None)
    if api is not None:
        if getattr(window,'su2_api_held',False):
            api.interrupt()
            api.unlisten()
        else:
            window.su2_api=None
            api.stop()
        window.su2_stop.setEnabled(False)
        window.su2_start.setText('Start program API for this session…')

def start(window):
    if window.su2_api is None:
        window.su2_api=Bridge(Commands(window),window._project.path)
    elif not window.su2_api.listening:
        hold(window).listen()       # Settings > Local API made it
    if not window.su2_stop.isEnabled():
        window.su2_stop.setEnabled(True)
        window.su2_start.setText('Program API details…')
    return window.su2_api

def details(window):
    api=start(window)
    box=QMessageBox(window)
    box.setWindowTitle('Program API for this session')
    known='' if api.trust is not None and api.trust.keys else 'This build trusts no program yet, so every command is refused. '
    box.setText('Only a program that this build trusts can use the API. It proves itself with a signed key. '+known+
                'A trusted program can edit the document, control its viewport, start, continue, cancel or force-stop runs on this computer, delete the output files of finished runs in this project, and create, open, save or close projects in any folder you can use. Runs, deletions and project changes need confirm=true in the request. The program can send that itself, so this window does not ask you again. The token in the details only starts the key check. It opens no command.')
    box.setInformativeText(f'http://127.0.0.1:{api.port}/v1/handshake')
    box.setDetailedText('Authorization: Bearer '+api.token)
    box.exec()

def install(cls):
    from . import optimization_mark
    optimization_mark.install(cls)
    from . import desktop_scene_tools
    desktop_scene_tools.install()
    from . import scene_annotations
    scene_annotations.install()
    from . import desktop_scene_repeats
    desktop_scene_repeats.install()
    from . import desktop_scene_3d
    desktop_scene_3d.install()
    from . import desktop_snapshot_context
    desktop_snapshot_context.install()
    from . import desktop_cells, desktop_cell_editor
    desktop_cells.install()
    desktop_cell_editor.install()
    from su2flow_ui.view.main_window.window_host import WindowCommandHost
    ended=WindowCommandHost.switchEnded
    if not getattr(ended,'su2_api',False):
        def switch_end(host):
            was=host._state.get('state')
            ended(host)
            window=host._ref()
            if was=='switching' and window is not None:
                switch_ended(window)
        switch_end.su2_api=True
        WindowCommandHost.switchEnded=switch_end
    init=cls.__init__
    def setup(window):
        init(window)
        from PySide6QtAds import CDockManager
        CDockManager.setFloatingContainersTitle('SU2Flow')
        window.su2_api=None
        menu=window._ui.menuSetting
        window.su2_start=menu.addAction('Start program API for this session…',lambda:details(window))
        window.su2_stop=menu.addAction('Stop program API for this session',lambda:stop(window))
        window.su2_stop.setEnabled(False)
        QApplication.instance().aboutToQuit.connect(lambda:stop(window))
    cls.__init__=setup
