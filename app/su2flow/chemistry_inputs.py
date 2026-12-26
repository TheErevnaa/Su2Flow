"""Chemistry inputs that SU2 8.6.0 accepts: Cantera mechanisms, flamelet tables and NEMO gas models.

References are to the SU2 8.6.0 source. Nothing here adds a coefficient: files are read, never completed.
"""
import math
import re

REACTIONS = ('The solver has no input for reaction rates. FLUID_CANTERA reads a Cantera YAML mechanism, FLUID_FLAMELET a table, '
             'MUTATIONPP a mixture name, and SU2_NONEQ has fixed rates for N2, AIR-5, AIR-7 and ARGON.')
# CSU2TCLib.cpp 66 to 100, 130, 300 and 660
GASES = {'ARGON': ('Ar',), 'N2': ('N2', 'N'), 'AIR-5': ('N2', 'O2', 'NO', 'N', 'O'),
         'AIR-7': ('e-', 'N2', 'O2', 'NO', 'N', 'O', 'NO+')}
COMPOSITIONS = {'freestream': 'GAS_COMPOSITION', 'inlet': 'INLET_GAS_COMPOSITION', 'wall': 'SUPERCATALYTIC_WALL_COMPOSITION'}
CANTERA = dict(FLUID_MODEL='FLUID_CANTERA', INC_DENSITY_MODEL='VARIABLE', KIND_SCALAR_MODEL='SPECIES_TRANSPORT',
               INC_NONDIM='DIMENSIONAL', VISCOSITY_MODEL='CANTERA', CONDUCTIVITY_MODEL='CANTERA', DIFFUSIVITY_MODEL='CANTERA')
TABLE = ('Temperature', 'Cp', 'ViscosityDyn', 'Conductivity', 'DiffusionCoefficient')
PREFERENTIAL = ('Beta_ProgVar', 'Beta_Enth_Thermal', 'Beta_Enth', 'Beta_MixFrac')
NULL = {'NULL', 'Null', 'null', 'ZERO', 'Zero', 'zero'}      # CFluidFlamelet.hpp 101
LIMIT = 16*1024*1024


def names(value):
    return [str(v) for v in value] if isinstance(value, (list, tuple)) else []


def fraction_list(values, label, exact=False):
    if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in values):
        raise ValueError(f'{label} needs mass fractions between zero and one.')
    total = math.fsum(values)
    if exact and abs(total-1) > 1e-10:
        raise ValueError(f'{label} sums to {total:.12g}. The sum must be one within 1e-10.')
    if total > 1+1e-12:
        raise ValueError(f'{label} sums to {total:.12g}, more than one.')
    return [float(v) for v in values]


# ------------------------------------------------------------------ Cantera
def _yaml(path):
    """Text values only. YAML 1.1 would turn the species NO into false."""
    import yaml

    class Loader(yaml.BaseLoader):
        def compose_node(self, parent, index):
            if self.check_event(yaml.AliasEvent):
                raise ValueError('YAML aliases are not accepted in a mechanism.')
            return super().compose_node(parent, index)
    if path.stat().st_size > LIMIT:
        raise ValueError('The mechanism is larger than 16 MB.')
    try:
        return yaml.load(path.read_text(encoding='utf-8-sig'), Loader=Loader)
    except (yaml.YAMLError, UnicodeDecodeError, RecursionError) as exc:
        raise ValueError(f'{path.name} is not a readable YAML file.') from exc


def mechanism(path):
    """Phases and species of a Cantera YAML file. Species of other files are refused, not guessed."""
    if path.suffix.lower() not in ('.yaml', '.yml'):
        raise ValueError(f'{path.suffix or "This file"} is not a Cantera YAML mechanism. {REACTIONS}')
    data = _yaml(path)
    if not isinstance(data, dict) or not isinstance(data.get('phases'), list) or not data['phases']:
        raise ValueError('The file has no Cantera phases. '+REACTIONS)
    records = {}
    for row in data.get('species') if isinstance(data.get('species'), list) else []:
        if not isinstance(row, dict) or not isinstance(row.get('name'), str) or row['name'] in records:
            raise ValueError('Each species of the mechanism needs a name that is used once.')
        records[row['name']] = row
    phases = []
    for row in data['phases']:
        if not isinstance(row, dict) or not isinstance(row.get('name'), str):
            raise ValueError('A phase of the mechanism has no name.')
        listed = row.get('species', 'all')
        if listed == 'all':
            listed = list(records)
        if not isinstance(listed, list) or not all(isinstance(s, str) for s in listed):
            raise ValueError(f"Phase {row['name']} takes species from another section or file. Use a mechanism that lists them itself.")
        unknown = [s for s in listed if s not in records]
        if unknown or not listed:
            raise ValueError(f"Phase {row['name']} names species without data"+(f': {", ".join(unknown[:5])}.' if unknown else '.'))
        phases.append(dict(name=row['name'], thermo=str(row.get('thermo', '')), kinetics=str(row.get('kinetics', '')),
                           transport=str(row.get('transport', '')), species=listed,
                           without_transport=[s for s in listed if not records[s].get('transport')]))
    reactions = data.get('reactions')
    return dict(phases=phases, reactions=len(reactions) if isinstance(reactions, list) else 0)


def phase_of(data, name):
    found = [p for p in data['phases'] if p['name'] == name]
    if len(found) != 1:
        raise ValueError('Choose one of these phases: '+', '.join(p['name'] for p in data['phases'])+'.')
    return found[0]


def cantera_rows(case, scope, file, data, phase, species, initial, inlets, combustion):
    """One transaction for FLUID_CANTERA. species ends with the one SU2 takes as the remainder."""
    from .species_inlets import uniform_inlets

    def value(key):
        return case.get(key, scope).value
    if value('SOLVER') not in ('INC_NAVIER_STOKES', 'INC_RANS'):
        raise ValueError('FLUID_CANTERA needs SOLVER= INC_NAVIER_STOKES or INC_RANS (CConfig.cpp 4461).')
    if value('MATH_PROBLEM') not in (None, 'DIRECT'):
        raise ValueError('FLUID_CANTERA works in direct runs only. The adjoint build has no Cantera.')
    chosen = phase_of(data, phase)
    if not isinstance(species, list) or len(species) < 2 or len(species) > 21 or not all(isinstance(s, str) for s in species):
        raise ValueError('Name 2 to 21 species. The solver transports all but the last, and at most 20 (option_structure.hpp 107).')
    if len(set(species)) != len(species):
        raise ValueError('Name each species once.')
    unknown = [s for s in species if s not in chosen['species']]
    if unknown:
        raise ValueError(f'{unknown[0]} is not in phase {phase}. The solver stops (CFluidCantera.cpp 99).')
    split = [s for s in species if re.search(r'[\s()\[\],{}|;:%=]', s)]
    if split:
        raise ValueError(f'The case settings cannot hold the name {split[0]}. It splits names at brackets and commas.')
    if set(species) & set(chosen['without_transport']):
        raise ValueError('The mechanism has no transport data for '+', '.join(s for s in species if s in chosen['without_transport'])+'.')

    def composition(item, label):
        if not isinstance(item, dict) or set(item) != set(species):
            raise ValueError(f'{label} needs one mass fraction for each of '+', '.join(species)+'.')
        return fraction_list([item[s] for s in species], label, True)[:-1]
    start = composition(initial, 'The initial mixture')
    markers = list(dict.fromkeys(uniform_inlets(case, scope)))
    if not isinstance(inlets, dict) or set(inlets) != set(markers):
        raise ValueError('Supply one composition for each of these inlets: '+(', '.join(markers) or 'none')+'.')
    if type(combustion) is not bool:
        raise ValueError('combustion is true or false.')
    if combustion and not data['reactions']:
        raise ValueError('The mechanism has no reactions of its own.')
    if combustion and (value('FLAME_INIT_METHOD') != 'SPARK' or not case.is_set('SPARK_INIT', scope)):
        raise ValueError('Combustion needs FLAME_INIT_METHOD= SPARK and SPARK_INIT. Set the spark first (CConfig.cpp 4453).')
    if value('SPECIES_CLIPPING') and any(len(names(value(k))) != len(start) for k in ('SPECIES_CLIPPING_MIN', 'SPECIES_CLIPPING_MAX')):
        raise ValueError('The species clipping limits have another number of values. Correct or turn off clipping first.')
    walls = value('MARKER_WALL_SPECIES')
    if walls:
        raise ValueError('MARKER_WALL_SPECIES is set. Its values belong to the earlier species. Remove it first.')

    def listing(items):
        return '( '+', '.join(items)+' )'
    number = '{:.17g}'.format
    fields = dict(CANTERA, CANTERA_MECHANISM_FILE=file, CANTERA_PHASE_NAME=phase, CANTERA_SPECIES_NAMES=listing(species),
                  CANTERA_COMBUSTION='YES' if combustion else 'NO', SPECIES_INIT=listing(map(number, start)))
    if re.search(r'[\s()\[\],{}|;:%=]', phase):
        raise ValueError(f'The case settings cannot hold the phase name {phase}.')
    if markers:
        fields['MARKER_INLET_SPECIES'] = listing(
            part for m in markers for part in (m, *map(number, composition(inlets[m], m))))
    dropped = [s for s in chosen['species'] if s not in species]
    notes = ['This needs a build with Cantera (-Denable-cantera=true). It is not checked here.',
             f'{species[-1]} is the remainder of the mixture.']
    if chosen['thermo'] != 'ideal-gas':
        notes.append(f"Phase {phase} uses {chosen['thermo'] or 'unnamed'} thermodynamics, not ideal-gas. The solver does not check this.")
    if dropped:
        notes.append(f'{len(dropped)} species of the phase stay at zero and do not react: '+', '.join(dropped[:12])+('...' if len(dropped) > 12 else '')+'.')
    return [dict(key=k, value=v, raw=True, scope=scope) for k, v in fields.items()], notes


# ------------------------------------------------------------------ flamelet tables
def table(path):
    """Read one .drg table in the order of CFileReaderLUT.cpp and check every count and index."""
    counts, titles, levels, version = {}, [], None, None
    keys = {'[Number of points]': 'points', '[Number of triangles]': 'triangles', '[Number of hull points]': 'hull'}

    def stop(text):
        raise ValueError(f'{path.name} / {text}')

    def whole(line):
        if not re.fullmatch('[0-9]{1,9}', line.strip()) or int(line) < 1:
            stop(f'needs a positive whole number instead of "{line[:40]}".')
        return int(line)
    try:
        with path.open(encoding='utf-8') as stream:
            lines = (line.rstrip(' \n\r\t\f\v') for line in stream)
            lines = (line for line in lines if line)

            def take(what):
                line = next(lines, None)
                if line is None:
                    stop(f'ends before {what}.')
                return line

            def seek(flag):
                while flag not in take(flag):
                    pass
            seek('<Header>')
            n, variables = None, None
            while (line := take('</Header>')) != '</Header>':
                if line == '[Version]':
                    version = take('the version')
                    if version not in ('1.0.1', '1.1.0'):
                        stop(f'has version {version}. The solver reads 1.0.1 (2D) and 1.1.0 (3D).')
                    n = 1 if version == '1.0.1' else n
                elif line == '[Number of table levels]':
                    n = whole(take('the level count'))
                elif line == '[Table levels]':
                    levels = [float(take('a level')) for _ in range(n or stop('gives levels before their count.'))]
                    if any(b <= a for a, b in zip(levels, levels[1:])):
                        stop('needs table levels in ascending order without repeats.')
                elif line in keys:
                    counts[keys[line]] = [whole(take(line)) for _ in range(n or stop('gives counts before the number of levels.'))]
                elif line == '[Number of variables]':
                    variables = whole(take(line))
                elif line == '[Variable names]':
                    for _ in range(variables or stop('names variables before their count.')):
                        name = take('a variable name')
                        titles.append(name[name.find(':')+1:])
            if version is None or set(counts) != set(keys.values()) or not titles:
                stop('has an incomplete header.')
            if version == '1.1.0' and levels is None:
                stop('is a 3D table without table levels.')
            if len(set(titles)) != len(titles):
                stop('names a variable twice.')
            deep = version == '1.1.0'
            limits = [[math.inf, -math.inf] for _ in titles]
            for flag, key, width in (('Data', 'points', len(titles)), ('Connectivity', 'triangles', 3), ('Hull', 'hull', 1)):
                seek(f'<{flag}>')
                for level in range(n):
                    if deep and take('<Level>') != '<Level>':
                        stop(f'needs <Level> in {flag}.')
                    for i in range(counts[key][level]):
                        words = take(f'the end of {flag}').split()
                        if len(words) < width or words[0].startswith('<'):
                            stop(f'{flag} level {level+1} row {i+1} needs {width} values.')
                        if key == 'points':
                            row = [float(w) for w in words[:width]]
                            if not all(map(math.isfinite, row)):
                                stop(f'{flag} row {i+1} has a value that is not finite.')
                            for span, v in zip(limits, row):
                                span[0], span[1] = min(span[0], v), max(span[1], v)
                        elif any(not 1 <= int(w) <= counts['points'][level] for w in words[:width]):
                            stop(f'{flag} row {i+1} points outside the table. Numbers start at one.')
                    if deep and take('</Level>') != '</Level>':
                        stop(f'has more {flag} rows than its header says.')
                if take(f'</{flag}>') != f'</{flag}>':
                    stop(f'has more {flag} rows than its header says.')
    except UnicodeDecodeError as exc:
        raise ValueError(f'{path.name} is not a text table.') from exc
    except ValueError as exc:
        if str(exc).startswith(path.name):
            raise
        raise ValueError(f'{path.name} / holds a value that is not a number.') from exc
    return dict(version=version, dimensions=3 if deep else 2, levels=levels or [], counts=counts, variables=titles,
                ranges=dict(zip(titles, limits)))


def table_variables(case, scope):
    """Names that CFluidFlamelet.cpp 165 to 275 looks up in the table. A missing one stops SU2."""
    def value(key):
        return case.get(key, scope).value
    needed = [*names(value('CONTROLLING_VARIABLE_NAMES')), *TABLE]
    density = {'FLAMELET': 'Density', 'VARIABLE': 'MolarWeightMix'}.get(value('INC_DENSITY_MODEL'))
    needed += [density] if density else []
    needed += [n for key in ('CONTROLLING_VARIABLE_SOURCE_NAMES', 'USER_SOURCE_NAMES', 'LOOKUP_NAMES')
               for n in names(value(key)) if n not in NULL]
    if value('PREFERENTIAL_DIFFUSION'):
        needed += PREFERENTIAL
    return list(dict.fromkeys(needed))


def table_problems(case, scope, found):
    """What the configuration asks of the table and the table lacks (CFluidFlamelet.cpp 165 to 275)."""
    def value(key):
        return case.get(key, scope).value
    controls, sources = names(value('CONTROLLING_VARIABLE_NAMES')), names(value('CONTROLLING_VARIABLE_SOURCE_NAMES'))
    users, passive = names(value('USER_SCALAR_NAMES')), names(value('USER_SOURCE_NAMES'))
    problems = []
    if len(controls) != found['dimensions']:
        problems.append(f"CONTROLLING_VARIABLE_NAMES has {len(controls)} names. This table needs {found['dimensions']}.")
    if len(sources) != len(controls):
        problems.append('CONTROLLING_VARIABLE_SOURCE_NAMES needs one name per controlling variable. Use NULL for none.')
    if len(passive) != 2*len(users):
        problems.append('USER_SOURCE_NAMES needs a production and a consumption name per user scalar.')
    if len(names(value('SPECIES_INIT'))) != len(controls)+len(users):
        problems.append(f'SPECIES_INIT needs {len(controls)+len(users)} values here.')
    if value('INC_DENSITY_MODEL') not in ('FLAMELET', 'VARIABLE'):
        problems.append('INC_DENSITY_MODEL must be VARIABLE or FLAMELET.')
    absent = [n for n in table_variables(case, scope) if n not in found['variables']]
    if absent:
        problems.append('The table has no variable named '+', '.join(absent)+'. Names must match exactly, including spaces.')
    return problems


# ------------------------------------------------------------------ nonequilibrium gas
def composition_row(case, scope, target, fractions):
    """GAS_COMPOSITION and its companions by species name, in the order of the gas model."""
    def value(key):
        return case.get(key, scope).value
    if not str(value('SOLVER')).startswith('NEMO'):
        raise ValueError('This composition belongs to the NEMO solvers.')
    if value('FLUID_MODEL') != 'SU2_NONEQ':
        raise ValueError('Mutation++ sets the species order from its own mixture file, which SU2Flow does not have. '
                         'Enter the values in the order of that file in the fields.')
    order = GASES.get(value('GAS_MODEL'))
    if order is None:
        raise ValueError('SU2_NONEQ has these gas models: '+', '.join(GASES)+'.')
    if target not in COMPOSITIONS:
        raise ValueError('Choose freestream, inlet or wall.')
    if not isinstance(fractions, dict) or set(fractions) != set(order):
        raise ValueError(f"{value('GAS_MODEL')} needs one mass fraction for each of "+', '.join(order)+'.')
    values = fraction_list([fractions[s] for s in order], 'The composition', True)
    return dict(key=COMPOSITIONS[target], value='( '+', '.join(f'{v:.17g}' for v in values)+' )', raw=True, scope=scope), list(order)


# ------------------------------------------------------------------ review of one configuration
def compositions(case, scope='master'):
    """(errors, notes) for the NEMO mass fractions. The run review calls this beside config_rules."""
    def value(key):
        return case.get(key, scope).value
    errors, notes = [], []
    fluid, solver = value('FLUID_MODEL'), value('SOLVER')
    if solver not in ('NEMO_EULER', 'NEMO_NAVIER_STOKES') or fluid not in ('SU2_NONEQ', 'MUTATIONPP'):
        return errors, notes
    # Mutation++ takes the order from its mixture file, so only the counts can be compared.
    order = GASES.get(value('GAS_MODEL')) if fluid == 'SU2_NONEQ' else None
    main = value('GAS_COMPOSITION')
    count = len(order) if order else len(main) if isinstance(main, (list, tuple)) else 0
    used = {'freestream': True, 'inlet': bool(value('MARKER_SUPERSONIC_INLET')),
            # CNEMONSSolver.cpp 521, 727: read on catalytic walls only.
            'wall': solver == 'NEMO_NAVIER_STOKES' and value('SUPERCATALYTIC_WALL') is True and bool(value('CATALYTIC_WALL'))}
    missing = {'freestream': 'Set one mass fraction per species. The solver has no default (CConfig.cpp 1346).',
               'inlet': 'Supersonic NEMO inlets read this composition. The solver has no default (CNEMOEulerSolver.cpp 2172).',
               'wall': 'A supercatalytic wall reads this composition. The solver has no default (CNEMONSSolver.cpp 729).'}
    for target, key in COMPOSITIONS.items():
        if not used[target]:
            continue
        parts = value(key)
        if not isinstance(parts, (list, tuple)) or not parts:
            errors.append(f'{key} / {missing[target]}')
        elif count and len(parts) != count:
            errors.append(f'{key} / Needs {count} mass fractions'+(f' in the order {", ".join(order)}.' if order else '.'))
        else:
            try:
                fraction_list([float(v) for v in parts], 'The composition', True)
            except ValueError as exc:
                # CSU2TCLib.cpp 89, 156, 319 and 686 stop on the freestream sum of the SU2 gas library only.
                (errors if target == 'freestream' and order else notes).append(f'{key} / {exc}')
    return errors, notes


GENERATOR = ('FLUID_MODEL', 'INC_DENSITY_MODEL', 'KIND_SCALAR_MODEL', 'TRANSPORT_COEFF_MODEL', 'GAS_MODEL', 'CANTERA_MECHANISM_FILE',
             'CANTERA_PHASE_NAME', 'DIFFUSIVITY_CONSTANT', 'CONSTANT_LEWIS_NUMBER', 'SPECIES_CLIPPING', 'SPECIES_INIT')


def audit(case, scope='master'):
    """(errors, notes) of the chemistry settings in one scope, gathered from the modules that own each check. Reads no file."""
    from .config_rules import chemistry
    from .species import input_issues
    from .species_inlets import missing_composition
    errors = [f'{d.key} / {d.message}' for d in case.validate(scope) if d.severity == 'error' and d.key in GENERATOR]
    found, notes = chemistry(case, scope)
    issues = [*input_issues(case, scope), missing_composition(case, scope)]
    more, others = compositions(case, scope)
    errors += found+[f'{d.key} / {d.message}' for d in issues if d]+more
    return list(dict.fromkeys(errors)), notes+others
