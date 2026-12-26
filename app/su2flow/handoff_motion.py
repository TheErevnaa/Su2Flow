"""Explicit whole-zone rotation from one authored FoamMesh axis."""
from math import hypot, isfinite, tau
from sys import float_info
from .mesh_setup import vector, assignments, tokens_for, frame_review

MODELS = ('ROTATING_FRAME', 'RIGID_MOTION', 'MOVING_WALL')


def axis(info):
    setup = info['manifest'].get('setup') or {}
    review = frame_review(setup)
    if review:
        raise ValueError(review)
    parts = setup.get('rotatingParts') or []
    if len(parts) != 1:
        raise ValueError('Select a mesh with exactly one rotating part.')
    xyz = vector(parts[0].get('axis'))
    length = hypot(*xyz)
    if not length or not isfinite(length):
        raise ValueError('The rotation axis must have a finite nonzero length.')
    return [v / length for v in xyz]


def preview(info, case, model, speed, unit='rad/s', *, draft_walls=None):
    direction = axis(info)
    if model not in MODELS:
        raise ValueError('Choose a rotating frame, rigid motion or moving walls.')
    if model == 'RIGID_MOTION' and (not case.get('TIME_DOMAIN').value
                                   or case.get('TIME_MARCHING').value in ('NO','STEADY')):
        raise ValueError('Choose time-dependent marching before enabling rigid grid motion.')
    if model == 'RIGID_MOTION' and sum(v != 0 for v in direction) != 1:
        raise ValueError('The solver applies successive finite rotations. Use one Cartesian axis for rigid motion.')
    if model == 'RIGID_MOTION' and case.is_set('ITER','master'):
        raise ValueError('Remove ITER and configure TIME_ITER for time-dependent rigid motion.')
    if model == 'RIGID_MOTION' and float(case.get('TIME_STEP').value) <= 0 and not float(case.get('UNST_CFL_NUMBER').value):
        raise ValueError('Set a positive TIME_STEP or unsteady CFL for rigid motion.')
    if unit not in ('rad/s','rpm'):
        raise ValueError('Use rad/s or rpm.')
    if type(speed) not in (float,int) or abs(speed) > float_info.max or not isfinite(speed) or speed == 0:
        raise ValueError('Enter one signed, nonzero finite speed.')
    spin = speed * (tau / 60 if unit == 'rpm' else 1.)
    rate = [spin * v if v else 0. for v in direction]
    if not any(rate):
        raise ValueError('Speed is too small to represent in rad/s.')
    if not case.is_set('MOTION_ORIGIN','master'):
        raise ValueError('Set the motion origin on the Dynamic Mesh page first.')
    origin = [float(x) for x in case.get('MOTION_ORIGIN').value]
    moving = tokens_for(case, 'MARKER_MOVING')
    kinds = tokens_for(case, 'SURFACE_MOVEMENT')
    known = {p['name'] for p in info['manifest']['patches']}
    if any(name not in known for name in moving):
        raise ValueError('Existing moving boundaries are missing from this revision.')
    if model == 'MOVING_WALL':
        part = info['manifest']['setup']['rotatingParts'][0]
        names = [v.get('patch') if isinstance(v,dict) else v for v in part.get('walls') or []]
        if not names or any(n not in known for n in names) or len(set(names)) != len(names):
            raise ValueError('Review the rotating wall names in FoamMesh.')
        if (moving and moving != names) or (kinds and kinds != ['MOVING_WALL']*len(names)):
            raise ValueError('Existing surface motion differs. Review it on the Dynamic Mesh page first.')
        active = assignments(case)
        for name,condition in (draft_walls or {}).items():
            active[name] = [condition]
        for name in names:
            if active.get(name) not in (['MARKER_HEATFLUX'], ['MARKER_ISOTHERMAL'], ['MARKER_HEATTRANSFER']):
                raise ValueError(f'Assign a viscous wall condition to {name} first.')
        us = case.get('SYSTEM_MEASUREMENTS').value == 'US'
        if us:      # CConfig.cpp 5364-5368: SU2 divides this origin by 12 and does not convert MOTION_ORIGIN.
            origin = [v * 12 for v in origin]
        changes = {'MARKER_MOVING':names, 'SURFACE_MOVEMENT':['MOVING_WALL']*len(names),
                   'SURFACE_MOTION_ORIGIN':origin*len(names), 'SURFACE_ROTATION_RATE':rate*len(names)}
        note = 'Surface motion only. Review grid motion and translation. Walls · ' + ', '.join(names)
        if us:
            note += '. The surface origin is the motion origin in inches (feet × 12)'
    else:
        if len(moving) != len(kinds):
            raise ValueError('Review MARKER_MOVING and SURFACE_MOVEMENT together before changing grid motion.')
        changes = {'GRID_MOVEMENT':model, 'ROTATION_RATE':rate}
        note = 'Whole zone. Review MACH_MOTION, origin, moving walls and other motion rates.'
    return dict(axis=direction, origin=origin, rate_rad_s=rate, model=model,
                fields=[dict(key=k,value=v) for k,v in changes.items()],notice=note)


def request(window, model, speed, unit='rad/s', *, apply=False):
    import su2_results
    if not su2_results.active(window) or not getattr(window,'su2_handoff',None):
        raise ValueError('Load a FoamMesh project first.')
    if getattr(window,'su2_transform',None):
        raise ValueError('Review the transformed axis and origin on the Dynamic Mesh page.')
    session = window.su2_document.session
    result = preview(window.su2_handoff, session.case, model, speed, unit)
    if apply:
        if window.su2_job.active:
            raise ValueError('Finish the active solver run before changing mesh motion.')
        session.apply_fields(result['fields'])
    return result
