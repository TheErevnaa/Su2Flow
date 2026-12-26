"""Chemistry commands for SU2 8.6.0: inlet profile files, species diffusion, reference states, Cantera, tables and NEMO gas."""
from functools import wraps
from inspect import signature

from . import chemistry_inputs as chemistry, reference_states, species_profiles as profiles, species_transport as transport
from .setup_ops import check_scope, confirmed, mesh_zones, session_of
from .user_materials import inside

# These read a file or the library, never the open configuration, so pending edits do not matter to them.
FILE_ONLY = frozenset({'materials.species_diffusion.convert', 'materials.reference_state.evaluate',
                       'materials.reference_state.convert', 'models.cantera.read_mechanism'})

TEXT, NUMBER, FLAG = {'type': 'string'}, {'type': 'number'}, {'type': 'boolean'}
FREE = {'type': 'object'}


def obj(**properties):
    return dict(type='object', properties=properties)


def many(item):
    return dict(type='array', items=item)


def arg(kind, description, nullable=False, **extra):
    return dict(type=kind, nullable=nullable, description=description, **extra)


SCOPE = arg('string', 'Existing configuration scope: master or a zone name.')
CONFIRM = arg('boolean', 'Set true to change the configuration. Undo restores it in one step.', required_for_action=True)
PROFILE = arg('string', 'Profile file in the project folder, such as inlet.dat. The solver opens .dat names only.')
SPECIES = arg('string', 'Id of a gas in the material library that has NASA-9 data, such as N2.')
END = 'reference is formation_298, sensible_298, sensible_0K or zero_at for enthalpy, and third_law or zero_at for entropy. ' \
      'zero_at also takes temperature in K, and pressure in Pa for entropy.'
CHANGED = obj(scope=TEXT, changed=many(TEXT), notes=many(TEXT))


def commands(window):
    ops = {}

    def command(name, result, /, **contract):
        def add(fn):
            if set(signature(fn).parameters) != set(contract):
                raise RuntimeError(f'{name}: the argument contract does not match its signature.')

            @wraps(fn)
            def call(*args, **kwargs):
                signature(fn).bind(*args, **kwargs)
                try:
                    return fn(*args, **kwargs)
                except OSError as exc:
                    raise ValueError(f'The file could not be used: {exc.strerror or "unknown error"}.') from exc
            call._su2_contract, call._su2_result = contract, result
            ops[name] = call
            return call
        return add

    def scoped(scope):
        session = session_of(window)
        check_scope(session, scope)
        return session, session.case

    def profile_setup(scope):
        session, case = scoped(scope)
        zones = mesh_zones(window, scope)
        if len(zones) != 1:
            raise ValueError('Choose one zone scope. Each zone reads its own profile file.')
        return session, case, zones[0], profiles.layouts(case, scope, zones[0].ndime)

    def profile_path(path, existing):
        if not isinstance(path, str) or not path.endswith('.dat') or any(c.isspace() for c in path):
            raise ValueError('Use a name that ends with .dat and has no spaces. The solver replaces other endings with .dat.')
        return inside(window, path, existing=existing)

    def checked(path, case, scope, zone, items):
        try:
            text = profile_path(path, True).read_text(encoding='utf-8')
        except UnicodeDecodeError as exc:
            raise ValueError('The profile is not a text file.') from exc
        return profiles.check(items, profiles.parse(text), zone.ndime, zone, case.get('INLET_MATCHING_TOLERANCE', scope).value)

    def composition_notes(case, scope, items):
        missing = profiles.missing_rows(case, scope, [r.marker for r in items])
        return [f"Add MARKER_INLET_SPECIES values for {', '.join(missing)}. The solver reads that list for every inlet even with a "
                'profile, and reads outside it otherwise (CConfig.cpp 9715).'] if missing else []

    # ------------------------------------------------------------------ inlet profiles
    @command('inputs.inlet_profile.layout',
             obj(scope=TEXT, opened=TEXT, dimensions=NUMBER, tolerance=NUMBER, notes=many(TEXT),
                 inlets=many(obj(marker=TEXT, type=TEXT, nodes=NUMBER, columns=many(obj(name=TEXT, unit=TEXT, rule=TEXT))))), scope=SCOPE)
    def layout(scope='master'):
        _, case, zone, items = profile_setup(scope)
        return dict(scope=scope, opened=profiles.opened_name(case, scope), dimensions=zone.ndime,
                    tolerance=float(case.get('INLET_MATCHING_TOLERANCE', scope).value),
                    notes=profiles.notes(case, scope)+composition_notes(case, scope, items),
                    inlets=[dict(marker=r.marker, type=r.kind, nodes=len(profiles.nodes_of(zone, r.marker)[0]),
                                 columns=[c._asdict() for c in r.columns]) for r in items])

    CHECKED = many(obj(marker=TEXT, rows=NUMBER, nodes=NUMBER, largest_distance=NUMBER, ranges=FREE))

    @command('inputs.inlet_profile.check', obj(path=TEXT, scope=TEXT, inlets=CHECKED, notes=many(TEXT)), path=PROFILE, scope=SCOPE)
    def check(path, scope='master'):
        _, case, zone, items = profile_setup(scope)
        return dict(path=path, scope=scope, inlets=checked(path, case, scope, zone, items),
                    notes=profiles.notes(case, scope)+composition_notes(case, scope, items))

    @command('inputs.inlet_profile.write', obj(path=TEXT, scope=TEXT, inlets=CHECKED, notes=many(TEXT)), path=PROFILE,
             values=arg('object', 'Per inlet marker, one entry per column of inputs.inlet_profile.layout: a number, or a formula in '
                                  'x, y and z in mesh units. Every inlet and column is required. Or give an inlet only the entry rows: '
                                  'a list with COORD-X, COORD-Y, COORD-Z in 3D and every column per row, for tabulated data.'), scope=SCOPE)
    def write(path, values, scope='master'):
        _, case, zone, items = profile_setup(scope)
        target = profile_path(path, False)
        data = profiles.sample(items, values, zone.ndime, zone)
        text = profiles.text_of(items, data, zone.ndime)
        report = profiles.check(items, profiles.parse(text), zone.ndime, zone, case.get('INLET_MATCHING_TOLERANCE', scope).value)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open('x', encoding='utf-8', newline='\n') as stream:
                stream.write(text)
        except FileExistsError as exc:
            raise ValueError(f'{path} exists. Choose another name.') from exc
        return dict(path=path, scope=scope, inlets=report, notes=profiles.notes(case, scope)+composition_notes(case, scope, items))

    @command('inputs.inlet_profile.use', CHANGED, path=PROFILE, scope=SCOPE, confirm=CONFIRM)
    def use(path, scope='master', confirm=False):
        confirmed(confirm)
        session, case, zone, items = profile_setup(scope)
        checked(path, case, scope, zone, items)
        missing = composition_notes(case, scope, items)
        if missing:
            raise ValueError(missing[0])
        rows = [dict(key='INLET_FILENAME', value=profiles.configured_name(case, scope, path), raw=True, scope=scope),
                dict(key='SPECIFIED_INLET_PROFILE', value='YES', raw=True, scope=scope)]
        session.apply_checked_fields(rows, None)
        return dict(scope=scope, changed=[r['key'] for r in rows], notes=profiles.notes(session.case, scope))

    # ------------------------------------------------------------------ species properties
    @command('materials.species_diffusion.convert',
             obj(diffusivity=NUMBER, schmidt={'type': ['number', 'null']}, lewis={'type': ['number', 'null']}),
             quantity=arg('string', 'What value is.', choices=['diffusivity', 'schmidt', 'lewis']),
             value=arg('number', 'Diffusivity in m²/s, or the dimensionless number.'),
             density=arg('number', 'Gas density in kg/m³ at the condition of the value.'),
             viscosity=arg('number', 'Dynamic viscosity in Pa s. Needed for a Schmidt number.', True),
             conductivity=arg('number', 'Thermal conductivity in W/(m K). Needed for a Lewis number.', True),
             heat_capacity=arg('number', 'Heat capacity in J/(kg K). Needed for a Lewis number.', True))
    def diffusion_convert(quantity, value, density, viscosity=None, conductivity=None, heat_capacity=None):
        return transport.convert(quantity, value, density, viscosity, conductivity, heat_capacity)

    @command('materials.species_diffusion.apply', CHANGED,
             model=arg('string', 'Diffusion model.', choices=list(transport.MODELS)),
             values=arg('array', 'Your values: one diffusivity in m²/s, one Schmidt number, one Lewis number per species with the '
                                 'remaining species last, or an empty list for UNITY_LEWIS.', schema={'items': NUMBER}),
             turbulent=arg('number', 'Turbulent Schmidt number for RANS. Null keeps the present one.', True), scope=SCOPE, confirm=CONFIRM)
    def diffusion_apply(model, values, turbulent=None, scope='master', confirm=False):
        confirmed(confirm)
        session, case = scoped(scope)
        rows, notes = transport.rows(case, scope, model, values, turbulent)
        session.apply_checked_fields(rows, None)
        return dict(scope=scope, changed=[r['key'] for r in rows], notes=notes)

    @command('materials.reference_state.evaluate',
             obj(species=TEXT, temperature=NUMBER, pressure=NUMBER, cp=NUMBER, entropy=NUMBER, enthalpy=FREE, source=TEXT),
             species=SPECIES, temperature=arg('number', 'Temperature in K, inside the published range.'),
             pressure=arg('number', 'Pressure in Pa. It changes the entropy only.'))
    def evaluate(species, temperature, pressure=reference_states.P0):
        return reference_states.evaluate(species, temperature, pressure)

    @command('materials.reference_state.convert', obj(species=TEXT, quantity=TEXT, value=NUMBER, shift=NUMBER, unit=TEXT), species=SPECIES,
             quantity=arg('string', 'What value is.', choices=['enthalpy', 'entropy']),
             value=arg('number', 'Enthalpy in J/kg or entropy in J/(kg K).'),
             source=arg('object', 'Reference of the value. '+END), target=arg('object', 'Wanted reference. '+END))
    def convert(species, quantity, value, source, target):
        return reference_states.convert(species, quantity, value, source, target)

    # ------------------------------------------------------------------ chemistry inputs
    MECHANISM = arg('string', 'Cantera YAML mechanism in the project folder.')

    @command('models.chemistry.review', obj(scope=TEXT, fluid=TEXT, errors=many(TEXT), notes=many(TEXT), reactions=TEXT), scope=SCOPE)
    def review(scope='master'):
        _, case = scoped(scope)
        errors, notes = chemistry.audit(case, scope)
        return dict(scope=scope, fluid=str(case.get('FLUID_MODEL', scope).value), errors=errors, notes=notes, reactions=chemistry.REACTIONS)

    @command('models.cantera.read_mechanism',
             obj(phases=many(obj(name=TEXT, thermo=TEXT, kinetics=TEXT, transport=TEXT, species=many(TEXT), without_transport=many(TEXT))),
                 reactions=NUMBER), path=MECHANISM)
    def read_mechanism(path):
        return chemistry.mechanism(inside(window, path, existing=True))

    @command('models.cantera.apply', CHANGED, path=MECHANISM, phase=arg('string', 'Phase name in the mechanism.'),
             species=arg('array', 'Species to use, in order. The last one is the remainder of the mixture.', schema={'items': TEXT}),
             initial=arg('object', 'Initial mass fraction per species, the last one included. The sum is one.'),
             inlets=arg('object', 'Per inlet marker, the mass fraction per species. Empty without inlets.'),
             combustion=arg('boolean', 'Add the reactions of the mechanism. Needs the spark settings first.'), scope=SCOPE, confirm=CONFIRM)
    def cantera_apply(path, phase, species, initial, inlets, combustion=False, scope='master', confirm=False):
        confirmed(confirm)
        session, case = scoped(scope)
        if not isinstance(path, str) or any(c.isspace() or c in '%(){}[],;|=' for c in path):
            raise ValueError('Use a file name without spaces, brackets or commas.')
        data = chemistry.mechanism(inside(window, path, existing=True))
        rows, notes = chemistry.cantera_rows(case, scope, path, data, phase, species, initial, inlets, combustion)
        session.apply_checked_fields(rows, None)
        return dict(scope=scope, changed=[r['key'] for r in rows], notes=notes)

    @command('models.flamelet.check_table',
             obj(path=TEXT, scope=TEXT, version=TEXT, dimensions=NUMBER, levels=many(NUMBER), counts=FREE, variables=many(TEXT), ranges=FREE,
                 problems=many(TEXT)), path=arg('string', 'Lookup table (.drg) in the project folder.'), scope=SCOPE)
    def check_table(path, scope='master'):
        _, case = scoped(scope)
        found = chemistry.table(inside(window, path, existing=True, suffixes=('.drg',)))
        return dict(found, path=path, scope=scope, problems=chemistry.table_problems(case, scope, found))

    @command('materials.nonequilibrium.set_composition', obj(scope=TEXT, changed=many(TEXT), order=many(TEXT)),
             target=arg('string', 'Which composition to set.', choices=list(chemistry.COMPOSITIONS)),
             fractions=arg('object', 'Mass fraction per species of the gas model. The sum is one.'), scope=SCOPE, confirm=CONFIRM)
    def set_composition(target, fractions, scope='master', confirm=False):
        confirmed(confirm)
        session, case = scoped(scope)
        row, order = chemistry.composition_row(case, scope, target, fractions)
        session.apply_checked_fields([row], None)
        return dict(scope=scope, changed=[row['key']], order=order)

    return ops
