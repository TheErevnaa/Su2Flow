"""Commands of the base shell that the SU2 desktop offers.

Each route calls the registered command of the base shell. It first checks that
the project window of this API session owns the part the command acts on, then
refuses the inputs SU2Flow cannot honour. Commands that SU2 has no use for are not
registered: verification/migration-22/removal/commands.csv lists them.
"""
import asyncio
from dataclasses import dataclass, field
from inspect import Parameter, Signature
from keyword import iskeyword
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from .result_contracts import result_contract

FILE_NAME = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_. ()+-]{0,118}[A-Za-z0-9]')
SWITCH_CONFIRM = ('Set true to close the open project. Its unsaved changes are dropped. This API session continues '
                  'in the project the window then holds.')
RESERVED = re.compile(r'(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?')


@dataclass(frozen=True)
class Route:
    guard: str
    omit: tuple = ()              # original arguments that name a file or a window object
    check: object = None          # check(window, values) raises ValueError
    confirm: bool = False         # asks for confirm although the original command does not
    etag: bool = False            # if_match is required
    suffixes: tuple = ()          # the path argument becomes a new file in the project media folder
    notes: dict = field(default_factory=dict)


# ------------------------------------------------------------------ ownership
def _store(window, values):
    import su2_results
    if not su2_results.active(window):
        raise ValueError('Load a mesh in this project first.')


def _page(window, values):
    from .desktop_tree import _page as page
    return page(window)


def owned(window, widget):
    """True for a live widget of this window, including its own dialogs. A closed dock has no parent widget: the dock
    manager that holds it says which window it belongs to."""
    import shiboken6
    while widget is not None and shiboken6.isValid(widget):
        if widget is window:
            return True
        parent = widget.parentWidget()
        widget = widget.dockManager() if parent is None and hasattr(widget, 'dockManager') else parent
    return False


def _part(name):
    from su2flow_ui.commands.shell import host
    provider = host.attached(name)
    if provider is None:
        raise ValueError('Open the matching page or editor in this window first.')
    return provider


def _widget(name, attribute):
    def guard(window, values):
        _store(window, values)
        if not owned(window, getattr(_part(name), attribute, None)):
            raise ValueError('That page or editor belongs to another window.')
    return guard


def _view(window, values):
    _page(window, values)
    from .desktop_viewport import _require_owned_graphic
    _require_owned_graphic(_part('results_graphic'), window, values.get('graphic'))


def _editor(window, values):
    """An open colour map or graphic editor. The base looks for it by class name."""
    _view(window, values)
    provider = _part('results_graphic')
    from su2flow_ui.commands.errors import CommandError
    try:
        found = provider._window(values['window'])
    except CommandError as exc:
        raise ValueError(str(exc)) from exc
    if not owned(window, found):
        raise ValueError('That editor belongs to another window.')


def _provided(name, method):
    def guard(window, values):
        _page(window, values)
        from su2flow_ui.commands.errors import CommandError
        provider = _part(name)
        try:
            found = getattr(provider, method)(**({'active': False} if method == 'controller' else {}))
        except CommandError as exc:
            raise ValueError(str(exc)) from exc
        # A section controller is a QObject whose parent is a widget.
        widget = found if hasattr(found, 'parentWidget') else found.parent()
        if not owned(window, widget):
            raise ValueError('That tool belongs to another window.')
    return guard


def _shell(window, values):
    if getattr(_part('shell'), '_ctl', None) is None or _part('shell')._ctl._window is not window:
        raise ValueError('No shell is attached to this window.')


def _window(window, values):
    if not _part('project_window').owns(window):
        raise ValueError('Another project window is active.')


def project_switch(window, values):
    """Refusals of a project change that the window would show as a message box."""
    if window.su2_job.active:
        raise ValueError('A run is active. Cancel it or wait for it to finish.')
    for name in ('path', 'location'):
        if name in values and not (isinstance(values[name], str) and Path(values[name]).is_absolute()):
            raise ValueError(f'Supply {name} as an absolute folder path.')
    if 'name' in values:
        folder_name(values['name'])


def folder_name(name):
    """Refuse a project name that is a path, or that Windows would change or reject."""
    if (not isinstance(name, str) or not name.strip() or name != name.strip() or name.endswith('.')
            or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name)
            or re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?', name)):
        raise ValueError('Supply name as one plain folder name, without a path or the characters < > : " / \\ | ? *.')


def _chart(window, values):
    from su2flow_ui.commands.errors import CommandError
    provider = _part('chart_widgets')
    if 'chart' not in values:
        return
    try:
        chart = provider._get(values['chart'])
    except CommandError as exc:
        raise ValueError(str(exc)) from exc
    if not owned(window, chart):
        raise ValueError('That chart belongs to another window.')


def _panel(window, values):
    from su2flow_ui.commands.errors import CommandError
    provider = _part('chart_properties')
    if 'panel' not in values:
        return
    try:
        panel = provider._panel(values['panel'])
    except CommandError as exc:
        raise ValueError(str(exc)) from exc
    if not owned(window, panel):
        raise ValueError('That chart panel belongs to another window.')


def _plots(window, values):
    """The Plots editor of this window, while no plot action is running."""
    _widget('plot_editor', 'editor')(window, values)
    editor = _part('plot_editor').editor
    if getattr(window, '_su2_plot_running', False) or getattr(editor, '_su2_plot_request', None):
        raise ValueError('Wait for the active plot action to finish.')


def _notice(window, values):
    _part('error_notice')


GUARDS = {
    'store': _store, 'page': _page, 'view': _view, 'editor': _editor, 'shell': _shell, 'window': _window,
    'chart': _chart, 'panel': _panel, 'notice': _notice,
    'section': _provided('results_section', 'controller'), 'scenes': _provided('results_scenes', 'page'),
    'quantities': _widget('quantities', '_page'), 'images': _widget('images', '_page'),
    'animations': _widget('animations', '_page'), 'cells': _widget('cell_selection', '_editor'),
    'surface': _widget('surface_editor', '_ed'), 'plots': _plots,
}


# ------------------------------------------------------------------ SU2 input checks
FIELD_TAGS = {'fieldCategory', 'fieldCodeName', 'fieldComponent', 'fieldDisplayName', 'time',
              'vectorFieldCategory', 'vectorFieldCodeName'}
APPEARANCE = ('colormap.', 'contour.', 'light.', 'lights.', 'camera.', 'scene.stamp.')
APPEARANCE_KEYS = {'edge.color', 'lod.disabled', 'scene.background', 'scene.stamp'}
FLOW_TAGS = {'vectorsOn', 'streamlinesOn', 'maxNumberOfSamplePoints', 'streamlinesIntegrateForward',
             'streamlinesIntegrateBackward', 'itemType'}
ITEM_LOOK = {'visibility', 'opacity', 'solidColor', 'color', 'edges', 'faces', 'frontFaceCulling'}


def _object(value, name):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f'{name} must be an object.')
    return value


def _item_look(patch, name):
    for key in _object(patch, name):
        if key in FLOW_TAGS or key == 'properties':
            raise ValueError(f'{name}.{key}: use results.graphics.flow.set, which checks it for fields.')
        if key not in ITEM_LOOK:
            raise ValueError(f'{name}.{key} is not an appearance setting.')


def graphic_look(window, values):
    for key in _object(values.get('patch'), 'patch'):
        if key in FIELD_TAGS:
            raise ValueError(f'patch.{key}: choose fields and times with results.graphics.contour.set, '
                             'results.graphics.flow.set or results.select_time.')
    for key in _object(values.get('render_options'), 'render_options'):
        if key not in APPEARANCE_KEYS and not str(key).startswith(APPEARANCE):
            raise ValueError(f'render_options.{key} is not an appearance setting supported for results.')
    for key, patch in _object(values.get('items'), 'items').items():
        _item_look(patch, f'items.{key}')


def item_look(window, values):
    _item_look(values.get('patch'), 'patch')


SPEC_KEYS = {'name', 'levels', 'node_values', 'range', 'colors'}


def graphic_spec(window, values):
    patch = _object(values.get('patch', values.get('spec')), 'patch')
    unknown = sorted(set(patch) - SPEC_KEYS)
    if unknown:
        raise ValueError(f'{unknown[0]} is not accepted here. Set fields, times, vectors and streamlines '
                         'with results.graphics.contour.set or results.graphics.flow.set.')


def spec_item(window, values):
    allowed = {'visibility', 'opacity', 'solid_color', 'color', 'edges', 'faces'}
    unknown = sorted(set(_object(values.get('patch', values.get('item_spec')), 'patch')) - allowed)
    if unknown:
        raise ValueError(f'{unknown[0]} is not accepted here. Use results.graphics.flow.set for vectors '
                         'and streamlines.')


def graphic_preset(window, values):
    if values['preset'] == 'custom':
        raise ValueError('Unknown preset. Use one of the contour, vector, streamline or mesh presets.')
    if values['preset'] != 'mesh' and _page(window, values)._userSurfaceCount() == 0:
        raise ValueError('Create a surface first. A graphic is drawn on one or more surfaces.')


IMAGE_FILE_KEYS = {'folder', 'pattern', 'exists', 'after'}


def image_values(window, values):
    blocked = sorted(IMAGE_FILE_KEYS & set(_object(values.get('values'), 'values')))
    if blocked:
        raise ValueError(f'{blocked[0]} chooses files outside this API. Set it in the Images page.')


def chart_value(window, values):
    if type(values['value']) not in (str, int, float, bool):
        raise ValueError('value must be text, a number, true or false.')


def layout_action(window, values):
    if 'custom' in values['action'].lower():
        raise ValueError('Use layout.customise.apply to set these choices by value.')


def plot_edits_kept(window, values):
    """Store the edits of the plot on screen before another one replaces it."""
    host = _part('plot_editor')
    refusal = host._refusal() if host.editor._uuid is not None else None
    if refusal:
        raise ValueError(refusal[1])
    if host._flush() is False:
        raise ValueError('The active plot was not saved. Correct it first.')


def plot_line(window, values):
    editor = _part('plot_editor').editor
    if editor.kind() != 'line':
        raise ValueError('Select a plot along a line first.')
    if not all(editor.su2_coordinates[key].check() for key in ('p1', 'p2')):
        raise ValueError('Correct both line endpoints before saving the surface.')


def plot_format(window, values):
    if values.get('fmt', 'csv') not in ('csv', 'txt'):
        raise ValueError('fmt must be csv or txt.')


def view_quality(window, values):
    if 'gpu' in _object(values.get('values'), 'values'):
        raise ValueError('Choose the graphics processor in Settings. This operation sets anti_aliasing and '
                         'better_transparency.')


# ------------------------------------------------------------------ the routes
R = Route
_P, _V = R('page'), R('view')
_LOOK = R('page', check=graphic_look)
_QTY, _IMG, _ANI = R('quantities'), R('images'), R('animations')
_ETAG = {'policy': 'Clear all references before removal.', 'if_match': 'Supply the current etag.'}


def _refuse_policy(window, values):
    if values.get('policy', 'refuse') != 'refuse':
        raise ValueError('Removal refuses references. Clear them first.')


ROUTES = {
    # graphics: stored records and appearance
    'results.graphics.list': R('store'),
    'results.graphics.get': R('store'),
    'results.graphics.set': R('page', check=graphic_spec),
    'results.graphics.rename': _P,
    'results.graphics.duplicate': _P,
    'results.graphics.remove': R('page', check=_refuse_policy, etag=True, notes=_ETAG),
    'results.graphics.add_display_item': R('page', check=spec_item),
    'results.graphics.set_display_item': R('page', check=spec_item),
    'results.graphics.remove_display_item': R('page', etag=True),
    'results.graphic_edit.get': R('store'),
    'results.graphic_edit.save': _LOOK,
    'results.graphic_edit.apply': _LOOK,
    'results.graphic_edit.item_apply': R('page', check=item_look),
    'results.graphic_edit.item_remove': R('page', confirm=True),
    'results.graphic_edit.copy_settings': R('page', confirm=True),
    'results.graphic_edit.colour_scale_share': _P,
    'results.graphic_edit.colour_scale_separate': _P,
    'results.graphic_edit.colormap_check': R('store'),
    'results.graphic_edit.colormap_default_get': R('store'),
    'results.graphic_edit.colormap_default_set': R('store'),
    'results.graphic_edit.colormap_default_clear': R('store', confirm=True),
    'results.graphic_edit.colormap_export': R('store', suffixes=('.json',)),
    # the 3D view, its time bar and open editors
    **{f'results.graphic_view.{n}': _V for n in (
        'state', 'items_select', 'zoom_box', 'find_by_id', 'cells_select', 'selection_visible_only_set',
        'selection_read', 'selection_clear', 'tool_cancel', 'shortcut_press', 'playback_set', 'time_step',
        'time_toolbar_show', 'camera_animation', 'display_list_set')},
    **{f'results.graphic_view.{n}': R('editor') for n in ('pages', 'page_select', 'histogram')},
    'results.graphic_view.streamlines_export': R('view', suffixes=('.vtp', '.csv')),
    'results.graphic_view.selection_extract': R('view', suffixes=('.vtu',)),
    # sections, scenes and surfaces
    'results.sections.plane_save': _P,
    **{f'results.sections.{n}': R('section') for n in (
        'state', 'place', 'options_set', 'copy', 'section_set', 'quick_graphic', 'sweep')},
    'results.scenes.macro_play': R('scenes'),
    'results.scenes.macro_record': R('scenes'),
    'results.scenes.macro_delete': R('scenes', confirm=True),
    'results.surfaces.prefs_get': R('store', omit=('store',)),
    'results.surfaces.prefs_update': R('store', omit=('store',)),
    'results.surfaces.prefs_forget': R('store', omit=('store',), confirm=True),
    'results.surfaces.editor.state': R('surface'),
    'results.surfaces.editor.eye.set': R('surface'),
    # media and report text
    **{f'results.media.{n}': R('store') for n in (
        'list', 'get', 'formats', 'recipes', 'recipe', 'rename')},
    'results.media.remove': R('store', check=_refuse_policy, etag=True, notes=_ETAG),
    'results.reports.rows_text': R('store'),
    'results.reports.rows_render': R('store'),
    'results.reports.rows_export': R('store', suffixes=('.csv', '.md', '.txt')),
    'results.context.selection': _P,
    # Results workspace objects
    'workspace.objects.list': _P,
    'workspace.display_state.save': _P,
    'workspace.display_state.update': _P,
    'workspace.display_state.delete': R('page', confirm=True),
    'workspace.display_state.rename': _P,
    'results.scenes.view_rename': _P,
    'results.scenes.view_delete': R('page', confirm=True),
    'workspace.scene.rename': _P,
    'workspace.object.edit': _P,
    'workspace.surface.new': _P,
    'workspace.tool.open': _P,
    'workspace.toast.action': _P,
    'workspace.view_setting.apply': _P,
    'workspace.application_docks.toggle': _P,
    'workspace.media.show_in_folder': _P,
    'workspace.graphic.new': R('page', check=graphic_preset),
    **{f'workspace.graphic.{n}': _P for n in (
        'quick_mid_plane', 'add_to_window', 'settings.open', 'properties', 'contour.set', 'vector.set',
        'pathline.set')},
    **{f'workspace.graphic_editor.{n}': _P for n in (
        'state', 'search.set', 'section.set', 'advanced.set', 'undo')},
    'workspace.graphic_editor.reset': R('page', confirm=True),
    **{f'workspace.chart_properties.{n}': R('panel') for n in ('list', 'state')},
    'workspace.chart_properties.set': R('panel', check=chart_value),
    # workspace pages
    **{f'workspace.quantities.{n}': _QTY for n in (
        'state', 'select', 'tab.set', 'set', 'unit.set', 'include.set', 'compute', 'copy', 'rename',
        'show_in_scene')},
    'workspace.quantities.new': R('quantities'),
    **{f'workspace.images.{n}': _IMG for n in (
        'state', 'filter.set', 'select.click', 'select.group', 'select.by', 'select.set', 'preview.show',
        'preview.step', 'copy', 'item.edit', 'item.duplicate', 'preset.apply', 'preset.save', 'region.draw',
        'region.set', 'settings.save', 'recipe.open', 'recipe.close', 'show_in_folder')},
    'workspace.images.settings.set': R('images', check=image_values),
    'workspace.images.recipe.show': R('images', check=image_values),
    **{f'workspace.animations.{n}': _ANI for n in ('edit_camera_path', 'play', 'show_in_folder')},
    'workspace.cell_selection.editor.state': R('cells'),
    'workspace.cell_selection.editor.cancel': R('cells'),
    'workspace.cell_selection.show_in_graphic': R('cells'),
    # the Plots editor: its cards and the plotted data
    'workspace.plot_editor.select': R('plots', check=plot_edits_kept),
    'workspace.plot_editor.new': R('plots', omit=('kind',), check=plot_edits_kept),
    'workspace.plot_editor.duplicate_current': R('plots', omit=('kind',), check=plot_edits_kept),
    'workspace.plot_editor.duplicate': R('plots', check=plot_edits_kept),
    'workspace.plot_editor.save': R('plots'),
    'workspace.plot_editor.delete': R('plots'),
    'workspace.plot_editor.line.save_surface': R('plots', check=plot_line),
    'workspace.plot_editor.export_csv': R('plots', suffixes=('.csv',)),
    'workspace.plot_editor.export_data': R('plots', check=plot_format, suffixes=('.csv', '.txt')),
    # view quality and the software list of Help
    'app_settings.viewport_quality.get': R('window'),
    'app_settings.viewport_quality.set': R('window', check=view_quality),
    'help.licenses': R('window'),
    # the window, its layout and shared widgets
    **{f'window.{n}': R('window') for n in (
        'page.list', 'page.current', 'page.open', 'outline.filter', 'theme.get', 'theme.set',
        'project.status', 'project.save', 'resource_usage', 'show_steps')},
    # Projects outside the open folder. Each needs confirm, and the caller names the folder.
    'window.project.open': R('window', check=project_switch, notes=dict(
        path='Absolute path of the project folder to open.',
        restore='Restore the autosaved or backup copy when one exists. With false the saved '
                'version opens, and a damaged project is not opened.',
        confirm=SWITCH_CONFIRM)),
    'window.project.new': R('window', omit=('choices',), check=project_switch, notes=dict(
        path='Absolute path of the new project folder. It must not exist and its parent must.',
        confirm=SWITCH_CONFIRM)),
    'window.project.close': R('window', check=project_switch, notes=dict(confirm=SWITCH_CONFIRM)),
    'window.project.save_as': R('window', check=project_switch, confirm=True, notes=dict(
        location='Absolute path of an existing folder that receives the project folder.',
        confirm='Set true to write the project to this folder. The window then works in the new folder.')),
    **{f'layout.{n}': R('shell') for n in (
        'state', 'outline.toggle', 'outline.width.set', 'sheet.button', 'sheet.width.set',
        'sheet.float_size.set', 'customise.apply', 'notifications.clear')},
    **{f'shell.{n}': R('shell') for n in ('page.select', 'dock.focus', 'output.reveal', 'panel.set')},
    'shell.layout.action.trigger': R('shell', check=layout_action),
    **{f'widgets.chart.{n}': R('chart') for n in (
        'list', 'state', 'axis.set', 'legend.set', 'log.set', 'properties.show', 'series.set', 'zoom')},
    'widgets.chart.export': R('chart', suffixes=('.csv',)),
    **{f'widgets.error_notice.{n}': R('notice') for n in ('state', 'copy_report', 'open_log_folder')},
}

from .results_ops_checks import routes as _results_routes  # noqa: E402
ROUTES.update(_results_routes(R, image_values))

# Saving goes through the normal pending-edit check and document sync.
SYNCED = frozenset({'window.project.save', 'window.project.save_as'})


# ------------------------------------------------------------------ calls
def file_name(value, suffixes):
    """A new file name for the project media folder. Folders are not accepted."""
    if not isinstance(value, str) or not FILE_NAME.fullmatch(value) or RESERVED.fullmatch(value):
        raise ValueError('Supply a plain file name without a folder.')
    if Path(value).suffix.lower() not in suffixes:
        raise ValueError(f'Use one of these file types: {", ".join(suffixes)}.')
    return value


async def _call(op_id, values):
    from su2flow_ui.commands import session
    from su2flow_ui.commands.errors import CommandError
    from su2flow_ui.services.results_api.errors import ResultsApiError
    try:
        return await session().call_async(op_id, values)
    except (CommandError, ResultsApiError) as exc:
        raise ValueError(str(exc)) from exc


async def _publish_behind(source, folder, name):
    """A large file is copied without holding the window. A cancelled command leaves no file."""
    from .desktop_scene_export import _publish
    copy = asyncio.ensure_future(asyncio.to_thread(_publish, source, folder, name))
    try:
        return await asyncio.shield(copy)
    except asyncio.CancelledError:
        await asyncio.wait([copy])
        if not copy.cancelled() and copy.exception() is None:
            copy.result().unlink(missing_ok=True)
        raise


async def _export(window, op_id, values, suffixes):
    from .desktop_images import media_folder
    name = file_name(values['path'], suffixes)
    folder, document = media_folder(window), window.su2_document
    if (folder / name).exists():
        raise ValueError('That file exists. Choose another name.')
    with TemporaryDirectory(prefix='su2-export-') as temp:
        source = Path(temp).resolve() / name
        result = await _call(op_id, {**values, 'path': str(source)})
        if window.su2_document is not document or media_folder(window) != folder:
            raise ValueError('The project changed during the export.')
        if not source.is_file():
            raise ValueError('The export wrote no file.')
        folder.mkdir(parents=True, exist_ok=True)
        try:
            target = await _publish_behind(source, folder, name)
        except FileExistsError as exc:
            raise ValueError('That file exists. Choose another name.') from exc
    # A status line may name the temporary file.
    extra = {k: v for k, v in result.items() if k != 'path' and source.parent.name not in str(v)} \
        if isinstance(result, dict) else {}
    return {**extra, 'file': name, 'size': target.stat().st_size, 'path': str(target)}


def _filter(window, op_id, result):
    """Lists of widgets show this window only."""
    if op_id == 'widgets.chart.list':
        provider = _part('chart_widgets')
        return [row for row in result if owned(window, provider._get(row['chart']))]
    if op_id == 'workspace.chart_properties.list':
        provider = _part('chart_properties')
        return [row for row in result if owned(window, provider._panel(row['panel']))]
    return result


SCALAR = {'oneOf': [{'type': 'string'}, {'type': 'number'}, {'type': 'boolean'}]}
TEXT = {
    'results.media.recipe': {'name': 'Media file name.'},
    'workspace.quantities.select': {'name': 'Definition name from the state.'},
    'workspace.quantities.rename': {'name': 'New definition name.'},
    'workspace.quantities.include.set': {'on': 'Include the selected definition in the case report.'},
    'widgets.chart.axis.set': {'axis': 'Chart axis.'},
    'widgets.chart.legend.set': {'position': 'Legend corner.', 'orientation': 'Legend direction.'},
    'widgets.chart.series.set': {'style': 'Line style.', 'marker': 'Point marker.'},
}
# What a check accepts, stated in the contract of the argument it reads.
ACCEPTS = {
    graphic_look: {
        'patch': 'Stored appearance values by name. Fields and time have their own operations.',
        'render_options': 'Appearance options only: colormap, contour, light, lights, camera, scene.stamp, '
                          'scene.background, edge.color and lod.disabled.',
        'items': 'Appearance changes keyed by surface UUID: ' + ', '.join(sorted(ITEM_LOOK)) + '.'},
    item_look: {'patch': 'Appearance changes: ' + ', '.join(sorted(ITEM_LOOK)) + '.'},
    graphic_spec: {'patch': 'Changes to ' + ', '.join(sorted(SPEC_KEYS)) + '.'},
    spec_item: {n: 'Changes to visibility, opacity, solid_color, color, edges or faces.'
                for n in ('patch', 'item_spec')},
    view_quality: {'values': 'Changes to anti_aliasing (a choice from app_settings.viewport_quality.get) and '
                             'better_transparency (true or false).'},
    image_values: {'values': 'Export form or recipe values by name. The folder, file pattern, existing-file rule and '
                             'follow-up actions are set in the Images page.'},
}


def contract(op, route):
    """Argument descriptions for a route, from the original declaration."""
    out = {}
    for p in op.params:
        if p.name in route.omit:
            continue
        spec = {k: v for k, v in p.describe().items()
                if k in ('type', 'nullable', 'schema', 'choices', 'description') and v not in ('', [], None)}
        inner = spec.get('schema')
        if not spec.get('description') and isinstance(inner, dict) and inner.get('description'):
            spec['description'] = inner['description']
        if spec['type'] == 'any' and not inner:
            spec['schema'] = SCALAR
        out[p.name] = spec
    for name, text in {**TEXT.get(op.id, {}), **ACCEPTS.get(route.check, {})}.items():
        if name in out:
            out[name]['description'] = text
            if route.check in ACCEPTS:
                out[name].pop('schema', None)     # the original schema also lists refused keys
    if route.suffixes:
        out['path'] = dict(type='string', nullable=False, description=(
            'New file name in the project media folder, without a folder. Existing files are kept. Types: '
            + ', '.join(route.suffixes)))
    if route.etag:
        out['if_match'].update(nullable=False, required_for_action=True)
    if route.check is image_values and op.id != 'workspace.images.settings.set':
        out['values']['nullable'] = True      # left out: the values the page holds
    if route.check is _refuse_policy:
        out['policy']['choices'] = ['refuse']
    if route.check is plot_format:
        out['fmt'].update(choices=['csv', 'txt'], description='csv, or txt for tab-separated text.')
    if route.check is graphic_preset:
        out['preset']['choices'] = [c for c in out['preset']['choices'] if c != 'custom']
    for name, text in route.notes.items():
        if name in out:
            out[name]['description'] = text
    if op.destructive or route.confirm:
        out['confirm'] = dict(type='boolean', nullable=False, required_for_action=True,
                              description=route.notes.get('confirm', 'Set true to proceed.'))
    return out


def _parameter(p):
    # inspect refuses Python keywords, but workspace.quantities.set has an argument named with.
    out = Parameter(p.name + '_' if iskeyword(p.name) else p.name, Parameter.KEYWORD_ONLY,
                    default=Parameter.empty if p.required else p.default)
    out._name = p.name
    return out


def _route(window, op, route):
    confirm = op.destructive or route.confirm

    async def invoke(**values):
        if confirm and values.pop('confirm', False) is not True:
            raise ValueError('Set confirm to true to proceed.')
        if route.etag and not values.get('if_match'):
            raise ValueError('Supply the current etag as if_match.')
        GUARDS[route.guard](window, values)
        if route.check is not None:
            route.check(window, values)
        if op.destructive:
            values['confirm'] = True
        if route.suffixes:
            return await _export(window, op.id, values, route.suffixes)
        return _filter(window, op.id, await _call(op.id, values))

    params = [_parameter(p) for p in op.params if p.name not in route.omit]
    if confirm:
        params.append(Parameter('confirm', Parameter.KEYWORD_ONLY, default=False))
    invoke.__name__ = op.id.replace('.', '_')
    invoke.__signature__ = Signature(params)
    invoke._su2_contract = contract(op, route)
    invoke._su2_result = result_contract(op) if not route.suffixes else dict(
        type='object', required=['file', 'size'],
        properties=dict(file=dict(type='string'), size=dict(type='integer', minimum=1)),
        description='The new file in the project media folder and its size in bytes.')
    return invoke


def commands(window):
    from su2flow_ui.commands import default_registry
    operations = default_registry().operations
    return {op_id: _route(window, operations[op_id], route)
            for op_id, route in ROUTES.items() if op_id in operations}
