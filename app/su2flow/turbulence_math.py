"""Turbulence of an inlet or of the free stream in the terms of a user. Maths without Qt, checked with the SU2 8.6.0 source.

SST reads an intensity (a fraction) and a ratio of the viscosities (CTurbSSTSolver.cpp 640-645, CEulerSolver.cpp 1088-1097):
    k = 1.5 (speed · intensity)²        omega = density · k / (viscosity · ratio)
SA reads one factor (CTurbSASolver.cpp 642): nu_tilde = factor · viscosity / density. It is not the ratio of the
viscosities: that one is factor · fv1(factor).
"""
from dataclasses import dataclass
from math import isfinite, sqrt

C_MU = .09
ROOT = C_MU**.25                    # 0.548: omega = sqrt(k) / (ROOT · mixing length)
DIAMETER = .07                      # mixing length of a pipe with fully developed flow, in hydraulic diameters
CV1 = 7.1                           # turb_sources.hpp and CTurbSAVariable: fv1 = X³ / (X³ + cv1³)
GAS = 8.3144598                     # option_structure.hpp UNIVERSAL_GAS_CONSTANT
FEET = 12.                          # a mesh in US units is in inches, SU2 calculates in feet (CConfig.cpp 5351)

#: Values of a method: name -> (label, unit in SI, unit in US)
VALUES = {
    'intensity_fraction': ('Turbulence intensity (fraction, 0.05 is 5 %)', '', ''),
    'viscosity_ratio': ('Turbulent to laminar viscosity ratio', '', ''),
    'viscosity_factor': ('Viscosity factor of the SA model', '', ''),
    'intensity_percent': ('Turbulence intensity', '%', '%'),
    'length_scale': ('Turbulence length scale', 'm', 'in'),
    'hydraulic_diameter': ('Hydraulic diameter', 'm', 'in'),
    'k': ('Turbulence kinetic energy k', 'm²/s²', 'ft²/s²'),
    'omega': ('Specific dissipation rate omega', '1/s', '1/s'),
}
SOLVER = 'solver_values'
_LENGTH = {'intensity_length_scale': ('Intensity and length scale', ('intensity_percent', 'length_scale')),
           'intensity_hydraulic_diameter': ('Intensity and hydraulic diameter', ('intensity_percent', 'hydraulic_diameter'))}
#: Methods of a model: name -> (label, names of the values)
METHODS = {
    'SST': {SOLVER: ('Intensity and viscosity ratio', ('intensity_fraction', 'viscosity_ratio')), **_LENGTH,
            'k_omega': ('k and omega', ('k', 'omega')),
            'low': ('Low: 1 %, ratio 1', ()), 'medium': ('Medium: 5 %, ratio 10', ()), 'high': ('High: 10 %, ratio 100', ())},
    # turbmodels.larc.nasa.gov/spalart.html: factor 3 to 5 for a turbulent free stream. SU2 has 3 as its default.
    'SA': {SOLVER: ('Viscosity factor', ('viscosity_factor',)),
           'viscosity_ratio': ('Viscosity ratio', ('viscosity_ratio',)), **_LENGTH,
           'external': ('External flow: factor 3', ()), 'low': ('Low: viscosity ratio 1', ()),
           'medium': ('Medium: viscosity ratio 10', ()), 'high': ('High: viscosity ratio 100', ())},
}
PRESETS = {'low': (.01, 1.), 'medium': (.05, 10.), 'high': (.10, 100.)}
NEED_FLOW = ('intensity_length_scale', 'intensity_hydraulic_diameter', 'k_omega')


class Wrong(ValueError):
    """An error that belongs to one value."""
    def __init__(self, text, name=''):
        super().__init__(text)
        self.name = name


@dataclass(frozen=True)
class Flow:
    """What the methods need. ``never`` says why it cannot be known before the run, ``missing`` what to enter first."""
    speed: float | None = None
    density: float | None = None
    viscosity: float | None = None
    never: str = ''
    missing: str = ''

    @property
    def known(self):
        return not (self.never or self.missing)

    @property
    def nu(self):
        return self.viscosity/self.density


def fv1(factor):
    return factor**3/(factor**3+CV1**3)


def ratio_of(factor):
    """Turbulent to laminar viscosity of an SA factor."""
    return factor*fv1(factor)


def factor_of(ratio):
    """The SA factor with this viscosity ratio: X⁴ = ratio · (X³ + cv1³), which has one positive root."""
    low, high = 0., ratio+CV1*(1+ratio)
    for _ in range(200):
        middle = (low+high)/2
        if middle in (low, high):
            break
        low, high = (middle, high) if ratio_of(middle) < ratio else (low, middle)
    return (low+high)/2


def check(method, values, model='SST'):
    """The named values as numbers. Each has to be above 0."""
    if method not in METHODS[model]:
        raise ValueError(f'{method} is no method for {model}. Choose one of '+', '.join(METHODS[model])+'.')
    names = METHODS[model][method][1]
    extra = sorted(set(values)-set(names))
    if extra:
        raise ValueError(f'{method} does not use {", ".join(extra)}.')
    found = {}
    for name in names:
        label, value = VALUES[name][0], values.get(name)
        if type(value) not in (int, float) or not isfinite(value):
            raise Wrong(f'{label} needs one number.', name)
        if method != SOLVER and value <= 0:
            raise Wrong(f'{label} must be above 0.', name)
        if name == 'intensity_percent' and value > 100:
            raise Wrong(f'{label} is in percent and cannot be above 100.', name)
        found[name] = float(value)
    return found


def convert(model, method, values, flow=None, inches=False):
    """The numbers of MARKER_INLET_TURBULENT in the order of SU2: (intensity, ratio) for SST, (factor,) for SA."""
    v = check(method, values, model)
    if method == SOLVER:
        return tuple(v.values())
    if method == 'external':
        return (3.,)
    if method in PRESETS:
        intensity, ratio = PRESETS[method]
    elif method == 'viscosity_ratio':
        intensity, ratio = None, v['viscosity_ratio']
    else:
        if flow is None or not flow.known:
            raise ValueError((flow.never or flow.missing) if flow else 'Speed, density and viscosity are needed.')
        if method == 'k_omega':
            k, omega = v['k'], v['omega']
            intensity = sqrt(k/1.5)/flow.speed
        else:
            intensity = v['intensity_percent']/100
            length = (v['length_scale'] if 'length_scale' in v else DIAMETER*v['hydraulic_diameter'])/(FEET if inches else 1)
            k = 1.5*(flow.speed*intensity)**2
            omega = sqrt(k)/(ROOT*length)
        ratio = k/(omega*flow.nu)
    return (factor_of(ratio),) if model == 'SA' else (intensity, ratio)


def state(model, numbers, flow, intensity=None):
    """k, omega and the mixing length that belong to the numbers of SU2, for a flow that is known."""
    if model == 'SA':
        found = dict(viscosity_ratio=ratio_of(numbers[0]))
        if intensity is None:
            return found
        ratio = found['viscosity_ratio']
    else:
        (intensity, ratio), found = numbers, {}
    k = 1.5*(flow.speed*intensity)**2
    omega = k/(flow.nu*ratio)
    return dict(found, k=k, omega=omega, length_scale=sqrt(k)/(ROOT*omega))


def inverse(model, method, numbers, flow, inches=False, intensity=None):
    """The values of a method that give these numbers, or {} where it needs more than is known."""
    if method == SOLVER:
        return dict(zip(METHODS[model][SOLVER][1], numbers))
    if method == 'viscosity_ratio':
        return dict(viscosity_ratio=ratio_of(numbers[0]))
    if method not in NEED_FLOW or not flow.known or not all(n > 0 for n in numbers):
        return {}
    if model == 'SA' and intensity is None:
        return {}
    found = state(model, numbers, flow, intensity)
    if method == 'k_omega':
        return dict(k=found['k'], omega=found['omega'])
    length = found['length_scale']*(FEET if inches else 1)
    percent = 100*(numbers[0] if model == 'SST' else intensity)
    return (dict(intensity_percent=percent, length_scale=length) if method == 'intensity_length_scale' else
            dict(intensity_percent=percent, hydraulic_diameter=length/DIAMETER))


def text(value):
    """A number as it goes to the case. Ten digits hide what the arithmetic adds."""
    return repr(float(f'{value:.10g}'))


# ---------------------------------------------------------------- the flow of the case
def first(value):
    """The first number of an option that may be a list, or None."""
    if isinstance(value, (tuple, list)):
        value = value[0] if value else None
    return None if value is None else float(value)


def viscosity(get, temperature):
    """(viscosity, never, missing). CSutherland.hpp, CPolynomialViscosity.hpp and the defaults of CConfig.cpp 4308."""
    model, us = get('VISCOSITY_MODEL'), get('SYSTEM_MEASUREMENTS') == 'US'
    default = 1.716e-5/47.88025898 if us else 1.716e-5
    if model == 'CONSTANT_VISCOSITY':
        value = first(get('MU_CONSTANT'))
        return default if value is None else value, '', ''
    if model not in ('SUTHERLAND', 'POLYNOMIAL_VISCOSITY'):
        return None, 'the viscosity of this material is known only during the run', ''
    if temperature == 'run':
        return None, 'the viscosity depends on the temperature, which is a result of the run here', ''
    if temperature is None or temperature <= 0:
        return None, '', 'the temperature'
    if model == 'POLYNOMIAL_VISCOSITY':
        value = sum(float(c)*temperature**i for i, c in enumerate(get('MU_POLYCOEFFS') or ()))
        return (value, '', '') if value > 0 else (None, 'the viscosity polynomial is not above 0 at this temperature', '')
    held = [first(get(key)) for key in ('MU_REF', 'MU_T_REF', 'SUTHERLAND_CONSTANT')]
    if held == [None]*3:
        held = [default, 273.15*(1.8 if us else 1), 110.4*(1.8 if us else 1)]
    if None in held or held[1] <= 0:
        return None, '', 'the three values of the Sutherland law on the page Materials'
    mu, reference, shift = held
    return mu*(temperature/reference)**1.5*(reference+shift)/(temperature+shift), '', ''


def gas(get):
    """(ratio of the heats, gas constant) of an ideal gas, else None. CConfig.cpp 4298."""
    fluid = get('FLUID_MODEL')
    if fluid == 'STANDARD_AIR':
        return 1.4, 1716.49 if get('SYSTEM_MEASUREMENTS') == 'US' else 287.058
    return (float(get('GAMMA_VALUE')), float(get('GAS_CONSTANT'))) if fluid == 'IDEAL_GAS' else None


def density_inc(get, temperature, by_density):
    """(density, never, missing) of an incompressible flow. CIncEulerSolver.cpp 310-395."""
    if get('INC_DENSITY_MODEL') in ('CONSTANT', 'BOUSSINESQ'):          # CConfig.cpp 5490
        return float(get('INC_DENSITY_INIT')), '', ''
    if get('FLUID_MODEL') not in ('INC_IDEAL_GAS', 'INC_IDEAL_GAS_POLY'):
        return None, 'the density of this fluid model is known only during the run', ''
    if temperature is None or temperature <= 0:
        return None, '', 'the temperature'
    if by_density:
        return float(get('INC_DENSITY_INIT'))*float(get('INC_TEMPERATURE_INIT'))/temperature, '', ''
    return float(get('THERMODYNAMIC_PRESSURE'))/(GAS/(first(get('MOLECULAR_WEIGHT'))/1000)*temperature), '', ''


def flow(speed, density, viscosity, where):
    """A Flow of three (value, never, missing), with one sentence for what is not known."""
    parts = (speed, density, viscosity)
    never = next((p[1] for p in parts if p[1]), '')
    if never:
        return Flow(never=f'Length scale, hydraulic diameter, k and omega are not offered: {never}.')
    missing = list(dict.fromkeys(p[2] for p in parts if p[2]))
    if not missing and not all(p[0] > 0 for p in parts):
        missing = [name for name, p in zip(('a velocity', 'a density', 'a viscosity'), parts) if not p[0] > 0]
        return Flow(missing=f'{where} needs {" and ".join(missing)} above 0 for this method.')
    if missing:
        return Flow(missing=f'Enter {" and ".join(missing)} of {where[0].lower()+where[1:]} first.')
    return Flow(*(p[0] for p in parts))


def inlet_flow(get, by_density, kind, choice, numbers, dimension=None):
    """The state at an inlet from its record. ``numbers`` are floats, or None for an empty or wrong box."""
    where = 'The inlet'
    numbers = [*numbers, *[None]*5][:5]
    inc = str(get('SOLVER')).startswith('INC_')
    run = lambda what: (None, what, '')
    typed = lambda value, name: (value, '', '' if value is not None else name)
    if kind == 'supersonic_inlet':              # CEulerSolver.cpp BC_Supersonic_Inlet: temperature, pressure, velocity
        temperature, pressure, velocity = numbers[0], numbers[1], numbers[2:2+(dimension or 3)]
        speed = None if None in velocity else sqrt(sum(v*v for v in velocity))
        air = gas(get)
        density = run('the density of this fluid model is not calculated here') if air is None else \
            (None, '', 'the temperature') if not temperature or temperature < 0 else \
            typed(None if pressure is None else pressure/(air[1]*temperature), 'the pressure')
        return flow(typed(speed, 'the velocity'), density, viscosity(get, temperature), where)
    if inc:
        if not choice:
            return Flow(missing='Choose the type of the inlet first.')
        if choice != 'VELOCITY_INLET':
            return flow(run('the velocity of a pressure inlet is a result of the run'), (1, '', ''), (1, '', ''), where)
        temperature, speed = numbers[:2]
        return flow(typed(None if speed is None else abs(speed), 'the velocity'),
                    density_inc(get, temperature, by_density), viscosity(get, temperature), where)
    if (choice if choice in ('TOTAL_CONDITIONS', 'MASS_FLOW') else get('INLET_TYPE')) != 'MASS_FLOW':
        return flow(run('with total pressure and total temperature the velocity is a result of the run'),
                    (1, '', ''), (1, '', ''), where)
    density, speed = numbers[:2]                # CEulerSolver.cpp 7356: density and speed, the temperature follows from the flow
    return flow(typed(None if speed is None else abs(speed), 'the velocity'), typed(density, 'the density'),
                viscosity(get, 'run'), where)


def stream_flow(get, by_density, speed=None, dimension=None):
    """The free stream as SU2 makes it. ``speed`` is a typed one that the case does not hold yet."""
    where = 'The free stream'
    if str(get('SOLVER')).startswith('INC_'):
        temperature = float(get('INC_TEMPERATURE_INIT'))
        if speed is None:
            speed = sqrt(sum(float(v)**2 for v in (get('INC_VELOCITY_INIT') or ())[:dimension or 3]))
        return flow((speed, '', ''), density_inc(get, temperature, by_density), viscosity(get, temperature), where)
    air = gas(get)                              # CEulerSolver.cpp 905-1003
    if air is None:
        return flow((None, 'the free stream of this fluid model is known only during the run', ''), (1, '', ''), (1, '', ''), where)
    gamma, constant = air
    pressure, density = float(get('FREESTREAM_PRESSURE')), float(get('FREESTREAM_DENSITY'))
    if get('FREESTREAM_OPTION') == 'DENSITY_FS':
        temperature = pressure/(density*constant) if density > 0 else None
    else:
        temperature = float(get('FREESTREAM_TEMPERATURE'))
        density = pressure/(constant*temperature) if temperature > 0 else None
    if not temperature or temperature <= 0:
        return Flow(missing='Enter the state of the free stream first.')
    sound = sqrt(gamma*constant*temperature)
    if speed is None:
        speed = float(get('MACH_NUMBER') or 0)*sound
    mu = viscosity(get, temperature)
    if get('INIT_OPTION') == 'REYNOLDS' and mu[0]:
        moving = get('GRID_MOVEMENT') not in (None, 'NONE') or get('SURFACE_MOVEMENT') or \
            get('DEFORM_MESH') and get('TIME_DOMAIN')           # CConfig.hpp 6362
        reach = float(get('MACH_MOTION') or 0)*sound if moving else speed
        length = float(get('REYNOLDS_LENGTH'))/(FEET if get('SYSTEM_MEASUREMENTS') == 'US' else 1)
        if not float(get('REYNOLDS_NUMBER') or 0) > 0:
            return Flow(missing='Enter the Reynolds number of the free stream first.')
        density = float(get('REYNOLDS_NUMBER'))*mu[0]/(reach*length) if reach > 0 and length > 0 else 0.
    return flow((speed, '', ''), (density, '', ''), mu, where)
