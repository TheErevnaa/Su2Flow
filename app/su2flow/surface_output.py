"""Project-scoped sampling requests for successfully completed SU2 direct runs.

They are kept in the project database, so Save, Discard, the recovery copy and every copy of a project treat them
like the surfaces. Older projects hold them in a file of their own. It is read until the requests are changed.
"""
from pathlib import Path
from uuid import UUID
import json
import re
import tempfile

FORMATS = ('vtk','raw','csv','gnuplot','ensight')
NAME = 'SU2FlowSurfaceOutputs.json'         # of an older project
KEY = 'SU2FlowSurfaceOutputs'


def _path():
    from su2flow_ui.coredb.project import Project
    if not Project.loaded():
        raise ValueError('Open a project first.')
    path = Path(Project.instance().path) / NAME
    if path.is_symlink():
        raise ValueError('The sampling settings must be inside this project.')
    return path


def _text():
    from su2flow_ui.coredb.project import Project
    path = _path()
    db = Project.fileDB()
    text = db.getText(KEY) if db.workingCopyPath.is_file() else None
    if text is None and path.exists():
        text = path.read_text(encoding='utf8')
    return text


def _read():
    text = _text()
    if text is None:
        return {}
    data = json.loads(text)
    if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('entries'),dict):
        raise ValueError('Review the saved surface output settings.')
    try:
        for key, record in data['entries'].items():
            if _key(key) != key or not isinstance(record,dict) or options(**record) != record:
                raise ValueError('Incomplete surface output record.')
    except (TypeError,ValueError) as exc:
        raise ValueError(f'Invalid surface output record. {exc}') from exc
    return data['entries']


def _save(data):
    from su2flow_ui.coredb.project import Project
    Project.fileDB().putText(KEY, json.dumps(dict(version=1,entries=data), ensure_ascii=False))


def _key(id):
    return str(UUID(str(id)))


def entry(id):
    return _read().get(_key(id))


def options(format='vtk', fields=None, writeControl='writeTime', writeInterval=1, interpolate=True):
    if format not in FORMATS:
        raise ValueError('Choose the vtk, raw, csv, gnuplot or ensight format.')
    if writeControl not in ('timeStep','writeTime'):
        raise ValueError('Select every write time or every N steps.')
    if type(writeInterval) is not int or not 1 <= writeInterval <= 1000000:
        raise ValueError('Enter a whole number from 1 to 1000000 for the step interval.')
    if not isinstance(interpolate, bool):
        raise ValueError('Specify point sampling or cell averaging.')
    fields = [] if fields is None else fields
    if not isinstance(fields,list) or any(not isinstance(f,str) or not f.strip() or
            any(c in f for c in '\r\n\0') for f in fields) or len(set(fields)) != len(fields):
        raise ValueError('Choose each point field once in a separate entry.')
    return dict(format=format,fields=fields,writeControl=writeControl,
                writeInterval=writeInterval,interpolate=interpolate)


def put(id, **kwargs):
    from su2flow_ui.services.results_api import scaffolds as sc
    key = _key(id)
    obj = sc._store().findScaffold(key)
    if obj is None:
        raise ValueError('Save the surface first.')
    if sc._kind_of(obj) == 'region' and obj.method != 'box':
        raise ValueError('Choose a box for the box boundary output.')
    request = options(**kwargs)
    data = _read()
    data[key] = request
    _save(data)
    return request


def remove(id):
    data = _read()
    if data.pop(_key(id),None) is None:
        return False
    _save(data)
    return True


def commands(window):
    from .desktop_surfaces import _active
    def get(id):
        _active(window)
        return entry(id)
    def set_output(id,format='vtk',fields=None,writeControl='writeTime',writeInterval=1,interpolate=True):
        _active(window)
        return put(id,format=format,fields=fields,writeControl=writeControl,
                   writeInterval=writeInterval,interpolate=interpolate)
    def clear(id):
        _active(window)
        return remove(id)
    return {'results.scaffolds.output.get':get, 'results.scaffolds.output.set':set_output,
            'results.scaffolds.output.remove':clear}

def capture(case, warnings):
    """Freeze geometry and requested fields before a job starts. A request without its surface is left out and named
    in ``warnings``."""
    from su2flow_ui.services.results_api import scaffolds as sc
    requests = _read()
    if not requests:
        return None
    items = []
    for key, request in requests.items():
        obj = sc._store().findScaffold(_key(key))
        if obj is not None:
            items.append((sc._typed_copy(obj),options(**request)))
        else:
            warnings.append('Surface output left out · The surface of a request no longer exists. Remove the '
                            'request with results.scaffolds.output.remove, id ' + key)
    if not items:
        return None
    from .motion_inputs import moves
    if (case.zone_scopes() or case.get('DEFORM_MESH').value or case.get('GRID_MOVEMENT').value != 'NONE'
            or moves(case)):
        raise ValueError('Surface output requires one fixed zone.')
    from .staging import portable
    from .motion_frames import EXTENSIONS
    formats = dict(EXTENSIONS,CGNS='.cgns',TECPLOT_ASCII='.dat')
    selected = {formats[k] for k in case.get('OUTPUT_FILES').value or () if k in formats}
    return dict(items=items,transient=bool(case.get('TIME_DOMAIN').value),
                volume_extensions=tuple(ext for ext in ('.dat','.cgns','.vtk','.vtm','.vtu') if ext in selected),
                volume=portable(case.get('VOLUME_FILENAME').value or 'vol_solution'))


def _frames(folder, spec, report):
    """Prefer full visualization arrays over compact restart files at the same step."""
    from .job_files import is_output
    found = {}
    from .output_names import restart_stem, restart_extensions
    from .staging import portable
    sources = [(restart_stem(report['restart']),tuple(reversed(restart_extensions(report)))),
               (portable(spec['volume']),spec.get('volume_extensions',('.vtk','.vtu')))]
    for key, exts in sources:
        base = folder / key
        if not base.parent.is_dir() or base.parent.resolve()!=folder.resolve()/base.parent.relative_to(folder):
            continue
        pattern = re.escape(base.name) + (r'_([0-9]{5,})' if spec['transient'] else '')
        for ext in exts:
            if ext=='.vtm':
                from .motion_frames import discover
                from decimal import Decimal
                planned=report.get('fixed_volumes')
                if planned and ext in planned['extensions']:
                    subset=dict(report,fixed_volumes=dict(planned,extensions=[ext]))
                    for time,file in discover(folder,subset):
                        index=int(Decimal(time)/Decimal(planned['step'])) if time is not None else None
                        found[index]=file
                continue
            for file in base.parent.glob('*'+ext):
                match = re.fullmatch(pattern+re.escape(ext),file.name)
                if match and is_output(folder,report,file):
                    index = int(match[1]) if spec['transient'] else None
                    found[index] = file
    return sorted(found.items())


async def finish(job):
    """No solver files, reader times, or displayed fields change during extraction."""
    import asyncio
    from core.source_store import digest_of
    import su2_results
    from .job_files import input_hashes
    from .surface_writer import write
    spec = job.surface_plan
    report = job.files.report
    folder = job.folder
    window = job.window
    if not su2_results.active(window) or len(window.su2_geometry[1].zones)!=1:
        raise ValueError('Load the matching single-zone mesh before running.')
    if digest_of(window.su2_raw_mesh) not in input_hashes(report, job.files.mesh):
        raise ValueError('The solver mesh and displayed mesh differ.')
    frames = _frames(folder, spec, report)
    if not frames:
        raise ValueError('Include a supported VTK, VTU, CGNS, Tecplot ASCII or restart output in OUTPUT_FILES.')
    from .multiblock import checks, verify
    volume_checks=checks(folder,report,(p for _,p in frames))
    root = folder/'SurfaceSamples'
    root.mkdir(exist_ok=False)
    results = job.surface_status
    for obj, request in spec['items']:
        if request['writeControl']=='timeStep' and spec['transient']:
            interval = request['writeInterval']
            if not any(i % interval == 0 for i,_ in frames):
                results['errors'].append(f'{obj.name} / No recorded volume indices matched interval {interval}.')
    for index, path in frames:
        if job.cancel:
            results['errors'].append('Surface sampling stopped.')
            break
        try:
            blocks, raw = su2_results.prepare(window,path)
            verify(path,volume_checks,raw)
            block = su2_results.Snapshot(blocks).GetOutput()
        except Exception as exc:
            results['errors'].append(f'{path.name} / {exc}')
            continue
        for obj,request in spec['items']:
            if request['writeControl']=='timeStep':
                if index is None:
                    results['errors'].append(f'{obj.name} / No recorded time index in this steady job.')
                    continue
                if index % request['writeInterval']:
                    continue
            try:
                ds = await obj.getDataSet(block)
                slug = str(index) if index is not None else 'steady'
                out = root/f'{obj.uuid}-{slug}'
                with tempfile.TemporaryDirectory(dir=root) as tmp:
                    result = await asyncio.to_thread(write, Path(tmp), ds, request)
                    Path(tmp).rename(out)
                results['outputs'].append(dict(result,id=str(obj.uuid),name=obj.name,index=index,
                    source=path.name,path=(out/result['file']).relative_to(folder).as_posix()))
            except Exception as exc:
                results['errors'].append(f'{path.name} / {obj.name} / {exc}')
    if not results['outputs'] and not results['errors']:
        results['errors'].append('No recorded volume indices matched the selected interval.')
    (root/'index.json').write_text(json.dumps(results,indent=2),encoding='utf8')
    job.log(f"Surface output · {len(results['outputs'])} files · SurfaceSamples/index.json")
    for error in results['errors'][:5]:
        job.log('Surface output · '+error)


def install():
    from su2flow_ui.base.scaffold.scaffold_references import register_reference_slot, SlotReference
    from su2flow_ui.coredb.project import Project

    def references(uid):
        if not Project.loaded():
            return []
        try:
            if not entry(uid):
                return []
            label = 'Scheduled output (remove the output request first)'
        except (OSError, ValueError):
            label = 'Review the surface output requests before deleting surfaces'
        return [SlotReference('su2_surface_output', uid, label, f'entries.{uid}')]

    register_reference_slot('su2_surface_output', references, replace=True)
