"""Remove recorded SU2 output of finished runs in the open project.

A file is listed only when the run's manifest and the case.cfg it seals name it as
output. Inputs, control records, logs and unknown files are never listed. Nothing
outside <project>/SU2Runs is read or removed, and links are refused.
"""
import asyncio
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re

from core.source_store import digest_of

from .output_names import _FORMATS, restart_stem
from .run_control import CONFIRM, confirmed, described, idle, read_record, runs_folder
from .run_status import ordinary_run_file
from .staging import portable

CONTROL = {'manifest.json', 'case.cfg', 'run_su2.py', 'console.log', 'cancel.request', 'run-status.json',
           'flow-checkpoint.json', 'boundary.dat'}
POST = {'surface', 'history', 'report'}
LOADED = 'The loaded result comes from this run.'
POINTED = 'Continue, Load latest or the last run of this session uses this run.'
TITLES = {'results': 'run results', 'time_dirs': 'intermediate results', 'post_processing': 'post-processing output'}


class Skip(Exception):
    """This run is left alone, for the reason given."""


@dataclass(frozen=True)
class Item:
    run: str
    path: str           # relative to the run folder, with forward slashes
    kind: str
    size: int
    mtime: int
    series: tuple = ()  # output prefix and type
    index: int = None   # iteration or time index in the name


# ------------------------------------------------------------------ what a run wrote
def _settings(folder, report):
    """Values of the sealed case.cfg, with SU2 defaults for absent keys."""
    path = folder/'case.cfg'
    info = ordinary_run_file(path)
    if info is None or info.st_size > 8*1024*1024:
        raise Skip('Missing or redirected case.cfg.')
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != report['sha256'].get('case.cfg'):
        raise Skip('case.cfg changed after the run was prepared.')
    values = {}
    for line in raw.decode('utf-8-sig').splitlines():
        key, sep, value = line.partition('%')[0].partition('=')
        if sep:
            if key.strip() in values:
                raise Skip('case.cfg sets a key twice.')
            values[key.strip()] = value.strip().strip("'\"")
    return values


def _markers(report, zone):
    check = report.get('boundary_check') or {}
    if zone is not None:
        check = (check.get('zones') or {}).get(f'zone:{zone}') or {}
    names = check.get('markers')
    return {f'{m}.vtu' for m in names if isinstance(m, str)} | {'Internal.vtu'} if isinstance(names, list) else set()


def _writers(folder, report, status):
    """(kind, prefix, extension, index pattern) of every output the run was set up to write."""
    settings = _settings(folder, report)
    mode = report.get('mode')
    exact = lambda kind, name: (kind, *_split(name), '')
    rows = []
    if mode == 'deformation':
        if isinstance(report.get('mesh_output'), str):
            rows.append(exact('mesh', report['mesh_output']))
    elif mode in ('direct', 'adjoint'):
        rows += [exact('sensitivity', name) for name in report.get('sensitivity_outputs') or ()]
        for entry in status.get('propulsion') or ():
            name = entry.get('file') if isinstance(entry, dict) else None
            if isinstance(name, str) and re.fullmatch(r'su2flow_[\w.-]+\.csv', name):
                rows.append(exact('report', name))
        for key, kind in (('zone_restarts', 'restart'), ('zone_volumes', 'volume')):
            for i, name in enumerate(report.get(key) or ()):
                stem = restart_stem(name) if kind == 'restart' else portable(name)
                rows += [(kind, f'{stem}_{i}', ext, '')
                         for ext in (('.dat', '.csv') if kind == 'restart' else ('.vtu', '.vtk'))]
        spec = report.get('zone_multiblock')
        if isinstance(spec, dict):
            rows.append(('volume', portable(spec['prefix']), '.vtm', r'_([0-9]{5,})' if spec.get('step') else ''))
        restart = report.get('restart_output')
        if mode == 'direct' and isinstance(restart, dict) and 'CONFIG_LIST' not in settings:
            rows += _single(report, settings, restart)
    else:
        raise Skip(f'The manifest of a {mode} run does not name its output files.')
    if not rows:
        raise Skip('The manifest of this run does not name its output files.')
    return rows


def _split(name):
    path = PurePosixPath(portable(name))
    return path.with_suffix('').as_posix(), path.suffix


def _single(report, settings, restart):
    # CConfig.cpp 9004: time runs always add _%05d. CConfig.cpp 9028: steady iteration copies add _%06d.
    index = r'_([0-9]{5,})' if report.get('time_domain') else r'(?:_([0-9]{6,}))?'
    rows = [('restart', portable(restart['prefix']), ext, index)
            for ext in restart.get('extensions') or () if ext in ('.dat', '.csv')]
    if isinstance(report.get('history_output'), str):
        rows.append(('history', *_split(report['history_output']), ''))
    outputs = re.findall(r'[A-Z_0-9]+', settings.get('OUTPUT_FILES', 'RESTART, PARAVIEW, SURFACE_PARAVIEW'))
    for name in outputs:
        ext = _FORMATS.get(name.removeprefix('SURFACE_'))
        if name in ('CSV', 'RESTART', 'RESTART_ASCII') or not ext:
            continue
        if name.startswith('SURFACE_') or name == 'STL_ASCII':
            rows.append(('surface', portable(settings.get('SURFACE_FILENAME') or 'surface'), ext, index))
        else:
            rows.append(('volume', portable(settings.get('VOLUME_FILENAME') or 'vol_solution'), ext, index))
    if settings.get('WRT_FORCES_BREAKDOWN') == 'YES':       # CFlowOutput.cpp 2612, always .dat
        stem = portable(settings.get('BREAKDOWN_FILENAME') or 'forces_breakdown.dat').removesuffix('.dat')
        rows.append(('report', stem, '.dat', index))
    return rows


def _real(folder, name):
    """A real subfolder of the run, or None."""
    path = folder/name if name != '.' else folder
    try:
        return path if path.is_dir() and not path.is_symlink() and path.resolve() == path else None
    except OSError:
        return None


def _outputs(folder, report, status):
    listed = {}
    named = [n for key in ('sha256', 'inputs', 'configs') for n in (report.get(key) or ()) if isinstance(n, str)]
    protected = CONTROL | {n.casefold() for n in named}

    def add(path, kind, series, index):
        name = path.relative_to(folder).as_posix()
        info = ordinary_run_file(path)
        if name.casefold() in protected or info is None:
            return False
        listed.setdefault(name, Item(folder.name, name, kind, info.st_size, info.st_mtime_ns, series, index))
        return True

    for kind, prefix, ext, pattern in _writers(folder, report, status):
        base = PurePosixPath(prefix)
        parent = _real(folder, base.parent.as_posix())
        if parent is None:
            continue
        match = re.compile(re.escape(base.name)+pattern+re.escape(ext))
        zones = len(report['boundary_check']['zones']) if ext == '.vtm' and 'zone_multiblock' in report else 0
        for path in sorted(parent.iterdir()):
            found = match.fullmatch(path.name)
            if not found:
                continue
            index = int(found[1]) if found.re.groups and found[1] else None
            if not add(path, kind, (prefix, ext), index) or ext != '.vtm':
                continue
            for zone in range(zones or 1):
                stem = path.with_suffix('').relative_to(folder).as_posix()
                block = _real(folder, f'{stem}/zone_{zone}')
                allowed = _markers(report, zone if zones else None)
                for part in sorted(block.iterdir()) if block else ():
                    if part.name in allowed:
                        add(part, kind, (prefix, ext), index)
    return list(listed.values())


def _run(folder):
    """(report, status, items) of a run that has certainly ended."""
    report = read_record(folder/'manifest.json')
    if report is None or report.get('version') != '8.6.0' or not isinstance(report.get('sha256'), dict):
        raise Skip('No readable manifest.')
    status = read_record(folder/'run-status.json')
    if status is None or type(status.get('exit_code')) is not int:
        raise Skip('No record that this run has ended.')
    if (status.get('diagnostic') or {}).get('code') == 'launcher_exit':
        raise Skip('The launcher ended without a report. The solver may still be active.')
    try:
        return report, status, _outputs(folder, report, status)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RecursionError) as exc:
        raise Skip(f'The output names could not be verified · {exc}') from exc


# ------------------------------------------------------------------ what each action removes
def _recorded_volumes(report, status):
    """Indexed volumes that the saved inventory requires as one complete series."""
    names = set()
    for key, spec in (('fixed_volumes', 'fixed_volumes'), ('motion_volumes', 'motion_series'),
                      ('zone_multiblock', 'zone_multiblock')):
        inventory = status.get(key)
        prefix = (report.get(spec) or {}).get('prefix')
        if isinstance(inventory, dict) and isinstance(prefix, str):
            names.update((PurePosixPath(prefix).parent/name).as_posix() for name in inventory)
    return names


def _intermediate(report, status, items):
    from .transient_restart import _names
    keep = _recorded_volumes(report, status)
    if report.get('checkpoint_spec'):
        try:
            keep.update(_names(report).values())
        except (ValueError, KeyError, TypeError):
            raise Skip('The checkpoint record is not readable.') from None
    series = defaultdict(set)
    for item in items:
        if item.index is not None:
            series[item.kind, item.series].add(item.index)
            if item.path in keep:
                keep.add((item.series, item.index))
    kept = {}
    for (kind, name), indexes in series.items():
        order = sorted(indexes)
        # A second-order time restart needs the last two solutions.
        kept[kind, name] = {order[0], *order[-2 if kind == 'restart' else -1:]}
    return [item for item in items if item.index is not None and item.index not in kept[item.kind, item.series]
            and (item.series, item.index) not in keep]


def select(action, report, status, items):
    if action == 'time_dirs':
        return _intermediate(report, status, items)
    if action == 'post_processing':
        return [item for item in items if item.kind in POST]
    return items


# ------------------------------------------------------------------ the loaded result
def loaded_sources(solution):
    """Every private copy that the displayed result holds, at any depth."""
    found, todo = [], [solution]
    while todo:
        value = todo.pop()
        if isinstance(value, (bytes, bytearray)) or hasattr(value, 'digest'):
            found.append(value)
        elif isinstance(value, dict):
            todo.extend(value.values())
        elif isinstance(value, (tuple, list)):
            todo.extend(value)
    return found


def _loaded_runs(folder_items, solution, digest):
    """Runs that hold a file of the loaded result. None when it cannot be matched to any."""
    sources = {(len(raw), digest_of(raw)) for raw in loaded_sources(solution)}
    sizes = {size for size, _ in sources}
    return {folder.name for folder, items in folder_items if any(
        item.size in sizes and (item.size, digest(folder/item.path)) in sources for item in items)} or None


def scan(base, action, solution=None, pointed=()):
    """Worker thread. Reads only. ``pointed`` are runs the job refers to for Load latest and Continue."""
    from .job_files import digest
    rows, skipped = [], []
    if base.is_dir():
        for folder in sorted(base.iterdir()):
            if folder.is_symlink() or not folder.is_dir() or folder.resolve() != folder:
                skipped.append(dict(run=folder.name, reason='Not a real run folder.'))
                continue
            try:
                rows.append((folder, *_run(folder)))
            except Skip as exc:
                skipped.append(dict(run=folder.name, reason=str(exc)))
    protected = {folder.name: POINTED
                 for folder, *_ in rows if folder.name in pointed}
    if solution is not None:
        matched = _loaded_runs([(folder, items) for folder, _, _, items in rows], solution, digest)
        for folder, *_ in rows:
            if matched is None:
                protected[folder.name] = ('The loaded result could not be matched to a run, so every run is kept. '
                                          'Load its mesh again to clear the result.')
            elif folder.name in matched:
                protected[folder.name] = LOADED
    files, kept = [], {}
    for folder, report, status, items in rows:
        if folder.name in protected:
            skipped.append(dict(run=folder.name, reason=protected[folder.name]))
            continue
        try:
            chosen = select(action, report, status, items)
        except Skip as exc:
            skipped.append(dict(run=folder.name, reason=str(exc)))
            continue
        files.extend(chosen)
        if action == 'time_dirs' and chosen:
            gone = set(chosen)
            kept[folder.name] = sorted({i.index for i in items if i.index is not None and i not in gone})
    return files, skipped, kept


def plan_id(action, files):
    text = json.dumps([action, [(i.run, i.path, i.size, i.mtime) for i in files]])
    return sha256(text.encode('utf8')).hexdigest()[:32]


def _pointed(job):
    """Runs behind Continue and Load latest, with a loaded result or without."""
    names = {p.name for p in (job.folder, job.restart_folder) if p is not None}
    if job.last is not None:
        names.add(job.last.parent.name)
    names.update(row[0].name for row in (job.series_last, job.volume_last, job.zone_last, getattr(job, 'time_last', None)) if row)
    # Continue gets this checkpoint as soon as its files are verified.
    names.update(row['folder'] for row in getattr(job, 'discovery', ()) if row.get('state') == 'Checking')
    return names


def _idle(window):
    idle(window)
    batch = getattr(window, 'su2_batch', None)
    if batch is not None and batch.active:      # it holds the runs of Continue until it ends
        raise ValueError('A batch is running. Clean the runs after it ends.')


async def make_plan(window, action):
    _idle(window)
    base = runs_folder()
    solution = getattr(window, 'su2_solution', None)
    pointed = _pointed(window.su2_job)
    files, skipped, kept = await asyncio.to_thread(scan, base, action, solution, pointed)
    if (getattr(window, 'su2_solution', None) is not solution or runs_folder() != base
            or _pointed(window.su2_job) != pointed):
        raise ValueError('The loaded result, the runs or the project changed. Request a new plan.')
    _idle(window)
    return base, files, skipped, kept


def payload(action, files, skipped, kept):
    out = dict(plan=plan_id(action, files), count=len(files), bytes=sum(i.size for i in files),
               files=[dict(run=i.run, path=i.path, kind=i.kind, bytes=i.size) for i in files], skipped=skipped)
    if action == 'time_dirs':
        out.update(kept_steps=kept)
    return out


def _unlink(base, item):
    folder = base/item.run
    path = folder/item.path
    if folder.is_symlink() or folder.resolve() != folder or not path.is_relative_to(folder):
        raise OSError('The run folder is redirected.')
    info = ordinary_run_file(path)
    if info is None or (info.st_size, info.st_mtime_ns) != (item.size, item.mtime):
        raise OSError('The file changed after the plan was made.')
    path.unlink()


def _drop_empty(base, item):
    """Folders of a multiblock file, once nothing is left in them."""
    stop = base/item.run
    folder = (stop/item.path).parent
    if item.series[1:] != ('.vtm',) or not re.fullmatch(r'zone_[0-9]+', folder.name):
        return
    for path in (folder, folder.parent):
        if path == stop or path.is_symlink() or path.resolve() != path:
            return
        try:
            path.rmdir()        # refuses a folder that still holds anything
        except OSError:
            return


def remove(window, base, files):
    """On the window thread, so that no run, import or project change can start in between."""
    removed, size, failed = 0, 0, []
    for item in files:
        try:
            _unlink(base, item)
        except OSError as exc:
            failed.append(dict(run=item.run, path=item.path, reason=str(exc)[:300]))
            continue
        removed += 1
        size += item.size
    for item in files:
        _drop_empty(base, item)
    if removed:
        _mark_changed()
        window.su2_job.discover()
        window.su2_job.refresh()
    return dict(removed=removed, bytes=size, failed=failed)


def _mark_changed():
    from su2flow_ui.coredb.project import Project
    if Project.loaded():
        Project.fileDB()._modifiedAfterSaved = True


async def clean(window, action, plan):
    base, files, skipped, _ = await make_plan(window, action)
    if not files:
        raise ValueError('There is nothing to remove. Request the plan for the reasons.')
    if plan != plan_id(action, files):
        raise ValueError('The files differ from that plan. Request a new plan and review it.')
    return dict(remove(window, base, files), skipped=skipped)


# ------------------------------------------------------------------ Case Tools menu
def size_text(size):
    for unit in ('bytes', 'KB', 'MB', 'GB'):
        if size < 1000 or unit == 'GB':
            return f'{size:.0f} {unit}' if unit == 'bytes' else f'{size:.1f} {unit}'
        size /= 1000


def nothing_to_remove(skipped):
    """The main text when a plan is empty: the true reason, not only in the details."""
    reasons = {row['reason'] for row in skipped}
    if LOADED in reasons:
        return 'The newest result is loaded and is kept. Close it to remove it.'
    if POINTED in reasons:
        return 'The newest run is kept, because Continue and Load latest use it.'
    return 'No finished run of this project has files to remove here.'


async def ask(window, action):
    from PySide6.QtWidgets import QMessageBox
    title = 'Clean '+TITLES[action]
    try:
        _, files, skipped, _ = await make_plan(window, action)
        reasons = '\n'.join(f"{row['run']} · {row['reason']}" for row in skipped)
        box = QMessageBox(window)
        box.setWindowTitle(title)
        if not files:
            box.setText(nothing_to_remove(skipped))
            box.setDetailedText(reasons)
            box.exec()
            return
        runs = len({i.run for i in files})
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f'Delete {len(files)} output files of {runs} run{"s" if runs > 1 else ""}, '
                    f'{size_text(sum(i.size for i in files))}? This cannot be undone.')
        box.setInformativeText('Inputs and logs are kept, and so are the runs of the loaded result, '
                               'Continue and Load latest.')
        box.setDetailedText('\n'.join(f'{i.run}/{i.path}' for i in files)
                            + ('\n\nKept runs\n'+reasons if reasons else ''))
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        result = await clean(window, action, plan_id(action, files))
        text = f"Removed {result['removed']} files, {size_text(result['bytes'])}."
        if result['failed']:
            QMessageBox.warning(window, title, text+f" {len(result['failed'])} files could not be removed.\n"
                                + '\n'.join(f"{r['run']}/{r['path']} · {r['reason']}" for r in result['failed'][:10]))
        window.statusBar().showMessage(text, 5000)
    except (ValueError, OSError) as exc:
        from .boundary_names import shown
        QMessageBox.warning(window, title, shown(exc))


def commands(window):
    out = {}
    for name, verb, action in (('case', 'delete_results', 'results'),
                               ('case_tools.time_dirs', 'clean', 'time_dirs'),
                               ('case_tools.post_processing', 'clean', 'post_processing')):
        def pair(action=action):
            @described('object', 'Exact files with sizes, runs left alone with the reason, and the plan id. '
                       'Nothing is removed.')
            async def plan():
                _, files, skipped, kept = await make_plan(window, action)
                return payload(action, files, skipped, kept)

            @described('object', 'Number and bytes removed, and files that could not be removed.',
                       plan=dict(type='string', nullable=False,
                                 description='The plan id. It is refused when any listed file has changed.'),
                       confirm=dict(CONFIRM, description=f'Set true to delete the {TITLES[action]} in the plan. '
                                                         'This cannot be undone.'))
            async def act(plan, confirm=False):
                confirmed(confirm, f'delete the {TITLES[action]} in the plan')
                return await clean(window, action, plan)
            return plan, act
        plan, act = pair()
        out[f'{name}.delete_results.plan' if action == 'results' else f'{name}.plan'] = plan
        out[f'{name}.{verb}'] = act
    return out
