"""The pitch and plunge that an AEROELASTIC run needs to go on.

SU2 8.6.0 keeps the state of the typical section in its memory only: the displacement and speed of two modes at the last
two time steps (CConfig.hpp 1045). It has no file and no setting for them. They follow from the saved node positions: the
surface moves as a rigid body about the elastic axis (CSurfaceMovement.cpp 3331), so four steps give two displacements and,
with the time scheme of CSolver.cpp 2755-2790, two speeds. run_su2.py puts them back before the first iteration.
"""
from math import atan2, cos, sin, sqrt
from pathlib import Path
import re
import struct

KEYS = ('FLUTTER_SPEED_INDEX', 'PLUNGE_NATURAL_FREQUENCY', 'PITCH_NATURAL_FREQUENCY', 'AIRFOIL_MASS_RATIO', 'CG_LOCATION',
        'RADIUS_GYRATION_SQUARED')         # the order in CConfig
STEPS = 4
RATES = ('SURFACE_MOTION_ORIGIN', 'SURFACE_TRANSLATION_RATE', 'SURFACE_ROTATION_RATE')
AXIS = ('REF_ORIGIN_MOMENT_X', 'REF_ORIGIN_MOMENT_Y')


def _get(case, scope):
    from .motion_inputs import _get
    return _get(case, scope)


def used(case, scope):
    from .motion_inputs import AEROELASTIC, kinds
    return bool(set(kinds(_get(case, scope))) & set(AEROELASTIC))


def constants(case, scope):
    return [float(_get(case, scope)(key)) for key in KEYS]


def refusal(case, scope):
    """Why this aeroelastic zone cannot go on, or ''."""
    get = _get(case, scope)
    # SU2 gives wrong numbers for both, so motion_inputs.audit refuses them before the run.
    if get('GRID_MOVEMENT') == 'RIGID_MOTION':
        return ('SU2 moves a RIGID_MOTION mesh with an AEROELASTIC surface too far, so the results are wrong and cannot be continued. '
                'Use GRID_MOVEMENT= NONE and start a new run.')
    if get('DEFORM_MESH'):
        return ('SU2 puts an AEROELASTIC surface back in every time step with DEFORM_MESH= YES, so the results are wrong and cannot be '
                'continued. Use DEFORM_MESH= NO and start a new run.')
    try:
        _time_scale(get)
        modes(constants(case, scope))
    except (ValueError, TypeError, ZeroDivisionError) as exc:
        return str(exc) if str(exc).startswith('Use DIMENSIONAL') else 'Correct the AEROELASTIC settings to continue.'
    return ''


def _time_scale(get):
    """The reference time of SU2 (CEulerSolver.cpp 1034-1057). Its reference length is 1."""
    kind = get('REF_DIMENSIONALIZATION') or 'DIMENSIONAL'
    if kind == 'DIMENSIONAL':
        return 1.
    if get('FLUID_MODEL') not in (None, 'STANDARD_AIR') or get('FREESTREAM_OPTION') not in (None, 'TEMPERATURE_FS'):
        raise ValueError('Use DIMENSIONAL reference values to continue an AEROELASTIC run with this fluid.')
    chord, mach = _chord(get), float(get('MACH_NUMBER'))
    sound = float(get('FLUTTER_SPEED_INDEX'))*chord/2*float(get('PITCH_NATURAL_FREQUENCY'))*sqrt(float(get('AIRFOIL_MASS_RATIO')))/mach
    speed = {'FREESTREAM_PRESS_EQ_ONE': sound/sqrt(1.4), 'FREESTREAM_VEL_EQ_MACH': sound, 'FREESTREAM_VEL_EQ_ONE': sound*mach}[kind]
    return 1/speed


def _chord(get):
    return float(get('REYNOLDS_LENGTH') or 1)/_inches(get)


def _inches(get):
    return 12. if get('SYSTEM_MEASUREMENTS') == 'US' else 1.      # CConfig.cpp 5354-5372, CPhysicalGeometry.cpp 107


def modes(values):
    """The two mode shapes (CSolver.cpp 2616-2686)."""
    _, w_h, w_a, _, x, r2 = values
    r, w = sqrt(r2), w_h/w_a
    aux = sqrt(r2*w**4-2*r2*w*w+r2+4*x*x*w*w)
    if r2 <= x*x:
        raise ValueError('RADIUS_GYRATION_SQUARED')
    out = []
    for sign in (1, -1):
        shape = (r*(r-r*w*w+sign*aux)/(2*x*w*w), 1.)
        size = sqrt(shape[0]*(shape[0]+x*shape[1])+shape[1]*(x*shape[0]+r2*shape[1]))
        out.append((shape[0]/size, shape[1]/size))
    return out


def _numbers(raw, nodes, dimension):
    """Coordinates of these nodes in a native mesh of one zone. SU2 counts the lines, it does not read the point number."""
    found = re.search(rb'(?mi)^[ \t]*NPOIN[ \t]*=[ \t]*(\d+)[^\n]*\n', raw)
    if not found:
        raise ValueError('The mesh has no NPOIN section.')
    left, end, at, out = max(nodes)+1, len(raw), found.end(), {}
    number = 0
    while number < left and at < end:
        stop = raw.find(b'\n', at)
        stop = end if stop < 0 else stop
        if number in nodes or raw[at:at+1] in b'%\r\n':
            row = raw[at:stop].split()
            if row and not row[0].startswith(b'%'):
                out[number] = [float(v) for v in row[:dimension]]
                number += 1
        else:
            number += 1
        at = stop+1
    if len(out) != len(nodes):
        raise ValueError('The mesh has fewer nodes than its boundaries name.')
    return out


def _saved(path, nodes):
    """x and y of these nodes in a binary restart file."""
    import numpy as np
    with Path(path).open('rb') as stream:
        magic, width, points, precision, _ = struct.unpack('<5i', stream.read(20))
        names = [stream.read(33).split(b'\0')[0] for _ in range(width)]
        if magic != 535532 or names[:2] != [b'x', b'y'] or max(nodes) >= points:
            raise ValueError(f'{Path(path).name} has no node positions.')
        size = 4 if precision == 4 else 8
        if Path(path).stat().st_size < stream.tell()+size*width*points:
            raise ValueError(f'{Path(path).name} is not complete.')
        data = np.memmap(path, f'<f{size}', 'r', stream.tell(), (points, width))
        return np.array(data[nodes, :2], 'f8')


def placed(rest, now, axis):
    """(rise of the elastic axis, turn) of a rigid body from its nodes at rest and now."""
    import numpy as np
    middle, there = rest.mean(axis=0), now.mean(axis=0)
    a, b = rest-middle, now-there
    turn = atan2(float((a[:, 0]*b[:, 1]-a[:, 1]*b[:, 0]).sum()), float((a*b).sum()))
    arm = np.asarray(axis)-middle
    turned = np.array([cos(turn)*arm[0]-sin(turn)*arm[1], sin(turn)*arm[0]+cos(turn)*arm[1]])
    if len(rest) > 1 and abs(b-np.column_stack((cos(turn)*a[:, 0]-sin(turn)*a[:, 1], sin(turn)*a[:, 0]+cos(turn)*a[:, 1]))).max() > 1e-5*abs(a).max():
        raise ValueError('An AEROELASTIC surface of the last run does not have its shape any more, so its pitch is not known.')
    return float((there+turned)[1]-axis[1]), turn


def _axes(get, count):
    us = _inches(get)
    rows = [[float(v)/us for v in get(key) or ()] or [0.] for key in AXIS]
    return [[row[i] if len(row) > 1 else row[0] for row in rows] for i in range(count)]


def watched(get):
    return [str(m) for m in get('MARKER_MONITORING') or () if m != 'NONE']


def displacements(case, scope, raw, paths):
    """For each file the [plunge, pitch] of each monitored boundary, with the sign and scale of SU2."""
    import numpy as np
    from .motion_inputs import marker_points
    get = _get(case, scope)
    names = watched(get)
    parts, dimension = [], 2
    for name in names:
        points, dimension = marker_points(raw.splitlines(), [name])
        parts.append(sorted(points))
    every = set().union(*map(set, parts))
    rest = _numbers(raw, every, dimension)
    us, half = _inches(get), _chord(get)/2
    axes, out = _axes(get, len(names)), []
    for path in paths:
        step = []
        for nodes, axis in zip(parts, axes):
            rise, turn = placed(np.array([rest[n][:2] for n in nodes])/us, _saved(path, nodes), axis)
            step.append([-rise/half, -turn])
        out.append(step)
    return out


def state(case, scope, rows):
    """What run_su2.py writes. ``rows``: [plunge, pitch] of each boundary at the last four steps, oldest first."""
    get = _get(case, scope)
    values = constants(case, scope)
    (a, c), (b, d) = modes(values)          # plunge = a*first + b*second, pitch = c*first + d*second
    dt = float(get('TIME_STEP'))/_time_scale(get)*values[2]
    det = a*d-b*c
    count = len(rows[-1])
    now, before = [], []
    for i in range(count):
        x = [[(d*h-b*p)/det, (a*p-c*h)/det] for h, p in (row[i] for row in rows)]
        speed = lambda k: [(3*x[k][m]-4*x[k-1][m]+x[k-2][m])/(2*dt) for m in (0, 1)]
        now.append([x[3], speed(3)])
        before.append([x[2], speed(2)])
    return dict(constants=values, n=now, n1=before, plunge=[r[0] for r in rows[-1]], pitch=[r[1] for r in rows[-1]])


def axes_text(case, scope, last):
    """REF_ORIGIN_MOMENT_X and _Y at the end of the last step. SU2 moves the elastic axis with the plunge."""
    get = _get(case, scope)
    us, half = _inches(get), _chord(get)/2
    axes = [[x, y-plunge*half] for (x, y), (plunge, _) in zip(_axes(get, len(last)), last)]
    deep = [float(v) for v in get('REF_ORIGIN_MOMENT_Z') or ()] or [0.]        # SU2 wants three lists of one length
    axes = [[x*us, y*us, deep[i] if len(deep) > 1 else deep[0]] for i, (x, y) in enumerate(axes)]
    return {key: '( '+', '.join('%.17g' % row[i] for row in axes)+' )' for i, key in enumerate((*AXIS, 'REF_ORIGIN_MOMENT_Z'))}


def first_order(case, scope):
    return used(case, scope) and _get(case, scope)('TIME_MARCHING') == 'DUAL_TIME_STEPPING-1ST_ORDER'


def velocity_text(case, scope, rows):
    """The SURFACE_ rates that give the boundary its velocity at the start of a first-order run.

    SU2 then sets the velocity of the boundary nodes from these rates after it has read the files (CGeometry.cpp 4040),
    until the first aeroelastic iteration. It reads the files of a second-order run once more after that."""
    from .motion_inputs import AEROELASTIC, kinds
    get = _get(case, scope)
    names, motions = [str(m) for m in get('MARKER_MOVING') or ()], kinds(get)
    dt, us, half, seen = float(get('TIME_STEP')), _inches(get), _chord(get)/2, watched(get)
    axes = _axes(get, len(seen))
    lists = []
    for key in RATES:
        given = [float(v) for v in get(key) or ()] or [0.]*3*len(names)
        lists.append([given[3*i:3*i+3] for i in range(len(names))])
    for i, (name, kind) in enumerate(zip(names, motions)):
        if kind in AEROELASTIC:
            at = seen.index(name)
            (h0, p0), (h, p) = rows[-2][at], rows[-1][at]
            lists[0][i] = [axes[at][0]*us, (axes[at][1]-h*half)*us, 0.]
            lists[1][i] = [0., -(h-h0)*half/dt, 0.]
            lists[2][i] = [0., 0., -sin(p-p0)/dt]
    return {key: '( '+', '.join('%.17g' % v for row in rows for v in row)+' )' for key, rows in zip(RATES, lists)}


def series(case, scope, raw, files, steps, begin, past):
    """The displacements at the last four steps. ``files``: {step: file} of this run, ``past``: those before its start."""
    known = {begin-len(past)+i: row for i, row in enumerate(past)}
    wanted = range(steps-STEPS, steps)
    zero = [[0., 0.] for _ in watched(_get(case, scope))]
    need = [n for n in wanted if n >= 0 and n not in known]
    missing = [n for n in need if n not in files]
    if missing:
        raise ValueError(f'An AEROELASTIC run needs its last {STEPS} saved time steps to continue. Step {missing[0]} is not there.')
    known.update(zip(need, displacements(case, scope, raw, [files[n] for n in need]) if need else ()))
    return [known.get(n, zero) for n in wanted]
