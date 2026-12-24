"""Time index files: ParaView collections (.pvd) and file series (.series).

SU2 8.6.0 writes neither. ParaView and older SU2 GUIs do. Their time is only a number: some
tools store the iteration there. A time that the solution file records itself is compared, and
with a step the numbers are read as iterations.
"""
from decimal import Decimal
import json
from math import isclose
from pathlib import Path
import re
from typing import NamedTuple

from .partitioned_volume import LIMIT, index_xml, member
from .series import time_key, timeline

SUFFIXES = ('.pvd', '.series')
VOLUMES = ('.vtu', '.pvtu', '.vtk', '.vtm', '.szplt', '.dat', '.cgns')


class Frame(NamedTuple):
    time: str       # number in the index
    paths: tuple    # one path, or one per zone in part order


def _collection(path):
    root = index_xml(path, 'Collection').find('Collection')
    rows = {}
    for item in [] if root is None else root.findall('DataSet'):
        text = item.get('part') or '0'
        if not re.fullmatch(r'[0-9]{1,4}', text):
            raise ValueError(f'{path.name} holds an invalid part number.')
        if item.get('group'):
            raise ValueError(f'{path.name} uses named groups. Their zones cannot be told apart.')
        parts = rows.setdefault(time_key(item.get('timestep', '')), {})
        if int(text) in parts:
            raise ValueError(f'{path.name} lists part {text} twice at {item.get("timestep")}.')
        parts[int(text)] = member(path, item.get('file'), VOLUMES)
    for time, parts in rows.items():
        if sorted(parts) != list(range(len(parts))):
            raise ValueError(f'{path.name} misses a part at {time}.')
    return [(time, tuple(parts[i] for i in range(len(parts)))) for time, parts in rows.items()]


def _file_series(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError(f'{path.name} is no regular index file.')
    try:
        rows = json.loads(path.read_text(encoding='utf-8-sig'))['files']
        return [(time_key(row['time']), (member(path, row['name'], VOLUMES),)) for row in rows]
    except (KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f'{path.name} is not a file series with names and times.') from exc


def read(path):
    """Frames in time order."""
    path = Path(path)
    kind = path.suffix.lower()
    if kind not in SUFFIXES:
        raise ValueError('Choose a .pvd or .series file.')
    rows = timeline(_collection(path) if kind == '.pvd' else _file_series(path))
    if len({len(paths) for _, paths in rows}) != 1:
        raise ValueError(f'{path.name} has a different number of parts at some times.')
    files = [p for _, paths in rows for p in paths]
    if len(set(files)) != len(files):
        raise ValueError(f'{path.name} lists a file twice.')
    return [Frame(time, paths) for time, paths in rows]


def _zones(paths, count, name):
    if len(paths) == 1 and paths[0].suffix.lower() == '.vtm':
        from .external_multiblock import read as index
        zones = index(paths[0]).zones
        paths = tuple(zones[f'zone{i}'] for i in range(len(zones)))
    if len(paths) != count:
        raise ValueError(f'{name} has {len(paths)} zones and the mesh has {count}.')
    return dict(enumerate(paths))


def rows(files, count, step=None):
    """[(seconds text or '', {zone index: path})] from .vtm, .pvd and .series files, or SU2 zone files.

    The time comes from the file. Otherwise step turns the iteration into seconds. Without both it stays blank.
    """
    from .external_volume import check_time, recorded_time, suggested_time
    from .restart_series import iteration, zone_files
    step = None if step in (None, '') else Decimal(time_key(step))
    if step is not None and step <= 0:
        raise ValueError('Use a positive time step.')
    files = [Path(f) for f in files]
    found, loose = [], []
    for path in files:
        kind = path.suffix.lower()
        if kind in SUFFIXES:
            for frame in read(path):
                time = frame.time
                if step is not None:
                    if Decimal(time) != int(Decimal(time)):
                        raise ValueError(f'{path.name} holds {time}, which is no iteration. Leave the time step empty.')
                    time = time_key(step * int(Decimal(time)))
                if frame.paths[0].suffix.lower() == '.vtm':
                    try:
                        check_time(frame.paths[0], time)
                    except ValueError as exc:
                        raise ValueError(f'{frame.paths[0].name} {exc}') from None
                found.append((time, _zones(frame.paths, count, path.name)))
        elif kind == '.vtm':
            time = recorded_time(path)
            if step is not None:
                exact = step * iteration(path)      # the index keeps only six digits
                check_time(path, exact)
                time = exact
            found.append(('' if time is None else time_key(time), _zones((path,), count, path.name)))
        else:
            loose.append(path)
    if loose:
        if count == 1:
            groups = {}
            for path in loose:
                if iteration(path) in groups:
                    raise ValueError(f'Two files hold iteration {iteration(path)}.')
                groups[iteration(path)] = {0: path}
        else:
            groups = zone_files(loose, count)
        for i, zones in sorted(groups.items()):
            time = '' if step is None else time_key(step * i)
            for path in zones.values():
                own = suggested_time(path)
                time = time or own
                if own and not isclose(float(own), float(time), rel_tol=6e-6, abs_tol=1e-12):
                    raise ValueError(f'{path.name} records {own} s, not {time} s. ' + (
                        'Check the time step.' if step is not None else 'The files of one time must record the same time.'))
            found.append((time, zones))
    timed = [time for time, _ in found if time]
    if timed:
        timeline([(t, None) for t in timed])    # refuses equal times
    return sorted(found, key=lambda row: (not row[0], Decimal(row[0] or 0)))
