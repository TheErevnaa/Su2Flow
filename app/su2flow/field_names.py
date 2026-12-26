"""The shown names of result fields and species. plain_names offers them as field() and species().

The array names are those of SU2 8.6.0 (SU2_CFD/src/output). Only what is shown changes: files, saved
graphics, the API and the configuration keep the SU2 name.
"""
import re

NO_UNIT = 'no unit'
# Array names whose words do not follow from the name itself.
FIELDS = {
    'Turb_Kin_Energy': 'Turbulent kinetic energy', 'TKE': 'Turbulent kinetic energy',
    'Omega': 'Specific dissipation rate', 'Nu_Tilde': 'Spalart–Allmaras variable',
    'LM_gamma': 'Intermittency', 'LM_intermittency': 'Intermittency', 'LM_gamma_sep': 'Separation intermittency',
    'LM_gamma_eff': 'Effective intermittency', 'LM_Re_t': 'Transition Reynolds number',
    'LM_RE_THETA_T': 'Transition Reynolds number', 'gamma_BC': 'Intermittency (BCM)', 'Turb_index': 'Turbulence index',
    'Y_Plus': 'Wall y+', 'CFL': 'CFL number', 'Turb_CFL': 'Turbulence CFL number', 'Mach': 'Mach number',
    'DES_LengthScale': 'DES length scale', 'MSW_Sensor': 'Modified Steger–Warming sensor', 'LES_Sensor': 'LES sensor',
    'nIter_Newton': 'Newton iterations', 'Heat_Flux': 'Heat flux', 'Von_Mises_Stress': 'Von Mises stress',
    'Temperature_tr': 'Translational-rotational temperature', 'Temperature_ve': 'Vibrational-electronic temperature',
    'Energy_ve': 'Vibrational-electronic energy', 'Energy_P1': 'Radiative energy', 'Energy(P1)': 'Radiative energy',
    'Radiative_Energy(P1)': 'Radiative energy', 'Thermal_Conductivity_tr': 'Translational-rotational conductivity',
    'Thermal_Conductivity_ve': 'Vibrational-electronic conductivity', "p'p'": "Mean p'p'",
}
_AXES = {'x': 'X', 'y': 'Y', 'z': 'Z'}
_PREFIXES = (('Residual_', 'Residual of '), ('Limiter_', 'Limiter of '), ('LIMITER_', 'Limiter of '),
             ('Adjoint_', 'Adjoint '), ('Mean', 'Mean '), ('Sensitivity', 'Sensitivity of '))
_SPECIES = re.compile(r'(Species|MassFrac|Mass_Fraction|Density|Diffusivity)_(\d+)$')
_KIND = {'Species': '', 'MassFrac': ' mass fraction', 'Mass_Fraction': ' mass fraction',
         'Density': ' density', 'Diffusivity': ' diffusivity'}


def _inner(text):
    """'Momentum' inside a sentence; names such as CFL, X and Von Mises keep their capitals."""
    if text.startswith('Von ') or text[1:2].isupper() or text[:2] in ('X ', 'Y ', 'Z '):
        return 'von' + text[3:] if text.startswith('Von ') else text
    return text[:1].lower() + text[1:]


def words(name, case=None):
    """The shown name of one SU2 array."""
    if name in FIELDS:
        return FIELDS[name]
    number = _SPECIES.match(name)
    if number:
        return species(case, int(number[2])) + _KIND[number[1]]
    for prefix, lead in _PREFIXES:
        rest = name[len(prefix):].lstrip('_')
        if name.startswith(prefix) and rest and name != prefix:
            if prefix == 'Sensitivity' and rest.lower() in _AXES:
                return f'{_AXES[rest.lower()]} sensitivity'
            if prefix == 'Mean' and name in FIELDS:
                break
            return lead + _inner(words(rest, case))
    base, _, axis = name.rpartition('_')
    if base and axis in _AXES:
        return f'{_AXES[axis]} {_inner(words(base, case))}'
    text = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', name) if '_' not in name else name.replace('_', ' ')
    return text[:1].upper() + text[1:] if len(text) > 1 else text


def shown(name):
    """The words of an array of the open case's result."""
    from .desktop_energy import document
    try:
        doc = document()
        return words(name, doc.session.case if doc else None)
    except (ImportError, AttributeError):
        return words(name)


def field(name, case=None):
    """(shown name, SI unit or 'no unit') of one SU2 array."""
    from .quantity_field_units import PRIMITIVES
    base = name[:-2] if name[-2:] in ('_x', '_y', '_z') else name
    return words(name, case), PRIMITIVES.get(base, NO_UNIT)


def integral(name, case=None):
    """The name of the volume integral of one array."""
    return 'Integral of ' + _inner(words(name, case))


def species(case, index, scope='master'):
    """The name that the user typed for species ``index`` (from 0), else 'Species 1'."""
    typed = ()
    if case is not None:
        try:
            get = lambda key: case.get(key, scope).value
            if get('KIND_SCALAR_MODEL') == 'FLAMELET':
                controls = tuple(get('CONTROLLING_VARIABLE_NAMES') or ())
                users = tuple(get('USER_SCALAR_NAMES') or ())
                typed = controls + (users if len(controls) in (2, 3) else ())
            elif get('FLUID_MODEL') == 'FLUID_CANTERA':
                typed = tuple(get('CANTERA_SPECIES_NAMES') or ())
        except (KeyError, ValueError):
            pass
    return str(typed[index]) if index < len(typed) and str(typed[index]).strip() else f'Species {index+1}'
