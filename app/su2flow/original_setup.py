"""Setup commands for models, materials, zones, numerics and page-wide reads.

One SU2 configuration (scope: master or a zone) stands for a region, a cell zone or a material,
because SU2 8.6.0 holds one fluid or solid description per configuration. Every write is one validated edit and
one undo step. References are to the SU2 8.6.0 source.
"""
from copy import copy
import math
import re

from core.su2model.navigation import evaluate_condition
from . import boundary_form as form
from .operating import FLOW, INC, energy
from .original_commands_more import FLAG, NAMES, NOTE, OBJECTS, listing, try_fields
from .setup_ops import CONFIRM, SCOPE, TEXT, check_marker, check_scope, confirmed, contract, result, session_of, zone_keys

# Library reads. They use no configuration, so desktop_api answers them while an edit is pending.
DIRECT = frozenset({'materials.library.search', 'materials.library.entry'})
SOLIDS = {'HEAT_EQUATION': 'thermal', 'ELASTICITY': 'structural'}
DISK = 'MARKER_ACTDISK'
DISK_NUMBERS = ('takeoff_a', 'takeoff_b', 'takeoff_rpm', 'cruise_a', 'cruise_b', 'cruise_rpm')
DISK_KEYS = ('ACTDISK_TYPE', 'ACTDISK_JUMP', 'ACTDISK_DOUBLE_SURFACE', 'ACTDISK_FILENAME', 'ACTDISK_SECONDARY_FLOW',
             'BEM_PROP_FILENAME', 'BEM_PROP_BLADE_ANGLE', 'BEM_FREQ')
# Lists with one entry per transported species, and those that add the remainder species last.
TRANSPORTED = ('SPECIES_INIT', 'SPECIES_CLIPPING_MIN', 'SPECIES_CLIPPING_MAX')
MIXTURE = ('MOLECULAR_WEIGHT', 'SPECIFIC_HEAT_CP', 'MU_CONSTANT', 'MU_REF', 'MU_T_REF', 'SUTHERLAND_CONSTANT',
           'THERMAL_CONDUCTIVITY_CONSTANT', 'PRANDTL_LAM', 'PRANDTL_TURB', 'CONSTANT_LEWIS_NUMBER')
ONE_MATERIAL = ('SU2 8.6.0 describes one fluid per configuration (FLUID_MODEL is a single choice, CConfig.cpp 1286). '
                'Only FLUID_MIXTURE holds several species.')


# ------------------------------------------------------------------- reading
def scoped(window, scope):
    session = session_of(window)
    check_scope(session, scope)
    return session


def unit_text(session, scope, unit):
    if not isinstance(unit, dict):
        return unit or None
    system = 'us' if session.case.get('SYSTEM_MEASUREMENTS', scope).value == 'US' else 'si'
    return unit.get(system) or None


def part_unit(session, scope, part):
    unit = part.unit
    for rule in part.unit_when or ():
        if evaluate_condition(rule['when'], session.case, scope, session.nav.definitions):
            unit = rule['unit']
            break
    return unit_text(session, scope, unit)


def setting(session, key, scope):
    """One setting as the page shows it. unit is null where SU2Flow has no unit for it."""
    item, spec, held = session.nav.item(key), session.schema.get(key), session.field(key, scope)
    row = dict(key=key, label=item.label or spec.label or key, value=held['value'], raw=held['raw'],
               is_set=held['is_set'], default=held['default'], applicable=held['applicable'],
               inherited_from=held['inherited_from'], options=held['options'] or None,
               unit=unit_text(session, scope, spec.unit))
    if 'effective_value' in held:
        row['effective_value'] = held['effective_value']
    if item.parts and not item.repeat and isinstance(held['value'], (list, tuple)):
        row['components'] = [dict(label=p.label, unit=part_unit(session, scope, p), value=v)
                             for p, v in zip(item.parts, held['value'])]
    return row


def groups_of(session, page, panels=None, groups=None):
    return [g for p in session.nav.page(page).panels if panels is None or p.id in panels
            for g in p.groups if groups is None or g.id in groups]


def page(session, scope, name, panels=None, groups=None, extra=()):
    rows = [dict(id=g.id, title=g.title, fields=[setting(session, k, scope) for k in g.keys])
            for g in groups_of(session, name, panels, groups)]
    if extra:
        rows.append(dict(id='related', title='Related settings', fields=[setting(session, k, scope) for k in extra]))
    return dict(scope=scope, page=name, groups=rows)


def keys_of(session, *args):
    return [k for g in groups_of(session, *args) for k in g.keys]


# The Limits of the Numerical Conditions page (native_pages.py). The generator lists them on another page.
LIMITS = ('TEMPERATURE_LIMITS',)


def numerics_keys(session):
    return [*keys_of(session, 'numerical_conditions'), *LIMITS]


# ------------------------------------------------------------------- writing
def edits(values, allowed, scope, what):
    """Edits in the form of fields.apply for {KEY: value}. Unknown or foreign keys are refused."""
    if not isinstance(values, dict) or not values:
        raise ValueError('Supply settings as an object of SU2 keys and values.')
    rows = []
    for key, value in values.items():
        if key not in allowed:
            raise ValueError(f'{key} is not one of the {what}.')
        if value is None:
            raise ValueError(f'{key} needs a value. Use fields.unset to restore a default.')
        if isinstance(value, bool):
            value = 'YES' if value else 'NO'
        rows.append(dict(scope=scope, key=key, value=value, raw=isinstance(value, str)))
    return rows


def write(window, session, fields):
    from .desktop_outputs import apply_outputs
    return apply_outputs(window, session, fields)


def changes(before, after, scope, keys=None):
    """Keys whose own text differs. null means that the configuration does not set the key."""
    def raw(case, key):
        return case.get(key, scope).raw if key in case.keys(scope) else None
    own = dict.fromkeys([*before.keys(scope), *after.keys(scope)])
    rows = [dict(key=k, before=raw(before, k), after=raw(after, k)) for k in own if keys is None or k in keys]
    return [r for r in rows if r['before'] != r['after']]


def attempt(session, change):
    """Run a change on a copy of the document. Returns the copy and the case problems it adds."""
    draft = copy(session)
    draft.undo_stack, draft.redo_stack, draft.events = [], [], []
    draft.active = {k: set(v) for k, v in session.active.items()}
    known = {repr(sorted(i.items(), key=str)) for i in session.validate_case()}
    change(draft)
    return draft, [i for i in draft.validate_case() if repr(sorted(i.items(), key=str)) not in known]


def preview(window, session, fields, scope):
    """Changes and new problems of an edit that is tried on a copy."""
    draft, fresh = attempt(session, lambda d: write(window, d, fields))
    return dict(scope=scope, changes=changes(session.case, draft.case, scope), new_issues=fresh)


def number(value, label, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value) or positive and value <= 0:
        raise ValueError(f'{label} needs one finite {"positive " if positive else ""}number.')
    return float(value)


def joined(values):
    return ', '.join(format(float(v), '.17g') for v in values)


# -------------------------------------------------------------------- models
def summary_row(session, scope):
    case = session.case
    active = session.active[scope]
    def get(key):
        return case.get(key, scope).value if key in active else None
    on, reason = energy(case, scope)
    return dict(scope=scope, solver=case.get('SOLVER', scope).value, algorithm=algorithm(session, scope)['algorithm'],
                time=case.get('TIME_MARCHING', scope).value if case.get('TIME_DOMAIN', scope).value else 'STEADY',
                turbulence=get('KIND_TURB_MODEL'), transition=get('KIND_TRANS_MODEL'),
                hybrid_ransles=get('HYBRID_RANSLES'), energy=on, energy_reason=reason or None,
                fluid=get('FLUID_MODEL'), species=get('KIND_SCALAR_MODEL'), radiation=get('RADIATION_MODEL'),
                structural=SOLIDS.get(case.get('SOLVER', scope).value))


def algorithm(session, scope):
    solver = session.case.get('SOLVER', scope).value
    if solver in INC:
        held = session.case.get('KIND_INCOMP_SYSTEM', scope).value
        return dict(scope=scope, solver=solver, algorithm=str(held).lower(), reason=None,
                    choices=['density_based', 'pressure_based'])
    if solver in FLOW:
        return dict(scope=scope, solver=solver, algorithm='density_based', choices=['density_based'],
                    reason='Compressible flow in SU2 8.6.0 is density based. KIND_INCOMP_SYSTEM acts only in the '
                           'incompressible regime (CConfig.cpp 4269).')
    return dict(scope=scope, solver=solver, algorithm=None, choices=[],
                reason=f'SOLVER = {solver} has no pressure or density based choice.')


def pressure_limits(session, scope):
    """What CConfig.cpp 4269-4286 stops at start-up."""
    get = lambda key: session.case.get(key, scope).value
    found = []
    if (get('MGLEVEL') or 0) > 0:
        found.append(dict(key='MGLEVEL', message='Set 0. The Poisson solver uses one grid (CConfig.cpp 4270).'))
    if get('MATH_PROBLEM') != 'DIRECT':
        found.append(dict(key='MATH_PROBLEM', message='Pressure based flow has no adjoint (CConfig.cpp 4274).'))
    if get('MARKER_PERIODIC'):
        found.append(dict(key='MARKER_PERIODIC', message='Periodic markers are not supported (CConfig.cpp 4277).'))
    if get('KIND_STREAMWISE_PERIODIC') not in (None, 'NONE'):
        found.append(dict(key='KIND_STREAMWISE_PERIODIC',
                          message='Streamwise periodic flow is not supported (CConfig.cpp 4280).'))
    if get('TIME_MARCHING') == 'TIME_STEPPING':
        found.append(dict(key='TIME_MARCHING', message='Use dual time stepping (CConfig.cpp 4285).'))
    return found


def algorithm_plan(window, wanted, scope):
    session = scoped(window, scope)
    now = algorithm(session, scope)
    if wanted not in ('density_based', 'pressure_based'):
        raise ValueError('Choose density_based or pressure_based.')
    if wanted not in now['choices']:
        raise ValueError(now['reason'])
    out = dict(scope=scope, before=now['algorithm'], after=wanted, changes=[], new_issues=[], refused_by_su2=[],
               fields=[])
    if wanted != now['algorithm']:
        out['fields'] = [dict(scope=scope, key='KIND_INCOMP_SYSTEM', value=wanted.upper(), raw=True)]
        out.update(preview(window, session, out['fields'], scope))
    if wanted == 'pressure_based':
        out['refused_by_su2'] = pressure_limits(session, scope)
    return out


def radiation_fields(session, scope, model, absorptivity, scatter_sigma, wall_emissivity, cfl):
    from .radiation import EMISSION, SOLVERS, check_number, markers
    from .wall_radiation import convective, refuse
    case, rows = session.case, []
    if model is not None:
        if model not in ('off', 'p1'):
            raise ValueError('SU2 8.6.0 has only P1 radiation (RADIATION_MODEL is NONE or P1, CConfig.cpp 2910). '
                             'Choose off or p1.')
        if model == 'p1' and case.get('SOLVER', scope).value not in SOLVERS:
            raise ValueError('RADIATION_MODEL P1 requires an incompressible flow solver.')
        rows.append(dict(scope=scope, key='RADIATION_MODEL', value='P1' if model == 'p1' else 'NONE', raw=True))
    given = dict(ABSORPTION_COEFF=absorptivity, SCATTERING_COEFF=scatter_sigma, CFL_NUMBER_RAD=cfl)
    given = {k: check_number(k, number(v, k)) for k, v in given.items() if v is not None}
    on = model == 'p1' or model is None and case.get('RADIATION_MODEL', scope).value == 'P1'
    if (given or wall_emissivity is not None) and not on:
        raise ValueError('These values act only with P1. Set model to p1.')
    rows += [dict(scope=scope, key=k, value=format(v, '.17g'), raw=True) for k, v in given.items()]
    if wall_emissivity is not None:
        if not isinstance(wall_emissivity, dict) or not wall_emissivity:
            raise ValueError('Supply wall_emissivity as an object of marker names and numbers.')
        held = {r.marker: r.values[0] for r in case.get(EMISSION, scope).value or ()}
        walls = convective(case, scope)
        known = set(markers(case)) | {o.id for o in case.objects('Boundary', scope)} | set(held)
        for name, value in wall_emissivity.items():
            if name not in known:
                raise ValueError(f'{name!r} has no boundary condition in this configuration.')
            held[name] = check_number(EMISSION, number(value, f'Emissivity of {name}'))
            refuse(case, scope, name, held[name], name in walls)
        rows.append(dict(scope=scope, key=EMISSION, value=[dict(marker=k, values=[v]) for k, v in held.items()]))
    if not rows:
        raise ValueError('Supply at least one radiation setting.')
    return rows


def radiation_write(session, scope, rows):
    from .radiation import audit
    def check(case):
        errors = audit(case, scope)[0]
        if errors:
            raise ValueError(errors[0])
    session.apply_checked_fields(rows, check)


def species_keys(session):
    return [*keys_of(session, 'models', ('species',)), 'FLUID_MODEL', 'SPECIES_INIT', 'MARKER_INLET_SPECIES']


def species_offered(session, scope):
    rows = [dict(key=k, label=session.nav.item(k).label or session.schema.get(k).label or k,
                 current=session.case.get(k, scope).value, applicable=k in session.active[scope],
                 options=session.options(k, scope))
            for k in ('KIND_SCALAR_MODEL', 'DIFFUSIVITY_MODEL', 'FLUID_MODEL')]
    return dict(scope=scope, offered=rows, note='SU2 8.6.0 has species transport and flamelet scalars '
                '(KIND_SCALAR_MODEL, CConfig.cpp 1220). Cantera and mixtures are choices of FLUID_MODEL.')


def structural_row(session, scope):
    solver = session.case.get('SOLVER', scope).value
    return dict(scope=scope, solver=solver, analysis_type=SOLIDS.get(solver))


def structural_save(window, scope, analysis_type, plane_stress, thermal_expansion, reference_temperature):
    session = scoped(window, scope)
    solver = session.case.get('SOLVER', scope).value
    if solver not in (*SOLIDS, 'NONE'):
        raise ValueError(f'{scope} solves {solver}. Choose a solid zone, or change SOLVER on the General page first.')
    names = {v: k for k, v in SOLIDS.items()}
    if analysis_type is not None and analysis_type not in names:
        raise ValueError('Choose thermal (HEAT_EQUATION) or structural (ELASTICITY).')
    target = names.get(analysis_type, solver)
    extra = {}
    if plane_stress is not None:
        if type(plane_stress) is not bool:
            raise ValueError('plane_stress is true for plane stress or false for plane strain.')
        extra['FORMULATION_ELASTICITY_2D'] = 'PLANE_STRESS' if plane_stress else 'PLANE_STRAIN'
    if thermal_expansion is not None:
        if not isinstance(thermal_expansion, list) or not thermal_expansion:
            raise ValueError('Supply thermal_expansion as a list with one coefficient per material.')
        values = [number(v, 'thermal_expansion') for v in thermal_expansion]
        # CConfig.cpp 5285-5289 stops when the material lists differ in length.
        count = len(session.case.get('ELASTICITY_MODULUS', scope).value or ()) or 1
        if len(values) != count:
            raise ValueError(f'This configuration has {count} elastic material(s). Supply {count} coefficient(s) '
                             '(CConfig.cpp 5285).')
        extra['MATERIAL_THERMAL_EXPANSION_COEFF'] = joined(values)
    if reference_temperature is not None:
        extra['MATERIAL_REFERENCE_TEMPERATURE'] = format(
            number(reference_temperature, 'reference_temperature', True), '.17g')
    if extra and target != 'ELASTICITY':
        raise ValueError('Plane stress and thermal expansion act only in a structural (ELASTICITY) zone.')
    rows = {**({'SOLVER': target} if target != solver else {}), **extra}
    if not rows:
        raise ValueError('Supply at least one setting that changes.')
    before = session.case
    write(window, session, [dict(scope=scope, key=k, value=v, raw=True) for k, v in rows.items()])
    return dict(structural_row(session, scope), changes=changes(before, session.case, scope))


def scalar_names(session, scope):
    """Name of every transported scalar. SU2 gives plain transported species no name, so theirs is null."""
    case = session.case
    get = lambda key: case.get(key, scope).value
    kind = get('KIND_SCALAR_MODEL')
    if kind == 'FLAMELET':
        return [*((str(n), 'controlling_variable') for n in get('CONTROLLING_VARIABLE_NAMES') or ()),
                *((str(n), 'user_scalar') for n in get('USER_SCALAR_NAMES') or ())]
    if kind == 'SPECIES_TRANSPORT':
        count = len(get('SPECIES_INIT') or ())
        named = [str(n) for n in get('CANTERA_SPECIES_NAMES') or ()] if get('FLUID_MODEL') == 'FLUID_CANTERA' else []
        return [(named[i] if len(named) == count + 1 else None, 'species') for i in range(count)]
    return []


def scalars(session, scope):
    initial = session.case.get('SPECIES_INIT', scope).value or ()
    return [dict(index=i, name=n, kind=k, initial=float(initial[i]) if i < len(initial) else None)
            for i, (n, k) in enumerate(scalar_names(session, scope))]


# -------------------------------------------------------------------- inputs
def composition(window, target, scope, flamelet):
    session = scoped(window, scope)
    kind = target.get('kind') if isinstance(target, dict) else None
    if kind == 'section':
        raise ValueError('SU2 8.6.0 sets one initial composition for a configuration (SPECIES_INIT, CConfig.cpp 1502). '
                         'It has no value per section.')
    if kind not in ('boundary', 'initial_values') or set(target) != ({'kind', 'marker'} if kind == 'boundary' else {'kind'}):
        raise ValueError('Use {"kind": "initial_values"} or {"kind": "boundary", "marker": NAME}.')
    case = session.case
    model = case.get('KIND_SCALAR_MODEL', scope).value
    enabled = model == ('FLAMELET' if flamelet else 'SPECIES_TRANSPORT')
    names = [n for n, _ in scalar_names(session, scope)] if enabled else []
    values, listed = [], None
    if enabled:
        if kind == 'initial_values':
            key, held = 'SPECIES_INIT', case.get('SPECIES_INIT', scope).value
        else:
            key = 'MARKER_INLET_SPECIES'
            check_condition(window, session, scope, target['marker'])
            held = next((r.values for r in case.get(key, scope).value or () if r.marker == target['marker']), None)
        listed = held is not None
        values = [float(v) for v in held or ()]
        names += [None] * (len(values) - len(names))
        values += [None] * (len(names) - len(values))
    out = dict(target=dict(target), scope=scope, model=model, enabled=enabled, is_set=bool(listed),
               key=('SPECIES_INIT' if kind == 'initial_values' else 'MARKER_INLET_SPECIES'), names=names, values=values)
    if not flamelet:
        known = bool(values) and None not in values
        out['unit'] = 'mass fraction'
        out['remainder'] = 1 - math.fsum(values) if known else None
    else:
        out['unit'] = None
    return out


def check_condition(window, session, scope, marker):
    if not isinstance(marker, str):
        raise ValueError('Give the marker name as text.')
    if getattr(window, 'su2_geometry', None):
        check_marker(window, scope, marker)
    elif form.condition(session, scope, marker)[1] is None:
        raise ValueError(f'{marker!r} is not a marker of this configuration.')


# ----------------------------------------------------------------- materials
def material_get(session, scope):
    from .user_materials_case import _reviews
    case = session.case
    out = page(session, scope, 'materials')
    out.update(solver=case.get('SOLVER', scope).value, fluid_model=case.get('FLUID_MODEL', scope).value
               if 'FLUID_MODEL' in session.active[scope] else None,
               is_mixture=case.get('FLUID_MODEL', scope).value == 'FLUID_MIXTURE', library_records=_reviews(case, scope))
    return out


def as_list(value):
    return list(value) if isinstance(value, (list, tuple)) else [] if value is None else [value]


def mixture_get(session, scope):
    from .mixture_properties import saved
    case = session.case
    if case.get('FLUID_MODEL', scope).value != 'FLUID_MIXTURE':
        return dict(scope=scope, is_mixture=False, count=0, species=[], models={}, reviewed=None, note=ONE_MATERIAL)
    count = len(case.get('SPECIES_INIT', scope).value or ()) + 1
    keys = [k for k in MIXTURE if k in session.active[scope]]
    lists = {k: as_list(case.get(k, scope).value) for k in keys}
    initial = [float(v) for v in case.get('SPECIES_INIT', scope).value or ()]
    initial.append(1 - math.fsum(initial))
    rows = [dict(index=i, remainder=i == count - 1, initial_mass_fraction=initial[i] if count > 1 else None, properties=[
        dict(key=k, unit=unit_text(session, scope, session.schema.get(k).unit),
             value=float(v[i]) if len(v) == count else None) for k, v in lists.items()]) for i in range(count)]
    review, note = saved(case, scope)
    wrong = [k for k, v in lists.items() if len(v) != count]
    if wrong:
        note = (note + ' ' if note else '') + f'These lists do not hold {count} entries: ' + ', '.join(wrong) + '.'
    return dict(scope=scope, is_mixture=True, count=count, species=rows, reviewed=review, note=note or None,
                models={k: case.get(k, scope).value for k in ('VISCOSITY_MODEL', 'MIXING_VISCOSITY_MODEL',
                        'CONDUCTIVITY_MODEL', 'TURBULENT_CONDUCTIVITY_MODEL', 'DIFFUSIVITY_MODEL')})


def material_models(session, scope):
    """Library transfers that the current settings can take."""
    from . import fluid_models, liquid_properties, solid_materials, transport
    found = [m for m in fluid_models.FIELDS if fluid_models.applicable(session, scope, m)]
    found += [m for m in transport.MODELS if transport.applicable(session, scope, m)]
    if solid_materials.applicable(session, scope):
        found.append('SOLID')
    if solid_materials.structural(session, scope):
        found.append('ELASTICITY')
    if liquid_properties.compatible(session.case, scope):
        found.append('LIQUID')
    if session.case.get('FLUID_MODEL', scope).value == 'INC_IDEAL_GAS_POLY':
        found.append('HEAT_CAPACITY')
    return found


def library_add(session, scope, key, model, tmin, tmax, tolerance, pressure, phase, temperature, confirm):
    confirmed(confirm)
    from . import fluid_models, liquid_properties, materials, solid_materials, transport, user_materials_transfer
    if not isinstance(key, list) or len(key) != 2 or not all(isinstance(k, str) for k in key):
        raise ValueError('Give key as [source, id] from materials.library.search.')
    source, name = key
    if source == 'classic':
        raise ValueError('Entries of the classic list have no temperature range to review. Choose a library '
                         'entry, or write single values with materials.material.apply_fit.')
    if source not in ('shipped', 'user'):
        raise ValueError(f'{source!r} is not a material library.')
    usable = user_materials_transfer.available(session, scope) if source == 'user' else material_models(session, scope)
    if model is None and len(usable) == 1:
        model = usable[0]
    if model not in usable:
        raise ValueError(('Choose model. ' if model is None else f'The case does not use {model} in SI units. ')
                         + 'It can take: ' + (', '.join(usable) or 'no library values') + '.')
    if model in ('SOLID', 'ELASTICITY') and source == 'shipped':
        if (tmin, tmax, pressure, phase, tolerance) != (None,) * 5:
            raise ValueError('A shipped solid takes only temperature in K.')
        found = solid_materials.apply(session, name, temperature, scope, True)
    else:
        for label, value in (('tmin', tmin), ('tmax', tmax)):
            number(value, f'{label} in K', True)
        number(tolerance, 'tolerance')
        if source == 'user':
            found = user_materials_transfer.apply(session, name, model, tmin, tmax, tolerance, phase, pressure, None,
                                                  temperature, False, scope, True)
        else:
            if temperature is not None:
                raise ValueError('Fluid values are matched at the initial or freestream temperature of the case. '
                                 'Leave temperature empty.')
            if model == 'HEAT_CAPACITY':
                if pressure is not None or phase is not None:
                    raise ValueError('The heat capacity fit uses neither pressure nor phase. Leave them empty.')
                found = materials.apply(session, name, tmin, tmax, tolerance, scope, True)
            else:
                number(pressure, 'pressure in Pa', True)
                if model == 'LIQUID':
                    if phase not in (None, 'liquid'):
                        raise ValueError('This transfer describes a liquid.')
                    # Its index lists whole pressures as integers.
                    whole = int(pressure) if float(pressure).is_integer() else pressure
                    found = liquid_properties.apply(session, name, whole, tmin, tmax, tolerance, scope, True)
                else:
                    if phase is None:
                        raise ValueError('Give phase: gas, liquid or supercritical.')
                    if model in fluid_models.FIELDS:
                        found = fluid_models.apply(session, name, phase, pressure, model, tmin, tmax, tolerance,
                                                   scope, True)
                    else:
                        found = transport.apply(session, name, phase, pressure, model, tmin, tmax, tolerance,
                                                scope=scope, confirm=True)
    return dict(scope=scope, key=key, model=model, transfer=found)


def fit_fields(session, scope, prop, fit, coeffs, T_range):
    """SU2 settings of one property fit. Coefficients ascend in temperature, in SI units."""
    case = session.case
    get = lambda key: case.get(key, scope).value
    solver = get('SOLVER')
    if get('SYSTEM_MEASUREMENTS') != 'SI':
        raise ValueError('Fits are in SI units. Set SYSTEM_MEASUREMENTS to SI first.')
    if T_range is not None:
        if not isinstance(T_range, list) or len(T_range) != 2:
            raise ValueError('Give T_range as [low, high] in K.')
        low, high = (number(t, 'T_range', True) for t in T_range)
        if low >= high:
            raise ValueError('T_range must increase.')
    solid = solver in SOLIDS
    if not solid and solver not in FLOW:
        raise ValueError(f'SOLVER = {solver} has no material that a fit can describe.')

    def array(limit):
        if not isinstance(coeffs, list) or not coeffs:
            raise ValueError('Supply coeffs as a list of numbers.')
        values = [number(c, f'Coefficient {i}') for i, c in enumerate(coeffs)]
        if len(values) > limit:
            raise ValueError(f'This form takes {limit} coefficient(s). SU2 8.6.0 polynomials have five '
                             '(N_POLY_COEFFS, option_structure.hpp 284).' if limit > 1 else 'A constant takes one value.')
        return values

    def named(*names):
        if not isinstance(coeffs, dict) or set(coeffs) != set(names):
            raise ValueError('Supply coeffs with ' + ', '.join(names) + '.')
        return [number(coeffs[n], n, n != 'beta') for n in names]

    table = {('rho', 'const'): 'MATERIAL_DENSITY' if solid else 'INC_DENSITY_INIT', ('Cp', 'const'): 'SPECIFIC_HEAT_CP',
             ('mu', 'const'): 'MU_CONSTANT', ('kappa', 'const'): 'THERMAL_CONDUCTIVITY_CONSTANT'}
    if prop not in ('rho', 'Cp', 'mu', 'kappa'):
        raise ValueError('Choose rho, Cp, mu or kappa.')
    if solid and (prop == 'mu' or fit != 'const'):
        raise ValueError('SU2 8.6.0 solids have constant density, heat capacity and conductivity only '
                         '(MATERIAL_DENSITY, CConfig.cpp 2697).')
    if not solid and prop in ('rho', 'Cp') and solver not in INC:
        raise ValueError('Compressible flow takes density from the equation of state and heat capacity from '
                         'GAMMA_VALUE and GAS_CONSTANT. Set those on the Materials page.')
    if prop == 'rho' and not solid and get('INC_DENSITY_MODEL') not in ('CONSTANT', 'BOUSSINESQ') and fit != 'Boussinesq':
        raise ValueError(f"INC_DENSITY_MODEL = {get('INC_DENSITY_MODEL')} computes the density. "
                         'A fitted constant would not be used.')
    choose = {}
    if fit == 'const' and (prop, fit) in table:
        value = array(1)
        number(value[0], prop, True)
        rows = {table[prop, fit]: joined(value)}
        if not solid:
            choose = {'mu': {'VISCOSITY_MODEL': 'CONSTANT_VISCOSITY'},
                      'kappa': {'CONDUCTIVITY_MODEL': 'CONSTANT_CONDUCTIVITY'}}.get(prop, {})
    elif fit == 'polynomial' and prop in ('Cp', 'mu', 'kappa'):
        value = array(5)
        if T_range is None:
            raise ValueError('Give T_range, so that the polynomial can be checked for positive values.')
        for i in range(201):
            t = low + (high - low) * i / 200
            if sum(c * t ** n for n, c in enumerate(value)) <= 0:
                raise ValueError(f'The polynomial is not positive at {t:.6g} K.')
        key = {'Cp': 'CP_POLYCOEFFS', 'mu': 'MU_POLYCOEFFS', 'kappa': 'KT_POLYCOEFFS'}[prop]
        rows = {key: '( ' + joined([*value, *[0.0] * (5 - len(value))]) + ' )'}
        choose = {'Cp': {'FLUID_MODEL': 'INC_IDEAL_GAS_POLY'}, 'mu': {'VISCOSITY_MODEL': 'POLYNOMIAL_VISCOSITY'},
                  'kappa': {'CONDUCTIVITY_MODEL': 'POLYNOMIAL_CONDUCTIVITY'}}[prop]
        if prop == 'Cp' and get('FLUID_MODEL') != 'INC_IDEAL_GAS_POLY':
            raise ValueError('A heat capacity polynomial needs FLUID_MODEL = INC_IDEAL_GAS_POLY. That also changes the '
                             'density model, so choose it on the Materials page first.')
    elif fit == 'Boussinesq' and prop == 'rho' and not solid:
        rho, reference, beta = named('rho0', 'T0', 'beta')
        if get('INC_DENSITY_MODEL') != 'BOUSSINESQ':
            raise ValueError('Set INC_DENSITY_MODEL to BOUSSINESQ first.')
        start = get('INC_TEMPERATURE_INIT')
        if start is None or not math.isclose(float(start), reference, rel_tol=1e-9):
            raise ValueError(f'SU2 measures buoyancy from INC_TEMPERATURE_INIT = {start} K, not T0 = {reference:g} K. '
                             'Make them equal first.')
        rows = {'INC_DENSITY_INIT': joined([rho]), 'THERMAL_EXPANSION_COEFF': joined([beta])}
    elif fit == 'sutherland' and prop == 'mu':
        slope, constant = named('As', 'Ts')
        if T_range is None:
            raise ValueError('Give T_range. SU2 needs a reference temperature, taken at its middle.')
        middle = (low + high) / 2
        # As*sqrt(T)/(1+Ts/T) and SU2's MU_REF form are the same function for any reference temperature.
        rows = {'MU_REF': joined([slope * middle ** 1.5 / (middle + constant)]), 'MU_T_REF': joined([middle]),
                'SUTHERLAND_CONSTANT': joined([constant])}
        choose = {'VISCOSITY_MODEL': 'SUTHERLAND'}
    else:
        raise ValueError(f'SU2 8.6.0 cannot hold a {fit} fit of {prop}. It takes const for all four, polynomial for Cp, '
                         'mu and kappa, Boussinesq for rho and sutherland for mu.')
    for key in rows:
        if len(as_list(get(key))) > 1 and not key.endswith('POLYCOEFFS'):
            raise ValueError(f'{key} holds one value per species. A single fit would replace them all.')
    for key, value in choose.items():
        if get(key) != value and value not in session.options(key, scope):
            raise ValueError(f'{key} cannot be {value} with the current fluid model.')
    choose = {k: v for k, v in choose.items() if get(k) != v}
    return [dict(scope=scope, key=k, value=v, raw=True) for k, v in {**choose, **rows}.items()], list(rows)


def apply_fit(window, scope, prop, fit, coeffs, T_range):
    from .material_review import write_values
    session = scoped(window, scope)
    fields, keys = fit_fields(session, scope, prop, fit, coeffs, T_range)
    draft, fresh = attempt(session, lambda d: write_values(d, scope, fields))
    idle = [k for k in keys if k not in draft.active[scope]]
    if idle:
        raise ValueError(', '.join(idle) + ' would not act with the current models. Nothing was written.')
    before = session.case
    write_values(session, scope, fields)
    return dict(scope=scope, changes=changes(before, session.case, scope), new_issues=fresh)


def drop_material(scope, keys):
    from .user_materials_case import REVIEWS, _drop_review
    def change(case):
        for key in keys:
            case.unset(key, scope)
        for prefix in REVIEWS.values():
            _drop_review(case, scope, prefix)
    return change


def material_removal(session, scope):
    from .user_materials_case import KEYS
    own = set(session.case.keys(scope))
    keys = [k for k in KEYS if k in own]
    if not keys:
        raise ValueError(f'{scope} sets no material value of its own.')
    change = drop_material(scope, keys)
    draft, fresh = attempt(session, lambda d: d.edit('remove material', change))
    rows = []
    for key in keys:
        after = draft.case.get(key, scope)
        rows.append(dict(key=key, before=session.case.get(key, scope).raw, then=after.raw,
                         source='master' if after.inherited_from else 'su2_default'))
    return change, dict(scope=scope, removes=rows, new_issues=fresh, note=(
        'SU2 always has a material. Each setting falls back to Master or to the SU2 default, which describes air '
        '(FLUID_MODEL, CConfig.cpp 1286).'))


def species_removal(session, scope, index):
    """Every list that holds the species, cut in one edit."""
    case = session.case
    get = lambda key: case.get(key, scope).value
    if get('KIND_SCALAR_MODEL') != 'SPECIES_TRANSPORT':
        raise ValueError('Flamelet scalars belong to the lookup table and cannot be removed one by one.'
                         if get('KIND_SCALAR_MODEL') == 'FLAMELET' else 'This configuration transports no species.')
    initial = list(get('SPECIES_INIT') or ())
    count = len(initial)
    if type(index) is not int or not 0 <= index < count:
        raise ValueError(f'Choose index 0 to {count - 1}. The remainder species is not transported and cannot be removed.'
                         if count else 'SPECIES_INIT is not set.')
    if count == 1:
        raise ValueError('This is the last transported species. Set KIND_SCALAR_MODEL to NONE instead.')
    if get('SPECIFIED_INLET_PROFILE'):
        raise ValueError('An inlet profile file holds one column per species. Turn SPECIFIED_INLET_PROFILE off first.')
    linked = (*TRANSPORTED, *MIXTURE, 'MARKER_INLET_SPECIES', 'MARKER_WALL_SPECIES', 'CANTERA_SPECIES_NAMES')
    own = set(case.keys(scope))
    outside = [k for k in linked if case.get(k, scope).is_set and k not in own]
    if outside:
        raise ValueError(', '.join(outside) + ' is set in Master. Remove the species there.')
    shared = [z for z in case.zone_scopes() if scope == 'master' and set(case.keys(z)) & {*linked, 'KIND_SCALAR_MODEL'}]
    if shared:
        raise ValueError(', '.join(shared) + ' sets species lists of its own. Edit the zones one by one.')
    pattern = re.compile(r'SPECIES_?\[?\s*(\d+)', re.I)
    users = [k for k in own if k not in linked and any(int(n) >= index for n in pattern.findall(case.get(k, scope).raw or ''))]
    if users:
        raise ValueError(', '.join(sorted(users)) + f' refers to species {index} or later by number. Edit it first.')
    edited = {}
    def cut(values):
        return [v for i, v in enumerate(values) if i != index]
    for key in TRANSPORTED:
        values = as_list(get(key))
        if key in own and len(values) != count:
            raise ValueError(f'{key} needs {count} entries before one can be removed.')
        if key in own:
            edited[key] = joined(cut(values))
    mixture = get('FLUID_MODEL') in ('FLUID_MIXTURE', 'FLUID_CANTERA')
    for key in (*MIXTURE, 'CANTERA_SPECIES_NAMES'):
        values = as_list(get(key))
        if key not in own or len(values) == 1:
            continue
        if len(values) != count + 1:
            raise ValueError(f'{key} needs {count + 1} entries before one can be removed.')
        edited[key] = joined(cut(values)) if key != 'CANTERA_SPECIES_NAMES' else ', '.join(map(str, cut(values)))
    for key in ('MARKER_INLET_SPECIES', 'MARKER_WALL_SPECIES'):
        if key not in own or not get(key):
            continue
        parts = []
        for record in get(key):
            held = record.values if key == 'MARKER_INLET_SPECIES' else record.species
            if len(held) != count:
                raise ValueError(f'{key} / {record.marker} needs {count} entries before one can be removed.')
            kept = cut(held)
            parts += [record.marker, *(format(float(v), '.17g') for v in kept)] if key == 'MARKER_INLET_SPECIES' else [
                record.marker, *(t for kind, v in kept for t in (kind, format(float(v), '.17g')))]
        edited[key] = '( ' + ', '.join(parts) + ' )'
    fields = [dict(scope=scope, key=k, value=v, raw=True) for k, v in edited.items()]
    name = scalar_names(session, scope)[index][0]
    notes = [f'Its initial mass fraction {float(initial[index]):g} passes to the remainder species, which is not transported.',
             'Restart and solution files of the present species set no longer fit.']
    if mixture:
        notes.append('Library reviews of the mixture become out of date. Review it again.')
    return fields, dict(scope=scope, index=index, name=name, transported_after=count - 1, notes=notes)


# --------------------------------------------------------------------- zones
def disk_records(session, scope):
    rows = []
    for item in session.case.get(DISK, scope).value or ():
        rows.append((item.marker, item.partner, [float(v) for v in item.values]))
    return rows


def disk_get(session, scope):
    case = session.case
    rows = []
    for index, (marker, partner, values) in enumerate(disk_records(session, scope)):
        held = form.condition(session, scope, marker)[1] or {}
        labels = form.boxes(session, scope, DISK, index, [marker, partner, *(format(v, 'g') for v in values)])
        rows.append(dict(marker=marker, partner=partner, bem_cg=held.get('bem_cg'), bem_axis=held.get('bem_axis'),
                         values=[dict(name=n, label=box[0], value=v) for n, box, v in zip(DISK_NUMBERS, labels, values)]))
    return dict(scope=scope, enabled=bool(rows), type=case.get('ACTDISK_TYPE', scope).value, disks=rows,
                settings=[setting(session, k, scope) for k in DISK_KEYS],
                note='An SU2 disk is a pair of markers in the mesh, not a cell zone (MARKER_ACTDISK, CConfig.cpp 1689). '
                     'BLADE_ELEMENT reads its blade table from BEM_PROP_FILENAME.')


def disk_set(window, scope, settings, confirm):
    session = scoped(window, scope)
    allowed = {'marker', 'partner', *DISK_NUMBERS, 'bem_cg', 'bem_axis', *DISK_KEYS}
    if not isinstance(settings, dict) or not isinstance(settings.get('marker'), str):
        raise ValueError('Supply settings with marker, the inlet face of the disk.')
    unknown = set(settings) - allowed
    if unknown:
        raise ValueError(f'{sorted(unknown)[0]} is not a disk setting. Use ' + ', '.join(sorted(allowed)) + '.')
    if 'actuator_disk' not in [k.name for k in form.kinds(session, scope)]:
        raise ValueError('Actuator disks do not act with the current solver.')
    marker = settings['marker']
    held = next((r for r in disk_records(session, scope) if r[0] == marker), None)
    if held is None and any(marker == r[1] for r in disk_records(session, scope)):
        raise ValueError(f'{marker} is the outlet face of a disk. Name its inlet face as marker.')
    partner = settings.get('partner', held[1] if held else None)
    if not isinstance(partner, str) or partner == marker:
        raise ValueError('Supply partner, the outlet face of the disk.')
    if getattr(window, 'su2_geometry', None):
        for name in (marker, partner):
            check_marker(window, scope, name)
    values = {n: number(settings[n], n) for n in DISK_NUMBERS if n in settings}
    missing = [n for n in DISK_NUMBERS if n not in values]
    if held is None and missing:
        raise ValueError('A new disk needs ' + ', '.join(missing) + '. Give 0 for a value the disk type does not use.')
    values['partner'] = partner
    replaced = [n for n in (marker, partner) if (held is None or n not in held[:2])
                and (form.condition(session, scope, n)[1] or {}).get('kind')]
    if replaced:
        if confirm is not True:
            raise ValueError(', '.join(replaced) + ' has another condition. Set confirm to true to replace it.')
    optional = {}
    for name in ('bem_cg', 'bem_axis'):
        if name in settings:
            if not isinstance(settings[name], list) or len(settings[name]) != 6:
                raise ValueError(f'{name} takes six numbers: x, y, z of the inlet face, then of the outlet face.')
            optional[name] = tuple(number(v, name) for v in settings[name])
    keyed = {k: v for k, v in settings.items() if k in DISK_KEYS}
    fields = edits(keyed, DISK_KEYS, scope, 'disk settings') if keyed else []
    before = session.case

    def change(case):
        for row in fields:
            session.write_field(case, row['key'], row['value'], scope, row['raw'])
        for name in replaced:
            form.write(case, scope, name, None)
        form.write(case, scope, marker, 'actuator_disk', values, optional)
        if case.get('ACTDISK_TYPE', scope).value == 'BLADE_ELEMENT':
            view = next(o for o in case.objects('Boundary', scope) if o.id == marker).fields()
            lost = [n for n in ('bem_cg', 'bem_axis') if view.get(n) is None]
            lost += [] if case.is_set('BEM_PROP_FILENAME', scope) else ['BEM_PROP_FILENAME']
            if lost:
                raise ValueError('BLADE_ELEMENT also needs ' + ', '.join(lost) + ' (CConfig.cpp 4011-4026).')
    session.edit('actuator disk ' + marker, change)
    return dict(disk_get(session, scope), changes=changes(before, session.case, scope))


def disk_remove(window, scope, marker, confirm):
    session = scoped(window, scope)
    confirmed(confirm)
    rows = disk_records(session, scope)
    if marker is None and len(rows) == 1:
        marker = rows[0][0]
    found = next((r for r in rows if marker in r[:2]), None)
    if found is None:
        raise ValueError('Name one disk marker: ' + ', '.join(r[0] for r in rows) + '.' if rows
                         else 'This configuration has no actuator disk.')
    if DISK not in session.case.keys(scope):
        raise ValueError('The disk is set in Master. Deactivate it there.')
    before = session.case
    form.apply(session, scope, found[0], None)
    return dict(scope=scope, marker=found[0], partner=found[1], changes=changes(before, session.case, scope),
                note='SU2 has no switch for a disk, so its record was taken out. Undo brings it back. '
                     'Both faces need another condition before a run.')


def zone_list(window):
    from .cgns_sections import items
    session = session_of(window)
    case = session.case
    rows = [dict(scope=s, name=case.zone_filename(s) if s != 'master' else 'master', region=s, is_region=True,
                 solver=case.get('SOLVER', s).value, section_id=None) for s in case.zone_scopes() or ['master']]
    sections = items(window) if getattr(window, 'su2_geometry', None) else []
    rows += [dict(scope='master', name=name, region='master', is_region=False, solver=None, section_id=token)
             for token, name, _ in sections]
    return dict(zones=rows, note='A condition acts on a whole SU2 zone. Named CGNS sections are for selection only.')


def region_numerics(session):
    rows = []
    keys = numerics_keys(session)
    for scope in session.case.zone_scopes() or ['master']:
        own = set(session.case.keys(scope))
        rows.append(dict(scope=scope, solver=session.case.get('SOLVER', scope).value,
                         settings=[setting(session, k, scope) for k in keys if k in own]))
    return dict(regions=rows, note='Only settings that the configuration sets itself. A zone takes the others from Master.')


def region_numerics_set(window, rows):
    session = session_of(window)
    if not isinstance(rows, list) or not rows:
        raise ValueError('Supply rows, each with scope and settings.')
    keys, fields, seen = set(numerics_keys(session)), [], []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'scope', 'settings'}:
            raise ValueError('Each row takes scope and settings.')
        check_scope(session, row['scope'])
        if row['scope'] in seen:
            raise ValueError(f"{row['scope']} is listed twice.")
        seen.append(row['scope'])
        fields += edits(row['settings'], keys, row['scope'], 'numerical settings')
    before = session.case
    write(window, session, fields)
    return dict(regions=[dict(scope=s, changes=changes(before, session.case, s)) for s in seen])


def free_stream(session, scope, values):
    case = session.case
    solver = case.get('SOLVER', scope).value
    if solver not in FLOW:
        raise ValueError(f'SOLVER = {solver} has no free stream.')
    far = [str(getattr(m, 'marker', m)) for m in case.get('MARKER_FAR', scope).value or ()]
    inc = solver in INC
    key = 'INC_VELOCITY_INIT' if inc else 'FREESTREAM_VELOCITY'
    held = [float(v) for v in case.get('INC_VELOCITY_INIT', scope).value] if inc else None
    warning = ''
    if values is not None:
        names = ('x_velocity', 'y_velocity', 'z_velocity')
        if not isinstance(values, dict) or set(values) != set(names):
            raise ValueError('Supply values with ' + ', '.join(names) + ' in m/s or ft/s as the unit system sets.')
        given = [number(values[n], n) for n in names]
        if not inc:
            raise ValueError('Compressible flow starts from MACH_NUMBER, AOA and SIDESLIP_ANGLE. It has no separate '
                             'velocity to compare.')
        if far and any(not math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12) for a, b in zip(given, held)):
            warning = ('These values differ from INC_VELOCITY_INIT. SU2 uses that one velocity for the far field and '
                       'for the start, so writing them changes both.')
    return dict(scope=scope, key=key, velocity=held, unit=unit_text(session, scope, session.schema.get(key).unit),
                far_field_markers=far, warning=warning,
                state=[setting(session, k, scope) for k in (() if inc else ('MACH_NUMBER', 'AOA', 'SIDESLIP_ANGLE'))],
                note='SU2 starts the flow from the free-stream state, so the two cannot differ '
                     '(CIncEulerSolver.cpp 310).' if inc else
                     'SU2 starts compressible flow from its free-stream state and computes that velocity from the '
                     'Mach number (CEulerSolver.cpp 934).')


# ------------------------------------------------------------------- library
def plain_library(call, *args):
    from su2flow_ui.commands.errors import CommandError
    try:
        return call(*args)
    except CommandError as exc:
        raise ValueError(str(exc) or 'The library refused this entry.') from None


def library_search(text='', phase=None, min_grade=None, pcm=False):
    from su2flow_ui.commands.materials.library import search
    if not isinstance(text, str) or type(pcm) is not bool:
        raise ValueError('text is text and pcm is true or false.')
    if phase not in (None, 'liquid', 'gas', 'supercritical', 'solid'):
        raise ValueError('Choose liquid, gas, supercritical or solid.')
    if min_grade not in (None, 'reference', 'good', 'estimated', 'generic'):
        raise ValueError('Choose reference, good, estimated or generic.')
    found = plain_library(search, text, phase, min_grade, False, False, pcm)
    return {k: found[k] for k in ('items', 'groups', 'count', 'total')}


def library_entry(key, fraction=None, window=None, picks=None):
    from su2flow_ui.commands.materials.library import entry
    return plain_library(entry, key, fraction, window, picks)


# ------------------------------------------------------------------ commands
def arg(kind, description, nullable=False, **extra):
    return dict(type=kind, nullable=nullable, description=description, **extra)


PAGE = result('Settings of the page in groups. Each field has key, label, value, raw, is_set, default, applicable, '
              'inherited_from, options and unit. unit is null where none is known.', scope=TEXT, page=TEXT, groups=OBJECTS)
CHANGES = dict(type='array', items=dict(type='object'), description='key with the text before and after. null means not set.')


def commands(window):
    ops = {}

    def add(name, fn, described, /, **arguments):
        ops[name] = contract(fn, described, **arguments)

    def read_page(name, title, *args, extra=(), more=None, **keys):
        def read(scope='master'):
            session = scoped(window, scope)
            out = page(session, scope, *args, extra=extra)
            if more:
                out.update(more(session, scope))
            return out
        add(name, read, dict(PAGE, description=title + ' ' + PAGE['description'], properties={**PAGE['properties'], **keys}),
            scope=SCOPE)

    def energy_state(session, scope):
        on, reason = energy(session.case, scope)
        return dict(energy=on, reason=reason or None)

    def radiation_state(session, scope):
        from .radiation import audit, markers
        errors, notes = audit(session.case, scope)
        return dict(errors=errors, notes=notes, markers=markers(session.case),
                    offered=['off', 'p1'], reason='RADIATION_MODEL is NONE or P1 (CConfig.cpp 2910).')

    read_page('general.settings.get', 'General page.', 'general')
    read_page('initialization.page.get', 'Initialization page.', 'initialization')
    read_page('run_conditions.settings.get', 'Run conditions page.', 'run_conditions')
    read_page('numerics.page.get', 'Numerical conditions page.', 'numerical_conditions', extra=LIMITS)
    read_page('numerics.advanced.get', 'Multigrid, update limits and Newton-Krylov settings.', 'numerical_conditions',
              None, ('cycle', 'smoothing', 'early_exit', 'damping', 'update_limits', 'newton_krylov', 'newton_krylov_param'))
    read_page('numerics.linear_solvers.get', 'Linear solver settings.', 'numerical_conditions', ('linear_solver',))
    read_page('models.energy.get', 'Energy settings, the effective state and why it is fixed.', 'models', ('energy',),
              more=energy_state, energy=FLAG, reason=NOTE)
    read_page('models.turbulence.get', 'Turbulence, transition, wall model and LES settings.', 'models', ('turbulence',))
    read_page('models.structural.get', 'Structural settings and the elastic material.', 'models', ('structural',),
              extra=('SOLVER', 'ELASTICITY_MODULUS', 'POISSON_RATIO', 'MATERIAL_DENSITY', 'MATERIAL_MODEL',
                     'FORMULATION_ELASTICITY_2D', 'MATERIAL_THERMAL_EXPANSION_COEFF', 'MATERIAL_REFERENCE_TEMPERATURE'))
    read_page('models.species_combustion.get', 'Species, flamelet and Cantera settings.', 'models', ('species',),
              extra=('FLUID_MODEL', 'SPECIES_INIT', 'MARKER_INLET_SPECIES'))
    read_page('models.radiation.get', 'P1 radiation settings, wall emissivity and their checks.', 'models', ('radiation',),
              extra=('P1_INITIALIZATION', 'MARKER_EMISSIVITY'), more=radiation_state,
              errors=NAMES, notes=NAMES, markers=dict(type='object'), offered=NAMES, reason=NOTE)
    read_page('cell_zones.condition.get', 'Sources of a whole SU2 zone, with its motion.', 'zone_conditions',
              extra=('GRID_MOVEMENT', 'MOTION_ORIGIN', 'ROTATION_RATE', 'TRANSLATION_RATE'))

    def defaults(scope='master'):
        session = scoped(window, scope)
        rows = [setting(session, k, scope) for k in numerics_keys(session)]
        return dict(scope=scope, defaults=[dict(key=r['key'], label=r['label'], value=r['value'], default=r['default'],
                                                unit=r['unit'], is_set=r['is_set']) for r in rows],
                    would_reset=[r['key'] for r in rows if r['key'] in session.case.keys(scope)])
    add('numerics.page.defaults', defaults, result(
        'SU2 defaults of the page. Nothing is written. Send would_reset to fields.unset to restore them.', scope=TEXT,
        defaults=OBJECTS, would_reset=NAMES), scope=SCOPE)

    add('numerics.region_numerics.get', lambda: region_numerics(session_of(window)), result(
        'Numerical settings that each zone configuration sets itself.', regions=OBJECTS, note=TEXT))
    add('numerics.region_numerics.set', lambda rows: region_numerics_set(window, rows), result(
        'What changed in each configuration, as one undo step.', regions=OBJECTS),
        rows=arg('array', 'One row per configuration: scope and settings, an object of SU2 numerical keys and values.',
                 schema=dict(type='array', minItems=1, items=dict(type='object'))))

    def free(scope='master', values=None):
        return free_stream(scoped(window, scope), scope, values)
    add('initialization.free_stream_velocity.get', free, result(
        'Free-stream and starting velocity. SU2 uses one state for both. warning is empty when nothing differs.',
        scope=TEXT, key=TEXT, velocity=dict(type=['array', 'null'], items=dict(type='number')), unit=NOTE,
        far_field_markers=NAMES, warning=TEXT, state=OBJECTS, note=TEXT), scope=SCOPE,
        values=arg('object', 'x_velocity, y_velocity and z_velocity to compare, in the unit of the answer.', True))

    # models
    def summary(scope=None):
        session = session_of(window)
        if scope is not None:
            check_scope(session, scope)
        return dict(models=[summary_row(session, s) for s in ([scope] if scope else session.case.zone_scopes() or ['master'])])
    add('models.summary', summary, result('Active models of each configuration. null means that the model does not apply.',
                                          models=OBJECTS),
        scope=arg('string', 'Configuration. Omit it for every zone.', True))
    add('models.solver_algorithm.get', lambda scope='master': algorithm(scoped(window, scope), scope), result(
        'Pressure or density based solution, the choices, and why there is only one.', scope=TEXT, solver=TEXT,
        algorithm=NOTE, reason=NOTE, choices=NAMES), scope=SCOPE)
    add('models.solver_algorithm.plan', lambda algorithm, scope='master': algorithm_plan(window, algorithm, scope), result(
        'What the change would write and what SU2 would refuse. Nothing is written. Send fields to fields.apply.',
        scope=TEXT, before=NOTE, after=TEXT, changes=CHANGES, new_issues=OBJECTS, refused_by_su2=OBJECTS, fields=OBJECTS),
        algorithm=arg('string', 'Algorithm to try.', choices=['pressure_based', 'density_based']), scope=SCOPE)

    settings = dict(
        model=arg('string', 'off or p1. Null keeps it. SU2 8.6.0 has no other radiation model.', True, choices=['off', 'p1']),
        absorptivity=arg('number', 'Absorption coefficient ABSORPTION_COEFF in 1/m. Null keeps it.', True),
        scatter_sigma=arg('number', 'Scattering coefficient SCATTERING_COEFF in 1/m. Null keeps it.', True),
        wall_emissivity=arg('object', 'Emissivity from 0 to 1 by marker name. Other markers keep theirs.', True),
        cfl=arg('number', 'CFL_NUMBER_RAD of the radiation solver. Null keeps it.', True), scope=SCOPE)

    def radiation_try(given, scope):
        session = scoped(window, scope)
        from .radiation import audit
        draft, fresh = attempt(session, lambda d: radiation_write(d, scope, radiation_fields(d, scope, *given)))
        return session, draft, fresh, audit(draft.case, scope)[1]

    def radiation_check(model=None, absorptivity=None, scatter_sigma=None, wall_emissivity=None, cfl=None, scope='master'):
        scoped(window, scope)
        try:
            _, _, fresh, notes = radiation_try((model, absorptivity, scatter_sigma, wall_emissivity, cfl), scope)
        except ValueError as exc:
            return dict(ok=False, error=str(exc), new_issues=[], warnings=[])
        return dict(ok=not any(i['severity'] == 'error' for i in fresh), error=None, new_issues=fresh, warnings=notes)
    add('models.radiation.check', radiation_check, result('The checks of models.radiation.save. Nothing is written.',
                                                          ok=FLAG, error=NOTE, new_issues=OBJECTS, warnings=NAMES), **settings)

    def radiation_save(model=None, absorptivity=None, scatter_sigma=None, wall_emissivity=None, cfl=None, scope='master'):
        session = scoped(window, scope)
        before = session.case
        radiation_write(session, scope, radiation_fields(session, scope, model, absorptivity, scatter_sigma,
                                                         wall_emissivity, cfl))
        from .radiation import audit
        return dict(scope=scope, changes=changes(before, session.case, scope), warnings=audit(session.case, scope)[1])
    add('models.radiation.save', radiation_save, result('Radiation settings written as one undo step.', scope=TEXT,
                                                        changes=CHANGES, warnings=NAMES), **settings)

    def radiation_preview(model, scope='master'):
        session, draft, fresh, _ = radiation_try((model, None, None, None, None), scope)
        keys = [*keys_of(session, 'models', ('radiation',)), 'P1_INITIALIZATION', 'MARKER_EMISSIVITY']
        own = draft.case.keys(scope)
        return dict(scope=scope, model=model, new_issues=fresh,
                    text='\n'.join(f'{k}= {draft.case.get(k, scope).raw}' for k in keys if k in own))
    add('models.radiation.preview', radiation_preview, result(
        'Radiation lines of the configuration with this model. Nothing is written.', scope=TEXT, model=TEXT, text=TEXT,
        new_issues=OBJECTS), model=dict(settings['model'], nullable=False), scope=SCOPE)

    values = arg('object', 'SU2 species, flamelet or Cantera keys and their values. The keys are in '
                           'models.species_combustion.get.')

    def species_check(values, scope='master'):
        session = scoped(window, scope)
        return try_fields(window, edits(values, species_keys(session), scope, 'species settings'))
    add('models.species_combustion.check', species_check, result(
        'Whether the values would be accepted. Nothing is written.', valid=FLAG, error=NOTE, key=NOTE, scope=NOTE,
        new_issues=OBJECTS), values=values, scope=SCOPE)

    def species_preview(values, scope='master'):
        session = scoped(window, scope)
        return preview(window, session, edits(values, species_keys(session), scope, 'species settings'), scope)
    add('models.species_combustion.preview', species_preview, result(
        'Text that the values would change. Nothing is written. Use fields.apply to write.', scope=TEXT, changes=CHANGES,
        new_issues=OBJECTS), values=values, scope=SCOPE)
    add('models.species_combustion.offered', lambda scope='master': species_offered(scoped(window, scope), scope), result(
        'Choices that the current solver allows.', scope=TEXT, offered=OBJECTS, note=TEXT), scope=SCOPE)

    region = dict(scope=TEXT, solver=TEXT, analysis_type=NOTE)
    def region_list():
        session = session_of(window)
        return dict(regions=[structural_row(session, s) for s in session.case.zone_scopes() or ['master']])
    add('models.structural_region.list', region_list, result(
        'Every zone with its solver. analysis_type is null for a zone that is not solid.', regions=OBJECTS))

    def region_get(scope='master'):
        session = scoped(window, scope)
        row = structural_row(session, scope)
        keys = ('FORMULATION_ELASTICITY_2D', 'MATERIAL_THERMAL_EXPANSION_COEFF', 'MATERIAL_REFERENCE_TEMPERATURE')
        return dict(row, settings=[setting(session, k, scope) for k in keys] if row['analysis_type'] else [])
    add('models.structural_region.get', region_get, result('Solid analysis of one zone.', settings=OBJECTS, **region),
        scope=SCOPE)

    def region_save(scope='master', analysis_type=None, plane_stress=None, thermal_expansion=None,
                    reference_temperature=None):
        return structural_save(window, scope, analysis_type, plane_stress, thermal_expansion, reference_temperature)
    add('models.structural_region.save', region_save, result(
        'Solid analysis written as one undo step.', changes=CHANGES, **region), scope=SCOPE,
        analysis_type=arg('string', 'thermal writes HEAT_EQUATION, structural writes ELASTICITY. Null keeps it.', True,
                          choices=['thermal', 'structural']),
        plane_stress=arg('boolean', 'True for plane stress, false for plane strain in 2D. Null keeps it.', True),
        thermal_expansion=arg('array', 'One coefficient per elastic material, in 1/K (1/R in US units). 0 turns thermal '
                              'stress off. Null keeps it.', True, schema=dict(type='array', items=dict(type='number'))),
        reference_temperature=arg('number', 'Temperature without thermal stress, in K (R in US units). Null keeps it.', True))

    def user_scalars(scope='master'):
        return dict(scope=scope, scalars=scalars(scoped(window, scope), scope))
    add('models.user_defined_scalars.list', user_scalars, result(
        'Transported scalars in SPECIES_INIT order: index, name, kind and initial. SU2 gives plain species no name, '
        'so theirs is null.', scope=TEXT, scalars=OBJECTS), scope=SCOPE)

    # inputs
    target = arg('object', '{"kind": "initial_values"} or {"kind": "boundary", "marker": NAME}.')
    shape = dict(target=dict(type='object'), scope=TEXT, model=TEXT, enabled=FLAG, is_set=FLAG, key=TEXT,
                 names=dict(type='array', items=NOTE), values=dict(type='array', items=dict(type=['number', 'null'])), unit=NOTE)
    add('inputs.species.get', lambda target, scope='master': composition(window, target, scope, False), result(
        'Transported mass fractions, and the remainder that SU2 gives to the last species.',
        remainder=dict(type=['number', 'null']), **shape), target=target, scope=SCOPE)
    add('inputs.scalars.get', lambda target, scope='master': composition(window, target, scope, True), result(
        'Flamelet controlling variables and user scalars. enabled is false without the flamelet model.', **shape),
        target=target, scope=SCOPE)

    # materials
    add('materials.library.search', library_search, result(
        'Entries of the shipped, classic and user libraries. T_range is in K.', items=OBJECTS, groups=OBJECTS,
        count=dict(type='integer'), total=dict(type='integer')),
        text=arg('string', 'Name, alias, formula or CAS number. Empty for all.'),
        phase=arg('string', 'Phase filter.', True, choices=['liquid', 'gas', 'supercritical', 'solid']),
        min_grade=arg('string', 'Lowest data quality.', True, choices=['reference', 'good', 'estimated', 'generic']),
        pcm=arg('boolean', 'Only materials with melting data.'))
    add('materials.library.entry', library_entry, dict(
        type='object', description='Constants, property models, cautions and references of one entry.'),
        key=arg('array', '[source, id] from materials.library.search.', schema=dict(type='array', items=TEXT)),
        fraction=arg('number', 'Concentration of a solution. Null takes its first.', True),
        window=arg('array', '[low, high] in K over which models are chosen.', True,
                   schema=dict(type='array', items=dict(type='number'))),
        picks=arg('object', 'Model key by phase and category, to choose a model yourself.', True))
    add('materials.material.get', lambda scope='master': material_get(scoped(window, scope), scope), dict(
        PAGE, description='Material of one configuration. ' + PAGE['description'], properties=dict(
            PAGE['properties'], solver=TEXT, fluid_model=NOTE, is_mixture=FLAG, library_records=dict(type='object'))),
        scope=SCOPE)
    add('materials.mixture.get', lambda scope='master': mixture_get(scoped(window, scope), scope), result(
        'Species of FLUID_MIXTURE with the values SU2 reads for each. The remainder species is last.', scope=TEXT,
        is_mixture=FLAG, count=dict(type='integer'), species=OBJECTS, models=dict(type='object'),
        reviewed=dict(type=['object', 'null']), note=NOTE), scope=SCOPE)

    span = dict(
        tmin=arg('number', 'Lowest temperature in K of the reviewed range.', True),
        tmax=arg('number', 'Highest temperature in K of the reviewed range.', True),
        tolerance=arg('number', 'Largest relative error you accept, from 0 to below 1.', True),
        pressure=arg('number', 'Pressure in Pa of the library data.', True),
        phase=arg('string', 'Phase of the library data.', True, choices=['gas', 'liquid', 'supercritical', 'solid']))

    def from_library(key, model=None, tmin=None, tmax=None, tolerance=None, pressure=None, phase=None, temperature=None,
                     scope='master', confirm=False):
        return library_add(scoped(window, scope), scope, key, model, tmin, tmax, tolerance, pressure, phase, temperature,
                           confirm)
    choice = arg('string', 'Library transfer, such as BOUSSINESQ, SUTHERLAND, LIQUID, SOLID or ELASTICITY. Null takes the only one the '
                           'case can use. A refusal lists them.', True)
    warm = arg('number', 'Temperature in K at which solid values are taken.', True)
    added = result('Values written to the configuration as one undo step, with their errors.', scope=TEXT, model=TEXT,
                   key=NAMES, transfer=dict(type='object'))
    add('materials.library.add', from_library, added,
        key=arg('array', '[source, id] from materials.library.search.', schema=dict(type='array', items=TEXT)),
        model=choice, temperature=warm, scope=SCOPE, confirm=CONFIRM, **span)

    def add_names(names, model=None, tmin=None, tmax=None, tolerance=None, pressure=None, phase=None, temperature=None,
                  scope='master', confirm=False):
        session = scoped(window, scope)
        confirmed(confirm)
        if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
            raise ValueError('Supply names as a list of library ids.')
        if session.case.get('FLUID_MODEL', scope).value == 'FLUID_MIXTURE' and session.case.get('SOLVER', scope).value in FLOW:
            if model is not None or temperature is not None:
                raise ValueError('A mixture follows its own models and INC_TEMPERATURE_INIT. Leave model and temperature empty.')
            from .mixture_properties import apply
            found = apply(session, [dict(material=n, phase=phase, pressure=pressure) for n in names], tmin, tmax, tolerance,
                          scope=scope, confirm=True)
            return dict(scope=scope, key=names, model='FLUID_MIXTURE', transfer=found)
        if len(names) > 1:
            raise ValueError(ONE_MATERIAL)
        return dict(library_add(session, scope, ['shipped', names[0]], model, tmin, tmax, tolerance, pressure, phase,
                                temperature, True), key=names)
    add('materials.add', add_names, added,
        names=arg('array', 'Ids of the shipped library. One, or every species of a FLUID_MIXTURE with the remainder last.',
                  schema=dict(type='array', minItems=1, items=TEXT)),
        model=choice, temperature=warm, scope=SCOPE, confirm=CONFIRM, **span)

    def fit(prop, form, coeffs, T_range=None, scope='master'):
        return apply_fit(window, scope, prop, form, coeffs, T_range)
    add('materials.material.apply_fit', fit, result(
        'Fit written as one undo step. A matching viscosity or conductivity model is chosen with it.', scope=TEXT,
        changes=CHANGES, new_issues=OBJECTS),
        prop=arg('string', 'rho in kg/m3, Cp in J/(kg K), mu in Pa s or kappa in W/(m K).', choices=['rho', 'Cp', 'mu', 'kappa']),
        form=arg('string', 'Form of the fit.', choices=['const', 'polynomial', 'Boussinesq', 'sutherland']),
        coeffs=arg('any', 'A list for const and polynomial, lowest power of T in K first. rho0, T0 and beta for Boussinesq. '
                          'As and Ts for sutherland.'),
        T_range=arg('array', '[low, high] in K of the fit. Needed for polynomial and sutherland.', True,
                    schema=dict(type='array', items=dict(type='number'))), scope=SCOPE)

    removal = dict(scope=TEXT, removes=OBJECTS, new_issues=OBJECTS, note=TEXT)

    def remove_plan(scope='master'):
        return material_removal(scoped(window, scope), scope)[1]
    add('materials.remove_plan', remove_plan, result(
        'Material settings that materials.remove would unset, and what then applies. Nothing is written.', **removal),
        scope=SCOPE)

    def remove(scope='master', confirm=False):
        session = scoped(window, scope)
        confirmed(confirm)
        change, plan = material_removal(session, scope)
        session.edit('remove material', change)
        return plan
    add('materials.remove', remove, result('Material settings unset as one undo step.', **removal), scope=SCOPE,
        confirm=CONFIRM)

    index = arg('integer', 'Transported species, counted from 0 in SPECIES_INIT order.')
    gone = dict(scope=TEXT, index=dict(type='integer'), name=NOTE, transported_after=dict(type='integer'), notes=NAMES,
                changes=CHANGES, new_issues=OBJECTS)

    def species_plan(index, scope='master'):
        session = scoped(window, scope)
        fields, plan = species_removal(session, scope, index)
        return {**plan, **preview(window, session, fields, scope)}
    add('materials.species.remove_plan', species_plan, result(
        'Every list that materials.species.remove would shorten. Nothing is written.', **gone), index=index, scope=SCOPE)

    def species_remove(index, scope='master', confirm=False):
        session = scoped(window, scope)
        confirmed(confirm)
        plan = species_plan(index, scope)
        write(window, session, species_removal(session, scope, index)[0])
        return plan
    add('materials.species.remove', species_remove, result(
        'One species taken out of every list as one undo step.', **gone), index=index, scope=SCOPE, confirm=CONFIRM)

    # zones
    add('cell_zones.list', lambda: zone_list(window), result(
        'SU2 zones, then the named CGNS sections of the mesh.', zones=OBJECTS, note=TEXT))

    def condition_set(settings, scope='master'):
        session = scoped(window, scope)
        fields = edits(settings, zone_keys(session), scope, 'zone sources, motion or material settings')
        before = session.case
        write(window, session, fields)
        return dict(scope=scope, changes=changes(before, session.case, scope))
    add('cell_zones.condition.set', condition_set, result('Zone settings written as one undo step.', scope=TEXT,
                                                          changes=CHANGES), scope=SCOPE,
        settings=arg('object', 'SU2 keys of the zone sources, motion and materials with their values. Keys left out stay.'))
    disk = dict(scope=TEXT, enabled=FLAG, type=TEXT, disks=OBJECTS, settings=OBJECTS, note=TEXT)
    add('cell_zones.rotor_disk.get', lambda scope='master': disk_get(scoped(window, scope), scope), result(
        'Actuator disks as pairs of markers. Each value label carries its unit.', **disk), scope=SCOPE)
    add('cell_zones.rotor_disk.set', lambda settings, scope='master', confirm=False: disk_set(window, scope, settings, confirm),
        result('Disk written as one undo step.', changes=CHANGES, **disk),
        settings=arg('object', 'marker (inlet face), partner (outlet face), ' + ', '.join(DISK_NUMBERS) + ', bem_cg, bem_axis '
                     'and the keys ' + ', '.join(DISK_KEYS) + '. Units follow ACTDISK_TYPE and are in cell_zones.rotor_disk.get.'),
        scope=SCOPE, confirm=dict(CONFIRM, description='Set true to replace another condition on these markers.',
                                  required_for_action=False))
    add('cell_zones.rotor_disk.deactivate', lambda marker=None, scope='master', confirm=False: disk_remove(
        window, scope, marker, confirm), result('Disk taken out as one undo step.', scope=TEXT, marker=TEXT, partner=TEXT,
                                                changes=CHANGES, note=TEXT),
        marker=arg('string', 'A face of the disk. Omit it when there is only one disk.', True), scope=SCOPE, confirm=CONFIRM)
    return ops
