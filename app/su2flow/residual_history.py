"""Bounded, read-only SU2 residual history for the original chart: one reader for every kind of run.

A run gives one table. Each zone has its own set of curves with its name in front, and an optimization joins the solver
runs of its designs one after the other. The iteration column only labels the points: where SU2 starts it again or
repeats it, counting goes on, and without it the rows are counted.
"""
import csv
import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path
import re

TAIL_BYTES = 8 * 1024 * 1024
POINTS = 5000
COLUMNS = 128
RESIDUAL = re.compile(r'(rms|bgs|avg)\[[^\]]+\](?:\[(\d+)\])?')
FORCES = {'Force coefficients': ('CD','CL','CSF','CFx','CFy','CFz'), 'Moment coefficients': ('CMx','CMy','CMz')}
CONSOLE = 'console.log'


def _settings(raw):
    values = {}
    for line in raw.decode('utf-8-sig').splitlines():
        key, sep, value = line.partition('%')[0].partition('=')
        if sep:
            values[key.strip()] = value.strip()
    return values


def _checked(folder, info, name):
    """Settings of a file that is still the one the run started with."""
    path = folder/name
    if path.is_symlink() or path.stat().st_size > 8388608:
        raise ValueError(name)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != info['sha256'][name]:
        raise ValueError(name)
    return _settings(raw)


def _run(folder):
    """The mode, the settings and the zones [(name, settings)] of a run."""
    folder = Path(folder)
    manifest = folder/'manifest.json'
    if manifest.is_symlink() or manifest.stat().st_size > 4194304:
        raise ValueError('manifest.json')
    info = json.loads(manifest.read_text(encoding='utf8'))
    if info['version'] != '8.6.0':
        raise ValueError('version')
    values = _checked(folder, info, 'case.cfg')
    zones = []
    for name in re.split(r'[\s,]+', values.get('CONFIG_LIST', '').strip('() ')):
        if name:
            try:
                own = _checked(folder, info, name)
            except (OSError, ValueError, KeyError):
                own = {}
            zones.append((re.sub(r'\.cfg$', '', name.rsplit('/', 1)[-1]), {**values, **own}))
    if len({name for name, _ in zones}) < len(zones):
        zones = [(f'{name} {i+1}', own) for i, (name, own) in enumerate(zones)]
    return folder, info['mode'], values, zones


def _probes(values):
    custom = values.get('CUSTOM_OUTPUTS', '').strip("'")
    return tuple(re.findall(r'(?:^|;)\s*([A-Za-z_]\w*)\s*:\s*Probe\s*\{\s*PRESSURE\s*\}\s*\[', custom))


def _existing(folder, *names):
    from .output_names import output_path
    for name in names:
        try:
            return output_path(folder, name)
        except (OSError, ValueError):
            continue
    return None


def _sources(folder, mode, values, zones):
    """[(zone name or '', file, transient, probes, zoned)] of one solver run, and the names that were looked for."""
    from .output_names import history_name
    transient = values.get('TIME_DOMAIN') == 'YES'
    if not zones:
        name = history_name(values)
        return [('', _existing(folder, name), transient, _probes(values), False)], [name]
    found, names = [], []
    for i, (zone, own) in enumerate(zones):
        # CConfig.hpp 6014-6040: the number of the zone, then the restart step, then the ending.
        plain = history_name(own)
        stem = history_name({k: v for k, v in own.items() if k != 'RESTART_SOL'}).rsplit('.', 1)[0]
        numbered = f'{stem}_{i}{plain[len(stem):]}'
        names.append(numbered)
        found.append((zone, _existing(folder, numbered, plain), transient, _probes(own), True))
    return found, names


def _plain(path, test):
    """The SU2 scripts leave links to meshes and tables that Windows cannot follow."""
    try:
        return not path.is_symlink() and getattr(path, test)()
    except OSError:
        return False


def _designs(folder, values, zones):
    """The solver runs of an optimization in the order of the designs. Direct comes before the gradients."""
    from .output_names import history_name
    name = history_name(values)
    stem, ending = name.rsplit('.', 1)
    transient = values.get('TIME_DOMAIN') == 'YES'
    runs = []
    for design in sorted(p for p in (folder/'DESIGNS').glob('DSN_*') if _plain(p, 'is_dir')):
        steps = [p for p in design.iterdir() if _plain(p, 'is_dir')]
        for step in sorted(steps, key=lambda p: (p.name != 'DIRECT', p.name)):
            tables = []
            for path in sorted(step.glob(f'{Path(stem).name}*.{ending}')):
                if not _plain(path, 'is_file'):
                    continue
                zone = re.search(r'_(\d+)$', path.stem) if zones else None
                at = int(zone[1]) if zone else -1
                tables.append((zones[at][0] if 0 <= at < len(zones) else '', path, transient, _probes(values), bool(zones)))
            if tables:
                runs.append(tables)
    return runs


def _cells(line):
    return [x.strip() for x in next(csv.reader([line.decode('utf-8-sig')],skipinitialspace=True))]


def _header(stream):
    header = stream.readline(262144)
    if header.strip() == b'VARIABLES = \\':
        header = stream.readline(262144)
    return _cells(header) if header.endswith(b'\n') else None


def _table(path):
    """Header and complete rows of the end of a history file."""
    with path.open('rb') as stream:
        fields = _header(stream)
        if fields is None:
            return None
        first = stream.tell()
        size = stream.seek(0, 2)
        stream.seek(max(first, size - TAIL_BYTES))
        if stream.tell() > first:
            stream.readline(TAIL_BYTES)
        block = stream.read(TAIL_BYTES)
    if fields and fields[-1] == '':
        fields.pop()
    rows = []
    for line in block.split(b'\n')[:-1]:
        if line.strip() and not line.lstrip().startswith(b'%'):
            try:
                rows.append(_cells(line))
            except (ValueError, csv.Error, StopIteration):
                continue
    return fields, rows


def _printed(path):
    """The last table with residuals that SU2 has printed on the console."""
    with path.open('rb') as stream:
        block = stream.read(1024*1024)
        size = stream.seek(0, 2)
        if size > len(block):
            stream.seek(max(len(block), size - TAIL_BYTES))
            block += b'\n' + stream.read(TAIL_BYTES)
    fields, rows = None, []
    for line in block.decode('utf-8', 'replace').split('\n')[:-1]:
        line = line.strip()
        if not (line.startswith('|') and line.endswith('|') and len(line) > 1):
            continue
        cells = [x.strip() for x in line[1:-1].split('|')]
        if any(RESIDUAL.fullmatch(x) for x in cells):
            if cells != fields:
                fields, rows = cells, []
        elif fields and len(cells) == len(fields):
            rows.append(cells)
    return (fields, rows) if fields else None


def _number(text):
    try:
        return float(text)
    except ValueError:
        return math.nan


def _magnitude(text):
    try:
        value = 10.0**float(text)
    except (ValueError, OverflowError):
        return math.nan
    return value if math.isfinite(value) and value > 0 else math.nan


@lru_cache(maxsize=16)              # the last runs of an optimization, and a finished run that is read again
def _series(path, transient, probes, zoned, stamp, printed=False, extra=()):
    """(axis, {point: values}, residual columns, monitor columns {title: names}) or None.

    Transient runs and zones keep the last report of each time step or outer iteration."""
    table = _printed(path) if printed else _table(path)
    if table is None:
        return None
    fields, rows = table
    # SU2 repeats a column for each request that matches it (COutput.cpp 1139-1150). Equal ones count as one.
    places = {}
    for i, key in enumerate(fields):
        places.setdefault(key, []).append(i)
    good = [cells for cells in rows if len(cells) == len(fields)]
    unequal = {key for key, at in places.items() if len(at) > 1 and any(len({row[i] for i in at}) > 1 for row in good)}
    held = {kind: [key for key in places if key not in unequal and (m := RESIDUAL.fullmatch(key)) and m[1] == kind]
            for kind in ('rms', 'bgs', 'avg')}
    residuals = held['rms'] or (held['bgs'] or held['avg'] if zoned or printed else [])
    if zoned and printed:                       # one table for all zones: each zone shows what it has
        residuals = held['rms'] + held['bgs'] + held['avg']
    groups = {title: [key for key in names if key in places and key not in unequal and (title == 'Pressure probes' or key not in probes)]
              for title, names in {'Pressure probes': probes, **FORCES}.items()}
    for title, names, starts in extra:              # monitors that the user plots (plot_choice.wanted)
        found = [key for key in places if key not in unequal and (key in names or starts and key.startswith(starts))]
        groups.setdefault(title, []).extend(key for key in found if key not in groups.get(title, ()))
    residuals = residuals[:COLUMNS]
    columns = list(dict.fromkeys(key for group in groups.values() for key in group))
    if not residuals and not columns:
        return None
    axis = next((name for name in ((('Time_Iter',) if transient else ()) + (('Outer_Iter',) if zoned else ())
                                   + (() if transient or zoned else ('Inner_Iter',))) if name in places), None)
    inner = places.get('Inner_Iter', [None])[0] if transient and axis != 'Time_Iter' else None
    label_at = places[axis][0] if axis else places['Cur_Time'][0] if transient and 'Cur_Time' in places else None
    data = {}
    point = offset = 0
    previous = None
    stride = 1
    for cells in good:
        values = [_magnitude(cells[places[key][0]]) for key in residuals] + [_number(cells[places[key][0]]) for key in columns]
        if not any(map(math.isfinite, values)):
            continue
        if axis:
            label = _number(cells[label_at])
            if not (label >= 0 and label == int(label)):
                continue
            label = int(label)
            if previous is not None and label <= previous and not ((transient or zoned) and label == previous):
                offset = point + stride - label         # SU2 counts again from here
            elif previous is not None and label > previous:
                stride = label - previous
            point = label + offset
        else:
            label = cells[label_at] if label_at is not None else None
            if inner is not None and label is None:
                now = _number(cells[inner])
                if previous is not None and now <= previous:
                    point += 1
                label = now
            elif data and not (label is not None and label == previous):
                point += 1
        previous = label
        data[point] = values
    if not data:
        return None
    if len(data) > POINTS:
        data = {x: data[x] for x in list(data)[-POINTS:]}
    names = residuals + columns
    # SU2 writes a Z residual for plane structures too, and never sets it (CElasticityOutput.cpp 112, 171).
    empty = {key for key in residuals if re.search(r'\[(A_)?(DispZ|Uz)(_adj)?\]', key)
             and all(row[names.index(key)] == 1 for row in data.values())}
    curves = {key: {x: row[i] for x, row in data.items()} for i, key in enumerate(names)
              if key not in empty and any(math.isfinite(row[i]) for row in data.values())}
    return (axis or ('Time_Iter' if transient else 'Row'), list(data), {k: curves[k] for k in residuals if k in curves},
            {title: {k: curves[k] for k in keys if k in curves} for title, keys in groups.items()})


def _parse(source, printed=False, extra=()):
    zone, path, transient, probes, zoned = source
    if path is None:
        return None
    try:
        state = path.stat()
        return _series(path, transient, tuple(probes), zoned, (state.st_mtime_ns, state.st_size, TAIL_BYTES, POINTS), printed,
                       tuple(row[1:] for row in extra if row[0] == zone))
    except (OSError, ValueError, csv.Error, StopIteration):
        return None


def _join(tables, start=0):
    """One table from the tables of the zones: {column: {point: value}}, each with the name of its zone in front."""
    axis, points, residuals, groups = None, set(), {}, {}
    for zone, table in tables:
        if table is None:
            continue
        axis = axis or table[0]
        points.update(x + start for x in table[1])
        for target, curves in [(residuals, table[2]), *((groups.setdefault(title, {}), keys) for title, keys in table[3].items())]:
            for key, values in curves.items():
                target[f'{zone} · {key}' if zone else key] = {x + start: y for x, y in values.items()}
    return axis, points, residuals, groups


def _printed_zones(table, zones):
    """The columns of the common console table, given to their zones."""
    if table is None:
        return []
    found = []
    for i, (zone, _) in enumerate(zones):
        own = {re.sub(r'\[\d+\]$', '', k): v for k, v in table[2].items() if RESIDUAL.fullmatch(k)[2] == str(i)}
        kinds = [{k: v for k, v in own.items() if k.startswith(kind)} for kind in ('rms', 'bgs', 'avg')]
        found.append((zone, (table[0], table[1], next(filter(None, kinds), {}), {})))
    return found


@lru_cache(maxsize=4096)
def _extent(sources, _stamps):
    """How many numbers a solver run takes on the common axis."""
    points = _join([(source[0], _parse(source)) for source in sources])[1]
    return max(points)+1 if points else 0


def _stamp(path):
    state = path.stat()
    return state.st_mtime_ns, state.st_size


def _whole(folder, extra=()):
    folder, mode, values, zones = _run(folder)
    if mode == 'optimization':
        whole = None, set(), {}, {}
        runs = _designs(folder, values, zones)
        spans = [_extent(tuple(run), tuple(_stamp(source[1]) for source in run)) for run in runs]
        start, held, kept = sum(spans), 0, []
        for run, span in zip(reversed(runs), reversed(spans)):      # the newest first, until the chart is full
            start -= span
            if held >= POINTS:
                break
            if not span:
                continue
            kept.append(_join([(source[0], _parse(source, extra=extra)) for source in run], start))
            held += len(kept[-1][1])
        for _, points, residuals, groups in reversed(kept):
            whole[1].update(points)
            for key, curve in residuals.items():
                whole[2].setdefault(key, {}).update(curve)
            for title, group in groups.items():
                for key, curve in group.items():
                    whole[3].setdefault(title, {}).setdefault(key, {}).update(curve)
        return 'Solver_Iter', *whole[1:]
    if mode not in ('direct', 'adjoint'):
        return None
    sources, _ = _sources(folder, mode, values, zones)
    result = _join([(source[0], _parse(source, extra=extra)) for source in sources])
    if not result[2]:                       # the console prints residuals that the history does not list
        table = _parse(('', _existing(folder, CONSOLE), sources[0][2], (), bool(zones)), True)
        tables = _printed_zones(table, zones) if zones else [('', table)]
        printed = _join(tables)
        if printed[2]:
            return printed[0], printed[1] | (result[1] if printed[0] == result[0] else set()), printed[2], \
                result[3] if printed[0] == result[0] else {}
    return result


def _output(result):
    axis, points, residuals, groups = result
    points = sorted(points)[-POINTS:]
    if not points or not (residuals or any(groups.values())):
        return None

    def column(curve):
        return [curve.get(x, math.nan) for x in points]
    return (axis, points, {key: column(curve) for key, curve in list(residuals.items())[:COLUMNS]},
            {title: {key: column(curve) for key, curve in keys.items()} for title, keys in groups.items() if keys})


def missing(folder):
    """Why a run has no residual chart, in words, or ''."""
    try:
        if read(folder):
            return ''
        folder, mode, values, zones = _run(folder)
    except FileNotFoundError:
        return ''
    except (OSError, ValueError, KeyError, TypeError):
        return 'No chart: the settings of this run cannot be read, or they were changed after its start.'
    if mode == 'optimization':
        if not _designs(folder, values, zones):
            return 'No curves yet: no design has a history. The curves appear with the first solver run.'
        return 'No curves: the histories of the designs have no residuals. Add RMS_RES to the history fields.'
    if mode not in ('direct', 'adjoint'):
        return 'No chart: this kind of run has no residuals.'
    try:
        sources, names = _sources(folder, mode, values, zones)
    except ValueError as exc:
        return f'No chart: {exc}'
    present = [source[1] for source in sources if source[1] is not None]
    if not present:
        return f"No curves yet: the solver has not written {', '.join(names[:3])}."
    try:
        tables = [_table(path) for path in present]
    except (OSError, ValueError, csv.Error, StopIteration):
        tables = [None]
    if not any(table and table[1] for table in tables):
        return f'No curves yet: {present[0].name} has no complete row.'
    if not any(RESIDUAL.fullmatch(key) for table in tables if table for key in table[0]):
        return 'No residual chart: the history of this run has no residuals. Add RMS_RES to the history fields.'
    return f'No residual chart: no residual in {present[0].name} can be read as a number.'


def samples(path, transient):
    result = _parse(('', Path(path), transient, (), False))
    result = result and _output(_join([('', result)]))
    return result[:3] if result and result[2] else None


def read(folder, *, monitors=False, extra=()):
    try:
        result = _whole(folder, extra)
        result = _output(result) if result else None
    except (OSError, ValueError, OverflowError, csv.Error, KeyError, TypeError, StopIteration):
        return None
    if monitors:
        return result
    return result[:3] if result and result[2] else None
