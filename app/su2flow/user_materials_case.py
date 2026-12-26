"""The material settings of one SU2 configuration scope: snapshot, restore and saving to the user library.

SU2 8.6.0 keeps one fluid, mixture or solid per configuration
file, so the scope (master or a zone) takes the place of the material number.
"""
from codecs import BOM_UTF8
import json
import math

from core.su2model.document import CfgDocument

from . import fluid_models, liquid_properties, material_review, mixture_properties, solid_materials, solution_properties, transport, transport_review
from . import user_materials_transfer as transfer
from .library_names import title
from .materials import R

FORMAT = 'su2flow.material_snapshot/1'
CONTEXT = ('SYSTEM_MEASUREMENTS', 'SOLVER')
KEYS = ('FLUID_MODEL', 'FLUID_NAME', 'GAMMA_VALUE', 'GAS_CONSTANT', 'CRITICAL_TEMPERATURE', 'CRITICAL_PRESSURE', 'CRITICAL_DENSITY',
        'ACENTRIC_FACTOR', 'INC_DENSITY_MODEL', 'INC_DENSITY_INIT', 'THERMAL_EXPANSION_COEFF', 'MOLECULAR_WEIGHT',
        'SPECIFIC_HEAT_CP', 'CP_POLYCOEFFS', 'VISCOSITY_MODEL', 'MIXING_VISCOSITY_MODEL', 'MU_CONSTANT', 'MU_REF', 'MU_T_REF',
        'SUTHERLAND_CONSTANT', 'MU_POLYCOEFFS', 'CONDUCTIVITY_MODEL', 'TURBULENT_CONDUCTIVITY_MODEL',
        'THERMAL_CONDUCTIVITY_CONSTANT', 'KT_POLYCOEFFS', 'PRANDTL_LAM', 'PRANDTL_TURB', 'DIFFUSIVITY_MODEL',
        'DIFFUSIVITY_CONSTANT', 'SCHMIDT_NUMBER_LAMINAR', 'SCHMIDT_NUMBER_TURBULENT', 'CONSTANT_LEWIS_NUMBER',
        'MATERIAL_DENSITY', 'MATERIAL_MODEL', 'MATERIAL_COMPRESSIBILITY', 'ELASTICITY_MODULUS', 'POISSON_RATIO',
        'MATERIAL_THERMAL_EXPANSION_COEFF', 'MATERIAL_REFERENCE_TEMPERATURE')
REVIEWS = {'nasa9': material_review.PREFIX, 'liquid': liquid_properties.PREFIX, 'fluid': fluid_models.PREFIX,
           'mixture': mixture_properties.PREFIX, 'solution': solution_properties.PREFIX, 'user': transfer.PREFIX,
           **{keys[0]: transport_review._prefix(keys[0]) for keys in transport.MODELS.values()}}


def _scope(session, scope):
    if not isinstance(scope, str) or scope not in session.case.scopes():
        raise ValueError('Choose an existing configuration scope: '+', '.join(session.case.scopes())+'.')
    return session.case


def _reviews(case, scope):
    found = {}
    for name, prefix in REVIEWS.items():
        lines = material_review.review_lines(case.document(scope), prefix)
        if len(lines) == 1 and len(lines[0]) <= 8192:
            try:
                found[name] = json.loads(lines[0])
            except (ValueError, RecursionError):
                pass
    return found


def _context(case, scope):
    return {key: str(case.get(key, scope).value) for key in CONTEXT}


def snapshot(session, scope='master'):
    """Every material setting written in this scope. An unset or inherited key is null."""
    case = _scope(session, scope)
    own = set(case.keys(scope))
    return dict(format=FORMAT, su2_version=session.schema.su2_version, scope=scope, context=_context(case, scope),
                settings={key: case.get(key, scope).raw if key in own else None for key in KEYS},
                reviews=_reviews(case, scope))


def _checked(session, data):
    if not isinstance(data, dict) or data.get('format') != FORMAT or set(data) != {
            'format', 'su2_version', 'scope', 'context', 'settings', 'reviews'}:
        raise ValueError('Supply an unchanged result of materials.material.snapshot.')
    if data['su2_version'] != session.schema.su2_version:
        raise ValueError(f"The snapshot is for the solver {data['su2_version']}. This case uses {session.schema.su2_version}.")
    case = _scope(session, data['scope'])
    current = _context(case, data['scope'])
    if data['context'] != current:
        raise ValueError('The SU2 version or the unit system changed since the snapshot. Now: '
                         +', '.join(f'{k} = {v}' for k, v in current.items())+'. Restore these first.')
    settings, reviews = data['settings'], data['reviews']
    if not isinstance(settings, dict) or set(settings) != set(KEYS):
        raise ValueError('The snapshot must list every material setting once.')
    for key, value in settings.items():
        if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 4096
                                  or any(ord(c) < 32 for c in value) or '%' in value):
            raise ValueError(f'{key} must be one line of text or null.')
    if not isinstance(reviews, dict) or not set(reviews) <= set(REVIEWS) or not all(
            isinstance(v, list) and len(json.dumps(v)) <= 8192 for v in reviews.values()):
        raise ValueError('The snapshot holds an unknown review.')
    return data


def _drop_review(case, scope, prefix):
    section = case._scope(scope)
    doc = section.document
    data = doc.to_bytes()
    bom = BOM_UTF8 if doc.has_bom else b''
    lines = data[len(bom):].splitlines(keepends=True)
    kept = [line for line in lines if not line.startswith(prefix)]
    if len(kept) != len(lines):
        section.document = CfgDocument.from_bytes(bom+b''.join(kept), scope=scope)
        section.document.path = doc.path
        section.generated = False


def _covered(name, row):
    """The settings that one stored review describes."""
    if name == 'nasa9':
        return ('CP_POLYCOEFFS', 'MOLECULAR_WEIGHT')
    if name == 'liquid':
        return liquid_properties.FIELDS
    if name == 'mixture':
        return ('MOLECULAR_WEIGHT', 'SPECIFIC_HEAT_CP', 'PRANDTL_LAM', *(k for keys in transport.MODELS.values() for k in keys))
    if name in ('fluid', 'solution'):
        return {'fluid': fluid_models, 'solution': solution_properties}[name].FIELDS[row[0]]
    if name == 'user':
        return transfer.FIELDS[row['model']]
    return next(keys for keys in transport.MODELS.values() if keys[0] == name)


def drop_replaced(before, draft, scope, keys, own=None):
    """Drop the reviews that an import writing `keys` replaces. `own` is the prefix of its review, which it writes itself."""
    changed = {k for k in keys if before.get(k, scope).value != draft.get(k, scope).value}
    for name, data in _reviews(draft, scope).items():
        if REVIEWS[name] == own:
            continue
        many = name in ('fluid', 'solution', 'user')
        try:
            rows = data if many else [data]
            kept = [r for r in rows if not (changed & set(_covered(name, r)) or set(_covered(name, r)) <= set(keys))]
        except (KeyError, IndexError, TypeError):
            continue                                    # damaged: saved() reports it
        if not kept:
            _drop_review(draft, scope, REVIEWS[name])
        elif len(kept) != len(rows):
            material_review.write_review(draft, scope, REVIEWS[name], kept)


def restore(session, data, confirm=False):
    """Write a snapshot back as one undoable edit. Nothing changes if one value is refused."""
    if confirm is not True:
        raise ValueError('Set confirm to true. This replaces the material settings of the scope.')
    data = _checked(session, data)
    scope = data['scope']
    before = snapshot(session, scope)
    changed = [key for key in KEYS if data['settings'][key] != before['settings'][key]]
    if not changed and data['reviews'] == before['reviews']:
        return dict(scope=scope, changed=[])

    def change(case):
        for key in changed:
            value = data['settings'][key]
            try:
                if value is None:
                    case.unset(key, scope)
                else:
                    session.write_field(case, key, value, scope, True)
            except Exception as exc:
                raise ValueError(f'{key} / {exc}') from exc
        for name, prefix in REVIEWS.items():
            if name in data['reviews']:
                material_review.write_review(case, scope, prefix, data['reviews'][name])
            else:
                _drop_review(case, scope, prefix)
    session.edit('restore material', change)
    return dict(scope=scope, changed=changed)


# ------------------------------------------------------------------ saving to the user library
def _ranges(case, scope):
    """Temperature ranges from reviews that are still in effect. No other range is known."""
    found = {}

    def note(keys, row):
        for key in keys:
            found.setdefault(key, [float(row['minimum']), float(row['maximum'])])
    for module in (transfer, solution_properties, fluid_models):
        for row in module.saved(case, scope)[0]:
            note(module.FIELDS[row['model']], row)
    for model, keys in transport.MODELS.items():
        row = transport_review.saved(case, scope, model)[0]
        if row:
            note(keys, row)
    row = material_review.saved(case, scope)[0]
    if row:
        note(('CP_POLYCOEFFS',), row)
    row = liquid_properties.saved(case, scope)[0]
    if row:
        note(liquid_properties.FIELDS, row)
    return found


class _Reader:
    def __init__(self, case, scope):
        self.case, self.scope, self.unset = case, scope, []

    def choice(self, key):
        return self.case.get(key, self.scope).value

    def number(self, key):
        """One explicit value, or None. SU2 defaults describe air and are never saved as this material."""
        item = self.case.get(key, self.scope)
        if not item.is_set:
            self.unset.append(key)
            return None
        value = item.value
        if isinstance(value, (list, tuple)):
            if len(value) != 1:
                raise ValueError(f'{key} has {len(value)} entries. Save one material, not a species list.')
            value, = value
        if value is None or not math.isfinite(float(value)):
            raise ValueError(f'{key} has no usable value.')
        return float(value)

    def positive(self, key):
        value = self.number(key)
        if value is not None and value <= 0:
            raise ValueError(f'{key} must be positive to describe a material.')
        return value

    def terms(self, key):
        item = self.case.get(key, self.scope)
        if not item.is_set:
            self.unset.append(key)
            return None
        return [float(v) for v in item.value]


def spec(session, scope='master', phase=None):
    """The current material settings as a user library entry, in the library's own SI models."""
    from su2flow_ui.base.material.library import UserMaterialSpec
    case = _scope(session, scope)
    if case.get('SYSTEM_MEASUREMENTS', scope).value != 'SI':
        raise ValueError('Saving needs SYSTEM_MEASUREMENTS = SI. The library stores SI values.')
    read, constants, models, notes = _Reader(case, scope), {}, {}, []
    ranges = _ranges(case, scope)

    def add(key, setting, **values):
        """Every value must be known, or the model is left out."""
        if None in values.values():
            return
        row = models.setdefault(key, {'origin': 'Case settings'})
        span = ranges.get(setting)
        old = row.get('T_range')
        if len(row) > 1 and old != span:
            # One stored range has to hold for both properties of this model.
            span = [max(old[0], span[0]), min(old[1], span[1])] if old and span and max(old[0], span[0]) < min(old[1], span[1]) else None
            row.pop('T_range', None)
        if span:
            row['T_range'] = span
        row.update(values)
    solver = case.get('SOLVER', scope).value
    if solver == 'HEAT_EQUATION':
        if phase not in (None, 'solid'):
            raise ValueError('The heat equation describes a solid.')
        phase = 'solid'
        rho, cp, kappa = (read.positive(k) for k in ('MATERIAL_DENSITY', 'SPECIFIC_HEAT_CP', 'THERMAL_CONDUCTIVITY_CONSTANT'))
        constants = {k: v for k, v in (('rho', rho), ('cp', cp), ('kappa', kappa)) if v is not None}
        add('rhoConst', 'MATERIAL_DENSITY', rho=rho)
        add('eConst', 'SPECIFIC_HEAT_CP', Cv=cp)
        add('constIsoSolid', 'THERMAL_CONDUCTIVITY_CONSTANT', kappa=kappa)
    elif solver == 'ELASTICITY':
        if phase not in (None, 'solid'):
            raise ValueError('The elasticity solver describes a solid.')
        phase = 'solid'
        notes = _structure(read, case, scope, constants, add)
    elif solver in ('EULER', 'NAVIER_STOKES', 'RANS', 'INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS'):
        phase = _fluid(read, case, scope, solver, phase, constants, add)
    else:
        raise ValueError(f'SOLVER = {solver} has no material that the library can hold.')
    if not models and not constants:
        raise ValueError('No material value is set in this scope. Defaults are not saved. Set: '+', '.join(read.unset)+'.')
    cautions = []
    if read.unset:
        cautions.append('Not saved, because the configuration leaves them to defaults: '+', '.join(dict.fromkeys(read.unset))+'.')
    cautions.extend(notes)
    without = sorted(k for k, m in models.items() if 'T_range' not in m)
    if without:
        cautions.append('No reviewed temperature range is known for '+', '.join(map(title, without))+'.')
    return UserMaterialSpec(
        name=f'{phase.capitalize()} of this case ({scope})', category='solid' if phase == 'solid' else 'fluid/pure', phases=[phase],
        constants=constants, models=models, cautions=cautions,
        origin=dict(source='SU2Flow configuration', scope=scope, su2_version=session.schema.su2_version,
                    fluid_model=str(case.get('FLUID_MODEL', scope).value) if phase != 'solid' else None))


def _structure(read, case, scope, constants, add):
    """Elastic constants, density and thermal expansion of one solid, in Pa, kg/m3 and 1/K. Returns notes."""
    if text := solid_materials.several(case, scope):
        raise ValueError(text.partition('.')[0]+'. A library entry holds one material. Save it from a case with one material.')
    for prop, key in {**solid_materials.MECHANICAL, **solid_materials.EXPANSION}.items():
        value = read.number(key)
        if value is None:
            continue
        if not solid_materials.usable(prop, value):
            raise ValueError(f'{key} = {value:g} cannot be saved. '+transfer.WHY.get(prop, 'It must be positive.'))
        constants[prop] = value
    add('rhoConst', 'MATERIAL_DENSITY', rho=constants.get('rho'))
    add('solidDisplacement', 'ELASTICITY_MODULUS', E=constants.get('E'), nu=constants.get('nu'))
    add('solidDisplacement', 'MATERIAL_THERMAL_EXPANSION_COEFF', alphav=constants.get('alphav'))
    notes = []
    if 'alphav' in constants:
        at = case.get('MATERIAL_REFERENCE_TEMPERATURE', scope).value
        notes.append(f'The library has no place for the stress-free temperature. MATERIAL_REFERENCE_TEMPERATURE = {at:g} K is not saved.')
    model = str(read.choice('MATERIAL_MODEL'))
    if model != 'LINEAR_ELASTIC':
        notes.append(f'MATERIAL_MODEL = {model} and its own constants are settings of the case and are not saved.')
    return notes


def _fluid(read, case, scope, solver, phase, constants, add):
    fluid = read.choice('FLUID_MODEL')
    inc = solver.startswith('INC_')
    if fluid not in (('CONSTANT_DENSITY', 'INC_IDEAL_GAS', 'INC_IDEAL_GAS_POLY') if inc else ('IDEAL_GAS',)):
        why = {'STANDARD_AIR': 'It has fixed values. Select IDEAL_GAS and set the gas data.',
               'VW_GAS': 'The library has no Van der Waals model.',
               'PR_GAS': 'The library model also needs a critical volume, which the solver does not store.'}
        raise ValueError(f'FLUID_MODEL = {fluid} cannot be saved as one library material. '
                         +why.get(fluid, 'Its properties come from species, a table or an external library.'))
    if fluid == 'CONSTANT_DENSITY':
        if phase not in ('gas', 'liquid'):
            raise ValueError('The solver does not store the phase of a constant-density fluid. Set phase to gas or liquid.')
    elif phase not in (None, 'gas'):
        raise ValueError(f'{fluid} describes a gas.')
    else:
        phase = 'gas'
    pre = phase+'.'
    initial = fluid_models._state(case, scope)
    if fluid == 'IDEAL_GAS':
        gamma, gas = read.positive('GAMMA_VALUE'), read.positive('GAS_CONSTANT')
        if gas:
            constants['molWeight'] = R/gas
            add(pre+'perfectGas', 'GAS_CONSTANT', **{})
            if gamma and gamma > 1:
                add(pre+'hConst', 'GAMMA_VALUE', Cp=gamma*gas/(gamma-1))
    elif fluid == 'CONSTANT_DENSITY':
        rho = read.positive('INC_DENSITY_INIT')
        if read.choice('INC_DENSITY_MODEL') == 'BOUSSINESQ':
            # flow_sources.cpp CSourceBoussinesq: rho*beta*(T - T_init) about INC_TEMPERATURE_INIT.
            add(pre+'Boussinesq', 'INC_DENSITY_INIT', rho0=rho, beta=read.positive('THERMAL_EXPANSION_COEFF'),
                T0=initial if case.get('INC_TEMPERATURE_INIT', scope).is_set else None)
        else:
            add(pre+'rhoConst', 'INC_DENSITY_INIT', rho=rho)
        add(pre+'hConst', 'SPECIFIC_HEAT_CP', Cp=read.positive('SPECIFIC_HEAT_CP'))
    else:
        weight = read.positive('MOLECULAR_WEIGHT')
        if weight:
            constants['molWeight'] = weight
            add(pre+'perfectGas', 'MOLECULAR_WEIGHT', **{})
        if fluid == 'INC_IDEAL_GAS':
            add(pre+'hConst', 'SPECIFIC_HEAT_CP', Cp=read.positive('SPECIFIC_HEAT_CP'))
        else:
            add(pre+'hPolynomial', 'CP_POLYCOEFFS', CpCoeffs=read.terms('CP_POLYCOEFFS'))
    if solver in ('EULER', 'INC_EULER'):
        return phase
    viscosity, conductivity = read.choice('VISCOSITY_MODEL'), read.choice('CONDUCTIVITY_MODEL')
    if viscosity == 'CONSTANT_VISCOSITY':
        add(pre+'const', 'MU_CONSTANT', mu=read.positive('MU_CONSTANT'))
    elif viscosity == 'SUTHERLAND':
        mu, ref, shift = read.positive('MU_REF'), read.positive('MU_T_REF'), read.number('SUTHERLAND_CONSTANT')
        # CSutherland.hpp: mu = MU_REF (T/T_ref)^1.5 (T_ref+S)/(T+S), so As = MU_REF (T_ref+S)/T_ref^1.5.
        if None not in (mu, ref, shift):
            add(pre+'sutherland', 'MU_REF', As=mu*(ref+shift)/ref**1.5, Ts=shift)
    elif viscosity == 'POLYNOMIAL_VISCOSITY':
        add(pre+'polynomial', 'MU_POLYCOEFFS', muCoeffs=read.terms('MU_POLYCOEFFS'))
    else:
        raise ValueError(f'VISCOSITY_MODEL = {viscosity} takes its values from outside the configuration.')
    if conductivity == 'CONSTANT_CONDUCTIVITY':
        add(pre+'const', 'THERMAL_CONDUCTIVITY_CONSTANT', kappa=read.positive('THERMAL_CONDUCTIVITY_CONSTANT'))
    elif conductivity == 'CONSTANT_PRANDTL':
        add(pre+'const', 'PRANDTL_LAM', Pr=read.positive('PRANDTL_LAM'))
    elif conductivity == 'POLYNOMIAL_CONDUCTIVITY':
        add(pre+'polynomial', 'KT_POLYCOEFFS', kappaCoeffs=read.terms('KT_POLYCOEFFS'))
    else:
        raise ValueError(f'CONDUCTIVITY_MODEL = {conductivity} takes its values from outside the configuration.')
    return phase
