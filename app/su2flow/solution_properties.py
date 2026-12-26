"""Incompressible fits, solutions and humid air from the FoamFlow library for SU2 8.6.0.

Every transfer describes one fixed composition. SU2 receives constants, a Sutherland law
or five-term polynomials in kelvin (CConfig.cpp 1410-1421, option_structure.hpp 284).
Nothing is extrapolated in temperature, composition or pressure.
"""
from functools import lru_cache
import json
import math
import numpy as np
from numpy.polynomial import Polynomial
from . import fluid_models, library_corrections, library_limits
from .fluid_models import _positive, _record
from .material_review import check_polynomial, review_lines, write_review, write_values
from .materials import LIBRARY, R, _recovery_issue, check_transfer

PREFIX = b'% SU2Flow solution v1 '
STALE = 'The saved solution or humid-air review no longer matches the configuration. Review Materials.'
HUMID = 'HumidAir'
FIELDS = {
    'CONSTANT_DENSITY': ('INC_DENSITY_INIT', 'SPECIFIC_HEAT_CP'),
    'BOUSSINESQ': ('INC_DENSITY_INIT', 'THERMAL_EXPANSION_COEFF', 'SPECIFIC_HEAT_CP'),
    'INC_IDEAL_GAS': ('INC_DENSITY_INIT', 'MOLECULAR_WEIGHT', 'SPECIFIC_HEAT_CP'),
    'INC_IDEAL_GAS_POLY': ('INC_DENSITY_INIT', 'MOLECULAR_WEIGHT', 'CP_POLYCOEFFS'),
    'CONSTANT_VISCOSITY': ('MU_CONSTANT',),
    'SUTHERLAND': ('MU_REF', 'MU_T_REF', 'SUTHERLAND_CONSTANT'),
    'POLYNOMIAL_VISCOSITY': ('MU_POLYCOEFFS',),
    'CONSTANT_CONDUCTIVITY': ('THERMAL_CONDUCTIVITY_CONSTANT',),
    'POLYNOMIAL_CONDUCTIVITY': ('KT_POLYCOEFFS',),
    'CONSTANT_PRANDTL': ('PRANDTL_LAM',),
}
STATE = ('CONSTANT_DENSITY', 'BOUSSINESQ', 'INC_IDEAL_GAS', 'INC_IDEAL_GAS_POLY')
VISCOSITY = ('CONSTANT_VISCOSITY', 'SUTHERLAND', 'POLYNOMIAL_VISCOSITY')
GASES = ('INC_IDEAL_GAS', 'INC_IDEAL_GAS_POLY', 'SUTHERLAND')
UNITS = dict(INC_DENSITY_INIT='kg/m³', SPECIFIC_HEAT_CP='J/(kg K)', THERMAL_EXPANSION_COEFF='1/K', MOLECULAR_WEIGHT='g/mol',
             MU_CONSTANT='Pa s', MU_REF='Pa s', MU_T_REF='K', SUTHERLAND_CONSTANT='K', THERMAL_CONDUCTIVITY_CONSTANT='W/(m K)',
             PRANDTL_LAM='', CP_POLYCOEFFS='J/(kg K), powers of K', MU_POLYCOEFFS='Pa s, powers of K',
             KT_POLYCOEFFS='W/(m K), powers of K')
NEEDS = dict(CONSTANT_PRANDTL=('mu', 'cp', 'kappa'), **dict.fromkeys(VISCOSITY, ('mu',)),
             **dict.fromkeys(('CONSTANT_CONDUCTIVITY', 'POLYNOMIAL_CONDUCTIVITY'), ('kappa',)))
NAMES = dict(mu='Viscosity', kappa='Conductivity', cp='Cp', rho='Density')
# Library records that are not a single flowing phase.
REFUSED = {'INCOMP_Food': 'This is a food component without viscosity data, not a fluid.',
           'INCOMP_Ice': 'This is an ice slurry. The solver has no melting or solid fraction for an incompressible fluid.'}


def group(model):
    return 'state' if model in STATE else 'viscosity' if model in VISCOSITY else 'conductivity'


@lru_cache(maxsize=1)
def _index():
    rows = json.loads((LIBRARY/'index.json').read_text(encoding='utf8'))['materials']
    return {r['id']: r for r in rows if r['category'] in ('fluid/incompressible', 'fluid/solution', 'fluid/humid-air')}


def refusal(material):
    return next((reason for prefix, reason in REFUSED.items() if material.startswith(prefix)), '')


def _source(material):
    if not isinstance(material, str) or material not in _index():
        raise ValueError('Choose an incompressible fit, a solution or humid air from the library.')
    if refusal(material):
        raise ValueError(refusal(material))
    path = _index()[material]['file'].replace('\\', '/')
    return path, _record(path)


@lru_cache(maxsize=16)
def _arrays(path, raw=False):
    with np.load((LIBRARY/path).with_suffix('.npz'), allow_pickle=False) as archive:
        data = {key: archive[key] for key in archive.files}
    if data['T'].ndim != 1 or not np.isfinite(data['T']).all() or not np.all(np.diff(data['T']) > 0):
        raise ValueError('Invalid temperature axis in the library.')
    material = _record(path)['id']
    return data if raw else library_corrections.grid(material, library_limits.mask(material, data))


def basis(record):
    """Meaning of the composition value, or None for a fluid of fixed composition."""
    if record['id'] == HUMID:
        return 'relative humidity'
    name = record['constants'].get('fractionBasis')
    return name and name+' fraction'


def _pressures(record, data):
    if record['id'] == HUMID:
        return [int(p) for p in data['p']]
    return [int(record['grid']['p']['value'])]+[int(p) for p in data.get('p_hp', ())]


def _humid(data, record, humidity, pressure, temperature):
    """Properties at the water content that `humidity` gives at `temperature`."""
    if type(humidity) not in (int, float) or not 0 <= humidity <= 1:
        raise ValueError('Relative humidity is a fraction from 0 to 1 at the reference temperature.')
    t, r = data['T'], data['R']
    if not t[0] <= temperature <= t[-1]:
        raise ValueError(f'The humid-air table covers {t[0]:g}–{t[-1]:g} K.')
    page = int(np.flatnonzero(data['p'] == pressure)[0])
    dry, water = record['constants']['molWeightDryAir'], record['constants']['molWeightWater']
    ratio = data['W'][page]
    mole = ratio/(ratio+water/dry)
    amount = 0.
    if humidity:
        at = min(int(np.searchsorted(t, temperature, 'right'))-1, len(t)-2)
        ends = [np.interp(humidity, r, mole[i]) for i in (at, at+1)]
        if not np.isfinite(ends).all():
            raise ValueError('The library has no humid-air data at this humidity, temperature and pressure.')
        # Vapour pressure is close to exponential in temperature.
        part = (temperature-t[at])/(t[at+1]-t[at])
        amount = float(math.exp((1-part)*math.log(ends[0])+part*math.log(ends[1])))
    result = {key: np.full(len(t), np.nan) for key in ('rho', 'cp', 'mu', 'kappa')}
    wet = np.zeros(len(t), dtype=bool)
    for i, row in enumerate(mole):
        known = np.isfinite(row)
        if amount <= row[known][-1]:
            for key, name in dict(rho='rho', cp='cp_ha', mu='mu', kappa='kappa').items():
                result[key][i] = np.interp(amount, row[known], data[name][page, i][known])
        else:
            wet[i] = known[-1]
    return dict(result, T=t), dict(mole=amount, ratio=amount/(1-amount)*water/dry, wet=wet,
                                   weight=dry*(1-amount)+water*amount)


def _table(material, composition, pressure, temperature, raw=False):
    path, record = _source(material)
    data = _arrays(path, raw)
    if type(pressure) is not int or pressure not in _pressures(record, data):
        raise ValueError('Choose a listed library pressure in Pa. Available: '+', '.join(map(str, _pressures(record, data)))+'.')
    kind = basis(record)
    if material == HUMID:
        table, state = _humid(data, record, composition, pressure, temperature)
        return table, state, record, path
    suffix = '' if pressure == record['grid']['p']['value'] else '_hp'
    keys = [k for k in ('rho', 'cp', 'mu', 'kappa') if k+suffix in data]
    if kind is None:
        if composition is not None:
            raise ValueError(f'{material} has a fixed composition. Leave the composition empty.')
        return dict({k: data[k+suffix] for k in keys}, T=data['T']), {}, record, path
    listed = data['x']
    match = np.flatnonzero(np.isclose(listed, composition, rtol=1e-9, atol=1e-12)) if type(composition) in (int, float) else ()
    if len(match) != 1:
        raise ValueError(f'Choose a listed {kind}. SU2Flow does not interpolate or extrapolate composition. Available: '
                         +', '.join(f'{x:g}' for x in listed)+'.')
    return dict({k: data[k+suffix][match[0]] for k in keys}, T=data['T']), {}, record, path


def _spans(table, keys):
    good = np.ones(len(table['T']), dtype=bool)
    for key in keys:
        good &= np.isfinite(table[key]) & (table[key] > 0) if key in table else False
    edges = np.flatnonzero(np.diff(np.r_[False, good, False])).reshape(-1, 2)
    return [(int(a), int(b)) for a, b in edges if b-a > 1]


def catalogue(query='', model=None):
    if model is not None and model not in FIELDS:
        raise ValueError('Choose one of '+', '.join(FIELDS)+'.')
    needed = NEEDS.get(model, ('rho', 'cp'))
    rows = []
    for material, item in _index().items():
        if query.casefold() not in (material+' '+item['name']+' '+item['category']).casefold() or refusal(material):
            continue
        if material != HUMID and model in GASES:
            continue
        path, record = _source(material)
        data, kind, entries = _arrays(path), basis(record), []
        for pressure in _pressures(record, data):
            if material == HUMID:
                entries.append(dict(composition=None, pressure=pressure, interval=[float(data['T'][0]), float(data['T'][-1])]))
                continue
            for value in map(float, data['x']) if kind else (None,):
                table = _table(material, value, pressure, None)[0]
                entries += [dict(composition=value, pressure=pressure, interval=[float(table['T'][a]), float(table['T'][b-1])])
                            for a, b in _spans(table, needed)]
        if entries:
            rows.append(dict(material=material, name=item['name'], category=item['category'], basis=kind,
                             source=path, entries=entries))
    return rows


def targets(material):
    """Usable SU2 models for one record and a reason for each refused one."""
    if refusal(material):
        return [], {'Fluid models': refusal(material)}
    path, record = _source(material)
    gas, usable, refused = material == HUMID, [], {}
    data = _arrays(path)
    for model in FIELDS:
        missing = [NAMES[k] for k in NEEDS.get(model, ('rho', 'cp'))
                   if not np.isfinite(data.get('cp_ha' if gas and k == 'cp' else k, np.nan)).any()]
        if model in GASES and not gas:
            refused[model] = 'The record is not an ideal gas and has no molecular weight.'
        elif missing:
            refused[model] = 'The library has no '+' or '.join(missing).lower()+' values.'
        else:
            usable.append(model)
    refused['Compressible gas models'] = ('CoolProp gives no humid-air Cv, so GAMMA_VALUE cannot be set.' if gas
                                          else 'Pressure-independent correlations have no equation of state.')
    refused['FLUID_MIXTURE'] = ('The record is one fixed water content. Species need separate vapour and air constants.' if gas
                                else 'The solver mixes species as ideal gases, not as a liquid solution.')
    if gas:
        refused['Condensation'] = 'Incompressible flow has no condensation or saturation limit.'
    return usable, refused


def _polynomial(t, ref):
    fit = Polynomial.fit(t, ref, 4, w=1/ref).convert()
    values = [float(v) for v in np.pad(fit.coef, (0, 5-len(fit.coef)))]
    fit = Polynomial(values)
    for root in fit.deriv().roots():
        if np.isreal(root) and t[0] < root.real < t[-1] and fit(root.real) <= 0:
            raise ValueError('The polynomial becomes nonpositive between samples.')
    return values, fit(t)


def preview(material, composition, pressure, model, minimum, maximum, temperature, raw=False):
    """Match one composition at `temperature` and compare SU2's law with the library elsewhere.

    `raw` includes withheld points. Only `saved` uses it, to recognise values of an older project.
    """
    if model not in FIELDS:
        raise ValueError('Choose one of '+', '.join(FIELDS)+'.')
    if not all(map(_positive, (minimum, maximum, temperature))) or not minimum <= temperature <= maximum or minimum == maximum:
        raise ValueError('Use an increasing interval in K that contains the reference temperature.')
    table, state, record, path = _table(material, composition, pressure, temperature, raw)
    if model in GASES and material != HUMID:
        raise ValueError(f'{model} describes an ideal gas. {material} has no molecular weight or gas data.')
    needed, x = NEEDS.get(model, ('rho', 'cp')), table['T']
    spans = _spans(table, needed)
    span = next(((a, b) for a, b in spans if x[a] <= minimum and maximum <= x[b-1]), None)
    if span is None:
        wet = state.get('wet')
        if wet is not None and wet[(x >= minimum-np.diff(x).max()) & (x <= maximum)].any():
            raise ValueError('Water would condense within this interval. The solver has no condensation. '
                             'Raise the minimum temperature or lower the humidity.')
        reason = next(filter(None, (library_limits.withheld(material, k, composition, maximum) for k in needed)), '') \
            or library_corrections.changed(material, needed, maximum)
        raise ValueError('Stay inside one interval with valid library data. Available: '
                         +(', '.join(f'{x[a]:.6g}–{x[b-1]:.6g} K' for a, b in spans) or 'none')+'.'+(' '+reason if reason else ''))
    part = slice(*span)
    inside = (x >= minimum) & (x <= maximum)
    if model.startswith('POLYNOMIAL_') or model in ('SUTHERLAND', 'INC_IDEAL_GAS_POLY'):
        if inside.sum() < 6:
            raise ValueError('Include at least six library temperatures for a fitted curve.')
    t = np.unique(np.r_[x[inside], np.linspace(minimum, maximum, 257), temperature])
    ref = {k: np.interp(t, x[part], table[k][part]) for k in needed}
    at = int(np.searchsorted(t, temperature))
    point = {k: float(v[at]) for k, v in ref.items()}
    flat = lambda value: np.full_like(t, value)
    notes = [f'One {basis(record)} for the whole case. The solver does not transport or change this composition.'] if basis(record) else []
    if model in STATE:
        fields = dict(INC_DENSITY_INIT=point['rho'], SPECIFIC_HEAT_CP=point['cp'])
        source = dict(Density=ref['rho'], Cp=ref['cp'])
        predicted = dict(Density=flat(point['rho']), Cp=flat(point['cp']))
        if model == 'BOUSSINESQ':
            slope = np.gradient(table['rho'][part], x[part], edge_order=2 if span[1]-span[0] > 2 else 1)/table['rho'][part]
            beta = -float(np.interp(temperature, x[part], slope))
            if beta <= 0:
                raise ValueError('The library density does not fall with temperature here, so no positive expansion coefficient exists.')
            fields['THERMAL_EXPANSION_COEFF'] = beta
            predicted['Density'] = point['rho']*(1-beta*(t-temperature))
            notes.append('The expansion coefficient is the slope of the library density at the reference temperature.')
        elif model in GASES:
            fields['MOLECULAR_WEIGHT'] = state['weight']
            predicted['Density'] = point['rho']*temperature/t
            notes.append('Density follows the ideal gas law from INC_DENSITY_INIT at the reference temperature. '
                         f"The molecular weight alone gives {pressure*state['weight']/(R*temperature):.6g} kg/m³ at this pressure.")
            if model == 'INC_IDEAL_GAS_POLY':
                del fields['SPECIFIC_HEAT_CP']
                fields['CP_POLYCOEFFS'], predicted['Cp'] = _polynomial(t, ref['cp'])
    elif model == 'CONSTANT_PRANDTL':
        source = {'Prandtl number': ref['mu']*ref['cp']/ref['kappa']}
        fields = dict(PRANDTL_LAM=float(source['Prandtl number'][at]))
        predicted = {'Prandtl number': flat(fields['PRANDTL_LAM'])}
        notes.append('The solver computes conductivity as viscosity times Cp over this number. Its error also includes the case Cp and viscosity.')
    else:
        key, = needed
        source = {NAMES[key]: ref[key]}
        if model == 'SUTHERLAND':
            # T^1.5/mu is linear in T. The reference state reproduces the library viscosity law at T_ref.
            z = t**1.5/ref['mu']
            offset, slope = Polynomial.fit(t, z, 1, w=1/z).convert().coef
            shift = float(offset/slope) if slope > 0 else -1
            if not (math.isfinite(shift) and shift >= 0):
                raise ValueError('The selected data do not yield a physical Sutherland fit.')
            value = temperature**1.5/float(offset+slope*temperature)
            fields = dict(MU_REF=value, MU_T_REF=float(temperature), SUTHERLAND_CONSTANT=shift)
            curve = value*(t/temperature)**1.5*(temperature+shift)/(t+shift)
        elif model.startswith('POLYNOMIAL_'):
            values, curve = _polynomial(t, ref[key])
            fields = {FIELDS[model][0]: values}
        else:
            fields, curve = {FIELDS[model][0]: point[key]}, flat(point[key])
        predicted = {NAMES[key]: curve}
    errors = {}
    for key, values in source.items():
        if not np.isfinite(predicted[key]).all() or np.min(predicted[key]) <= 0:
            raise ValueError(f'{key} is not positive and finite across this interval.')
        relative = abs(predicted[key]/values-1)
        worst = int(relative.argmax())
        errors[key] = dict(error=float(relative[worst]), worst=float(t[worst]))
    if material == HUMID:
        notes.append(f"Humidity ratio {state['ratio']:.6g} kg water per kg dry air, held fixed. "
                     'Relative humidity changes with temperature. The solver has no condensation.')
    else:
        notes.append('The correlation does not depend on pressure. The listed pressure only keeps the fluid liquid.')
    notes += [str(n) for n in (record.get('quality') or {}).get('cautions') or ()]
    if model in STATE:
        notes.append('Enthalpy and entropy offsets are not transferred. Only differences are meaningful.')
    pick = np.unique(np.linspace(0, len(t)-1, 25, dtype=int))
    return dict(material=material, composition=composition, basis=basis(record), pressure=pressure, model=model,
                interval=[minimum, maximum], temperature=temperature, source=path,
                fields=[dict(key=k, value=fields[k], unit=UNITS[k]) for k in FIELDS[model]],
                errors=errors, max_error=max(e['error'] for e in errors.values()),
                curve={k: [[float(t[i]), float(source[k][i]), float(predicted[k][i])] for i in pick] for k in source},
                notes=notes)


def models(case, scope):
    """Transfers that match the current SU2 choices, state first."""
    get = lambda key: case.get(key, scope).value
    if get('SYSTEM_MEASUREMENTS') != 'SI' or get('SOLVER') not in fluid_models.INCOMPRESSIBLE:
        return []
    fluid, density = fluid_models.effective(case, scope), get('INC_DENSITY_MODEL')
    gas = fluid in ('INC_IDEAL_GAS', 'INC_IDEAL_GAS_POLY') and density == 'VARIABLE'
    if not gas and (fluid != 'CONSTANT_DENSITY' or density not in ('CONSTANT', 'BOUSSINESQ')):
        return []
    result = [fluid if gas else 'BOUSSINESQ' if density == 'BOUSSINESQ' else 'CONSTANT_DENSITY']
    if get('SOLVER') == 'INC_EULER':
        return result if result == ['CONSTANT_DENSITY'] else []                   # no viscosity and no conductivity
    viscosity, conductivity = get('VISCOSITY_MODEL'), get('CONDUCTIVITY_MODEL')
    if viscosity in VISCOSITY and (gas or viscosity != 'SUTHERLAND'):
        result.append(viscosity)
    if conductivity in FIELDS:
        result.append(conductivity)
    return result


def available(session, scope='master'):
    """Models with every written setting active in this scope."""
    if scope not in session.active:
        return []
    return [m for m in models(session.case, scope) if set(written(session.case, scope, m)) <= set(session.active[scope])]


def written(case, scope, model):
    return fluid_models.written(case, scope, model) if model in ('CONSTANT_DENSITY', 'BOUSSINESQ') else FIELDS[model]


def _conflicts(case, scope, model, pressure):
    """CConfig.cpp 5499-5522 stops on the first two. The third leaves the written density unused."""
    get = lambda key: case.get(key, scope).value
    operating = get('INIT_OPTION_INC') == 'OPERATING_PRESSURE'
    if model == 'BOUSSINESQ' and get('BODY_FORCE'):
        return 'The solver does not accept BODY_FORCE with the Boussinesq model.'
    if model in ('CONSTANT_DENSITY', 'BOUSSINESQ') and operating:
        return 'A constant-density fluid needs INIT_OPTION_INC = DENSITY_INIT.'
    if model in STATE and operating and not math.isclose(float(get('THERMODYNAMIC_PRESSURE')), pressure, rel_tol=.01):
        return f'INIT_OPTION_INC = OPERATING_PRESSURE needs THERMODYNAMIC_PRESSURE near the library pressure of {pressure} Pa.'
    return ''


def _written(value):
    if isinstance(value, list):
        return '( '+', '.join(format(v, '.17g') for v in value)+' )'
    return format(value, '.17g')


def apply(session, material, composition, pressure, model, minimum, maximum, tolerance, scope='master', confirm=False, accept=False):
    if confirm is not True or type(tolerance) not in (int, float) or not 0 <= tolerance < 1:
        raise ValueError('Confirm this transfer and choose a fractional tolerance below one.')
    if model not in available(session, scope):
        raise ValueError(f'Select an SI incompressible case whose settings use {model} before importing.')
    case = session.case
    temperature = float(case.get('INC_TEMPERATURE_INIT', scope).value or 0)
    if not minimum <= temperature <= maximum:
        raise ValueError('INC_TEMPERATURE_INIT is outside the reviewed interval.')
    result = fluid_models.limit(case, scope, preview(material, composition, pressure, model, minimum, maximum, temperature),
                                written(case, scope, model))
    for field in result['fields']:
        current = case.get(field['key'], scope).value
        if not isinstance(field['value'], list) and isinstance(current, (list, tuple)) and len(current) > 1:
            raise ValueError(f"{field['key']} has {len(current)} entries. This transfer supplies one fluid.")
    conflict = _conflicts(case, scope, model, pressure)
    if conflict:
        raise ValueError(conflict)
    if model == 'INC_IDEAL_GAS_POLY':
        check_transfer(session, scope, _heat_capacity(result))
    if accept and result['max_error'] > tolerance:
        tolerance = fluid_models.accepted(result['max_error'])
    if result['max_error'] > tolerance:
        raise ValueError(f"The largest error is {100*result['max_error']:.3g}%, above the selected tolerance.")
    kept = [r for r in _rows(case, scope)[0] if group(r[0]) != group(model)]
    entry = [model, material, composition, pressure, minimum, maximum, temperature, tolerance]
    write_values(
        session, scope, [dict(key=f['key'], value=_written(f['value']), raw=True, scope=scope) for f in result['fields']], PREFIX,
        lambda draft: write_review(draft, scope, PREFIX, [*kept, entry]))
    return result


def _heat_capacity(result):
    values = next(f['value'] for f in result['fields'] if f['key'] == 'CP_POLYCOEFFS')
    return dict(coefficients=values, interval=result['interval'], intervals=[result['interval']])


def _rows(case, scope):
    lines = review_lines(case.document(scope), PREFIX)
    if not lines:
        return [], ''
    try:
        rows = json.loads(lines[0]) if len(lines) == 1 and len(lines[0]) <= 1024 else None
        if (not isinstance(rows, list) or not 1 <= len(rows) <= 3
                or not all(isinstance(r, list) and len(r) == 8 and r[0] in FIELDS for r in rows)
                or len({group(r[0]) for r in rows}) != len(rows)):
            return [], STALE
        return rows, ''
    except (ValueError, TypeError, RecursionError):
        return [], STALE


def _written_in(case, scope, fit):
    for field in fit['fields']:
        value = case.get(field['key'], scope).value
        value = list(value) if isinstance(value, (list, tuple)) else [value]
        wanted = field['value'] if isinstance(field['value'], list) else [field['value']]
        if len(value) != len(wanted) or not all(math.isclose(float(a), b, rel_tol=1e-12) for a, b in zip(value, wanted)):
            return False
    return True


def _same(case, scope, *arguments):
    """True when the case holds the values that the corrected library gives."""
    try:
        return _written_in(case, scope, fluid_models.limit(case, scope, preview(*arguments), written(case, scope, arguments[3])))
    except ValueError:
        return False


def saved(case, scope='master'):
    """Reviews that still reproduce the values in effect, including those inherited from the master file."""
    rows, note = _rows(case, scope)
    if scope != 'master':
        own = {group(r[0]) for r in rows}
        rows = rows+[r for r in _rows(case, 'master')[0] if group(r[0]) not in own
                     and all(case.get(k, scope).inherited_from == 'master' for k in written(case, scope, r[0]))]
    result = []
    for model, material, composition, pressure, low, high, temperature, tolerance in rows:
        try:
            reason = next(filter(None, (library_limits.withheld(material, k, composition, high)
                                        for k in NEEDS.get(model, ('rho', 'cp')))), '')
            fixed = library_corrections.changed(material, NEEDS.get(model, ('rho', 'cp')), high)
            if fixed and not _same(case, scope, material, composition, pressure, model, low, high, temperature):
                reason = fixed
            fit = preview(material, composition, pressure, model, low, high, temperature, raw=bool(reason))
            fit = fluid_models.limit(case, scope, fit, written(case, scope, model))
            if type(tolerance) not in (int, float) or not fit['max_error'] <= tolerance < math.inf:
                raise ValueError
            if not _written_in(case, scope, fit):
                raise ValueError
            result.append(dict(model=model, material=material, composition=composition, basis=fit['basis'], pressure=pressure,
                               minimum=low, maximum=high, temperature=temperature, tolerance=tolerance))
            if reason and not note:
                start = 'The library value has changed for' if reason in library_corrections.SCALED.values() else 'The library no longer offers all of this'
                note = f'{start} {material}{"" if "changed" in start else " range"}. {reason} The case keeps its values. Review Materials.'
        except (ValueError, TypeError, KeyError, ArithmeticError, OSError):
            note = STALE
    return result, note


def covers(case, scope, key):
    """True when a valid review here supplies `key`, so other audits need not ask for one."""
    return any(key in FIELDS[r['model']] for r in saved(case, scope)[0])


def audit(case, scope='master'):
    reviews, note = saved(case, scope)
    errors, notes = [], [note] if note else []
    active = models(case, scope) if reviews else []
    used = []
    for item in reviews:
        model = item['model']
        if model not in active:
            notes.append(f'The saved {model} values are inactive for the current solver or fluid model.')
            continue
        used.append(item)
        initial = float(case.get('INC_TEMPERATURE_INIT', scope).value or 0)
        if not item['minimum'] <= initial <= item['maximum']:
            errors.append(f"INC_TEMPERATURE_INIT is outside the reviewed {item['material']} range of "
                          f"{item['minimum']:g}–{item['maximum']:g} K. Review Materials.")
            continue
        conflict = _conflicts(case, scope, model, item['pressure'])
        if conflict:
            errors.append(conflict)
        if model == 'INC_IDEAL_GAS_POLY':
            fit = dict(coefficients=[float(v) for v in case.get('CP_POLYCOEFFS', scope).value],
                       interval=[item['minimum'], item['maximum']], intervals=[[item['minimum'], item['maximum']]])
            issue = _recovery_issue(case, scope, fit, initial)
            if issue:
                errors.append('CP_POLYCOEFFS · '+issue)
        if model.startswith('POLYNOMIAL_') or model in STATE and item['material'] == HUMID:
            check_polynomial(case, scope, FIELDS[model][-1], item, errors, notes)
    if len({(r['material'], r['composition']) for r in used}) > 1:
        notes.append('The imported density, viscosity and conductivity use different fluids or compositions. '
                     +', '.join(f"{r['model']} from {r['material']}" for r in used)+'.')
    return list(dict.fromkeys(errors)), list(dict.fromkeys(notes))
