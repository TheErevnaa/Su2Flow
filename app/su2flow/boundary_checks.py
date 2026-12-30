"""Checks of boundary conditions that SU2 8.6.0 accepts in silence or stops for later.

One finding is one sentence about the boundaries of one list. The run check and the Validate window show all of them, the
boundary window those of its own boundary. The lines are those of the SU2 source at tag v8.6.0. Limits of single values
are in value_ranges.py, conditions that the solver does not have in boundary_support.py.
"""
from math import hypot,pi
from typing import NamedTuple

from .boundary_support import COMPRESSIBLE,INC,NEMO,VISCOUS,names,reader

WALLS=('MARKER_ISOTHERMAL','MARKER_HEATFLUX','MARKER_HEATTRANSFER')
UNIT=1e-3               # how far the length of a direction may be from 1. Typed cosines have few digits


class Found(NamedTuple):
    level: str          # error or warning
    key: str
    markers: tuple
    text: str           # without the names of the boundaries
    kind: str = ''      # the boundary list whose window shows it, where that is not ``key``


def _numbers(row):
    result=[]
    for value in getattr(row,'values',()) or ():
        try:
            result.append(float(value))
        except (TypeError,ValueError):
            break
    return result


def _rows(get,key):
    return [row for row in get(key) or () if hasattr(row,'marker') and str(row.marker).upper()!='NONE']


def _on(get,key):
    return get(key) is True


def _aligned(get,key,types):
    """(marker, type) of a list whose types stand in a list of their own, in the same order."""
    return [(str(row.marker),str(kind)) for row,kind in zip(_rows(get,key),get(types) or ())]


def _pressure_based(get,dimension):
    """CIncEulerSolver.cpp 2721-2722 and 3008-3009 stop at the first iteration."""
    if get('SOLVER') not in INC or get('KIND_INCOMP_SYSTEM')!='PRESSURE_BASED':
        return
    for key,types,wrong,text in (
            ('MARKER_INLET','INC_INLET_TYPE','PRESSURE_INLET',
             'The solver stops, because the pressure-based solver has no pressure inlet. Use a velocity inlet, or the density-based solver.'),
            ('MARKER_OUTLET','INC_OUTLET_TYPE','MASS_FLOW_OUTLET',
             'The solver stops, because the pressure-based solver has no mass flow outlet. Use a pressure outlet, or the density-based solver.')):
        yield Found('error',types,tuple(m for m,kind in _aligned(get,key,types) if kind==wrong),text,key)


def _catalytic(get,dimension):
    """CNEMONSSolver.cpp 338-356 (heat flux) and 721-731, 806-808 (partly catalytic with an implicit scheme)."""
    walls=set(names(get('CATALYTIC_WALL')))
    if get('SOLVER')!='NEMO_NAVIER_STOKES' or not walls:
        return
    yield Found('error','CATALYTIC_WALL',tuple(m for m in names(get('MARKER_HEATFLUX')) if m in walls),
                'The solver stops, because a catalytic wall with a heat flux does not work. Use a fixed wall temperature, or take the '
                'wall out of the catalytic walls.','MARKER_HEATFLUX')
    if get('SUPERCATALYTIC_WALL') is not True and get('TIME_DISCRE_FLOW')=='EULER_IMPLICIT':
        yield Found('error','CATALYTIC_WALL',tuple(m for m in names(get('MARKER_ISOTHERMAL')) if m in walls),
                    'The solver stops, because a partly catalytic wall does not work with implicit time integration. Use an explicit '
                    'scheme, or a fully catalytic wall.','MARKER_ISOTHERMAL')


def _wall_functions(get):
    """The walls with the standard wall function."""
    return {str(row.marker) for row in _rows(get,'MARKER_WALL_FUNCTIONS') if str(row.kind)=='STANDARD_WALL_FUNCTION'}


def _total_heat(get,dimension):
    """CNSSolver.cpp 451-454 divides the total heat by the area for the energy, 889-891 does not for the wall function."""
    if get('SOLVER')=='RANS' and _on(get,'INTEGRATED_HEATFLUX'):
        walls=_wall_functions(get)
        yield Found('error','MARKER_HEATFLUX',tuple(str(row.marker) for row in _rows(get,'MARKER_HEATFLUX')
                                                    if str(row.marker) in walls and any(_numbers(row)[:1])),
                    'The wall function takes the total heat of the wall as a heat flux per area, so the wall temperature and the '
                    'friction are wrong. Enter the heat flux per area, or turn the wall function off.')


def _moving(get):
    """The boundaries that move in their own plane (CConfig.cpp 4682-4686)."""
    return [str(marker) for marker,kind in zip(get('MARKER_MOVING') or (),get('SURFACE_MOVEMENT') or ()) if str(kind)=='MOVING_WALL']


def _moving_walls(get,dimension):
    """CNSSolver.cpp 865-878 and CIncNSSolver.cpp 829-842 take the speed of the flow, not the speed relative to the wall.
    CNEMONSSolver.cpp 310 and 589 set the speed at the wall to 0."""
    moving=_moving(get)
    if get('SOLVER') in ('RANS','INC_RANS'):
        walls=_wall_functions(get)
        yield Found('warning','MARKER_WALL_FUNCTIONS',tuple(m for m in moving if m in walls),
                    'The wall function does not know the speed of a moving wall, so the friction is wrong. Use no wall function '
                    'here and a mesh with y+ near 1.','MARKER_MOVING')
    if get('SOLVER')=='NEMO_NAVIER_STOKES':
        walls={m for key in WALLS for m in names(get(key))}
        yield Found('error','MARKER_MOVING',tuple(m for m in moving if m in walls),
                    'The solver keeps this wall at rest. The nonequilibrium solver has no moving walls.')


HEIGHT=('TOTAL_CONDITIONS_PT','STATIC_SUPERSONIC_INFLOW_PT','STATIC_SUPERSONIC_INFLOW_PD')


def _gravity(get,dimension):
    """CEulerSolver.cpp 7498 (outlet), 5339, 5375, 5402 (Riemann): p - height * 9.81, where the density is missing."""
    if get('SOLVER') not in COMPRESSIBLE or not _on(get,'GRAVITY_FORCE'):
        return
    axis={2:'y',3:'z'}.get(dimension,'last')
    text=(f'With gravity the solver lowers this pressure by 9.81 times the {axis} coordinate. It leaves out the density, so the pressure '
          'is right only for a gas of 1 kg/m³.')
    yield Found('warning','MARKER_OUTLET',tuple(names(get('MARKER_OUTLET'))),text)
    yield Found('warning','MARKER_RIEMANN',tuple(str(r.marker) for r in _rows(get,'MARKER_RIEMANN') if str(r.kind) in HEIGHT),text)


def _riemann_direction(get,dimension):
    """CEulerSolver.cpp 5354-5365 and 5422-5431 multiply the speed by the direction and do not divide by its length."""
    if get('SOLVER') not in COMPRESSIBLE:
        return
    by_length={}
    for row in _rows(get,'MARKER_RIEMANN'):
        values=_numbers(row)[2:5]
        if str(row.kind) not in ('TOTAL_CONDITIONS_PT','DENSITY_VELOCITY') or len(values)<3:
            continue
        length=hypot(*(values if dimension!=2 else values[:2]))
        # Without a mesh the third number may be one that SU2 does not read.
        if abs(length-1)>UNIT and not (dimension is None and abs(hypot(*values[:2])-1)<=UNIT):
            by_length.setdefault(f'{length:.4g}',[]).append(str(row.marker))
    for length,markers in by_length.items():
        yield Found('error' if length=='0' else 'warning','MARKER_RIEMANN',tuple(markers),
                    'The flow direction is 0, so the inflow has no speed. Enter a direction of length 1.' if length=='0' else
                    f'The flow direction has the length {length}. The solver multiplies the speed by it. Enter a direction of length 1.')


def _giles_direction(get,dimension):
    """CEulerSolver.cpp 6526-6533: angle = atan(second / first), and the third number is an angle in radians."""
    if get('SOLVER') not in COMPRESSIBLE:
        return
    none,steep=[],[]
    for row in _rows(get,'MARKER_GILES'):
        values=_numbers(row)[2:5]
        if str(row.kind) in ('TOTAL_CONDITIONS_PT','TOTAL_CONDITIONS_PT_1D') and len(values)==3:
            if values[0]==0:
                none.append(str(row.marker))
            elif abs(values[2])>=pi/2 and dimension!=2:
                steep.append(str(row.marker))
    yield Found('error','MARKER_GILES',tuple(none),
                'The normal part of the flow direction is 0. The solver divides by it. Enter 1 for a flow normal to the boundary.')
    yield Found('error' if dimension==3 else 'warning','MARKER_GILES',tuple(steep),
                'The span angle of the flow direction is in radians and must be between -1.57 and 1.57.')


def _backwards(get,dimension):
    """CIncEulerSolver.cpp 2704-2710 and CEulerSolver.cpp 7384-7415: speed times direction."""
    solver=get('SOLVER')
    if solver in INC:
        velocity={m for m,kind in _aligned(get,'MARKER_INLET','INC_INLET_TYPE') if kind=='VELOCITY_INLET'}
    elif solver in COMPRESSIBLE and get('INLET_TYPE')=='MASS_FLOW':
        velocity=set(names(get('MARKER_INLET')))
    else:
        return
    yield Found('warning','MARKER_INLET',tuple(str(row.marker) for row in _rows(get,'MARKER_INLET') if str(row.marker) in velocity
                                               and len(_numbers(row))>1 and _numbers(row)[1]<0),
                'The speed is negative, so the flow leaves the domain against the given direction. Enter a positive speed and turn the '
                'direction.')


def _profile(get,dimension):
    """CSolver.cpp 4245-4251 reads the fine value at the number of the coarse point, not at the points it was made of."""
    levels=get('MGLEVEL')
    if _on(get,'SPECIFIED_INLET_PROFILE') and isinstance(levels,int) and levels>0 and get('SOLVER') in (*COMPRESSIBLE,*INC,*NEMO):
        yield Found('warning','SPECIFIED_INLET_PROFILE',(*names(get('MARKER_INLET')),*names(get('MARKER_SUPERSONIC_INLET'))),
                    'The coarse levels of multigrid get profile values that belong to other points of the inlet. Set the multigrid '
                    'levels to 0 for a run with a profile file.','MARKER_INLET')


def _emissivity(get,dimension):
    """CRadP1Solver has no BC_HeatTransfer_Wall, and the one of CSolver.hpp is empty."""
    if get('RADIATION_MODEL')!='P1' or get('SOLVER') not in INC:
        return
    convection=set(names(get('MARKER_HEATTRANSFER')))
    yield Found('warning','MARKER_EMISSIVITY',tuple(str(row.marker) for row in _rows(get,'MARKER_EMISSIVITY')
                                                    if str(row.marker) in convection and any(_numbers(row))),
                'The solver does not use an emissivity on a wall with convection, so this value has no effect.','MARKER_HEATTRANSFER')


DRIVEN=('MARKER_INLET','MARKER_SUPERSONIC_INLET','MARKER_RIEMANN','MARKER_GILES','MARKER_ACTDISK','MARKER_ENGINE_EXHAUST',
        'MARKER_ENGINE_INFLOW','MARKER_OUTLET','MARKER_MOVING','MARKER_PYTHON_CUSTOM')


def _still(get,dimension):
    """An empty Mach number is 0. Then nothing moves the flow, unless another boundary or the mesh does."""
    if (get('SOLVER') not in (*COMPRESSIBLE,*NEMO) or get('MACH_NUMBER') or any(names(get(key)) for key in DRIVEN)
            or get('GRID_MOVEMENT') not in (None,'NONE') or set(map(str,get('SURFACE_MOVEMENT') or ()))-{'NONE'}
            or _on(get,'TIME_DOMAIN') or _on(get,'BODY_FORCE') or _on(get,'GRAVITY_FORCE')):
        return
    yield Found('warning','MARKER_FAR',names(get('MARKER_FAR')),
                'The free stream stands still, because its Mach number is 0. Enter the Mach number or the speed of the flow.')


RULES=(_pressure_based,_catalytic,_total_heat,_moving_walls,_gravity,_riemann_direction,_giles_direction,_backwards,_profile,_emissivity,_still)


def findings(case,scope):
    get=reader(case,scope)
    dimension=case.mesh_dimension(scope)
    return [found for rule in RULES for found in rule(get,dimension) if found.markers]


def rows(session):
    """[(level, scope, key, text)]. A shared list of the whole case is told once for each zone that it reaches."""
    return [(found.level,scope,found.key,f'{", ".join(dict.fromkeys(found.markers))}: {found.text}')
            for scope in session.case.zone_scopes() or ['master'] for found in findings(session.case,scope)]


def checks(session):
    return [(level,f'{scope} / {key} / {text}') for level,scope,key,text in rows(session)]


def notes(where):
    """What is wrong with the saved condition, in its window. The kind that the window shows must be the saved one."""
    from .boundary_form import condition
    from .boundary_choices import KIND_BY_NAME
    owner,held=condition(where.session,where.scope,where.marker)
    if where.kind not in KIND_BY_NAME or not held or held.get('kind')!=where.kind:
        return []
    own=KIND_BY_NAME[where.kind].key
    zone=where.home if where.home in where.case.zone_scopes() else where.scope
    walls=(own,'MARKER_MOVING') if own in WALLS else (own,)
    return [found.text for found in findings(where.case,zone) if where.marker in found.markers and (found.kind or found.key) in walls]
