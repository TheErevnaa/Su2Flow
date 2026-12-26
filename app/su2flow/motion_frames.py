"""Single-zone fixed and moving volume naming and physical times for SU2 8.6.0."""
import json
from decimal import Decimal
from pathlib import PurePosixPath
import re

from .series import timeline, time_key

EXTENSIONS = {'PARAVIEW': '.vtu', 'PARAVIEW_ASCII': '.vtk', 'PARAVIEW_LEGACY': '.vtk',
              'PARAVIEW_MULTIBLOCK': '.vtm'}


# The mesh stands still in these. The movement enters as a grid or gust velocity
# (CIteration.cpp 65-90, CFluidIteration.cpp 527).
STANDING = ('NONE', 'ROTATING_FRAME', 'STEADY_TRANSLATION', 'GUST')


def restart_first(case):
    """RESTART_ITER of an unsteady restart. SU2 counts time from it: t = TIME_ITER * TIME_STEP."""
    if not case.get('TIME_DOMAIN').value or 'RESTART_ITER' not in case.keys('master'):
        return None
    first = int(case.get('RESTART_ITER').value)
    return first if first > 0 else None


def plan(case, files, inputs, warnings):
    from .inlet import SOLVERS
    from .staging import portable

    def get(key):
        return case.get(key).value

    from .motion_inputs import moves
    moving = moves(case)
    rigid = get('GRID_MOVEMENT') == 'RIGID_MOTION'
    transient = get('TIME_DOMAIN')
    first = restart_first(case) if get('RESTART_SOL') else None
    if (case.zone_scopes() or get('GRID_MOVEMENT') not in (*STANDING, 'RIGID_MOTION')
            or get('MESH_FORMAT') != 'SU2' or (get('RESTART_SOL') and first is None)
            or (get('DEFORM_MESH') and (get('GRID_MOVEMENT') != 'NONE' or not transient))
            or get('MATH_PROBLEM') != 'DIRECT' or get('SOLVER') not in SOLVERS
            or (rigid and not transient)):
        return None
    if transient and (float(get('UNST_CFL_NUMBER')) or float(get('TIME_STEP')) <= 0
            or get('TIME_MARCHING') not in ('DUAL_TIME_STEPPING-1ST_ORDER',
                                            'DUAL_TIME_STEPPING-2ND_ORDER', 'TIME_STEPPING')):
        return None
    outputs = get('OUTPUT_FILES') or ()
    supported = EXTENSIONS if moving else dict(EXTENSIONS, TECPLOT_ASCII='.dat', CGNS='.cgns')
    formats = list(dict.fromkeys(supported[k] for k in outputs if k in supported))
    if not formats:
        if moving:
            warnings.append('Load latest for '+('rigid motion' if rigid else 'a moving mesh')+' needs PARAVIEW, '
                            'PARAVIEW_MULTIBLOCK, PARAVIEW_ASCII or PARAVIEW_LEGACY in OUTPUT_FILES.')
        return None
    prefix = portable(get('VOLUME_FILENAME') or 'vol_solution')
    restart = not moving and any(k in outputs for k in ('RESTART','RESTART_ASCII','CSV'))
    if restart and '/' not in prefix and '.vtm' not in formats:
        return None
    if not PurePosixPath(prefix).name:
        raise ValueError('VOLUME_FILENAME needs a file prefix.')
    reserved = {'manifest.json', 'run_su2.py', 'console.log', 'cancel.request', 'run-status.json'}
    occupied = reserved.union(name.casefold() for name in (*files, *inputs))
    for parent in PurePosixPath(prefix.casefold()).parents:
        if parent.as_posix() in occupied:
            raise ValueError(f'VOLUME_FILENAME directory conflicts with a staged file: {parent}')
    index = r'_[0-9]{5,}' if transient else ''
    for name in occupied:
        if any(re.fullmatch(re.escape(prefix.casefold()) + index + re.escape(ext) + r'(?:/.*)?', name)
               for ext in formats):
            raise ValueError(f'VOLUME_FILENAME could overwrite staged input {name}.')
    if len(formats) > 1 and not restart:
        warnings.append(f'Load latest uses the first available volume format in OUTPUT_FILES order '
                        f'({formats[0]} first). Other output schedules remain available through manual import.')
    spec = dict(prefix=prefix, extensions=formats, step=str(float(get('TIME_STEP'))) if transient else None)
    if '.vtm' in formats and not get('WRT_VOLUME_OVERWRITE'):
        spec['iteration_copies'] = True
    if restart:
        spec['restart_first'] = True
    if first is not None:
        spec['first'] = first
        warnings.append(f'Load latest shows this run from iteration {first}. Earlier frames stay in the previous run folder.')
    return spec


def discover(folder, report):
    from .job_files import is_output
    from .staging import portable
    moving = 'motion_series' in report
    spec = report['motion_series' if moving else 'fixed_volumes']
    if not isinstance(spec, dict) or report.get('mode') != 'direct':
        return []
    steady = not moving and spec['step'] is None
    first = spec.get('first', 0)
    if type(first) is not int or first < 0:
        raise ValueError('Invalid volume schedule.')
    dt = None if steady else Decimal(time_key(spec['step']))
    allowed = set(EXTENSIONS.values())
    if not moving:
        allowed.update(('.dat','.cgns'))
    extensions = spec['extensions']
    if ((not steady and dt <= 0) or not isinstance(extensions, list) or not extensions
            or any(ext not in allowed for ext in extensions)):
        raise ValueError('Invalid volume schedule.')
    base = folder / portable(spec['prefix'])
    if not base.parent.is_dir() or base.parent.resolve() != folder.resolve()/base.parent.relative_to(folder):
        return []
    status = folder / 'run-status.json'
    inventory = 'motion_volumes' if moving else 'fixed_volumes'
    if not moving and not status.is_file():
        return []
    if status.exists():
        if status.is_symlink() or not status.is_file():
            return []
        record = json.loads(status.read_text(encoding='utf8'))
        if isinstance(record, dict) and inventory not in record and (record.get('cancelled') or record.get('exit_code')):
            from .run_su2 import motion_inventory       # the runner lists the files only after a good end
            record[inventory] = motion_inventory(folder, spec)
        if not isinstance(record, dict) or not isinstance(record.get(inventory), dict):
            return []
        sizes = record[inventory]
    else:
        sizes = None
    index = r'()' if steady else r'_([0-9]{5,})'
    pattern = re.compile(re.escape(base.name) + index + r'(\.vt[kum]|\.dat|\.cgns)')
    groups = {ext: [] for ext in extensions}
    for path in base.parent.iterdir():
        match = pattern.fullmatch(path.name)
        if match and not steady and int(match[1]) < first:
            continue
        if match and match[2] in groups and is_output(folder, report, path):
            groups[match[2]].append((None if steady else dt * int(match[1]), path))
    for ext, rows in groups.items():
        if ext=='.vtm':
            from .multiblock import volume
            if sizes is None or {k for k in sizes if k.endswith(ext)}!={p.name for _,p in rows}:
                return []
            rows=[(t,volume(folder,report,p,t,sizes[p.name])) for t,p in rows]
            if any(path is None for _,path in rows):
                return []
        elif sizes is not None:
            expected = {name: size for name, size in sizes.items() if name.endswith(ext)}
            if expected != {path.name: path.stat().st_size for _, path in rows}:
                return []
            if not steady:
                from .run_times import finished
                rows = finished(folder, rows)
        if rows:
            return rows if steady else timeline(rows)
    return []


def volume_only(report):
    spec = report.get('fixed_volumes')
    return isinstance(spec, dict) and not spec.get('restart_first')


def steady_volume(folder, report):
    if not volume_only(report) or report['fixed_volumes']['step'] is not None:
        return None
    rows = discover(folder, report)
    return rows[0][1] if rows else None
