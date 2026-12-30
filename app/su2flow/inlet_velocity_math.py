"""The ways to give the velocity of an inlet or the flow of an outlet, and the numbers that SU2 8.6.0 reads for them.

No window here. The boundary window and the API both use ``numbers``. A *form* is what the record of the boundary holds:

``velocity``    speed and direction         MARKER_INLET, velocity inlet or density and velocity
``faces``       the same, but SU2 takes the direction of each face (INLET_USE_NORMAL)
``direction``   direction only              MARKER_INLET, total pressure or total conditions
``supersonic``  X, Y and Z of the velocity  MARKER_SUPERSONIC_INLET
``outlet``      mass flow                   MARKER_OUTLET, MASS_FLOW_OUTLET
``held``        nothing to give             a direction that SU2 replaces with the normal of each face
``plain``       one way only                every other type

The first method of a form is the one of SU2.
"""
from dataclasses import dataclass
from math import asin, atan2, cos, degrees, hypot, isfinite, pi, radians, sin, sqrt

from .boundary_support import COMPRESSIBLE, DG, INC, NEMO, VISCOUS, INC_VISCOUS

METHODS = dict(
    velocity=dict(direction=('speed', 'x', 'y', 'z'), components=('u', 'v', 'w'), normal=('speed',),
                  angles=('speed', 'alpha', 'beta'), volume_flow=('volume_flow',), mass_flow=('mass_flow',)),
    faces=dict(speed=('speed',), volume_flow=('volume_flow',), mass_flow=('mass_flow',)),
    direction=dict(direction=('x', 'y', 'z'), normal=(), angles=('alpha', 'beta')),
    supersonic=dict(components=('u', 'v', 'w'), direction=('speed', 'x', 'y', 'z'), mach=('mach', 'x', 'y', 'z')),
    outlet=dict(mass_flow=('mass_flow',), volume_flow=('volume_flow',)), held=dict(held=()), plain=dict(plain=()))
#: The numbers in front of the velocity in the record.
BEFORE = dict(velocity=1, faces=1, direction=2, supersonic=2, outlet=0, held=2)
NAMES = dict(speed='Velocity magnitude', x='Flow direction X', y='Flow direction Y', z='Flow direction Z', u='Velocity X',
             v='Velocity Y', w='Velocity Z', alpha='Flow angle X to Z', beta='Flow angle X to Y', mach='Mach number',
             volume_flow='Volume flow', mass_flow='Mass flow', density='Density', temperature='Static temperature')
FLAT_ONLY = ('This boundary is not flat, so it has no single normal direction. To follow each face, turn on “Flow Direction from '
             'Face Normal” under More settings on this page.')
NO_MESH = 'The direction and the area come from the mesh. Load the mesh first.'


class Wrong(ValueError):
    """An entry that gives no velocity. ``role`` names its box."""
    def __init__(self, role, text):
        super().__init__(text)
        self.role = role


@dataclass(frozen=True)
class Context:
    """What the case says about one zone."""
    solver: str
    dimension: int
    us: bool = False
    axisymmetric: bool = False
    normals: bool = False           # SU2 takes the direction of each face
    density: float | None = None    # the constant density of an incompressible flow
    gas: tuple | None = None        # gamma and the gas constant

    @property
    def viscous(self):
        return self.solver in (*VISCOUS, *INC_VISCOUS)


def context(case, scope, dimension=None):
    """``dimension`` is the one of the loaded mesh, else the file of the case tells it. Without a mesh all three axes are asked."""
    def get(key):
        return case.get(key, scope).value
    solver, us = str(get('SOLVER')), get('SYSTEM_MEASUREMENTS') == 'US'
    density = gas = None
    # CConfig.cpp 5491: these two models always take the constant density, whatever the fluid model.
    if solver in INC and get('INC_DENSITY_MODEL') in ('CONSTANT', 'BOUSSINESQ'):
        density = float(get('INC_DENSITY_INIT'))
    # CEulerSolver.cpp 7626-7690. The nonequilibrium solver has the sound speed of its mixture, and a real gas another formula.
    if solver in COMPRESSIBLE:
        if get('FLUID_MODEL') == 'STANDARD_AIR':        # CConfig.cpp 4299-4303, CEulerSolver.cpp 873-876
            gas = 1.4, 1716.49 if us else 287.058
        elif get('FLUID_MODEL') == 'IDEAL_GAS':
            gas = float(get('GAMMA_VALUE')), float(get('GAS_CONSTANT'))
    return Context(solver, dimension or case.mesh_dimension(scope) or 3, us, get('AXISYMMETRIC') is True,
                   get('INLET_USE_NORMAL') is True and solver not in DG,        # CFEM_DG_EulerSolver.cpp 7639-7750 has no such option
                   density, gas)


def form_of(where, key, choice):
    """The form of a record. ``choice`` is the type of the inlet or outlet."""
    form = None
    if key == 'MARKER_INLET':
        if where.solver in (*INC, *COMPRESSIBLE):
            form = dict(VELOCITY_INLET='velocity', MASS_FLOW='velocity', PRESSURE_INLET='direction',
                        TOTAL_CONDITIONS='direction').get(choice)
            if (choice in ('VELOCITY_INLET', 'PRESSURE_INLET')) != (where.solver in INC):
                form = None
        elif where.solver in DG:
            form = 'direction'
        if where.normals:
            form = dict(velocity='faces', direction='held').get(form)
    elif key == 'MARKER_SUPERSONIC_INLET' and where.solver in (*COMPRESSIBLE, *NEMO):
        form = 'supersonic'
    elif key == 'MARKER_OUTLET' and choice == 'MASS_FLOW_OUTLET' and where.density:
        form = 'outlet'
    return form or 'plain'


def methods(where, form):
    """The methods that act here. The first one is the form of SU2."""
    found = list(METHODS[form])
    if form in ('velocity', 'faces') and where.solver in INC and not where.density:
        found.remove('mass_flow')               # the density of the flow is a result
    if form == 'supersonic' and not where.gas:
        found.remove('mach')
    return found


def roles(where, form, method):
    """The names of the boxes of a method. A 2D case has no Z."""
    return [r for r in METHODS[form][method] if where.dimension == 3 or r not in ('z', 'w', 'beta')]


def unit_of(where, role):
    """SU2 takes a depth of 1 in 2D. An axisymmetric case has the full circle."""
    length, mass = ('ft', 'slug') if where.us else ('m', 'kg')
    plane = where.dimension == 2 and not where.axisymmetric
    return dict(speed=f'{length}/s', u=f'{length}/s', v=f'{length}/s', w=f'{length}/s', alpha='deg', beta='deg',
                volume_flow=f'{length}²/s' if plane else f'{length}³/s',
                mass_flow=f'{mass}/(s·{length})' if plane else f'{mass}/s').get(role, '')


def label(where, role):
    name = NAMES['beta' if role == 'alpha' and where.dimension == 2 else role]          # in 2D the one angle turns to Y
    if role in ('volume_flow', 'mass_flow') and where.dimension == 2:
        name += ' of the full circle' if where.axisymmetric else ' per '+('foot' if where.us else 'metre')+' of depth'
    unit = unit_of(where, role)
    return f'{name} ({unit})' if unit else name


def tidy(value):
    return float(f'{value:.12g}')+0.


def unit(vector):
    """SU2 divides by this length (CIncEulerSolver.cpp 2671-2686, CEulerSolver.cpp 7241-7245). The DG solver does not."""
    size = sqrt(sum(v*v for v in vector))
    if not size:
        raise Wrong('x', 'The flow direction is 0 0 0. Enter at least one number that is not 0.' if len(vector) > 2 else
                    'The flow direction is 0 0. Enter at least one number that is not 0.')
    return [round(v/size, 12)+0. for v in vector]


def from_angles(alpha, beta, dimension):
    """The convention of the far field, CEulerSolver.cpp 932-941: towards Y in 2D, towards Z in 3D."""
    a, b = radians(alpha), radians(beta)
    return unit([cos(a), sin(a)] if dimension == 2 else [cos(a)*cos(b), sin(b), sin(a)*cos(b)])


def to_angles(direction):
    x, y, *z = unit(direction)
    return dict(alpha=degrees(atan2(z[0], x)), beta=degrees(asin(max(-1., min(1., y))))) if z else dict(alpha=degrees(atan2(y, x)))


def area_of(where, patch):
    """The area that the flow goes through. A mesh in US units is in inches (CPhysicalGeometry.cpp 104-114).

    SU2 weighs a face of an axisymmetric case with 2 pi y (CFlowOutput.hpp 302-315): 2 pi times the mean radius for a straight line."""
    size = patch.area
    if where.axisymmetric:
        size *= 2*pi*patch.centre[1]
    if where.us:
        size /= 144 if where.dimension == 3 or where.axisymmetric else 12
    return size


def needs(form, method):
    """What a method takes from the mesh, the gas and the fluid."""
    if form == 'outlet':                        # CIncEulerSolver.cpp 3012-3026: the target is a mass flow, so no area
        return ('density',) if method == 'volume_flow' else ()
    found = dict(normal=('inward',), volume_flow=('inward', 'area'), mass_flow=('inward', 'area', 'density'),
                 mach=('sound',)).get(method, ())
    return tuple(n for n in found if form != 'faces' or n != 'inward')


def basis(where, form, method, before, patch=None, old=None):
    """The values of ``needs``. ``before`` are the numbers in front of the velocity, ``patch`` the boundary of the mesh or None.

    Without a mesh the values of the last time stay."""
    found = {}
    for name in needs(form, method):
        if name in ('inward', 'area'):
            if patch is None:
                if name not in (old or {}):
                    raise ValueError(NO_MESH)
                found[name] = old[name]
            elif name == 'inward':
                if not patch.flat:
                    raise ValueError(FLAT_ONLY)
                found[name] = [round(v, 12)+0. for v in patch.inward[:where.dimension]]
            else:
                found[name] = tidy(area_of(where, patch))
        elif name == 'density':
            density = where.density or before[0]
            if density <= 0:
                raise Wrong('density', 'The density must be above 0.')
            found[name] = density
        else:                                   # sound: p = rho R T, a = sqrt(gamma R T)
            if before[0] <= 0:
                raise Wrong('temperature', 'The static temperature must be above 0.')
            found[name] = tidy(sqrt(where.gas[0]*where.gas[1]*before[0]))
    return found


def moved(old, new):
    """The names of ``needs`` whose values are no longer those of the last time."""
    def far(one, two):
        one, two = (v if isinstance(v, (list, tuple)) else [v] for v in (one, two))
        size = max(map(abs, [*one, *two]), default=0)
        return len(one) != len(two) or any(abs(a-b) > 1e-9*size for a, b in zip(one, two))
    return [name for name in new if name in (old or {}) and far(old[name], new[name])]


def not_negative(value, role='speed'):
    if value < 0:
        # CIncEulerSolver.cpp 2704-2710, CEulerSolver.cpp 7384-7415: speed times direction, without a check.
        raise Wrong(role, 'A negative value turns the flow round, so it leaves through this inlet. Enter a positive value'
                    + (' and turn the direction.' if role == 'speed' else '.'))
    return value


def numbers(where, form, method, values, base, rest=None):
    """The numbers of the record behind the first ones, in the order of SU2.

    ``values`` are the typed numbers by role and ``base`` comes from ``basis``. ``rest`` are the numbers that the record holds
    now: a 2D case keeps its Z, and a case with the normals of the faces its direction."""
    flat = where.dimension == 2
    if form == 'outlet':
        value = values[method]                  # the solver uses the square only, so a sign has no effect: line 3020
        if value < 0:
            raise Wrong(method, 'Enter a positive value. The flow leaves through an outlet.')
        return [value if method == 'mass_flow' else tidy(value*base['density'])]
    held = [float(v) for v in rest or ()]
    last = [held[-1] if held else 0.] if flat else []
    if form == 'supersonic':
        if method == 'components':
            vector = [values[r] for r in roles(where, form, method)]
            if not any(vector):
                raise Wrong('u', 'The velocity is 0. A supersonic inlet needs a velocity.')
            return vector+last
        name = 'mach' if method == 'mach' else 'speed'
        if values[name] <= 0:
            raise Wrong(name, f'The {NAMES[name].replace("Vel", "vel")} must be above 0.')
        size = values[name]*base.get('sound', 1.)
        return [tidy(v*size) for v in unit([values[r] for r in ('x', 'y', 'z')[:where.dimension]])]+last
    if form == 'plain':
        return []
    if form == 'held':
        return held if any(held) else [1., 0., 0.]
    if form == 'faces':
        direction = held[1:] if len(held) == 4 and any(held[1:]) else [1., 0., 0.]
        last = []
    elif method == 'direction':
        direction = [values[r] for r in ('x', 'y', 'z')[:where.dimension]]
        short = unit(direction)
        if where.solver in DG and abs(hypot(*direction)-1) > 1e-9:
            direction = short                   # CFEM_DG_EulerSolver.cpp 7639-7750 multiplies by the numbers as they are
    elif method == 'components':
        vector = [values[r] for r in roles(where, form, method)]
        if not any(vector):
            raise Wrong('u', 'The velocity is 0 in every direction. Enter at least one number that is not 0.')
        return [tidy(sqrt(sum(v*v for v in vector))), *unit(vector), *last]
    elif method == 'angles':
        direction = from_angles(values['alpha'], values.get('beta', 0.), where.dimension)
    else:
        direction = base['inward']
    direction = [*direction, *last]
    if form == 'direction':
        return direction
    if method in ('volume_flow', 'mass_flow'):
        speed = tidy(not_negative(values[method], method)/base['area']/(base['density'] if method == 'mass_flow' else 1.))
    else:
        speed = not_negative(values['speed'])
    return [speed, *direction]


def inputs(where, form, method, result, base):
    """The typed numbers of a method that give ``result``, as far as the method can hold it."""
    n, held = where.dimension, [float(v) for v in result]
    if form == 'outlet':
        return {method: tidy(held[0]/base.get('density', 1.))}
    if form == 'supersonic':
        vector, size = held[:n], sqrt(sum(v*v for v in held[:n]))
    elif form == 'direction':
        vector, size = held[:n], 1.
    else:
        vector, size = held[1:1+n], held[0]
    if form in ('held', 'plain') or not any(vector):
        return {}
    way = unit(vector)
    found = dict(speed=size, mach=size/base.get('sound', 1.), volume_flow=size*base.get('area', 1.),
                 mass_flow=size*base.get('area', 1.)*base.get('density', 1.), **to_angles(way),
                 **dict(zip('xyz', vector if form in ('velocity', 'direction') else way)),
                 **dict(zip('uvw', vector if form == 'supersonic' else [v*size for v in way])))
    return {r: float(f'{found[r]:.10g}')+0. for r in roles(where, form, method) if isfinite(found[r])}


def result_text(where, form, method, result, base):
    """One line with the numbers that SU2 reads."""
    n, speed = where.dimension, unit_of(where, 'speed')
    way = ', '.join(f'{axis} {float(v):.6g}' for axis, v in zip('XYZ', result[-3:][:n]))
    if form == 'outlet':
        return f'Mass flow {result[0]:.6g} {unit_of(where, "mass_flow")}, with the density {base["density"]:.6g} kg/m³.'
    if form == 'supersonic':
        return f'Velocity {way} {speed}.'
    if form == 'direction':
        return f'Flow direction {way}.'
    text = f'Velocity {result[0]:.6g} {speed}'
    text += ', normal to each face of the boundary.' if form == 'faces' else f', direction {way}.'
    if 'area' in base:
        size = ('ft' if where.us else 'm')+('' if n == 2 and not where.axisymmetric else '²')
        text += f' The boundary has {"the length" if size in ("m", "ft") else "an area of"} {base["area"]:.6g} {size}.'
    return text
