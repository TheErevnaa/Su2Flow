"""What one library entry can write into the current case, property by property, and why it cannot.

The Material window and materials.offer.* use this module. It adds no conversion of its own: every value comes from the
reviewed transfers, taken at the temperature of the case, with the error over the chosen interval.
"""
from itertools import islice, product
import math


from . import fluid_models, material_units, materials, solid_materials, solution_properties as solution, transport
from . import user_materials_transfer as transfer

LIMIT = .05                                 # error that needs no extra confirmation
TITLES = {'CONSTANT_DENSITY': 'Density and heat capacity', 'BOUSSINESQ': 'Density, expansion and heat capacity',
          'INC_IDEAL_GAS': 'Molecular weight and heat capacity', 'INC_IDEAL_GAS_POLY': 'Molecular weight and heat capacity polynomial',
          'IDEAL_GAS': 'Ideal gas constants', 'VW_GAS': 'Van der Waals gas constants', 'PR_GAS': 'Peng-Robinson gas constants',
          'CONSTANT_VISCOSITY': 'Viscosity', 'SUTHERLAND': 'Sutherland viscosity', 'POLYNOMIAL_VISCOSITY': 'Viscosity polynomial',
          'CONSTANT_CONDUCTIVITY': 'Conductivity', 'POLYNOMIAL_CONDUCTIVITY': 'Conductivity polynomial',
          'CONSTANT_PRANDTL': 'Prandtl number', 'SOLID': 'Density, heat capacity and conductivity',
          'ELASTICITY': 'Elastic modulus, Poisson ratio and density'}
LABELS = {'INC_DENSITY_INIT': 'Density', 'SPECIFIC_HEAT_CP': 'Heat capacity Cp', 'THERMAL_EXPANSION_COEFF': 'Thermal expansion',
          'MOLECULAR_WEIGHT': 'Molecular weight', 'CP_POLYCOEFFS': 'Cp', 'MU_CONSTANT': 'Viscosity', 'MU_REF': 'Reference viscosity',
          'MU_T_REF': 'Reference temperature', 'SUTHERLAND_CONSTANT': 'Sutherland constant', 'MU_POLYCOEFFS': 'Viscosity',
          'THERMAL_CONDUCTIVITY_CONSTANT': 'Conductivity', 'KT_POLYCOEFFS': 'Conductivity', 'PRANDTL_LAM': 'Prandtl number',
          'GAMMA_VALUE': 'Heat capacity ratio', 'GAS_CONSTANT': 'Gas constant', 'CRITICAL_TEMPERATURE': 'Critical temperature',
          'CRITICAL_PRESSURE': 'Critical pressure', 'ACENTRIC_FACTOR': 'Acentric factor', 'MATERIAL_DENSITY': 'Density',
          'ELASTICITY_MODULUS': 'Modulus of elasticity', 'POISSON_RATIO': 'Poisson ratio'}
FITTED = ('SUTHERLAND', 'POLYNOMIAL_VISCOSITY', 'POLYNOMIAL_CONDUCTIVITY', 'INC_IDEAL_GAS_POLY')
ERROR = (ValueError, ArithmeticError, KeyError, OSError)
# A constant and the fit that can follow the temperature instead. SU2 has these polynomials only for incompressible flow.
BETTER = {'CONSTANT_VISCOSITY': 'POLYNOMIAL_VISCOSITY', 'CONSTANT_CONDUCTIVITY': 'POLYNOMIAL_CONDUCTIVITY'}
SELECTOR = {'viscosity': 'VISCOSITY_MODEL', 'conductivity': 'CONDUCTIVITY_MODEL'}
WIDER = (5., 10., 15., 25., 40., 60.)       # K on both sides when the range has too few library temperatures for a fit
UNITS = {'Density': 'kg/m\u00b3', 'Cp': 'J/(kg K)', 'Viscosity': 'Pa s', 'Conductivity': 'W/(m K)'}


# ------------------------------------------------------------------ what the case can take
def _state_target(case, scope, solver, fluid):
    get = lambda key: case.get(key, scope).value
    if solver.startswith('INC_'):
        found = [m for m in solution.models(case, scope) if m in solution.STATE] or [fluid_models.model_for(case, scope)]
        if found[0]:
            return found[0], ''
        if solver == 'INC_EULER':
            return None, 'The solver needs constant density for incompressible Euler flow. Choose Constant as the density model.'
        if fluid == 'FLUID_MIXTURE':
            return None, 'This case mixes species, and one entry is one fluid. Use Mixture species under More imports.'
        return None, f'The library has no values for the fluid model {fluid}. Choose a constant density or an incompressible ideal gas.'
    if fluid == 'STANDARD_AIR':
        return None, 'Standard air has fixed values in the solver. Choose Ideal gas as the fluid model to use values of the library.'
    model = fluid_models.model_for(case, scope)
    if model is None and get('SYSTEM_MEASUREMENTS') == 'US':
        return None, 'The solver takes US units only with standard air. Choose SI units on the General page.'
    return model, '' if model else f'The library has no values for the fluid model {fluid}.'


def _property_target(session, scope, solver, fluid, key, what):
    case = session.case
    model = str(case.get(key, scope).value)
    inc = solver.startswith('INC_')
    if solver in ('EULER', 'INC_EULER'):
        return model, f'Euler flow has no {what}.'
    ready = fluid_models.applicable(session, scope, model) if model == 'CONSTANT_PRANDTL' else transport.applicable(session, scope, model)
    if ready:
        return model, ''
    if fluid == 'FLUID_MIXTURE':
        return model, 'This case mixes species, and one entry is one fluid. Use Mixture species under More imports.'
    if model == 'SUTHERLAND' and inc:
        return model, 'The solver refuses Sutherland viscosity with constant density. Choose Constant viscosity as the viscosity model.'
    if model.startswith('POLYNOMIAL_') and not inc:
        return model, f'The solver takes {what} polynomials only for incompressible flow. Choose another {what} model.'
    if key == 'CONDUCTIVITY_MODEL' and key not in session.active[scope] or inc and what == 'conductivity' and not _energy(case, scope):
        return model, 'The energy equation is off, so the solver uses no conductivity. Switch it on under Models.'
    return model, f'The library has no values for the {what} model {model}.'


def _energy(case, scope):
    from .operating import energy
    return bool(energy(case, scope)[0])


def targets(session, scope='master'):
    """The property groups of this case: group, title, SU2 model, and a reason when the library cannot fill it."""
    if scope not in session.active:
        raise ValueError('Choose an existing configuration scope: '+', '.join(session.case.scopes())+'.')
    case = session.case
    solver = str(case.get('SOLVER', scope).value)
    row = lambda group, model, reason, title=None: dict(group=group, title=title or TITLES[model], model=model, reason=reason or '')
    if solver == 'HEAT_EQUATION':
        return [row('solid', 'SOLID', '' if solid_materials.applicable(session, scope) else 'The solid settings are not active.')]
    if solver == 'ELASTICITY':
        ready = solid_materials.structural(session, scope)
        return [row('elastic', 'ELASTICITY', solid_materials.several(case, scope) if ready else 'The elastic settings are not active.')]
    if solver not in (*fluid_models.FLOW, *fluid_models.INCOMPRESSIBLE):
        why = ('Choose a solver on the General page first.' if solver in ('None', 'NONE') else
               'Each zone has its own material. Choose a zone.' if solver == 'MULTIPHYSICS' else
               f'The library has no values for the solver {solver}. Its gas data come from its own settings.')
        return [dict(group='state', title='Material', model=None, reason=why)]
    if solver in fluid_models.INCOMPRESSIBLE and case.get('SYSTEM_MEASUREMENTS', scope).value == 'US':
        return [dict(group='state', title='Material', model=None,
                     reason='The solver takes only SI units for incompressible flow. Choose SI units on the General page.')]
    fluid = str(fluid_models.effective(case, scope))
    model, reason = _state_target(case, scope, solver, fluid)
    title = TITLES.get(model, 'Density and heat capacity')
    if model == 'CONSTANT_DENSITY' and 'SPECIFIC_HEAT_CP' not in solution.written(case, scope, model):
        title = 'Density'
    found = [dict(group='state', title=title, model=model, reason=reason)]
    for group, key, what in (('viscosity', 'VISCOSITY_MODEL', 'viscosity'), ('conductivity', 'CONDUCTIVITY_MODEL', 'conductivity')):
        model, reason = _property_target(session, scope, solver, fluid, key, what)
        found.append(dict(group=group, title=TITLES.get(model, what.capitalize()), model=model, reason=reason))
    return found


# ------------------------------------------------------------------ what the entry holds
def item_of(entry):
    """The catalogue row of `source:id`, such as shipped:Water, classic:air or user:my_oil."""
    source, _, ident = str(entry).partition(':')
    if source == 'classic':                # these ids carry their own prefix
        ident = str(entry)
    item = transfer.catalog().get(ident, source) if source in ('shipped', 'classic', 'user') else None
    if item is None or item.source != source:
        raise ValueError('Choose a library entry, written as shipped:Water, classic:air or user:NAME.')
    return item


def method(item):
    """The reviewed transfer that reads this kind of entry."""
    if item.source != 'shipped':
        return 'saved'
    if item.category.startswith('solid') or item.category == 'fluid/generic':
        return 'solid'
    if item.category == 'species/gas':
        return 'species'
    if item.category in ('fluid/incompressible', 'fluid/solution', 'fluid/humid-air'):
        return 'solution'
    return 'isobar'


def reference(item):
    """The name by which this module knows a catalogue row."""
    return item.id if item.source == 'classic' else item.source+':'+item.id


def choices(entry):
    """The states of an entry: phase, pressure in Pa, composition and the temperature range of its data in K."""
    item = item_of(entry)
    kind, none = method(item), dict(phase=None, pressure=None, composition=None, basis=None, interval=None)
    if kind == 'isobar':
        return [dict(none, phase=phase, pressure=pressure, interval=[float(v) for v in row['interval']])
                for (material, phase, pressure), (_, _, row, _) in transport.sources().items() if material == item.id]
    if kind == 'solution':
        if solution.refusal(item.id):
            return []
        path, record = solution._source(item.id)
        data, basis = solution._arrays(path), solution.basis(record)
        ends = [float(data['T'][0]), float(data['T'][-1])]
        rows = [None] if basis is None else [.5] if item.id == solution.HUMID else [float(x) for x in data['x']]
        return [dict(none, phase='gas' if item.id == solution.HUMID or 'gas' in item.phases else 'liquid', pressure=p, composition=x, basis=basis, interval=ends)
                for x in rows for p in solution._pressures(record, data)]
    if kind == 'species':
        bounds = materials.properties(item.id)['intervals'] if item.id in materials.gases() else []
        return [dict(none, phase='gas', interval=[float(bounds[0][0]), float(bounds[-1][1])])] if bounds else []
    if kind == 'solid':
        row = solid_materials.records().get(item.id) or solid_materials.incomplete().get(item.id)
        return [dict(none, phase='solid', interval=list(row[1]) if row and row[1] else None)]
    current, _ = transfer.load(item.id)
    return [dict(none, phase=phase, pressure=101325 if phase == 'gas' else None) for phase in transfer.phases(current)]


def needs_density(entry):
    item = item_of(entry)
    row = solid_materials.incomplete().get(item.id) if method(item) == 'solid' else None
    return bool(row and not solid_materials.positive(row[0]['constants'].get('rho')))


def _near(value, wanted):
    return abs(math.log(value/wanted)) if value and wanted else 0.


def start(session, entry, scope='master', phase=None, pressure=None, composition=None):
    """The state and interval with which the window opens this entry. Given values are kept when the entry has them."""
    item, wanted = item_of(entry), targets(session, scope)
    models = [t['model'] for t in wanted if not t['reason']]
    case, state = session.case, material_units.state(session.case, scope)
    state = state or 300.
    key = 'FREESTREAM_PRESSURE' if 'FREESTREAM_PRESSURE' in session.active[scope] else 'THERMODYNAMIC_PRESSURE'
    outside = case.get(key, scope).value
    if (material_units.us(case, scope) and not case.is_set(key, scope)
            and str(case.get('INIT_OPTION', scope).value) == 'REYNOLDS'):
        # The pressure then follows from the Reynolds number, and 101325 stays unused. With TD_CONDITIONS the solver
        # does take its default as 101325 psf (CConfig.cpp 1460), so there it is the pressure of the case.
        outside = None
    outside = float(material_units.to_si(case, scope, 'FREESTREAM_PRESSURE', outside)) if outside else 101325.
    if not outside > 0:
        outside = 101325.
    found = choices(entry)
    gas = any(m in transfer.GASES for m in models)

    def rank(row):
        ends = row['interval']
        distance = 0 if ends is None else max(ends[0]-state, state-ends[1], 0)
        return (phase is not None and row['phase'] != phase, pressure is not None and row['pressure'] != pressure,
                composition is not None and row['composition'] != composition and item.id != solution.HUMID,
                gas and row['phase'] == 'liquid', distance > 0, distance if distance else 0,
                _near(row['pressure'], outside), row['composition'] or 0)
    if not found:
        return dict(phase=None, pressure=None, composition=None, basis=None, minimum=None, maximum=None, temperature=state)
    row = min(found, key=rank)
    if item.id == solution.HUMID and composition is not None:
        row = dict(row, composition=composition)
    if method(item) == 'solid':
        ends = row['interval']
        at = min(max(state, ends[0]), ends[1]) if ends else state
        return dict({k: row[k] for k in ('phase', 'pressure', 'composition', 'basis')}, minimum=None, maximum=None, temperature=at)
    ends = _span(item, row, models, state) or row['interval']
    below, above = (50., 100.) if any(m in FITTED for m in models) else (2., 2.)     # a liquid stays below 5 % error
    low, high = state-below, state+above
    if item.id == solution.HUMID:
        low = max(low, state-5.)            # colder air reaches its dew point
    if ends:
        width = high-low
        low, high = max(low, ends[0]), min(high, ends[1])
        if not low < high:                  # the data lie elsewhere: show an interval inside them
            low, high = (ends[0], min(ends[1], ends[0]+width)) if state < ends[0] else (max(ends[0], ends[1]-width), ends[1])
    # The boxes round to four places, so stay inside the data.
    low, high = math.ceil(max(low, 1e-3)*1e4)/1e4, math.floor(high*1e4)/1e4
    if low > state > low-2e-4:
        low = state
    if high < state < high+2e-4:
        high = state
    return dict({k: row[k] for k in ('phase', 'pressure', 'composition', 'basis')}, minimum=low, maximum=high, temperature=state)


def _span(item, row, models, state):
    """The continuous range around the case temperature in which every wanted property has data."""
    try:
        if method(item) == 'isobar':
            data = fluid_models._data(item.id, row['phase'], row['pressure'])[0]
            needed = {p for m in models for p in _needs(m)}
        elif method(item) == 'solution':
            data = solution._table(item.id, row['composition'], row['pressure'], state)[0]
            needed = {p for m in models for p in solution.NEEDS.get(m, ('rho', 'cp'))}
        else:
            return None
    except ERROR:
        return None
    x, best = data['T'], None
    # A property without any data must not hide the others.
    kept = [p for p in sorted(needed) if p in data and any(x[a] <= state <= x[b-1] for a, b in solution._spans(data, (p,)))]
    for a, b in solution._spans(data, kept) if kept else ():
        if x[a] <= state <= x[b-1]:
            best = [float(x[a]), float(x[b-1])]
    return best


def _needs(model):
    if model in transport.MODELS:
        return ('kappa',) if model.endswith('_CONDUCTIVITY') else ('mu',)
    return fluid_models.used(model) if model in fluid_models.FIELDS else ()


# ------------------------------------------------------------------ one property group
def _result(fields, errors, notes, source, curve):
    return dict(fields=[dict(key=k, value=v, unit=u) for k, v, u in fields],
                error=max((e['error'] for e in errors.values()), default=0.), errors=errors, notes=[n for n in notes if n],
                source=source, curve=curve)


def _plain(result):
    return _result([(f['key'], f['value'], f['unit']) for f in result['fields']], result['errors'], result['notes'],
                   result.get('source', ''), result['curve'])


def _isobar(case, scope, item, model, s):
    where = item.id, s['phase'], s['pressure']
    if model in transport.MODELS:
        at = s['temperature'] if model.startswith('CONSTANT_') else None
        fit = transport.preview(*where, model, s['minimum'], s['maximum'], temperature=at)
        name = 'Conductivity' if model.endswith('_CONDUCTIVITY') else 'Viscosity'
        fields = []
        for key, text in fit['fields'].items():
            value = [float(v) for v in text.strip('() ').split(',')] if text.startswith('(') else float(text)
            fields.append((key, value, solution.UNITS[key]))
        return _result(fields, {name: dict(error=fit['max_sample_relative_error'], worst=fit['worst_temperature'])},
                       [fit['limitation']], fit['source'], {name: fit['curve']})
    if model not in fluid_models.FIELDS:
        raise ValueError('This entry is a pressure line. A heat capacity polynomial comes from the gas species, or choose '
                         'Incompressible ideal gas with a constant heat capacity.')
    fit = fluid_models.preview(*where, model, s['minimum'], s['maximum'], s['temperature'])
    return _plain(fluid_models.limit(case, scope, fit, fluid_models.written(case, scope, model)))


def _solution(case, scope, item, model, s):
    if solution.refusal(item.id):
        raise ValueError(solution.refusal(item.id))
    if model not in solution.FIELDS:
        raise ValueError(solution.targets(item.id)[1]['Compressible gas models'])
    reason = solution.targets(item.id)[1].get(model)
    if reason:
        raise ValueError(reason)
    fit = solution.preview(item.id, s['composition'], s['pressure'], model, s['minimum'], s['maximum'], s['temperature'])
    return _plain(fluid_models.limit(case, scope, fit, solution.written(case, scope, model)))


def _species(session, scope, item, model, s):
    if model != 'INC_IDEAL_GAS_POLY':
        raise ValueError('This entry holds only a heat capacity curve and a molecular weight. The solver takes them with the fluid model '
                         'Incompressible ideal gas with polynomial Cp.' if model not in transport.MODELS and model != 'CONSTANT_PRANDTL' else
                         'This entry has no viscosity or conductivity. Take them from a fluid.')
    fit = materials.convert(item.id, s['minimum'], s['maximum'])
    materials.check_transfer(session, scope, fit)
    curve = fit['curve']
    return _result([('MOLECULAR_WEIGHT', float(fit['weight']), 'g/mol'),
                    ('CP_POLYCOEFFS', [float(v) for v in fit['coefficients']], solution.UNITS['CP_POLYCOEFFS'])],
                   {'Cp': dict(error=fit['max_sample_relative_error'], worst=fit['worst_temperature'])}, [fit['limitation']],
                   str(fit.get('source') or 'NASA Glenn'),
                   {'Cp': [list(map(float, r)) for r in zip(curve['temperature'], curve['source'], curve['fit'])]})


def _solid(item, model, s):
    if model not in ('SOLID', 'ELASTICITY'):
        raise ValueError('This entry has solid data without viscosity. Flow needs a gas or a liquid.')
    if model == 'ELASTICITY':
        if item.id not in solid_materials.structural_records():
            raise ValueError('The library has no modulus of elasticity and Poisson ratio with a density for this entry.')
        fit = solid_materials.preview(item.id, None, 'structural')
    else:
        reason = solid_materials.missing(item.id) if item.category != 'fluid/generic' or item.id not in solid_materials.records() else ''
        if reason:
            raise ValueError(reason)
        bounds = (solid_materials.records().get(item.id) or solid_materials.incomplete()[item.id])[1]
        fit = solid_materials.preview(item.id, s['temperature'] if bounds else None, 'thermal',
                                      s.get('density') if needs_density('shipped:'+item.id) else None)
    return _result([(k, v, fit['units'][k]) for k, v in fit['fields'].items()], {}, [*fit['cautions'], fit['limitation']], fit['source'], {})


# The stored form that fits each SU2 model best, tried first.
PREFER = {'CONSTANT_DENSITY': ('rhoConst', 'hConst'), 'BOUSSINESQ': ('Boussinesq', 'rhoTabulated', 'hConst'),
          'INC_IDEAL_GAS': ('perfectGas', 'hConst'), 'INC_IDEAL_GAS_POLY': ('perfectGas', 'hPolynomial', 'janaf'),
          'IDEAL_GAS': ('perfectGas', 'hConst'), 'VW_GAS': ('perfectGas', 'hConst'), 'PR_GAS': ('PengRobinsonGas', 'hConst'),
          'SUTHERLAND': ('sutherland',), 'POLYNOMIAL_VISCOSITY': ('polynomial',), 'POLYNOMIAL_CONDUCTIVITY': ('polynomial',)}


def _saved_fit(item, model, s):
    entry, _ = transfer.load(item.id)
    if model not in transfer.FIELDS:
        raise ValueError(f'The library has no transfer for {model}.')
    if transfer._missing(entry, model, s['phase']):
        raise ValueError(transfer._missing(entry, model, s['phase']))
    order = PREFER.get(model, ('const',))
    sources = []
    for prop in transfer._needs(entry, model, s['phase']):
        keys = list(transfer.candidates(entry, prop, s['phase'], model in transfer.SOLIDS)[0])
        form = lambda key: key.rsplit('.', 1)[-1]
        keys.sort(key=lambda key: (order.index(form(key)) if form(key) in order else len(order), 'onst' not in key))
        sources.append([(prop, key) for key in keys])
    failure = None
    for unknown in (False, True):
        for combination in islice(product(*sources), 24):
            try:
                return transfer.preview(item.id, model, s['minimum'], s['maximum'], s['temperature'], s['phase'],
                                        s['pressure'], dict(combination), unknown)
            except ERROR as exc:
                failure = failure or exc
                if unknown:
                    failure = exc
    raise ValueError(str(failure))


def _state_issue(session, scope, model, s, bounds):
    """Why the temperature of the case rules this entry out, or an empty text."""
    t, low, high = s['temperature'], s['minimum'], s['maximum']
    if low is None or high is None or not low < high:
        return 'Set a minimum temperature below the maximum temperature.'
    if not low <= t <= high:
        if bounds and not bounds[0] <= t <= bounds[1]:
            return (f'The library has data from {bounds[0]:.5g} to {bounds[1]:.5g} K here, and the case starts at {t:g} K. '
                    'Choose another phase or pressure, or change the initial temperature.')
        return f'The case starts at {t:g} K. Set an interval that contains it.'
    return ''


def _transport(case, scope, item, kind, model, s):
    """Viscosity or conductivity of an entry: the result, whether its range is unknown, and its stored forms."""
    if kind == 'isobar':
        return _isobar(case, scope, item, model, s), False, None
    if kind == 'solution':
        return _solution(case, scope, item, model, s), False, None
    fit = _saved_fit(item, model, s)
    return _plain(dict(fit, curve={k: v['rows'] for k, v in fit['curve'].items()}, source='')), fit['unknown_range'], fit['sources']


def _better(session, scope, item, kind, row, s, bounds):
    """The polynomial that follows the library where a constant cannot: its error and range. None if there is none or it gains nothing."""
    model = BETTER.get(row['model'])
    case = session.case
    if (model is None or kind not in ('isobar', 'solution', 'saved') or not str(case.get('SOLVER', scope).value).startswith('INC_')
            or not _energy(case, scope)):                       # without the energy equation the temperature does not change
        return None
    low, high = s['minimum'], s['maximum']
    ends = bounds or (low, high)
    tried = [(low, high)]
    if kind != 'saved':
        tried += [(max(ends[0], min(low, s['temperature']-w)), min(ends[1], max(high, s['temperature']+w))) for w in WIDER]
    for a, b in dict.fromkeys((math.ceil(a*1e4)/1e4, math.floor(b*1e4)/1e4) for a, b in tried):
        try:
            found, unknown, _ = _transport(case, scope, item, kind, model, dict(s, minimum=a, maximum=b))
        except ERROR:
            continue
        gain = (a, b) != (low, high) or row['error'] is None or found['error'] < row['error']
        return dict(model=model, error=found['error'], minimum=a, maximum=b) if gain and not unknown else None
    return None


def _swapped(session, scope, wanted, models):
    """The groups with the models that the user chose instead of those of the case."""
    for model in models or ():
        group = next((g for g, key in SELECTOR.items() if model in BETTER.values() and model.endswith(key.split('_')[0])), None)
        row = next((r for r in wanted if r['group'] == group), None)
        if row is None:
            raise ValueError('Only viscosity and conductivity can take another model here: '+', '.join(BETTER.values())+'.')
        if row['model'] == model:
            continue
        if BETTER.get(row['model']) != model or row['reason'] or not str(session.case.get('SOLVER', scope).value).startswith('INC_'):
            raise ValueError(f"{row['title']}: this case cannot change from {row['model']} to {model} here.")
        row.update(model=model, title=TITLES[model], before=row['model'])
    return wanted


def spread(row, s):
    """For every curve of a group: what SU2 gets, where it holds, how far the library changes there and how far SU2 is off."""
    terms = next((f['value'] for f in row['fields'] if isinstance(f['value'], list)), None)
    found = []
    for name, rows in row['curve'].items():
        rows = [r for r in rows if all(map(math.isfinite, r)) and r[1]]
        if not rows:
            continue
        t, library, su2 = zip(*rows)
        fitted = [sum(c*x**i for i, c in enumerate(terms)) for x in t] if terms else []
        poly = bool(fitted) and all(math.isclose(a, b, rel_tol=1e-6) for a, b in zip(fitted, su2))
        flat = max(su2)-min(su2) <= 1e-9*abs(max(su2))
        off = [b/a-1 for a, b in zip(library, su2)]
        found.append(dict(name=name, kind='constant' if flat else 'polynomial' if poly else 'formula', minimum=t[0], maximum=t[-1],
                          pressure=s['pressure'], temperature=s['temperature'], value=su2[0] if flat else None,
                          coefficients=list(terms) if poly and not flat else None, library=[min(library), max(library)],
                          off=[min(off), max(off)], unit=UNITS.get(name, '')))
    for fit in found:
        fit['text'], fit['short'] = describe(fit), describe(fit, True)
    return found


def _percent(value):
    size = abs(100*value)
    return '0' if not size else 'less than 0.001' if size < 1e-3 else f'{size:.0f}' if size >= 10 else f'{size:.2g}'


def describe(fit, short=False):
    """One spread in words: below the plot and in the commands, and in short in the table."""
    where = f"{fit['minimum']:.5g} to {fit['maximum']:.5g} K"
    if fit['pressure']:
        where += f" at {fit['pressure']/1000:g} kPa"
    low, high = fit['off']
    worst = max(-low, high)
    if fit['kind'] == 'constant':
        ends = ' to '.join(f'{v:.4g}' for v in fit['library'])
        parts = [f'{_percent(v)} % too {side}' for v, side in ((low, 'low'), (high, 'high')) if v and (v < 0) == (side == 'low')
                 and abs(v) >= 1e-5]
        if short:
            return f"{fit['name']}: one value for {where}, "+(' and '.join(parts) if parts else 'the same as the library')+'.'
        return (f"{fit['name']}: one value for {where}. The library has {ends} {fit['unit']} there"
                + (', so the solver is up to '+' and '.join(parts) if parts else ', the same value')+'.')
    if short:
        what = f"polynomial, {len(fit['coefficients'])} coefficients" if fit['kind'] == 'polynomial' else 'formula of the solver'
        return f"{fit['name']}: {what}, valid for {where}, {_percent(worst)} % off at most."
    if fit['kind'] == 'polynomial':
        return (f"{fit['name']}: polynomial with {len(fit['coefficients'])} coefficients, valid for {where}, off by "
                f'{_percent(worst)} % at most. The solver also uses it outside this range, where it can be far off.')
    return f"{fit['name']}: formula of the solver for {where}, off by {_percent(worst)} % at most."


def _checked(session, entry, scope, given):
    base = start(session, entry, scope, given.get('phase'), given.get('pressure'), given.get('composition'))
    solid = method(item_of(entry)) == 'solid'
    s = dict(base, **{k: v for k, v in given.items() if v is not None and k in (
        'phase', 'pressure', 'composition', 'minimum', 'maximum', 'density')})
    if solid and given.get('temperature') is not None:
        s['temperature'] = given['temperature']
    return s


def preview(session, entry, scope='master', **given):
    """Every property group of the case with the values of this entry, their error, the values they replace, or a reason."""
    models = given.pop('models', None) or ()
    unknown = set(given)-{'phase', 'pressure', 'composition', 'minimum', 'maximum', 'temperature', 'density'}
    if unknown:
        raise ValueError('Unknown setting '+', '.join(sorted(unknown))+'.')
    item = item_of(entry)
    kind, case, s = method(item), session.case, _checked(session, entry, scope, given)
    bounds = next((r['interval'] for r in choices(entry) if r['phase'] == s['phase'] and r['pressure'] == s['pressure']), None)
    rows = []
    wanted = _swapped(session, scope, targets(session, scope), models)
    if any('before' in t for t in wanted) and given.get('minimum') is None and given.get('maximum') is None and s['minimum'] is not None:
        # A fit needs more library temperatures than the narrow range of a constant holds.
        wider = [_better(session, scope, item, kind, dict(model=t['before'], error=None), s, bounds) for t in wanted if 'before' in t]
        for found in filter(None, wider):
            s.update(minimum=min(s['minimum'], found['minimum']), maximum=max(s['maximum'], found['maximum']))
    for target in wanted:
        row = dict(target, ok=False, fields=[], error=None, errors={}, notes=[], source='', curve={}, unknown_range=False,
                   spread=[], better=None)
        rows.append(row)
        if row['reason']:
            continue
        model = target['model']
        try:
            several = [k for k in _keys(model) if isinstance(case.get(k, scope).value, (list, tuple)) and len(case.get(k, scope).value) > 1
                       and not k.endswith('_POLYCOEFFS')]
            if several:
                raise ValueError(f'{LABELS[several[0]]} has several values in this case, and one entry supplies one material.')
            if kind != 'solid' and model not in ('SOLID', 'ELASTICITY') and not (kind == 'solution' and solution.refusal(item.id)):
                issue = '' if kind == 'species' and model != 'INC_IDEAL_GAS_POLY' else _state_issue(session, scope, model, s, bounds)
                if issue:
                    raise ValueError(issue+(' Heat capacity polynomial under More imports takes any range of the data.' if kind == 'species' else ''))
            if kind != 'solid' and kind != 'saved' and model in ('SOLID', 'ELASTICITY'):
                raise ValueError('This entry is a fluid. A solid needs density, heat capacity and conductivity of a solid.'
                                 if model == 'SOLID' else 'This entry is a fluid. The elasticity solver needs a solid.')
            if kind == 'isobar':
                found = _isobar(case, scope, item, model, s)
            elif kind == 'solution':
                found = _solution(case, scope, item, model, s)
            elif kind == 'species':
                found = _species(session, scope, item, model, s)
            elif kind == 'solid':
                found = _solid(item, model, s)
            else:
                fit = _saved_fit(item, model, s)
                row['unknown_range'], row['sources'] = fit['unknown_range'], fit['sources']
                fit = dict(fit, curve={k: v['rows'] for k, v in fit['curve'].items()})
                if model in solution.STATE:
                    fit = fluid_models.limit(case, scope, fit, solution.written(case, scope, model))
                found = _plain(dict(fit, source='My Library' if item.source == 'user' else 'List of common materials'))
            conflict = solution._conflicts(case, scope, model, s['pressure'] or 101325) if model in ('CONSTANT_DENSITY', 'BOUSSINESQ') else ''
            if conflict:
                raise ValueError(conflict)
            if model in solution.STATE and kind == 'solution' and solution._conflicts(case, scope, model, s['pressure']):
                raise ValueError(solution._conflicts(case, scope, model, s['pressure']))
            row.update(found, ok=True)
            row['spread'] = spread(row, s)
            row['better'] = _better(session, scope, item, kind, row, s, bounds)
            for field in row['fields']:
                key = field['key']
                current = case.get(key, scope)
                field.update(label=LABELS[key], unit=material_units.unit(case, scope, key, field['unit']),
                             value=field['value'] if isinstance(field['value'], list) else material_units.to_case(case, scope, key, field['value']),
                             current=now(case, key, scope), is_set=current.is_set)
        except ERROR as exc:
            row['reason'] = str(exc) if not isinstance(exc, KeyError) else 'The library entry lacks a value that the solver needs.'
    return dict(entry=entry, name=item.name, scope=scope, state=s, needs_density=kind == 'solid' and needs_density(entry), rows=rows)


def _keys(model):
    if model == 'SOLID':
        return tuple(solid_materials.KEYS.values())
    if model == 'ELASTICITY':
        return tuple(solid_materials.MECHANICAL.values())
    return transfer.FIELDS.get(model, ())


def _shown(value):
    if isinstance(value, (list, tuple)):
        value = [float(v) for v in value if isinstance(v, (int, float))]
        return value[0] if len(value) == 1 else value
    return float(value) if isinstance(value, (int, float)) else None


def now(case, key, scope='master'):
    """The number that SU2 uses for a key now, in the units of the case, also when the file does not hold it. None if there is none."""
    value = _shown(case.get(key, scope).value)
    if value is None and not case.is_set(key, scope):
        from .desktop_material_page import _filled                  # the defaults that SU2 sets in its source
        try:
            value = float(_filled(case, scope, key, case.get('SYSTEM_MEASUREMENTS', scope).value == 'US'))
        except ValueError:
            return None
    return value


def questions(result, groups, limit=LIMIT):
    """What the user has to accept before these groups are written."""
    found = []
    for row in result['rows']:
        if row['group'] not in groups or not row['ok']:
            continue
        if row['error'] > limit:
            name = max(row['errors'], key=lambda k: row['errors'][k]['error'])
            found.append(f"{name} differs from the library by up to {100*row['error']:.3g} % in this interval, above {100*limit:g} %.")
        if row['unknown_range']:
            found.append(f"{row['title']}: the library states no temperature range for these constants.")
    return found


def together(session, steps, action='material'):
    """Run several edits so that one Undo takes them all back. If one fails, nothing changes."""
    before, undo, redo, events = session.case, list(session.undo_stack), list(session.redo_stack), len(session.events)
    try:
        for step in steps:
            step()
    except BaseException:
        if session.case is not before:
            session.case, session.undo_stack, session.redo_stack = before, undo, redo
            session.changed('undo')
        raise
    if session.case is not before:
        session.undo_stack = (undo+[before])[-session.history_limit:]
        for event in session.events[events:]:
            event['action'] = action


def apply(session, entry, groups=None, scope='master', limit=LIMIT, accept=False, confirm=False, **given):
    """Write the chosen property groups of one entry as one edit. `accept` takes values above the limit or without a range."""
    if confirm is not True:
        raise ValueError('Set confirm to true. The values replace those of this configuration.')
    if type(limit) not in (int, float) or not 0 <= limit < 1:
        raise ValueError('Give the error limit as a fraction from 0 to below 1.')
    result = preview(session, entry, scope, **given)
    rows = {r['group']: r for r in result['rows']}
    if groups is None:
        groups = [g for g, r in rows.items() if r['ok']]
        if not groups:
            raise ValueError(next(iter(rows.values()))['reason'])
    if not groups or not set(groups) <= set(rows):
        raise ValueError('Choose from these property groups: '+', '.join(rows)+'.')
    for group in groups:
        if not rows[group]['ok']:
            raise ValueError(f"{rows[group]['title']}: {rows[group]['reason']}")
    asked = questions(result, groups, limit)
    if asked and accept is not True:
        raise ValueError(' '.join(asked)+' Accept this to add the values.')
    item, s = item_of(entry), result['state']
    kind = method(item)
    common = dict(scope=scope, confirm=True, accept=bool(accept))

    def step(row):
        model, span = row['model'], (s['minimum'], s['maximum'])
        if kind == 'isobar' and model in transport.MODELS:
            at = s['temperature'] if model.startswith('CONSTANT_') else None
            return lambda: transport.apply(session, item.id, s['phase'], s['pressure'], model, *span, limit, temperature=at, **common)
        if kind == 'isobar':
            return lambda: fluid_models.apply(session, item.id, s['phase'], s['pressure'], model, *span, limit, **common)
        if kind == 'solution':
            return lambda: solution.apply(session, item.id, s['composition'], s['pressure'], model, *span, limit, **common)
        if kind == 'species':
            return lambda: materials.apply(session, item.id, *span, limit, **common)
        if kind == 'solid':
            bounds = (solid_materials.records().get(item.id) or solid_materials.incomplete().get(item.id) or (0, None))[1]
            at = s['temperature'] if bounds and model == 'SOLID' else None
            return lambda: solid_materials.apply(session, item.id, at, scope, True, s.get('density') if result['needs_density'] and model == 'SOLID' else None)
        return lambda: transfer.apply(session, item.id, model, *span, limit, s['phase'], s['pressure'], row['sources'],
                                      s['temperature'] if model in transfer.SOLIDS else None, row['unknown_range'], **common)
    change = [dict(key=SELECTOR[g], value=rows[g]['model'], raw=True, scope=scope) for g in rows if g in groups and 'before' in rows[g]]
    switch = [lambda: session.apply_fields(change)] if change else []
    together(session, switch+[step(rows[g]) for g in rows if g in groups], 'material from library')
    return dict(result, rows=[rows[g] for g in rows if g in groups])


def usable(item, models):
    """Whether this kind of entry can fill any of these SU2 models. The exact answer needs preview()."""
    kind, flow = method(item), {m for m in models if m not in transfer.SOLIDS}
    if kind == 'solid' or kind == 'saved' and item.phases and set(item.phases) == {'solid'}:
        return bool(models-flow)
    if kind == 'species':
        return 'INC_IDEAL_GAS_POLY' in flow
    return bool(flow-{'INC_IDEAL_GAS_POLY'}) if kind in ('isobar', 'solution') else bool(models)


def remedy(entry, models):
    """Where an entry fits that these SU2 models cannot take. '' when the reasons of preview() already say it."""
    item, models = item_of(entry), set(models)
    if not models or method(item) == 'species':
        return ''
    if usable(item, {'SOLID'}) and 'SOLID' not in models:
        return 'You can use it in a solid zone, or with the solver Heat equation (General page).'
    return '' if usable(item, models) else 'You can use it in a flow case or in a fluid zone.'


# ------------------------------------------------------------------ the single imports
IMPORTS = (('CONSTANT_VISCOSITY', 'Viscosity', 'MU_CONSTANT', 'viscosity'), ('SUTHERLAND', 'Sutherland viscosity', 'MU_REF', 'viscosity'),
           ('POLYNOMIAL_VISCOSITY', 'Viscosity polynomial', 'MU_POLYCOEFFS', 'viscosity'),
           ('CONSTANT_CONDUCTIVITY', 'Conductivity', 'THERMAL_CONDUCTIVITY_CONSTANT', 'conductivity'),
           ('POLYNOMIAL_CONDUCTIVITY', 'Conductivity polynomial', 'KT_POLYCOEFFS', 'conductivity'),
           ('CONSTANT_PRANDTL', 'Prandtl number', 'fluid_CONSTANT_PRANDTL', 'conductivity'),
           ('liquid', 'Liquid density and Cp', 'liquid', 'state'), ('solution', 'Fit a solution or humid air', 'solution', 'state'),
           ('BOUSSINESQ', 'Boussinesq constants', 'fluid_BOUSSINESQ', 'state'),
           ('INC_IDEAL_GAS', 'Incompressible ideal gas constants', 'fluid_INC_IDEAL_GAS', 'state'),
           ('INC_IDEAL_GAS_POLY', 'Heat capacity polynomial', 'cp', 'state'), ('FLUID_MIXTURE', 'Mixture species', 'mixture', 'state'),
           ('IDEAL_GAS', 'Ideal gas constants', 'fluid_IDEAL_GAS', 'state'),
           ('VW_GAS', 'Van der Waals gas constants', 'fluid_VW_GAS', 'state'),
           ('PR_GAS', 'Peng-Robinson gas constants', 'fluid_PR_GAS', 'state'),
           ('SOLID', 'Solid thermal properties', 'solid', 'solid'), ('ELASTICITY', 'Solid elastic properties', 'solid_elastic', 'elastic'))
WANTS = {'CONSTANT_VISCOSITY': 'Choose Constant viscosity as the viscosity model.', 'SUTHERLAND': 'Choose Sutherland as the viscosity model.',
         'POLYNOMIAL_VISCOSITY': 'Choose Polynomial viscosity as the viscosity model.',
         'CONSTANT_CONDUCTIVITY': 'Choose Constant conductivity as the conductivity model.',
         'POLYNOMIAL_CONDUCTIVITY': 'Choose Polynomial conductivity as the conductivity model.',
         'CONSTANT_PRANDTL': 'Choose Constant Prandtl as the conductivity model.',
         'liquid': 'This needs constant density.', 'BOUSSINESQ': 'This needs the Boussinesq density model.',
         'solution': 'This needs incompressible flow with one fluid.',
         'INC_IDEAL_GAS': 'This needs variable density with the fluid model Incompressible ideal gas.',
         'INC_IDEAL_GAS_POLY': 'This needs variable density with the fluid model Incompressible ideal gas with polynomial Cp.',
         'FLUID_MIXTURE': 'This needs variable density with the fluid model Mixture.',
         'IDEAL_GAS': 'This needs the fluid model Ideal gas.', 'VW_GAS': 'This needs the fluid model Van der Waals gas.',
         'PR_GAS': 'This needs the fluid model Peng-Robinson gas.', 'SOLID': 'This needs the heat equation solver.',
         'ELASTICITY': 'This needs the elasticity solver.'}
COMPRESSIBLE = ('IDEAL_GAS', 'VW_GAS', 'PR_GAS')


def imports(session, scope='master'):
    """Every single import with the reason when SU2 cannot use it now: model, title, object name, reason."""
    now, case = targets(session, scope), session.case
    active, solver = session.active[scope], str(case.get('SOLVER', scope).value)
    flow, inc = solver in (*fluid_models.FLOW, *fluid_models.INCOMPRESSIBLE), solver in fluid_models.INCOMPRESSIBLE
    from .liquid_properties import compatible
    ready = {t['model'] for t in now if not t['reason']}
    if compatible(case, scope) and 'INC_DENSITY_INIT' in active:
        ready.add('liquid')
    if solution.available(session, scope):
        ready.add('solution')
    if 'MOLECULAR_WEIGHT' in active and case.get('FLUID_MODEL', scope).value == 'FLUID_MIXTURE':
        ready.add('FLUID_MIXTURE')
    ready.discard('CONSTANT_DENSITY')
    if 'INC_IDEAL_GAS_POLY' in ready and 'CP_POLYCOEFFS' not in active:
        ready.discard('INC_IDEAL_GAS_POLY')
    reasons, found = {t['group']: t for t in now}, []
    for model, title, name, group in IMPORTS:
        target = reasons.get(group)
        if model in ready:
            reason = ''
        elif not flow and group in ('state', 'viscosity', 'conductivity'):
            reason = reasons['state']['reason'] if 'state' in reasons else 'This needs a flow solver.'
        elif flow and group in ('solid', 'elastic'):
            reason = WANTS[model]
        elif target is not None and target['model'] == model and target['reason']:
            reason = target['reason']
        elif inc and model in COMPRESSIBLE:
            reason = 'This needs compressible flow.'
        elif flow and not inc and group == 'state' and model not in COMPRESSIBLE:
            reason = 'This needs incompressible flow.'
        elif flow and not inc and model.startswith('POLYNOMIAL_'):
            reason = 'The solver takes this polynomial only for incompressible flow.'
        elif solver in ('EULER', 'INC_EULER') and group in ('viscosity', 'conductivity'):
            reason = f'Euler flow has no {group}.'
        elif inc and case.get('SYSTEM_MEASUREMENTS', scope).value == 'US':
            reason = reasons['state']['reason']
        elif model == 'SUTHERLAND' and inc and fluid_models.effective(case, scope) == 'CONSTANT_DENSITY':
            reason = 'The solver refuses Sutherland viscosity with constant density.'
        else:
            reason = WANTS[model]
        found.append(dict(model=model, title=title, name=name, reason=reason))
    return found
