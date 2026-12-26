"""Input files that SU2 8.6.0 reads beside its configuration, with one value per argument.

- Python FSI coupling: fsi.cfg (SU2_PY/FSI_tools/FSI_config.py) and the structural file that it names
  (SU2_PY/SU2_Nastran/pysu2_nastran.py, __readConfig). SU2_PY/fsi_computation.py -f fsi.cfg reads both.
- Actuator disk load: ACTDISK_FILENAME (CEulerSolver.cpp 4175-4245).
- Element properties: FEA_FILENAME (CFEASolver.cpp 298-372).
"""
import ast
import io
import math
from pathlib import Path, PurePosixPath

YES = ('YES', 'NO')
# key: (type, allowed values or a rule, text). A key without a default is needed on every run.
COUPLING = {
    'NDIM': (int, (2, 3), 'Dimensions of the fluid mesh.'),
    'RESTART_ITER': (int, 'nonnegative', 'First time step of a restarted run.'),
    'NB_FSI_ITER': (int, 'positive', 'Largest number of coupling iterations in one time step.'),
    'RBF_RADIUS': (float, 'positive', 'Radius of the radial basis functions in m.'),
    'AITKEN_PARAM': (float, 'positive', 'Relaxation factor. The first one if AITKEN_RELAX is DYNAMIC.'),
    'UNST_TIMESTEP': (float, 'positive', 'Time step in s.'),
    'UNST_TIME': (float, 'positive', 'Physical end time in s.'),
    'TIME_TRESHOLD': (int, 'threshold', 'Time step after which the structure may move. -1 couples at once. The solver spells the key this way.'),
    'FSI_TOLERANCE': (float, 'positive', 'Largest displacement residual of a converged coupling, in m.'),
    'CFD_CONFIG_FILE_NAME': (str, 'file', 'Fluid configuration.'),
    'CSD_SOLVER': (str, ('NATIVE',), 'Structural solver.'),
    'CSD_CONFIG_FILE_NAME': (str, 'file', 'Structural input file.'),
    'RESTART_SOL': (str, YES, 'Restart the coupled run.'),
    'MATCHING_MESH': (str, YES, 'Fluid and structure share the nodes of the interface.'),
    'MESH_INTERP_METHOD': (str, ('RBF', 'TPS'), 'Interpolation between meshes that do not match.'),
    'DISP_PRED': (str, ('FIRST_ORDER', 'SECOND_ORDER', 'NONE'), 'Predictor of the displacement.'),
    'AITKEN_RELAX': (str, ('STATIC', 'DYNAMIC', 'NONE'), 'Relaxation of the displacement.'),
    'TIME_MARCHING': (str, YES, 'Time-accurate run.'),
    'IMPOSED_MOTION': (str, YES, 'Use the motions of the structural file instead of the fluid loads. Default NO.'),
    'MAPPING_MODES': (str, YES, 'Write the structural modes on the fluid mesh only. Default NO.')}
SOLID = {
    'NMODES': (int, 'positive', 'Number of structural modes.'),
    'MESH_FILE': (str, 'file', 'Nastran .f06 file with the nodes.'),
    'PUNCH_FILE': (str, 'file', 'Nastran .pch file with the modal matrices.'),
    'MOVING_MARKER': (str, 'word', 'Id of the Nastran SET1 with the interface nodes.'),
    'TIME_MARCHING': (str, YES, 'Time-accurate run.'),
    'RESTART_SOL': (str, YES, 'Restart from the saved modal history.'),
    'RESTART_ITER': (int, 'nonnegative', 'First time step of a restarted run. Needed with RESTART_SOL YES.'),
    'MODAL_DAMPING': (float, 'nonnegative', 'Modal damping as a fraction of the critical damping.'),
    'DELTA_T': (float, 'positive', 'Time step in s. Equal to UNST_TIMESTEP.'),
    'RHO': (float, 'radius', 'Spectral radius of the generalized alpha method, from 0 to 1.')}
OPTIONAL = {'IMPOSED_MOTION': 'NO', 'MAPPING_MODES': 'NO'}
DICTIONARIES = ('INITIAL_MODES', 'IMPOSED_MODES', 'IMPOSED_PARAMETERS')
MOTIONS = {'SINUSOIDAL': ('BIAS', 'FREQUENCY'), 'BLENDED_STEP': ('K_MAX', 'V_INF', 'L_REF')}
RUN = 'The coupled run starts with python3 fsi_computation.py -f'
LIMIT = 200_000_000             # bytes of a text file that is read as a whole


def _number(value, what, kind=float):
    if type(value) not in (int, float) or not math.isfinite(value) or kind is int and value != int(value):
        raise ValueError(f"{what} needs a {'whole' if kind is int else 'finite'} number.")
    return kind(value)


def _value(key, value, spec):
    """One checked value. SU2 itself takes any text here and then runs something else or stops late."""
    kind, rule, _ = spec
    if kind is not str:
        value = _number(value, key, kind)
        if isinstance(rule, tuple):
            good, text = value in rule, ' or '.join(map(str, rule))
        else:
            good, text = {'positive': (value > 0, 'a positive number'), 'nonnegative': (value >= 0, 'zero or more'),
                          'threshold': (value >= -1, '-1 or more'), 'radius': (0 <= value <= 1, 'a number from 0 to 1')}[rule]
    else:
        good, text = isinstance(value, str), 'text'
        if good and isinstance(rule, tuple):
            good, text = value in rule, ' or '.join(rule)
        elif good and rule == 'file':
            name(value, key)
        elif good:
            good, text = value.isprintable() and value == value.strip() != '', 'one word'
    if not good:
        raise ValueError(f'{key} needs {text}.')
    return value


def name(value, key):
    """The programs open these names relative to the folder that they start in."""
    from .staging import portable
    if not isinstance(value, str) or value != value.strip() or not value.isprintable():
        raise ValueError(f'{key} needs a file name.')
    try:
        return portable(value)
    except ValueError as exc:
        raise ValueError(f'{key} needs a file name relative to the folder of the coupling file, without .. steps.') from exc


def _group(given, table, what):
    if not isinstance(given, dict):
        raise ValueError(f'{what} needs one entry per key.')
    unknown = sorted(set(given)-set(table))
    if unknown:
        raise ValueError(f"{what} has no key {', '.join(map(str, unknown))} in the solver.")
    needed = [k for k in table if k not in given and k not in OPTIONAL and (k != 'RESTART_ITER' or table is COUPLING)]
    if needed:
        raise ValueError(f"{what} needs {', '.join(needed)}.")
    return {k: _value(k, given[k], table[k]) for k in table if k in given}


def _mode(row, count):
    mode = _number(row.get('mode'), 'mode', int)
    if not 0 <= mode < count:
        raise ValueError(f'mode {mode} does not exist. NMODES is {count} and the first mode is 0.')
    return mode


def setup(coupling, solid, initial_modes, imposed_motions):
    """Checked values of both files. Raises for everything that the two SU2 programs refuse or misread."""
    coupling, solid = _group(coupling, COUPLING, 'The coupling file'), _group(solid, SOLID, 'The structural file')
    given = {**OPTIONAL, **coupling}
    if given['IMPOSED_MOTION'] == 'YES' and (given['AITKEN_RELAX'] != 'STATIC' or given['AITKEN_PARAM'] != 1):
        raise ValueError('With IMPOSED_MOTION YES, set AITKEN_RELAX to STATIC and AITKEN_PARAM to 1.')
    if given['RESTART_SOL'] == 'YES' and given['TIME_TRESHOLD'] != -1:
        raise ValueError('With RESTART_SOL YES, set TIME_TRESHOLD to -1.')
    for key in ('RESTART_SOL', 'TIME_MARCHING'):
        if given[key] != solid[key]:
            raise ValueError(f'{key} must be the same in both files.')
    if given['UNST_TIMESTEP'] != solid['DELTA_T'] and given['TIME_MARCHING'] == 'YES':
        raise ValueError('DELTA_T of the structural file must equal UNST_TIMESTEP of the coupling file.')
    if solid['RESTART_SOL'] == 'YES' and solid.get('RESTART_ITER') != given['RESTART_ITER']:
        raise ValueError('With RESTART_SOL YES, RESTART_ITER must be the same in both files.')
    count, initial, motions = solid['NMODES'], {}, []
    for row in _rows(initial_modes, 'initial_modes', {'mode', 'amplitude'}):
        mode = _mode(row, count)
        if mode in initial:
            raise ValueError(f'initial_modes has mode {mode} twice.')
        initial[mode] = _number(row['amplitude'], 'amplitude')
    for row in imposed_motions if isinstance(imposed_motions, list) else _rows(imposed_motions, 'imposed_motions', ()):
        kind = row.get('type') if isinstance(row, dict) else None
        if kind not in MOTIONS:
            raise ValueError(f"An imposed motion needs type {' or '.join(MOTIONS)}.")
        wanted = ('AMPLITUDE', 'TIME_START', *MOTIONS[kind])
        values = {k: v for k, v in row.items() if k not in ('mode', 'type')}
        if set(values)-{'TIME_STOP'} != set(wanted):
            raise ValueError(f"A {kind} motion needs {', '.join(wanted)} and may have TIME_STOP.")
        values = {k: _number(values[k], k) for k in (*wanted, 'TIME_STOP') if k in values}
        if kind == 'BLENDED_STEP' and not all(values[k] > 0 for k in MOTIONS[kind]):
            raise ValueError('K_MAX, V_INF and L_REF must be positive. The solver divides by them.')
        motions.append(dict(mode=_mode(row, count), type=kind, **values))
    if given['IMPOSED_MOTION'] == 'YES' and not motions:
        raise ValueError('With IMPOSED_MOTION YES, supply at least one imposed motion.')
    if motions and given['IMPOSED_MOTION'] != 'YES':
        raise ValueError('The solver ignores imposed motions while IMPOSED_MOTION is NO. Set it to YES or remove them.')
    return coupling, solid, initial, motions


def _rows(value, what, keys):
    if not isinstance(value, list) or not all(isinstance(r, dict) and set(r) == set(keys) for r in value):
        raise ValueError(f'{what} needs a list of rows'+(f" with {' and '.join(sorted(keys))}." if keys else '.'))
    return value


def _lines(values):
    return [f'{k}= {v!r}' if isinstance(v, float) else f'{k}= {v}' for k, v in values.items()]


def coupling_text(coupling):
    return '\n'.join(['% Coupling of a fluid and a structure for fsi_computation.py, SU2 8.6.0', *_lines(coupling)])+'\n'


def solid_text(solid, initial, motions):
    kinds, parameters = {}, {}
    for row in motions:
        kinds.setdefault(row['mode'], []).append(row['type'])
        parameters.setdefault(row['mode'], []).append({k: v for k, v in row.items() if k not in ('mode', 'type')})
    # SU2 looks INITIAL_MODES up on every run, so it is written even when it is empty.
    rest = {'INITIAL_MODES': initial, **({'IMPOSED_MODES': kinds, 'IMPOSED_PARAMETERS': parameters} if motions else {})}
    return '\n'.join(['% Structural input for pysu2_nastran.py, SU2 8.6.0', *_lines(solid), *_lines(rest)])+'\n'


def parse(text, table, what):
    """The values of one file, split as both SU2 programs split it. Python terms are read as data and never run."""
    values, notes = {}, []
    for number, line in enumerate(text.splitlines(), 1):
        if '=' not in line or line[0] == '%':
            continue
        key, value = (part.strip() for part in line.split('=', 1))
        if key in values:
            notes.append(f'{what} / line {number} / {key} is set again. The solver uses the last value.')
        try:
            if key in table:
                values[key] = table[key][0](value)
            elif table is SOLID and key in DICTIONARIES:
                values[key] = ast.literal_eval(value)
                if not isinstance(values[key], dict):
                    raise ValueError
            elif table is SOLID:
                raise ValueError(f'{what} / line {number} / the solver stops on the unknown key {key}.')
            else:
                notes.append(f'{what} / line {number} / the solver ignores the unknown key {key}.')
        except (SyntaxError, ValueError, TypeError, MemoryError, RecursionError) as exc:
            if 'the solver stops' in str(exc):
                raise
            raise ValueError(f'{what} / line {number} / {key} has no valid value.') from exc
    return values, notes


def motion_rows(values):
    """INITIAL_MODES, IMPOSED_MODES and IMPOSED_PARAMETERS as rows with one value per entry."""
    initial = [dict(mode=k, amplitude=v) for k, v in values.get('INITIAL_MODES', {}).items()]
    motions, settings = [], values.get('IMPOSED_PARAMETERS', {})
    for mode, kinds in values.get('IMPOSED_MODES', {}).items():
        rows = settings.get(mode)
        if not isinstance(kinds, (list, tuple)) or not isinstance(rows, (list, tuple)) or len(rows) < len(kinds) \
                or not all(isinstance(r, dict) for r in rows):
            raise ValueError(f'IMPOSED_PARAMETERS needs one group of values for each motion of mode {mode}.')
        motions += [dict(mode=mode, type=kind, **row) for kind, row in zip(kinds, rows)]
    return initial, motions


def text_file(path):
    if path.stat().st_size > LIMIT:
        raise ValueError(f'{path.name} is too large for a text input.')
    try:
        return path.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValueError(f'{path.name} is not a text file.') from exc


def coupling_files(path):
    """[(name, use)] that a coupling file needs beside it, or None when the file is no coupling file."""
    path = Path(path)
    if path.suffix.lower() != '.cfg' or path.stat().st_size > 1_000_000:
        return None
    try:
        values, _ = parse(text_file(path), COUPLING, path.name)
    except ValueError:
        return None
    if 'CSD_CONFIG_FILE_NAME' not in values or 'CFD_CONFIG_FILE_NAME' not in values:
        return None
    found = [(name(values['CFD_CONFIG_FILE_NAME'], 'CFD_CONFIG_FILE_NAME'), 'fluid configuration'),
             (name(values['CSD_CONFIG_FILE_NAME'], 'CSD_CONFIG_FILE_NAME'), 'structural input')]
    solid = path.parent/found[1][0]
    if solid.is_file():
        inner, _ = parse(text_file(solid), SOLID, solid.name)
        found += [(name(inner[k], k), use) for k, use in (('MESH_FILE', 'Nastran nodes'), ('PUNCH_FILE', 'Nastran modes')) if k in inner]
    return found


def follow(report, source, configs):
    """Add what a coupling file among the additional files needs. The open case is its fluid configuration."""
    for item in [n for n, reasons in report['inputs'].items() if 'additional input' in reasons]:
        path = source/item
        needed = coupling_files(path) if path.is_file() and path.resolve().is_relative_to(source) else None
        if not needed:
            continue
        folder = PurePosixPath(item).parent
        if folder != PurePosixPath('.'):
            raise ValueError(f'{item} must lie in the case folder itself. The fluid mesh and the structural files are found from there.')
        fluid = needed[0][0]
        if fluid not in configs:
            if fluid in report['inputs']:
                del report['inputs'][fluid]
            configs[fluid] = configs['case.cfg']
            report['configs'].append(fluid)
        for other, use in needed[1:]:
            report['inputs'].setdefault(other, []).append(f'{item} / {use}')
        report['warnings'].append(f'{item} / {fluid} in the package is the open case. {RUN} {item} in the package folder and needs an '
                                  'SU2 build with the Python wrapper. run_su2.py runs the fluid only.')


# ------------------------------------------------------------------ actuator disk
def disk_text(disks):
    lines = ['# Actuator disk load for SU2 8.6.0. ADV_RATIO= Vinf/(n D). Reference force rho n^2 D^4, reference power rho n^3 D^5.']
    if not isinstance(disks, list) or not disks:
        raise ValueError('Supply at least one disk.')
    taken = set()
    wanted = {'inlet', 'outlet', 'center', 'axis', 'radius', 'advance_ratio', 'stations'}
    for disk in _rows(disks, 'disks', wanted):
        for side in ('inlet', 'outlet'):
            tag = disk[side]
            if not isinstance(tag, str) or not tag or any(c.isspace() for c in tag) or not tag.isprintable():
                raise ValueError(f'{side} needs one boundary name without spaces.')
            if tag in taken:
                raise ValueError(f'Boundary {tag} is used twice.')
            taken.add(tag)
        where = f"{disk['inlet']} / "
        points = {}
        for key in ('center', 'axis'):
            if not isinstance(disk[key], dict) or set(disk[key]) != set('xyz'):
                raise ValueError(f'{where}{key} needs x, y and z.')
            points[key] = [_number(disk[key][a], f'{where}{key} {a}') for a in 'xyz']
        if abs(math.hypot(*points['axis'])-1) > 1e-6:
            raise ValueError(f'{where}axis needs a vector of length one. The solver uses it as it is.')
        radius, ratio = (_number(disk[k], where+k) for k in ('radius', 'advance_ratio'))
        if radius <= 0 or ratio <= 0:
            raise ValueError(f'{where}radius and advance_ratio must be positive.')
        stations = _rows(disk['stations'], where+'stations', {'r', 'dct', 'dcp', 'dcr'})
        if len(stations) < 2:
            raise ValueError(f'{where}Supply at least two radial stations. The solver interpolates between them.')
        rows = [[_number(s[k], f'{where}station {i} {k}') for k in ('r', 'dct', 'dcp', 'dcr')] for i, s in enumerate(stations, 1)]
        if any(b[0] <= a[0] for a, b in zip(rows, rows[1:])) or rows[0][0] < 0:
            raise ValueError(f'{where}r must start at zero or more and increase from station to station.')
        lines += [f"MARKER_ACTDISK= {disk['inlet']} {disk['outlet']}", *(f"{k.upper()}= {' '.join(map(repr, v))}" for k, v in points.items()),
                  f'RADIUS= {radius!r}', f'ADV_RATIO= {ratio!r}', f'NROW= {len(rows)}', '# rs=r/R    dCT/drs    dCP/drs    dCR/drs',
                  *(' '.join(map(repr, row)) for row in rows)]
    return '\n'.join(lines)+'\n'


def disks_of(text):
    """Every disk of a file, read as SU2 reads it."""
    from .config_rules_files import _Lines, _count, _numbers, _tagged
    lines, result = _Lines(io.BytesIO(text.encode('utf-8'))), []
    while (line := lines.get()) is not None:
        if 'MARKER_ACTDISK=' not in line:
            continue
        names = line[15:].split()[:2]
        if len(names) < 2:
            raise ValueError(f'Line {lines.number} must read MARKER_ACTDISK= inlet outlet, separated by spaces.')

        def read(tag, count):
            values = _numbers(_tagged(lines, tag), count)
            if values is None:
                raise ValueError(f'Line {lines.number} must start with {tag} and {count} number(s).')
            return values
        center, axis, (radius,), (ratio,) = read('CENTER=', 3), read('AXIS=', 3), read('RADIUS=', 1), read('ADV_RATIO=', 1)
        count = _count(_tagged(lines, 'NROW='))
        lines.need('the column header')
        rows = [_numbers(lines.need(f'row {i+1} of {count}'), 4) for i in range(count)]
        if count < 1 or None in rows:
            raise ValueError(f'{names[0]} needs NROW= rows with four numbers each: r/R, dCT, dCP, dCR.')
        result.append(dict(inlet=names[0], outlet=names[1], center=dict(zip('xyz', center)), axis=dict(zip('xyz', axis)),
                           radius=radius, advance_ratio=ratio, stations=[dict(zip(('r', 'dct', 'dcp', 'dcr'), r)) for r in rows]))
    if not result:
        raise ValueError('The file has no MARKER_ACTDISK= line.')
    return result


# ------------------------------------------------------------------ element properties
# FEA_ADVANCED_MODE reads five columns, TOPOLOGY_OPTIMIZATION six. The last one is a real number.
COLUMNS = {2: ('element', 'property'), 5: ('element', 'model', 'property', 'electric', 'region'),
           6: ('element', 'model', 'property', 'electric', 'region', 'density')}
LISTS = '; or '.join(', '.join(c) for c in COLUMNS.values())


def element_text(rows, count=None):
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise ValueError('Supply one row for each element.')
    names = next((c for c in COLUMNS.values() if set(rows[0]) == set(c)), None)
    if names is None or any(set(r) != set(names) for r in rows):
        raise ValueError(f'Every row needs the same columns: {LISTS}.')
    data = [[_number(r[n], f'row {i} {n}', float if n == 'density' else int) for n in names] for i, r in enumerate(rows, 1)]
    wrong = next((i for i, r in enumerate(data) if r[0] != i), None)
    if wrong is not None:
        raise ValueError(f'Row {wrong+1} must be element {wrong}. The solver skips the index and takes the rows in mesh order.')
    if any(v < 0 for r in data for v in r):
        raise ValueError('Property numbers start at 0 and a density cannot be negative.')
    if count is not None and count != len(data):
        raise ValueError(f'The mesh has {count} elements and the list has {len(data)} rows.')
    titles = {'element': 'INDEX', 'property': 'MPROP', 'model': 'MMODEL', 'electric': 'EPROP', 'region': 'DV', 'density': 'DENSITY'}
    return '\n'.join(['\t'.join(titles[n] for n in names), *('\t'.join(map(repr, r)) for r in data)])+'\n'


def elements_of(text):
    """Rows of the file. The number of columns follows from the first data line."""
    lines = text.splitlines()[1:]
    while lines and not lines[-1].strip():
        lines.pop()
    width = len(lines[0].split()) if lines else 0
    if width not in COLUMNS:
        raise ValueError('The file needs a title line, then one row per element: '+LISTS+'.')
    rows = []
    for i, line in enumerate(lines, 2):
        words = line.split()
        try:
            if len(words) != width or not all(w.isascii() and w.isdigit() for w in words[:5]):
                raise ValueError
            rows.append(dict(zip(COLUMNS[width], [*map(int, words[:5]), *(_number(float(w), 'density') for w in words[5:])])))
        except ValueError as exc:
            raise ValueError(f"Line {i} needs {width} values: {', '.join(COLUMNS[width])}.") from exc
    return rows


# ------------------------------------------------------------------ commands
def commands(window):
    from .setup_ops import contract, mesh_zones, result, session_of, check_scope
    from .user_materials import inside, project_root
    text, number = dict(type='string'), dict(type='number')
    free = dict(type='object')

    def many(properties):
        return dict(type='array', items=dict(type='object', properties=properties))

    def source(path, suffixes):
        found = inside(window, path, existing=True, suffixes=suffixes)
        return found, text_file(found)

    def publish(pairs):
        """All files or none, and never over an existing file."""
        made = []
        try:
            for target, content in pairs:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('x', encoding='utf-8', newline='\n') as stream:
                    made.append(target)
                    stream.write(content)
        except OSError as exc:
            for target in made:
                target.unlink(missing_ok=True)
            raise ValueError('A file with this name exists. Choose another name.' if isinstance(exc, FileExistsError)
                             else f'The file could not be written: {exc.strerror or "unknown error"}.') from exc
        return [target.relative_to(project_root(window)).as_posix() for target, _ in pairs]

    def fsi_read(path):
        found, content = source(path, ('.cfg',))
        coupling, notes = parse(content, COUPLING, found.name)
        solid, initial, motions, files = {}, [], [], []
        for key, use in (('CFD_CONFIG_FILE_NAME', 'fluid configuration'), ('CSD_CONFIG_FILE_NAME', 'structural input')):
            if key in coupling:
                files.append(dict(name=name(coupling[key], key), use=use))
        inner = found.parent/files[-1]['name'] if 'CSD_CONFIG_FILE_NAME' in coupling else None
        if inner is not None and inner.is_file():
            values, more = parse(text_file(inner), SOLID, inner.name)
            notes += more
            initial, motions = motion_rows(values)
            solid = {k: v for k, v in values.items() if k not in DICTIONARIES}
            files += [dict(name=name(solid[k], k), use=use) for k, use in (('MESH_FILE', 'Nastran nodes'), ('PUNCH_FILE', 'Nastran modes'))
                      if k in solid]
        for row in files:
            row['found'] = (found.parent/row['name']).is_file()
        errors = [f"{found.name} / {row['name']} is missing ({row['use']})." for row in files if not row['found']]
        try:
            setup(coupling, solid, initial, motions)
        except ValueError as exc:
            errors.append(str(exc))
        return dict(path=path, coupling=coupling, solid=solid, initial_modes=initial, imposed_motions=motions,
                    files=files, errors=errors, notes=notes)

    def fsi_write(path, coupling, solid, initial_modes, imposed_motions=None):
        target = inside(window, path, existing=False, suffixes=('.cfg',))
        checked = setup(coupling, solid, initial_modes, imposed_motions or [])
        coupling, solid, initial, motions = checked
        folder = PurePosixPath(path.replace('\\', '/')).parent
        other = inside(window, (folder/coupling['CSD_CONFIG_FILE_NAME']).as_posix(), existing=False)
        if other == target:
            raise ValueError('CSD_CONFIG_FILE_NAME must differ from the coupling file.')
        written = publish([(target, coupling_text(coupling)), (other, solid_text(solid, initial, motions))])
        absent = [n for n in (coupling['CFD_CONFIG_FILE_NAME'], solid['MESH_FILE'], solid['PUNCH_FILE']) if not (target.parent/n).is_file()]
        return dict(files=written, missing=absent, notes=[f'{RUN} {target.name} in the folder of the file. SU2Flow does not start it.'])

    def disk_read(path):
        return dict(path=path, disks=disks_of(source(path, ())[1]))

    def disk_write(path, disks):
        target = inside(window, path, existing=False, suffixes=('.dat', '.txt'))
        content = disk_text(disks)
        # CEulerSolver.cpp: the node search uses station iEl-1, which does not exist below the first station.
        notes = [f"{d['inlet']} / the solver has no load for mesh nodes nearer to the center than r = {d['stations'][0]['r']:g}. "
                 'Leave a hub hole of this size in the disk or start at 0.' for d in disks if d['stations'][0]['r'] > 0]
        notes += [f"{d['inlet']} / Mesh nodes beyond r = {d['stations'][-1]['r']:g} get no load."
                  for d in disks if d['stations'][-1]['r'] < 1]
        return dict(files=publish([(target, content)]), disks=len(disks), notes=notes)

    def element_read(path):
        rows = elements_of(source(path, ())[1])
        return dict(path=path, columns=list(rows[0]), count=len(rows), rows=rows)

    def element_write(path, rows, scope='master'):
        session = session_of(window)
        check_scope(session, scope)
        target = inside(window, path, existing=False, suffixes=('.dat', '.txt'))
        zones = mesh_zones(window, scope)
        count = len(zones[0].elements) if len(zones) == 1 else None
        content = element_text(rows, count)
        case = session.case
        width = 6 if case.get('TOPOLOGY_OPTIMIZATION', scope).value else 5 if case.get('FEA_ADVANCED_MODE', scope).value else 2
        if len(rows[0]) != width:
            raise ValueError(f"This case reads these columns: {', '.join(COLUMNS[width])}.")
        return dict(files=publish([(target, content)]), count=len(rows), checked_with_mesh=count is not None)

    file = dict(type='string', nullable=False)
    names = dict(type='array', items=text)

    def table(spec):
        return dict(type='object', nullable=False, description=' '.join(
            f"{k}: {t}{' ('+', '.join(map(str, r))+')' if isinstance(r, tuple) else ''}" for k, (_, r, t) in spec.items()))
    modes = many(dict(mode=number, amplitude=number))
    disks = many(dict(inlet=text, outlet=text, center=free, axis=free, radius=number, advance_ratio=number,
                      stations=many(dict(r=number, dct=number, dcp=number, dcr=number))))
    cells = many({n: number for n in COLUMNS[6]})
    return {
        'inputs.fsi.read': contract(fsi_read, result(
            'Values of both files, the files that they name, and what the solver would refuse.', path=text, coupling=free, solid=free,
            initial_modes=modes, imposed_motions=dict(type='array', items=free), files=many(dict(name=text, use=text, found=dict(type='boolean'))),
            errors=names, notes=names), path=dict(file, description='Coupling file in the project folder, such as fsi.cfg.')),
        'inputs.fsi.write': contract(fsi_write, result('The new files and the named files that are still missing.', files=names, missing=names, notes=names),
            path=dict(file, description='New coupling file in the project folder, such as fsi.cfg. The structural file is written beside it.'),
            coupling=table(COUPLING), solid=table(SOLID),
            initial_modes=dict(type='array', nullable=False, schema=modes, description='Start amplitude per mode: mode from 0, and amplitude.'),
            imposed_motions=dict(type='array', nullable=True, schema=dict(type='array', items=free),
                description='Motions for IMPOSED_MOTION YES: mode, type, AMPLITUDE and TIME_START in s, optional TIME_STOP in s. SINUSOIDAL also takes '
                            'BIAS and FREQUENCY in Hz. BLENDED_STEP also takes K_MAX, V_INF in m/s and L_REF in m.')),
        'inputs.actuator_disk.read': contract(disk_read, result('Every disk of the file.', path=text, disks=disks),
            path=dict(file, description='Actuator disk file in the project folder.')),
        'inputs.actuator_disk.write': contract(disk_write, result('The new file.', files=names, disks=number, notes=names),
            path=dict(file, description='New actuator disk file in the project folder, ending in .dat or .txt.'),
            disks=dict(type='array', nullable=False, schema=disks,
                description='Per disk: inlet and outlet boundary, center and axis with x, y and z, radius in mesh units, advance_ratio, and stations '
                            'with r (r/R), dct, dcp and dcr.')),
        'inputs.element_properties.read': contract(element_read, result('One row per element.', path=text, columns=names, count=number, rows=cells),
            path=dict(file, description='Element property file in the project folder.')),
        'inputs.element_properties.write': contract(element_write, result('The new file.', files=names, count=number, checked_with_mesh=dict(type='boolean')),
            path=dict(file, description='New element property file in the project folder, ending in .dat or .txt.'),
            rows=dict(type='array', nullable=False, schema=cells,
                description='One row per element in mesh order, from element 0. Columns: '+LISTS+'. The case decides which list applies.'),
            scope=dict(type='string', nullable=False, description='Existing configuration scope: master or a zone name.')),
    }


FILE_ONLY = frozenset({'inputs.fsi.read', 'inputs.fsi.write', 'inputs.actuator_disk.read', 'inputs.actuator_disk.write',
                       'inputs.element_properties.read'})
