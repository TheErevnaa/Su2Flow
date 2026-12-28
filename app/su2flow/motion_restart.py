"""What a continued run needs when its mesh moves.

SU2 8.6.0 stores the node positions of a moving mesh in its restart files, but not where the centres of the motion are.
It moves them in memory in every time step: MOTION_ORIGIN and the moment centres with a rigid motion
(CVolumetricMovement.cpp 481-1007), SURFACE_MOTION_ORIGIN and the moment centres with a DEFORMING surface
(CMeshSolver.cpp 969-1532). A continued run must therefore begin with the moved centres. ``moved`` repeats those
steps. Everything else in the formulas depends on the time alone, and SU2 counts the time on from RESTART_ITER.

For a mesh whose nodes stay or follow a given surface, SU2 also wants the last positions as CSV tables
(CFVMFlowSolverBase.inl 1022). ``positions`` makes them from the restart files.
"""
from math import cos, sin
from pathlib import Path
import re
import struct

from .motion_inputs import AEROELASTIC, _get, kinds

MOMENT = ('REF_ORIGIN_MOMENT_X', 'REF_ORIGIN_MOMENT_Y', 'REF_ORIGIN_MOMENT_Z')
CENTRES = ('MOTION_ORIGIN', 'SURFACE_MOTION_ORIGIN', *MOMENT)


def refusal(case, scope):
    """Why SU2 cannot continue the motion of a zone, or ''."""
    get = _get(case, scope)
    if set(kinds(get)) & set(AEROELASTIC):
        from .aeroelastic_restart import refusal as aeroelastic
        return aeroelastic(case, scope)
    if (get('GRID_MOVEMENT') == 'RIGID_MOTION' and any(get('TRANSLATION_RATE') or ())
            and get('INC_NONDIM' if str(get('SOLVER')).startswith('INC_') else 'REF_DIMENSIONALIZATION') not in (None, 'DIMENSIONAL')):
        return ('SU2 multiplies TRANSLATION_RATE by a scaled time in this case, so the moved centre is not known. '
                'Use DIMENSIONAL reference values to continue.')
    return ''


def centres(case, scope):
    """The centres as they are set, to see whether they were changed after a run."""
    from .aeroelastic_restart import RATES, first_order
    get = _get(case, scope)
    return {key: [float(v) for v in value] if isinstance(value, (tuple, list)) else None
            for key in dict.fromkeys((*CENTRES, *(RATES if first_order(case, scope) else ()))) for value in (get(key),)}


def _matrix(turn):
    a, b, c = turn
    return ((cos(b)*cos(c), sin(a)*sin(b)*cos(c)-cos(a)*sin(c), cos(a)*sin(b)*cos(c)+sin(a)*sin(c)),
            (cos(b)*sin(c), sin(a)*sin(b)*sin(c)+cos(a)*cos(c), cos(a)*sin(b)*sin(c)-sin(a)*cos(c)),
            (-sin(b), sin(a)*cos(b), cos(a)*cos(b)))


def _turned(point, centre, matrix, plane, flat):
    """A point after the turn of one step. ``plane``: a case in two dimensions. ``flat``: its z is not touched."""
    r = [p-c for p, c in zip(point, centre)]
    if plane:
        r[2] = 0.
    new = [c+sum(m*v for m, v in zip(row, r)) for c, row in zip(centre, matrix)]
    if plane and flat:
        new[2] = point[2]
    return new


def _lines(value, count):
    """Three numbers for each marker. SU2 takes zeros for a list that is not set."""
    value = [float(v) for v in value or ()] or [0.]*3*count
    return [value[3*i:3*i+3] for i in range(count)]


def _text(value):
    return '( '+', '.join('%.17g' % v for v in value)+' )'


def moved(case, scope, begin, end, dimension, order=(), surfaces=True):
    """{key: text} of the centres at the start of time step ``end``. The case has those at the start of ``begin``.

    ``order`` names the boundaries as the mesh lists them: SU2 moves all centres with the last moving one.
    With several zones SU2 does not apply DEFORMING surfaces, so ``surfaces`` is False there."""
    get = _get(case, scope)
    us = 12. if get('SYSTEM_MEASUREMENTS') == 'US' else 1.      # boundary centres in inches (CConfig.cpp 5350-5367)
    dt, plane = float(get('TIME_STEP')), dimension == 2
    watched = [m for m in get('MARKER_MONITORING') or () if m != 'NONE']
    given = [[float(v) for v in get(key) or ()] or [0.] for key in MOMENT]
    moments = [[row[i] if len(row) > 1 else row[0] for row in given] for i in range(max(map(len, given)))] if watched else []
    moments = [[v/us for v in row] for row in moments]
    three = lambda key: [float(v) for v in get(key) or (0, 0, 0)]
    rigid = get('GRID_MOVEMENT') == 'RIGID_MOTION'
    motions = kinds(get)
    chosen = [i for i, kind in enumerate(motions) if kind == 'DEFORMING'] if surfaces else []
    if rigid:
        rate, turn, omega, ampl = map(three, ('TRANSLATION_RATE', 'ROTATION_RATE', 'PLUNGING_OMEGA', 'PLUNGING_AMPL'))
        origins, free, last = [three('MOTION_ORIGIN')], [True], 0
    elif chosen:
        markers = [str(m) for m in get('MARKER_MOVING')]
        place = {name: i for i, name in enumerate(order)}
        last = max(chosen, key=lambda i: place.get(markers[i], -1))
        rate, turn, omega, ampl = (_lines(get('SURFACE_'+key), len(markers))[last] for key in (
            'TRANSLATION_RATE', 'ROTATION_RATE', 'PLUNGING_OMEGA', 'PLUNGING_AMPL'))
        origins = [[v/us for v in row] for row in _lines(get('SURFACE_MOTION_ORIGIN'), len(markers))]
        free = [int(v) == 1 for v in get('MOVE_MOTION_ORIGIN') or [0]*len(markers)]
    else:
        return {}
    if not any(turn) and not any(rate) and not any(a and w for a, w in zip(ampl, omega)):
        return {}
    matrix = _matrix([v*dt for v in turn])
    for step in range(max(begin, 1), end):
        for part in ([v*dt for v in rate], [-a*(sin(w*step*dt)-sin(w*(step-1)*dt)) for a, w in zip(ampl, omega)]):
            centre = list(origins[last])
            for i, move in enumerate(free):
                if move:            # with several surfaces SU2 adds the shift to one running centre
                    centre = [c+d for c, d in zip(centre, part)]
                    origins[i] = list(centre)
            moments = [[c+d for c, d in zip(row, part)] for row in moments]
        if any(turn):
            centre = list(origins[last])
            if not rigid:
                origins = [_turned(row, centre, matrix, plane, True) if move else row for row, move in zip(origins, free)]
            moments = [_turned(row, centre, matrix, plane, not rigid) for row in moments]
    out = {}
    if rigid:
        out['MOTION_ORIGIN'] = _text(origins[0])
    elif any(free):
        out['SURFACE_MOTION_ORIGIN'] = _text([v*us for row in origins for v in row])
    for i, key in enumerate(MOMENT if moments else ()):
        out[key] = _text([row[i]*us for row in moments])
    return out


def positions(path, full=False):
    """The CSV table with the node positions of a binary restart file, or with all of its fields."""
    import numpy as np
    with Path(path).open('rb') as stream:
        magic, width, points, precision, _ = struct.unpack('<5i', stream.read(20))
        names = [stream.read(33).split(b'\0')[0].decode('latin-1') for _ in range(width)]
        count = 3 if names[2:3] == ['z'] else 2
        if magic != 535532 or names[:2] != ['x', 'y']:
            raise ValueError(f'{Path(path).name} has no node positions.')
        data = np.fromfile(stream, '<f4' if precision == 4 else '<f8', width*points)
    if len(data) != width*points:
        raise ValueError(f'{Path(path).name} is not complete.')
    count = width if full else count
    rows = data.reshape(points, width)[:, :count].tolist()
    line = '%d'+',%.17g'*count
    head = ','.join(f'"{name}"' for name in ('PointID', *names[:count]))
    return '\n'.join((head, *(line % (i, *row) for i, row in enumerate(rows)), '')).encode('ascii')


def outline(raw):
    """(dimension, names of the boundaries in their order) of a native mesh."""
    found = re.search(rb'(?mi)^[ \t]*NDIME[ \t]*=[ \t]*(\d)', raw)
    names = [m[1].strip().decode('latin-1') for m in re.finditer(rb'(?mi)^[ \t]*MARKER_TAG[ \t]*=([^\r\n]*)', raw)]
    return int(found[1]) if found else 3, names
