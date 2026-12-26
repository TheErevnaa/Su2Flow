"""Reviewed single-isobar constants for SU2 8.6.0 fluid models and the laminar Prandtl number."""
from functools import lru_cache
import json
import math
import numpy as np
from . import library_corrections, library_notes, library_points, material_units
from .materials import LIBRARY, R
from .material_review import review_lines, write_review, write_values

PREFIX = b'% SU2Flow fluid v1 '
STALE = 'The saved fluid constants review no longer matches the configuration. Review Materials.'
CUBIC = ('VW_GAS', 'PR_GAS')
FIELDS = {
    'IDEAL_GAS': ('GAMMA_VALUE', 'GAS_CONSTANT'),
    'VW_GAS': ('GAMMA_VALUE', 'GAS_CONSTANT', 'CRITICAL_TEMPERATURE', 'CRITICAL_PRESSURE'),
    'PR_GAS': ('GAMMA_VALUE', 'GAS_CONSTANT', 'CRITICAL_TEMPERATURE', 'CRITICAL_PRESSURE', 'ACENTRIC_FACTOR'),
    'INC_IDEAL_GAS': ('MOLECULAR_WEIGHT', 'SPECIFIC_HEAT_CP'),
    'CONSTANT_DENSITY': ('INC_DENSITY_INIT', 'SPECIFIC_HEAT_CP'),
    'BOUSSINESQ': ('INC_DENSITY_INIT', 'THERMAL_EXPANSION_COEFF', 'SPECIFIC_HEAT_CP'),
    'CONSTANT_PRANDTL': ('PRANDTL_LAM',),
}
UNITS = dict(GAMMA_VALUE='', GAS_CONSTANT='J/(kg K)', CRITICAL_TEMPERATURE='K', CRITICAL_PRESSURE='Pa',
             ACENTRIC_FACTOR='', MOLECULAR_WEIGHT='g/mol', SPECIFIC_HEAT_CP='J/(kg K)',
             INC_DENSITY_INIT='kg/m³', THERMAL_EXPANSION_COEFF='1/K', PRANDTL_LAM='')
# Range each SU2 equation of state accepts for its compressibility factor. Outside it
# the solver silently keeps the previous value.
ANY_PHASE = ('CONSTANT_DENSITY', 'BOUSSINESQ', 'CONSTANT_PRANDTL')
FLOW = ('EULER', 'NAVIER_STOKES', 'RANS')
INCOMPRESSIBLE = ('INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS')
ACCEPTED = dict(VW_GAS=(.05, 1.01), PR_GAS=(.05, 1.0001))


def _positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


@lru_cache(maxsize=64)
def _record(path):
    return library_corrections.record(json.loads((LIBRARY/path).read_text(encoding='utf8')))


@lru_cache(maxsize=32)
def _data(material, phase, pressure, raw=False):
    from .transport import sources
    item = sources().get((material, phase, pressure))
    if item is None:
        raise ValueError('Choose an installed fluid, phase and listed pressure in Pa.')
    path, prefix, row, _ = item
    with np.load(path, allow_pickle=False) as archive:
        data = {key: archive[prefix+key] for key in ('T', 'rho', 'cp', 'cv', 'beta', 'mu', 'kappa', 'h')
                if prefix+key+'.npy' in archive.files or prefix+key in archive.files}
    if not raw:
        data = library_corrections.withhold(library_points.clean(data), material, phase, pressure)
    t = data['T']
    if t.ndim != 1 or not np.isfinite(t).all() or not np.all(np.diff(t) > 0):
        raise ValueError('Invalid temperature axis in the library.')
    return data, row, _record(row['source'])


def catalogue(query='', model=None):
    from .transport import sources
    if model is not None and model not in FIELDS:
        raise ValueError('Choose one of '+', '.join(FIELDS)+'.')
    rows = []
    for _, _, row, _ in sources().values():
        if query.casefold() not in (row['material']+' '+row['name']).casefold():
            continue
        if model not in (None, *ANY_PHASE) and row['phase'] == 'liquid':
            continue
        if model in CUBIC and _critical(row, model)[1]:
            continue
        rows.append({k: row[k] for k in ('material', 'name', 'phase', 'pressure', 'interval', 'source')})
    return rows


def _critical(row, model):
    """Return SI critical constants, or a reason they cannot be used."""
    constants = _record(row['source']).get('constants') or {}
    names = dict(CRITICAL_TEMPERATURE='Tc', CRITICAL_PRESSURE='pc')
    if model == 'PR_GAS':
        names['ACENTRIC_FACTOR'] = 'omega'
    values = {key: constants.get(name) for key, name in names.items()}
    for key, value in values.items():
        if type(value) not in (int, float) or not math.isfinite(value) or (key != 'ACENTRIC_FACTOR' and value <= 0):
            return {}, f"{row['material']} has no published {key} in the library."
    return values, ''


def _cubic(model, gas, critical):
    """Constants a and b as SU2 8.6.0 derives them, with the Peng-Robinson slope."""
    tc, pc = critical['CRITICAL_TEMPERATURE'], critical['CRITICAL_PRESSURE']
    if model == 'VW_GAS':
        return 27/64*(gas*tc)**2/pc, gas*tc/8/pc, 0.
    w = critical['ACENTRIC_FACTOR']
    slope = (.37464+1.54226*w-.26992*w*w if w <= .49
             else .379642+1.48503*w-.164423*w*w+.016666*w**3)
    return .45724*(gas*tc)**2/pc, .0778*gas*tc/pc, slope


def _compressibility(model, t, p, gas, critical):
    """Largest real root, the vapour branch that SU2 approaches from its start near one."""
    a, b, k = _cubic(model, gas, critical)
    alpha = (1+k*(1-np.sqrt(t/critical['CRITICAL_TEMPERATURE'])))**2 if model == 'PR_GAS' else np.ones_like(t)
    big_a, big_b = a*alpha*p/(gas*t)**2, b*p/(gas*t)
    result = np.empty_like(t)
    for i, (x, y) in enumerate(zip(big_a, big_b)):
        terms = ([1, -(1+y), x, -x*y] if model == 'VW_GAS'
                 else [1, y-1, x-2*y-3*y*y, y**3+y*y-x*y])
        roots = np.roots(terms)
        result[i] = max(r.real for r in roots if abs(r.imag) < 1e-7*max(1, abs(r)))
    return result


def _departure(model, t, rho, gas, critical):
    """Cv minus the ideal part, and Cp minus Cv, for the equation of state."""
    a, b, k = _cubic(model, gas, critical)
    free = 1-b*rho
    if model == 'VW_GAS':
        extra, slope_t, slope_rho = np.zeros_like(t), rho*gas/free, gas*t/free**2-2*a*rho
    else:
        tc = critical['CRITICAL_TEMPERATURE']
        root = 1+k*(1-np.sqrt(t/tc))
        den = 1+2*b*rho-(b*rho)**2
        extra = a*k*(k+1)*np.arctanh(math.sqrt(2)*b*rho/(1+b*rho))/(2*b*np.sqrt(2*t*tc))
        slope_t = rho*gas/free+a*k*root/np.sqrt(t*tc)*rho**2/den
        slope_rho = gas*t/free**2-a*root**2*2*rho*(1+b*rho)/den**2
    if np.any(free <= 0) or np.any(slope_rho <= 0):
        raise ValueError(f'{model} is not mechanically stable across this interval.')
    return extra, t*slope_t**2/(rho**2*slope_rho)


def used(model):
    """Library properties that the constants of this model come from or are compared with."""
    return dict(CONSTANT_DENSITY=('rho', 'cp'), BOUSSINESQ=('rho', 'beta', 'cp'), CONSTANT_PRANDTL=('mu', 'cp', 'kappa'),
                INC_IDEAL_GAS=('rho', 'cp')).get(model, ('rho', 'cp', 'cv'))


def _interval(data, needed, minimum, maximum):
    t = data['T']
    if any(key not in data for key in needed):
        raise ValueError('This isobar lacks '+', '.join(k for k in needed if k not in data)+'.')
    good = np.ones(len(t), dtype=bool)
    for key in needed:
        good &= np.isfinite(data[key]) & (data[key] > 0)
    edges = np.flatnonzero(np.diff(np.r_[False, good, False])).reshape(-1, 2)
    if not any(t[a] <= minimum < maximum <= t[b-1] for a, b in edges):
        raise ValueError('Stay inside one continuous interval with valid library data. '
                         'Available ranges: '+(', '.join(f'{t[a]:.6g}–{t[b-1]:.6g} K' for a, b in edges if b-a > 1) or 'none')+'.')


def preview(material, phase, pressure, model, minimum, maximum, temperature):
    """Fit nothing beyond one state: constants are matched at `temperature` and compared elsewhere."""
    return _preview(material, phase, pressure, model, minimum, maximum, temperature)


def _preview(material, phase, pressure, model, minimum, maximum, temperature, raw=False):
    if model not in FIELDS:
        raise ValueError('Choose one of '+', '.join(FIELDS)+'.')
    if not all(map(_positive, (pressure, minimum, maximum, temperature))) or not minimum <= temperature <= maximum or minimum == maximum:
        raise ValueError('Use an increasing interval in K that contains the reference temperature.')
    if phase == 'liquid' and model not in ANY_PHASE:
        raise ValueError(f'{model} describes a gas. Choose gas or supercritical data.')
    data, row, record = _data(material, phase, pressure, raw)
    needed = used(model)
    try:
        _interval(data, needed, minimum, maximum)
    except ValueError as exc:
        why = '' if raw else library_corrections.reason(material, phase, pressure, needed, minimum, maximum)
        raise ValueError(f'{exc} {why}'.strip()) from None
    x = data['T']
    t = np.unique(np.r_[x[(x >= minimum) & (x <= maximum)], np.linspace(minimum, maximum, 129), temperature])
    ref = {key: np.interp(t, x, data[key]) for key in needed}
    at = int(np.searchsorted(t, temperature))
    weight = (record.get('constants') or {}).get('molWeight')
    if model in ('IDEAL_GAS', *CUBIC, 'INC_IDEAL_GAS') and not _positive(weight):
        raise ValueError('The library record has no molecular weight.')
    notes = library_notes.notes(material, phase, pressure, data, needed, minimum, maximum)
    if model == 'CONSTANT_PRANDTL':
        source = {'Prandtl number': ref['mu']*ref['cp']/ref['kappa']}
        value = float(source['Prandtl number'][at])
        fields = dict(PRANDTL_LAM=value)
        predicted = {'Prandtl number': np.full_like(t, value)}
        notes.append('The solver computes conductivity as viscosity times Cp over this number. Its error also includes the case Cp and viscosity.')
    elif model == 'CONSTANT_DENSITY':
        fields = dict(INC_DENSITY_INIT=float(ref['rho'][at]), SPECIFIC_HEAT_CP=float(ref['cp'][at]))
        source = {'Density': ref['rho'], 'Cp': ref['cp']}
        predicted = {'Density': np.full_like(t, fields['INC_DENSITY_INIT']), 'Cp': np.full_like(t, fields['SPECIFIC_HEAT_CP'])}
    elif model == 'BOUSSINESQ':
        density, beta, cp = (float(ref[key][at]) for key in needed)
        fields = dict(INC_DENSITY_INIT=density, THERMAL_EXPANSION_COEFF=beta, SPECIFIC_HEAT_CP=cp)
        source = {'Density': ref['rho'], 'Cp': ref['cp']}
        predicted = {'Density': density*(1-beta*(t-temperature)), 'Cp': np.full_like(t, cp)}
    else:
        gas = R/weight
        if model == 'INC_IDEAL_GAS':
            cp = float(ref['cp'][at])
            fields = dict(MOLECULAR_WEIGHT=float(weight), SPECIFIC_HEAT_CP=cp)
            source = {'Density': ref['rho'], 'Cp': ref['cp']}
            predicted = {'Density': pressure/(gas*t), 'Cp': np.full_like(t, cp)}
            notes.append('Density is compared at the library pressure. The case thermodynamic pressure and initial density are not changed.')
        else:
            critical = {}
            if model in CUBIC:
                critical, reason = _critical(row, model)
                if reason:
                    raise ValueError(reason)
                z = _compressibility(model, t, pressure, gas, critical)
                lo, hi = ACCEPTED[model]
                if not np.isfinite(z).all() or np.any(z < lo) or np.any(z > hi):
                    raise ValueError(f'The solver accepts a {model} compressibility factor of {lo:g}–{hi:g}. '
                                     f'This interval gives {z.min():.5g}–{z.max():.5g}, where the solver keeps an earlier value.')
                rho = pressure/(z*gas*t)
                extra, gap = _departure(model, t, rho, gas, critical)
            else:
                rho, extra, gap = pressure/(gas*t), np.zeros_like(t), np.full_like(t, gas)
            base = float(ref['cv'][at]-extra[at])
            if not base > 0:
                raise ValueError('The library Cv leaves no positive ideal-gas part at the reference temperature.')
            fields = dict(GAMMA_VALUE=1+gas/base, GAS_CONSTANT=gas, **critical)
            cv = base+extra
            source = {'Density': ref['rho'], 'Cv': ref['cv'], 'Cp': ref['cp']}
            predicted = {'Density': rho, 'Cv': cv, 'Cp': cv+gap}
            notes.append('GAMMA_VALUE is the ideal-gas ratio that reproduces the library Cv at the reference temperature. The solver keeps that part constant.')
            if model == 'VW_GAS':
                notes.append('Van der Waals constants come from the critical point and are approximate for most gases.')
    errors = {}
    for key, values in source.items():
        relative = abs(predicted[key]/values-1)
        if not np.isfinite(relative).all():
            raise ValueError('The model gives an invalid value within this interval.')
        i = int(relative.argmax())
        errors[key] = dict(error=float(relative[i]), worst=float(t[i]))
    notes += [str(n) for n in (record.get('quality') or {}).get('cautions') or ()]
    reference = (record.get('constants') or {}).get('referenceState')
    notes.append('Enthalpy and entropy offsets are not transferred. The solver uses its own zero'
                 +(f', the library uses {reference}.' if reference else '.'))
    pick = np.unique(np.linspace(0, len(t)-1, 25, dtype=int))
    return dict(material=material, phase=phase, pressure=pressure, model=model, interval=[minimum, maximum],
                temperature=temperature, source=row['source'],
                fields=[dict(key=k, value=fields[k], unit=UNITS[k]) for k in FIELDS[model]],
                errors=errors, max_error=max(e['error'] for e in errors.values()),
                curve={key: [[float(t[i]), float(source[key][i]), float(predicted[key][i])] for i in pick] for key in source},
                notes=notes)


def standard_air(case, scope):
    """What SU2 uses in place of the stored gas values for STANDARD_AIR. CConfig.cpp 4298, CEulerSolver.cpp 871."""
    get = lambda key: case.get(key, scope).value
    if get('SOLVER') not in ('EULER', 'NAVIER_STOKES', 'RANS') or get('FLUID_MODEL') != 'STANDARD_AIR':
        return {}
    return dict(GAMMA_VALUE=1.4, GAS_CONSTANT=1716.49 if get('SYSTEM_MEASUREMENTS') == 'US' else 287.058)


def effective(case, scope):
    """The fluid model that SU2 uses. A constant or Boussinesq density replaces the written one (CConfig.cpp 5490-5493)."""
    get = lambda key: case.get(key, scope).value
    if get('SOLVER') in INCOMPRESSIBLE and get('INC_DENSITY_MODEL') in ('CONSTANT', 'BOUSSINESQ'):
        return 'CONSTANT_DENSITY'
    return get('FLUID_MODEL')


def written(case, scope, model):
    """The settings of a transfer that SU2 reads now. It reads no heat capacity of a constant-density fluid without energy."""
    keys = FIELDS[model]
    from .operating import energy
    if model == 'CONSTANT_DENSITY' and not energy(case, scope)[0]:
        keys = tuple(k for k in keys if k != 'SPECIFIC_HEAT_CP')
    return keys


def limit(case, scope, result, keys):
    """Keep only these settings of a preview, and the errors that belong to them."""
    if 'SPECIFIC_HEAT_CP' in keys or 'SPECIFIC_HEAT_CP' not in {f['key'] for f in result['fields']}:
        return result
    errors = {k: v for k, v in result['errors'].items() if k != 'Cp'}
    return dict(result, fields=[f for f in result['fields'] if f['key'] in keys], errors=errors,
                max_error=max(e['error'] for e in errors.values()),
                curve={k: v for k, v in result['curve'].items() if k != 'Cp'},
                notes=[*result['notes'], 'The energy equation is off, so the solver uses no heat capacity and none is written.'])


def model_for(case, scope):
    """Equation-of-state transfer that matches the case, or None."""
    get = lambda key: case.get(key, scope).value
    if get('SYSTEM_MEASUREMENTS') != 'SI':
        return None                      # SU2 takes US units only with STANDARD_AIR
    fluid, solver = effective(case, scope), get('SOLVER')
    if solver in ('EULER', 'NAVIER_STOKES', 'RANS'):
        return fluid if fluid in ('IDEAL_GAS', *CUBIC) else None
    if solver in INCOMPRESSIBLE and (solver != 'INC_EULER' or get('INC_DENSITY_MODEL') == 'CONSTANT'):
        density = get('INC_DENSITY_MODEL')
        if fluid == 'INC_IDEAL_GAS' and density == 'VARIABLE':
            return fluid
        if fluid == 'CONSTANT_DENSITY':
            return 'BOUSSINESQ' if density == 'BOUSSINESQ' else 'CONSTANT_DENSITY' if density == 'CONSTANT' else None
    return None


def applicable(session, scope, model):
    if scope not in session.active or model not in FIELDS:
        return False
    case = session.case
    get = lambda key: case.get(key, scope).value
    if model == 'CONSTANT_PRANDTL':
        ready = ((get('SYSTEM_MEASUREMENTS') == 'SI' or get('SOLVER') in FLOW) and effective(case, scope) not in ('FLUID_MIXTURE', 'FLUID_FLAMELET', 'FLUID_CANTERA', 'COOLPROP')
                 and get('SOLVER') in ('NAVIER_STOKES', 'RANS', 'INC_NAVIER_STOKES', 'INC_RANS')
                 and get('CONDUCTIVITY_MODEL') == 'CONSTANT_PRANDTL')
    else:
        ready = model_for(case, scope) == model
    return bool(ready and set(written(case, scope, model)) <= set(session.active[scope]))


def _state(case, scope):
    return material_units.state(case, scope)


def apply(session, material, phase, pressure, model, minimum, maximum, tolerance, scope='master', confirm=False, accept=False):
    """Write one reviewed set of constants, matched at the case's initial or freestream temperature.

    With `accept` the error above the tolerance was shown to the user, who takes the values anyway."""
    if confirm is not True or type(tolerance) not in (int, float) or not 0 <= tolerance < 1:
        raise ValueError('Confirm this transfer and choose a fractional tolerance below one.')
    if not applicable(session, scope, model):
        raise ValueError(f'Select an SI flow case whose settings use {model} before importing.')
    case = session.case
    temperature = _state(case, scope)
    if temperature is None or not minimum <= temperature <= maximum:
        raise ValueError('The initial or freestream temperature is outside the reviewed interval.')
    keys = written(case, scope, model)
    result = limit(case, scope, preview(material, phase, pressure, model, minimum, maximum, temperature), keys)
    for key in keys:
        current = case.get(key, scope).value
        if isinstance(current, (list, tuple)) and len(current) > 1:
            raise ValueError(f'{key} has {len(current)} entries. Use the mixture transfer for species lists.')
    if result['max_error'] > tolerance:
        if accept:
            tolerance = accepted(result['max_error'])
    if result['max_error'] > tolerance:
        raise ValueError(f"The largest error is {100*result['max_error']:.3g}%, above the selected tolerance.")
    if model in ('IDEAL_GAS', *CUBIC):
        stream = case.get('FREESTREAM_PRESSURE', scope).value
        if stream is not None and not math.isclose(float(stream), pressure, rel_tol=.01):
            result['notes'].append(f'FREESTREAM_PRESSURE is {float(stream):g} Pa. The errors above apply at {pressure:g} Pa.')
    rows = [dict(key=f['key'], value=format(f['value'], '.17g'), raw=True, scope=scope) for f in result['fields']]
    saved_rows = _reviews(case, scope)[0]
    saved_rows = [r for r in saved_rows if (r[0] == 'CONSTANT_PRANDTL') != (model == 'CONSTANT_PRANDTL')]
    entry = [model, material, phase, pressure, minimum, maximum, temperature, tolerance]
    write_values(session, scope, rows, PREFIX, lambda draft: write_review(draft, scope, PREFIX, [*saved_rows, entry]))
    return result


def accepted(error):
    """The limit that is stored for an error which the user accepted."""
    return math.nextafter(float(error), math.inf)


def _reviews(case, scope):
    lines = review_lines(case.document(scope), PREFIX)
    if not lines:
        return [], ''
    try:
        if len(lines) != 1 or len(lines[0]) > 1024:
            return [], STALE
        rows = json.loads(lines[0])
        if not isinstance(rows, list) or not 1 <= len(rows) <= 2 or not all(
                isinstance(r, list) and len(r) == 8 and isinstance(r[0], str) and r[0] in FIELDS for r in rows):
            return [], STALE
        return rows, ''
    except (ValueError, RecursionError):
        return [], STALE


def saved(case, scope='master'):
    """Reviews that still reproduce the values in effect, including those inherited from the master file."""
    rows, note = _reviews(case, scope)
    if scope != 'master':
        own = {r[0] == 'CONSTANT_PRANDTL' for r in rows}
        rows = rows+[r for r in _reviews(case, 'master')[0] if (r[0] == 'CONSTANT_PRANDTL') not in own
                     and all(case.get(k, scope).inherited_from == 'master' for k in written(case, scope, r[0]))]
    result = []
    for row in rows:
        try:
            model, material, phase, pressure, low, high, temperature, tolerance = row
            fit = preview(material, phase, pressure, model, low, high, temperature)
            fit = limit(case, scope, fit, written(case, scope, model))
            for field in fit['fields']:
                value = case.get(field['key'], scope).value
                if isinstance(value, (list, tuple)):
                    value, = value
                if not math.isclose(float(value), field['value'], rel_tol=1e-12):
                    raise ValueError
            if type(tolerance) not in (int, float) or fit['max_error'] > tolerance:
                raise ValueError
            result.append(dict(model=model, material=material, phase=phase, pressure=pressure, minimum=low,
                               maximum=high, temperature=temperature, tolerance=tolerance))
        except (ValueError, TypeError, KeyError, ArithmeticError, OSError):
            note = STALE
    return result, note


def audit(case, scope='master'):
    reviews, note = saved(case, scope)
    errors, notes = [], [note] if note else []
    get = lambda key: case.get(key, scope).value
    for item in reviews:
        model = item['model']
        active = (get('CONDUCTIVITY_MODEL') == model if model == 'CONSTANT_PRANDTL' else model_for(case, scope) == model)
        if not active:
            notes.append(f'The saved {model} constants are inactive for the current solver or fluid model.')
            continue
        temperature = _state(case, scope)
        if temperature is None or not item['minimum'] <= temperature <= item['maximum']:
            errors.append(f"The initial or freestream temperature is outside the reviewed {item['material']} range of "
                          f"{item['minimum']:g}–{item['maximum']:g} K. Review Materials.")
    for key, value in standard_air(case, scope).items():
        if case.get(key, scope).is_set and float(get(key)) != value:
            notes.append(f'FLUID_MODEL = STANDARD_AIR uses {key} = {value:g}. The solver ignores the stored {float(get(key)):g}. '
                         'Select IDEAL_GAS to use your value.')
    if str(get('SOLVER')) in ('EULER', 'NAVIER_STOKES', 'RANS') and get('FLUID_MODEL') in CUBIC:
        for key in FIELDS[get('FLUID_MODEL')]:
            if not case.get(key, scope).is_set:
                notes.append(f'{key} is not set. The solver uses its default, which may describe another gas.')
    return errors, notes
