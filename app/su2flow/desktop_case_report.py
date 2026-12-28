"""SU2 data adapter for the inherited Case report widget and its native writers."""
from copy import copy
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
import sys
from uuid import uuid4

from core.mesh_tools import check
from su2flow.plain_names import name
from su2flow.value_names import unit_text
from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
from su2flow_ui.services import case_report_data as D
from su2flow_ui.services.results.media_service import MediaService

# Retain the stable section IDs used by the original templates and command layer.
DESCRIPTIONS = {
    'case': ('Case and folders', 'Project, target solver, configuration files and run location.'),
    'mesh': ('Mesh and quality', 'Zone sizes, bounds, boundary counts, connectivity and available cell diagnostics.'),
    'models': ('Models', 'Solver, physics and design settings by configuration file.'),
    'materials': ('Materials', 'Fluid, solid and transport properties with available units.'),
    'zones': ('Zone conditions', 'Zone files, coupling, motion and mesh settings.'),
    'bc': ('Boundary conditions', 'Boundary assignments, values and interfaces.'),
    'ref': ('Reference values', 'The specified coefficient and reference scales.'),
    'schemes': ('Discretisation', 'Convective schemes, gradients, limiters and integration settings.'),
    'solution': ('Solvers', 'Linear systems, multigrid, convergence criteria and solver controls.'),
    'run': ('Run controls', 'Iteration limits, time steps, output files and intervals.'),
    'parallel': ('Parallel', 'Parallel execution settings and the process count in the current run.'),
    'init': ('Initialisation', 'Freestream conditions, initial values and restart settings.'),
    'fo': ('Monitors and outputs', 'Screen and history fields, monitored boundaries and custom outputs.'),
    'conv': ('Convergence', 'Observed job status, iteration counters and final recorded history values.'),
    'results': ('Results summary', 'Selected snapshot, field ranges and included quantity reports.'),
    'media': ('Images and plots', 'The images and plots ticked in Images, with captions.'),
    'dicts': ('Generated files, verbatim', 'Current case settings preview for the master and each zone.'),
}


def _layout():
    return [(group, [(key, *DESCRIPTIONS[key]) for key, _, _ in items])
            for group, items in D.RSEC]


def _section(session, key):
    if key == 'CONFIG_LIST':
        return 'zones'
    if key in ('RESTART_SOL', 'RESTART_ITER'):
        return 'init'
    if not session.case.table.has(key):
        return 'models'
    _, page, panel, _ = session.nav.locate(key)
    if page.id == 'general' and panel.title == 'Mesh':
        return 'zones'
    if page.id == 'numerical_conditions':
        return 'schemes' if 'Discretization' in panel.title else 'solution'
    if page.id == 'run':
        return 'parallel' if panel.title == 'Performance and Parallel' else 'run'
    return {'materials':'materials', 'initialization':'init', 'reference_values':'ref',
            'zone_conditions':'zones', 'multi_region_coupling':'zones', 'dynamic_mesh':'zones',
            'boundary_conditions':'bc', 'run_conditions':'run', 'monitors':'fo'}.get(page.id, 'models')


def _settings(session):
    case = session.case
    rows = {k: [] for k in D.SECTION_KEYS}
    for scope in case.scopes():
        system = str(case.get('SYSTEM_MEASUREMENTS', scope).value).lower()
        for key in case.keys(scope):
            raw = case.document(scope).get_raw(key)
            spec = session.schema.get(key) if case.table.has(key) else None
            title = _title(session, key, scope) if spec else ''
            unit = (spec.unit or {}).get(system, '') if spec else ''
            status = 'Unrecognised' if not spec else ('' if key in session.active[scope] else 'Inactive')
            rows[_section(session, key)].append([scope, title, key, _shown_value(spec, key, raw),
                                                 unit_text(unit or ''), status])
    return rows


def _title(session, key, scope):
    """The name of a setting as its page shows it."""
    from .heat_guidance import titled as solid_title
    from .motion_inputs import titled
    spec = session.schema.get(key)
    try:
        label = session.nav.item(key).label or spec.label or key
    except KeyError:
        return spec.label or key
    return solid_title(session.case, scope, key, titled(session.case, key, label))


def _shown_value(spec, key, raw):
    """A choice and a switch as the pages word them. Every other value as the file holds it."""
    kind = getattr(spec, 'type', '')
    text = str(raw).strip()
    if kind == 'enum':
        return name(key, text) if name(key, text) != text else raw
    if kind == 'bool' and text.upper() in ('YES', 'NO'):
        return text.capitalize()
    return raw


SETTING_HEADERS = ['Scope', 'Setting', 'Option', 'Value', 'Units', 'Status']


def _settings_table(rows):
    """The table of settings without the columns that are empty in every row."""
    keep = [i for i in range(len(SETTING_HEADERS)) if any(str(row[i]).strip() for row in rows)]
    return _table([SETTING_HEADERS[i] for i in keep], [[row[i] for i in keep] for row in rows])


def _p(text):
    return D.Block('p', str(text))


def _table(headers, rows):
    return D.Block('table', table=D.Table(headers, [[str(x) for x in row] for row in rows]))


def _ranges(window, cell):
    out = []
    for region, parts in getattr(window, 'su2_blocks', {}).items():
        data = parts['internalMesh'].dataSet
        arrays = data.GetCellData() if cell else data.GetPointData()
        for i in range(arrays.GetNumberOfArrays()):
            a = arrays.GetArray(i)
            if a is not None and a.GetNumberOfComponents() in (1, 2, 3) and a.GetNumberOfTuples():
                vector = a.GetNumberOfComponents() > 1
                name = f'{a.GetName()} (magnitude)' if vector else a.GetName()
                low, high = a.GetFiniteRange(-1 if vector else 0)
                if low <= high:
                    out.append([region, name, f'{low:.9g}', f'{high:.9g}'])
                else:
                    out.append([region, name, 'No finite values', ''])
    return out


def _one_zone(geometry, rows):
    """In a one-zone case the loaded result calls its zone 'region0'; the mesh tables call it by its number."""
    if geometry and len(geometry[1].zones) == 1:
        zone = geometry[1].zones[0].zone_id
        return [[zone if row[0] == DEFAULT_REGION_NAME else row[0], *row[1:]] for row in rows]
    return rows


def _mesh(window, geometry):
    if not geometry:
        return [_p('No imported mesh in this project.')]
    _, mesh, name = geometry
    blocks = [_p(f'Loaded mesh · {Path(name).name}')]
    counts, markers = [], []
    for zone in mesh.zones:
        counts.append([zone.zone_id, zone.ndime, zone.npoints, zone.nelements, len(zone.markers)])
        markers.extend([zone.zone_id, marker.name, len(marker.cells)] for marker in zone.markers)
    blocks.append(_table(['Zone', 'Dimension', 'Points', 'Cells', 'Boundaries'], counts))
    if markers:
        blocks.append(_table(['Zone', 'Boundary', 'Boundary elements'], markers))
    try:
        rows = check(mesh)
    except ValueError as exc:
        blocks.append(_p(f'Connectivity check failed. {exc}'))
    else:
        blocks.append(_table(['Zone', 'Unused points', 'Coincident points', 'Lower bounds', 'Upper bounds'],
                             [[r['zone'],r['unused_points'],r['coincident_points'],*r['bounds']] for r in rows]))
    cells = _one_zone(geometry, _ranges(window, True))
    if cells:
        blocks.append(_table(['Zone', 'Cell field', 'Minimum', 'Maximum'], cells))
    return blocks


def _current_run(window, project):
    job = getattr(window, 'su2_job', None)
    if job is None or not job.folder:
        return None
    folder = Path(job.folder).resolve()
    if folder.parent != project/'SU2Runs' or not folder.is_dir():
        return None
    return job


def _progress(job, case):
    if not job:
        return [_p('No tracked run in this project session.')]
    from .run_tables import read, tables
    status = job.status()
    rows = [[label, '—' if value in (None, '') else value] for label, value in (
        ('Job', Path(job.folder).name), ('Stage', status['mode']), ('State', status['state']),
        ('Started', status['started']), ('Exit code', status['exit_code']))]
    rows.extend(status['progress']['iterations'].items())
    blocks = [_table(['Item','Last observation'],rows)]
    blocks.extend(_p(limit) for limit in status['limits'])
    from .output_names import recorded_history
    actual = recorded_history(Path(job.folder))
    name = Path(str(case.get('CONV_FILENAME').value or 'history')).stem
    for filename in tables(job.folder):
        if actual and filename!=actual:
            continue
        if not actual and ('/' in filename or not Path(filename).stem.startswith((name,'history'))):
            continue
        try:
            columns = read(job.folder,filename)
        except (OSError,ValueError) as exc:
            blocks.append(_p(f'{filename} could not be read. {exc}'))
        else:
            latest = [[key,values[-1]] for key,values in columns.items() if len(values)]
            if latest:
                blocks.append(_table([filename,'Final recorded value'],latest))
    blocks.append(_p('These observations describe the run folder. The current configuration may have changed.'))
    return blocks


def _image_entries(case_dir):
    if not case_dir:
        return {}
    root = Path(case_dir).resolve()
    media = root/'results'/'media'
    entries = {}
    if media.resolve() == media:
        entries.update({'file:'+str(e.uid): D.ImageRef(e.name, str(e.path))
                        for e in MediaService().entries(root) if e.valid and e.kind.startswith('image/')
                        and e.path.is_file() and e.path.resolve().parent == media and not e.path.is_symlink()
                        and e.path.suffix.lower() in D.IMAGE_EXTS})
    # Standalone reports also discover PNG/JPEG files in the original images directory.
    folder = root/'images'
    if folder.resolve() == folder and folder.is_dir():
        for path in sorted(folder.iterdir()):
            if (path.suffix.lower() in D.IMAGE_EXTS and not path.is_symlink()
                    and path.is_file() and path.resolve().parent == folder):
                entries['images:'+path.name] = D.ImageRef(path.stem, str(path))
    return entries


def _captioned_images(case_dir, images):
    """Keep saved figures tied to their own capture settings across time changes."""
    from su2flow_ui.base.render.image_recipes_store import ProjectImageStore, STORE_NAME
    from .series import time_key

    media = Path(case_dir).resolve()/'results'/'media' if case_dir else None
    store = None
    if media and (media/STORE_NAME).resolve() == media/STORE_NAME and (media/STORE_NAME).is_file():
        try:
            store = ProjectImageStore(media)
        except (TypeError, ValueError):
            # A damaged optional sidecar must not prevent export of a valid image.
            pass
    for image in images:
        caption = image.caption
        if store and image.path and Path(image.path).resolve().parent == media:
            try:
                recipe = store.recipe(image.path)
                if (recipe and str(recipe.graphicUid).startswith('su2:mesh:')
                        and str(recipe.field).startswith(('su2:point:', 'su2:cell:'))):
                    _, location, field = recipe.field.split(':', 2)
                    label = f'{field} ({location})'
                    zone = recipe.graphicUid.split(':', 3)
                    if len(zone) == 4:
                        label += f' · {zone[-1]}'
                    # Untimed snapshots also use zero in a saved image recipe.
                    # Report the recorded parameter, never the current viewport time.
                    stamp = time_key(recipe.t).removesuffix('.0')
                    label += f' · recipe time {stamp} s'
                    if stamp == '0':
                        label += ' (also used for untimed images)'
                    caption += ' · ' + label
            except (AttributeError, TypeError, ValueError):
                pass
        yield replace(image, caption=caption)


def _snapshot(window):
    doc = window.su2_document
    if doc.pending:
        raise ValueError('Apply or revert pending field edits before generating a case report.')
    # General and Models can be ahead of the config. Sync a detached document so
    # previewing or printing cannot modify the editor, history or pending changes.
    if hasattr(doc, 'sync'):
        from .model import Session
        detached = copy(doc)
        detached.session = Session()
        detached.session.replace(doc.session.case)
        detached.sync()
        return detached.session
    return doc.session


def build(window, case_dir, *, title='Case report', author='', organisation='', notes='',
          sections=None, images=None, now=None, resultsRows=None):
    """Construct the inherited report data classes without writing or running a solver."""
    project = Path(window._project.path).resolve()
    if case_dir and not Path(case_dir).resolve().is_relative_to(project):
        raise ValueError('The requested case folder does not belong to the open project.')
    if sections is None:
        sections = D.SECTION_KEYS
    if not isinstance(sections,(list,tuple)) or any(k not in D.SECTION_KEYS for k in sections):
        raise ValueError('Select valid case report sections.')
    if not all(isinstance(v,str) for v in (title,author,organisation,notes)):
        raise ValueError('Use text for report metadata.')
    session = _snapshot(window)
    case = session.case
    now = now or datetime.now()
    version = 'SU2 '+str(session.schema.su2_version)
    byline = ' · '.join(v for v in (author,organisation,now.strftime('%d %B %Y'),'SU2Flow',version) if v)
    doc = D.ReportDocument(title or 'Case report',byline,notes)
    geometry = getattr(window,'su2_geometry',None)
    if geometry and Path(geometry[0]).resolve()!=project:
        geometry = None
    job = _current_run(window,project)
    settings = _settings(session)
    filenames = {s: (case.zone_filename(s) if s!='master' else
                     Path(case.path).name if case.path else 'case.cfg') for s in case.scopes()}
    for group,items in _layout():
        for key,label,_ in items:
            if key not in sections:
                continue
            sec = D.ReportSection(key,group,label)
            doc.sections.append(sec)
            blocks = sec.blocks
            if key == 'case':
                blocks.append(_table(['Setting','Value'],[
                    ['Project',project.name],['Solver target',version],
                    ['Platform','Windows via WSL' if sys.platform=='win32' else 'Linux'],
                    ['Solver',case.get('SOLVER').value if case.is_set('SOLVER') else 'Unset'],
                    ['Date',now.strftime('%Y-%m-%d')],['Run folder',job.folder.name if job else 'No tracked job']]))
                blocks.append(_table(['Scope','Configuration'],filenames.items()))
            elif key == 'mesh':
                blocks.extend(_mesh(window,geometry))
            elif key == 'conv':
                blocks.extend(_progress(job,case))
            elif key == 'results':
                headers,rows = D._results_rows(resultsRows)
                if rows:
                    blocks.append(_table(headers,rows))
                if geometry:
                    stamp = getattr(getattr(window,'su2_solution',None),'selected',None)
                    from .desktop_quality_fields import label
                    field = getattr(window,'su2_field',None) or label(getattr(window,'su2_cell_field',None))
                    from .project_store import ZoneSnapshot
                    if isinstance(getattr(window,'su2_solution',None),ZoneSnapshot):
                        blocks.append(_p(f'Selected zone · {stamp}'))
                        if window.su2_solution.moving:
                            blocks.append(_p('Results use deformed coordinates. Mesh checks describe the original solver input.'))
                        if window.su2_solution.time is not None:
                            blocks.append(_p(f'Selected time · {window.su2_solution.time} s'))
                    elif stamp is not None:
                        blocks.append(_p(f'Selected time · {stamp} s'))
                        if getattr(window.su2_solution,'moving',False):
                            blocks.append(_p('Results use deformed coordinates. Mesh checks describe the original solver input.'))
                    if field:
                        blocks.append(_p(f'Displayed field · {field}'))
                    points = _ranges(window,False)
                    if points:
                        from .run_units import report_rows
                        points, reasons = report_rows(window, points)
                        points = _one_zone(getattr(window, 'su2_geometry', None), points)
                        blocks.append(_table(['Zone','Point field','Minimum','Maximum','Unit'],points))
                        blocks.extend(_p(text) for text in reasons)
                if not blocks:
                    blocks.append(_p('No report values or solution fields available.'))
            elif key == 'media':
                selected = _image_entries(case_dir).values() if images is None else images
                blocks.extend(D.Block('image',text=im.caption,image=im)
                              for im in _captioned_images(case_dir, selected))
                if not blocks:
                    blocks.append(_p('No images selected.'))
            elif key == 'dicts':
                for scope,name in filenames.items():
                    blocks.append(_p(f'{scope} · {name}'))
                    if scope!='master' and case.zone_missing(scope):
                        blocks.append(_p('The zone configuration is unavailable.'))
                    else:
                        blocks.append(D.Block('pre',session.preview(scope)))
            else:
                if key == 'zones':
                    blocks.append(_table(['Scope','Configuration'],filenames.items()))
                if key == 'parallel' and job and job.files:
                    blocks.append(_table(['Run parameter','Value'],[['MPI ranks',job.files.report.get('ranks','Unknown')]]))
                if settings[key]:
                    blocks.append(_settings_table(settings[key]))
                if not blocks:
                    blocks.append(_p('No explicit settings in this section.'))
    return doc



def install():
    """Route command and widget calls through the same active-case builder."""
    if getattr(D.build,'su2flow',False):
        return
    from su2flow_ui.app import app

    def routed(case_dir,reader,**kwargs):
        if not getattr(app.window,'su2_document',None):
            raise ValueError('Open an SU2Flow project before building a case report.')
        return build(app.window,case_dir,**kwargs)

    routed.su2flow = True
    D.RSEC[:] = _layout()
    D.SECTION_TITLES.update({k:title for k,(title,_) in DESCRIPTIONS.items()})
    D.build = routed
    D.discoverImages = lambda case_dir: list(_image_entries(case_dir).values())


def commands(window):
    """Expose read-only preview and generated-name export to the desktop bridge."""
    from su2flow_ui.view.results.reports.case_report import FORMATS,PAPERS,writeReport

    def available():
        root = D.defaultCaseDir()
        if root is None or not root.resolve().is_relative_to(Path(window._project.path).resolve()):
            raise ValueError('Open the current project before selecting report images.')
        return _image_entries(root)

    def schema():
        return dict(sections=[dict(key=k,title=t,group=g,description=d)
                              for g,items in _layout() for k,t,d in items],
                    images=[dict(id=k,name=ref.caption) for k,ref in available().items()],
                    formats=list(FORMATS),papers=list(PAPERS))

    def document(title,author,organisation,notes,sections,images):
        if sections is not None and not isinstance(sections, list):
            raise ValueError('Select a list of case report sections.')
        refs = []
        if sections is None or 'media' in sections:
            entries = available()
            if images is None:
                from su2flow_ui.view.results.workspace.images_page import ImagesPage
                images = [key for page in window.findChildren(ImagesPage)
                          for key in page.model.selectedIds() if key in entries]
            if (not isinstance(images,list) or not all(isinstance(i,str) and i in entries for i in images)
                    or len(set(images))!=len(images)):
                raise ValueError('Select distinct saved image IDs from the current project.')
            refs = [entries[i] for i in images]
        return build(window,D.defaultCaseDir(),title=title,author=author,organisation=organisation,
                     notes=notes,sections=sections,images=refs)

    def preview(title='Case report',author='',organisation='',notes='',sections=None,images=None):
        doc = document(title,author,organisation,notes,sections,images)
        for im in doc.images():
            im.path = Path(im.path).name
        result = asdict(doc)
        for section in result['sections']:
            for block in section['blocks']:
                if block.get('image'):
                    # FoamFlow 1.1.7 keeps drawn charts as bytes, which JSON cannot carry.
                    block['image'].pop('data', None)
        return result

    def export(title='Case report',author='',organisation='',notes='',sections=None,images=None,
               format='pdf',paper='A4',copy_to=None):
        if format not in FORMATS or paper not in PAPERS:
            raise ValueError('Choose PDF, DOCX or Markdown and A4 or Letter paper.')
        doc = document(title,author,organisation,notes,sections,images)
        root = Path(window._project.path).resolve(strict=True)
        folder = root/'SU2Reports'
        if folder.resolve()!=folder:
            raise ValueError('Reports must remain inside the current project.')
        from .desktop_viewport import copy_target, keep_copy
        target = None if copy_to is None else copy_target(window,copy_to,'.'+format)
        folder.mkdir(exist_ok=True)
        path = folder/f'SU2Flow_{uuid4().hex}.{format}'
        writeReport(doc,format,path,paper)
        if not path.is_file() or path.stat().st_size==0:
            raise ValueError('No report was written.')
        copied = {} if target is None else dict(copy=keep_copy(path,target))
        return dict(name=path.name,path=str(path),bytes=path.stat().st_size,sections=len(doc.sections),
                    images=len(doc.images()),**copied)

    return {'reports.case.schema':schema,'reports.case.preview':preview,'reports.case.export':export}

