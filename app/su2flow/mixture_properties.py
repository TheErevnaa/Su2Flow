"""Species-ordered library transfers for the SU2 8.6.0 FLUID_MIXTURE model."""
import json
import math
import numpy as np
from . import library_notes
from .fluid_models import _data, _interval, _positive
from .material_review import review_lines, write_review, write_values

PREFIX = b'% SU2Flow mixture v1 '
LIMIT = 16  # CFluidScalar.hpp:52 ARRAYSIZE. SU2 stops above it.
STALE = 'The saved mixture review no longer matches the species lists. Review Materials.'
VISCOSITY = {'CONSTANT_VISCOSITY': ('MU_CONSTANT',),
             'SUTHERLAND': ('MU_REF', 'MU_T_REF', 'SUTHERLAND_CONSTANT')}
CONDUCTIVITY = {'CONSTANT_CONDUCTIVITY': ('THERMAL_CONDUCTIVITY_CONSTANT',), 'CONSTANT_PRANDTL': ('PRANDTL_LAM',)}
UNITS = dict(MOLECULAR_WEIGHT='g/mol', SPECIFIC_HEAT_CP='J/(kg K)', MU_CONSTANT='Pa s', MU_REF='Pa s', MU_T_REF='K',
             SUTHERLAND_CONSTANT='K', THERMAL_CONDUCTIVITY_CONSTANT='W/(m K)', PRANDTL_LAM='', PRANDTL_TURB='',
             CONSTANT_LEWIS_NUMBER='')


def setup(case, scope='master'):
    """Read the choices that decide which lists SU2 consumes."""
    get = lambda key: case.get(key, scope).value
    if (get('SOLVER') not in ('INC_NAVIER_STOKES', 'INC_RANS') or get('SYSTEM_MEASUREMENTS') != 'SI'
            or get('FLUID_MODEL') != 'FLUID_MIXTURE'):
        raise ValueError('Select an SI incompressible viscous case with FLUID_MODEL = FLUID_MIXTURE.')
    if get('INC_DENSITY_MODEL') != 'VARIABLE' or get('KIND_SCALAR_MODEL') != 'SPECIES_TRANSPORT':
        raise ValueError('FLUID_MIXTURE needs INC_DENSITY_MODEL = VARIABLE and KIND_SCALAR_MODEL = SPECIES_TRANSPORT.')
    viscosity, conductivity = get('VISCOSITY_MODEL'), get('CONDUCTIVITY_MODEL')
    if viscosity not in VISCOSITY or conductivity not in CONDUCTIVITY:
        raise ValueError('SU2 8.6.0 mixtures take constant or Sutherland viscosity, and constant conductivity or a constant Prandtl number.')
    transported = get('SPECIES_INIT') or ()
    if not transported:
        raise ValueError('Set SPECIES_INIT first. It fixes the number and order of transported species.')
    if len(transported)+1 > LIMIT:
        raise ValueError(f'SU2 8.6.0 mixtures hold {LIMIT} species at most, including the remainder. SPECIES_INIT gives {len(transported)+1}.')
    # CConfig.cpp 4422-4430 counts PRANDTL_TURB for a constant Prandtl number even in laminar flow.
    # The reset for laminar solvers comes later, at 5761-5767.
    laminar = (get('SOLVER') == 'INC_NAVIER_STOKES' and conductivity == 'CONSTANT_PRANDTL'
               and get('TURBULENT_CONDUCTIVITY_MODEL') != 'NONE')
    turbulent = get('SOLVER') == 'INC_RANS' and get('TURBULENT_CONDUCTIVITY_MODEL') == 'CONSTANT_PRANDTL_TURB'
    return dict(species=len(transported)+1, viscosity=viscosity, conductivity=conductivity,
                turbulent_prandtl=turbulent, turbulent_off=laminar, lewis=get('DIFFUSIVITY_MODEL') == 'CONSTANT_LEWIS',
                temperature=float(get('INC_TEMPERATURE_INIT') or 0))


def _supplied(values, count, label):
    if not isinstance(values, (list, tuple)) or len(values) != count:
        raise ValueError(f'{label} needs one value for each of the {count} species.')
    for i, value in enumerate(values, 1):
        if not _positive(value):
            raise ValueError(f'{label} for species {i} must be a positive number.')
    return [float(v) for v in values]


def _species(item, need, minimum, maximum, temperature, raw=False):
    from .materials import R
    from .transport import _preview as fit_transport
    if not isinstance(item, dict) or set(item) != {'material', 'phase', 'pressure'}:
        raise ValueError('Each species needs a material, phase and pressure.')
    if item['phase'] == 'liquid':
        raise ValueError(f"{item['material']} is liquid here. SU2 mixes species as ideal gases.")
    args = item['material'], item['phase'], item['pressure']
    data, row, record = _data(*args, raw)
    keys = ('rho', 'cp', 'mu', 'kappa')
    _interval(data, keys, minimum, maximum)
    weight = (record.get('constants') or {}).get('molWeight')
    if not _positive(weight):
        raise ValueError(f"{item['material']} has no molecular weight in the library.")
    x = data['T']
    t = np.unique(np.r_[x[(x >= minimum) & (x <= maximum)], np.linspace(minimum, maximum, 129), temperature])
    ref = {k: np.interp(t, x, data[k]) for k in keys}
    point = {k: float(np.interp(temperature, x, data[k])) for k in keys}
    values = dict(MOLECULAR_WEIGHT=float(weight), SPECIFIC_HEAT_CP=point['cp'])
    errors = dict(Density=abs(item['pressure']*weight/(R*t)/ref['rho']-1), Cp=abs(point['cp']/ref['cp']-1))
    if need['viscosity'] == 'SUTHERLAND':
        fit = fit_transport(*args, 'SUTHERLAND', minimum, maximum, raw=raw)
        values.update({k: float(v) for k, v in fit['fields'].items()})
        errors['Viscosity'] = np.array([fit['max_sample_relative_error']])
    else:
        values['MU_CONSTANT'] = point['mu']
        errors['Viscosity'] = abs(point['mu']/ref['mu']-1)
    if need['conductivity'] == 'CONSTANT_PRANDTL':
        value = values['PRANDTL_LAM'] = point['mu']*point['cp']/point['kappa']
        errors['Prandtl number'] = abs(value/(ref['mu']*ref['cp']/ref['kappa'])-1)
    else:
        values['THERMAL_CONDUCTIVITY_CONSTANT'] = point['kappa']
        errors['Conductivity'] = abs(point['kappa']/ref['kappa']-1)
    return dict(item, name=row['name'], source=row['source'], values=values,
                errors={k: float(np.max(v)) for k, v in errors.items()})


def _build(need, species, minimum, maximum, temperature, turbulent_prandtl, lewis, raw=False):
    if not all(map(_positive, (minimum, maximum, temperature))) or not minimum <= temperature <= maximum or minimum == maximum:
        raise ValueError('Use an increasing interval in K that contains INC_TEMPERATURE_INIT.')
    count = need['species']
    if not isinstance(species, list) or len(species) != count:
        raise ValueError(f'SPECIES_INIT defines {count-1} transported species. Choose {count} materials, with the remainder last.')
    rows = []
    for i, item in enumerate(species, 1):
        try:
            rows.append(_species(item, need, minimum, maximum, temperature, raw))
        except ValueError as exc:
            raise ValueError(f'Species {i} / {exc}') from exc
    if len({r['pressure'] for r in rows}) > 1:
        raise ValueError('Choose every species at the same library pressure.')
    keys = ('MOLECULAR_WEIGHT', 'SPECIFIC_HEAT_CP', *VISCOSITY[need['viscosity']], *CONDUCTIVITY[need['conductivity']])
    fields = [dict(key=k, unit=UNITS[k], values=[r['values'][k] for r in rows], origin='library') for k in keys]
    for wanted, key, values, label in ((need['turbulent_prandtl'], 'PRANDTL_TURB', turbulent_prandtl, 'Turbulent Prandtl number'),
                                       (need['lewis'], 'CONSTANT_LEWIS_NUMBER', lewis, 'Lewis number')):
        if wanted:
            fields.append(dict(key=key, unit='', values=_supplied(values, count, label), origin='user'))
        elif values:
            raise ValueError(f'{label} is not used by the current models. Clear it.')
    return rows, fields


def preview(session, species, minimum, maximum, turbulent_prandtl=None, lewis=None, scope='master'):
    """Species order follows SPECIES_INIT. The last entry is the remainder species."""
    if scope not in session.active:
        raise ValueError('Choose an existing configuration scope.')
    need = setup(session.case, scope)
    rows, fields = _build(need, species, minimum, maximum, need['temperature'], turbulent_prandtl, lewis)
    missing = {f['key'] for f in fields}-set(session.active[scope])
    if missing:
        raise ValueError('These settings are inactive for this case: '+', '.join(sorted(missing))+'.')
    notes = ['Every property is constant at INC_TEMPERATURE_INIT unless Sutherland viscosity is selected.',
             'SU2 mixes Cp by mass fraction and measures sensible enthalpy from 298.15 K. Formation enthalpies are not used.',
             'The library has no diffusion coefficients. Set diffusivity, Schmidt or Lewis numbers yourself.']
    for i, item in enumerate(species, 1):
        args = item['material'], item['phase'], item['pressure']
        notes += [f'Species {i} / {text}' for text in library_notes.notes(
            *args, _data(*args)[0], ('rho', 'cp', 'mu', 'kappa'), minimum, maximum)]
    if need['conductivity'] == 'CONSTANT_PRANDTL':
        notes.append('SU2 divides mixture viscosity times mixture Cp by each species Prandtl number, then mixes the results. '
                     'It does not mix the pure species conductivities, so the listed Prandtl errors do not bound the mixture conductivity error.')
    if need['turbulent_off']:
        notes.append('Applying also sets TURBULENT_CONDUCTIVITY_MODEL = NONE. Otherwise SU2 8.6.0 asks for PRANDTL_TURB in laminar flow.')
    return dict(species=rows, fields=fields, interval=[minimum, maximum], temperature=need['temperature'],
                max_error=max(max(r['errors'].values()) for r in rows), notes=notes)


def apply(session, species, minimum, maximum, tolerance, turbulent_prandtl=None, lewis=None, scope='master', confirm=False):
    if confirm is not True or type(tolerance) not in (int, float) or not 0 <= tolerance < 1:
        raise ValueError('Confirm this transfer and choose a fractional tolerance below one.')
    result = preview(session, species, minimum, maximum, turbulent_prandtl, lewis, scope)
    if result['max_error'] > tolerance:
        raise ValueError(f"The largest error is {100*result['max_error']:.3g}%, above the selected tolerance.")
    fields = [dict(key=f['key'], value=', '.join(format(v, '.17g') for v in f['values']), raw=True, scope=scope)
              for f in result['fields']]
    if setup(session.case, scope)['turbulent_off']:
        fields.append(dict(key='TURBULENT_CONDUCTIVITY_MODEL', value='NONE', raw=True, scope=scope))
    review = [[[s['material'], s['phase'], s['pressure']] for s in species], minimum, maximum, result['temperature'],
              tolerance, turbulent_prandtl, lewis]
    write_values(session, scope, fields, PREFIX, lambda draft: write_review(draft, scope, PREFIX, review))
    return result


def saved(case, scope='master'):
    lines = review_lines(case.document(case.get('MOLECULAR_WEIGHT', scope).inherited_from or scope), PREFIX)
    if not lines:
        return None, ''
    try:
        if len(lines) != 1 or len(lines[0]) > 8192:
            return None, STALE
        chosen, low, high, temperature, tolerance, turbulent, lewis = json.loads(lines[0])
        species = [dict(material=m, phase=p, pressure=b) for m, p, b in chosen]
        _, fields = _build(setup(case, scope), species, low, high, temperature, turbulent, lewis)
        for field in fields:
            current = case.get(field['key'], scope).value or ()
            if len(current if isinstance(current, (list, tuple)) else [current]) != len(field['values']):
                return None, STALE
            pairs = zip(current if isinstance(current, (list, tuple)) else [current], field['values'])
            if not all(math.isclose(float(a), b, rel_tol=1e-12) for a, b in pairs):
                return None, STALE
        return dict(species=species, minimum=low, maximum=high, temperature=temperature, tolerance=tolerance,
                    turbulent_prandtl=turbulent, lewis=lewis), ''
    except (ValueError, TypeError, KeyError, ArithmeticError, OSError, RecursionError):
        return None, STALE


def audit(case, scope='master'):
    """Counts SU2 stops on, then the reviewed range."""
    errors, notes = [], []
    if case.get('FLUID_MODEL', scope).value != 'FLUID_MIXTURE' or not str(case.get('SOLVER', scope).value).startswith('INC_'):
        return errors, notes
    try:
        need = setup(case, scope)
    except ValueError as exc:
        return [str(exc)], notes
    keys = ['MOLECULAR_WEIGHT', 'SPECIFIC_HEAT_CP', *VISCOSITY[need['viscosity']], *CONDUCTIVITY[need['conductivity']]]
    keys += ['PRANDTL_TURB']*need['turbulent_prandtl']+['CONSTANT_LEWIS_NUMBER']*need['lewis']
    for key in keys:
        value = case.get(key, scope).value
        count = len(value) if isinstance(value, (list, tuple)) else int(value is not None)
        if count != need['species']:
            errors.append(f"{key} has {count} entries. FLUID_MIXTURE needs {need['species']}, one per species with the remainder last.")
    if need['turbulent_off']:
        value = case.get('PRANDTL_TURB', scope).value
        if (len(value) if isinstance(value, (list, tuple)) else int(value is not None)) != need['species']:
            errors.append('SU2 8.6.0 stops here in laminar flow. Set TURBULENT_CONDUCTIVITY_MODEL = NONE, '
                          f"or give PRANDTL_TURB {need['species']} entries.")
    review, note = saved(case, scope)
    if note:
        notes.append(note)
    if review and not review['minimum'] <= need['temperature'] <= review['maximum']:
        errors.append('INC_TEMPERATURE_INIT is outside the reviewed mixture range. Review Materials.')
    return errors, notes
