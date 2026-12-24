"""Bounded, read-only SU2 residual history for the original chart."""
import csv
import hashlib
import json
import math
from pathlib import Path
import re

TAIL_BYTES = 8 * 1024 * 1024
POINTS = 5000


def _table(folder):
    folder = Path(folder)
    manifest = folder / 'manifest.json'
    config = folder / 'case.cfg'
    if (manifest.is_symlink() or config.is_symlink() or manifest.stat().st_size > 4194304
            or config.stat().st_size > 8388608):
        return None
    info = json.loads(manifest.read_text(encoding='utf8'))
    if info['mode'] != 'direct' or info['version'] != '8.6.0':
        return None
    raw = config.read_bytes()
    if hashlib.sha256(raw).hexdigest() != info['sha256']['case.cfg']:
        return None
    values = {}
    for line in raw.decode('utf-8-sig').splitlines():
        key, sep, value = line.partition('%')[0].partition('=')
        if sep:
            values[key.strip()] = value.strip()
    from .output_names import history_name, output_path
    if 'CONFIG_LIST' in values:
        return None
    path = output_path(folder,history_name(values))
    custom = values.get('CUSTOM_OUTPUTS', '').strip("'")
    probes = re.findall(r'(?:^|;)\s*([A-Za-z_]\w*)\s*:\s*Probe\s*\{\s*PRESSURE\s*\}\s*\[', custom)
    return path, values.get('TIME_DOMAIN') == 'YES', probes


def _cells(line):
    return [x.strip() for x in next(csv.reader([line.decode('utf-8-sig')],skipinitialspace=True))]


def _header(stream):
    header = stream.readline(262144)
    if header.strip() == b'VARIABLES = \\':
        header = stream.readline(262144)
    return _cells(header) if header.endswith(b'\n') else None


def missing(folder):
    """Why a run with a history has no residual chart, or ''."""
    try:
        path, transient, _ = _table(folder)
        with path.open('rb') as stream:
            fields = _header(stream)
    except (OSError, ValueError, csv.Error, KeyError, TypeError, StopIteration):
        return ''
    if not fields:
        return ''
    if ('Time_Iter' if transient else 'Inner_Iter') not in fields:
        return 'No chart: HISTORY_OUTPUT of this run has no ITER.'
    return '' if any(name.startswith('rms[') for name in fields) else \
        'No residual chart: HISTORY_OUTPUT of this run has no RMS_RES.'


def _series(path, transient, probes):
    """Keep the most recent inner report per physical step on transient runs."""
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
    axis = 'Time_Iter' if transient else 'Inner_Iter'
    # SU2 repeats a column for each request that matches it (COutput.cpp 1139-1150). Equal ones count as one.
    places = {}
    for i, key in enumerate(fields):
        places.setdefault(key, []).append(i)
    selected = [(at[0], key) for key, at in places.items() if re.fullmatch(r'rms\[[^\]]+\]', key)]
    groups = {
        'Pressure probes': [key for key in probes if key in places],
        'Force coefficients': [key for key in ('CD','CL','CSF','CFx','CFy','CFz')
                               if key in places and key not in probes],
        'Moment coefficients': [key for key in ('CMx','CMy','CMz')
                                if key in places and key not in probes],
    }
    columns = [(places[key][0],key) for group in groups.values() for key in group]
    if axis not in places or not (selected or columns) or len(selected)+len(columns)>128:
        return None
    pos = places[axis][0]
    strict = [places[key] for key in (axis, *(key for _,key in selected)) if len(places[key])>1]
    repeated = {key:places[key] for _,key in columns if len(places[key])>1}
    unequal = set()
    rows = {}
    previous = -1
    for line in block.split(b'\n')[:-1]:
        if not line.strip() or line.lstrip().startswith(b'%'):
            continue
        cells = _cells(line)
        if len(cells) != len(fields):
            return None
        if any(len({cells[i] for i in at})>1 for at in strict):
            return None
        unequal.update(key for key,at in repeated.items() if len({cells[i] for i in at})>1)
        step = int(cells[pos])
        if step < 0 or step < previous or (not transient and step == previous):
            return None
        previous = step
        magnitudes = [10.0**float(cells[i]) for i,_ in selected]
        if any(not math.isfinite(x) or x <= 0 for x in magnitudes):
            return None
        values = [float(cells[i]) for i,_ in columns]
        rows[step] = magnitudes + values
    if not rows:
        return None
    points = list(rows)[-POINTS:]
    data = {key:[rows[x][j] for x in points] for j,(_,key) in enumerate(selected + columns)}
    monitors = {}
    for title,keys in groups.items():
        series = {key:data[key] for key in keys if key not in unequal and all(map(math.isfinite, data[key]))}
        if series:
            monitors[title] = series
    return axis, points, {key:data[key] for _,key in selected}, monitors


def samples(path, transient):
    result = _series(path, transient, ())
    return result[:3] if result and result[2] else None


def read(folder, *, monitors=False):
    try:
        table = _table(folder)
        result = _series(*table) if table else None
        if monitors:
            return result
        return result[:3] if result and result[2] else None
    except (OSError, ValueError, OverflowError, csv.Error, KeyError, TypeError, StopIteration):
        return None

