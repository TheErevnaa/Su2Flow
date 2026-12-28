"""Choose between the restart and the volume files of the same SU2 run.

SU2 8.6.0 writes compact restarts by default (WRT_RESTART_COMPACT= YES). They hold the
solution variables only. The volume files of the run can hold pressure, Mach number and more.
Load latest shows a volume only after its point values were compared with the restart. The
file name alone proves nothing. Continue always uses the restart.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np

WRITERS = {'PARAVIEW': '.vtu', 'PARAVIEW_ASCII': '.vtk', 'PARAVIEW_LEGACY': '.vtk',
           'PARAVIEW_MULTIBLOCK': '.vtm', 'TECPLOT_ASCII': '.dat', 'CGNS': '.cgns'}
# VTU and CGNS keep at least 32 bits per value. Text files keep about six digits.
TOLERANCE = {'.vtu': 1e-6, '.cgns': 1e-6}
TEXT = 2e-5


@dataclass
class Choice:
    """What Load latest shows. ``files`` is one path, [(time, path)] or {zone: path}."""
    files: object
    volume: bool = False
    reason: str = ''            # why the restart is shown although volume files are there
    points: int = 0
    marks: dict = field(default_factory=dict)
    joined: dict = field(default_factory=dict)      # volume -> private copy that also holds what only the restart has
    keep: object = None         # the folder of these copies

    def current(self):
        """False after one of the compared files changed."""
        return all(mark(p) == m for p, m in self.marks.items())


def mark(path):
    try:
        s = Path(path).lstat()
    except OSError:
        return None
    return s.st_size, s.st_mtime_ns


def flat(files):
    if isinstance(files, dict):
        return list(files.values())
    return [p for _, p in files] if isinstance(files, (list, tuple)) else [files]


def label(files):
    paths = flat(files)
    name = paths[0].name
    if name == 'Internal.vtu':
        name = paths[0].parent.parent.name + '.vtm'
    return name if len(paths) == 1 else f'{name} and {len(paths)-1} more'


# ---- which volume files the run was asked to write ---------------------------

def run_case(folder, report):
    """The configuration of this run, only while it is unchanged since the run."""
    from .model import Session
    for name in report.get('configs') or ['case.cfg']:
        if sha256((folder/name).read_bytes()).hexdigest() != report['sha256'].get(name):
            raise ValueError('The configuration in the run folder changed.')
    session = Session()
    session.open(folder/'case.cfg')
    return session.case


def _formats(case, scope):
    """File types of the volume output of one zone, in the order of OUTPUT_FILES."""
    if (case.get('MATH_PROBLEM', scope).value != 'DIRECT'
            or str(case.get('SOLVER', scope).value).startswith('FEM_')):
        return []           # element solutions have their own reader for the restart
    names = case.get('OUTPUT_FILES', scope).value or ()
    return list(dict.fromkeys(WRITERS[k] for k in names if k in WRITERS))


def candidates(folder, report, restart):
    """Volume files at the times and zones of the restart, in the same shape, or None."""
    if (report.get('mode') != 'direct' or 'motion_series' in report or 'zone_volumes' in report
            or 'case.cfg' not in report.get('sha256', {})):
        return None
    case = run_case(folder, report)
    if isinstance(restart, dict):
        return _zones(folder, report, restart, case)
    return _single(folder, report, restart, case)


def _sizes(folder):
    """Volume sizes that the run recorded at its end. Not every run records them."""
    try:
        found = json.loads((folder/'run-status.json').read_text(encoding='utf8')).get('fixed_volumes')
    except (OSError, ValueError, AttributeError):
        return {}
    return {k: v for k, v in found.items() if type(v) is int} if isinstance(found, dict) else {}


def _single(folder, report, restart, case):
    from .job_files import is_output
    from .motion_frames import discover, volume_only
    from .motion_inputs import moves
    from .staging import portable
    if case.zone_scopes() or moves(case) or case.get('DEFORM_MESH').value or volume_only(report):
        return None
    prefix = portable(case.get('VOLUME_FILENAME').value or 'vol_solution')
    rows = restart if isinstance(restart, list) else [(None, restart)]
    recorded, sizes = None, _sizes(folder)
    for ext in _formats(case, 'master'):
        found = []
        for time, path in rows:
            index = ''
            if time is not None:
                index = '_' + re.search(r'_([0-9]{5,})$', path.stem)[1]
            if ext == '.vtm':
                if recorded is None:        # only with the receipt that the run wrote at its end
                    recorded = {t: p for t, p in discover(folder, report)} if 'fixed_volumes' in report else {}
                volume = recorded.get(time)
                volume = volume if volume is not None and volume.name == 'Internal.vtu' else None
                if volume is None and (folder/(prefix+index+ext)).is_file():
                    raise ValueError(f'{prefix+index+ext} has no list of its files from the end of the run. '
                                     'Add PARAVIEW to the output files')
            else:
                volume = folder/(prefix+index+ext)
                volume = volume if volume != path and is_output(folder, report, volume) else None
                if volume is not None and sizes.get(volume.name, volume.stat().st_size) != volume.stat().st_size:
                    raise ValueError(f'{volume.name} changed after the run.')
            if volume is not None:
                found.append((time, volume))
        if found and len(found) != len(rows):
            raise ValueError(f'{len(rows)-len(found)} of {len(rows)} saved times have no volume file.')
        if found:
            return _every_time(folder, report, ext, found) if isinstance(restart, list) else found[0][1]
    return None


def _every_time(folder, report, ext, paired):
    """Add the saved times that have a volume file and no restart file. SU2 saves them on their own schedule."""
    from .motion_frames import discover
    from .series import timeline
    have = dict(paired)
    more = [(time, path) for time, path in (discover(folder, report) if 'fixed_volumes' in report else [])
            if time not in have and (path.name == 'Internal.vtu' if ext == '.vtm' else path.suffix == ext)]
    return timeline(paired+more) if more else paired


def _zones(folder, report, restart, case):
    from .job_files import is_output
    from .staging import portable
    from .zone_multiblock import discover
    scopes = case.zone_scopes()
    if len(scopes) != len(restart):
        return None
    numbered = report.get('zone_numbered') or [True]*len(scopes)
    formats = [_formats(case, scope) for scope in scopes]
    for ext in [e for e in formats[0] if all(e in row for row in formats)]:
        if ext == '.cgns':
            continue        # Load latest reads CGNS for one zone only
        if ext == '.vtm':
            paths = discover(folder, report) if report.get('zone_multiblock') else None
            if paths and not getattr(paths, 'frames', None) and not getattr(paths, 'moving', False):
                return paths
            continue
        paths = {}
        for i, scope in enumerate(scopes):
            stem = portable(case.get('VOLUME_FILENAME', scope).value or 'vol_solution')
            path = folder/f"{stem}{f'_{i}' if numbered[i] else ''}{ext}"
            if path not in restart.values() and is_output(folder, report, path):
                paths[f'zone{i}'] = path
        if paths and len(paths) != len(scopes):
            raise ValueError(f'{len(scopes)-len(paths)} of {len(scopes)} zones have no volume file.')
        if len(set(paths.values())) == len(scopes):
            return paths
    return None


# ---- the proof ----------------------------------------------------------------

def read(path, base, zone, solver):
    """The point fields on the points of the project mesh. Raises when mesh or file do not fit."""
    from .mesh_scale import read as on_mesh
    return on_mesh(base, zone, lambda grid, part: _read(path, grid, part, solver))


def _read(path, base, zone, solver):
    from core import result_data
    from . import tecplot_volume
    ext = path.suffix.lower()
    if ext in ('.vtu', '.vtk'):
        from .volume_solution import attached
        return attached(path, base)
    if ext == '.cgns':
        from .cgns_volume import attached
        return attached(path.read_bytes(), base, zone, solver)
    if ext == '.dat':
        with path.open('rb') as stream:
            head = stream.read(4096)
        if tecplot_volume.recognized(path, head):
            return tecplot_volume.attached(path.read_bytes(), base, zone, solver)
    return result_data.read_solution(path, base, zone.ndime)


def _columns(data):
    from vtk.util.numpy_support import vtk_to_numpy
    out, arrays = {}, data.GetPointData()
    for i in range(arrays.GetNumberOfArrays()):
        array = arrays.GetArray(i)
        if array is None or not array.GetName():
            continue
        values = vtk_to_numpy(array)
        if values.ndim == 1:
            out[array.GetName()] = values
        else:
            for axis, column in zip('xyz', values.T):
                out.setdefault(f'{array.GetName()}_{axis}', column)
    return out


def compare(restart, volume, tolerance):
    """'' when the volume repeats the restart values that it holds at every point. Else the reason."""
    a, b = _columns(restart), _columns(volume)
    common = [k for k in a if k in b]
    if not common:
        return ('it does not hold ' + ', '.join(a) + ', so the two files cannot be compared. '
                'Add SOLUTION to VOLUME_OUTPUT, or turn off Compact Restart Files')
    if len(common) < len(a) and not any(np.ptp(a[k]) for k in common):
        return ('it holds only ' + ', '.join(common) + ' of the restart, which is the same everywhere and shows no difference. '
                'Add SOLUTION to VOLUME_OUTPUT, or turn off Compact Restart Files')
    for name in common:
        x, y = a[name], b[name]
        if not np.isfinite(x).all() or not np.isfinite(y).all():
            return f'{name} holds values that are not finite'
        if x.shape != y.shape or not np.allclose(x, y, rtol=tolerance, atol=1e-37):
            return f'{name} differs from the restart, so the files are from different iterations'
    return ''


def adds(restart, volume):
    """True when the volume holds fields the restart lacks. The zero Z of a 2D vector is no field."""
    a, b = _columns(restart), _columns(volume)
    return any(k not in a and not (k.endswith('_z') and k[:-2]+'_x' in a) for k in b)


def join(restart, volume, path, folder):
    """A private copy of the volume with the fields that only the restart holds. None when it lacks nothing."""
    from vtk.util.numpy_support import numpy_to_vtk
    from vtkmodules.vtkIOXML import vtkXMLUnstructuredGridWriter
    from .external_volume import _content, _sign
    a, b = _columns(restart), _columns(volume)
    lacking = [k for k in a if k not in b]
    if not lacking:
        return None
    whole = volume.NewInstance()
    whole.ShallowCopy(volume)
    for name in lacking:
        array = numpy_to_vtk(np.ascontiguousarray(a[name]), deep=True)
        array.SetName(name)
        whole.GetPointData().AddArray(array)
    target = Path(folder)/str(len(list(Path(folder).iterdir())))/(path.stem+'.vtu')
    target.parent.mkdir()
    writer = vtkXMLUnstructuredGridWriter()
    writer.SetFileName(str(target))
    writer.SetInputData(whole)
    writer.SetHeaderTypeToUInt64()
    if not writer.Write() or writer.GetErrorCode():
        raise ValueError('The fields of the restart cannot be added. Check the free disk space.')
    _sign(target, path, _content(path))     # the copy names the file of the run, for its units
    return target


def _parts(window, restart, volume):
    """(name, base grid, mesh zone, restart path, volume path) of every pair."""
    mesh = window.su2_geometry[1]
    if isinstance(restart, dict):
        from core import mesh_tools
        for zone in mesh.zones:
            name = f'zone{zone.zone_id}'
            yield name, mesh_tools.grid(mesh, zone.zone_id), zone, restart[name], volume[name]
        return
    if isinstance(restart, list):
        saved = dict(volume)
        rows = [(time, a, saved[time]) for time, a in restart]
    else:
        rows = [(None, restart, volume)]
    for time, a, b in rows:
        yield '' if time is None else f'time {time} s', window.su2_base, mesh.zones[0], a, b


def choose(window, folder, report, restart, cancelled=None, say=None):
    """The files to show. Any doubt keeps the restart and gives the reason."""
    from core import source_store
    from . import multiblock
    out = Choice(restart, marks={p: mark(p) for p in flat(restart)})
    try:
        volume = candidates(folder, report, restart)
        if not volume:
            return out
        out.marks.update({p: mark(p) for p in flat(volume)})
        receipts = getattr(volume, 'digests', None)
        if receipts is None:
            receipts = multiblock.checks(folder, report, flat(volume))
        points, more, joined, left = 0, False, {}, set()
        extra = len(flat(volume)) - len(flat(restart))     # saved times without a restart file
        keep = TemporaryDirectory(prefix='su2flow-convert-', ignore_cleanup_errors=True)
        for place, base, zone, a, b in _parts(window, restart, volume):
            source_store.check_cancel(cancelled)
            if say:
                say(f'Comparing {a.name} and {label(b)}…')
            multiblock.verify(b, receipts)
            problem = ''
            try:
                data = read(b, base, zone, _solver(window, zone))
            except (OSError, ValueError, KeyError, RuntimeError) as exc:
                problem = 'it cannot be used. ' + str(exc).rstrip('.')
            if not problem:
                first = read(a, base, zone, None)
                problem = compare(first, data, TOLERANCE.get(b.suffix.lower(), TEXT))
                more = more or adds(first, data)
                lacking = [k for k in _columns(first) if k not in _columns(data)]
                if not problem and lacking and getattr(volume, 'digests', None) is not None:
                    problem = 'it does not hold ' + ', '.join(lacking) + '. Add SOLUTION to VOLUME_OUTPUT'
                elif not problem and extra:     # every time shows the same fields
                    left.update(lacking)
                elif not problem and (copy := join(first, data, b, keep.name)):
                    joined[b] = copy
            if problem:
                out.reason = f'{label(b)} is not shown{" for "+place if place else ""}: {problem}.'
                return out
            points += base.GetNumberOfPoints()
        if not more and not extra:
            return out          # the restart shows the same fields
        if not out.current():
            out.reason = f'{label(volume)} is not shown: a file changed while the two were compared.'
            return out
        reason = (f'{", ".join(sorted(left))} is only in the restart files and is not shown. '
                  'Add SOLUTION to VOLUME_OUTPUT.') if left else ''
        return Choice(volume, True, reason=reason, points=points, marks=out.marks, joined=joined, keep=keep)
    except source_store.Cancelled:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
        out.reason = 'The volume files are not shown. ' + str(exc).rstrip('.') + '.'
        return out


def _solver(window, zone):
    document = getattr(window, 'su2_document', None)
    return document.session.case.get('SOLVER').value if document is not None else None


def told(choice, folder, restart):
    """The console line after loading, or ''."""
    if choice.volume:
        times, compared = len(flat(choice.files)), len(flat(restart))
        if times > compared:
            return (f'Showing {times} saved times of {folder.name} from the volume files. The values at the '
                    f'{compared} times with a restart file equal these files. Continue still uses the restart. '
                    f'{choice.reason}').rstrip()
        return (f'Showing {label(choice.files)} from {folder.name}. Its values at {choice.points:,} points equal '
                f'{label(restart)}. Continue still uses the restart.')
    return f'Showing {label(restart)} from {folder.name}. {choice.reason}' if choice.reason else ''


# ---- what a compact restart leaves out ----------------------------------------

GAS = ('Pressure', 'Temperature', 'Mach', 'Pressure_Coefficient', 'Velocity')
LIQUID = ('Pressure_Coefficient', 'Density')
MIXTURE = ('Pressure', 'Temperature_tr', 'Temperature_ve', 'Velocity', 'Mach', 'Pressure_Coefficient')
WALL = ('Laminar_Viscosity', 'Skin_Friction_Coefficient', 'Heat_Flux', 'Y_Plus')
# solver -> (group of VOLUME_OUTPUT, names), from SetVolumeOutputFields of SU2 8.6.0
OUTPUT = {
    'EULER': ('PRIMITIVE', GAS), 'NAVIER_STOKES': ('PRIMITIVE', GAS+WALL),
    'RANS': ('PRIMITIVE', GAS+WALL+('Eddy_Viscosity',)),
    'INC_EULER': ('PRIMITIVE', LIQUID), 'INC_NAVIER_STOKES': ('PRIMITIVE', LIQUID+WALL),
    'INC_RANS': ('PRIMITIVE', LIQUID+WALL+('Eddy_Viscosity',)),
    'NEMO_EULER': ('PRIMITIVE', MIXTURE), 'NEMO_NAVIER_STOKES': ('PRIMITIVE', MIXTURE+WALL),
    'HEAT_EQUATION': ('PRIMITIVE', ('Heat_Flux',)),
    'ELASTICITY': ('STRESS', ('Von_Mises_Stress', 'Sxx', 'Syy', 'Sxy')),
}


def left_out(window, region=None):
    """(missing field names, text) for a loaded compact restart of a known run, else ((), '').

    Nothing is calculated here. The text says which output to switch on."""
    from .run_units import Unknown, payload, run_of
    from .tecplot_volume import TITLE
    try:
        suffix, raw, zone = payload(window, region)
        if suffix not in ('.dat', '.csv') or bytes(raw[:len(TITLE)]) == TITLE:
            return (), ''
        run = run_of(window, region)
        case, path = run.case, run.path
        if str(case.value('MATH_PROBLEM')) not in ('DIRECT', 'None'):
            return (), ''       # an adjoint restart holds adjoint values
        if str(case.value('WRT_RESTART_COMPACT')).upper() not in ('TRUE', 'YES', '1'):
            return (), ''
        blocks = window.su2_blocks
        data = blocks[zone if zone in blocks else next(iter(blocks))]['internalMesh'].dataSet.GetPointData()
        have = {data.GetArrayName(i) for i in range(data.GetNumberOfArrays())}
        group, names = OUTPUT.get(str(case.value('SOLVER')), ('', ()))
        names = tuple(n for n in names if n not in have and n+'_x' not in have)
        outputs, groups = case.value('OUTPUT_FILES') or (), case.value('VOLUME_OUTPUT') or ()
        if not names or (case.value('SOLVER') == 'HEAT_EQUATION' and group not in groups):
            return (), ''       # the heat flux is written only on request
    except (Unknown, AttributeError, KeyError, OSError, StopIteration, TypeError, ValueError):
        return (), ''
    advice = ('Turn off Compact Restart Files (WRT_RESTART_COMPACT= NO)' if 'PARAVIEW' in outputs else
              'Add PARAVIEW to OUTPUT_FILES or turn off Compact Restart Files (WRT_RESTART_COMPACT= NO)')
    if groups and group not in groups:
        advice += f', with {group} in VOLUME_OUTPUT'
    return names, (f'{Path(path).name} is a compact restart. It does not hold {", ".join(names)}. '
                   f'{advice}, then run again.')
