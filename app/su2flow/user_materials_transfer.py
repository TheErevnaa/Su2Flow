"""Saved user materials for SU2 8.6.0 settings, one reviewed property group at a time.

A user entry holds library models. SU2 8.6.0 takes constants, a Sutherland law or five ascending
powers of kelvin (CConfig.cpp 1387-1421), so each value is matched at the case temperature and compared
with the saved model over a stated interval. Nothing is extrapolated. The applicability rules are those
of the shipped-library transfers.
"""
from hashlib import sha256
import json
import math

import numpy as np
from numpy.polynomial import Polynomial

from . import fluid_models, material_units, solid_materials, solution_properties as solution, transport
from .library_names import title
from .material_review import check_polynomial, review_lines, write_review, write_values
from .materials import R, _recovery_issue, check_transfer

PREFIX = b'% SU2Flow user material v1 '
STALE = 'The saved user material review no longer matches the configuration. Review Materials.'
CUBIC = fluid_models.CUBIC
FIELDS = {**solution.FIELDS, **fluid_models.FIELDS,
          'CONSTANT_DENSITY': solution.FIELDS['CONSTANT_DENSITY'], 'INC_IDEAL_GAS_POLY': ('MOLECULAR_WEIGHT', 'CP_POLYCOEFFS'),
          'SOLID': tuple(solid_materials.KEYS.values()), 'ELASTICITY': tuple(solid_materials.MECHANICAL.values()),
          'THERMAL_EXPANSION': tuple(solid_materials.EXPANSION.values())}
UNITS = {**solution.UNITS, **fluid_models.UNITS, 'MATERIAL_DENSITY': 'kg/m³', 'ELASTICITY_MODULUS': 'Pa', 'POISSON_RATIO': '',
         'MATERIAL_THERMAL_EXPANSION_COEFF': '1/K'}
CONSTANT = 'classic:'
SOLIDS = ('SOLID', 'ELASTICITY', 'THERMAL_EXPANSION')
STRUCTURAL = SOLIDS[1:]
STATE = ('CONSTANT_DENSITY', 'BOUSSINESQ', 'INC_IDEAL_GAS', 'INC_IDEAL_GAS_POLY', 'IDEAL_GAS', *CUBIC)
GASES = ('INC_IDEAL_GAS', 'INC_IDEAL_GAS_POLY', 'IDEAL_GAS', *CUBIC, 'SUTHERLAND')
VISCOSITY = solution.VISCOSITY
NEEDS = {**{m: ('rho', 'cp') for m in STATE}, 'IDEAL_GAS': ('rho', 'cv'), **{m: ('rho', 'cv') for m in CUBIC},
         **{m: ('mu',) for m in VISCOSITY}, 'CONSTANT_CONDUCTIVITY': ('kappa',), 'POLYNOMIAL_CONDUCTIVITY': ('kappa',),
         'CONSTANT_PRANDTL': ('pr',), 'SOLID': ('rho', 'cp', 'kappa'), 'ELASTICITY': ('E', 'nu', 'rho'), 'THERMAL_EXPANSION': ('alphav',)}
NAMES = dict(rho='Density', cp='Cp', cv='Cv', mu='Viscosity', kappa='Conductivity', pr='Prandtl number',
             E='Modulus of elasticity', nu='Poisson ratio', alphav='Thermal expansion')
DATA_UNITS = dict(rho='kg/m³', cp='J/(kg K)', cv='J/(kg K)', mu='Pa s', kappa='W/(m K)', pr='', E='Pa', nu='', alphav='1/K')
MECHANICAL = ('E', 'nu', 'alphav')
WHY = dict(E='It must be positive.', nu='The solver needs a value between -1 and 0.5, both excluded.', alphav='It must be a finite number.')
PHASES = ('gas', 'liquid', 'supercritical', 'solid')
_ROW = {'model', 'material', 'sha256', 'phase', 'pressure', 'sources', 'minimum', 'maximum', 'temperature',
        'tolerance', 'unknown_range', 'values'}


def group(model):
    return ('state' if model in STATE else 'viscosity' if model in VISCOSITY else
            {'SOLID': 'solid', 'ELASTICITY': 'elastic', 'THERMAL_EXPANSION': 'expansion'}.get(model, 'conductivity'))


def _name(prop):
    return NAMES[prop].replace('Poisson', 'poisson').lower().replace('poisson', 'Poisson')


def _positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


# ------------------------------------------------------------------ the entry
def catalog():
    from su2flow_ui.base.material.library import default_catalog
    return default_catalog()


def load(material):
    """The user entry and a digest of its files, so a later edit is noticed. `classic:` names a shipped entry of constants."""
    from su2flow_ui.base.material.library.user_library import ID_RE
    if isinstance(material, str) and material.startswith(CONSTANT):
        try:
            entry = catalog().load_entry(material, source='classic')
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f'The library has no material {material}.') from exc
        content = [entry.constants, {k: m.raw for k, m in entry.all_models().items()}]
        return entry, sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()
    if not isinstance(material, str) or not ID_RE.fullmatch(material):
        raise ValueError('Choose a material from your library.')
    current = catalog()
    lib = current.user_library()
    if not lib.exists(material):
        raise ValueError(f'Your library has no material {material}.')
    current.refresh()
    try:
        entry = current.load_entry(material, source='user')
        digest = sha256(lib.json_path(material).read_bytes())
        if lib.npz_path(material).is_file():
            digest.update(lib.npz_path(material).read_bytes())
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f'The saved material {material} cannot be read. It may be damaged.') from exc
    return entry, digest.hexdigest()


class Changed(ValueError):
    """The library file is not the one that was reviewed."""


def _number(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _prandtl(model):
    if model.form != 'const':
        return None
    return _number(model.raw.get('Pr'))


def _at(item):
    """The pressure or pressure range of a source, or None. A supplied file may name a state instead, such as 'saturation'."""
    return None if isinstance(item.p, str) else item.p


def candidates(entry, prop, phase, solid=False):
    """Usable data sources of one property, and why each other source is refused."""
    from su2flow_ui.base.material.library.evaluate import model_curves, model_properties
    found, refused = {}, {}
    for key, model in entry.all_models().items():
        gives = set(model_properties(model))
        if prop == 'cp' and solid and 'cv' in gives:
            gives.add('cp')
        if model.form == 'const':
            gives = {k for k in ('mu', 'kappa') if model.raw.get(k) is not None}
            if _prandtl(model) is not None:
                gives.add('pr')
        if model.form == 'solidDisplacement':
            gives = {k for k in MECHANICAL if model.raw.get(k) is not None}
        if prop not in gives or model.phase not in (phase, None) or model.category in ('saturation', 'surfaceTension'):
            continue
        if not model.usable:
            refused[key] = f'The library marks this model invalid. {model.invalid}'
        elif prop in MECHANICAL:
            if solid_materials.usable(prop, _number(model.raw[prop])):
                found[key] = model
            else:
                refused[key] = f'{title(key)} gives {model.raw[prop]}. {WHY[prop]}'
        elif model.form == 'constAnisoSolid':
            refused[key] = 'The solver takes one conductivity per solid. This model is direction dependent.'
        elif prop == 'pr' or _at(model) is not None or model.form in ('perfectGas', 'perfectFluid', 'rPolynomial', 'adiabaticPerfectFluid',
                                                                  'rhoTabulated', 'hTabulated', 'tabulated'):
            found[key] = model
        else:
            middle = float(np.mean(model.T_range)) if model.T_range else 300.
            curves = model_curves(model, [middle], constants=entry.constants)
            if prop in curves or solid and prop == 'cp' and 'cv' in curves:
                found[key] = model
            else:
                refused[key] = 'The model lacks a value it needs, such as the molecular weight.'
    if solid and prop in ('rho', 'cp', 'kappa') and not found and _positive(entry.constants.get(prop)):
        found['constants'] = None
    if solid and prop in MECHANICAL:
        value = entry.constants.get(prop)
        if value is not None and not found:
            if solid_materials.usable(prop, _number(value)):
                found['constants'] = None
            else:
                refused['constants'] = f'The entry gives {value}. {WHY[prop]}'
        return found, refused
    for info in entry.isobars:
        if info.phase == phase and prop != 'pr':
            try:
                values = entry.isobar(info.p, info.phase).get(prop)
            except ValueError:
                continue
            if values is not None and np.isfinite(values).any():
                found[f'isobar/{info.p:g}'] = info
    return found, refused


def phases(entry):
    known = {m.phase for m in entry.all_models().values() if m.phase}
    known |= {i.phase for i in entry.isobars} | {p for p in entry.phases if p in PHASES}
    return [p for p in PHASES if p in known]


def _phase_issue(model, phase):
    if model in SOLIDS:
        return '' if phase == 'solid' else ('The solid heat equation' if model == 'SOLID' else 'The elasticity solver')+' needs a solid.'
    if phase == 'solid':
        return 'Flow models need a gas or a liquid.'
    if model in GASES and phase == 'liquid':
        return f'{model} describes a gas. This phase is liquid.'
    return ''


def _missing(entry, model, phase):
    """Why the entry cannot supply this SU2 model, or an empty text."""
    issue = _phase_issue(model, phase)
    if issue:
        return issue
    for prop in _needs(entry, model, phase):
        found, refused = candidates(entry, prop, phase, model in SOLIDS)
        if not found:
            return f'The material has no usable {_name(prop)} model. ' + ' '.join(refused.values())
    if model in GASES and model != 'SUTHERLAND' and not _positive(entry.constants.get('molWeight')):
        return 'The material has no molecular weight.'
    if model in CUBIC:
        for key, name in (('Tc', 'critical temperature'), ('pc', 'critical pressure'), *([('omega', 'acentric factor')] if model == 'PR_GAS' else [])):
            value = entry.constants.get(key)
            if _number(value) is None or key != 'omega' and not _positive(value):
                return f'The material has no {name}.'
    return ''


def _needs(entry, model, phase):
    """An ideal gas may state Cp instead of Cv, and a Prandtl number may come from three properties."""
    if model == 'IDEAL_GAS' and not candidates(entry, 'cv', phase)[0]:
        return ('rho', 'cp')
    if model == 'CONSTANT_PRANDTL' and not candidates(entry, 'pr', phase)[0]:
        return ('mu', 'cp', 'kappa')
    return NEEDS[model]


def options(material, model=None):
    """Phases, SU2 models and data sources that the saved material can supply."""
    if model is not None and model not in FIELDS:
        raise ValueError('Choose one of '+', '.join(FIELDS)+'.')
    entry, digest = load(material)
    rows = []
    for phase in phases(entry):
        for name in (model,) if model else FIELDS:
            reason = _missing(entry, name, phase)
            sources = {}
            if not reason:
                for prop in _needs(entry, name, phase):
                    sources[prop] = [_describe(entry, key, item) for key, item in candidates(entry, prop, phase, name in SOLIDS)[0].items()]
            rows.append(dict(phase=phase, model=name, usable=not reason, reason=reason, sources=sources))
    return dict(material=material, name=entry.name, sha256=digest, options=rows)


def _describe(entry, key, item):
    if item is None:
        return dict(key=key, interval=None, pressure=None)
    if key.startswith('isobar/'):
        return dict(key=key, interval=[float(v) for v in item.T_range], pressure=float(item.p))
    pressure = item.p
    if isinstance(pressure, (tuple, list)):
        pressure = [float(v) for v in pressure]
    return dict(key=key, interval=list(_range(item)) if _range(item) else None,
                pressure=pressure if pressure is None or isinstance(pressure, (list, str)) else float(pressure))


def _range(model):
    if model.T_range:
        return model.T_range
    if model.form == 'janaf':
        ends = _number(model.raw.get('Tlow')), _number(model.raw.get('Thigh'))
        return ends if None not in ends else None
    # A one-dimensional table ends at its first and last temperature.
    from su2flow_ui.base.material.library.entry import Table1D, Table2D
    try:
        tables = [v for v in model.parameters().values() if isinstance(v, (Table1D, Table2D))]
    except ValueError:
        return None
    if not tables:
        return None
    ends = [(float(v.x[0]), float(v.x[-1])) if isinstance(v, Table1D) else (v.low[1], v.high[1]) for v in tables]
    return max(a for a, _ in ends), min(b for _, b in ends)


def _choose(entry, model, phase, sources):
    if sources is None:
        sources = {}
    needed = _needs(entry, model, phase)
    if not isinstance(sources, dict) or not set(sources) <= set(needed):
        raise ValueError('sources names one data source for each of '+', '.join(needed)+'.')
    chosen = {}
    for prop in needed:
        found, _ = candidates(entry, prop, phase, model in SOLIDS)
        key = sources.get(prop)
        if key is None:
            if len(found) != 1:
                raise ValueError(f'Choose the source of {NAMES[prop].lower()}: '+', '.join(found)+'.')
            key = next(iter(found))
        if key not in found:
            raise ValueError(f'{NAMES[prop]} has no source {key}. Available: '+', '.join(found)+'.')
        chosen[prop] = (key, found[key])
    fractions = {m.fraction for k, m in chosen.values() if hasattr(m, 'fraction')}
    if len(fractions) > 1:
        raise ValueError('Choose data sources of one composition.')
    return chosen, next(iter(fractions), None)


def _pressure(chosen, pressure):
    """The one pressure at which every chosen source is valid."""
    if pressure is not None and not _positive(pressure):
        raise ValueError('Use a positive pressure in Pa.')
    fixed = {float(_at(m)) for _, m in chosen.values() if m is not None and _at(m) is not None and not isinstance(m.p, (tuple, list))}
    if pressure is None and len(fixed) == 1:
        pressure = fixed.pop()
    elif pressure is None and fixed:
        raise ValueError('The data sources use different pressures. Choose sources at one pressure.')
    for prop, (key, model) in chosen.items():
        if model is None or _at(model) is None:
            continue
        ends = (float(min(model.p)), float(max(model.p))) if isinstance(model.p, (tuple, list)) else (float(model.p),)*2
        if pressure is None:
            raise ValueError(f'{key} depends on pressure. Give a pressure from {ends[0]:g} to {ends[1]:g} Pa.')
        if not ends[0]*(1-1e-9) <= pressure <= ends[1]*(1+1e-9):
            raise ValueError(f'{NAMES[prop]} source {key} is valid at '
                             +(f'{ends[0]:g} Pa' if ends[0] == ends[1] else f'{ends[0]:g}–{ends[1]:g} Pa')+' only.')
    return pressure


def _sample(entry, prop, key, item, t, pressure, solid):
    from su2flow_ui.base.material.library.evaluate import model_curves
    if item is None:
        return np.full_like(t, float(entry.constants[prop]))
    if key.startswith('isobar/'):
        data = entry.isobar(item.p, item.phase)
        x, y = np.asarray(data['T'], float), np.asarray(data[prop], float)
        # A gap in the source stays a gap: a NaN on either side spreads to the interval between.
        return np.interp(t, x, y, left=np.nan, right=np.nan)
    if prop == 'pr':
        return np.full_like(t, _prandtl(item))
    if prop in MECHANICAL:
        return np.full_like(t, _number(item.raw[prop]))
    curves = model_curves(item, t, p=pressure, constants=entry.constants)
    values = curves.get(prop)
    if values is None and solid and prop == 'cp':
        values = curves.get('cv')
    if values is None:
        raise ValueError(f'{key} gives no {NAMES[prop].lower()}'
                         +('. It needs a pressure in Pa.' if pressure is None else ' at this pressure.'))
    return values


def _nodes(entry, item):
    """Listed temperatures of a table, where its error can peak."""
    from su2flow_ui.base.material.library.entry import Table1D
    if item is None:
        return np.empty(0)
    if hasattr(item, 'Tsat'):
        return np.asarray(entry.isobar(item.p, item.phase)['T'], float)
    return np.concatenate([np.empty(0), *(v.x for v in item.parameters().values() if isinstance(v, Table1D))])


def _reference(chosen):
    """Reference states of the saved thermodynamic models. SU2 uses its own."""
    found = {}
    for prop, (key, model) in chosen.items():
        if prop in ('cp', 'cv', 'rho') and model is not None and not key.startswith('isobar/'):
            kept = {k: _number(model.raw.get(k)) for k in ('Tref', 'hf', 'sf', 'T0', 'pRef', 'p0')}
            kept = {k: v for k, v in kept.items() if v is not None}
            if kept:
                found[key] = kept
    return found


# ------------------------------------------------------------------ the conversion
def preview(material, model, minimum, maximum, temperature, phase=None, pressure=None, sources=None, unknown_range=False):
    """Match one state at `temperature` and compare SU2's law with the saved models elsewhere."""
    if model not in FIELDS:
        raise ValueError('Choose one of '+', '.join(FIELDS)+'.')
    if not all(map(_positive, (minimum, maximum, temperature))) or not minimum <= temperature <= maximum or minimum == maximum:
        raise ValueError('Use an increasing interval in K that contains the reference temperature.')
    if type(unknown_range) is not bool:
        raise ValueError('unknown_range is true or false.')
    entry, digest = load(material)
    if phase is None:
        fits = [p for p in phases(entry) if not _missing(entry, model, p)]
        if len(fits) > 1:
            raise ValueError('Choose a phase: '+', '.join(fits)+'.')
        phase = fits[0] if fits else next(iter(phases(entry)), None)
    if phase not in phases(entry):
        raise ValueError('Choose a phase of this material: '+(', '.join(phases(entry)) or 'none is stored')+'.')
    reason = _missing(entry, model, phase)
    if reason:
        raise ValueError(reason)
    chosen, fraction = _choose(entry, model, phase, sources)
    pressure = _pressure(chosen, pressure)
    solid, notes, open_ended = model in SOLIDS, [], []
    for prop, (key, item) in chosen.items():
        ends = None if item is None else item.T_range if key.startswith('isobar/') else _range(item)
        if ends is None:
            open_ended.append(key)
        elif not ends[0]*(1-1e-12) <= minimum < maximum <= ends[1]*(1+1e-12):
            raise ValueError(f'{NAMES[prop]} source {key} covers {ends[0]:g}–{ends[1]:g} K. Stay inside it.')
    open_ended = list(dict.fromkeys(open_ended))
    if open_ended:
        if not unknown_range:
            raise ValueError('The library states no temperature range for '+', '.join(open_ended)
                             +'. Set unknown_range to true if you know these data hold across the interval.')
        notes.append('No temperature range is stored for '+', '.join(open_ended)+'. You accepted this interval.')
    nodes = np.concatenate([_nodes(entry, item) for _, item in chosen.values()])
    t = np.unique(np.r_[np.linspace(minimum, maximum, 257), temperature, nodes[(nodes >= minimum) & (nodes <= maximum)]])
    ref = {}
    for prop, (key, item) in chosen.items():
        ref[prop] = np.asarray(_sample(entry, prop, key, item, t, pressure, solid), float)
        if not np.isfinite(ref[prop]).all() or prop not in MECHANICAL and np.min(ref[prop]) <= 0:
            raise ValueError(f'{NAMES[prop]} source {key} has a gap or a nonpositive value in this interval.')
        if item is not None and getattr(item, 'max_rel_err', None) is not None:
            notes.append(f'{key} was saved with {100*item.max_rel_err:.3g}% error against its own data. This is not part of the errors here.')
        if item is not None and isinstance(item.p, str):
            notes.append(f'{key} was saved for {item.p}, not for one pressure.')
    if fraction is not None:
        notes.append(f'One composition, x = {fraction:g}, for the whole case. The solver does not transport it.')
    if model == 'SOLID' and chosen['cp'][1] is not None and not chosen['cp'][0].startswith('isobar/') and chosen['cp'][1].form.startswith('e'):
        notes.append('The solid heat capacity is stored as Cv and used as Cp.')
    at = int(np.searchsorted(t, temperature))
    fields, source, predicted = _convert(model, entry, ref, t, at, temperature, pressure, notes)
    errors = {}
    for name, values in source.items():
        if model in STRUCTURAL and np.array_equal(values, predicted[name]):
            errors[name] = dict(error=0., worst=float(temperature))     # Poisson ratio and expansion may be zero
            continue
        if not np.isfinite(predicted[name]).all() or np.min(predicted[name]) <= 0:
            raise ValueError(f'{name} is not positive and finite across this interval.')
        relative = abs(predicted[name]/values-1)
        worst = int(relative.argmax())
        errors[name] = dict(error=float(relative[worst]), worst=float(t[worst]))
    notes += [str(c) for c in entry.cautions]
    reference = _reference(chosen)
    if model in STATE:
        notes.append('Enthalpy and entropy references are not transferred. The solver uses its own zero.')
    pick = np.unique(np.linspace(0, len(t)-1, 25, dtype=int))
    return dict(material=material, name=entry.name, sha256=digest, model=model, phase=phase, pressure=pressure,
                sources={p: k for p, (k, _) in chosen.items()}, interval=[minimum, maximum], temperature=temperature,
                unknown_range=bool(open_ended), reference=reference,
                fields=[dict(key=k, value=fields[k], unit=UNITS[k]) for k in FIELDS[model]],
                errors=errors, max_error=max(e['error'] for e in errors.values()),
                curve={k: dict(unit=DATA_UNITS[next(p for p, n in NAMES.items() if n == k)],
                               rows=[[float(t[i]), float(source[k][i]), float(predicted[k][i])] for i in pick]) for k in source},
                notes=notes)


def _convert(model, entry, ref, t, at, temperature, pressure, notes):
    point = {k: float(v[at]) for k, v in ref.items()}
    flat = lambda value: np.full_like(t, value)
    if model == 'SOLID':
        fields = {solid_materials.KEYS[k]: point[k] for k in ('rho', 'cp', 'kappa')}
        notes.append('The solver uses fixed solid values throughout the case.')
        return fields, {NAMES[k]: ref[k] for k in ref}, {NAMES[k]: flat(point[k]) for k in ref}
    if model in STRUCTURAL:
        keys = solid_materials.MECHANICAL if model == 'ELASTICITY' else solid_materials.EXPANSION
        notes.append('The solver uses fixed solid values throughout the case.')
        if model == 'THERMAL_EXPANSION':
            notes.append('This is the linear expansion coefficient. The solver multiplies it by the temperature minus '
                         'MATERIAL_REFERENCE_TEMPERATURE, at which the solid has no thermal stress. The library stores no '
                         'such temperature, so this setting is not changed. Check it.')
        elif point['nu'] == 0:
            notes.append('The saved Poisson ratio is 0. Check that it was entered.')
        return {keys[k]: point[k] for k in keys}, {NAMES[k]: ref[k] for k in keys}, {NAMES[k]: flat(point[k]) for k in keys}
    if model == 'CONSTANT_PRANDTL':
        values = ref['pr'] if 'pr' in ref else ref['mu']*ref['cp']/ref['kappa']
        notes.append('The solver computes conductivity as viscosity times Cp over this number. Its error also includes the case Cp and viscosity.')
        return dict(PRANDTL_LAM=float(values[at])), {NAMES['pr']: values}, {NAMES['pr']: flat(float(values[at]))}
    if model in STATE:
        return _state(model, entry, ref, point, t, at, temperature, pressure, notes)
    (key, values), = ref.items()
    if model == 'SUTHERLAND':
        # T^1.5/mu is linear in T, exactly for a saved Sutherland law (CSutherland.hpp SetViscosity).
        z = t**1.5/values
        offset, slope = Polynomial.fit(t, z, 1, w=1/z).convert().coef
        shift = float(offset/slope) if slope > 0 else -1
        if not (math.isfinite(shift) and shift >= 0):
            raise ValueError('The saved viscosity does not follow a physical Sutherland law.')
        start = temperature**1.5/float(offset+slope*temperature)
        return (dict(MU_REF=start, MU_T_REF=float(temperature), SUTHERLAND_CONSTANT=shift), {NAMES[key]: values},
                {NAMES[key]: start*(t/temperature)**1.5*(temperature+shift)/(t+shift)})
    if model.startswith('POLYNOMIAL_'):
        terms, curve = solution._polynomial(t, values)
        return {FIELDS[model][0]: terms}, {NAMES[key]: values}, {NAMES[key]: curve}
    return {FIELDS[model][0]: point[key]}, {NAMES[key]: values}, {NAMES[key]: flat(point[key])}


def _state(model, entry, ref, point, t, at, temperature, pressure, notes):
    flat = lambda value: np.full_like(t, value)
    source = {NAMES[k]: v for k, v in ref.items()}
    if model == 'CONSTANT_DENSITY':
        return (dict(INC_DENSITY_INIT=point['rho'], SPECIFIC_HEAT_CP=point['cp']), source,
                dict(Density=flat(point['rho']), Cp=flat(point['cp'])))
    if model == 'BOUSSINESQ':
        beta = -float(np.gradient(ref['rho'], t, edge_order=2)[at])/point['rho']
        if beta <= 0:
            raise ValueError('The saved density does not fall with temperature here, so no positive expansion coefficient exists.')
        notes.append('The expansion coefficient is the slope of the saved density at the reference temperature.')
        return (dict(INC_DENSITY_INIT=point['rho'], THERMAL_EXPANSION_COEFF=beta, SPECIFIC_HEAT_CP=point['cp']), source,
                dict(Density=point['rho']*(1-beta*(t-temperature)), Cp=flat(point['cp'])))
    if pressure is None:
        raise ValueError('Give the pressure in Pa at which the gas density is compared.')
    weight = float(entry.constants['molWeight'])
    gas = R/weight
    if model in ('INC_IDEAL_GAS', 'INC_IDEAL_GAS_POLY'):
        fields, predicted = dict(MOLECULAR_WEIGHT=weight), dict(Density=pressure/(gas*t))
        if model == 'INC_IDEAL_GAS':
            fields['SPECIFIC_HEAT_CP'], predicted['Cp'] = point['cp'], flat(point['cp'])
        else:
            fields['CP_POLYCOEFFS'], predicted['Cp'] = solution._polynomial(t, ref['cp'])
        notes.append('Density is compared at the given pressure. INC_DENSITY_INIT and the thermodynamic pressure are not changed.')
        return fields, source, predicted
    critical = {}
    if model in CUBIC:
        critical = dict(CRITICAL_TEMPERATURE=float(entry.constants['Tc']), CRITICAL_PRESSURE=float(entry.constants['pc']))
        if model == 'PR_GAS':
            critical['ACENTRIC_FACTOR'] = float(entry.constants['omega'])
        z = fluid_models._compressibility(model, t, pressure, gas, critical)
        low, high = fluid_models.ACCEPTED[model]
        if not np.isfinite(z).all() or np.any(z < low) or np.any(z > high):
            raise ValueError(f'The solver accepts a {model} compressibility factor of {low:g}–{high:g}. '
                             f'This interval gives {z.min():.5g}–{z.max():.5g}.')
        density = pressure/(z*gas*t)
        extra, gap = fluid_models._departure(model, t, density, gas, critical)
    else:
        density, extra, gap = pressure/(gas*t), np.zeros_like(t), flat(gas)
    # An ideal gas may be saved with Cp only. Cp minus Cv is then exactly the gas constant.
    base = float((ref['cv'] if 'cv' in ref else ref['cp']-gas)[at]-extra[at])
    if not base > 0:
        raise ValueError('The saved heat capacity leaves no positive ideal-gas Cv at the reference temperature.')
    predicted = dict(Density=density)
    predicted['Cv' if 'cv' in ref else 'Cp'] = base+extra if 'cv' in ref else base+extra+gap
    notes.append('GAMMA_VALUE is the ideal-gas ratio at the reference temperature. The solver keeps it constant.')
    return dict(GAMMA_VALUE=1+gas/base, GAS_CONSTANT=gas, **critical), source, predicted


# ------------------------------------------------------------------ the case
def available(session, scope='master'):
    """SU2 models whose settings are active in this scope, by the shipped-library rules."""
    if scope not in session.active:
        return []
    result = []
    states = solution.available(session, scope)
    for model in FIELDS:
        if model == 'SOLID':
            ready = solid_materials.applicable(session, scope)
        elif model in STRUCTURAL:
            ready = solid_materials.structural(session, scope)
        elif model in fluid_models.FIELDS:
            ready = fluid_models.applicable(session, scope, model)
        elif model in transport.MODELS:
            ready = transport.applicable(session, scope, model)
        else:
            ready = model in states
        if ready:
            result.append(model)
    return result


def apply(session, material, model, minimum, maximum, tolerance, phase=None, pressure=None, sources=None,
          temperature=None, unknown_range=False, scope='master', confirm=False, sha256=None, accept=False):
    """`sha256` is the one of the preview that was reviewed. Another library file is then refused."""
    if confirm is not True or type(tolerance) not in (int, float) or not 0 <= tolerance < 1:
        raise ValueError('Confirm this transfer and choose a fractional tolerance below one.')
    if scope not in session.case.scopes():
        raise ValueError('Choose an existing configuration scope.')
    usable = available(session, scope)
    if model not in usable:
        raise ValueError(f'The case does not use {model}. It can take: '+(', '.join(usable) or 'no library values')+'.')
    case = session.case
    if model in STRUCTURAL and solid_materials.several(case, scope):
        raise ValueError(solid_materials.several(case, scope))
    if model in SOLIDS:
        if temperature is None:
            raise ValueError('Give the solid temperature in K at which the values are taken.')
    else:
        state = fluid_models._state(case, scope)
        if state is None or temperature is not None and not math.isclose(temperature, state, rel_tol=1e-9):
            raise ValueError('Fluid values are matched at the initial or freestream temperature of the case. Leave temperature empty.')
        if not minimum <= state <= maximum:
            raise ValueError('The initial or freestream temperature is outside the reviewed interval.')
        temperature = state
    result = fluid_models.limit(case, scope, preview(material, model, minimum, maximum, temperature, phase, pressure, sources, unknown_range),
                                _written_keys(case, scope, model))
    if sha256 not in (None, result['sha256']):
        raise Changed(f'{material} changed in your library after this review. Nothing was written.')
    for field in result['fields']:
        current = case.get(field['key'], scope).value
        if not isinstance(field['value'], list) and isinstance(current, (list, tuple)) and len(current) > 1:
            raise ValueError(f"{field['key']} has {len(current)} entries. This transfer supplies one material.")
    conflict = _conflict(case, scope, model, result['pressure'])
    if conflict:
        raise ValueError(conflict)
    if model == 'INC_IDEAL_GAS_POLY':
        check_transfer(session, scope, solution._heat_capacity(result))
    if accept and result['max_error'] > tolerance:
        tolerance = fluid_models.accepted(result['max_error'])
    if result['max_error'] > tolerance:
        raise ValueError(f"The largest error is {100*result['max_error']:.3g}%, above the selected tolerance.")
    row = {k: result[k] for k in ('model', 'material', 'sha256', 'phase', 'pressure', 'sources', 'temperature', 'unknown_range')}
    row.update(minimum=minimum, maximum=maximum, tolerance=tolerance,
               values={f['key']: material_units.to_case(case, scope, f['key'], f['value']) for f in result['fields']})
    if material_units.us(case, scope):
        row['units'] = 'US'
    kept = [r for r in _rows(case, scope)[0] if group(r['model']) != group(model)
            and all(r['values'].get(k, v) == v for k, v in row['values'].items())]     # MATERIAL_DENSITY has two transfers
    write_values(
        session, scope, [dict(key=f['key'], value=solution._written(row['values'][f['key']]), raw=True, scope=scope)
                         for f in result['fields']], PREFIX,
        lambda draft: write_review(draft, scope, PREFIX, [*kept, row]))
    return result


def _conflict(case, scope, model, pressure):
    if model not in solution.STATE:
        return ''
    if model in GASES and pressure is None:
        return ''
    return solution._conflicts(case, scope, model, pressure)


def _rows(case, scope):
    lines = review_lines(case.document(scope), PREFIX)
    if not lines:
        return [], ''
    try:
        rows = json.loads(lines[0]) if len(lines) == 1 and len(lines[0]) <= 8192 else None
        if (not isinstance(rows, list) or not 1 <= len(rows) <= 6
                or not all(isinstance(r, dict) and set(r) in (_ROW, _ROW | {'units'}) and r.get('units', 'US') == 'US' and r['model'] in FIELDS
                           and isinstance(r['material'], str) and isinstance(r['values'], dict)
                           and set(r['values']) in (set(FIELDS[r['model']]), set(FIELDS[r['model']])-{'SPECIFIC_HEAT_CP'})
                           and all(map(_positive, (r['minimum'], r['maximum'], r['temperature'])))
                           and r['minimum'] <= r['temperature'] <= r['maximum'] for r in rows)
                or len({group(r['model']) for r in rows}) != len(rows)):
            return [], STALE
        return rows, ''
    except (ValueError, TypeError, RecursionError):
        return [], STALE


def saved(case, scope='master'):
    """Reviews whose values are still in effect. The values, not the library file, decide that."""
    rows, note = _rows(case, scope)
    if scope != 'master':
        own = {group(r['model']) for r in rows}
        rows = rows+[r for r in _rows(case, 'master')[0] if group(r['model']) not in own
                     and all(case.get(k, scope).inherited_from == 'master' for k in FIELDS[r['model']])]
    result = []
    for row in rows:
        try:
            for key, wanted in row['values'].items():
                value = case.get(key, scope).value
                value = list(value) if isinstance(value, (list, tuple)) else [value]
                wanted = wanted if isinstance(wanted, list) else [wanted]
                if len(value) != len(wanted) or not all(math.isclose(float(a), float(b), rel_tol=1e-12) for a, b in zip(value, wanted)):
                    raise ValueError
            result.append(row)
        except (ValueError, TypeError, KeyError):
            note = STALE
    return result, note


def library_state(row):
    """current, changed or missing: the saved material behind a review."""
    try:
        return 'current' if load(row['material'])[1] == row['sha256'] else 'changed'
    except ValueError:
        return 'missing'


def covers(case, scope, key):
    return any(key in FIELDS[r['model']] for r in saved(case, scope)[0])


def _written_keys(case, scope, model):
    return solution.written(case, scope, model) if model in solution.STATE else FIELDS[model]


def _active(case, scope, model):
    get = lambda key: case.get(key, scope).value
    if get('SYSTEM_MEASUREMENTS') != 'SI' and str(get('SOLVER')).startswith('INC_'):
        return False
    if model == 'SOLID':
        return get('SOLVER') == 'HEAT_EQUATION'
    if model in STRUCTURAL:
        return get('SOLVER') == 'ELASTICITY'
    if get('SOLVER') in ('HEAT_EQUATION', 'ELASTICITY'):
        return False
    if model in STATE:
        return model in (fluid_models.effective(case, scope), fluid_models.model_for(case, scope)) and (
            model != 'CONSTANT_DENSITY' or get('INC_DENSITY_MODEL') == 'CONSTANT')
    return get('VISCOSITY_MODEL' if model in VISCOSITY else 'CONDUCTIVITY_MODEL') == model


def audit(case, scope='master'):
    """Recheck effective settings when a run is prepared, also after save and reopen."""
    reviews, note = saved(case, scope)
    errors, notes = [], [note] if note else []
    for row in reviews:
        model, name = row['model'], row['material']
        if (row.get('units') == 'US') != material_units.us(case, scope):
            errors.append(f"The {model} values from {name} were imported in {row.get('units', 'SI')} units. Review Materials.")
            continue
        if not _active(case, scope, model):
            notes.append(f'The {model} values from {name} are inactive for the current solver or models.')
            continue
        state = library_state(row)
        if state != 'current':
            notes.append(f'{name} is '+('no longer in your library.' if state == 'missing' else 'edited in your library since this transfer.')
                         +' The case keeps the reviewed values.')
        if model in SOLIDS:
            continue
        initial = float(fluid_models._state(case, scope) or 0)
        if not row['minimum'] <= initial <= row['maximum']:
            errors.append(f"The initial or freestream temperature is outside the reviewed {name} range of "
                          f"{row['minimum']:g}–{row['maximum']:g} K. Review Materials.")
            continue
        conflict = _conflict(case, scope, model, row['pressure'])
        if conflict:
            errors.append(conflict)
        if model == 'INC_IDEAL_GAS_POLY':
            ends = [row['minimum'], row['maximum']]
            issue = _recovery_issue(case, scope, dict(coefficients=row['values']['CP_POLYCOEFFS'], interval=ends, intervals=[ends]), initial)
            if issue:
                errors.append('CP_POLYCOEFFS · '+issue)
        if model.startswith('POLYNOMIAL_') or model == 'INC_IDEAL_GAS_POLY':
            check_polynomial(case, scope, FIELDS[model][-1], row, errors, notes)
    return list(dict.fromkeys(errors)), list(dict.fromkeys(notes))
