"""Join the outputs of restarted unsteady runs on one physical time axis.

SU2 8.6.0 continues TIME_ITER from RESTART_ITER and reports TIME_ITER * TIME_STEP, so the
index in a filename gives the same time in every segment that keeps the time step.
"""
from decimal import Decimal
from pathlib import Path
import re
from typing import NamedTuple

from .series import time_key, timeline

INDEX = re.compile(r'_([0-9]{5,})$')
# CConfig.cpp 9028: WRT_VOLUME_OVERWRITE= NO adds the inner or outer iteration with six digits.
# The time iteration has five (9040), so it never starts with zero when it is longer.
COPY = re.compile(r'_[0-9]{5,}_[0-9]{6,}$|_0[0-9]{5}$')


class Joined(NamedTuple):
    rows: list          # (seconds text, path) in time order
    replaced: tuple     # paths superseded by a later segment
    notes: tuple


def iteration(path):
    path = path if isinstance(path, _Frame) else Path(path)
    stem = path.stem
    if COPY.search(stem):
        raise ValueError(f'{path.name} is a copy of an inner or outer iteration, not a time step. '
                         'Choose the file without the second index.')
    match = INDEX.search(stem)
    if not match:
        raise ValueError(f'{path.name} has no time iteration in its name.')
    return int(match[1])


def join(segments):
    """segments: [{'step': seconds, 'files': [...], 'first': RESTART_ITER or None}] in run order."""
    if not segments:
        raise ValueError('Add at least one run segment.')
    chosen, replaced, notes, step = {}, [], [], None
    for number, segment in enumerate(segments, 1):
        dt = Decimal(time_key(segment['step']))
        if dt <= 0:
            raise ValueError(f'Segment {number} needs a positive time step.')
        if step is not None and dt != step:
            raise ValueError(f'Segment {number} uses a time step of {dt} s and segment 1 uses {step} s. The solver multiplies '
                             'the whole iteration count by the new step, so the joined times would jump. '
                             'Enter times for each file instead.')
        step = dt
        found = {}
        for path in segment['files']:
            i = iteration(path)
            if i in found:
                raise ValueError(f'Segment {number} has two files for iteration {i}.')
            found[i] = path if isinstance(path, _Frame) else Path(path)
        if not found:
            raise ValueError(f'Segment {number} has no solution files.')
        first = segment.get('first')
        if first is not None and min(found) < int(first):
            raise ValueError(f'Segment {number} restarts at iteration {first} but includes iteration {min(found)}.')
        begin = min(found) if first is None else int(first)
        if chosen and begin > max(chosen) + 1:
            gap = begin - max(chosen) - 1
            spacing = min((b - a for a, b in zip(sorted(chosen), sorted(chosen)[1:])), default=1)
            if gap >= spacing:
                notes.append(f'No frames between iterations {max(chosen)} and {begin}.')
        # The restarted run continues from its own state, so its files replace later frames of the old run.
        old = [i for i in chosen if i >= min(found)]
        for i in old:
            path = chosen.pop(i)
            if path != found.get(i):
                replaced.append(path)
        if old:
            notes.append(f'Segment {number} replaces {len(old)} frames from iteration {min(old)}.')
        kept = [i for i in chosen if i >= begin]
        if kept:
            notes.append(f'{len(kept)} frames from iteration {min(kept)} to {max(kept)} come from the earlier run, although '
                         f'segment {number} restarts at iteration {begin}. It has no files there.')
        chosen.update(found)
    return Joined(timeline([(step * i, path) for i, path in chosen.items()]), tuple(replaced), tuple(notes))


def zone_files(files, count):
    """{time iteration: {zone index: path}} of one multizone run.

    SU2 names single files prefix_<zone>_<iteration> (CConfig.cpp 9004). A .vtm index holds every zone.
    """
    found = {}
    for path in map(Path, files):
        i = iteration(path)
        if path.suffix.lower() == '.vtm':
            from .external_multiblock import read
            zones = read(path).zones
            if len(zones) != count:
                raise ValueError(f'{path.name} has {len(zones)} zones and the mesh has {count}.')
            rows = {int(name[4:]): file for name, file in zones.items()}
        else:
            match = re.search(r'_([0-9]{1,3})_[0-9]{5,}$', path.stem)
            if not match or int(match[1]) >= count:
                raise ValueError(f'{path.name} names no zone from 0 to {count - 1}. '
                                 'The solver writes prefix_zone_iteration.')
            rows = {int(match[1]): path}
        frame = found.setdefault(i, {})
        if set(frame) & set(rows):
            raise ValueError(f'Two files hold the same zone at iteration {i}.')
        frame.update(rows)
    for i, frame in found.items():
        missing = sorted(set(range(count)) - set(frame))
        if missing:
            raise ValueError(f'Iteration {i} has no file for zone {", ".join(map(str, missing))}.')
    return found


def one_zone(files):
    """zone_files() of a single-zone run, whose file names carry no zone number."""
    found = {}
    for path in map(Path, files):
        i = iteration(path)
        if i in found:
            raise ValueError(f'Two files hold iteration {i}.')
        found[i] = zone_files([path], 1)[i] if path.suffix.lower() == '.vtm' else {0: path}
    return found


class _Frame:
    """One iteration of all zones, so join() treats it like a single file."""
    def __init__(self, number, paths):
        self.stem, self.name, self.paths = f'_{number:05d}', f'iteration {number}', paths


def join_zones(segments, count):
    """join() for a multizone mesh. Rows are (seconds text, {zone index: path})."""
    def numbered(files):
        return one_zone(files) if count == 1 else zone_files(files, count)
    prepared = [dict(segment, files=[_Frame(i, paths) for i, paths in numbered(segment['files']).items()])
                for segment in segments]
    joined = join(prepared)
    return Joined([(t, frame.paths) for t, frame in joined.rows],
                  tuple(p for frame in joined.replaced for p in frame.paths.values()), joined.notes)
