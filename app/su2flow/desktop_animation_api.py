"""Authenticated operations on the active SU2Flow Animations page."""
from pathlib import Path


def _stem(name):
    if (not isinstance(name, str) or not name.strip() or len(name) > 180
            or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name)
            or name.endswith((' ', '.')) or Path(name).is_reserved()):
        raise ValueError("Use a simple animation name without a folder.")
    return name


def _safe_output(page, folder):
    recipe = page.recipeFromForm()
    if recipe is None:
        raise ValueError("Select an animation recipe.")
    _stem(recipe.fileStem(page._fieldName()))
    path = page.outputPath(recipe)
    if path is None or path.parent.resolve() != folder.resolve():
        raise ValueError("Select the project's media folder for the animation.")
    # A picture sequence is a folder of frames. The other formats are one file.
    target = path.with_suffix('') if recipe.fmt == 'png' else path
    if target.exists() or target.is_symlink():
        raise ValueError(f"{target.name} already exists in the media folder. Give the animation another name, "
                         "or remove it.")
    return path


def _public(value):
    if isinstance(value, list):
        return [_public(v) for v in value]
    if isinstance(value, dict):
        return {k: (Path(v).name if k in ('path','recording','output') and isinstance(v,str) else _public(v))
                for k,v in value.items() if k not in ('folder','note')}
    return value


def _action(window, op, **args):
    from su2flow_ui.commands import session, CommandError
    from su2flow_ui.commands.shell import host
    import su2_results
    from .desktop_images import media_folder

    provider = host.attached('animations')
    page = getattr(provider, '_page', None)
    if (page is None or page.window() is not window or not page.isVisibleTo(window)
            or not su2_results.active(window)):
        raise ValueError("Open Results → Animations with a loaded mesh.")
    if op not in ('state','recipes','cancel') and page.isRendering():
        raise ValueError("Wait for the current animation or cancel it.")
    if op in ('set','duplicate','rename','preview','render') and page.currentRecipe() is None:
        raise ValueError("Select an animation recipe.")
    if op == 'recipes':     # the list of the page, with the first one that is not saved yet
        field = page._fieldName()
        return _public(dict(recipes=[dict(r.toDict(), file_stem=r.fileStem(field)) for r in page.recipes()]))
    if op == 'select' and args['item'] not in [r.id for r in page.recipes()]:
        raise ValueError("Choose a recipe ID from the current Animations page.")
    if op == 'set':
        if not isinstance(args['values'],dict) or not args['values']:
            raise ValueError("Supply recipe settings as an object.")
        if 'name' in args['values']:
            _stem(args['values']['name'])
    if op == 'rename':
        _stem(args['name'])
    if op == 'delete':
        if args['confirm'] is not True:
            raise ValueError("Confirm animation recipe deletion explicitly.")
        if not args['id'] or args['id'] not in [r.id for r in page.recipes()]:
            raise ValueError("Choose a recipe ID from the current Animations page.")
    if op in ('preview','render'):
        recipe = page.recipeFromForm()
        if recipe.type == 'sweep' and not page._sectionSweepReady():
            from su2flow_ui.view.results.workspace.animations_page import SWEEP_NEEDS_SECTION
            raise ValueError(SWEEP_NEEDS_SECTION)
        if not page.framePlan(recipe):
            raise ValueError("Choose an available frame range.")
        if op == 'render':
            _safe_output(page,media_folder(window))
    try:
        route = 'workspace.animations.'+op
        reply = session().call(route,args)
        if op == 'set':
            # The original form validates against the proposed frame count
            # but preserves its old frame window when the time bounds move.
            # Reapply only explicitly requested bounds after the widget reset.
            bounds = {k:v for k,v in args['values'].items() if k in ('f0','f1')}
            if bounds and any((v or 0)!=reply['recipe'].get(k) for k,v in bounds.items()):
                reply = session().call(route,dict(values=bounds))
        return _public(reply)
    except CommandError as exc:
        raise ValueError(str(exc)) from exc


def commands(window):
    def call(op, **args):
        return _action(window, op, **args)

    routes = {
        'new': lambda kind='time': call('new',kind=kind),
        'select': lambda item: call('select',item=item),
        'set': lambda values: call('set',values=values),
        'rename': lambda name: call('rename',name=name),
        'delete': lambda id,confirm=False: call('delete',id=id,confirm=confirm),
    }
    for op in ('state','recipes','duplicate','preview','render','cancel','save'):
        routes[op] = (lambda name: lambda: call(name))(op)
    return {'workspace.animations.'+key:fn for key,fn in routes.items()}
