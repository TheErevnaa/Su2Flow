"""The free stream of a zone as SU2 8.6.0 calculates it. No Qt.

The window of a far-field boundary and the API take the same inputs: texts by the names of ``BOXES`` and one choice for
each of ``CHOICES``. ``solve`` turns them into the numbers of SU2. The lines name CEulerSolver.cpp when no file is given.
"""
from dataclasses import dataclass
from math import asin, atan2, cos, degrees, exp, hypot, isfinite, log, radians, sin, sqrt

from core.su2model.codecs.scalar import Float

from . import boundary_form as form, given_values
from .operating import energy
from .page_order import COMPRESSIBLE, DG, INCOMPRESSIBLE, INVISCID, NEMO

TOPIC = 'free_stream'
VELOCITY = (('mach', 'Mach number'), ('speed', 'Speed'), ('components', 'X, Y and Z'))
DIRECTION = (('angles', 'Angles'), ('vector', 'X, Y and Z'))
STATE = (('temperature', 'Pressure and temperature'), ('density', 'Pressure and density'),
         ('altitude', 'Altitude'), ('reynolds', 'Reynolds number and length'))
CHOICES = dict(velocity=VELOCITY, direction=DIRECTION, state=STATE)
#: box: (name, setting that has its unit, setting that it writes as typed)
BOXES = dict(
    mach=('Mach number', None, 'MACH_NUMBER'), speed=('Speed', 'INC_VELOCITY_INIT', None),
    velocity_x=('Velocity X', 'INC_VELOCITY_INIT', None), velocity_y=('Velocity Y', 'INC_VELOCITY_INIT', None),
    velocity_z=('Velocity Z', 'INC_VELOCITY_INIT', None),
    angle_of_attack=('Flow angle X to Z', 'AOA', 'AOA'), sideslip=('Flow angle X to Y', 'SIDESLIP_ANGLE', 'SIDESLIP_ANGLE'),
    direction_x=('Direction X', None, None), direction_y=('Direction Y', None, None), direction_z=('Direction Z', None, None),
    altitude=('Altitude', None, None),
    reynolds=('Reynolds number', None, 'REYNOLDS_NUMBER'), length=('Reynolds length', 'REYNOLDS_LENGTH', 'REYNOLDS_LENGTH'),
    pressure=('Pressure', 'FREESTREAM_PRESSURE', 'FREESTREAM_PRESSURE'),
    temperature=('Temperature', 'FREESTREAM_TEMPERATURE', 'FREESTREAM_TEMPERATURE'),
    density=('Density', 'FREESTREAM_DENSITY', 'FREESTREAM_DENSITY'),
    temperature_ve=('Vibrational temperature', 'FREESTREAM_TEMPERATURE_VE', 'FREESTREAM_TEMPERATURE_VE'))
#: SU2 turns the flow in the axes of the mesh, CEulerSolver.cpp 932-941. It does not know how the body lies in them.
ANGLES = ('The flow angles start at the X axis of the mesh, not at the body. If the body is already tilted in the mesh, its real angle '
          'of attack is different.')


def title(now, name):
    """The name of a box. In 2D the one angle turns the flow to Y."""
    return BOXES['sideslip' if name == 'angle_of_attack' and now.flat else name][0]


POSITIVE = ('reynolds', 'length', 'pressure', 'temperature', 'density', 'temperature_ve')
NEVER_EMPTY = ('speed', 'velocity_x', 'velocity_y', 'velocity_z', 'direction_x', 'direction_y', 'direction_z', 'altitude',
               'reynolds', 'density')
NUMBERS = ('MACH_NUMBER', 'AOA', 'SIDESLIP_ANGLE', 'FREESTREAM_OPTION', 'FREESTREAM_PRESSURE', 'FREESTREAM_TEMPERATURE',
           'FREESTREAM_DENSITY', 'INIT_OPTION', 'REYNOLDS_NUMBER', 'REYNOLDS_LENGTH')
INCOMPRESSIBLE_NUMBERS = ('INC_VELOCITY_INIT', 'INC_TEMPERATURE_INIT', 'INC_DENSITY_INIT')
PSF, FOOT, RANKINE = 47.88025898, 0.3048, 1.8           # CConfig.cpp 4308-4311 has the same two factors
TOP = 20000.                                            # m, the end of the second layer


@dataclass(frozen=True)
class Facts:
    """What the case says about the free stream. ``numbers`` are in effect, ``texts`` are written in the case."""
    family: str                     # compressible, nemo or incompressible
    viscous: bool
    dimension: int | None
    us: bool
    numbers: dict
    texts: dict
    gas: tuple | None               # (gamma, gas constant) when they give the sound speed of SU2
    viscosity: tuple | None
    moving: bool
    acts: tuple = ()                # which of temperature and density an incompressible case reads

    @property
    def flat(self):
        return self.dimension == 2


# ------------------------------------------------------------------ the case
def family(solver):
    return ('compressible' if solver in COMPRESSIBLE+DG else 'nemo' if solver in NEMO else
            'incompressible' if solver in INCOMPRESSIBLE else None)


def keys_of(kind):
    """The settings that the group of the far-field window edits."""
    return (INCOMPRESSIBLE_NUMBERS if kind == 'incompressible' else (*NUMBERS, 'FREESTREAM_TEMPERATURE_VE') if kind == 'nemo'
            else NUMBERS if kind else ())


def gas_of(get):
    """CEulerSolver.cpp 868-891: air has fixed constants. The other models need their own equation of state."""
    moves = {str(v) for key in ('GRID_MOVEMENT', 'SURFACE_MOVEMENT') for v in
             (get(key) if isinstance(get(key), (tuple, list)) else (get(key),))}
    if any(v.startswith('AEROELASTIC') for v in moves):     # 882-885: SU2 takes another temperature then
        return None
    if get('FLUID_MODEL') == 'STANDARD_AIR':
        return 1.4, 1716.49 if get('SYSTEM_MEASUREMENTS') == 'US' else 287.058
    if get('FLUID_MODEL') == 'IDEAL_GAS' and get('SYSTEM_MEASUREMENTS') != 'US':
        return float(get('GAMMA_VALUE')), float(get('GAS_CONSTANT'))
    return None


def viscosity_of(get, us):
    """CConfig.cpp 4308-4333: the defaults of Sutherland's law hold only when none of its three values is given."""
    def one(key):
        value = get(key)
        value = value[0] if isinstance(value, (tuple, list)) and value else value
        return None if value in (None, (), []) else float(value)
    standard = 1.716e-5/(PSF if us else 1.)
    if get('VISCOSITY_MODEL') == 'CONSTANT_VISCOSITY':
        return 'constant', standard if one('MU_CONSTANT') is None else one('MU_CONSTANT')
    if get('VISCOSITY_MODEL') != 'SUTHERLAND':
        return None
    law = [one(key) for key in ('MU_REF', 'MU_T_REF', 'SUTHERLAND_CONSTANT')]
    if all(v is None for v in law):
        law = [standard, 273.15*(RANKINE if us else 1.), 110.4*(RANKINE if us else 1.)]
    return None if any(v is None for v in law) else ('sutherland', *law)


def facts(session, scope, dimension=None):
    """The free stream of one configuration, or None when its solver has none."""
    case = session.case
    def get(key):
        return case.get(key, scope).value
    solver = get('SOLVER')
    kind = family(solver)
    if kind is None:
        return None
    numbers, texts = {}, {}
    for key in keys_of(kind):
        value = case.get(key, scope)
        held = value.value
        numbers[key] = (tuple(map(float, held)) if isinstance(held, (tuple, list)) else
                        str(held) if key in ('FREESTREAM_OPTION', 'INIT_OPTION') else None if held is None else float(held))
        texts[key] = (value.raw or '').strip() if value.is_set else ''
    us = get('SYSTEM_MEASUREMENTS') == 'US'
    moving = (get('GRID_MOVEMENT') not in (None, 'NONE') or bool(set(map(str, get('SURFACE_MOVEMENT') or ()))-{'NONE'})
              or bool(get('DEFORM_MESH')) and bool(get('TIME_DOMAIN')))          # CConfig.hpp 6354-6362
    acts = ()
    if kind == 'incompressible':
        acts = tuple(name for name, on in (('temperature', energy(case, scope)[0]), ('density', True))
                     if on and f'INC_{name.upper()}_INIT' in session.active[scope])
    return Facts(kind, solver not in INVISCID+('INC_EULER',), dimension or case.mesh_dimension(scope), us, numbers, texts,
                 gas_of(get) if kind == 'compressible' else None, viscosity_of(get, us) if kind == 'compressible' else None,
                 moving, acts)


def signature(now):
    """Every number that the inputs were converted with. When one of them changes, the inputs no longer describe the case."""
    return [*(v for key in keys_of(now.family) for v in
              (now.numbers[key] if isinstance(now.numbers[key], tuple) else (now.numbers[key],))),
            *(now.gas or ()), 'US' if now.us else 'SI']


# --------------------------------------------------------------- the physics
def vector_of(alpha, beta, flat):
    """The unit vector of the flow, 932-941. In 3D the angle of attack turns it to Z and sideslip to Y."""
    a, b = radians(alpha), radians(beta)
    return (cos(a), sin(a), 0.) if flat else (cos(a)*cos(b), sin(b), sin(a)*cos(b))


def angles_of(vector, flat):
    """The reverse: (angle of attack, sideslip) in degrees. A flow along Y alone has no angle of attack."""
    x, y, z = vector
    if flat:
        return degrees(atan2(y, x)), 0.
    size = sqrt(x*x+y*y+z*z)
    return degrees(atan2(z, x)) if hypot(x, z) else 0., degrees(asin(max(-1., min(1., y/size))))


def sound(now, temperature):
    """CIdealGas: the square root of gamma R T."""
    return sqrt(now.gas[0]*now.gas[1]*temperature) if now.gas and temperature and temperature > 0 else None


def mu(now, temperature):
    """CSutherland.hpp 49-52."""
    if now.viscosity is None or not temperature or temperature <= 0:
        return None
    if now.viscosity[0] == 'constant':
        return now.viscosity[1]
    _, reference, at, constant = now.viscosity
    return reference*(temperature/at)**1.5*(at+constant)/(temperature+constant)


def atmosphere(height, us=False):
    """(pressure, temperature) of the 1976 standard atmosphere at a geopotential altitude in m or ft."""
    metres = height*FOOT if us else height
    if not 0 <= metres <= TOP*(1+1e-9):
        raise ValueError(f'The altitude must be from 0 to {top(us)}.')
    if metres <= 11000:
        temperature = 288.15-0.0065*metres
        pressure = 101325*(temperature/288.15)**(9.80665/(287.053*0.0065))
    else:
        temperature = 216.65
        pressure = 22632.06*exp(-9.80665*(metres-11000)/(287.053*216.65))
    return (pressure/PSF, temperature*RANKINE) if us else (pressure, temperature)


def top(us):
    return '65616 ft' if us else '20000 m'


def height_of(pressure, temperature, us=False):
    """The altitude with this pressure and temperature, or None when the standard atmosphere has no such pair."""
    p, t = (pressure*PSF, temperature/RANKINE) if us else (pressure, temperature)
    if not p or p <= 0 or not t:
        return None
    metres = (288.15-t)/0.0065 if t > 216.6501 else 11000-log(p/22632.06)*287.053*216.65/9.80665
    if not -1e-3 <= metres <= TOP:
        return None
    metres = max(0., metres)
    height = metres/FOOT if us else metres
    there = atmosphere(height, us)
    return height if abs(there[0]/pressure-1) < 1e-4 and abs(there[1]/temperature-1) < 1e-4 else None


def text(number):
    return format(float(number)+0., '.10g')


def feet(now, length):
    """CConfig.cpp 5372: the Reynolds length is in inches when the case has US units."""
    return length/12. if now.us else length


# ---------------------------------------------------------------- the inputs
def choices(now, name):
    """[(value, words)] that act in this case. One entry is no choice, so the window shows none."""
    if name == 'velocity':
        if now.family == 'incompressible':
            return VELOCITY[1:]
        return VELOCITY if now.gas else VELOCITY[:1]
    if name == 'direction':
        return DIRECTION if now.dimension else DIRECTION[:1]
    if now.family == 'incompressible':
        return ()
    return tuple(row for row in STATE if not (row[0] == 'reynolds' and (not now.viscous or now.family == 'nemo') or
                                              row[0] == 'density' and now.family == 'nemo'))


def axes(name, now):
    return [f'{name}_{axis}' for axis in ('xy' if now.flat else 'xyz')]


def shown(now, inputs):
    """The boxes that act, in the order of the window."""
    found = {'mach': ['mach'], 'speed': ['speed'], 'components': axes('velocity', now)}[inputs['velocity']]
    if inputs['velocity'] != 'components':
        found = found+(axes('direction', now) if inputs['direction'] == 'vector' else
                       ['angle_of_attack']+([] if now.flat else ['sideslip']))
    if now.family == 'incompressible':
        return found+[name for name in ('temperature', 'density') if name in now.acts]
    by_density = ['pressure', 'density']
    found = found+{'temperature': ['pressure', 'temperature'], 'density': by_density, 'altitude': ['altitude'],
                   'reynolds': ['reynolds', 'length']+(by_density if from_density(now) else ['temperature'])}[inputs['state']]
    if now.family == 'nemo' and inputs['state'] == 'temperature':
        found.append('temperature_ve')
    return found


def from_density(now):
    """The case takes the temperature of the Reynolds number from pressure and density (917-925)."""
    return now.numbers['FREESTREAM_OPTION'] == 'DENSITY_FS' and now.family == 'compressible'


def plain(now):
    """The inputs that are the numbers of SU2 themselves. A value that is not in the case leaves its box empty."""
    inputs = {name: '' for name in BOXES}
    if now.family == 'incompressible':
        inputs.update(velocity='components', direction='angles', state='')
        inputs.update(zip(('velocity_x', 'velocity_y', 'velocity_z'), map(plain_number, now.numbers['INC_VELOCITY_INIT'])))
        inputs.update(temperature=now.texts['INC_TEMPERATURE_INIT'], density=now.texts['INC_DENSITY_INIT'])
        return inputs
    inputs.update({name: now.texts[key] for name, (_, _, key) in BOXES.items() if key in now.texts})
    reynolds = now.family == 'compressible' and now.viscous and now.numbers['INIT_OPTION'] == 'REYNOLDS'
    inputs.update(velocity='mach', direction='angles',
                  state='reynolds' if reynolds else 'density' if from_density(now) else 'temperature')
    return inputs


def plain_number(value):
    return format(float(value), '.15g')


def key_of(now, name):
    return f'INC_{name.upper()}_INIT' if now.family == 'incompressible' and name in now.acts else BOXES[name][2]


def may_act(now, name):
    """Some choice of the window shows this box in this case."""
    if now.family == 'incompressible':
        return name in ('speed', *axes('velocity', now), *axes('direction', now), 'angle_of_attack', 'sideslip', *now.acts)
    return name != 'temperature_ve' or now.family == 'nemo'


def needed(now, name):
    """SU2 has no default that a run can use."""
    return name in NEVER_EMPTY and not (name == 'density' and now.family == 'incompressible')


def default(now, name):
    """The number of SU2 for an empty box, or ''."""
    return '' if needed(now, name) or not may_act(now, name) else f'{STANDARD[key_of(now, name)]:g}'


STANDARD = dict(MACH_NUMBER=0., AOA=0., SIDESLIP_ANGLE=0., FREESTREAM_PRESSURE=101325., FREESTREAM_TEMPERATURE=288.15,
                FREESTREAM_TEMPERATURE_VE=288.15, REYNOLDS_LENGTH=1., INC_TEMPERATURE_INIT=288.15, INC_DENSITY_INIT=1.2886)


def solve(now, inputs):
    """({setting: number, word or None}, {box: what is wrong}). None takes the setting out, so SU2 uses its default."""
    boxes = shown(now, inputs)
    wrong, read, empty = {}, {}, set()
    incompressible = now.family == 'incompressible'
    for name in boxes:
        typed = str(inputs.get(name) or '').strip()
        try:
            if not typed and not needed(now, name):
                read[name] = STANDARD[key_of(now, name)]         # CConfig.cpp 1460-1490, 1568-1570
                empty.add(name)
                continue
            read[name] = form.number(title(now, name), typed)
            if name in POSITIVE and read[name] <= 0 or name in ('mach', 'speed') and read[name] < 0:
                raise ValueError(f'{title(now, name)} must be above 0.' if name in POSITIVE else
                                 f'{title(now, name)} cannot be negative.')
            if name == 'altitude':
                atmosphere(read[name], now.us)
        except ValueError as exc:
            wrong[name] = str(exc)
            read.pop(name, None)
    def number(name):
        return None if name in empty else str(inputs[name]).strip()
    def ready(*names):
        return all(name in read for name in names)
    values = {}

    # the state first, because the sound speed follows from the temperature
    temperature = read.get('temperature')
    if not incompressible:
        state = inputs['state']
        if state == 'altitude' and ready('altitude'):
            pressure, temperature = atmosphere(read['altitude'], now.us)
            values.update(FREESTREAM_PRESSURE=text(pressure), FREESTREAM_TEMPERATURE=text(temperature))
            if now.family == 'nemo':
                values['FREESTREAM_TEMPERATURE_VE'] = text(temperature)
        by_density = state == 'density' or state == 'reynolds' and from_density(now)
        if by_density and ready('pressure', 'density'):
            temperature = read['pressure']/(read['density']*now.gas[1]) if now.gas else None
        for name in ('pressure', 'temperature', 'density', 'temperature_ve', 'reynolds', 'length'):
            if name in read:
                values[BOXES[name][2]] = number(name)
        values['FREESTREAM_OPTION'] = 'DENSITY_FS' if by_density else 'TEMPERATURE_FS'
        if now.viscous:
            # CNEMOEulerSolver.cpp 1046-1112 stops with a Reynolds number
            values['INIT_OPTION'] = 'REYNOLDS' if state == 'reynolds' else 'TD_CONDITIONS'
    else:
        values.update({f'INC_{name.upper()}_INIT': number(name) for name in now.acts if name in read})

    # speed and direction
    method, unit, speed = inputs['velocity'], None, None
    if method == 'components':
        names = axes('velocity', now)
        if ready(*names):
            vector = ([read[name] for name in names]+[0.])[:3]
            speed = sqrt(sum(v*v for v in vector))
            if incompressible:
                rest = now.numbers['INC_VELOCITY_INIT'][2:] if now.flat else ()       # not read in 2D, so it stays
                values['INC_VELOCITY_INIT'] = tuple([str(inputs[name]).strip() for name in names]+[plain_number(v) for v in rest])
            elif speed:
                unit = angles_of(vector, now.flat)
                values.update(AOA=text(unit[0]), **({} if now.flat else dict(SIDESLIP_ANGLE=text(unit[1]))))
    else:
        if inputs['direction'] == 'vector':
            names = axes('direction', now)
            if ready(*names):
                vector = ([read[name] for name in names]+[0.])[:3]
                size = sqrt(sum(v*v for v in vector))
                if not size:
                    wrong[names[0]] = 'The direction cannot be zero in all components.'
                else:
                    unit = angles_of(vector, now.flat)
                    along = [v/size for v in vector]
                    if not incompressible:
                        values.update(AOA=text(unit[0]), **({} if now.flat else dict(SIDESLIP_ANGLE=text(unit[1]))))
        elif ready('angle_of_attack') and (now.flat or ready('sideslip')):
            unit = read['angle_of_attack'], read.get('sideslip', 0.)
            along = vector_of(*unit, now.flat)
            if not incompressible:
                values.update(AOA=number('angle_of_attack'), **({} if now.flat else dict(SIDESLIP_ANGLE=number('sideslip'))))
        speed = read.get('speed')
        if incompressible and unit is not None and speed is not None:
            found = [text(speed*v) if abs(v) > 1e-15 else '0' for v in along]
            if now.flat:
                found[2] = plain_number(now.numbers['INC_VELOCITY_INIT'][2])
            values['INC_VELOCITY_INIT'] = tuple(found)
    if not incompressible:
        if method == 'mach':
            if ready('mach'):
                values['MACH_NUMBER'] = number('mach')
        elif speed is not None and sound(now, temperature):
            values['MACH_NUMBER'] = text(speed/sound(now, temperature))
        if inputs['state'] == 'reynolds' and method in read and not read[method] or \
                inputs['state'] == 'reynolds' and method == 'components' and speed == 0:
            wrong.setdefault('velocity_x' if method == 'components' else method,
                             'A Reynolds number needs a flow speed above 0.')
    return values, wrong


def outcome(now, values):
    """The case after ``values``, for the numbers that follow from them."""
    numbers, texts = dict(now.numbers), dict(now.texts)
    for key, value in values.items():
        if value is None:
            numbers[key], texts[key] = STANDARD.get(key, numbers[key]), ''
        elif isinstance(value, tuple):
            numbers[key], texts[key] = tuple(map(float, value)), ', '.join(value)
        else:
            numbers[key] = value if key in ('FREESTREAM_OPTION', 'INIT_OPTION') else float(value)
            texts[key] = value
    return Facts(now.family, now.viscous, now.dimension, now.us, numbers, texts, now.gas, now.viscosity, now.moving, now.acts)


def derived(now):
    """What SU2 calculates from the numbers of a compressible case: a dict with the entries that are certain."""
    found, n = {}, now.numbers
    if now.family == 'incompressible':
        found['speed'] = sqrt(sum(v*v for v in n['INC_VELOCITY_INIT'][:now.dimension or 3]))
        return found
    temperature, pressure = n['FREESTREAM_TEMPERATURE'], n['FREESTREAM_PRESSURE']
    density = None
    if from_density(now):
        density = n['FREESTREAM_DENSITY']
        temperature = pressure/(density*now.gas[1]) if now.gas and density and density > 0 else None
    elif now.gas and temperature:
        density = pressure/(now.gas[1]*temperature)
    found.update(temperature=temperature, pressure=pressure, density=density)
    if now.family == 'nemo' or not sound(now, temperature):
        return {k: v for k, v in found.items() if v is not None}
    found['speed'] = speed = n['MACH_NUMBER']*sound(now, temperature)
    viscosity = mu(now, temperature) if now.viscous else None
    length = feet(now, n['REYNOLDS_LENGTH'])
    if now.viscous and n['INIT_OPTION'] == 'REYNOLDS':
        found.pop('pressure'), found.pop('density')
        if viscosity and speed and length and not now.moving:       # 955-983. A moving mesh has its own Mach number there
            found['density'] = n['REYNOLDS_NUMBER']*viscosity/(speed*length)
            found['pressure'] = found['density']*now.gas[1]*temperature
    elif viscosity and speed and length and not now.moving:
        found['reynolds'] = density*speed*length/viscosity
    return {k: v for k, v in found.items() if v is not None}


def fill(now, inputs, values):
    """Texts for the boxes of a method that was just chosen: the state that the boxes before it gave."""
    then = outcome(now, values)
    got, n = derived(then), then.numbers
    if now.family == 'incompressible':
        vector = n['INC_VELOCITY_INIT'][:now.dimension or 3]
        vector = (*vector, 0.)[:3]
        found = dict(zip(('velocity_x', 'velocity_y', 'velocity_z'), map(text, vector)))
        found['speed'] = text(got['speed'])
        if got['speed']:
            alpha, beta = angles_of(vector, now.flat)
            found.update(angle_of_attack=text(alpha), sideslip=text(beta))
            found.update(zip(('direction_x', 'direction_y', 'direction_z'), (text(v/got['speed']) for v in vector)))
        return found
    along = [v if abs(v) > 1e-15 else 0. for v in vector_of(n['AOA'], n['SIDESLIP_ANGLE'], now.flat)]
    found = dict(mach=text(n['MACH_NUMBER']), angle_of_attack=text(n['AOA']), sideslip=text(n['SIDESLIP_ANGLE']))
    found.update(zip(('direction_x', 'direction_y', 'direction_z'), map(text, along)))
    if 'speed' in got:
        found['speed'] = text(got['speed'])
        found.update(zip(('velocity_x', 'velocity_y', 'velocity_z'), (text(got['speed']*v) for v in along)))
    for name in ('pressure', 'temperature', 'density', 'reynolds'):
        if name in got:
            found[name] = text(got[name])
    if n['INIT_OPTION'] == 'REYNOLDS' and now.viscous:
        found.pop('density', None)
    height = height_of(got['pressure'], got['temperature'], now.us) if {'pressure', 'temperature'} <= set(got) else None
    if height is not None:
        found['altitude'] = text(height)
    return found


def edits(now, values):
    """[(setting, value)] that differ from the case. A number that is equal to the last digits is no change."""
    found = []
    for key, value in values.items():
        held, written = now.numbers.get(key), now.texts.get(key)
        if value is None:
            if written:
                found.append((key, None))
        elif key in ('FREESTREAM_OPTION', 'INIT_OPTION'):
            if value != held:
                found.append((key, value))
        elif key in ('AOA', 'SIDESLIP_ANGLE'):              # an angle of 0 that is not in the case stays out of it
            if not near(value, held, 1e-8):
                found.append((key, as_typed(value)))
        elif not written or not near(value, held):
            found.append((key, tuple(map(as_typed, value)) if isinstance(value, tuple) else as_typed(value)))
    return found


def as_typed(text):
    """The number with the digits that the case shows."""
    return Float(float(text), text)


def near(one, two, least=0.):
    """The same number after a conversion there and back with ten digits."""
    one, two = (tuple(map(float, v)) if isinstance(v, tuple) else (float(v),) for v in (one, two))
    size = max(map(abs, one+two))
    return len(one) == len(two) and all(isfinite(a) and abs(a-b) <= max(least, 1e-8*size) for a, b in zip(one, two))


# -------------------------------------------------- what the user entered before
def remembered(session, place, scope, marker, now):
    """The inputs of the last OK while the case still has their numbers, else the numbers of SU2 as they are.

    All far-field boundaries of a zone share the free stream, so the note of any of them holds. Its own comes first."""
    names = list(dict.fromkeys((marker, *far(session.case, scope))))
    for name in names:
        inputs = given_values.read(session.case, place, name, TOPIC, signature(now))
        if inputs and usable(now, inputs):
            return {**plain(now), **inputs}
    return plain(now)


def usable(now, inputs):
    return all(inputs.get(name) in dict(choices(now, name)) for name in CHOICES if choices(now, name))


def note(now, inputs, others=False):
    """The row for given_values.keep. The numbers of SU2 need none, unless another boundary has one."""
    first = plain(now)
    own = all(inputs[name] == first[name] for name in CHOICES)
    kept = {name: inputs[name] for name in (*CHOICES, *shown(now, inputs))}
    return TOPIC, None if own and not others else kept, signature(now)


def noted(case, names):
    return any(row['topic'] == TOPIC and row['marker'] in names for scope in case.scopes() for _, row in given_values.lines(case, scope))


def far(case, scope):
    return [str(getattr(m, 'marker', m)) for m in case.get('MARKER_FAR', scope).value or ()]


def apart(case, place, home, now):
    """Free-stream settings of the zone itself while its far-field list stands in the whole case. A change of the whole
    case would not reach the zone."""
    return [key for key in keys_of(now.family) if key in case.keys(home)] if place != home and now else []


def sentences(session, scope, now):
    """What else these values do in this case."""
    case = session.case
    def get(key):
        return case.get(key, scope).value
    zone = ' of this zone' if case.zone_scopes() else ''
    found = [f'These values hold for all far-field boundaries{zone}.']
    start = not get('RESTART_SOL')                          # the restart file replaces the field alone
    # CEulerSolver.cpp 1452-1479, CNEMOEulerSolver.cpp 1395, CIncEulerSolver.cpp 1011-1038
    reference = not (now.family == 'compressible' and now.moving or
                     now.family == 'incompressible' and get('INC_NONDIM') == 'REFERENCE_VALUES')
    if start and reference:
        found.append('They are also the starting flow and the reference for the coefficients.')
    elif start or reference:
        found.append('They are also '+('the starting flow.' if start else 'the reference for the coefficients.'))
    if not start:
        found.append('The run starts from an earlier result.')
    if not reference:
        found.append('The coefficients use '+('the reference values.' if now.family == 'incompressible' else
                                              'the Mach number of the motion.'))
    if get('INC_NONDIM' if now.family == 'incompressible' else 'REF_DIMENSIONALIZATION') != 'DIMENSIONAL':
        found.append('Enter them with their units. The solver makes them non-dimensional itself.')
    return found
