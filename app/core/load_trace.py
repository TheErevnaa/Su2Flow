"""Opt-in measurements for loading. Off by default, with one attribute test per call.

Set SU2FLOW_LOAD_TRACE to a file path, or call enable(path). Each finished stage
is one JSON line. No Qt here: a data server or worker can import this module.
"""
from __future__ import annotations

import json
import os
import threading
import time

VARIABLE = 'SU2FLOW_LOAD_TRACE'
_lock = threading.Lock()
_active = None
_local = threading.local()


class _Off:
    """Shared by every call while tracing is off."""
    __slots__ = ()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def add(self, **counts):
        pass


OFF = _Off()


class _Process:
    """Process counters. Fields the platform cannot supply are left out."""

    def __init__(self):
        try:
            import psutil
            self.process = psutil.Process()
        except Exception:   # noqa: BLE001 - measurement stays optional
            self.process = None

    def read(self):
        row = dict(cpu=time.process_time())
        if self.process is not None:
            try:
                memory = self.process.memory_info()
                row['working_set'] = memory.rss
                row['committed'] = getattr(memory, 'private', memory.vms)
                if hasattr(memory, 'peak_wset'):
                    row['peak_working_set'] = memory.peak_wset
                io = self.process.io_counters()
                row['io_read'], row['io_written'] = io.read_bytes, io.write_bytes
            except Exception:   # noqa: BLE001
                pass
        return row


class _Stage:
    __slots__ = ('trace', 'name', 'meta', 'counts', 'start', 'before', 'parent')

    def __init__(self, trace, name, meta):
        self.trace, self.name, self.meta = trace, name, meta
        self.counts = {}

    def add(self, **counts):
        for key, value in counts.items():
            self.counts[key] = self.counts.get(key, 0) + value

    def __enter__(self):
        self.parent = getattr(_local, 'stage', None)
        _local.stage = self
        self.before = self.trace.process.read()
        self.start = time.perf_counter()
        return self

    def __exit__(self, kind, exc, tb):
        seconds = time.perf_counter() - self.start
        _local.stage = self.parent
        after = self.trace.process.read()
        row = dict(stage=self.name, seconds=round(seconds, 6), thread=threading.current_thread().name,
                   parent=self.parent.name if self.parent else None, ok=kind is None,
                   cpu=round(after['cpu'] - self.before['cpu'], 6))
        for key in ('io_read', 'io_written'):
            if key in after and key in self.before:
                row[key] = after[key] - self.before[key]
        for key in ('working_set', 'committed', 'peak_working_set'):
            if key in after:
                row[key] = after[key]
        if kind is not None:
            row['error'] = kind.__name__
        row.update(self.counts)
        row.update(self.meta)
        self.trace.write(row)
        return False


class Trace:
    def __init__(self, path=None):
        self.path = os.fspath(path) if path else None
        self.rows = []
        self.totals = {}
        self.process = _Process()

    def write(self, row):
        with _lock:
            self.rows.append(row)
            del self.rows[:-5000]
            if self.path:
                try:
                    with open(self.path, 'a', encoding='utf8') as out:
                        out.write(json.dumps(row, default=str) + '\n')
                except OSError:
                    self.path = None    # tracing never stops a load

    def count(self, counts):
        with _lock:
            for key, value in counts.items():
                self.totals[key] = self.totals.get(key, 0) + value


def enable(path=None):
    global _active
    _active = Trace(path)
    return _active


def disable():
    global _active
    previous, _active = _active, None
    return previous


def enabled():
    return _active is not None


def current():
    return _active


def stage(name, **meta):
    """``with stage('parse', cells=n) as s: s.add(bytes=...)``"""
    return OFF if _active is None else _Stage(_active, name, meta)


def count(**counts):
    """Add to the innermost stage of this thread and to the totals, e.g. opens=1, bytes=n."""
    trace = _active
    if trace is None:
        return
    trace.count(counts)
    inner = getattr(_local, 'stage', None)
    if inner is not None:
        inner.add(**counts)


def event(name, **meta):
    if _active is not None:
        _active.write(dict(event=name, **meta))


if os.environ.get(VARIABLE):
    enable(os.environ[VARIABLE])
