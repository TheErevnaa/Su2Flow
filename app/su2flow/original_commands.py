"""SU2 commands that had no covering operation.

Names and arguments are the original ones. Where the 1.1.7 provider reads only what SU2Flow
already supplies it is used unchanged. Where it reads solver files the SU2 data is read.
Differences are listed in verification/migration-22/round4/coverage-a.md.
"""
import asyncio
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile

from .desktop_classic_api import _call, _page, _store, file_name
from .model import plain
from .run_control import confirmed, described, idle, read_record

CONFIRM = dict(type='boolean', nullable=False, required_for_action=True, description='Set true to proceed.')
ID = dict(type='string', description='Saved graphic UUID from results.graphics.list.')
REGION = dict(type='string', description='Loaded mesh zone. Empty uses the current zone.')
VIDEO_TYPES = ('.mp4', '.gif', '.png')
# Written by SU2Flow after a calculation. The caller of definition.save does not own these.
RECORDED = {'lastValue', 'lastTime', 'su2Source', 'su2Run'}

# Operations that do not read or change the SU2 configuration. They answer while edits are pending.
DIRECT = frozenset({
    'project.is_temp', 'case.name', 'case_tools.folder.open', 'monitoring.log.read',
    'results.graphics.kinds', 'results.graphics.set_time', 'results.graphics.value_range',
    'results.plots.kinds', 'results.plots.validate', 'results.plots.series_options',
    'results.media.validate_video', 'results.surfaces.prefs_set', 'workspace.quantities.definition.save',
    'app_settings.solver_environment.get', 'app_settings.solver_environment.set',
    'app_settings.solver_environment.validate'})


def _error(path, code, message, **details):
    return dict(path=path, code=code, message=message, **details)


def _project_folder(window):
    project = getattr(window, '_project', None)
    if project is None or not getattr(project, 'path', None):
        raise ValueError('Open a project first.')
    return Path(project.path).resolve()


# ------------------------------------------------------------------ graphics
def _kinds(window, carrier_ctx):
    from su2flow_ui.services.results_api import results
    # SU2 writes no particle tracks, and the custom kinds read files of another solver.
    rows = [plain(k) for k in results().graphics.kinds(carrier_ctx=False)]
    rows = [row for row in rows if row['kind'] not in ('dpm', 'custom')]
    state = {}
    if carrier_ctx:
        import su2_results
        from .desktop_spatial import ready
        from su2flow_ui.services.results_api.graphics import _user_surfaces
        mesh = su2_results.active(window)
        state['mesh'] = (mesh, '' if mesh else 'Load an SU2 mesh first.')
        if not ready(window):
            base = (False, 'Load a point solution first.')
        elif not _user_surfaces():
            base = (False, 'No surface exists yet. Create one in Results.')
        else:
            base = (True, '')
        state['contour'] = base
        vectors = base[0] and any(_has_vector(b['internalMesh'].dataSet) for b in window.su2_blocks.values())
        state['vectors'] = state['pathlines'] = (
            base if vectors or not base[0] else (False, 'The loaded SU2 result has no vector field.'))
    for row in rows:
        row['available'], row['cause'] = state.get(row['kind'], (None, ''))
        row['custom_kinds'] = []
    return rows


def _has_vector(dataset):
    data = dataset.GetPointData()
    return any(data.GetArray(i) is not None and data.GetArray(i).GetNumberOfComponents() == 3
               for i in range(data.GetNumberOfArrays()))


def _frame(window, time):
    """The key of a loaded frame. Times between frames are refused, never snapped."""
    from decimal import Decimal
    from .desktop_series import times
    from .series import time_key
    keys = times(window)['seconds']
    if not keys:
        raise ValueError('Load a time series first. A steady result has no times to switch.')
    if time is None or time == 'latest':
        return max(keys, key=Decimal)
    wanted = Decimal(time_key(time))
    key = next((k for k in keys if Decimal(k) == wanted), None)
    if key is None:
        raise ValueError(f'No loaded SU2 frame at {time}. Loaded times: {", ".join(keys)}.')
    return key


async def _value_range(window, graphic_id, mode):
    from decimal import Decimal
    from su2flow_ui.services.results_api.errors import ResultsApiError
    from su2flow_ui.services.results_api.graphics import _field_ref, _live, _uuid
    from .desktop_series import times
    if mode not in ('current', 'all_times'):
        raise ValueError('Choose current or all_times.')
    try:
        graphic = _live(_uuid(graphic_id))
    except ResultsApiError as exc:
        raise ValueError(str(exc)) from exc
    if graphic is None:
        raise ValueError('No loaded graphic has this ID. Use results.graphics.list.')
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    from .scaled_results import shown as unit_of_field
    # The unit and factor of the contour itself: a scaled run is given in real units, as its legend is.
    unit = unit_of_field(window, getSolverFieldName(graphic.field), (graphic.renderOptions or {}).get('region'))
    factor = unit.factor
    note = unit.note or ('Settings of the run that wrote this result.' if unit.unit else
                         'Values as stored in the SU2 result. No unit is recorded with them.')
    if mode == 'current':
        if not any(getattr(i, 'dataSet', None) is not None for i in graphic.displayItems.values()):
            raise ValueError('This graphic shows no surface with data. Open it in Results first.')
        shown = [i for i in graphic.displayItems.values() if getattr(i, 'dataSet', None) is not None
                 and not (graphic.relevantScaffoldsOnly and (not i.visibility or i.solidColor))]
        if not shown:
            raise ValueError('No visible surface of this graphic is coloured by the field.')
        low, high = graphic.getValueRange(graphic.useNodeValues, graphic.relevantScaffoldsOnly)
        used = [str(graphic.time)]
    else:
        from su2flow_ui.base.render.all_times_range import allTimesRange
        used = sorted(times(window)['seconds'], key=Decimal)
        if not used:
            raise ValueError('Load a time series first. Use current for a steady result.')
        found = await allTimesRange(graphic)
        if found is None:
            raise ValueError('No loaded SU2 frame has the field of this graphic.')
        low, high = found
        note += ' The range covers the whole volume, not only the shown surfaces.'
    return dict(graphic_id=str(graphic.uuid), mode=mode, min=float(low) * factor, max=float(high) * factor,
                field=plain(_field_ref(graphic.field, graphic.fieldComponent)), unit=unit.unit or None,
                unit_factor=factor, times=used, note=note)


# ------------------------------------------------------------------ plots
def _series_options(window, region, time):
    from .desktop_series import times
    from .desktop_spatial import grid
    frame = _frame(window, time) if times(window)['seconds'] else None
    if frame is None and time not in (None, 'latest'):
        raise ValueError('The loaded SU2 result is steady. Use latest.')
    data = grid(window, frame, region)
    return _options(data.GetPointData())


def _options(data):
    """The same tokens as desktop_spatial.quantities, with the field each one comes from."""
    rows, seen = [], set()

    def add(token, label, field, component):
        if token not in seen:
            seen.add(token)
            rows.append(dict(token=token, label=label, field=field, component=component, source='solver',
                             ftype='scalar', unit=None, kinds=['line', 'curve', 'wall', 'hist', 'scatter']))
    for i in range(data.GetNumberOfArrays()):
        array = data.GetArray(i)
        if array is None:
            continue
        name, count = array.GetName(), array.GetNumberOfComponents()
        if count == 1:
            add(name, name, name, None)
        elif count in (2, 3):
            add(f'mag({name})', f'{name} magnitude', name, 'magnitude')
            for axis in 'xyz'[:count]:
                add(f'{name}_{axis}', f'{name}_{axis}', name, axis)
    return rows


def _validate_plot(window, kind, options):
    from su2flow_ui.services.results_api import results, plots
    from su2flow_ui.services.results_api.errors import ResultsApiError
    from .desktop_series import times
    from .desktop_spatial import ready
    if options is not None and not isinstance(options, dict):
        raise ValueError('options must be an object.')
    try:
        kind = plots._api_kind(kind)
        opts, errors, warnings, _ = plots.normalize_options(kind, options or {})
    except ResultsApiError as exc:
        raise ValueError(str(exc)) from exc
    errors, warnings = list(errors), list(warnings)
    checked = not errors and ready(window)
    if not errors and not checked:
        warnings.append(_error('', 'not_checked', 'No SU2 point solution is loaded. Fields, times, zones and markers '
                                                  'were not checked.'))
    if checked:
        _check_plot(window, kind, opts, errors, warnings, times(window)['seconds'], plots)
        if opts.get('cmp') and opts['cmp'] not in {str(p.id) for p in results().plots.list()}:
            errors.append(_error('cmp', 'stale_or_missing_reference', 'No saved plot has this ID.'))
    return plain(dict(ok=not errors, errors=errors, warnings=warnings,
                      extra=dict(options=opts, case_checked=checked)))


def _check_plot(window, kind, opts, errors, warnings, seconds, plots):
    from .desktop_spatial import source
    region = opts.get('region', '')
    if region and region not in window.su2_blocks:
        errors.append(_error('region', 'stale_or_missing_reference', f'No loaded SU2 zone {region!r}.',
                             available=list(window.su2_blocks)))
        return
    if opts.get('times') in ('list', 'all') and not seconds:
        errors.append(_error('times', 'no_items_available', 'The loaded SU2 result is steady and has no times.'))
    elif opts.get('times') == 'list':
        for token in plots.time_tokens(opts.get('tlist', ''), []):
            try:
                _frame(window, token)
            except ValueError as exc:
                errors.append(_error('tlist', 'stale_or_missing_reference', str(exc)))
    if kind in ('time', 'fft'):
        if opts.get('file') or opts.get('paths'):
            warnings.append(_error('file' if opts.get('file') else 'paths', 'not_checked',
                                   'The files and their columns are read when the plot is built.'))
        return
    block = source(window, None, region)
    names = {row['token'] for row in _options(block['internalMesh'].dataSet.GetPointData())}
    wanted = [(f'series[{i}]', q) for i, (q, _) in enumerate(plots.series_rows(opts.get('series', ''))) if q]
    if kind == 'scatter' and opts.get('qx'):
        wanted.append(('qx', opts['qx']))
    if kind == 'hist' and opts.get('field'):
        wanted = [('field', opts['field'])]
    for path, name in wanted:
        if name not in names:
            errors.append(_error(path, 'stale_or_missing_reference', f'{name!r} is not in the loaded SU2 result.',
                                 available=sorted(names)))
    patch = str(opts.get('patch', '')).strip()
    if kind == 'wall' and patch and patch not in block.get('boundary', {}):
        errors.append(_error('patch', 'stale_or_missing_reference', f'No marker {patch!r} in this zone.',
                             available=sorted(block.get('boundary', {}))))


def _plot_kinds():
    from su2flow_ui.services.results_api import results
    rows = [plain(k) for k in results().plots.kinds()]
    for row in rows:
        row['unavailable'] = {}
    return rows


# ------------------------------------------------------------------ media, log, quality
async def _validate_video(window, spec):
    from .desktop_images import media_folder
    if not isinstance(spec, dict):
        raise ValueError('spec must be an object.')
    _store(window, {})
    if spec.get('overwrite'):
        raise ValueError('SU2Flow never replaces a media file. Leave overwrite out and choose a new name.')
    name = file_name(spec.get('path'), VIDEO_TYPES)
    media_folder(window)
    report = plain(await _call('results.media.validate_video', dict(spec=spec)))
    if isinstance(report.get('extra'), dict) and report['extra'].get('path'):
        report['extra']['path'] = name
    return report


async def _read_log(window, **values):
    from .desktop_console import run_log
    if values['stream'] != 'stdout':
        raise ValueError('SU2Flow writes the errors of a run into the same log. Read stdout.')
    path = run_log(window)
    if path is None:
        raise ValueError('This project has no SU2 run log yet.')
    result = plain(await _call('monitoring.log.read', values))
    if Path(result['path']).resolve() != path.resolve():
        raise ValueError('The current run changed. Read again.')
    result['path'] = path.relative_to(_project_folder(window)).as_posix()
    return result


async def _export_quality(window, path, region, non_orth, skew):
    from su2flow_ui.commands.mesh.check_mesh import tableToCsv
    from .desktop_images import media_folder
    from .desktop_orientation import options
    from .desktop_quality import coupled, diagnostics, geometry, rows
    from .desktop_scene_export import _publish
    from .interface_checks import snapshot
    from .volume_service import beside
    name = file_name(path, ('.csv',))
    if any(type(v) not in (int, float) for v in (non_orth, skew)):
        raise ValueError('Enter numbers for both thresholds.')
    _, zone = geometry(window, region)
    folder, mesh = media_folder(window), window.su2_geometry
    if os.path.lexists(folder/name):
        raise ValueError('That file exists. Choose another name.')
    zones = list(mesh[1].zones)
    index = next(i for i, z in enumerate(zones) if z is zone)
    settings, coupling = options(window, region), snapshot(window.su2_document.session.case)

    def work():
        found = coupled(diagnostics(zone, non_orth, skew, **settings), zones, index, coupling)
        return rows(found, non_orth, skew).rows
    table = await beside(work)
    if window.su2_geometry is not mesh or media_folder(window) != folder:
        raise ValueError('The mesh or project changed during the check. Repeat the export.')
    with TemporaryDirectory(prefix='su2-export-') as temp:
        source = Path(temp).resolve()/name
        source.write_text(tableToCsv(table), encoding='utf-8', newline='')
        folder.mkdir(parents=True, exist_ok=True)
        try:
            target = _publish(source, folder, name)
        except FileExistsError as exc:
            raise ValueError('That file exists. Choose another name.') from exc
    return dict(file=name, path=str(target), size=target.stat().st_size, rows=len(table))


# ------------------------------------------------------------------ quantity definition
def _save_definition(window, kind, uuid, options):
    from su2flow_ui.view.results.workspace import quantity_forms as forms
    from .quantity_definitions import commands
    if not isinstance(options, dict):
        raise ValueError('Supply the options as an object.')
    ops = commands(window)
    record = ops['reports.quantity.get'](uuid)
    if record['kind'] != kind:
        raise ValueError(f'This definition is of kind {record["kind"]}, not {kind}.')
    old = {k: str(v) for k, v in record['options'].items()}
    new = {k: v for k, v in options.items() if not (k in RECORDED and str(v) == old.get(k))}
    refused = sorted(RECORDED & new.keys())
    if refused:
        raise ValueError(f'{", ".join(refused)} is written by a calculation and cannot be set.')
    defaults = {'fields': ''} if kind == 'functionObject' else forms.defaults(kind)
    target = {**defaults, **new}
    patch = {k: v for k, v in target.items() if v is None or str(v) != old.get(k)}
    patch.update({k: None for k in old if k not in target and k not in RECORDED})
    if not patch:
        return dict(changed=False, uuid=str(record['id']))
    ops['reports.quantity.update'](uuid, patch, record['etag'])
    return dict(changed=True, uuid=str(record['id']))


# ------------------------------------------------------------------ solver environment
TOOLS = ('SU2_CFD', 'SU2_DEF', 'SU2_SOL', 'SU2_GEO', 'SU2_DOT', 'SU2_CFD_AD', 'SU2_DOT_AD')
# The search order of run_su2.solver_directory. --help ends before MPI starts (SU2_CFD.cpp 47-68).
PROBE = '''d="$1"; [ -n "$d" ] || d="$SU2_RUN"
if [ -z "$d" ]; then p=$(command -v SU2_CFD) && d=$(dirname "$(readlink -f "$p")"); fi
[ -n "$d" ] || d="$HOME/su2_v8.6.0/install/bin"
echo "DIR $d"
for t in ''' + ' '.join(TOOLS) + '''; do [ -x "$d/$t" ] && echo "TOOL $t"; done
command -v mpirun >/dev/null && echo "MPI yes"
[ -x "$d/SU2_CFD" ] && grep -q -a MPI_Init "$d/SU2_CFD" && echo "BUILD MPI"
for b in mlp wall mpi; do [ -x "$HOME/su2_v8.6.0/install-$b/bin/SU2_CFD" ] && echo "BUILD $b"; done
command -v python3 >/dev/null && echo "MODULE python3"
[ -x "$d/SU2_CFD" ] && { grep -aq "not compiled with MLPCpp enabled" "$d/SU2_CFD" && echo "MLP no" || echo "MLP yes"; }
for m in numpy scipy; do python3 -c "import $m" </dev/null >/dev/null 2>&1 && echo "MODULE $m"; done
[ -x "$d/SU2_CFD" ] && "$d/SU2_CFD" --help </dev/null 2>&1 | head -n 5 | sed 's/^/HELP /'
exit 0'''
# What cannot run without a program or a Python module. The run script itself needs python3 only.
MISSING = {'SU2_DEF': 'Mesh deformation and optimization', 'SU2_GEO': 'Optimization with geometry constraints',
           'SU2_DOT': 'Optimization with the continuous adjoint', 'SU2_CFD_AD': 'The discrete adjoint',
           'SU2_DOT_AD': 'Optimization with the discrete adjoint', 'numpy': 'Optimization', 'scipy': 'Optimization'}


def _environment():
    from .local_runtime import distribution, program_folder, stored
    windows = sys.platform == 'win32'
    return dict(backend='wsl' if windows else 'native', distribution=distribution() if windows else None,
                bin_dir=program_folder(), required_version='8.6.0',
                search=['bin_dir', 'SU2_CFD on PATH', '~/su2_v8.6.0/install/bin'],
                variables=['SU2FLOW_WSL_DISTRO', 'SU2FLOW_WSL_RUN'] if windows else ['SU2_RUN'],
                stored=bool(stored()))


def _environment_values(values,base=None):
    """What applies with these values. A value left out is the stored one, or the one of ``base`` where that is given."""
    if values is None:
        values = {}
    if not isinstance(values, dict) or values.keys() - {'distribution', 'bin_dir'}:
        raise ValueError('Supply only distribution and bin_dir. No other value applies to SU2.')
    found = _environment()
    if base is not None:
        found['bin_dir'] = base['bin_dir']
        if found['backend'] == 'wsl':
            found['distribution'] = base['distribution']
    name, folder = values.get('distribution'), values.get('bin_dir')
    if name is not None:
        if found['backend'] != 'wsl':
            raise ValueError('A distribution applies only on Windows.')
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}', name):
            raise ValueError('WSL distribution: use letters, digits, points, - and _, and start with a letter or digit. '
                             'Spaces are not accepted.')
        found['distribution'] = name
    if folder is not None:
        if not isinstance(folder, str) or not folder.startswith('/') or any(ord(c) < 32 for c in folder):
            raise ValueError('SU2 program folder: give a full Linux folder that starts with /. ~ is not accepted.')
        found['bin_dir'] = folder
    return found


def _probe(env, timeout=60):
    from .local_runtime import _end, _message, ensure_started, hidden, su2_wsl
    # No empty last argument: wsl.exe refuses one (E_INVALIDARG).
    argv = ['sh', '-c', PROBE, 'sh', *([env['bin_dir']] if env['bin_dir'] else [])]
    if env['backend'] == 'wsl':
        ensure_started(env['distribution'])
        argv = ['wsl.exe', '--distribution', env['distribution'], '--exec', *argv]
    with TemporaryFile() as output:
        try:
            with su2_wsl():
                process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=output,
                                           stderr=subprocess.STDOUT, **hidden())
        except OSError as exc:
            raise ValueError(f'The solver check could not start. {exc}') from exc
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _end(process)
            raise ValueError(f'The solver check did not answer within {timeout} seconds and was ended.') from None
        output.seek(0)
        data = output.read(65536)
    if code:
        raise ValueError(f'The solver check failed. {_message(data) or f"Code {code}."}')
    found = _probed(data.decode('utf8', 'replace'))
    from .solver_build import learn
    learn(env, found['mlpcpp'])
    return found


def _probed(text):
    lines = text.splitlines()
    tools = [line[5:] for line in lines if line.startswith('TOOL ')]
    modules = [line[7:] for line in lines if line.startswith('MODULE ')]
    said = [line[5:].strip() for line in lines if line.startswith('HELP ') and line[5:].strip()]
    version = re.search(r'SU2 v(\d+\.\d+\.\d+)', '\n'.join(said))
    version = version[1] if version else None
    problems = []
    if 'SU2_CFD' not in tools:
        problems.append('SU2_CFD was not found.')
    elif version is None:
        problems.append('SU2_CFD gave no version. SU2Flow needs 8.6.0.' + (f' It said: {said[0][:300]}' if said else ''))
    elif version != '8.6.0':
        problems.append(f'SU2_CFD reports version {version}. SU2Flow needs 8.6.0.')
    if 'python3' not in modules:
        problems.append('python3 was not found. Every run needs it.')
    found = {*tools, *modules}
    limits = [f'{name} was not found. {use} cannot run.' for name, use in MISSING.items()
              if name not in found and ('python3' in modules or name not in ('numpy', 'scipy'))]
    mlpcpp = 'MLP yes' in lines if 'MLP yes' in lines or 'MLP no' in lines else None
    if mlpcpp is False:
        limits.append('This SU2 was built without MLPCpp. Fluid data from neural networks cannot be used.')
    return dict(mlpcpp=mlpcpp, bin_dir=next((line[4:] for line in lines if line.startswith('DIR ')), None), version=version,
                tools=tools, modules=modules, mpirun='MPI yes' in lines, problems=problems, limits=limits,
                builds=[line[6:] for line in lines if line.startswith('BUILD ')])


def _save_environment(values):
    """Store the values for every later run. A value left out or empty goes back to the environment variable or default."""
    from su2flow_ui.coredb.app_settings import AppSettings
    values = {k: v for k, v in values.items() if v not in (None, '')} if isinstance(values, dict) else values
    _environment_values(values)
    AppSettings.setSolverEnvironment(values)
    if AppSettings.getSolverEnvironment() != values:
        raise ValueError('The settings file could not be written. The solver environment is unchanged.')
    return _environment()


async def _validate_environment(values, confirm, base=None):
    env = _environment_values(values, base)
    if confirm is False:
        return dict(ok=None, checked=False, environment=env, problems=[],
                    note='Only the values were checked. Set confirm=true to start SU2_CFD --help'
                         + (', which can start the WSL distribution.' if env['backend'] == 'wsl' else '.'))
    confirmed(confirm, 'check the solver')
    found = await asyncio.to_thread(_probe, env)
    asked = (values or {}).get('bin_dir')
    if asked and found.get('bin_dir') and found['bin_dir'] != asked.rstrip('/'):
        found['problems'] = found['problems'] + [f'SU2_CFD was not taken from {asked}.']
    return dict(ok=not found['problems'], checked=True, environment=env, **found)


# ------------------------------------------------------------------ initial values from another result
MAPPING = ('When a binary restart has another number of points than the mesh, SU2_CFD '
           'interpolates it itself: nearest points, then averaging from neighbours (CSolver.cpp 3391-3600).')
LIMITS = [
    'Use a binary .dat restart of the same solver and models. A CSV file must match the mesh (CSolver.cpp 3136).',
    'Use one process or an even number of processes (CSolver.cpp 3402).',
    'Finite element solvers cannot interpolate a restart (CSolver.cpp 3405).',
    'SU2 compares only the number of points. Another mesh with the same number is read without interpolation.',
    'Both meshes must use the same coordinates.']


def _map_get(window, region):
    _store(window, {})
    if region and region not in window.su2_blocks:
        raise ValueError(f'No loaded SU2 zone {region!r}.')
    case = window.su2_document.session.case
    scope = 'master'
    if case.zone_scopes():
        from .interface_checks import scope_of, snapshot
        names = list(window.su2_blocks)
        if not region:
            raise ValueError('Select a mesh zone.')
        scope = scope_of(snapshot(case), names.index(region), len(names))
        if scope is None:
            raise ValueError('The loaded mesh zones do not match the configured zones.')

    def value(key):
        return case.get(key, scope).value
    return dict(does=MAPPING, limits=LIMITS, scope=scope,
                restart=dict(RESTART_SOL=bool(value('RESTART_SOL')), SOLUTION_FILENAME=value('SOLUTION_FILENAME'),
                             READ_BINARY_RESTART=bool(value('READ_BINARY_RESTART'))),
                use='fields.apply with RESTART_SOL, SOLUTION_FILENAME and READ_BINARY_RESTART')


# ------------------------------------------------------------------ steady result as transient start
def _run_values(folder):
    """The settings of a finished run, from the case.cfg that its manifest signs."""
    from .job_files import digest
    from .run_status import ordinary_run_file
    report = read_record(folder/'manifest.json')
    config = folder/'case.cfg'
    if (not report or report.get('version') != '8.6.0' or report.get('mode') != 'direct'
            or ordinary_run_file(config) is None
            or (report.get('sha256') or {}).get('case.cfg') != digest(config)):
        raise ValueError('The steady result does not come from an unchanged SU2 8.6.0 run of this project.')
    out = {}
    for line in config.read_text(encoding='utf-8-sig').splitlines():
        key, found, value = line.partition('%')[0].partition('=')
        if found:
            out[key.strip().upper()] = value.strip().strip('()').strip()
    return out


def _steady_problem(window):
    """Reason text, or (restart file, input folder, levels)."""
    from core.source_store import digest_of
    from .inlet import SOLVERS
    from .package_checks import LEVELS
    case, job = window.su2_document.session.case, window.su2_job

    def get(key):
        return case.get(key).value
    if case.zone_scopes():
        return 'A case with several zones needs its own start files for each zone. Prepare them outside this command.'
    if not get('TIME_DOMAIN'):
        return 'Set TIME_DOMAIN= YES first. A steady case continues with run.continue.'
    levels = LEVELS.get(get('TIME_MARCHING'))
    if get('SOLVER') not in SOLVERS or get('MATH_PROBLEM') != 'DIRECT' or levels is None:
        return 'This applies to direct finite-volume flow cases with TIME_STEPPING or dual time stepping.'
    if get('GRID_MOVEMENT') not in (None, 'NONE') or get('SURFACE_MOVEMENT') or get('DEFORM_MESH'):
        return 'A moving mesh also reads grid velocities, which a steady restart does not hold.'
    if get('FIXED_CL_MODE'):
        return 'FIXED_CL_MODE reads a metadata file for each time step (CEulerSolver.cpp 83-109).'
    if int(get('TIME_ITER')) <= levels:
        return f'Set TIME_ITER above {levels}. It must be larger than RESTART_ITER (CConfig.cpp 4164).'
    restart = job.last
    if restart is None or not Path(restart).is_file():
        return 'No finished steady result is available in this project.'
    raw = getattr(window, 'su2_raw_mesh', None)
    if raw is None or job.last_mesh_hash != digest_of(raw):
        return 'The steady result belongs to another mesh than the loaded one.'
    restart = Path(restart)
    if not restart.resolve().is_relative_to(_project_folder(window)/'SU2Runs'):
        return 'The steady result is not in the SU2Runs folder of the open project.'
    if restart.suffix not in ('.dat', '.csv'):
        return 'The steady result is not an SU2 restart file.'
    values = _run_values(Path(job.restart_folder or restart.parent))
    if values.get('TIME_DOMAIN', 'NO').upper() == 'YES':
        return 'The last result is not steady.'
    for key in ('SOLVER', 'KIND_TURB_MODEL', 'KIND_SCALAR_MODEL', 'KIND_TRANS_MODEL'):
        if key in values and values[key].upper() != str(get(key) or 'NONE').upper():
            return f'{key} was {values[key]} in the steady run and is {get(key)} now. The restart fields would not match.'
    root = _project_folder(window)
    from .input_folder import folder as input_folder
    folder = input_folder(window)
    if folder is None:
        return 'This case has no input folder. Save the case in the project first.'
    folder = folder.resolve()
    if not folder.is_dir() or not folder.is_relative_to(root) or folder.is_relative_to(root/'SU2Runs'):
        return ('The case input folder is outside the open project, so nothing is written there. Save the case in the '
                f'project, or copy {restart.name} yourself.')
    return restart, folder, levels


def _steady_plan(window):
    does = ('Copies the last steady restart beside the case under the time-step names that SU2 reads and sets the '
            'restart options. No run folder is moved or deleted. The configured TIME_ITER includes the RESTART_ITER '
            'steps that count as done.')
    try:
        found = _steady_problem(window)
    except ValueError as exc:
        found = str(exc)
    if isinstance(found, str):
        return dict(applies=False, reason=found, source=None, files=[], settings={}, does=does)
    restart, folder, levels = found
    stem, number = 'steady_initial', 1
    while any(os.path.lexists(folder/f'{stem}_{i:05d}{restart.suffix}') for i in range(levels)):
        number += 1
        stem = f'steady_initial{number}'
    root = _project_folder(window)
    return dict(applies=True, reason='', source=restart.resolve().relative_to(root).as_posix(),
                files=[(folder/f'{stem}_{i:05d}{restart.suffix}').relative_to(root).as_posix() for i in range(levels)],
                settings=dict(RESTART_SOL=True, RESTART_ITER=levels, SOLUTION_FILENAME=stem,
                              READ_BINARY_RESTART=restart.suffix == '.dat'), does=does)


def _steady_apply(window, confirm):
    from .job_files import digest
    confirmed(confirm, 'copy the steady result and set the restart options')
    idle(window)
    plan = _steady_plan(window)
    if not plan['applies']:
        raise ValueError(plan['reason'])
    root = _project_folder(window)
    source, made = root/plan['source'], []
    expected = digest(source)
    try:
        for name in plan['files']:
            target = root/name
            with source.open('rb') as reader, target.open('xb') as writer:
                made.append(target)
                shutil.copyfileobj(reader, writer)
            if digest(target) != expected:
                raise ValueError('The steady result changed while it was copied.')
        window.su2_document.session.apply_fields(
            [dict(key=key, value=value) for key, value in plan['settings'].items()])
    except Exception:
        for target in made:          # only files created above
            target.unlink(missing_ok=True)
        raise
    return dict(moved=False, history=None, source=plan['source'], files=plan['files'], settings=plan['settings'])


# ------------------------------------------------------------------ registration
def commands(window):
    @described('boolean', 'True when the open project is a temporary one that was never saved.')
    def is_temp():
        _project_folder(window)
        return bool(window._project.isTempProject)

    @described(['string', 'null'], 'Name of the batch case whose result is shown. Null for the open case itself.')
    def case_name():
        from .desktop_batch import loaded_case
        _project_folder(window)
        return loaded_case(window)

    @described('array', 'Graphic kinds with label, tabs, options, available and cause.',
               carrier_ctx=dict(type='boolean', description='False lists the kinds without checking the loaded result.'))
    def graphic_kinds(carrier_ctx=True):
        return _kinds(window, carrier_ctx)

    @described('object', 'The time now shown. The time stored in the graphic is unchanged.', graphic_id=ID,
               time=dict(type='any', nullable=True, schema={'oneOf': [{'type': 'number'}, {'type': 'string'},
                                                                      {'type': 'null'}]},
                         description='A loaded time in seconds, or latest.'))
    async def set_time(graphic_id, time):
        _page(window, {})
        key = _frame(window, time)
        result = plain(await _call('results.graphics.set_time', dict(graphic_id=graphic_id, time=key)))
        return dict(graphic_id=graphic_id, time=key, note=result.get('note') or '')

    @described('object', 'Minimum and maximum of the graphic field in the shown unit, the unit, unit_factor (shown '
               'value = stored value x factor, as for the contour), the times used and a note. unit is null when '
               'none is known.', graphic_id=ID,
               mode=dict(type='string', choices=['current', 'all_times'],
                         description='current reads the shown surfaces. all_times reads every loaded frame.'))
    async def value_range(graphic_id, mode='current'):
        _page(window, {})
        return await _value_range(window, graphic_id, mode)

    @described('array', 'Plot kinds with label, description, defaults and option schema. unavailable names option '
               'values that SU2 cannot supply.')
    def plot_kinds():
        return _plot_kinds()

    @described('object', 'ok, errors, warnings and the completed options. Nothing is stored.',
               kind=dict(type='string', choices=['line', 'curve', 'wall', 'time', 'fft', 'hist', 'scatter', 'xy',
                                                 'history', 'histogram'], description='Plot kind.'),
               options=dict(type='object', nullable=True, description='Plot options. Null checks the defaults.'))
    def plot_validate(kind, options=None):
        return _validate_plot(window, kind, options)

    @described('array', 'Quantities of the loaded SU2 result that a plot can use. unit is null because SU2 files '
               'record none.', region=REGION,
               time=dict(type='any', nullable=True, schema={'oneOf': [{'type': 'number'}, {'type': 'string'},
                                                                      {'type': 'null'}]},
                         description='A loaded time in seconds, or latest.'))
    def series_options(region='', time='latest'):
        return _series_options(window, region, time)

    @described('object', 'ok, errors and the file name, format, frame count and size estimate. Nothing is recorded.',
               spec=dict(type='object', description='Recording options: path (a new file name in the project media '
                         'folder ending in .mp4, .gif or .png), fps, scale, quality, bitrate, loop, offscreen, '
                         'includeLegend, includeAnnotations, graphic, times and frames.'))
    async def validate_video(spec):
        return await _validate_video(window, spec)

    @described('object', 'The new file in the project media folder, its size in bytes and the number of rows.',
               path=dict(type='string', description='New .csv file name without a folder. Existing files are kept.'),
               region=REGION,
               non_orth=dict(type='number', description='Internal face angle threshold in degrees.'),
               skew=dict(type='number', description='Skewness threshold.'))
    async def export_quality(path, region='', non_orth=70., skew=4.):
        return await _export_quality(window, path, region, non_orth, skew)

    @described('object', 'The editor inputs now kept for the surface.',
               id=dict(type='string', description='Surface UUID.'),
               prefs=dict(type='object', description='All editor inputs of the surface. Replaces what was kept.'),
               confirm=CONFIRM)
    async def prefs_set(id, prefs, confirm=False):
        confirmed(confirm, 'replace the kept editor inputs')
        _store(window, {})
        return plain(await _call('results.surfaces.prefs_set', dict(id=id, prefs=prefs)))

    @described('object', 'changed and uuid. An unchanged definition is not written.',
               kind=dict(type='string', description='Kind of the saved definition.'),
               uuid=dict(type='string', description='Definition ID from reports.quantity.list.'),
               options=dict(type='object', description='All options. An option left out returns to its default.'),
               confirm=CONFIRM)
    def save_definition(kind, uuid, options, confirm=False):
        confirmed(confirm, 'replace the options of this definition')
        return _save_definition(window, kind, uuid, options)

    @described('object', 'Text of the current SU2 run log with next_offset, size, eof, identity and restarted. path '
               'is relative to the project.',
               stream=dict(type='string', choices=['stdout'], description='SU2Flow keeps output and errors in one log.'),
               offset=dict(type='integer', description='Byte position to read from. Pass the last next_offset.'),
               max_bytes=dict(type='integer', description='Read at most this many bytes, 1 to 1048576.'),
               identity=dict(type='string', nullable=True, description='identity of the last read.'),
               whole_lines=dict(type='boolean', description='Stop after the last complete line.'))
    async def read_log(stream='stdout', offset=0, max_bytes=65536, identity=None, whole_lines=True):
        return await _read_log(window, stream=stream, offset=offset, max_bytes=max_bytes, identity=identity,
                               whole_lines=whole_lines)

    @described('object', 'path of the opened folder and opened_with.', confirm=CONFIRM)
    def open_folder(confirm=False):
        from su2flow_ui.commands.case_tools import rules
        confirmed(confirm, 'open the project folder in the file browser')
        folder = _project_folder(window)
        try:
            return dict(path=str(folder), opened_with=rules.open_folder(folder))
        except OSError as exc:
            raise ValueError(f'The file browser could not be opened. {exc}') from exc

    @described('object', 'Where SU2 runs. stored is true when a value was saved in the settings. Else the environment '
                         'variables count, then the defaults.')
    def environment():
        return _environment()

    @described('object', 'Where SU2 runs from now on.',
               values=dict(type='object', nullable=False, description='distribution and bin_dir. A value left out goes back to the '
                                                      'environment variable or the default.'), confirm=CONFIRM)
    def set_environment(values, confirm=False):
        confirmed(confirm, 'save the solver environment')
        return _save_environment(values)

    @described('object', 'ok, checked, version, tools, mpirun, mlpcpp and problems. ok is null without confirm.',
               values=dict(type='object', nullable=True,
                           description='distribution and bin_dir to check instead of those in use. Not stored.'),
               confirm=dict(type='boolean', description='True starts SU2_CFD --help, and WSL on Windows.'))
    async def validate_environment(values=None, confirm=False):
        return await _validate_environment(values, confirm)

    @described('object', 'How SU2 starts from a result on another mesh, its limits and the current restart options.',
               region=REGION)
    def map_get(region=''):
        return _map_get(window, region)

    @described('object', 'applies, reason, source, files, settings and does. Paths are relative to the project.')
    def steady_plan():
        _store(window, {})
        return _steady_plan(window)

    @described('object', 'The copied files and the restart options that were set.', confirm=CONFIRM)
    def steady_apply(confirm=False):
        _store(window, {})
        return _steady_apply(window, confirm)

    return {
        'project.is_temp': is_temp, 'case.name': case_name,
        'results.graphics.kinds': graphic_kinds, 'results.graphics.set_time': set_time,
        'results.graphics.value_range': value_range,
        'results.plots.kinds': plot_kinds, 'results.plots.validate': plot_validate,
        'results.plots.series_options': series_options,
        'results.media.validate_video': validate_video, 'mesh.quality.export': export_quality,
        'results.surfaces.prefs_set': prefs_set, 'workspace.quantities.definition.save': save_definition,
        'monitoring.log.read': read_log, 'case_tools.folder.open': open_folder,
        'app_settings.solver_environment.get': environment,
        'app_settings.solver_environment.set': set_environment,
        'app_settings.solver_environment.validate': validate_environment,
        'initialization.restart_interpolation.get': map_get,
        'general.steady_result.plan': steady_plan, 'general.steady_result.to_initial': steady_apply}
