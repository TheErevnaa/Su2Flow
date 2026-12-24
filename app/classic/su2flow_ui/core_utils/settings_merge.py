"""Several windows share the settings files. Each save writes only what its own window changed.

``merge(base, mine, theirs)``: *base* is what this window read, *mine* what it wants to save and *theirs* what the
file holds now. An entry that this window did not touch keeps the value of the file.
"""
import logging
from contextlib import contextmanager

from filelock import FileLock, Timeout

logger = logging.getLogger(__name__)

NOTHING = object()


def merge(base, mine, theirs, depth=1, lists=()):
    """The merged dict. Dicts are merged *depth* levels down, the lists under the keys in *lists* by their rows."""
    out = {}
    for key, value in mine.items():
        old, now = base.get(key, NOTHING), theirs.get(key, NOTHING)
        if value == old:
            if now is not NOTHING:      # else another window removed it
                out[key] = now
        elif key in lists and isinstance(value, list) and isinstance(now, list):
            out[key] = merge_rows(old if isinstance(old, list) else [], value, now)
        elif depth > 1 and all(isinstance(v, dict) for v in (value, old, now)):
            out[key] = merge(old, value, now, depth-1)
        else:
            out[key] = value
    for key, value in theirs.items():
        if key not in mine and key not in base:
            out[key] = value
    return out


def merge_rows(base, mine, theirs):
    """Newest first: the new rows of this window, the new rows of the others, then the rows both still have."""
    new = [row for row in mine if row not in base]
    added = [row for row in theirs if row not in base and row not in new]
    if not added and all(row in theirs for row in mine if row in base):
        return list(mine)
    return new+added+[row for row in mine if row in base and row in theirs]


@contextmanager
def file_turn(path, timeout):
    """Hold ``<path>.lock`` while a shared file is read, merged and replaced. After *timeout* seconds go on without it:
    each write is atomic, so at worst one change of another window is lost."""
    lock = FileLock(f'{path}.lock')
    held = False
    try:
        lock.acquire(timeout=timeout, poll_interval=.01)
        held = True
    except (Timeout, OSError):
        logger.warning('%s is busy in another window', path)
    try:
        yield held
    finally:
        if held:
            lock.release()
