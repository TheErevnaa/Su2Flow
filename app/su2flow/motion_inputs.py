"""Mesh motion rules and surface position files of SU2 8.6.0.

SU2 accepts several motion settings that it then ignores or overwrites. ``audit`` reports them before
a run. ``external_files`` and ``read_positions`` cover the files of SURFACE_MOVEMENT= EXTERNAL.
"""
import re

ITERATION='CIteration.cpp'
DEFORMED=('DEFORMING','AEROELASTIC','AEROELASTIC_RIGID_MOTION','EXTERNAL','EXTERNAL_ROTATION')
AEROELASTIC=('AEROELASTIC','AEROELASTIC_RIGID_MOTION')
EXTERNAL=('EXTERNAL','EXTERNAL_ROTATION')
FRAMES=('ROTATING_FRAME','STEADY_TRANSLATION')
DUAL=('DUAL_TIME_STEPPING-1ST_ORDER','DUAL_TIME_STEPPING-2ND_ORDER')
MANY=10000


def _get(case,scope='master'):
    def get(key):
        try:
            return case.get(key,scope).value
        except (KeyError,ValueError):
            return None
    return get


def kinds(get):
    """The surface motions in use. SU2 ignores the list without MARKER_MOVING."""
    value=get('SURFACE_MOVEMENT')
    return tuple(map(str,value)) if isinstance(value,(tuple,list)) and get('MARKER_MOVING') else ()


def moves(case,scope='master'):
    """True when SU2 writes new node positions at each time step."""
    get=_get(case,scope)
    if not get('TIME_DOMAIN'):
        return False
    return (get('GRID_MOVEMENT')=='RIGID_MOTION' or bool(get('DEFORM_MESH'))
            or any(kind in DEFORMED for kind in kinds(get)))


def still_beside_moving(case,scope):
    """True for a flow zone at rest that touches a zone with RIGID_MOTION in a run in time."""
    if scope=='master' or not case.zone_scopes():
        return False
    get=_get(case,scope)
    if not get('TIME_DOMAIN') or (get('GRID_MOVEMENT') or 'NONE')!='NONE' or moves(case,scope) or not get('MARKER_FLUID_INTERFACE'):
        return False
    return any(_get(case,other)('GRID_MOVEMENT')=='RIGID_MOTION' for other in case.zone_scopes() if other!=scope)


RATES=('SURFACE_MOTION_ORIGIN','SURFACE_TRANSLATION_RATE','SURFACE_ROTATION_RATE')
SWINGS=('MOVE_MOTION_ORIGIN','SURFACE_PITCHING_OMEGA','SURFACE_PITCHING_AMPL','SURFACE_PITCHING_PHASE',
        'SURFACE_PLUNGING_OMEGA','SURFACE_PLUNGING_AMPL')


def page_keys(case,scope='master'):
    """Two sets for the Dynamic Mesh page: keys that act although their settings group is about mesh design, and keys that
    SU2 does not read for the chosen motion (CIteration.cpp 65-181, CGeometry.cpp 4017-4058, CMeshSolver.cpp 683-692)."""
    get=_get(case,scope)
    used=set(kinds(get))
    idle=set()
    if get('GRID_MOVEMENT')=='STEADY_TRANSLATION':
        idle.update(('MOTION_ORIGIN','ROTATION_RATE'))
    if used and 'DEFORMING' not in used:
        idle.update(SWINGS)
        if 'MOVING_WALL' not in used:
            idle.update(RATES)
    return {'DV_FILENAME'} if used&set(EXTERNAL) else set(),idle


UNITS={**dict.fromkeys(('ROTATION_RATE','PITCHING_OMEGA','PLUNGING_OMEGA','SURFACE_ROTATION_RATE','SURFACE_PITCHING_OMEGA',
                        'SURFACE_PLUNGING_OMEGA','PLUNGE_NATURAL_FREQUENCY','PITCH_NATURAL_FREQUENCY'),('rad/s','rad/s')),
       **dict.fromkeys(('PITCHING_AMPL','PITCHING_PHASE','SURFACE_PITCHING_AMPL','SURFACE_PITCHING_PHASE'),('degrees','degrees')),
       **dict.fromkeys(('TRANSLATION_RATE','SURFACE_TRANSLATION_RATE','GUST_AMPL'),('m/s','ft/s')),
       **dict.fromkeys(('PLUNGING_AMPL','SURFACE_PLUNGING_AMPL','GUST_WAVELENGTH','GUST_BEGIN_LOC'),('m','ft')),
       # US cases read the surface origin in inches (CConfig.cpp 5350-5390). MOTION_ORIGIN is not converted.
       'MOTION_ORIGIN':('m','ft'),'SURFACE_MOTION_ORIGIN':('m','in'),'GUST_BEGIN_TIME':('s','s')}


def titled(case,key,label):
    """The label with the unit of a motion key. Other labels stay as they are."""
    unit=UNITS.get(key,(None,None))[_get(case)('SYSTEM_MEASUREMENTS')=='US']
    return f'{label} ({unit})' if unit else label


def _number(get,key,default=None):
    try:
        return float(get(key))
    except (TypeError,ValueError):
        return default


def rigid_rates(get):
    """The keys of a rigid mesh motion that is not zero."""
    out=[key for key in ('TRANSLATION_RATE','ROTATION_RATE') if any(get(key) or ())]
    for name in ('PITCHING','PLUNGING'):
        if any(a and w for a,w in zip(get(name+'_AMPL') or (),get(name+'_OMEGA') or ())):
            out.append(name+'_AMPL')
    return out


def audit(get,add,note,mode='direct',single=True):
    """``get(key)`` gives a value. ``add`` and ``note`` take (key, text, lines, source)."""
    if get('MATH_PROBLEM') not in (None,'DIRECT') or mode=='deformation':
        return
    if mode=='check':
        add=note            # The dry run of SU2 itself does not stop on these.
    grid=get('GRID_MOVEMENT') or 'NONE'
    surface=kinds(get)
    deformed=[kind for kind in surface if kind in DEFORMED]
    time=bool(get('TIME_DOMAIN'))
    # GRID_MOVEMENT can only hold NO_MOVEMENT, RIGID_MOTION, ROTATING_FRAME, STEADY_TRANSLATION and GUST.
    if 'AEROELASTIC_RIGID_MOTION' in surface:
        # Without a rigid motion the run is the same as with AEROELASTIC, number for number.
        if grid!='RIGID_MOTION' and rigid_rates(get):
            add('SURFACE_MOVEMENT','The solver never applies the rigid motion of AEROELASTIC_RIGID_MOTION. Its code tests '
                'GRID_MOVEMENT for a value that GRID_MOVEMENT cannot have. Use AEROELASTIC and set '
                +', '.join(rigid_rates(get))+' to zero.','100',ITERATION)
        else:
            note('SURFACE_MOVEMENT','SU2 8.6.0 treats AEROELASTIC_RIGID_MOTION as AEROELASTIC. It applies no rigid motion.','100',ITERATION)
    if set(surface)&set(AEROELASTIC) and time:
        if grid=='RIGID_MOTION':
            add('GRID_MOVEMENT','SU2 8.6.0 cannot combine RIGID_MOTION with an AEROELASTIC surface. It moves the mesh again in every '
                'inner iteration instead of once in a time step, and it clears the velocity of the surface. With 40 inner iterations '
                'the mesh turns 41 times as far as it should. Use GRID_MOVEMENT= NONE.','34-62, 104',ITERATION)
    lost=sorted(set(surface)&{*AEROELASTIC,*EXTERNAL})
    if lost and time and get('DEFORM_MESH') and single:
        add('DEFORM_MESH',f'SU2 8.6.0 cannot combine DEFORM_MESH= YES with an {lost[0]} surface. It puts the surface back to its first '
            'position in every time step, so the wall does not follow its motion. Use DEFORM_MESH= NO. SU2 deforms the mesh around this '
            'surface without it.','556','CMeshSolver.cpp')
    if 'EXTERNAL_ROTATION' in surface:
        add('SURFACE_MOVEMENT','The solver never applies the rotation of EXTERNAL_ROTATION. Its code tests GRID_MOVEMENT for a '
            'value that GRID_MOVEMENT cannot have. Use EXTERNAL and put the rotated positions in the files.','154',ITERATION)
    if grid=='RIGID_MOTION' and str(get('SOLVER')).startswith('FEM_'):
        add('GRID_MOVEMENT','The DG solver 8.6.0 ignores the RIGID_MOTION settings and moves the mesh with a fixed '
            'formula in y. Use a finite volume solver, ROTATING_FRAME or STEADY_TRANSLATION.','3363-3368',
            'CFEM_DG_EulerSolver.cpp')
    if deformed and time and get('TIME_MARCHING')=='TIME_STEPPING':
        add('TIME_MARCHING','A deforming mesh needs dual time stepping. With TIME_STEPPING the solver sets its grid velocity to zero '
            'and never moves an aeroelastic surface.','4095-4122','CGeometry.cpp')
    if 'DEFORMING' in deformed and len(set(deformed))>1:
        add('SURFACE_MOVEMENT','Do not combine DEFORMING with AEROELASTIC or EXTERNAL. The mesh solver of DEFORMING restores '
            'its own node positions after the other motion.','556','CMeshSolver.cpp')
    solver_mesh='DEFORMING' in deformed or bool(get('DEFORM_MESH'))
    if grid=='RIGID_MOTION' and solver_mesh and time and not set(surface)&set(AEROELASTIC):
        add('GRID_MOVEMENT','DEFORMING surfaces and DEFORM_MESH= YES discard RIGID_MOTION. The solver places each node at its first '
            'position plus the surface deformation. Give the surfaces the same motion instead.','556','CMeshSolver.cpp')
    if grid in FRAMES and time and single and (deformed or get('DEFORM_MESH')):
        add('GRID_MOVEMENT',f'A deforming mesh replaces the {grid} velocity with the velocity of the nodes. '
            'Use one of the two.','619-650' if solver_mesh else '4095-4122','CMeshSolver.cpp' if solver_mesh else 'CGeometry.cpp')
    if 'MOVING_WALL' in surface and time and single and (deformed or get('DEFORM_MESH')):
        add('SURFACE_MOVEMENT','A deforming mesh replaces the MOVING_WALL velocity with the velocity of the nodes. '
            'Use one of the two.','619-650' if solver_mesh else '4095-4122','CMeshSolver.cpp' if solver_mesh else 'CGeometry.cpp')
    _gust(get,add,note,grid,deformed)
    _scales(get,note,grid,surface)
    if set(surface)&set(AEROELASTIC):
        if not single:
            add('SURFACE_MOVEMENT','SU2 8.6.0 cannot run AEROELASTIC in a case with several zones. It stops with "Per Surface output group '
                'unknown: AEROELASTIC". Use a case with one zone.','168-180','CMultizoneOutput.cpp')
        _aeroelastic(get,add,note,surface)
    if set(surface)&set(EXTERNAL) and not str(get('DV_FILENAME') or '').strip():
        add('DV_FILENAME','Give the start of the surface position file names.','3512','CSurfaceMovement.cpp')


def _scales(get,note,grid,surface):
    """SU2 mixes scaled and unscaled numbers in three places. They agree only when the reference values are 1."""
    key='INC_NONDIM' if str(get('SOLVER')).startswith('INC_') else 'REF_DIMENSIONALIZATION'
    if get(key) in (None,'DIMENSIONAL') or not get('TIME_DOMAIN'):
        return
    if get('WIND_GUST'):
        note(key,'Use DIMENSIONAL with a gust. Otherwise the solver takes GUST_AMPL as a scaled velocity and moves the gust at the wrong speed.',
             '493-524, 604-608','CFluidIteration.cpp')
    if grid=='RIGID_MOTION' and any(get('TRANSLATION_RATE') or ()):
        note(key,'Use DIMENSIONAL with TRANSLATION_RATE in RIGID_MOTION. Otherwise the solver multiplies the rate by a scaled time.',
             '914-949','CVolumetricMovement.cpp')
    if set(surface)&set(AEROELASTIC):
        note(key,'Use DIMENSIONAL with AEROELASTIC. Otherwise the solver multiplies the frequencies in rad/s by a scaled time.',
             '2705-2708','CSolver.cpp')


def _gust(get,add,note,grid,deformed):
    source='CFluidIteration.cpp'
    if grid=='GUST' and not get('WIND_GUST'):
        add('WIND_GUST','GRID_MOVEMENT= GUST alone gives no gust. Set WIND_GUST= YES.','52',source)
    if not get('WIND_GUST'):
        return
    if 'MOVING_WALL' in kinds(get):
        # Set before the gust: GRID_MOVEMENT= GUST clears it, and without it the gusts of all steps add up.
        add('WIND_GUST','The solver cannot combine a gust with MOVING_WALL. The gust clears or adds to the stored wall velocity.',
            '526-529, 604-608',source)
    elif grid=='GUST' and set(deformed)&set(EXTERNAL):
        add('GRID_MOVEMENT','With GRID_MOVEMENT= GUST the gust clears the velocity of the EXTERNAL surface. Set GRID_MOVEMENT= NONE '
            'and keep WIND_GUST= YES.','526-529',source)
    elif grid=='NONE' and not deformed and not get('DEFORM_MESH'):
        add('WIND_GUST','A gust acts through the grid velocity, which the solver does not store for a mesh at rest. '
            'Set GRID_MOVEMENT= GUST.','100','CPoint.cpp')
    if get('GUST_TYPE') in (None,'NONE'):
        note('GUST_TYPE','NONE gives no gust.','590-598',source)


def _aeroelastic(get,add,note,surface):
    source='CSolver.cpp'
    if get('SOLVER') not in ('EULER','NAVIER_STOKES','RANS'):
        add('SURFACE_MOVEMENT','The solver reports plunge and pitch for the compressible solvers EULER, NAVIER_STOKES and RANS only. '
            'SU2Flow does not offer AEROELASTIC with other solvers.','152-158','CFlowCompOutput.cpp')
    moving=get('MARKER_MOVING') or ()
    if len(moving)==len(surface):
        wanted={marker for marker,kind in zip(moving,surface) if kind in AEROELASTIC}
        watched={str(m) for m in get('MARKER_MONITORING') or () if m!='NONE'}
        if wanted!=watched:
            add('MARKER_MONITORING','List exactly the AEROELASTIC boundaries: '+', '.join(sorted(wanted))+'. The solver solves the section '
                'model for every monitored boundary and moves only those in MARKER_MOVING.','2548-2610',source)
    every,inner=_number(get,'AEROELASTIC_ITER'),_number(get,'INNER_ITER')
    if every is not None and every<1:
        add('AEROELASTIC_ITER','Use at least 1.','126',ITERATION)
    elif None not in (every,inner) and inner<=every:
        add('AEROELASTIC_ITER',f'The surface never moves. INNER_ITER ({inner:g}) must be larger than AEROELASTIC_ITER ({every:g}).',
            '126',ITERATION)
    plunge,pitch=_number(get,'PLUNGE_NATURAL_FREQUENCY'),_number(get,'PITCH_NATURAL_FREQUENCY')
    for key,value in (('PLUNGE_NATURAL_FREQUENCY',plunge),('PITCH_NATURAL_FREQUENCY',pitch)):
        if value==0:
            add(key,'Must not be zero. The solver divides by it.','2625-2651',source)
    index,mass,chord=_number(get,'FLUTTER_SPEED_INDEX'),_number(get,'AIRFOIL_MASS_RATIO'),_number(get,'REYNOLDS_LENGTH')
    mach=_number(get,'MACH_NUMBER')
    if (get('FLUID_MODEL') in (None,'STANDARD_AIR') and get('SYSTEM_MEASUREMENTS') in (None,'SI')
            and get('FREESTREAM_OPTION') in (None,'TEMPERATURE_FS') and None not in (index,mass,chord,mach,pitch) and mach>0):
        value=(index*chord/2*pitch)**2*mass/mach**2/(1.4*287.058)
        note('FREESTREAM_TEMPERATURE',f'The solver replaces this with {value:.6g} K, computed from FLUTTER_SPEED_INDEX, '
             'PITCH_NATURAL_FREQUENCY, AIRFOIL_MASS_RATIO, REYNOLDS_LENGTH and MACH_NUMBER.','842-849, 880-883','CEulerSolver.cpp')
    offset,gyration=_number(get,'CG_LOCATION'),_number(get,'RADIUS_GYRATION_SQUARED')
    if offset==0:
        add('CG_LOCATION','Must not be zero. The solver divides by it.','2648-2649',source)
    if None not in (offset,gyration) and gyration<=offset**2:
        add('RADIUS_GYRATION_SQUARED',f'Must be larger than CG_LOCATION squared ({offset**2:g}).','2653-2656',source)


def suffix(step):
    """CSurfaceMovement.cpp 3534-3546."""
    return f'_{step:05d}.dat'


def external_files(case,scope='master',mode='direct'):
    """Names SU2 opens for SURFACE_MOVEMENT= EXTERNAL. It adds the step number to DV_FILENAME unchanged."""
    get=_get(case,scope)
    if (not set(kinds(get))&set(EXTERNAL) or not get('TIME_DOMAIN')
            or mode not in ('direct','adjoint') or get('MATH_PROBLEM')=='DISCRETE_ADJOINT'):
        return []
    base=str(get('DV_FILENAME') or '').strip()
    first=int(_number(get,'RESTART_ITER',0)) if get('RESTART_SOL') else 0
    stop=int(_number(get,'TIME_ITER',0))
    if not base or first<0 or stop<=first:
        return []
    if stop-first>MANY:
        raise ValueError(f'{scope} / DV_FILENAME / the solver needs one surface position file for each of the {stop-first} time steps. '
                         f'SU2Flow stages at most {MANY}. Split the run with RESTART_ITER.')
    return [base+suffix(step) for step in range(first,stop)]


def marker_points(stream,markers):
    """Boundary nodes of the named markers and the dimension, from a native SU2 mesh of one zone."""
    markers=set(markers)
    points=set()
    seen=set()
    tag=None
    dimension=None
    left=0
    for line in stream:
        if left:
            fields=line.split()
            if not fields or fields[0].startswith(b'%'):
                continue
            left-=1
            if tag in markers:
                # Connectivity follows the VTK type. A trailing element number is not a node.
                count={3:2,5:3,9:4}.get(int(fields[0]))
                if count is None or len(fields)<count+1:
                    raise ValueError(f'boundary {tag} has an element that this check cannot read.')
                points.update(map(int,fields[1:count+1]))
            continue
        if not line[:1].isalpha():
            continue
        key,_,value=line.partition(b'=')
        key=key.strip()
        if key==b'NDIME':
            dimension=int(value.split()[0])
        elif key==b'MARKER_TAG':
            tag=value.strip().decode('latin-1')
            seen.add(tag)
        elif key==b'MARKER_ELEMS':
            left=int(value.split()[0])
    missing=markers-seen
    if missing:
        raise ValueError('the mesh has no boundary '+', '.join(sorted(missing))+'.')
    return points,dimension


_NUMBER=re.compile(r'[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?')


def read_positions(stream,points,dimension):
    """Check one file as CSurfaceMovement.cpp 3565-3582 reads it. Returns notes."""
    found=set()
    for number,line in enumerate(stream,1):
        text=line.decode('latin-1')
        fields=text.split()
        if not fields:
            continue
        if ',' in text:
            raise ValueError(f'line {number} has a comma. The solver needs spaces between the values.')
        if (len(fields)<dimension+1 or not fields[0].isdigit()
                or any(_NUMBER.fullmatch(value) is None for value in fields[1:dimension+1])):
            raise ValueError(f'line {number} must hold a point number and {dimension} coordinates. The solver has no header or comment lines here.')
        found.add(int(fields[0]))
    missing=sorted(points-found)
    if missing:
        raise ValueError(f'{len(missing)} nodes of the moving boundaries are missing, for example node {missing[0]}. '
                         'The solver would move them to a wrong place.')
    other=len(found-points)
    return [f'{other} points are not on a moving boundary. The solver ignores them.'] if other else []


def jobs(case,scope,mode,needs,mesh):
    """Reader entries for config_rules_files.plan. Only a single native mesh can be compared."""
    if mesh is None:
        return []
    moving=tuple(map(str,_get(case,scope)('MARKER_MOVING') or ()))
    return [dict(kind='positions',scope=scope,name=name,nodes=mesh,markers=moving)
            for name in external_files(case,scope,mode) if name in needs]


def check_positions(job,stream,open_input,cache):
    """One file of ``jobs``. ``cache`` keeps the boundary nodes between files."""
    key=job['nodes'],job['markers']
    if key not in cache:
        source=open_input(job['nodes'])
        if source is None:
            cache[key]=None
        else:
            with source:
                cache[key]=marker_points(source,job['markers'])
    if cache[key] is None:
        return ['The mesh was not available, so its boundary nodes were not compared.']
    points,dimension=cache[key]
    return read_positions(stream,points,dimension)
