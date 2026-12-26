"""Times of the result files in a run folder.

SU2 8.6.0 numbers the files of a time-dependent run with TIME_ITER, also after a restart, and counts the
time as TIME_ITER * TIME_STEP. The files in the folder therefore say which times there are. The
configuration of the run only turns their number into seconds.
"""
from decimal import Decimal
import json
from pathlib import Path
import re
import struct

from .series import time_key, timeline

# Marks of runs from before 1.0.0. Some still choose the title and Continue.
OLD = ('heat_step', 'inlet_step', 'flow_step', 'wrapper_step')


def plan(case):
    """The time step of a direct run, and the files of each zone. None when the files alone give no time."""
    from .motion_inputs import moves
    from .staging import portable
    if not case.get('TIME_DOMAIN').value or case.get('TIME_MARCHING').value == 'HARMONIC_BALANCE':
        return None
    step = case.get('TIME_STEP').value
    if float(case.get('UNST_CFL_NUMBER').value or 0) or not step or not float(step) > 0:
        return None         # SU2 calculates the step, so the number of a file gives no time
    out = dict(step=str(float(step)))
    scopes = case.zone_scopes()
    if scopes:
        moving = any(case.get('DEFORM_MESH', s).value or moves(case, s) for s in scopes)
        key, name = ('VOLUME_FILENAME', 'vol_solution') if moving else ('RESTART_FILENAME', 'restart')
        out['zones'] = dict(moving=moving, names=[portable(case.get(key, s).value or name) for s in scopes])
    elif moves(case):
        return None         # a restart holds the moved points only, its volumes are found by motion_frames
    return out


def of_run(folder, report):
    """plan() of a run. Runs that recorded nothing are read from the configuration in their folder."""
    step = next((report[k] for k in OLD if report.get(k)), None)
    if step:
        return dict(step=step)
    if report.get('time_frames'):
        return report['time_frames']
    if report.get('mode') != 'direct' or not report.get('time_domain') or 'case.cfg' not in report.get('sha256', {}):
        return None
    from .run_volumes import run_case
    return plan(run_case(folder, report))


def step_of(report_plan):
    step = Decimal(time_key(report_plan['step']))
    if step <= 0:
        raise ValueError('Invalid fixed time step.')
    return step


def ended_well(folder):
    try:
        record = json.loads((folder/'run-status.json').read_text(encoding='utf8'))
        return not record.get('exit_code') and not record.get('cancelled')
    except FileNotFoundError:
        return True         # nothing says that it was cut off
    except (OSError, ValueError, AttributeError):
        return False


def complete(path, before=None):
    """False for a file that SU2 had not finished when it was stopped. ``before`` is the file of an earlier time."""
    with path.open('rb') as stream:
        head = stream.read(256)
        stream.seek(max(0, path.stat().st_size-64))
        tail = stream.read()
    if len(head) >= 20 and head[:4] == struct.pack('<i', 535532):
        _, width, points, precision, _ = struct.unpack('<5i', head[:20])
        return path.stat().st_size >= 20+33*width+(4 if precision == 4 else 8)*width*points
    if path.suffix == '.vtu':
        return b'</VTKFile>' in tail
    if path.suffix == '.vtk' and b'\nBINARY' in head:
        return before is None or path.stat().st_size == before.stat().st_size
    if path.suffix in ('.csv', '.dat', '.vtk'):
        return tail.endswith(b'\n') and (before is None or _lines(path) == _lines(before))
    return True


def _lines(path):
    with path.open('rb') as stream:
        return sum(part.count(b'\n') for part in iter(lambda: stream.read(1024*1024), b''))


def finished(folder, rows):
    """The rows [(time, path)] without a last file that was cut off when the run ended."""
    rows = sorted(rows, key=lambda row: Decimal(str(row[0])))
    if rows and not ended_well(folder) and not complete(rows[-1][1], rows[-2][1] if len(rows) > 1 else None):
        rows.pop()
    return rows


def zone_frames(folder, report):
    """[(time, {zone: path})] of a run with zones, for the times that every zone has."""
    from .job_files import is_output
    from .output_names import restart_stem
    found = of_run(folder, report)
    spec = (found or {}).get('zones')
    if not spec:
        return []
    step = step_of(found)
    frames = {}
    for i, name in enumerate(spec['names']):
        base = folder/(name if spec['moving'] else restart_stem(name))
        if not base.parent.is_dir() or not base.parent.resolve().is_relative_to(folder.resolve()):
            return []
        pattern = re.compile(re.escape(base.name)+rf'_{i}_([0-9]{{5,}})')
        for suffix in ('.vtu', '.vtk') if spec['moving'] else ('.dat', '.csv'):
            rows = [(step*int(match[1]), path) for path in base.parent.iterdir()
                    if path.suffix == suffix and (match := pattern.fullmatch(path.stem)) and is_output(folder, report, path)]
            if rows:
                for time, path in finished(folder, rows):
                    frames.setdefault(time, {})[f'zone{i}'] = path
                break
    rows = [(time, paths) for time, paths in frames.items() if len(paths) == len(spec['names'])]
    return timeline(rows) if rows else []


def interval(path):
    """The time step of the run whose folder holds this file, as text, or ''."""
    for folder in list(Path(path).resolve().parents)[:3]:
        if (folder/'case.cfg').is_file():
            break
    else:
        return ''
    try:
        from .model import Session
        session = Session()
        session.open(folder/'case.cfg')
        found = plan(session.case)
        return time_key(found['step']) if found else ''
    except (OSError, ValueError, ArithmeticError, KeyError, TypeError):
        return ''


def suggested(path):
    """Text for the time of one file: what the file records, else its number times the step of its run."""
    from .external_volume import suggested_time
    from .restart_series import iteration
    own = suggested_time(path)
    if own:
        return own
    try:
        number, step = iteration(path), interval(path)
    except ValueError:
        return ''
    return time_key(Decimal(step)*number) if step else ''
