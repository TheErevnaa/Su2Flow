"""Read-only SU2 8.6.0 force reports for the original Quantities form.

CFlowOutput::SetAerodynamicCoefficients writes CF*, CM* and RefForce.
CFlowOutput::WriteForcesBreakdown writes the pressure, friction and momentum
parts, rounded to six places. Never assign iteration indices as physical time.
The report belongs to the run of the loaded result and reads the settings of that run. A run without
coefficients in its history gets them from the wall values of the result, see force_scale.py.
"""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from core.source_store import digest_of
import json
import math
from pathlib import Path
import re
from urllib.parse import quote, unquote

import numpy as np
from core.result_data import columns
from .job_files import is_mesh_of
from . import force_scale
from .run_status import successful_status
from .series import time_key


SOLVERS = ('EULER', 'NAVIER_STOKES', 'RANS')
FLOWS = {'compressible', 'incompressible', 'nemo', 'dg'}
ADDED = 'SU2Flow adds them to the history of the next run when boundaries are monitored.'
DIFFERS = 'The settings of the open project differ from those of this run. The report uses those of the run.'


@dataclass
class Run:
    path: Path
    case: object
    markers: tuple
    origins: dict
    dimension: int
    length: float
    differs: bool = False       # the open project has other settings

    @property
    def folder(self):
        return self.path

    @property
    def config(self):
        return self.path/'case.cfg'


def _file(root, name):
    if not name or Path(name).name != name or any(c in name for c in '/\\:'):
        raise ValueError('Use local force report files in the matching run.')
    file = root / name
    if file.is_symlink() or file.resolve().parent != root or not file.is_file():
        raise ValueError(f'Missing or invalid run file {name}.')
    return file


def run_folder(window):
    """The run that wrote the loaded result, else the last run."""
    from .run_units import Unknown, run_of
    try:
        folder = run_of(window).folder
        if folder.parent == Path(window._project.path).resolve()/'SU2Runs':
            return folder
    except (Unknown, AttributeError, OSError, TypeError):
        pass
    return getattr(getattr(window, 'su2_job', None), 'folder', None)


def _opened(raw, path, _known={}):
    """The settings in the configuration of a run."""
    key = sha256(raw).hexdigest()
    if key not in _known:
        from .model import Session
        session = Session()
        session.open(path)
        while len(_known) > 7:
            _known.pop(next(iter(_known)))
        _known[key] = session.case
    return _known[key]


def _same(ours, theirs):
    """Equal settings. The list of history columns has no influence on a result."""
    held = [{k: case.get(k).raw for k in case.keys('master') if k != 'HISTORY_OUTPUT'} for case in (ours, theirs)]
    return held[0] == held[1]


def _verified_inputs(w, folder=None):
    """The folder and the settings of a finished run. With ``folder`` the open project may have other settings."""
    project = Path(w._project.path).resolve()
    own = folder is not None
    folder = Path(folder or w.su2_job.folder).resolve()
    if folder.parent != project/'SU2Runs':
        raise ValueError('Select a direct run from this project.')
    manifest = json.loads(_file(folder, 'manifest.json').read_text(encoding='utf8'))
    status = json.loads(_file(folder, 'run-status.json').read_text(encoding='utf8'))
    if (manifest['mode'] != 'direct' or manifest['version'] != '8.6.0'
            or not successful_status(folder, status)):
        raise ValueError('Select a completed direct run.')
    case = w.su2_document.session.case
    if len(w.su2_geometry[1].zones) != 1:
        raise ValueError('Select a single-zone run for the force report.')
    if Path(w.su2_geometry[0]).resolve() != project:
        raise ValueError('The selected mesh does not belong to the current project.')
    mesh = manifest['mesh']
    hashes = manifest['sha256']
    if (not is_mesh_of(manifest, digest_of(w.su2_raw_mesh))
            or sha256(_file(folder, mesh).read_bytes()).hexdigest() != hashes[mesh]):
        raise ValueError('The loaded mesh does not match the saved run.')
    saved = _file(folder, 'case.cfg').read_bytes()
    if own:
        if sha256(saved).hexdigest() != hashes['case.cfg']:
            raise ValueError('The configuration in the run folder has changed since the run.')
        return folder, _opened(saved, folder/'case.cfg')
    if (sha256(saved).hexdigest() != hashes['case.cfg']
            or saved.replace(b'\r\n', b'\n') != case.to_bytes('master').replace(b'\r\n', b'\n')
            and not (manifest.get('added_outputs') and _same(_opened(saved, folder/'case.cfg'), case))
            or getattr(w.su2_document, 'pending', {})):
        raise ValueError('Load the matching run configuration and resolve pending edits.')
    return folder, case


def refusal(case):
    """Why SU2Flow gives no force report for this setup, or ''. The Rotating zone box follows the same rule.

    SU2 writes the same coefficients in every flow solver, in scaled numbers and with rotation symmetry too. A steady
    rotating frame moves no node. SU2 keeps absolute velocities, the same wall forces and the same RefForce, which already holds MACH_MOTION (CEulerSolver.cpp 1452-1479)."""
    from .output_choices import family
    if case.zone_scopes():
        return 'Select a single-zone run for the force report.'
    if case.get('MATH_PROBLEM').value != 'DIRECT' or family(case, 'master') not in FLOWS:
        return 'The force report needs a direct run of a flow solver.'
    if case.get('GRID_MOVEMENT').value == 'ROTATING_FRAME' and case.get('RAMP_MOTION_FRAME').value:
        return 'The force report does not support a ramped frame (RAMP_MOTION_FRAME= YES).'
    return ''


def _strict(case):
    """Why other reports cannot take their reference pressure from this run, or ''."""
    from .motion_inputs import moves
    if refusal(case):
        return refusal(case)
    if (case.get('MATH_PROBLEM').value != 'DIRECT' or case.get('SYSTEM_MEASUREMENTS').value != 'SI'
            or case.get('SOLVER').value not in SOLVERS
            or case.get('REF_DIMENSIONALIZATION').value != 'DIMENSIONAL'
            or case.get('GRID_MOVEMENT').value not in ('NONE', 'ROTATING_FRAME') or case.get('DEFORM_MESH').value
            or moves(case)
            or case.get('AXISYMMETRIC').value):
        return ('Use a dimensional SI compressible flow case that is stationary or has a rotating frame '
                'for verified force units.')
    return ''


def _checked_run(w, chosen=None):
    folder, case = _verified_inputs(w, chosen)
    problem = _strict(case) if chosen is None else refusal(case)
    if problem:
        raise ValueError(problem)
    markers = tuple(case.get('MARKER_MONITORING').value or ())
    zone = w.su2_geometry[1].zones[0]
    if not markers and chosen is not None:      # the walls of the result are still there
        markers = force_scale.walls(case, zone)
    if not markers or len(set(markers)) != len(markers) or not set(markers) <= set(zone.marker_names()):
        raise ValueError('Select distinct mesh boundaries for MARKER_MONITORING.')
    length = force_scale.length(case)
    if not math.isfinite(length) or length <= 0:
        raise ValueError('Use a positive REF_LENGTH for moment scaling.')
    return Run(folder, case, markers, origins(case, markers), zone.ndime, length,
               chosen is not None and bool(getattr(w.su2_document, 'pending', {})
                                           or not _same(case, w.su2_document.session.case)))


def _run(window):
    """The last run, for reports that need the settings of the open project to be those of the run."""
    return _any_run(window, False)


def force_run(window):
    """The run of the loaded result with its own settings."""
    return _any_run(window, True)


def _any_run(window, own):
    folder = run_folder(window) if own else getattr(getattr(window, 'su2_job', None), 'folder', None)
    if not folder:
        raise ValueError('Select a completed run with aerodynamic history.')
    try:
        return _checked_run(window, folder) if own else _checked_run(window)
    except (AttributeError, OSError, KeyError, TypeError, IndexError, json.JSONDecodeError) as exc:
        raise ValueError('Load the original configuration and mesh for a verified run.') from exc


def boundary_choices(window):
    return [('boundary:'+quote(name, safe=''), name) for name in force_run(window).markers]


def reference_text(window):
    try:
        run = force_run(window)
        own, m = case_center(run.case), _metre(run)
        data = _table(run)
        source = ('coefficients from the history of the run' if data is not None else
                  'the history of the run holds no force coefficients, so they come from the walls of the loaded '
                  f'result. {ADDED}')
        force = _reference(run, data, -1)[1]
        return (f'{run.path.name} · {source} · '
                + (f'{force} · ' if force else '')
                + f'reference length {run.length:g} {m} · moment centre '
                + ('of its own for each boundary' if own is None else f'{_point(own)} {m}')
                + (f'. {DIFFERS}' if run.differs else ''))
    except (ValueError, OSError) as exc:
        return str(exc)


def _metre(run):
    return 'ft' if run.case.get('SYSTEM_MEASUREMENTS').value == 'US' else 'm'


def _read(run):
    from .output_names import history_name, output_path
    from .run_tables import positioned_history
    path = output_path(run.path,history_name(run.case))
    data = positioned_history(path) or columns(path)
    for key in list(data):      # AoA and the time can come twice. The values are the same.
        data.setdefault(key.split(' · column ')[0], data[key])
    return data


def _table(run):
    """The history of the run, or None when it holds no forces of the walls."""
    if not run.case.get('MARKER_MONITORING').value:
        return None                     # SU2 writes zeros then
    try:
        data = _read(run)
    except FileNotFoundError:
        return None
    return data if any(key.startswith('CFx') for key in data) else None


def run_case(folder):
    return _opened(_file(Path(folder).resolve(), 'case.cfg').read_bytes(), Path(folder)/'case.cfg')


def on_walls(folder, case, _known={}):
    """Whether the report of this run comes from the walls of the result."""
    from .output_names import history_name, output_path
    path = output_path(Path(folder), history_name(case))
    key = path, (path.stat().st_size, path.stat().st_mtime_ns) if path.exists() else None
    if key not in _known:
        _known.clear()
        _known[key] = _table(Run(Path(folder), case, (), {}, 0, 0.)) is None
    return _known[key]


def _reference(run, data, i):
    """((RefForce in the numbers of the run, the same in real units), why there is none)."""
    try:
        if data is not None and 'RefForce' in data:
            raw = float(data['RefForce'][i])
            if not 0 < raw < math.inf:
                raise ValueError('the run wrote no valid reference force')
        else:
            raw = force_scale.worked_out(run.case, run.dimension)
        scale = force_scale.pressure_scale(run, run.dimension)
        if scale is None:
            return (raw, None), 'Coefficients only: the run used scaled numbers and does not state its reference values'
        return (raw, raw*scale), ''
    except (ValueError, TypeError) as exc:
        return (None, None), f'Coefficients only, because the reference force is not known: {str(exc).rstrip(".")}'


def _history(run):
    data = _read(run)
    if 'RefForce' not in data or not np.all(np.isfinite(data['RefForce']) & (data['RefForce'] > 0)):
        raise ValueError('Include AERO_COEFF with positive RefForce in the CSV history.')
    return data, _stamps(run, data)


def _stamps(run, data):
    if not run.case.get('TIME_DOMAIN').value:
        return [(None, len(next(iter(data.values())))-1)]
    times, steps = data.get('Cur_Time'), data.get('Time_Iter')
    if (times is None or steps is None or not np.isfinite(times).all() or not np.isfinite(steps).all()
            or np.any(np.diff(times) <= 0) or np.any(np.diff(steps) <= 0)
            or np.any(steps < 0) or np.any(steps != np.floor(steps))):
        raise ValueError('Include a unique, increasing Cur_Time and Time_Iter per output frame.')
    return [(time_key(t), i) for i, t in enumerate(times)]


def seconds(window):
    try:
        run = force_run(window)
        data = _table(run)
        if data is None:
            from .quantity_times import seconds as loaded
            return loaded(window)
        return [stamp for stamp, _ in _stamps(run, data) if stamp is not None]
    except OSError as exc:
        raise ValueError('Cannot read this run’s history.') from exc


def _selected(window, options, series, over_time):
    mode = options.get('timeMode') or 'latest'
    if mode not in ('current','latest','time','range'):
        raise ValueError('Choose current, latest, one time or a range.')
    if series[0][0] is None:
        if over_time or mode in ('time','range'):
            raise ValueError('A steady force history contains iterations without physical times.')
        return series
    if mode == 'range':
        a, b = (Decimal(time_key(options.get(k))) for k in ('timeFrom','timeTo'))
        chosen = [(t, i) for t, i in series if a <= Decimal(t) <= b]
    elif mode == 'time' or (mode == 'current' and not over_time):
        t = options.get('timeValue') if mode == 'time' else getattr(getattr(window,'su2_solution',None),'selected',None)
        if t is None:
            raise ValueError('Choose a recorded force time or load a matching selected frame.')
        wanted = Decimal(time_key(t))
        chosen = [(v, i) for v, i in series if Decimal(v) == wanted]
    else:
        chosen = series if over_time else series[-1:]
    if not chosen:
        raise ValueError('No recorded force data matches the selected times.')
    return chosen


_COMPONENTS = ('CFx','CFy','CFz','CMx','CMy','CMz')


def _breakdown(run, step, reference, scale=1.):
    if not run.case.get('WRT_FORCES_BREAKDOWN').value:
        return {}
    name = str(run.case.get('BREAKDOWN_FILENAME').value)
    if step is not None:
        name = f'{name.removesuffix(".dat")}_{int(step):05d}.dat'
    if not (run.path / Path(name).name).exists():
        return {}
    text = _file(run.path, name).read_text(encoding='utf8')
    factors = re.search(r'non-dimensional factor:\s*([^,]+), and the reference factor:\s*(\S+)', text)
    if ('Release 8.6.0' not in text or not factors
            or scale is not None and not math.isclose(float(factors[2]), scale, abs_tol=5.1e-7, rel_tol=1e-5)
            or reference is not None
            and not math.isclose(float(factors[1]), reference, abs_tol=5.1e-7, rel_tol=1e-9)):
        raise ValueError(f'Force scale mismatch in {name}.')
    marker = None
    records = {}
    for line in text.splitlines():
        if line.startswith('Surface name:'):
            marker = line.split(':', 1)[1].strip()
        match = re.match(r'^Total (C[FM][xyz])\b', line)
        if match:
            pieces = line.split('|')
            if len(pieces) != 4 or any(not item.strip().startswith(key)
                    for item, key in zip(pieces[1:], ('Pressure','Friction','Momentum'))):
                raise ValueError(f'Unexpected breakdown columns in {name}.')
            total, pressure, friction, momentum = [float(item.rsplit(':',1)[-1]) for item in pieces]
            values = (total, pressure, friction, momentum)
            key = marker, match[1]
            if key in records or not np.isfinite(values).all() or abs(total-sum(values[1:])) > 2.1e-6:
                raise ValueError(f'Inconsistent force breakdown in {name}.')
            records[key] = values
    if not records:
        raise ValueError(f'Missing force components in {name}.')
    return records


def dimension(window):
    """2 or 3 of the loaded mesh, or None without one."""
    geometry = getattr(window, 'su2_geometry', None)
    return geometry[1].zones[0].ndime if geometry else None


def turns(options, dimension):
    """The options without the sideslip that SU2 ignores in 2D."""
    return dict(options, AoS='0') if dimension == 2 else options


def origins(case, markers):
    """The moment centre of each monitored boundary, in the unit of the mesh. SU2 reads inches in US units."""
    scale = 12. if case.get('SYSTEM_MEASUREMENTS').value == 'US' else 1.
    coords = []
    for key in 'XYZ':
        origin = case.get('REF_ORIGIN_MOMENT_'+key).value or (0.,)
        if len(origin) not in (1, len(markers)):
            raise ValueError('Specify one moment origin or one per monitored boundary.')
        coords.append([float(x)/scale for x in origin] * (len(markers) if len(origin) == 1 else 1))
    if not np.isfinite(coords).all():
        raise ValueError('Use finite moment origins.')
    return dict(zip(markers, np.array(coords).T))


def case_center(case):
    """The one moment centre of the case, or None when it is not valid or differs between the boundaries."""
    markers = tuple(case.get('MARKER_MONITORING').value or ()) or ('',)
    try:
        found = list(origins(case, markers).values())
    except (ValueError, TypeError):
        return None
    return found[0] if all(np.array_equal(found[0], item) for item in found) else None


def _point(values):
    return '(' + ', '.join(f'{v:.6g}' for v in values) + ')'


def _settings(window):
    """The settings of the run of the loaded result. Before there is a run, those of the open project."""
    try:
        return force_run(window).case
    except ValueError:
        document = getattr(window, 'su2_document', None)
        return document.session.case if document is not None else None


def _angles(case, dimension):
    """Angle of attack and sideslip that SU2 uses for CD and CL, or None without a flow."""
    from .output_choices import family
    kind = family(case, 'master')
    if kind not in FLOWS:
        return None
    if kind != 'incompressible':
        return tuple(float(case.get(key).value or 0) for key in ('AOA', 'SIDESLIP_ANGLE'))
    # CConfig.cpp 3915-3930: the direction of the initial velocity.
    x, y, z = ([float(v) for v in case.get('INC_VELOCITY_INIT').value or ()] + [0., 0., 0.])[:3]
    x = x or 1e-10
    if dimension == 2:
        return math.degrees(math.atan(y/x)), 0.
    return math.degrees(math.atan(z/x)), math.degrees(math.atan(y/x))


def defaults(window, given={}):
    """Directions and moment centre of a new report. They give CD, CL and CMy (CMz in 2D) of the SU2 history for
    the loaded case.

    ``given`` are the options a caller sets itself: its own directions or angles are never mixed with
    the angles of the case."""
    dim = dimension(window)
    if dim not in (2, 3):
        return {}
    axes = {name + axis for name in ('drag', 'lift', 'pitch') for axis in 'XYZ'}
    data = dict(liftX='0', liftY='1', liftZ='0') if dim == 2 else dict(liftX='0', liftY='0', liftZ='1')
    turn = 0.
    case = _settings(window)
    if given.get('specificationMethod') == 'AoA_AoS':
        turn = float(given.get('AoS') or 0)
    elif case is not None and not (axes | {'specificationMethod', 'AoA', 'AoS'}) & set(given):
        angles = _angles(case, dim)
        if angles:
            alpha, beta = angles
            turn = beta if dim == 3 else 0.
            if alpha or turn:
                data.update(specificationMethod='AoA_AoS', AoA=f'{alpha:.12g}', AoS=f'{turn:.12g}')
    if dim == 3 and not axes & set(given):      # else the pitch axis is drag x lift of the caller
        # SU2 takes CMy about the y axis of the mesh. The report turns the entered axis with the sideslip.
        b = math.radians(turn)
        data.update(pitchX=f'{math.sin(b):.12g}', pitchY=f'{math.cos(b):.12g}', pitchZ='0')
    if case is not None and not {'centerX', 'centerY', 'centerZ'} & set(given):
        center = case_center(case)
        if center is not None:
            data.update({'center'+axis: f'{value:.12g}' for axis, value in zip('XYZ', center)})
    return data


def _axes(qc, options, dimension=None):
    if options.get('specificationMethod') not in (None, '', 'direct', 'AoA_AoS'):
        raise ValueError('Choose Direct or Angle of attack and sideslip.')
    values = dict(options)
    for name in ('drag','lift','center','pitch','torqueAxis'):
        for axis in 'XYZ':
            key = name+axis
            if key not in options or (name in ('pitch','torqueAxis') and options[key] in (None,'')):
                continue
            if isinstance(options[key], bool) or not math.isfinite(float(options[key])):
                raise ValueError(f'Enter a finite value for {key}.')
            values[key] = str(options[key])
    if values.get('specificationMethod') == 'AoA_AoS':
        for key in ('AoA','AoS'):
            if not -90 <= float(values.get(key, 0)) <= 90:
                raise ValueError(f'Enter an angle between -90 and 90 degrees for {key}.')
    if values.get('rotationSpeed') not in (None, ''):
        values['rotationSpeed'] = str(values['rotationSpeed'])
    drag, lift, pitch = qc.forceDirections(turns(values, dimension))
    pitch = np.cross(drag, lift) if pitch is None else pitch
    axes = np.array([drag, lift, pitch], dtype=float)
    norms = np.linalg.norm(axes, axis=1)
    if not np.isfinite(norms).all() or np.any(norms < 1e-12):
        raise ValueError('Use nonzero directions. Enter a pitch axis if drag and lift are parallel.')
    center = np.array([float(values.get('center'+axis, 0)) for axis in 'XYZ'])
    return axes / norms[:,None], center, values


def _open_boundaries(case):
    """Markers where SU2 adds a momentum force (IsMomentumBoundary in CFVMFlowSolverBase.inl)."""
    return {name for key in ('INLET', 'OUTLET', 'ACTDISK', 'ENGINE_INFLOW', 'ENGINE_EXHAUST')
            for row in case.get('MARKER_' + key).value or ()
            for name in (row.marker, getattr(row, 'partner', None)) if name}


def _loads(run, data, i, selected, center, parts):
    # SU2 uses M = CM * RefForce * REF_LENGTH. Translate every marker's
    # moment to the requested origin before combining it with the others.
    origin = run.origins[selected[0]]
    aggregate = (set(selected) == set(run.markers)
                 and all(np.array_equal(origin, run.origins[n]) for n in selected))
    markers = [None] if aggregate else selected
    loads = np.zeros((3,6))
    momentum = False
    for marker in markers:
        values = np.zeros_like(loads)
        for j, key in enumerate(_COMPONENTS):
            if run.dimension == 2 and key in ('CFz','CMx','CMy'):
                continue
            column = key if marker is None else f'{key}({marker})'
            if column not in data or not math.isfinite(data[column][i]):
                raise ValueError(f'Missing {column}. Include AERO_COEFF and AERO_COEFF_SURF in history.')
            values[0,j] = data[column][i]
            if parts:
                row = parts.get((marker, key))
                if not row or not math.isclose(row[0], values[0,j], rel_tol=1e-9, abs_tol=5.1e-7):
                    raise ValueError(f'Force breakdown does not match history for {column}.')
                values[1:,j] = row[1:3]
                momentum |= row[3] != 0
        offset = (run.origins[marker] if marker else origin) - center
        values[:,3:] += np.cross(offset, values[:,:3]) / run.length
        loads += values
    return loads, momentum


def _wall_frames(window, options, run, over_time):
    """The loaded frames of this run: (time key, blocks)."""
    from . import quantity_times
    from .run_units import Unknown, run_of
    try:
        found = run_of(window).folder
    except Unknown:
        found = None
    if found != run.path:
        raise ValueError('The history of this run holds no force coefficients. Load its result to get them from the walls. '
                         + ADDED)
    try:
        return quantity_times.frames(window, {'timeMode': 'latest', **options}, overTime=over_time)
    except KeyError as exc:
        raise ValueError('The loaded result has no walls for this report.') from exc


def _notes(run, selected, axes, center, walls, missing):
    notes = [f'SU2 8.6.0 · {run.path.name} · {", ".join(selected)}',
             f'Pitch axis {axes[2].tolist()} · reference length {run.length:g} {_metre(run)}.',
             _center_note(run, selected, center),
             'Total coefficients use the selected directions and moment centre.']
    if run.differs:
        notes.append(DIFFERS)
    if walls:
        notes.append('The history of this run has no force coefficients. They were added up from the pressure and skin '
                     'friction coefficients on the walls of the loaded result, which can differ slightly from those '
                     f'writes. {ADDED}')
        if set(selected) & _open_boundaries(run.case):
            notes.append('The momentum of the flow through an open boundary is not part of these values.')
    if missing:
        notes.append(missing)
    if run.case.get('AXISYMMETRIC').value:
        notes.append('Rotation symmetry: the values cover the full turn about the x axis.')
    if run.case.get('GRID_MOVEMENT').value not in ('NONE', 'ROTATING_FRAME'):
        notes.append('Moving mesh: the moment centre moves along with the centre that the solver uses.')
    return notes


def _coefficients(qc, run, selected, axes, center, projected, coeff, parts, series, time, why, missing, walls, over_time):
    """The report of a run whose reference force is not known: the same coefficients, no forces."""
    names = ['Cd', 'Cl', 'Cm']
    labels = [*names, *_COMPONENTS]
    rows = [[label, *(row.tolist() if parts else [float(row[0]), 'unavailable', 'unavailable'])]
            for label, row in zip(labels, [*projected.T, *coeff.T])]
    summary = ' · '.join(f'{name} {qc.fmt(value, 4)}' for name, value in zip(names, projected[0]))
    notes = [*_notes(run, selected, axes, center, walls, missing), why + '.']
    at_rest = _at_rest(run)
    if at_rest:
        summary = f'No meaning: free-stream Mach {at_rest:g}'
        notes.insert(0, f'The free-stream Mach number is {at_rest:g}, so there is practically no flow to refer to: Cd, Cl '
                        'and Cm below have no meaning. Set a real free-stream condition to get coefficients.')
    result = qc.QuantityResult('force', ['', 'Total', 'Pressure', 'Viscous'], ['']*4, rows, time=time, lastValue=summary,
                               summary=summary, notes=notes,
                               prefixRows=[[key, float(val), '', ''] for key, val in zip(names, projected[0])])
    result.computedOverTime = len(series) > 1
    if series and (over_time or result.computedOverTime):
        result.seriesHeaders, result.seriesUnits = ['Time', *names], ['s', '-', '-', '-']
        result.series = series
    return result


def _at_rest(run):
    """The free-stream Mach number of a compressible case when it stands for no flow (F250), else None."""
    try:
        if str(run.case.get('SOLVER').value).startswith('INC_'):
            return None
        if float(run.case.get('MACH_MOTION').value or 0) > 0:
            return None         # the motion gives the reference flow
        mach = float(run.case.get('MACH_NUMBER').value)
    except (KeyError, TypeError, ValueError):
        return None
    return mach if 0 < mach < 1e-6 else None


def _center_note(run, selected, center):
    """The centre that was used, and the one of the case where it is another."""
    m = _metre(run)
    used = f'Moments are taken about {_point(center)} {m}, '
    other = {name: run.origins[name] for name in selected if not np.allclose(run.origins[name], center, atol=1e-12)}
    if not other:
        return used + 'the centre of the case.'
    if len({tuple(v) for v in run.origins.values()}) == 1:
        return used + f'not about {_point(next(iter(other.values())))} {m}, the centre of the case.'
    return used + 'not about the centre of the case for ' + ', '.join(
        f'{name} {_point(value)} {m}' for name, value in other.items()) + '.'


def _compute(window, options, over_time, qc):
    from su2flow_ui.services.results_api import _quantity_p4 as p4
    run = force_run(window)
    selected = [unquote(token.removeprefix('boundary:'), errors='strict')
                for token in qc.words(options.get('boundaries'))]
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= set(run.markers):
        raise ValueError('Select distinct boundaries from the monitored boundaries of this run.')
    if str(options.get('displayUnit') or '').strip():
        raise ValueError('Use native units for the force report.')
    axes, center, values = _axes(qc, options, run.dimension)
    torque, omega = p4.rotationAxis(values), p4.rotationOmega(values)
    if omega is not None and torque is None:
        raise ValueError('Enter a rotation axis for power.')
    data, missing = _table(run), ''
    walls = data is None
    if walls:
        frames = _wall_frames(window, options, run, over_time)
    else:
        frames = _selected(window, options, _stamps(run, data), over_time)
    series = []
    for stamp, i in frames:
        time = None if stamp is None else float(stamp)
        (raw, ref), why = _reference(run, data, None if walls else i)
        if walls:
            coeff, missing = force_scale.wall_loads(window, run, i, selected, center)
            parts, momentum = True, False
        else:
            step = None if stamp is None else data['Time_Iter'][i]
            parts = _breakdown(run, step, raw, None if ref is None else ref/raw)
            coeff, momentum = _loads(run, data, i, selected, center, parts)
        projected = np.column_stack((coeff[:,:3] @ axes[:2].T, coeff[:,3:] @ axes[2]))
        if ref is None:
            if time is not None:
                series.append([time, *projected[0].tolist()])
            continue
        dimensional = projected * [ref, ref, ref*run.length]
        if not np.isfinite(dimensional).all():
            raise ValueError('The selected force scale exceeds the numeric range.')
        if time is not None:
            series.append([time, *projected[0].tolist(), *dimensional[0].tolist()])
    if ref is None:
        return _coefficients(qc, run, selected, axes, center, projected, coeff, parts, series, time, why, missing, walls,
                             over_time)
    components = coeff * ref
    components[:,3:] *= run.length
    rows = []
    force, moment, power = force_scale.units(run.case, run.dimension)
    labels = ['F drag','F lift','M pitch','Fx','Fy','Fz','Mx','My','Mz']
    quantities = [*dimensional.T, *components.T]
    units = [force,force,moment,force,force,force,moment,moment,moment]
    if torque is not None:
        torque_values = components[:,3:] @ torque
        labels.append('Torque about axis')
        quantities.append(torque_values)
        units.append(moment)
        if omega is not None:
            labels.append('Power (torque × ω)')
            quantities.append(torque_values*omega)
            units.append(power)
    for label, unit, row in zip(labels, units, quantities):
        if not np.isfinite(row).all():
            raise ValueError('Invalid force or moment value.')
        cells = row.tolist() if parts else [float(row[0]), 'unavailable', 'unavailable']
        rows.append([f'{label} [{unit}]', *cells])
    names = ['Cd','Cl','Cm']
    summary = ' · '.join(f'{name} {qc.fmt(value, 4)}' for name, value in zip(names, projected[0]))
    notes = _notes(run, selected, axes, center, walls, missing)
    if run.dimension == 2 and values.get('specificationMethod') == 'AoA_AoS' and float(values.get('AoS') or 0):
        notes.append('The solver ignores the sideslip angle in 2D, so this report does too.')
    if data is not None:
        notes.append('Pressure and friction use six-decimal breakdown coefficients.' if parts
                     else 'No matching force breakdown at this step. Only the totals are available.')
    if momentum:
        notes.append('The solver includes momentum flux in the total alongside pressure and friction.')
    if run.case.get('GRID_MOVEMENT').value == 'ROTATING_FRAME':
        notes.append('Rotating frame: the solver gives forces and moments of the absolute velocity in the fixed axes of the mesh.')
        through = [name for name in selected if name in _open_boundaries(run.case)]
        if through:
            notes.append(f'{", ".join(through)}: the solver does not subtract the grid velocity from the mass flow in this '
                         'momentum force. It is exact only where the rotation does not cross the boundary, for example '
                         'on a plane at right angles to the rotation axis.')
    result = qc.QuantityResult('force', ['', 'Total', 'Pressure', 'Viscous'], ['']*4, rows,
                               time=time, lastValue=summary, summary=summary, notes=notes,
                               prefixRows=[[key, float(val), '', ''] for key, val in zip(names, projected[0])])
    result.computedOverTime = len(series) > 1
    if series and (over_time or result.computedOverTime):
        result.seriesHeaders = ['Time', *names, *labels[:3]]
        result.seriesUnits = ['s', '-', '-', '-', force, force, moment]
        result.series = series
    return result


def compute(window, options, *, overTime=False):
    from su2flow_ui.services.results_api import _quantity as qc
    try:
        if not isinstance(options, dict) or type(overTime) is not bool:
            raise ValueError('Supply force options and a boolean over-time setting.')
        with np.errstate(invalid='raise', over='raise', divide='raise'):
            return _compute(window, options, overTime, qc)
    except (ValueError, TypeError, IndexError, KeyError, ArithmeticError, OSError) as exc:
        raise qc.QuantityRefusal(str(exc)) from exc
