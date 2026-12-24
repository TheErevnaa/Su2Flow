"""Read-only SU2 8.6.0 force reports for the original Quantities form.

CFlowOutput::SetAerodynamicCoefficients writes CF*, CM* and RefForce.
CFlowOutput::WriteForcesBreakdown writes the pressure, friction and momentum
parts, rounded to six places. Never assign iteration indices as physical time.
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
from .run_status import successful_status
from .series import time_key


SOLVERS = ('EULER', 'NAVIER_STOKES', 'RANS')


@dataclass
class Run:
    path: Path
    case: object
    markers: tuple
    origins: dict
    dimension: int
    length: float


def _file(root, name):
    if not name or Path(name).name != name or any(c in name for c in '/\\:'):
        raise ValueError('Use local force report files in the matching SU2 run.')
    file = root / name
    if file.is_symlink() or file.resolve().parent != root or not file.is_file():
        raise ValueError(f'Missing or invalid SU2 run file {name}.')
    return file


def _verified_inputs(w):
    project = Path(w._project.path).resolve()
    folder = Path(w.su2_job.folder).resolve()
    if folder.parent != project/'SU2Runs':
        raise ValueError('Select a direct run from this project.')
    manifest = json.loads(_file(folder, 'manifest.json').read_text(encoding='utf8'))
    status = json.loads(_file(folder, 'run-status.json').read_text(encoding='utf8'))
    if (manifest['mode'] != 'direct' or manifest['version'] != '8.6.0'
            or not successful_status(folder, status)):
        raise ValueError('Select a completed SU2 8.6.0 direct run.')
    case = w.su2_document.session.case
    if len(w.su2_geometry[1].zones) != 1:
        raise ValueError('Select a single-zone SU2 run for the force report.')
    if Path(w.su2_geometry[0]).resolve() != project:
        raise ValueError('The selected mesh does not belong to the current project.')
    mesh = manifest['mesh']
    hashes = manifest['sha256']
    if (digest_of(w.su2_raw_mesh) != hashes[mesh]
            or sha256(_file(folder, mesh).read_bytes()).hexdigest() != hashes[mesh]):
        raise ValueError('The loaded mesh does not match the saved SU2 run.')
    saved = _file(folder, 'case.cfg').read_bytes()
    if (sha256(saved).hexdigest() != hashes['case.cfg']
            or saved.replace(b'\r\n', b'\n') != case.to_bytes('master').replace(b'\r\n', b'\n')
            or getattr(w.su2_document, 'pending', {})):
        raise ValueError('Load the matching run configuration and resolve pending edits.')
    return folder, case


def refusal(case):
    """Why SU2Flow gives no force report for this setup, or ''. The Rotating zone box follows the same rule.

    A steady rotating frame moves no node. SU2 keeps absolute velocities, the same wall forces and the
    same RefForce, which already holds MACH_MOTION (CEulerSolver.cpp 1452-1479)."""
    from .motion_inputs import moves
    if case.zone_scopes():
        return 'Select a single-zone SU2 run for the force report.'
    if (case.get('MATH_PROBLEM').value != 'DIRECT' or case.get('SYSTEM_MEASUREMENTS').value != 'SI'
            or case.get('SOLVER').value not in SOLVERS
            or case.get('REF_DIMENSIONALIZATION').value != 'DIMENSIONAL'
            or case.get('GRID_MOVEMENT').value not in ('NONE', 'ROTATING_FRAME') or case.get('DEFORM_MESH').value
            or moves(case)
            or case.get('AXISYMMETRIC').value):
        return ('Use a dimensional SI compressible flow case that is stationary or has a rotating frame '
                'for verified force units.')
    if case.get('GRID_MOVEMENT').value == 'ROTATING_FRAME' and case.get('RAMP_MOTION_FRAME').value:
        return 'The force report does not support a ramped frame (RAMP_MOTION_FRAME= YES).'
    return ''


def _checked_run(w):
    folder, case = _verified_inputs(w)
    if refusal(case):
        raise ValueError(refusal(case))
    markers = tuple(case.get('MARKER_MONITORING').value or ())
    zone = w.su2_geometry[1].zones[0]
    if not markers or len(set(markers)) != len(markers) or not set(markers) <= set(zone.marker_names()):
        raise ValueError('Select distinct mesh boundaries for MARKER_MONITORING.')
    length = float(case.get('REF_LENGTH').value)
    if not math.isfinite(length) or length <= 0:
        raise ValueError('Use a positive REF_LENGTH for moment scaling.')
    coords = []
    for key in 'XYZ':
        origin = case.get('REF_ORIGIN_MOMENT_'+key).value or (0.,)
        if len(origin) not in (1, len(markers)):
            raise ValueError('Specify one moment origin or one per monitored boundary.')
        coords.append([float(x) for x in origin] * (len(markers) if len(origin) == 1 else 1))
    origins = dict(zip(markers, np.array(coords).T))
    if not np.isfinite(coords).all():
        raise ValueError('Use finite moment origins.')
    return Run(folder, case, markers, origins, zone.ndime, length)


def _run(window):
    if not getattr(getattr(window, 'su2_job', None), 'folder', None):
        raise ValueError('Select a completed SU2 8.6.0 run with aerodynamic history.')
    try:
        return _checked_run(window)
    except (AttributeError, OSError, KeyError, TypeError, IndexError, json.JSONDecodeError) as exc:
        raise ValueError('Load the original configuration and mesh for a verified SU2 run.') from exc


def boundary_choices(window):
    return [('boundary:'+quote(name, safe=''), name) for name in _run(window).markers]


def reference_text(window):
    try:
        run = _run(window)
        return f'SU2 {run.path.name} · RefForce from history · REF_LENGTH {run.length:g} m'
    except ValueError as exc:
        return str(exc)


def _history(run):
    from .output_names import history_name, output_path
    from .run_tables import positioned_history
    path = output_path(run.path,history_name(run.case))
    data = positioned_history(path) if path.suffix=='.dat' else columns(path)
    if 'RefForce' not in data or not np.all(np.isfinite(data['RefForce']) & (data['RefForce'] > 0)):
        raise ValueError('Include AERO_COEFF with positive RefForce in the SU2 CSV history.')
    if not run.case.get('TIME_DOMAIN').value:
        return data, [(None, len(data['RefForce'])-1)]
    times, steps = data.get('Cur_Time'), data.get('Time_Iter')
    if (times is None or steps is None or not np.isfinite(times).all() or not np.isfinite(steps).all()
            or np.any(np.diff(times) <= 0) or np.any(np.diff(steps) <= 0)
            or np.any(steps < 0) or np.any(steps != np.floor(steps))):
        raise ValueError('Include a unique, increasing Cur_Time and Time_Iter per SU2 output frame.')
    return data, [(time_key(t), i) for i, t in enumerate(times)]


def seconds(window):
    try:
        return [stamp for stamp, _ in _history(_run(window))[1] if stamp is not None]
    except OSError as exc:
        raise ValueError('Cannot read this run’s SU2 history.') from exc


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


def _breakdown(run, step, reference):
    if not run.case.get('WRT_FORCES_BREAKDOWN').value:
        return {}
    name = str(run.case.get('BREAKDOWN_FILENAME').value)
    if step is not None:
        name = f'{name.removesuffix(".dat")}_{int(step):05d}.dat'
    if not (run.path / Path(name).name).exists():
        return {}
    text = _file(run.path, name).read_text(encoding='utf8')
    factors = re.search(r'non-dimensional factor:\s*([^,]+), and the reference factor:\s*(\S+)', text)
    if ('Release 8.6.0' not in text or not factors or float(factors[2]) != 1
            or not math.isclose(float(factors[1]), reference, abs_tol=5.1e-7, rel_tol=1e-9)):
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


def defaults(window, given={}):
    """Directions of a new report. They give CD, CL and CMy (CMz in 2D) of the SU2 history for the loaded case.

    ``given`` are the options a caller sets itself: its own directions or angles are never mixed with
    the angles of the case."""
    dim = dimension(window)
    if dim not in (2, 3):
        return {}
    axes = {name + axis for name in ('drag', 'lift', 'pitch') for axis in 'XYZ'}
    data = dict(liftX='0', liftY='1', liftZ='0') if dim == 2 else dict(liftX='0', liftY='0', liftZ='1')
    turn = 0.
    document = getattr(window, 'su2_document', None)
    if given.get('specificationMethod') == 'AoA_AoS':
        turn = float(given.get('AoS') or 0)
    elif document is not None and not (axes | {'specificationMethod', 'AoA', 'AoS'}) & set(given):
        case = document.session.case
        if case.get('SOLVER').value in SOLVERS:
            alpha, beta = (float(case.get(key).value or 0) for key in ('AOA', 'SIDESLIP_ANGLE'))
            turn = beta if dim == 3 else 0.
            if alpha or turn:
                data.update(specificationMethod='AoA_AoS', AoA=f'{alpha:.12g}', AoS=f'{turn:.12g}')
    if dim == 3 and not axes & set(given):      # else the pitch axis is drag x lift of the caller
        # SU2 takes CMy about the y axis of the mesh. The report turns the entered axis with the sideslip.
        b = math.radians(turn)
        data.update(pitchX=f'{math.sin(b):.12g}', pitchY=f'{math.cos(b):.12g}', pitchZ='0')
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


def _compute(window, options, over_time, qc):
    from su2flow_ui.services.results_api import _quantity_p4 as p4
    run = _run(window)
    selected = [unquote(token.removeprefix('boundary:'), errors='strict')
                for token in qc.words(options.get('boundaries'))]
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= set(run.markers):
        raise ValueError('Select distinct boundaries from this run’s MARKER_MONITORING list.')
    if str(options.get('displayUnit') or '').strip():
        raise ValueError('Use native SI units for the SU2 force report.')
    axes, center, values = _axes(qc, options, run.dimension)
    torque, omega = p4.rotationAxis(values), p4.rotationOmega(values)
    if omega is not None and torque is None:
        raise ValueError('Enter a rotation axis for power.')
    data, stamps = _history(run)
    frames = _selected(window, options, stamps, over_time)
    series = []
    for stamp, i in frames:
        time = None if stamp is None else float(stamp)
        ref = float(data['RefForce'][i])
        step = None if stamp is None else data['Time_Iter'][i]
        parts = _breakdown(run, step, ref)
        coeff, momentum = _loads(run, data, i, selected, center, parts)
        projected = np.column_stack((coeff[:,:3] @ axes[:2].T, coeff[:,3:] @ axes[2]))
        dimensional = projected * [ref, ref, ref*run.length]
        if not np.isfinite(dimensional).all():
            raise ValueError('The selected force scale exceeds the numeric range.')
        if time is not None:
            series.append([time, *projected[0].tolist(), *dimensional[0].tolist()])
    components = coeff * ref
    components[:,3:] *= run.length
    rows = []
    force, moment = ('N','N·m') if run.dimension == 3 else ('N/m','N·m/m')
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
            units.append('W' if run.dimension == 3 else 'W/m')
    for label, unit, row in zip(labels, units, quantities):
        if not np.isfinite(row).all():
            raise ValueError('Invalid force or moment value.')
        cells = row.tolist() if parts else [float(row[0]), 'unavailable', 'unavailable']
        rows.append([f'{label} [{unit}]', *cells])
    names = ['Cd','Cl','Cm']
    summary = ' · '.join(f'{name} {qc.fmt(value, 4)}' for name, value in zip(names, projected[0]))
    notes = [f'SU2 8.6.0 · {run.path.name} · {", ".join(selected)}',
             f'Pitch axis {axes[2].tolist()} · centre {center.tolist()} m · REF_LENGTH {run.length:g} m.',
             'Total coefficients use the selected directions and moment centre.']
    if run.dimension == 2 and values.get('specificationMethod') == 'AoA_AoS' and float(values.get('AoS') or 0):
        notes.append('SU2 ignores the sideslip angle in 2D, so this report does too.')
    notes.append('Pressure and friction use six-decimal SU2 breakdown coefficients.' if parts
                 else 'No matching force breakdown at this step. Only the totals are available.')
    if momentum:
        notes.append('SU2 includes momentum flux in the total alongside pressure and friction.')
    if run.case.get('GRID_MOVEMENT').value == 'ROTATING_FRAME':
        notes.append('Rotating frame: SU2 gives forces and moments of the absolute velocity in the fixed axes of the mesh.')
        through = [name for name in selected if name in _open_boundaries(run.case)]
        if through:
            notes.append(f'{", ".join(through)}: SU2 does not subtract the grid velocity from the mass flow in this '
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
