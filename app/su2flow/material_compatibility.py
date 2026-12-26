"""Which SU2 8.6.0 inputs each library record can supply, and why the others are refused."""
from functools import lru_cache
import json
from .materials import LIBRARY

REACTIONS = {
    'Reaction mechanisms': 'The solver has no input for reaction equations or Arrhenius rates. A Cantera mechanism file '
                           'works only with FLUID_CANTERA in a build that includes Cantera.',
    'Formation enthalpies': 'FLUID_MIXTURE uses constant Cp from 298.15 K and has no formation enthalpy input.',
    'Equilibrium or NASA-9 species data in flamelets': 'FLUID_FLAMELET reads finished look-up tables. The library has none. '
                                                       'Supply the table with FILENAMES_INTERPOLATOR.',
    'Heat release and species production': 'Enter these as Python wrapper source formulas with PYTHON_CUSTOM_SOURCE.',
}
UNSUPPORTED = {
    'Diffusion coefficients': 'The library has no binary diffusion data. Set diffusivity, Schmidt or Lewis numbers yourself.',
    'CRITICAL_DENSITY': 'The solver parses this option but never reads it (CConfig.cpp 1374 is its only use).',
    'STANDARD_AIR': 'The solver fixes gamma at 1.4 and the gas constant at 287.058 J/(kg K).',
    'COOLPROP': 'It needs a build with CoolProp. SU2Flow cannot confirm that from the configuration.',
    'DATADRIVEN_FLUID and MUTATIONPP': 'They read external data sets that the library does not contain.',
}


@lru_cache(maxsize=1)
def _index():
    return json.loads((LIBRARY/'index.json').read_text(encoding='utf8'))['materials']


@lru_cache(maxsize=1)
def _fluids():
    from .transport import sources, usable
    from .fluid_models import _critical
    result = {}
    # The index lists a mu and kappa array even where every sample is missing.
    transport = {(r['source'], prop) for r in usable() for prop in r['properties']}
    for _, _, row, _ in sources().values():
        entry = result.setdefault(row['source'], dict(phases=set(), refused={}, transport=set()))
        entry['phases'].add(row['phase'])
        entry['transport'] = {p for p in ('mu', 'kappa') if (row['source'], p) in transport}
        for model in ('VW_GAS', 'PR_GAS'):
            reason = _critical(row, model)[1]
            if reason:
                entry['refused'][model] = reason
    return result


def _describe(row):
    category = row['category']
    if category == 'species/gas':
        if (row.get('availability') or {}).get('thermo') == 'nasa9':
            return ['CP_POLYCOEFFS with MOLECULAR_WEIGHT'], {
                'Viscosity and conductivity': 'This record holds thermodynamic data only.',
                'FLUID_MIXTURE': 'The solver takes constant Cp per species. Use a fluid record at one temperature.'}
        return [], {'CP_POLYCOEFFS': 'No NASA-9 heat capacity in this record.'}
    if category.startswith('solid'):
        from .solid_materials import catalogue
        targets, refused = [], {}
        for properties, target, name, reason in (
                ('thermal', 'Heat equation density, Cp and conductivity', 'Heat equation',
                 'Density, Cp or conductivity is missing or has no valid range.'),
                ('structural', 'Elasticity modulus, Poisson ratio and density', 'Elasticity',
                 'Density, modulus of elasticity or Poisson ratio is missing.')):
            if any(item['id'] == row['id'] for item in catalogue(properties=properties)):
                targets.append(target)
            else:
                refused[name] = reason
        return targets, refused
    fluid = _fluids().get(row['file'].replace('\\', '/'))
    if fluid is None:
        from .solution_properties import _index, targets
        if row['id'] in _index():
            return targets(row['id'])
        return [], {'Fluid models': 'No pressure-line table from CoolProp.'}
    targets, refused, both = ['Boussinesq'], dict(fluid['refused']), len(fluid['transport']) == 2
    for prop, label in (('mu', 'Viscosity'), ('kappa', 'Conductivity')):
        if prop in fluid['transport']:
            targets.append(label+', constant or polynomial')
        else:
            refused[label] = 'CoolProp gives no values for this fluid.'
    if both:
        targets.append('PRANDTL_LAM')
    else:
        refused['PRANDTL_LAM and FLUID_MIXTURE'] = 'Both viscosity and conductivity data are needed.'
    if 'liquid' in fluid['phases']:
        targets.append('Constant-density liquid')
    if fluid['phases'] & {'gas', 'supercritical'}:
        targets += ['IDEAL_GAS', 'INC_IDEAL_GAS']+['FLUID_MIXTURE species']*both
        targets += [m for m in ('VW_GAS', 'PR_GAS') if m not in refused]
    else:
        refused['Gas models'] = 'No gas or supercritical data.'
    if 'gas' in fluid['phases'] and 'mu' in fluid['transport']:
        targets.append('Sutherland viscosity')
    return targets, refused


def report(query='', offset=0, limit=100):
    """One page of library records with usable targets and reasons for each refusal."""
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError('Use an offset from zero and a limit of 1 to 500 records.')
    rows = [r for r in _index() if query.casefold() in (r['id']+' '+r['name']+' '+r['category']).casefold()]
    records = []
    for row in rows[offset:offset+limit]:
        targets, refused = _describe(row)
        records.append(dict(id=row['id'], name=row['name'], category=row['category'], targets=targets,
                            refused=[dict(target=k, reason=v) for k, v in refused.items()]))
    return dict(total=len(rows), offset=offset, records=records,
                reactions=[dict(item=k, reason=v) for k, v in REACTIONS.items()],
                unsupported=[dict(item=k, reason=v) for k, v in UNSUPPORTED.items()])
