"""Results commands that need an SU2 form: file inputs, plot tables, media and reports."""
from inspect import Parameter, signature
import json
import math
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import desktop_classic_api as classic

MAX_FILE = 64 * 1024 * 1024
MAX_ROWS = 1_000_000
MAX_SAMPLES = 100_000
# Commands that touch no configuration, so desktop_api runs them without a document sync.
NAMES = frozenset('''results.graphics.inspect_effect results.media.decode results.media.save_recipe
results.plots.transform results.plots.import_curve workspace.plot_editor.curve.import
results.graphic_edit.colormap_import results.scenes.macros_save results.context.bind results.context.rebind
reports.case.export_views results.graphics.custom.get results.graphics.custom.create
results.graphics.custom.set results.pressure_level.get results.pressure_level.set'''.split())
STEPS = ('scene', 'screenshot', 'montageAdd', 'montageClear', 'montageSave', 'export3d')


# ------------------------------------------------------------------ inputs
def project_file(window, value, suffixes):
    """An existing file inside the project folder, named by a relative path."""
    if not isinstance(value, str) or not value.strip() or '\0' in value or ':' in value:
        raise ValueError('Supply a file path relative to the project folder.')
    parts = PureWindowsPath(value)
    if parts.is_absolute() or parts.root or '..' in parts.parts:
        raise ValueError('Supply a file path relative to the project folder, without "..".')
    if parts.suffix.lower() not in suffixes:
        raise ValueError(f'Use one of these file types: {", ".join(suffixes)}.')
    root = Path(window._project.path).resolve(strict=True)
    path = root.joinpath(*parts.parts).resolve()
    if not path.is_relative_to(root):
        raise ValueError('That file is outside the project folder.')
    if not path.is_file():
        raise ValueError(f'No file {value} in the project folder.')
    if path.stat().st_size > MAX_FILE:
        raise ValueError('That file is larger than 64 MB.')
    return path


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def colour_points(path):
    """Check a ParaView colour map before it is stored on a graphic."""
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        preset = data[0] if isinstance(data, list) else data
        points = preset['RGBPoints']
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise ValueError('That file is no ParaView colour map with RGBPoints.') from exc
    if not isinstance(points, list) or len(points) < 8 or len(points) % 4 or not all(map(_number, points)):
        raise ValueError('RGBPoints needs two or more rows of value, red, green and blue as finite numbers.')
    if any(b <= a for a, b in zip(points[::4], points[4::4])):
        raise ValueError('The values in RGBPoints must increase.')
    if any(not 0 <= c <= 1 for i, c in enumerate(points) if i % 4):
        raise ValueError('The colours in RGBPoints must be between 0 and 1.')
    return points


def plot_table(data):
    """PlotData from {index, columns, x_label}. The values stay as given; null is a gap."""
    import pandas as pd
    from su2flow_ui.services.results_api.plots import PlotData
    if not isinstance(data, dict) or set(data) - {'index', 'columns', 'x_label'}:
        raise ValueError('data takes index, columns and x_label.')
    index, columns, label = data.get('index'), data.get('columns'), data.get('x_label', 'x')
    if not isinstance(index, list) or not 1 <= len(index) <= MAX_ROWS or not all(map(_number, index)):
        raise ValueError('data.index needs 1 to 1000000 finite numbers.')
    if any(b <= a for a, b in zip(index, index[1:])):
        raise ValueError('data.index must increase.')
    if not isinstance(columns, dict) or not 1 <= len(columns) <= 64 or not isinstance(label, str):
        raise ValueError('data.columns needs 1 to 64 named lists, and x_label is text.')
    for name, values in columns.items():
        if not name or not isinstance(values, list) or len(values) != len(index) or not all(
                v is None or _number(v) for v in values):
            raise ValueError(f'data.columns.{name} needs one number or null for each index value.')
    frame = pd.DataFrame({k: pd.Series(v, dtype=float) for k, v in columns.items()})
    frame.index = pd.Index([float(v) for v in index], name=label or 'x')
    return PlotData(kind='table', frame=frame, x=label or 'x', x_label=label or 'x', x_dimensions=None,
                    series=(), times=(), source='file')


STEP_KEYS = dict(window='lo hi', moving_average='seconds', fft='column window output lo hi ref', scale='mode ref',
                 resample='n', cumulative='', histogram='column bins')


def plot_steps(ops):
    if not isinstance(ops, list) or not 1 <= len(ops) <= 20 or not all(isinstance(op, dict) for op in ops):
        raise ValueError('ops needs 1 to 20 transform objects.')
    for i, op in enumerate(ops):
        known = STEP_KEYS.get(op.get('op'))
        extra = sorted(set(op)-{'op', *known.split()}) if known is not None else ()
        if extra:
            raise ValueError(f"ops[{i}] {op['op']} has no {extra[0]}. It takes {', '.join(known.split()) or 'no values'}.")
        for key, least in (('n', 2), ('bins', 1)):
            if op.get(key) is not None and not (type(op[key]) is int and least <= op[key] <= MAX_SAMPLES):
                raise ValueError(f'ops[{i}].{key} must be a whole number from {least} to {MAX_SAMPLES}.')
    return ops


def macro_steps(macros):
    if not isinstance(macros, list) or len(macros) > 200:
        raise ValueError('macros needs a list of at most 200 macros.')
    names = []
    for i, macro in enumerate(macros):
        if not isinstance(macro, dict) or set(macro) != {'name', 'steps'}:
            raise ValueError(f'macros[{i}] needs name and steps.')
        name, steps = macro['name'], macro['steps']
        if not isinstance(name, str) or not name.strip() or len(name) > 120:
            raise ValueError(f'macros[{i}].name needs 1 to 120 characters.')
        if not isinstance(steps, list) or not 1 <= len(steps) <= 500:
            raise ValueError(f'macros[{i}].steps needs 1 to 500 steps.')
        for j, step in enumerate(steps):
            if not isinstance(step, dict) or step.get('op') not in STEPS:
                raise ValueError(f'macros[{i}].steps[{j}].op must be one of {", ".join(STEPS)}.')
            if step['op'] == 'scene' and not isinstance(step.get('uuid'), str):
                raise ValueError(f'macros[{i}].steps[{j}] needs the uuid of a scene.')
        names.append(name)
    if len(set(names)) != len(names):
        raise ValueError('Each macro needs its own name.')
    return macros


def _confirmed(value):
    if value is not True:
        raise ValueError('Set confirm to true to proceed.')


# ------------------------------------------------------------------ the report
async def drawn_images(page, items, saved, folder):
    """(ImageRef list in the order of ``items``, ['name: reason']). Nothing is left on the canvas."""
    from su2flow_ui.services import case_report_data as D
    from su2flow_ui.view.results.reports import case_report_views as views
    from su2flow_ui.view.results.workspace import images_page as images
    refs, missing = {}, []
    pictures = []
    for n, item in enumerate(items):
        plot = images._savedPlotId(item)
        if item.id in saved:
            refs[item.id] = saved[item.id]
        elif plot is not None:
            try:
                path = await images._exportSavedPlot(plot, folder / f'plot_{n}.png', 'png')
                if not path.is_file() or not path.stat().st_size:
                    raise ValueError('no picture was written')
                refs[item.id] = D.ImageRef(item.name, str(path))
            except Exception as exc:  # named in the result; the others still go in
                missing.append(f'{item.name}: {views.plain(exc)}')
        elif item.kind in (images.KIND_GFX, images.KIND_SCENE, images.KIND_CHART):
            pictures.append(item)
        else:
            missing.append(f'{item.name}: not a PNG or JPEG image')
    if pictures:
        done, errors = await views.drawViews(page._provider, pictures, folder)
        refs.update({row['item']: D.ImageRef(row['caption'], row['path']) for row in done})
        missing += errors
    return [refs[item.id] for item in items if item.id in refs], missing


async def export_report(window, images, format, paper, **text):
    from su2flow_ui.services import case_report_data as D
    from su2flow_ui.view.results.reports.case_report import FORMATS, PAPERS, writeReport
    from . import desktop_case_report as reports, desktop_images as gallery
    if format not in FORMATS or paper not in PAPERS:
        raise ValueError('Choose PDF, DOCX or Markdown and A4 or Letter paper.')
    if text['sections'] is not None and 'media' not in text['sections']:
        raise ValueError('Include the media section, or use reports.case.export.')
    page = gallery.page_for(window)
    if page._exporting or page.recipeBusy:
        raise ValueError('Wait for the current export or recipe.')
    page.refresh()
    items = {item.id: item for item in page._provider.items()}
    ids = [i for i in page.model.selectedIds() if i in items] if images is None else images
    if (not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i in items for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError('Select distinct item ids of the Images page.')
    document, case_dir = window.su2_document, D.defaultCaseDir()
    solution = getattr(window, 'su2_solution', None)
    reports.build(window, case_dir, images=[], **text)      # refusals come before anything is drawn
    folder = Path(window._project.path).resolve(strict=True) / 'SU2Reports'
    if folder.resolve() != folder:
        raise ValueError('Reports must remain inside the current project.')
    with TemporaryDirectory(prefix='su2-report-') as temp:
        page._setBusy(True)
        try:
            refs, missing = await drawn_images(page, [items[i] for i in ids],
                                               reports._image_entries(case_dir), Path(temp).resolve())
        finally:
            page._setBusy(False)
        if window.su2_document is not document or D.defaultCaseDir() != case_dir:
            raise ValueError('The project changed while the views were drawn.')
        if getattr(window, 'su2_solution', None) is not solution:   # old pictures beside new numbers
            raise ValueError('The result or its time changed while the views were drawn. Export the report again.')
        if not refs:
            raise ValueError('No image could be drawn. ' + '; '.join(missing))
        doc = reports.build(window, case_dir, images=refs, **text)
        folder.mkdir(exist_ok=True)
        path = folder / f'SU2Flow_{uuid4().hex}.{format}'
        writeReport(doc, format, path, paper)
    if not path.is_file() or not path.stat().st_size:
        raise ValueError('No report was written.')
    return dict(name=path.name, path=str(path), bytes=path.stat().st_size, sections=len(doc.sections),
                images=len(doc.images()), not_drawn=missing)


# ------------------------------------------------------------------ contracts
def _s(kind, text, **more):
    return dict(type=kind, nullable=False, description=text, **more)


_CONFIRM = _s('boolean', 'Set true to proceed.', required_for_action=True)
_CURVE = ('.csv', '.txt', '.dat', '.stl')
_PATH = 'File inside the project folder, as a relative path. Types: '
_TABLE = dict(type='object', description='Plot data: index, columns by name, series, x label and source.')


def _described(fn, result, **contract):
    names = [p.name for p in signature(fn).parameters.values() if p.kind is not Parameter.VAR_KEYWORD]
    if names != list(contract):
        raise ValueError(f'{fn.__name__}: the contract does not match the signature.')
    fn._su2_contract, fn._su2_result = contract, result
    return fn


def commands(window):
    async def inspect_effect(graphic_id):
        classic._view(window, dict(graphic=graphic_id))
        return await classic._call('results.graphics.inspect_effect',
                                   dict(rctx={'viewport': 'current'}, graphic_id=graphic_id))

    async def decode(ref):
        classic._store(window, {})
        if not isinstance(ref, str):
            raise ValueError('ref is the name of a media file.')
        return await classic._call('results.media.decode', dict(ref=ref))

    async def save_recipe(recipe, confirm=False):
        _confirmed(confirm)
        classic._store(window, {})
        if not isinstance(recipe, dict):
            raise ValueError('recipe must be an object.')
        from .desktop_series import times
        if recipe.get('t') == 0 and not times(window)['seconds']:
            recipe = {k: v for k, v in recipe.items() if k != 't'}     # the store then keeps 0
        return await classic._call('results.media.save_recipe', dict(recipe=recipe))

    async def transform(data, ops):
        classic._store(window, {})
        table, steps = plot_table(data), plot_steps(ops)
        return await classic._call('results.plots.transform', dict(data=table, ops=steps))

    async def import_curve(path, mode='points'):
        classic._store(window, {})
        if mode not in ('points', 'xy'):
            raise ValueError('mode must be points or xy.')
        file = project_file(window, path, _CURVE if mode == 'points' else _CURVE[:-1])
        return await classic._call('results.plots.import_curve', dict(path=str(file), mode=mode))

    async def editor_curve(path):
        classic._plots(window, {})
        if classic._part('plot_editor').editor.kind() != 'curve':
            raise ValueError('Select a plot along a curve first.')
        return await classic._call('workspace.plot_editor.curve.import',
                                   dict(path=str(project_file(window, path, _CURVE))))

    async def colormap_import(graphic, path):
        classic._view(window, dict(graphic=graphic))
        file = project_file(window, path, ('.json',))
        colour_points(file)
        return await classic._call('results.graphic_edit.colormap_import', dict(graphic=graphic, path=str(file)))

    async def macros_save(macros, confirm=False):
        _confirmed(confirm)
        classic.GUARDS['scenes'](window, {})
        macro_steps(macros)
        from su2flow_ui.view.results.workspace import scene_macros
        from .desktop_images import media_folder
        page = classic._part('results_scenes').page()
        if page._macroRecorder.isRecording() or page._macroPlaying:
            raise ValueError('Wait until the macro has finished recording or playing.')
        path = scene_macros.storePath(page)
        if path is None or path.resolve() != media_folder(window).resolve() / scene_macros.STORE_NAME:
            raise ValueError('The macros of this page are not kept in the project media folder.')
        result = await classic._call('results.scenes.macros_save', dict(path=str(path), macros=macros))
        scene_macros.reload(page)
        return dict(file=path.name, macros=result['macros'])

    def no_context():
        raise ValueError('This returns a live Python object, which the API cannot carry. Every call already works on '
                         'the open project. Read results.context.selection for its state.')

    def bind():
        no_context()

    def rebind():
        no_context()

    async def export_views(title='Case report', author='', organisation='', notes='', sections=None, images=None,
                           format='pdf', paper='A4'):
        return await export_report(window, images, format, paper, title=title, author=author,
                                   organisation=organisation, notes=notes, sections=sections)

    refused = dict(type='null', description='Always refused. The reason names the command to use.')
    from .custom_graphics import commands as custom
    from .pressure_level import commands as pressure_level
    return {
        **custom(window),
        **pressure_level(window),
        'results.graphics.inspect_effect': _described(
            inspect_effect, dict(type='object', description='Rendered state of each item of the shown graphic.'),
            graphic_id=_s('string', 'UUID of the graphic on screen.')),
        'results.media.decode': _described(
            decode, dict(type='object', description='Format, size, frames, codec and hash of the file.'),
            ref=_s('string', 'Media file name from results.media.list.')),
        'results.media.save_recipe': _described(
            save_recipe, dict(type='object', description='The stored recipe.'),
            recipe=_s('object', 'Image recipe: file, graphicUid, field, plane, off, t, cmap, view and size. It '
                                'replaces the stored recipe of that file. Use t 0 for an untimed solution.'),
            confirm=_CONFIRM),
        'results.plots.transform': _described(
            transform, _TABLE,
            data=_s('object', 'index (increasing numbers), columns (lists by name, null for a gap) and x_label.'),
            ops=_s('array', 'Transforms in order. op is window, moving_average, fft, scale, resample, cumulative or '
                            'histogram. Values: '+'; '.join(f'{k} {v}' for k, v in STEP_KEYS.items() if v)+'.')),
        'results.plots.import_curve': _described(
            import_curve, _TABLE,
            path=_s('string', _PATH + ', '.join(_CURVE)),
            mode=_s('string', 'points for curve points, xy for x and y data.', choices=['points', 'xy'])),
        'workspace.plot_editor.curve.import': _described(
            editor_curve, dict(type='object', description='Number of points in the curve.'),
            path=_s('string', _PATH + ', '.join(_CURVE))),
        'results.graphic_edit.colormap_import': _described(
            colormap_import, dict(type='object', description='Graphic id, colour map name and number of values.'),
            graphic=_s('string', 'UUID of a graphic of this project.'),
            path=_s('string', 'ParaView colour map inside the project folder, as a relative path (.json).')),
        'results.scenes.macros_save': _described(
            macros_save, dict(type='object', description='File name and names of the stored macros.'),
            macros=_s('array', 'The whole macro list: name and steps for each. It replaces the stored list.'),
            confirm=_CONFIRM),
        'results.context.bind': _described(bind, refused),
        'results.context.rebind': _described(rebind, dict(refused)),
        'reports.case.export_views': _described(
            export_views, dict(type='object', description='File name, size, section and image counts, and the items '
                                                          'that could not be drawn with the reason.'),
            title=_s('string', 'Report title.'), author=_s('string', 'Author.'),
            organisation=_s('string', 'Organisation.'), notes=_s('string', 'Notes below the title.'),
            sections={**_s('array', 'Section keys from reports.case.schema. Null for all.'), 'nullable': True},
            images={**_s('array', 'Item ids of the Images page: files, graphics, scenes and plots, in report order. '
                                  'Null for the ticked items.'), 'nullable': True},
            format=_s('string', 'File format.', choices=['pdf', 'docx', 'md']),
            paper=_s('string', 'Paper size of a PDF.', choices=['A4', 'Letter'])),
    }
