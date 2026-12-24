"""Keep the original Images recipe editor and carry its SU2 scene through replay."""
from uuid import UUID


def record(page,item,paths):
    from su2flow_ui.view.results.graphics import scene_tools as st
    scene=getattr(item.ref,'payload',None)
    if not scene or not scene.members:
        return
    from . import scene_su2_state as su2
    _,look=st.splitSceneCamera(scene.cameraJson)
    state=look.pop(su2.KEY,None)
    drawn=getattr(getattr(page,'_provider',None),'_su2_scene',None)
    if state is not None and drawn:
        look[su2.KEY]=dict(drawn['state'])      # with the time of this picture, not only of the scene
    from su2flow_ui.base.render import export_overlays as eo
    renderers=eo.windowRenderers(page.recipeBackend.renderWindow())
    legend=any(p.GetVisibility() for p in eo.propsOfClass(renderers,eo.LEGEND_CLASSES))
    data=dict(id=str(scene.uuid),look=look,legend=legend,members=[
        dict(uid=str(m.graphicUuid),visible=m.visible,opacity=m.opacity) for m in scene.members])
    for path in paths:
        recipe=page.store.recipe(path)
        if recipe and recipe.graphicUid==data['members'][0]['uid']:
            recipe.camera=dict(recipe.camera or {},su2Scene=dict(data,t=recipe.t))
            page.store.setRecipe(path,recipe,save=False)
    page.store.save()


def metadata(recipe):
    data=(recipe.camera or {}).get('su2Scene')
    if data is None:
        return None
    if not isinstance(data,dict) or not isinstance(data.get('members'),list) or not data['members']:
        raise ValueError('Invalid SU2 scene recipe.')
    first=data['members'][0]
    if not isinstance(first,dict) or not first.get('uid'):
        raise ValueError('Invalid SU2 scene graphic.')
    # Explicitly switching the editor to another graphic selects a standalone recipe.
    return data if recipe.graphicUid==first['uid'] else None


def resolve(backend,data):
    from su2flow_ui.base.graphic.scene_model import Scene,SceneMember,ResultsWorkspaceStateManager
    from su2flow_ui.view.results.graphics import scene_tools as st
    scene=next((s for s in ResultsWorkspaceStateManager.scenes() if str(s.uuid)==data.get('id')),None)
    if not scene:
        raise ValueError('The saved scene is missing from this project.')
    members=[SceneMember(*row) for row in validated_members(data,backend._graphicFn)]
    return Scene(scene.uuid,scene.name,members,st.joinSceneCamera(None,data.get('look')))


def look_state(look):
    """The checked SU2 view of a saved look. None for a scene or picture without one."""
    from . import scene_su2_state as su2
    state=(look or {}).get(su2.KEY)
    return None if state is None else su2.check(state)


def picture_state(w,recipe,data):
    """The SU2 view to draw. A time changed in the recipe editor wins over the saved time."""
    from . import scene_su2_state as su2
    state=look_state(data.get('look'))
    if state is None or state['time'] is None or 't' not in data or recipe.t==data['t']:
        return state
    key=su2.loaded_time(w,recipe.t)
    if key is None:             # recipes saved before the editor kept every decimal hold four
        if round(recipe.t,4)==round(data['t'],4):
            return state
        key=su2.loaded_time(w,recipe.t,digits=4)
    if key is None:
        raise ValueError(f'The time {recipe.t:g} s is not loaded.')
    return dict(state,time=key)


def members_times(backend,scene):
    graphics=(backend._graphicFn(m.graphicUuid) for m in scene.members)
    return [(g,g.time) for g in graphics if hasattr(g,'time')]


async def times_back(rows):
    for graphic,time in rows:
        if graphic.time!=time:
            graphic.time=time
            result=graphic.updatePolyMesh()
            if hasattr(result,'__await__'):
                await result


async def graphics_time(provider,time):
    """Move the drawn graphics to ``time``, as the scalar field."""
    if late(provider,time):
        await provider._su2_step(float(time))


def late(provider,time):
    controller=provider._timeController() if time is not None else None
    return controller is not None and bool(controller.times()) and controller.currentTime()!=float(time)


# The first export of a scene draws the same SU2 view that a later export replays.
def enter(w,provider,item):
    from . import scene_su2_state as su2
    from su2flow_ui.view.results.graphics import scene_tools as st
    scene=getattr(item.ref,'payload',None)
    if not getattr(scene,'cameraJson',None) or not getattr(scene,'members',None):
        return False
    state=look_state(st.splitSceneCamera(scene.cameraJson)[1])
    if state is None:
        return False
    su2.require(w,state)
    resolve=getattr(provider._workspace,'_resolveGraphic',lambda uid:None)
    graphics=[g for g in (resolve(m.graphicUuid) for m in scene.members) if hasattr(g,'time')]
    provider._su2_scene=dict(state=state,held=su2.hold(w),times=[(g,g.time) for g in graphics])
    su2.show_data(w,state)
    return True


def show(w,provider,time=None):
    from . import scene_su2_state as su2
    drawn=provider._su2_scene
    if not su2.held_project(w,drawn['held']):
        raise ValueError('The project changed during export.')
    if time is not None:
        drawn['state']=dict(drawn['state'],time=su2.loaded_time(w,time))
        su2.show_data(w,drawn['state'])
    su2.show_display(w,drawn['state'])


def unsettled(provider):
    """The time the graphics still have to move to. A copy to the clipboard cannot wait for them."""
    drawn=getattr(provider,'_su2_scene',None)
    time=drawn and drawn['state']['time']
    return time if drawn and late(provider,time) else None


def leave(w,provider):
    """Put zone, time and display back. Returns the graphics' own times, or None when nothing was held."""
    from . import scene_su2_state as su2
    drawn=provider.__dict__.pop('_su2_scene',None)
    if drawn is None:
        return None
    su2.release(w,drawn['held'])
    return drawn['times']


def validated_members(data,lookup):
    seen=set()
    for m in data['members']:
        if (not isinstance(m,dict) or type(m.get('visible')) is not bool
                or type(m.get('opacity')) not in (int,float) or not 0<=m['opacity']<=1
                or not isinstance(m.get('uid'),str)):
            raise ValueError('Invalid SU2 scene member.')
        uid=UUID(m['uid'])
        if uid in seen:
            raise ValueError('Duplicate SU2 scene member.')
        if lookup(uid) is None:
            raise ValueError(f'The saved scene needs the missing graphic {uid}.')
        seen.add(uid)
        yield uid,m['visible'],m['opacity']


def show_members(provider,backend,scene,apply):
    """Switch visible members on for the picture and keep hidden ones hidden, as Images does."""
    for m in scene.members:
        if m.visible:
            provider._eyeOn(backend._graphicFn(m.graphicUuid))
    apply(backend._workspace,scene)
    viewport=backend._viewportFn()
    for m in scene.members:
        provider._followEye(m.graphicUuid)
        if not m.visible:
            viewport.applyGraphicDisplayProperties(m.graphicUuid,visible=False,opacity=m.opacity)


async def apply_native(w,backend,recipe,apply,undo):
    from . import desktop_images as images, scene_su2_state as su2
    from dataclasses import replace
    from su2flow_ui.view.results.workspace.scenes_page import applySceneToWorkspace
    data=metadata(recipe)
    scene=resolve(backend,data) if data else None
    state=picture_state(w,recipe,data) if data else None
    before=images.snapshot(w)
    if state:
        su2.require(w,state)
        if state['time'] is not None:
            recipe=replace(recipe,t=float(state['time']))
    provider=images.images.WorkspaceImageProvider(backend._workspace)
    provider._snapshotView()
    if provider._viewBefore is None:
        provider.deleteLater()
        raise ValueError('The current view could not be saved for replay.')
    provider._sceneApplied=True
    token,held={},None
    try:
        if state:
            controller=provider._timeController()
            held=dict(su2.hold(w),clock=controller and controller.currentTime(),
                      graphics=members_times(backend,scene))
        if w.su2_props:
            images.su2_results.show_field(w)
        if state:
            if state['time'] is not None:
                from .desktop_series import ready
                await ready(w,su2.loaded_time(w,state['time']))
                if not su2.held_project(w,held):
                    raise ValueError('The project changed while drawing an image.')
            su2.show_data(w,state)
        token=await apply(backend,recipe)
        if scene:
            show_members(provider,backend,scene,applySceneToWorkspace)
            if list(backend._viewportFn().activeGraphicUids())!=[m.graphicUuid for m in scene.members]:
                raise ValueError('The saved scene could not show every graphic.')
            if state:
                await graphics_time(provider,state['time'])
            backend._applyCamera(recipe)
        if state:
            if not su2.held_project(w,held):
                raise ValueError('The project changed while drawing an image.')
            su2.show_display(w,state)
        await provider.settle()
        if state:
            await images._finish_features(w)
        token['su2View']=(provider,before,held)
        return token
    except BaseException:
        await restore_native(w,backend,token,undo,provider,before,held)
        raise


async def restore_native(w,backend,token,undo,provider,before,held=None):
    from . import desktop_images as images, scene_su2_state as su2
    try:
        if held:
            su2.release(w,held)
    finally:
        try:
            if token and images.matches(w,before):
                await undo(backend,token)
        finally:
            try:
                provider._eyesBack()
                if images.matches(w,before):
                    if held:
                        await times_back(held['graphics'])
                    provider._restoreSceneView()
                    if held:
                        await graphics_time(provider,held['clock'])
                    await provider.settle()
            finally:
                provider.deleteLater()
                images.restore(w,before)


async def render(backend,recipe,spec):
    from dataclasses import replace
    from su2flow_ui.view.results.workspace.images_page import ViewSource
    if (metadata(recipe) or {}).get('legend') is False:
        spec=replace(spec,legend=False)
    token=await backend.apply(recipe)
    try:
        return backend._exportFn(spec,ViewSource(backend.renderWindow(),backend.view()._sceneManager))
    finally:
        await backend.restore(token)
