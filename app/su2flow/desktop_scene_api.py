"""Active SU2 scene controls without file operations or external viewers."""


def _checked_members(rows, graphics):
    if not isinstance(rows, list):
        raise ValueError("Supply an ordered list of scene members.")
    seen = set()
    for row in rows:
        if not isinstance(row,dict) or set(row)-{'graphic','visible','opacity'}:
            raise ValueError("Specify graphic, visible and opacity for each scene member.")
        uid = row.get('graphic')
        if not isinstance(uid,str) or uid not in graphics or uid in seen:
            raise ValueError("Select distinct graphics from the current project.")
        seen.add(uid)
        if type(row.get('visible',True)) is not bool:
            raise ValueError("Visibility must be true or false.")
        value = row.get('opacity',1.0)
        if type(value) not in (int,float) or not 0 <= value <= 1:
            raise ValueError("Opacity must be between 0 and 1.")


def _run(window, op, **args):
    from su2flow_ui.commands import session, CommandError
    from su2flow_ui.commands.shell import host
    from su2flow_ui.commands.results_graphics.scenes import scene_dict
    from su2flow_ui.base.graphic.scene_model import ResultsWorkspaceStateManager
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    import su2_results
    provider=host.attached('results_scenes')
    if provider is None or not su2_results.active(window):
        raise ValueError("Open Results → Scenes with a loaded SU2 mesh.")
    try:
        page=provider.page()
        if page.window() is not window or not page.isVisibleTo(window):
            raise ValueError("Open Results → Scenes in the current window.")
        scenes={str(s.uuid):s for s in ResultsWorkspaceStateManager.scenes()}
        graphics={str(g.uuid):g.name for g in GraphicsDB().getVisualReports().values()}
        if op=='results.scenes.state':
            if page.currentTab() == "tools":
                from .desktop_scene_tools import sync_named_views
                sync_named_views(page)
            state=session().call(op,{})
            state.pop('macro_file',None)
            state['shot'].pop('folder',None)
            return dict(state,scenes=[scene_dict(s) for s in scenes.values()],graphics=graphics)
        if op=='results.scenes.tab_select':
            return session().call(op,args)
        if 'scene' in args and (not isinstance(args['scene'],str) or args['scene'] not in scenes):
            raise ValueError("Select a saved scene in this project.")
        if 'name' in args and (not isinstance(args['name'],str) or not args['name'].strip()):
            raise ValueError("Supply a scene name.")
        if op=='workspace.scene.delete' and args['confirm'] is not True:
            raise ValueError("Confirm scene removal explicitly.")
        if op=='results.scenes.apply':
            scene=scenes[args['scene']]
            members=scene_dict(scene)['members']
            _checked_members(members,graphics)
            if not members and not scene.cameraJson:
                raise ValueError("The selected scene has no graphics or camera.")
            # applyScene returns the look parts it applied, not warnings.
            applied=page.applyScene(scene)
            return dict(scene=scene_dict(scene),applied=list(map(str,applied)),
                        warnings=list(getattr(page,'_su2SceneWarnings',())))
        if 'members' in args:
            _checked_members(args['members'],graphics)
        if 'graphics' in args:
            if not isinstance(args['graphics'],list) or not args['graphics']:
                raise ValueError("Choose one or more graphics.")
            _checked_members([dict(graphic=g) for g in args['graphics']],graphics)
        if 'graphic' in args:
            _checked_members([dict(graphic=args['graphic'])],graphics)
        if op=='workspace.scene.member.set':
            if args['visible'] is None and args['opacity'] is None:
                raise ValueError("Set visibility or opacity.")
            index=args['index']
            rows=scene_dict(scenes[args['scene']])['members']
            if type(index) is not int or not 0<=index<len(rows):
                raise ValueError("Choose an existing member index.")
            rows[index].update({k:args[k] for k in ('opacity','visible') if args[k] is not None})
            _checked_members(rows,graphics)
        result=session().call(op,args)
        page._workspace._populate()
        page.refresh()
        return result
    except CommandError as exc:
        raise ValueError(str(exc)) from exc


def _apply(window,uuid):
    """Apply a scene. A coroutine when a worker has to read its time first."""
    from su2flow_ui.base.graphic.scene_model import ResultsWorkspaceStateManager
    from . import scene_su2_state
    scene=next((s for s in ResultsWorkspaceStateManager.scenes() if str(s.uuid)==uuid),None)
    if scene is None or scene_su2_state.unread_time(window,scene) is None:
        return _run(window,'results.scenes.apply',scene=uuid)
    async def later():
        await scene_su2_state.read_time(window,scene)
        return _run(window,'results.scenes.apply',scene=uuid)
    return later()


def commands(window):
    def scene(action,**args):
        return _run(window,'results.scenes.'+action,**args)
    def workspace(action,**args):
        return _run(window,'workspace.scene.'+action,**args)
    return {
        'results.scenes.state':lambda:scene('state'),
        'results.scenes.tab_select':lambda tab:scene('tab_select',tab=tab),
        'results.scenes.scene_save':lambda name:scene('scene_save',name=name),
        'results.scenes.rename':lambda scene,name:_run(window,'results.scenes.rename',scene=scene,name=name),
        'results.scenes.duplicate':lambda scene:_run(window,'results.scenes.duplicate',scene=scene),
        'results.scenes.update':lambda scene,members:_run(window,'results.scenes.update',scene=scene,members=members),
        'results.scenes.apply':lambda scene:_apply(window,scene),
        'workspace.scene.save':lambda name,graphics:workspace('save',name=name,graphics=graphics),
        'workspace.scene.add_graphic':lambda scene,graphic:workspace('add_graphic',scene=scene,graphic=graphic),
        'workspace.scene.member.set':lambda scene,index,visible=None,opacity=None:workspace(
            'member.set',scene=scene,index=index,visible=visible,opacity=opacity),
        'workspace.scene.delete':lambda scene,confirm=False:workspace('delete',scene=scene,confirm=confirm),
    }
