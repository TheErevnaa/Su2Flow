"""The direct run that an adjoint run starts from.

SU2 reads the flow solution of an adjoint under the name in SOLUTION_FILENAME, but a direct run writes it under
RESTART_FILENAME into its own folder. This module finds a finished direct run with the same mesh and solver, compares
its settings, and hands its files over under the names that SU2 opens. Run folders are only read.
"""
from functools import lru_cache
from pathlib import Path
import re

from . import package_checks, run_discovery
from .job_files import digest, is_output, matching_zones
from .staging import portable

FILES = 'input_folder'          # start_from: take the files of the case input folder
LIMIT = 20                      # runs that are looked at, the newest first
HELP = ('Direct run whose solution an adjoint run starts from: the name of its run folder, input_folder for solution files '
        'that lie in the case input folder, or the full path of one solution file. Null takes the newest finished direct '
        'run with the same mesh and solver, first one with the same settings.')
# Settings that do not change the flow a converged direct run stands for: names of files, output, iteration counts,
# solution controls, and everything that belongs to the adjoint, the design or the mesh deformation.
OTHER = re.compile(r'''(?:
    (?:MESH|MESH_OUT|MULTIPOINT_MESH|SOLUTION|RESTART|VOLUME|SURFACE|CONV|BREAKDOWN|GRAD_OBJFUNC|VALUE_OBJFUNC|HESS_OBJFUNC)_FILENAME
  | (?:OPT|DV|DEFINITION|FFD|DEFORM|GEO|WRT|HISTORY|SCREEN|MULTIPOINT|TOPOL|WINDOW|CFL|LINEAR_SOLVER|MG|MULTIGRID
       |OBJECTIVE|GRADIENT|OUTPUT|VOLUME_OUTPUT|READ_BINARY|TABULAR|CONV_(?!NUM)|DISCARD|QUASI|RESTART_|FROZEN_(?:LIMITER|VISC)
       |MARKER_(?:MONITORING|PLOTTING|DESIGNING|ANALYZE)|CUSTOM_O|LOW_MACH_PREC)\w*
  | \w*(?:ADJ|SENS|_DISC$)\w* | (?:EXT_|INNER_|OUTER_|TIME_)?ITER | ITER_AVERAGE_OBJ | MAX_TIME | MATH_PROBLEM | CONFIG_LIST
  | MESH_FORMAT | MESH_OUT_FORMAT | NUMBER_PART | NZONES | CONSOLE | COMM_LEVEL | SYSTEM_MEASUREMENTS | \w+_OUTPUT
)''', re.X)


@lru_cache(maxsize=2*LIMIT)
def _settings(path, _stamp):
    from .model import Session
    session = Session()
    session.open(path)
    return session.case


def settings(folder):
    path = folder/'case.cfg'
    return _settings(str(path), path.stat().st_mtime_ns)


def wanted(case):
    """[(name that SU2 opens, scope, what follows the stem)] of the flow solution, or [] when it is not known."""
    rows = []
    for scope in case.zone_scopes() or ['master']:
        known = package_checks._solution(case, scope)
        if known is None:
            return []
        rows += [(name, scope, name.removeprefix(known[0])) for name in package_checks.primal_names(case, scope)]
    if case.get('FIXED_CL_MODE').value and not case.zone_scopes() and rows:
        # CEulerSolver.cpp 82-105: the angle of attack that the direct run found stands in this small file.
        last = re.search(r'_\d{5,}(?=\.)', rows[-1][2])
        rows.append((f"flow{last[0] if last else ''}.meta", None, ''))
    return rows


def files(folder, report, rows):
    """{name that SU2 opens: file of the run}. ValueError names the first file that the run does not have."""
    case, found = settings(folder), {}
    for name, scope, tail in rows:
        if scope is None:
            path = folder/name
            if is_output(folder, report, path):
                found[name] = path
            continue
        known = package_checks._solution(case, scope, 'RESTART_FILENAME')
        if known is None:
            raise ValueError(f'The names of the results of run {folder.name} are not known.')
        path = folder/(known[0]+tail)
        if not is_output(folder, report, path):
            raise ValueError(f'Run {folder.name} has not saved {path.name}.')
        found[name] = path
    return found


def differences(session, folder):
    """Settings of the flow that are not those of the run, in words."""
    new, old, found = session.case, settings(folder), []

    def text(case, key, scope):
        value = case.get(key, scope)
        return str(value.raw if value.raw not in (None, '') else value.value)
    for scope in new.scopes():
        for key in sorted({*new.keys(scope), *old.keys(scope)}):
            if OTHER.fullmatch(key) or not session.schema.has(key):
                continue
            if new.get(key, scope).value != old.get(key, scope).value:
                where = scope+' · ' if scope != 'master' else ''
                label = session.schema.get(key).label
                found.append(f"{where}{f'{label} ({key})' if label else key} is {text(new, key, scope)} here "
                             f'and {text(old, key, scope)} in the run')
    return found


def same_mesh(report, raw, sha):
    if report.get('boundary_check', {}).get('zones') and raw is not None:
        return matching_zones(report, raw)
    mesh = report.get('mesh')
    return bool(sha) and sha in (report.get('sha256', {}).get(mesh), report.get('source_sha256', {}).get(mesh))


def usable(session, project, raw, sha):
    """([(folder, files, differences)], the first reason why a matching run cannot be used). The newest run comes first."""
    base = Path(project)/'SU2Runs' if project else None
    if base is None or not base.is_dir() or base.is_symlink():
        return [], ''
    case = session.case
    rows, found, reason = wanted(case), [], ''
    if not rows:
        return [], ''
    solvers = [case.get('SOLVER', scope).value for scope in case.scopes()]
    seen = 0
    for folder, info, report in run_discovery.attempts(base.resolve()):
        if info['state'] != 'Finished' or report is None or not same_mesh(report, raw, sha):
            continue
        seen += 1
        if seen > LIMIT:
            break
        try:
            old = settings(folder)
            if [old.get('SOLVER', scope).value for scope in old.scopes()] != solvers:
                continue
            found.append((folder, files(folder, report, rows), differences(session, folder)))
        except (ValueError, OSError, KeyError) as exc:
            reason = reason or str(exc)
    return found, reason


def attach(report, session, project, raw=None, sha=None, start_from=None, folder=None):
    """Choose the solution for an adjoint run. Returns {name: file} and records the choice in report['primal'].

    ``folder`` is an input folder that was selected for this very run. Its own solution files go first when nothing
    else was asked for."""
    if report['mode'] != 'adjoint':
        if start_from is not None:
            raise ValueError('Only an adjoint run starts from the solution of a direct run.')
        return {}
    try:
        rows = wanted(session.case)
    except ValueError:                      # prepare has named the wrong setting
        return {}
    names = [name for name, scope, _ in rows if scope is not None]
    found, reason = usable(session, project, raw, sha)
    said = dict(run=None, files={}, differences=[], choices=[row[0].name for row in found], reason=reason)
    report['primal'] = said
    if not names or start_from == FILES:
        return {}
    if start_from is not None and Path(start_from).is_absolute():
        path = Path(start_from)
        if not path.is_file():
            raise ValueError(f'No file {path}.')
        if len(names) != 1:
            raise ValueError(f'This adjoint reads {len(names)} solution files. Choose a run or put the files into the input folder.')
        if path.suffix.lower() != Path(names[0]).suffix:
            raise ValueError(f'The solver reads a {Path(names[0]).suffix} file here (READ_BINARY_RESTART). {path.name} is another kind.')
        said['files'] = {names[0]: str(path)}
        report['warnings'].append(f'Starts from the file {path}. SU2Flow cannot compare the settings of its run.')
        return {names[0]: path.resolve()}
    if start_from is None:
        if folder is not None and all((Path(folder)/name).is_file() for name in names):
            report['warnings'].append(f'Starts from the solution files in {folder}.')
            return {}
        chosen = next((row for row in found if not row[2]), found[0] if found else None)
        if chosen is None:
            report['warnings'].append(f"{reason or 'No finished direct run has the same mesh and solver.'} SU2Flow looks for "
                                      f"{names[0]+(' and the other time steps' if len(names) > 1 else '')} in the case input folder.")
            return {}
    else:
        chosen = next((row for row in found if row[0].name == portable(start_from)), None)
        if chosen is None:
            raise ValueError(f'The adjoint cannot start from run {start_from}. '
                             +(reason or 'It needs a finished direct run with the same mesh and solver.'))
    run, paths, other = chosen
    said.update(run=run.name, files={name: path.name for name, path in paths.items()}, differences=other)
    for name in paths:
        report['inputs'].setdefault(name, [f'direct run {run.name}'])
    if other:
        report['warnings'].append(f'The settings differ from run {run.name}. The gradient then belongs to neither flow. '
                                  f"Repeat the direct run or choose another one. {'. '.join(other)}.")
    return paths


def mesh_file(case, name, source, chosen, project=None):
    """The mesh that the run will take. None while it is missing or several files have its name."""
    from . import input_folder
    found = input_folder.candidates(case, name, source, chosen, project) if name else []
    return found[0] if len(found) == 1 else None


def mesh_digest(raw, path=None):
    from core.source_store import digest_of
    if raw is not None:
        return digest_of(raw)
    return digest(path) if path is not None and path.is_file() else None
