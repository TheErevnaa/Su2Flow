"""The Materials page: the material of each SU2 configuration, and what can fill it.

SU2 8.6.0 keeps one fluid, mixture or solid per configuration file, so there is one card per scope.
"""
from core.su2model.navigation import group_visible, page_visible, panel_visible

from . import fluid_models, material_offers, material_units, solution_properties, transport
from . import user_materials_case, user_materials_transfer as transfer
from .material_review import write_values
from .selection import selection
from .user_materials_dialog import FIRST, entries, open_import

GROUPS = ('fluid_model', 'ideal_gas', 'real_gas', 'density', 'specific_heat', 'viscosity', 'conductivity', 'solid',
          'operating_pressure', 'coolprop', 'data_driven', 'knowles')
CHOICES = ('FLUID_MODEL', 'MATERIAL_MODEL')


def document():
    from su2flow_ui.app import app
    return app.window.su2_document


def scopes(session):
    """Configurations that hold a material: name and scope."""
    found = [(name, ident) for ident, name in session.zones().items() if rows(session, ident)[1]]
    own = rows(session, 'master')[1] and str(session.case.get('SOLVER').value) not in ('None', 'NONE', 'MULTIPHYSICS')
    return ([('Material' if not found else 'Whole case', 'master')] if own or not found else [])+found


def _text(value):
    if isinstance(value, (list, tuple)):
        return ', '.join(f'{v:g}' if isinstance(v, float) else str(v) for v in value)
    if isinstance(value, float):
        return f'{value:g}'
    return str(value)


FILLED = {  # CConfig.cpp 4308-4311: SI and US
    'MU_CONSTANT': ('1.716e-05', '3.584e-07'), 'MU_REF': ('1.716e-05', '3.584e-07'),
    'MU_T_REF': ('273.15', '491.67'), 'SUTHERLAND_CONSTANT': ('110.4', '198.72')}
SUTHERLAND = ('MU_REF', 'MU_T_REF', 'SUTHERLAND_CONSTANT')


def _filled(case, scope, key, us):
    """The number that SU2 uses for a missing value, or ''. CConfig.cpp 4326-4336 fills Sutherland values only when all are missing."""
    if key in SUTHERLAND and any(case.is_set(k, scope) for k in SUTHERLAND):
        return ''
    if key in FILLED:
        return FILLED[key][us]
    from .generator_overlay import grey
    return grey(case, scope, key, 0, '')


def used(case, key, scope):
    """The value belongs to the chosen viscosity, conductivity or fluid model, or the file sets it."""
    return case.is_set(key, scope) or model_reads(case, key, scope)


def idle(case, key, scope):
    """The fluid model does not read this value. Settings with a rule of their own are judged by their rule."""
    from .setting_support import BY_KEY
    return key not in BY_KEY and not model_reads(case, key, scope) and not solver_reads(case, key, scope)


def solver_reads(case, key, scope):
    """SU2 reads the value outside the material model, so it must stay in More settings."""
    from .boundary_support import COMPRESSIBLE, DG, DG_VISCOUS, NEMO_VISCOUS, VISCOUS
    get = lambda name: str(case.get(name, scope).value)
    solver = get('SOLVER')
    if key in ('GAMMA_VALUE', 'GAS_CONSTANT'):          # CEulerSolver.cpp 111 and 1075: with every fluid model
        return solver in (*COMPRESSIBLE, *DG)
    if key == 'PRANDTL_LAM':                            # CNSSolver.cpp 816, CFEM_DG_NSSolver.cpp 112, CNEMONSSolver.cpp 43
        return solver in (*VISCOUS, *DG_VISCOUS, *NEMO_VISCOUS)
    return False


def model_reads(case, key, scope):
    get = lambda name: str(case.get(name, scope).value)
    if get('SOLVER') == 'HEAT_EQUATION':
        return key != 'PRANDTL_LAM'
    if key in ('CRITICAL_TEMPERATURE', 'CRITICAL_PRESSURE', 'CRITICAL_DENSITY', 'ACENTRIC_FACTOR'):
        return get('FLUID_MODEL') in ('VW_GAS', 'PR_GAS')
    if key in ('GAMMA_VALUE', 'GAS_CONSTANT'):
        return get('FLUID_MODEL') in ('STANDARD_AIR', 'IDEAL_GAS', 'VW_GAS', 'PR_GAS')
    if key in ('SPECIFIC_HEAT_CP', 'MOLECULAR_WEIGHT'):
        return get('SOLVER').startswith('INC_')
    for model, keys in (*transport.MODELS.items(), ('CONSTANT_PRANDTL', ('PRANDTL_LAM',))):
        if key in keys:
            choice = 'VISCOSITY_MODEL' if model in ('CONSTANT_VISCOSITY', 'SUTHERLAND', 'POLYNOMIAL_VISCOSITY') else 'CONDUCTIVITY_MODEL'
            return case.get(choice, scope).value == model
    return True


def rows(session, scope):
    """The kind of material and its settings that act now: key, label, value with unit, whether it is set."""
    case, active = session.case, session.active.get(scope, ())
    us = case.get('SYSTEM_MEASUREMENTS', scope).value == 'US'
    kind, found, fixed = '', [], fluid_models.standard_air(case, scope)
    page = next(p for s in session.nav.sections for p in s.pages if p.id == 'materials')
    def on(test, node):
        return test(node, case, scope, session.nav.definitions)
    for group in (g for panel in page.panels if on(page_visible, page) and on(panel_visible, panel) for g in panel.groups):
        if group.id not in GROUPS or not on(group_visible, group):
            continue
        for entry in group.items:
            if entry.key not in active or not used(case, entry.key, scope):
                continue
            value = case.get(entry.key, scope)
            spec = session.schema.get(entry.key)
            empty = value.value in (None, '', [], ())
            text = 'Default' if empty else _text(value.value)
            if empty:                          # the number that SU2 fills in, when it has one
                text = _filled(case, scope, entry.key, us) or text
                empty = text == 'Default'
            if entry.key in fixed:             # STANDARD_AIR has its own values
                text, empty = _text(fixed[entry.key]), False
            if entry.key == 'FLUID_MODEL':     # SU2 replaces it when the density is constant
                text = selection(session, entry.key, scope, value)['effective'] or text
            if entry.key in CHOICES:
                kind = kind or text
            unit = '' if empty else (spec.unit or {}).get('us' if us else 'si') or ''
            found.append((entry.key, entry.label or spec.label or entry.key,
                          text+(' '+unit.replace('*', '·').replace('^3', '³').replace('^2', '²') if unit and unit != '1' else ''), value.is_set))
    return kind, found


def imports(session, scope):
    """Every single library import: title, object name, group -> open, and why SU2 cannot use it now, or an empty text."""
    found = []

    def run(model):
        if model == 'solution':
            return lambda group: group.import_solution(scope)
        if model == 'FLUID_MIXTURE':
            return lambda group: group.import_fluid(scope, None)
        if model in fluid_models.FIELDS and model != 'CONSTANT_DENSITY':
            return lambda group: group.import_fluid(scope, model)
        known = {'INC_IDEAL_GAS_POLY': 'cp', 'SOLID': 'solid', 'ELASTICITY': 'solid'}.get(model, model)
        return lambda group: group.import_material(scope, known)
    for row in material_offers.imports(session, scope):
        found.append((row['title']+'…', row['name'], run(row['model']), row['reason']))
    names = [m for keys in FIRST.values() for m in keys if m in transfer.available(session, scope)]
    own = bool(entries())
    found.append(('My Library…', 'user', lambda group: open_import(group, scope, names[0]),
                  '' if names and own else 'You have not saved a material yet.' if not own else 'These models take no saved material.'))
    return found


def offers(session, scope):
    """The library imports that can be used now: title, object name, group -> open."""
    return [row[:3] for row in imports(session, scope) if not row[3]]


def phases(session, scope):
    """SU2 does not store the phase of a constant-density fluid, so the person names it."""
    solid = session.case.get('SOLVER', scope).value in ('HEAT_EQUATION', 'ELASTICITY')
    return ('gas', 'liquid') if not solid and session.case.get('FLUID_MODEL', scope).value == 'CONSTANT_DENSITY' else (None,)


def save(parent, scope, phase=None):
    """Keep the material of one configuration in the user library."""
    from su2flow_ui.view.setup.materials.user_library_dialog import SaveToLibraryDialog
    doc = document()
    if doc.pending:
        raise ValueError('Apply pending edits before saving the material.')
    dialog = SaveToLibraryDialog(parent, user_materials_case.spec(doc.session, scope, phase), transfer.catalog())
    dialog.open()
    return dialog


# ------------------------------------------------------------------ fits of measured data
FITS = {  # SU2 model -> library property, fitted form
    'CONSTANT_DENSITY': ('rho', 'const'), 'BOUSSINESQ': ('rho', 'Boussinesq'),
    'INC_IDEAL_GAS': ('Cp', 'const'), 'INC_IDEAL_GAS_POLY': ('Cp', 'polynomial'),
    'CONSTANT_VISCOSITY': ('mu', 'const'), 'SUTHERLAND': ('mu', 'sutherland'), 'POLYNOMIAL_VISCOSITY': ('mu', 'polynomial'),
    'CONSTANT_CONDUCTIVITY': ('kappa', 'const'), 'POLYNOMIAL_CONDUCTIVITY': ('kappa', 'polynomial')}
SINGLE = {'rho': 'INC_DENSITY_INIT', 'Cp': 'SPECIFIC_HEAT_CP', 'mu': 'MU_CONSTANT', 'kappa': 'THERMAL_CONDUCTIVITY_CONSTANT'}
POWERS = {'Cp': 'CP_POLYCOEFFS', 'mu': 'MU_POLYCOEFFS', 'kappa': 'KT_POLYCOEFFS'}


def fits(session, scope):
    """Property -> the forms that the current SU2 models can take."""
    usable = transfer.available(session, scope)
    found = {}
    for model in usable:
        if model == 'SOLID':
            return {'rho': ['const'], 'Cp': ['const'], 'kappa': ['const']}
        if model in FITS:
            prop, form = FITS[model]
            found.setdefault(prop, []).append(form)
    if 'rho' in found and 'Cp' not in found and 'SPECIFIC_HEAT_CP' in session.active[scope]:
        found['Cp'] = ['const']
    return found


def fitted(session, scope, prop, result):
    """The SU2 settings of one fit, in the units of the case. Data and fit are in SI."""
    case, c = session.case, result.coeffs
    state = fluid_models._state(case, scope)
    if result.form == 'const':
        key = 'MATERIAL_DENSITY' if prop == 'rho' and case.get('SOLVER', scope).value == 'HEAT_EQUATION' else SINGLE[prop]
        values = {key: float(c[0])}
    elif result.form == 'polynomial':
        if len(c) > 5:
            raise ValueError('The solver takes five polynomial coefficients.')
        values = {POWERS[prop]: [float(v) for v in c]+[0.]*(5-len(c))}
    elif result.form == 'sutherland':
        at = state or 273.15
        # mu = As T^1.5/(T + S), written at the reference temperature that SU2 needs.
        values = {'MU_REF': c['As']*at**1.5/(at+c['Ts']), 'MU_T_REF': at, 'SUTHERLAND_CONSTANT': c['Ts']}
    elif result.form == 'Boussinesq':
        # SU2 takes density and expansion at INC_TEMPERATURE_INIT.
        rho = c['rho0']*(1-c['beta']*(state-c['T0']))
        if rho <= 0:
            raise ValueError('The fitted density is not positive at the initial temperature.')
        values = {'INC_DENSITY_INIT': rho, 'THERMAL_EXPANSION_COEFF': c['beta']*c['rho0']/rho}
    else:
        raise ValueError(f'The solver has no {result.form} model.')
    for key in values:
        current = case.get(key, scope).value
        if key not in POWERS.values() and isinstance(current, (list, tuple)) and len(current) > 1:
            raise ValueError(f'{key} has {len(current)} entries. This fit supplies one material.')
    # The solver takes no polynomial in US units (fits), so a list is always SI.
    return {key: value if isinstance(value, list) else material_units.to_case(case, scope, key, value) for key, value in values.items()}


def refusal(session, scope, result):
    """Why a fit cannot go into the case, or ''. The library imports refuse the same."""
    if not result.meets_tolerance:
        return 'The fit does not meet the tolerance. Choose another form or data, or a larger tolerance, and fit again.'
    case, (low, high) = session.case, result.T_range
    if case.get('SOLVER', scope).value in ('HEAT_EQUATION', 'ELASTICITY'):
        return ''
    state = fluid_models._state(case, scope)
    if state is None or not low <= state <= high:
        at = 'has no' if state is None else f'uses {state:g} K as'
        return (f'The data cover {low:g} to {high:g} K. The case {at} initial or freestream temperature. '
                'Fit data that cover it, or type the value under More settings.')
    return ''


def use(session, scope, prop, result):
    reason = refusal(session, scope, result)
    if reason:
        raise ValueError(reason)
    values = fitted(session, scope, prop, result)
    write_values(session, scope, [dict(key=k, value=solution_properties._written(v), raw=True, scope=scope) for k, v in values.items()])
    return values


def fit(parent, scope, prop):
    from su2flow_ui.view.setup.materials.property_fit_dialog import PropertyFitDialog
    doc = document()
    if doc.pending:
        raise ValueError('Apply pending edits before fitting data.')
    dialog = PropertyFitDialog(parent, doc, scope, prop, transfer.catalog())
    dialog.open()
    return dialog
