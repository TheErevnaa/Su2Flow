# -*- coding: utf-8 -*-
"""Error type, number text and file writing shared by the report dialogs and Results > Reports."""
from __future__ import annotations

import math
import os
import tempfile
from pathlib import Path

_MESSAGE_LIMIT = 2000
#: a larger magnitude means "no value" (a division by zero), not a number to show
SENTINEL_LIMIT = 1e300


class ReportError(RuntimeError):
    """A report computation that produced no usable value; the message says why."""


def isSentinel(value) -> bool:
    """True for infinities and values of 1e300 or more."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return False
    return not math.isnan(v) and abs(v) >= SENTINEL_LIMIT


def formatValue(value) -> str:
    """Display text for a report number (9 significant digits, like the export default)."""
    if value is None:
        return ''
    if not isinstance(value, (str, bool)) and isSentinel(value):
        return 'undefined'
    try:
        value = float(value)
    except (TypeError, ValueError):
        return str(value)
    if math.isnan(value):
        return 'nan'
    return f'{value:.9g}'


def boundedText(text: str, limit: int = _MESSAGE_LIMIT) -> str:
    text = (text or '').strip()
    return text if len(text) <= limit else text[:limit] + '\n...'


def errorText(error: BaseException) -> str:
    """The bounded message a dialog shows for a failed Compute.

    A ReportError already says what went wrong; anything else is unexpected and
    is named by its type, so an exception with an empty message (a bare
    AssertionError) never shows an empty box.
    """
    if isinstance(error, ReportError):
        return boundedText(str(error))
    return boundedText(f'{type(error).__name__}: {error}'.rstrip(': '))


def errorDetails(error: BaseException) -> str:
    """The full text behind a shortened error ('' when there is none)."""
    return str(getattr(error, 'details', '') or '')


def writeTextFile(path, text: str) -> bytes:
    """Write ``text`` (UTF-8) to ``path`` through a temp file + ``os.replace``;
    the old file is untouched on failure.  Returns the bytes written."""
    path = Path(path)
    # Excel reads a CSV file as UTF-8 only when it starts with the mark EF BB BF.
    payload = text.encode('utf-8-sig' if path.suffix.lower() == '.csv' else 'utf-8')
    fd, tmp = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(payload)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return payload
