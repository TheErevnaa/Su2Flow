# -*- coding: utf-8 -*-
"""The "Graphics processor" choice of Settings > 3D view quality. No Qt.

On a PC with two graphics processors Windows decides which one a program gets. The user
can set that per program file in Windows Settings > Display > Graphics. The OK of the dialog
sets the same entry for SU2Flow's program file; Windows applies it at the next start.

Only the graphics processor part of the entry changes. A small file keeps the choice and what
the entry said before, so "System default" puts that back. If the entry was changed elsewhere
since, SU2Flow leaves it alone and shows "System default".
"""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Callable, List, Optional

from su2flow_ui.base.render import gpu_select as G

logger = logging.getLogger(__name__)

MARKER_NAME = 'gpu_preference.json'
NUMBERS = {G.PREF_AUTO: '2', G.PREF_INTEGRATED: '1'}
PART = 'GpuPreference'


class ChoiceError(Exception):
    """The choice could not be stored; nothing was changed. The text is for the user."""


# ---------------------------------------------------------------------- #
# the file with SU2Flow's own choices
# ---------------------------------------------------------------------- #
def markerPath() -> Path:
    base = os.environ.get('LOCALAPPDATA') or str(Path.home())
    return Path(base) / 'SU2Flow' / MARKER_NAME


def loadState(path: Optional[Path] = None) -> dict:
    """{program file: {choice, before}}. ``before`` is the earlier number in Windows, or None."""
    path = path or markerPath()
    try:
        programs = json.loads(path.read_text(encoding='utf-8'))['programs']
        return {exe: entry for exe, entry in programs.items()
                if entry['choice'] in NUMBERS and (entry['before'] is None or isinstance(entry['before'], str))}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        logger.warning('Graphics processor choices unreadable: %s', path, exc_info=True)
        return {}


def saveState(state: dict, path: Optional[Path] = None) -> None:
    path = path or markerPath()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps({'programs': state}, indent=1, sort_keys=True), encoding='utf-8')
    os.replace(tmp, path)


# ---------------------------------------------------------------------- #
# one entry in Windows, such as "SwapEffectUpgradeEnable=1;GpuPreference=2;"
# ---------------------------------------------------------------------- #
def _parts(value: Optional[str]) -> List[str]:
    return [part for part in (value or '').split(';') if part.strip()]


def _isNumber(part: str) -> bool:
    return part.split('=')[0].strip().lower() == PART.lower()


def number(value: Optional[str]) -> Optional[str]:
    return next((part.partition('=')[2].strip() for part in _parts(value) if _isNumber(part)), None)


def withNumber(value: Optional[str], new: Optional[str]) -> Optional[str]:
    """The entry with another processor number; None takes the part out, and the entry if nothing is left."""
    out, wanted = [], [] if new is None else [f'{PART}={new}']
    for part in _parts(value):
        if _isNumber(part):
            out += wanted
            wanted = []
        else:
            out.append(part)
    out += wanted
    return ';'.join(out) + ';' if out else None


# ---------------------------------------------------------------------- #
# the setting
# ---------------------------------------------------------------------- #
def available() -> bool:
    return sys.platform == 'win32'


def preference(exe: Optional[str] = None, path: Optional[Path] = None, windows=None) -> str:
    """The choice in force for this program file: auto / integrated / system."""
    if not available():
        return G.PREF_SYSTEM
    try:
        exe = exe or G.runningExecutable()
        entry = loadState(path).get(os.path.normcase(exe))
        if entry and number((windows or G.WindowsChoices()).read(exe)) == NUMBERS[entry['choice']]:
            return entry['choice']
    except OSError:
        logger.warning('Graphics processor choice could not be read', exc_info=True)
    return G.PREF_SYSTEM


def setPreference(value: str, exe: Optional[str] = None, path: Optional[Path] = None, windows=None) -> None:
    """The user's OK: store the choice in Windows. Raises ChoiceError and changes nothing if that fails."""
    if value not in G.PREFERENCES:
        raise ValueError(value)
    if not available():
        raise ChoiceError('The graphics processor can be chosen on Windows only.')
    windows = windows or G.WindowsChoices()
    state = None
    try:
        exe = exe or G.runningExecutable()
        name, state, now = os.path.normcase(exe), loadState(path), windows.read(exe)
        entry = state.get(name)
        ours = entry is not None and number(now) == NUMBERS[entry['choice']]
        before = entry['before'] if ours else number(now)
        new = dict(state)
        new.pop(name, None)
        if value != G.PREF_SYSTEM:
            new[name] = {'choice': value, 'before': before}
        saveState(new, path)                # first: never a value in Windows that SU2Flow cannot undo
        wanted = withNumber(now, NUMBERS.get(value, before))
        if wanted != now and (ours or value != G.PREF_SYSTEM):
            windows.write(exe, wanted)
    except OSError as exc:
        logger.warning('Graphics processor choice could not be stored', exc_info=True)
        if state is not None:
            try:
                saveState(state, path)
            except OSError:
                logger.warning('The earlier graphics processor choice could not be put back', exc_info=True)
        raise ChoiceError('The graphics processor choice could not be saved in Windows, so nothing was '
                          f'changed. ({exc.strerror or exc})') from exc
    logger.info('Graphics processor choice: %s for %s', value, exe)


def lateCheck(glRenderer: str = '', enumerate_: Callable[[], Optional[List[G.Adapter]]] = G.enumerateAdaptersBounded) -> None:
    """Off the GUI thread, after the first 3D view: log the adapters and the one in use."""
    try:
        adapters = enumerate_() or []
        context = G.classifyAdapter(glRenderer)
        logger.info('Graphics adapters: %s; the 3D view runs on %s (%s)',
                    '; '.join(f'{a.name} ({a.kind})' for a in adapters) or 'none found',
                    glRenderer or 'unknown', context)
        if context == G.KIND_INTEGRATED and G.KIND_DEDICATED in {a.kind for a in adapters} \
                and preference() == G.PREF_AUTO:
            logger.warning('The dedicated graphics processor is chosen, but the 3D view runs on the integrated one.')
    except Exception:
        logger.warning('Graphics adapter check failed', exc_info=True)
