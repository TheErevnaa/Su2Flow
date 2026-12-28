"""Connect direct SU2 scalar overlays to the original Results image gallery."""
import asyncio
from hashlib import sha256
from core.source_store import digest_of
from pathlib import Path
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4
from su2flow_ui.app import app
from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
from su2flow_ui.view.results.workspace import images_page as images
from su2flow_ui.view.results.workspace.image_recipes import WorkspaceRecipeBackend
import su2_results
from .project_store import ZoneSnapshot
from .desktop_series import ready as ready_time,select,times
from . import gallery_mixed,gallery_scene,point_pictures
from .field_names import shown


def scalars(w):
    if not su2_results.active(w) or su2_results.region(w) not in w.su2_blocks:
        return {}
    data=w.su2_blocks[su2_results.region(w)]['internalMesh'].dataSet
    out={}
    for association,arrays in [('point',data.GetPointData()),('cell',data.GetCellData())]:
        for i in range(arrays.GetNumberOfArrays()):
            a=arrays.GetArray(i)
            if a and a.GetName() and a.GetNumberOfComponents()==1:
                name=a.GetName()
                zone=su2_results.region(w)
                key='su2:'+association+':'+('' if zone==DEFAULT_REGION_NAME else zone+':')+name
                title=shown(name) if zone==DEFAULT_REGION_NAME else f'{zone} · {shown(name)}'
                out[key]=images.ImageItem(key,title,association.capitalize()+' scalar',
                    'Points' if association=='point' else 'Cells',field=name)
    return out


@contextmanager
def centred(w):
    c=w.renderingView()._view.renderer().GetActiveCamera()
    old=c.GetWindowCenter()
    try:
        c.SetWindowCenter(0,0)
        yield
    finally:
        c.SetWindowCenter(*old)


def camera(w):
    c=w.renderingView()._view.renderer().GetActiveCamera()
    return dict(position=list(c.GetPosition()),focalPoint=list(c.GetFocalPoint()),
                viewUp=list(c.GetViewUp()),parallel=bool(c.GetParallelProjection()),
                parallelScale=c.GetParallelScale(),
                viewAngle=c.GetViewAngle())


def position(w,state,*,restore_clip=False):
    renderer=w.renderingView()._view.renderer()
    c=renderer.GetActiveCamera()
    c._ffStraight=None
    c.SetPosition(*state['position'])
    c.SetFocalPoint(*state['focalPoint'])
    c.SetViewUp(*state['viewUp'])
    c.SetParallelProjection(state['parallel'])
    c.SetParallelScale(state['parallelScale'])
    c.SetViewAngle(state.get('viewAngle',30))
    c._ffStraight=state.get('_straight')
    if restore_clip and '_live_clip' in state:
        c.SetClippingRange(*state['_live_clip'])
    else:
        renderer.ResetCameraClippingRange()
    renderer.GetRenderWindow().Render()


def snapshot(w):
    if getattr(w,'su2_surface_view',None):
        raise ValueError('Return to the project view before exporting scalar fields.')
    saved_camera = camera(w)
    saved_camera['_live_clip'] = w.renderingView()._view.renderer().GetActiveCamera().GetClippingRange()
    saved_camera['_straight']=getattr(w.renderingView()._view.renderer().GetActiveCamera(),'_ffStraight',None)
    saved_camera['_blocks']=getattr(w,'su2_blocks',None)     # stays in memory, so restore() reads no file
    return (w.su2_geometry,getattr(w,'su2_frames',None),times(w)['selected'],
            getattr(w,'su2_solution',None),
            getattr(w,'su2_field',None),getattr(w,'su2_cell_field',None),list(getattr(w,'su2_props',[])),saved_camera)


def matches(w,token):
    return (su2_results.active(w) and w.su2_geometry is token[0]
            and getattr(w,'su2_frames',None) is token[1]
            and (token[1] is not None or getattr(w,'su2_solution',None) is token[3])
            and (not isinstance(token[3],ZoneSnapshot) or su2_results.region(w)==token[3].selected))


def restore(w,token):
    if not matches(w,token):
        return
    _,_,stamp,_,field,cell,props,cam=token
    if stamp is not None and stamp!=times(w)['selected']:
        select(w,stamp)
    view=w.renderingView()
    for prop in w.su2_props:
        view.removeActor(prop)
    w.su2_props=props
    for prop in props:
        view.addActor(prop)
    w.su2_field,w.su2_cell_field=field,cell
    position(w,cam,restore_clip=True)
    view.refresh()


def show(w,key):
    item=scalars(w).get(key)
    if item is None:
        raise ValueError('The selected scalar is no longer available.')
    su2_results.show_field(w,item.field,cell=key.startswith('su2:cell:'))
    point_pictures.dress(w)
    w.renderingView()._view.renderer().GetRenderWindow().Render()


def mesh_id(w):
    zone=su2_results.region(w)
    return 'su2:mesh:'+digest_of(w.su2_raw_mesh)+('' if zone==DEFAULT_REGION_NAME else ':'+zone)


def keep_times(provider,left):
    """Remember the time each graphic had before the first saved scene of an export moved it."""
    if left:
        kept=provider.__dict__.setdefault('_su2_graphic_times',{})
        for graphic,time in left:
            kept.setdefault(graphic.uuid,(graphic,time))


def own_view(provider,item):
    """Whether the picture has a camera of its own choice: a saved scene's, or "The current view for all"."""
    if getattr(provider,'cameraMode','own')=='current':
        return True
    return item.kind==images.KIND_SCENE and bool(getattr(getattr(item.ref,'payload',None),'cameraJson',None))


def as_drawn(provider,spec):
    """``spec`` as the picture is drawn: "Fit the model" would replace the camera the user chose."""
    from dataclasses import replace
    if not getattr(provider,'_su2_own_view',False):
        return spec
    return replace(spec,asSeen=True,extra={**spec.extra,'fit':False})


def install():
    from dataclasses import replace
    from . import gallery_vectors
    provider=images.WorkspaceImageProvider
    init=images.ImagesPage.__init__
    def setup(page,*args,**kwargs):
        init(page,*args,**kwargs)
        original=page._exportFn
        def capture(spec,src):
            if gallery_vectors.contains_document(src):
                # ImagesPage._finish owns the archive for the entire selection.
                combined=getattr(page,'_su2_pdf_staging',None)==Path(spec.path).parent
                return gallery_vectors.export(original,replace(spec,zip=False),src,combined_page=combined)
            late=gallery_scene.unsettled(page._provider)
            if late is not None:
                raise ValueError(f'Show the time {late} s first, or save this scene as a file.')
            spec=as_drawn(page._provider,spec)
            if not hasattr(page._provider,'_su2_before'):
                return original(spec,src)
            # The generic resetForExport calls ResetCamera, which fits the far field.
            if _sync_feature_opacity(app.window):
                # The exporter can read the most recent frame without repainting.
                app.window.renderingView()._view.renderer().GetRenderWindow().Render()
            with centred(app.window):
                return original(replace(spec,asSeen=True),src)
        page._exportFn=capture
    images.ImagesPage.__init__=setup
    from . import gallery_layout
    gallery_layout.install(images.ImagesPage)
    original_items,prepare,finish=provider.items,provider.prepare,provider.finishExport
    available,current,step=provider.timeValues,provider.currentTime,provider.applyTime

    def items(p):
        return original_items(p)+list(scalars(app.window).values())

    def begin(p,item):
        w=app.window
        p._su2_own_view=False
        keep_times(p,gallery_scene.leave(w,p))
        if (su2_results.active(w) and not getattr(w,'su2_surface_view',None)
                and not hasattr(p,'_su2_batch')):
            p._su2_batch=snapshot(w)
        batch=getattr(p,'_su2_batch',None)
        if batch and not matches(w,batch):
            raise ValueError('The project changed during export.')
        if not item.id.startswith('su2:'):
            point_pictures.require(w,p,item)
            if hasattr(p,'_su2_before'):
                restore(w,p._su2_before)
                del p._su2_before
                p._eyesBack()
            scene=False
            if batch:
                scene=item.kind==images.KIND_SCENE and gallery_scene.enter(w,p,item)
                if getattr(w,'su2_props',None):
                    su2_results.show_field(w)
                # A preceding scene may have tilted the shared camera.
                position(w,batch[-1])
            prepare(p,item)
            p._su2_own_view=own_view(p,item)
            if scene:
                gallery_scene.show(w,p)
            return
        if not hasattr(p,'_su2_before'):
            p._su2_before=batch or snapshot(w)
        if not matches(w,p._su2_before):
            raise ValueError('The project changed during export.')
        p.onlyMesh()
        show(w,item.id)
        position(w,p._su2_before[-1])

    def end(p):
        p._su2_own_view=False
        before=p.__dict__.pop('_su2_before',None)
        batch=p.__dict__.pop('_su2_batch',None)
        try:
            keep_times(p,gallery_scene.leave(app.window,p))
        finally:
            graphics=list(p.__dict__.pop('_su2_graphic_times',{}).values())
            try:
                finish(p)
            finally:
                if batch or before:
                    restore(app.window,batch or before)
        if graphics:
            from . import time_sync
            from su2flow_ui.core_utils.tasks import spawn
            time_sync.selected(app.window)      # the open views go back to the time of the window
            shown=set(p._workspace._viewport.activeGraphicUids())
            spawn(gallery_scene.times_back([(g,t) for g,t in graphics if g.uuid not in shown]),
                  name='images.sceneTimes')

    def values(p):
        stamps=times(app.window)['seconds']
        return list(map(float,stamps)) if stamps else available(p)

    def clock(p):
        stamp=times(app.window)['selected']
        return float(stamp) if stamp is not None else current(p)

    async def move(p,stamp):
        w=app.window
        if not hasattr(p,'_su2_before'):
            await step(p,stamp)
            if hasattr(p,'_su2_scene'):
                gallery_scene.show(w,p,stamp)
            return
        if not matches(w,p._su2_before):
            raise ValueError('The series changed during export.')
        await ready_time(w,stamp)
        if not matches(w,p._su2_before):
            raise ValueError('The series changed during export.')
        select(w,stamp)
        position(w,p._su2_before[-1])

    settle=provider.settle
    async def ready(p,*args,**kwargs):
        scene=getattr(p,'_su2_scene',None)
        if scene:
            await gallery_scene.graphics_time(p,scene['state']['time'])
        elif '_su2_graphic_times' in p.__dict__:
            # A scene before this picture left its graphics at the time of the scene.
            await gallery_scene.times_back(list(p._su2_graphic_times.values()))
        await settle(p,*args,**kwargs)
        if scene:
            await _finish_features(app.window)
        if hasattr(p,'_su2_before'):
            if not matches(app.window,p._su2_before):
                raise ValueError('The project changed while drawing an image.')
            await _finish_features(app.window)
            position(app.window,p._su2_before[-1])

    def scene_time(p,item):
        from su2flow_ui.view.results.graphics import scene_tools as st
        saved=getattr(getattr(item.ref,'payload',None),'cameraJson',None)
        state=gallery_scene.look_state(st.splitSceneCamera(saved)[1]) if saved else None
        return state and state['time']

    provider.sceneTime=scene_time
    provider.settle=ready
    provider._su2_step=step

    provider.items,provider.prepare,provider.finishExport=items,begin,end
    provider.timeValues,provider.currentTime,provider.applyTime=values,clock,move
    install_recipes()
    gallery_vectors.install(images)
    install_thumbnails()


def _scalar_appearance(w, spec):
    from .desktop_viewport import _active_mode, _live_table
    return dict(mode=_active_mode(w), log=bool(_live_table(w).GetScale()),
                legend=bool(w.su2_props[1].GetVisibility() and getattr(spec, 'includeLegend', True)))


def _mesh_appearance(w):
    # Classic Points and Wireframe leave some inactive VTK properties untouched.
    # Retain only active mesh properties, without copying any geometry.
    from su2flow_ui.mesh.mesh_model import isMeshPart
    saved = []
    for actor in w.renderingView()._view.renderer().GetActors():
        if isMeshPart(actor):
            prop = actor.GetProperty()
            copy = prop.NewInstance()
            copy.DeepCopy(prop)
            saved.append((prop, copy))
    return saved


async def _finish_features(w):
    from .desktop_viewport import _active_mode
    if _active_mode(w) == 'feature':
        task = getattr(app.meshModel(), '_featureTask', None)
        if task is not None and not task.done():
            await asyncio.shield(task)
        _sync_feature_opacity(w)


def _sync_feature_opacity(w):
    # Single images may bypass the asynchronous series settle hook. Always
    # match the original page opacity for freshly built edge actors.
    from .desktop_viewport import _active_mode
    if app.window is w and _active_mode(w) == 'feature':
        from su2flow_ui.view.shell.setup_display import setSetupMeshContext
        from su2flow_ui.view.shell.viewport_tools import isResultsPage
        setSetupMeshContext(isResultsPage(w._shell.lastPage()))
        return True
    return False


def _temporary_mode(w, index):
    view = w.renderingView()
    previous = getattr(view, '_opRunning', False)
    try:
        # Drive the original mesh actors without recording a user command.
        view._opRunning = True
        view._ui.renderingMode.setCurrentIndex(index)
    finally:
        view._opRunning = previous


async def _prepare_appearance(w, recipe):
    from su2flow_ui.commands.results_graphics.window import RENDERING_MODES
    # Older captures used an independent shaded, linear actor.
    style = (recipe.camera or {}).get('su2Scalar', dict(mode='surface', log=False, legend=True))
    if (not isinstance(style, dict) or style.get('mode') not in RENDERING_MODES
            or any(type(style.get(key)) is not bool for key in ('log', 'legend'))):
        raise ValueError('Invalid scalar appearance in the saved recipe.')
    if 'su2Scalar' in (recipe.camera or {}):
        from su2flow_ui.view.widgets.rendering_view import _modeName
        combo = w.renderingView()._ui.renderingMode
        index = next((i for i in range(combo.count()) if _modeName(i) == style['mode']), None)
        if index is None:
            raise ValueError('The saved display mode is unavailable.')
        # Recreate the original draw order. Clear the scalar before changing
        # modes so signals never mutate the actor held by the restore token.
        su2_results.show_field(w)
        _temporary_mode(w, index)
        await _finish_features(w)
    return style


def _replay_appearance(w, style):
    from .desktop_viewport import _apply_field_style, _live_table, _log_supported
    table = _live_table(w)
    if style['log'] and not _log_supported(table):
        raise ValueError('Saved log scale requires a positive field range with distinct limits.')
    _apply_field_style(w.su2_props[0], style['mode'])
    w.su2_props[1].SetVisibility(style['legend'])
    if style['log']:
        table.SetScaleToLog10()
    else:
        table.SetScaleToLinear()


def install_recipes():
    record=images.ImagesPage._recordRecipe
    backend=WorkspaceRecipeBackend
    fields,apply,undo,clock=backend.fields,backend.apply,backend.restore,backend.times

    def save(page,item,result,stamp,spec):
        if getattr(page,'_su2_pdf_staging',None)==Path(spec.path).parent:
            return  # Individual pages are transient, not replayable gallery files.
        if not item.id.startswith('su2:'):
            record(page,item,result,stamp,as_drawn(page._provider,spec))
            if item.kind==images.KIND_SCENE and su2_results.active(app.window):
                gallery_scene.record(page,item,result.paths)
            return
        w=app.window
        stamp=times(w)['selected'] if stamp is None else stamp
        graphic=SimpleNamespace(uuid=mesh_id(w),name='Mesh',time=stamp or 0)
        recipe=page.recipeBackend.recipeFor(graphic,(spec.widthPx,spec.heightPx),stamp)
        from su2flow_ui.base.render.image_recipes_store import nearestCamera
        recipe.camera=dict(camera(w), su2Scalar=_scalar_appearance(w, spec))
        recipe.view=recipe.cameraView=nearestCamera(recipe.camera)
        recipe.field,recipe.fieldText,recipe.cmap=item.id,item.field,point_pictures.scheme().name
        from su2flow_ui.view.results.graphics import picture_fit
        picture_fit.note(recipe,spec,result)
        for path in result.paths:
            page.store.setRecipe(path,recipe,save=False)
        page.store.save()

    def choices(b):
        return fields(b)+[(k,f'{shown(item.field)} ({item.sub})') for k,item in scalars(app.window).items()]

    def stamps(b):
        return list(map(float,times(app.window)['seconds'])) or clock(b)

    async def load(b,recipe):
        if not recipe.graphicUid.startswith('su2:mesh:'):
            if su2_results.active(app.window) and b._workspace is not None:
                return await gallery_scene.apply_native(app.window,b,recipe,apply,undo)
            return await apply(b,recipe)
        w=app.window
        if not su2_results.active(w) or mesh_id(w)!=recipe.graphicUid:
            raise ValueError('Load the mesh and select the result zone saved with this image.')
        before=snapshot(w)
        mode=w.renderingView()._ui.renderingMode.currentIndex()
        properties=_mesh_appearance(w)

        try:
            if times(w)['seconds']:
                await ready_time(w,recipe.t)
                select(w,recipe.t)
            elif recipe.t:
                raise ValueError('Load the series for this image.')
            style = await _prepare_appearance(w, recipe)
            if not matches(w, before):
                raise ValueError('The series changed while preparing the recipe.')
            show(w,recipe.field)
            _replay_appearance(w, style)
            point_pictures.colours(w.su2_props[0].GetMapper().GetLookupTable(),recipe.cmap or 'SU2')
            from su2flow_ui.base.render import capture_settle
            await capture_settle.settled()
            if recipe.usesExactCamera():
                position(w,recipe.camera)
            else:
                b._applyCamera(recipe)
            b.renderWindow().Render()
        except BaseException:
            if matches(w,before):
                _temporary_mode(w,mode)
                for prop, saved in properties:
                    prop.DeepCopy(saved)
                restore(w,before)
            raise
        return dict(su2=before,graphic=None,scaffold=None,su2Mode=mode,su2Properties=properties)

    async def reset(b,token):
        if 'su2View' in token:
            return await gallery_scene.restore_native(app.window,b,token,undo,*token['su2View'])
        if 'su2' not in token:
            return await undo(b,token)
        if matches(app.window,token['su2']):
            if 'su2Mode' in token:
                _temporary_mode(app.window,token['su2Mode'])
                for prop, saved in token['su2Properties']:
                    prop.DeepCopy(saved)
            restore(app.window,token['su2'])

    images.ImagesPage._recordRecipe=save
    backend.fields,backend.apply,backend.restore,backend.times=choices,load,reset,stamps
    render=backend.render
    async def draw(b,recipe,spec):
        if not recipe.graphicUid.startswith('su2:mesh:'):
            if su2_results.active(app.window) and b._workspace is not None:
                return await gallery_scene.render(b,recipe,spec)
            return await render(b,recipe,spec)
        from dataclasses import replace
        stage=images.WorkspaceImageProvider(b._workspace)
        try:
            stage.onlyMesh()        # as in the first export: no graphic and no surface over the field
            token=await b.apply(recipe)
            try:
                with centred(app.window):
                    return b._exportFn(replace(spec,asSeen=True),b.renderWindow())
            finally:
                await b.restore(token)
        finally:
            stage._eyesBack()
            stage._surfacesBack()
    backend.render=draw



def page_for(w):
    for page in w.findChildren(images.ImagesPage):
        if page.isVisibleTo(w) and su2_results.active(w):
            return page
    raise ValueError('Open Results → Images with a loaded mesh.')


def gallery(w):
    page=page_for(w)
    if not page._exporting:
        page.refresh()
    def describe(item):
        info=dict(id=item.id,name=item.name,group=item.grp,field=item.field)
        src=getattr(item,'_su2_document',None)
        if src is not None and src.page is not None:
            info.update(page=src.page+1,document=item.path.name)
        return info
    return dict(items=[describe(i) for i in page.model.items()],
                selected=page.model.selectedIds(),busy=page._exporting,times=times(w),
                presets=list(images.PRESETS))


def choose(w,ids):
    page=page_for(w)
    if page._exporting or page.recipeBusy:
        raise ValueError('Wait for the current image export.')
    if not isinstance(ids,list) or not all(isinstance(k,str) for k in ids) or len(ids)!=len(set(ids)):
        raise ValueError('Choose distinct image IDs.')
    page.refresh()
    if any(page.model.item(k) is None for k in ids):
        raise ValueError('Unknown gallery item.')
    page.model.setFilter('all')
    page.model.clear()
    for i,k in enumerate(ids):
        page.model.click(k,ctrl=i>0)
    return page.model.selectedIds()


def media_folder(w):
    from su2flow_ui.services.results.media_service import MediaService
    from su2flow_ui.services.results import result_files
    root=Path(result_files.case_root()).resolve()
    folder=MediaService.mediaRoot()
    if (folder is None or folder.resolve()!=root/'results'/'media'
            or not root.is_relative_to(Path(w._project.path).resolve(strict=True))):
        raise ValueError('Select a local Results media folder.')
    return folder


async def export(w,ids,width=960,height=640,frames='current',fmt='png',preset=None):
    page=page_for(w)
    if page._exporting or page.recipeBusy:
        raise ValueError('Wait for the current export or recipe.')
    if frames not in ('current','all','range') or (frames!='current' and not times(w)['seconds']):
        raise ValueError('Choose current or load a series to use all frames or a range.')
    native_size=width is None and height is None
    if not native_size and not all(type(n) is int and 16<=n<=8192 for n in (width,height)):
        raise ValueError('Choose dimensions from 16 to 8192 pixels or use null for both to follow the form.')
    formats=gallery_mixed.formats(images)
    if (not isinstance(fmt,str) or fmt not in formats or
            (preset is not None and (not isinstance(preset,str) or preset not in images.PRESETS))):
        raise ValueError('Use a supported Images format and a built-in preset.')
    folder=media_folder(w)
    items,plots=gallery_mixed.selection(images,page._provider,ids,folder,fmt)
    from copy import deepcopy
    settings=deepcopy(page.form.settings)
    if preset:
        settings.applyPreset(preset)
    combine=settings.pdf1 and fmt=='pdf'
    settings.pdf1=False
    settings.ftype=formats[fmt]
    settings.fmt=fmt
    if not native_size:
        settings.smode='pixels'
        settings.pw,settings.ph=width,height
    dimensions=images.outputSize(settings,page._viewSize(),images.contentFractionFor(items[0]))
    if not all(16<=n<=8192 for n in dimensions):
        raise ValueError('Adjust size or crop for a final image between 16 and 8192 pixels per side.')
    settings.times=frames
    settings.folder=str(folder)
    settings.after=[]
    settings.pattern='SU2Flow_'+uuid4().hex+'_{n}_{field}_{time}.'+fmt
    settings.exists='number'
    # Pack the combined response only after plots and pictures have completed.
    pack=settings.zip
    settings.zip=False
    settings.fix()
    if settings.fmt!=fmt:
        raise ValueError('Unknown image format.')
    old=page.form.settings
    done=[]
    receive=done.append
    page.exportFinished.connect(receive)
    staging=None
    try:
        if combine:
            from tempfile import TemporaryDirectory
            staging=TemporaryDirectory(prefix='su2flow-pages-')
            settings.folder=staging.name
            page._su2_pdf_staging=Path(staging.name)
        page.form.settings=settings
        steps=gallery_mixed.frame_count(page)
        previous_task=getattr(page,'_savedPlotExport',None)
        page.exportItemsLocal(items)
        plot_task=getattr(page,'_savedPlotExport',None) if plots else None
        if plots:
            if plot_task is previous_task:
                raise ValueError(page.lastStatus or 'The plot export did not start.')
            page.recipeBusy=True
        while page._exporting:
            await asyncio.sleep(.05)
        if plot_task:
            await plot_task
        # FoamFlow 1.1.7 reports plots and pictures once, with the plots first.
        if not done or done[0]['errors'] or done[0]['skipped']:
            raise ValueError(page.lastStatus or 'Image export failed.')
        written=done[0]['paths']
        generated,normal=written[:len(plots)],written[len(plots):]
        if media_folder(w)!=folder:
            raise ValueError('The project changed during export.')
        files=gallery_mixed.ordered_files(images,items,plots,normal,generated,steps,Path(settings.folder))
        warnings=list(done[0]['warnings']) if done else []
        if combine:
            target=folder/('SU2Flow_'+uuid4().hex+'.pdf')
            gallery_mixed.combine_pdf(Path(staging.name),files,target)
            from . import desktop_scene_media
            if not desktop_scene_media._fingerprint(target,remember=True):
                warnings.append('PDF saved but unavailable for gallery preview (32 MiB limit).')
            files=[target.name]
            page._status(f'Exported one PDF to {folder}.')
        result=dict(files=files,paths=[str(folder/name) for name in files],warnings=warnings)
    finally:
        if plots:
            page.recipeBusy=False
        page.exportFinished.disconnect(receive)
        page.form.settings=old
        if staging:
            page.__dict__.pop('_su2_pdf_staging',None)
            staging.cleanup()
        page.form.refresh()
        page.refresh()
    if pack:
        result['archive']=await asyncio.to_thread(gallery_mixed.archive_bytes,folder,files)
    return result



def install_thumbnails():
    from collections import OrderedDict
    from dataclasses import replace
    from PySide6.QtGui import QImage,QPainter
    from PySide6.QtCore import QPoint
    from vtkmodules.vtkRenderingCore import vtkRenderer,vtkRenderWindow,vtkWindowToImageFilter
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from PySide6.QtWidgets import QApplication
    import numpy as np
    original=images.thumbnailFor
    preview=images.ExportPreview.render_image
    cache=OrderedDict()
    target=None

    def patches(w,actor):
        """The same colours on the boundary of a volume. Its mapper would search all cells for the outer faces."""
        from vtkmodules.vtkRenderingCore import VTK_SCALAR_MODE_USE_CELL_FIELD_DATA,vtkActor,vtkPolyDataMapper
        blocks,volume=w.su2_blocks[su2_results.region(w)],actor.GetMapper()
        if volume.GetInput() is not blocks['internalMesh'].dataSet or volume.GetInput().GetCell(0).GetCellDimension()!=3:
            return [actor]
        cell=volume.GetScalarMode()==VTK_SCALAR_MODE_USE_CELL_FIELD_DATA
        props=[]
        for item in blocks['boundary'].values():
            data=item.dataSet
            if not (data.GetCellData() if cell else data.GetPointData()).HasArray(volume.GetArrayName()):
                return [actor]
            mapper=vtkPolyDataMapper()
            mapper.SetInputData(data)
            mapper.SetScalarMode(volume.GetScalarMode())
            mapper.SelectColorArray(volume.GetArrayName())
            mapper.SetLookupTable(volume.GetLookupTable())
            mapper.SetScalarRange(*volume.GetScalarRange())
            props.append(vtkActor())
            props[-1].SetMapper(mapper)
        return props or [actor]

    def thumb(item):
        nonlocal target
        w=app.window
        if not item.id.startswith('su2:') or item.id not in scalars(w):
            return original(item)
        source=w.renderingView()._view.renderer()
        cam=source.GetActiveCamera()
        dataset=w.su2_blocks[su2_results.region(w)]['internalMesh'].dataSet
        key=(item.id,repr(getattr(w,'su2_film_range',None)),dataset.GetMTime(),cam.GetMTime(),source.GetBackground(),source.GetBackground2())
        if key in cache:
            cache.move_to_end(key)
            return cache[key]
        from .gallery_vectors import postponed
        if postponed():
            return images._placeholder(item)
        if target is None:
            target=vtkRenderWindow()
            target.SetOffScreenRendering(1)
            target.SetMultiSamples(0)
            target.SetSize(336,200)
            import atexit
            atexit.register(target.Finalize)
            QApplication.instance().aboutToQuit.connect(target.Finalize)
        renderer=vtkRenderer()
        renderer.SetBackground(*source.GetBackground())
        renderer.SetBackground2(*source.GetBackground2())
        renderer.SetGradientBackground(source.GetGradientBackground())
        renderer.GetActiveCamera().DeepCopy(cam)
        renderer.GetActiveCamera().SetWindowCenter(0,0)
        actor,table=su2_results.scalar_actor(w,item.field,item.id.startswith('su2:cell:'))
        point_pictures.colours(table)
        for prop in patches(w,actor):
            renderer.AddActor(prop)
        renderer.ResetCameraClippingRange()
        target.AddRenderer(renderer)
        try:
            target.Render()
            read=vtkWindowToImageFilter()
            read.SetInput(target)
            read.ReadFrontBufferOff()
            read.ShouldRerenderOff()
            read.Update()
            rgb=vtk_to_numpy(read.GetOutput().GetPointData().GetScalars())
            rgb=np.ascontiguousarray(rgb.reshape(200,336,3)[::-1])
            image=QImage(rgb.data,336,200,336*3,QImage.Format_RGB888).copy()
            cache[key]=image
            while len(cache)>96:
                cache.popitem(last=False)
            return image
        finally:
            target.RemoveRenderer(renderer)

    def render(panel,frame):
        item=panel._item
        if item is not None and item.kind==images.KIND_FILE:
            # Saved pixels already include their own overlays. Never invent
            # timestamps, annotations or legends from the scene mock-up.
            settings=panel._settings
            try:
                panel._settings=replace(settings,stamp=False,ann=False,legend=False,axes=False)
                return preview(panel,frame)
            finally:
                panel._settings=settings
        if not item or not item.id.startswith('su2:'):
            return preview(panel,frame)
        s=panel._settings
        panel._settings=replace(s,stamp=False,ann=False)
        try:
            image=preview(panel,frame)
        finally:
            panel._settings=s
        stamp=times(app.window)['selected']
        if s.stamp and stamp is not None:
            painter=QPainter(image)
            painter.setPen(images.previewInk(s,s.clearBackground()))
            painter.drawText(QPoint(6,15),f't = {stamp} s')
            painter.end()
        return image

    def beside(view,item):
        """The field on the mesh and its colour bar, for the preview."""
        w=app.window
        if not item.id.startswith('su2:') or item.id not in scalars(w):
            return None
        from .gallery_vectors import postponed
        if postponed():
            return None
        from vtkmodules.vtkRenderingAnnotation import vtkScalarBarActor
        from su2flow_ui.view.results.graphics.graphic_view import _legendFonts
        actor,table=su2_results.scalar_actor(w,item.field,item.id.startswith('su2:cell:'))
        point_pictures.colours(table)
        bar=vtkScalarBarActor()
        title,table=su2_results.bar_title(w,item.field,item.id.startswith('su2:cell:'),table)
        bar.SetLookupTable(table)
        bar.SetTitle(title)
        bar.SetVerticalTitleSeparation(14)
        bar.SetNumberOfLabels(5)
        bar.SetPosition(.85,.24)
        bar.SetWidth(.11)
        bar.SetHeight(.52)
        bar.UnconstrainedFontSizeOn()
        _legendFonts(bar)
        from su2flow_ui.base.render import export_ink
        from su2flow_ui.view.results.graphics.legend_layout import textColourFor
        colour=textColourFor(export_ink.paperOf(view._view.renderer().GetRenderWindow()))
        for text in (bar.GetTitleTextProperty(),bar.GetLabelTextProperty()):
            text.SetColor(*(colour or (1.,1.,1.)))
        return patches(w,actor),bar

    from su2flow_ui.view.results.workspace import preview_export
    preview_export.registerBeside(beside)
    images.thumbnailFor=thumb
    images.ExportPreview.render_image=render



def saved_recipe(w,item):
    page=page_for(w)
    if page._exporting or page.recipeBusy:
        raise ValueError('Wait for the active export.')
    page.refresh()
    entry=page.model.item(item)
    if not entry or entry.kind!=images.KIND_FILE or entry.path.resolve().parent!=media_folder(w).resolve():
        raise ValueError('Select a saved image in the current project.')
    recipe=page.recipeFor(item)
    if not recipe or not (recipe.graphicUid.startswith('su2:mesh:') or gallery_scene.metadata(recipe)):
        raise ValueError('The selected image has no scalar or scene recipe.')
    return recipe


async def replay(w,item,field=None,time=None,colour=None):
    recipe=saved_recipe(w,item)
    if gallery_scene.metadata(recipe) and any(x is not None for x in (field,time,colour)):
        raise ValueError('Field, time and colour overrides require a scalar recipe.')
    page=page_for(w)
    if field is not None:
        choice=scalars(w).get(field)
        if choice is None:
            raise ValueError('Select an available scalar.')
        recipe.field,recipe.fieldText=field,choice.field
    if time is not None:
        if type(time) not in (int,float) or time not in list(map(float,times(w)['seconds'])):
            raise ValueError('Select a loaded time in seconds.')
        recipe.t=time
    if colour is not None:
        if colour!='SU2' and colour not in dict(page.recipeBackend.colourScales()):
            raise ValueError('Choose a gallery colour scale.')
        recipe.cmap=colour
    if not all(16<=n<=8192 for n in recipe.size()):
        raise ValueError('Use a recipe between 16 and 8192 pixels per side.')
    target=media_folder(w)/('SU2Flow_'+uuid4().hex+'.png')
    page.recipeBusy=True
    try:
        result=await page.recipeBackend.render(recipe,page._recipeSpec(recipe,target))
        if not target.is_file():
            raise ValueError('Unable to render the saved image.')
        page._afterWrite([target],recipe)
        return dict(name=target.name,path=str(target),warnings=list(result.warnings),recipe=recipe.toDict())
    finally:
        page.recipeBusy=False



def settings(w,values=None,preset=None):
    """Expose the native export controls without remote file or clipboard actions."""
    from copy import deepcopy
    from su2flow_ui.commands.workspace import image_ops
    page=page_for(w)
    if page._exporting or page.recipeBusy:
        raise ValueError('Wait for the active export.')
    allowed=set(image_ops.FIELDS)-{'folder','pattern','after','exists'}
    form=page.form
    if preset is not None or values is not None:
        draft=deepcopy(form.settings)
        if preset is not None:
            if not isinstance(preset,str) or preset not in images.PRESETS:
                raise ValueError('Choose a built-in image preset.')
            draft.applyPreset(preset)
        if values is not None:
            if not isinstance(values,dict) or set(values)-allowed:
                raise ValueError('Use supported image controls only.')
            from su2flow_ui.services.results_api.errors import ResultsApiError
            try:
                image_ops.check_values(values)
            except ResultsApiError as exc:
                raise ValueError(str(exc)) from exc
            for key,value in values.items():
                setattr(draft,key,value)
            draft.preset='custom'
            draft.fix()
            if values.get('fmt',draft.fmt)!=draft.fmt:
                raise ValueError('Choose a format matching the file type.')
        gallery_mixed.validate_range(draft)
        form.setSettings(draft)
    data=form.settings.toDict()
    return dict(preset=form.settings.preset,values={k:v for k,v in data.items() if k in allowed},
                schema={k:image_ops.FIELDS[k] for k in sorted(allowed)},
                visible=sorted(k for k in allowed if form.isRowVisible(k)))

