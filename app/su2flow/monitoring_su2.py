"""Monitoring commands of the original shell for local SU2 8.6.0 runs.

They read the console, the history table and the status record of one run folder.
SU2 reports no OpenFOAM Courant or continuity lines, so none are offered.
"""
import asyncio
from collections import Counter
import csv
import math
import re
import time

from .run_control import described, read_record, run_folder
from .run_status import ordinary_run_file

# CSolver.cpp 2177-2184, COutput.cpp 975 and 1084, mpi_structure.cpp 131-141.
SIGNS = (('nan', re.compile(r'SU2 has diverged \(NaN detected\)')),
         ('residual_limit', re.compile(r'SU2 has diverged \(Residual > 10\^20 detected\)')),
         ('error_exit', re.compile(r'^-+\s*Error Exit\s*-+$')))
NONFINITE = re.compile(r'(?<![\w.])[-+]?(?:nan|inf)(?![\w.])', re.I)
MAX_SIGNS = 50
REPEATED = re.compile(r' · column \d+$')
TOPICS = ('monitoring.console', 'monitoring.history', 'monitoring.run_status')


def chosen(window, run):
    """The named run, or the one this window started last."""
    if run is not None:
        return run_folder(run)
    folder = window.su2_job.folder
    return None if folder is None else run_folder(folder.name)


def whole(value, name, least):
    if type(value) is not int or value < least:
        raise ValueError(f'{name} must be a whole number of {least} or more.')
    return value


def divergence(folder, since_line=0):
    """Worker thread. The solver's own messages and nonfinite numbers in its iteration table."""
    out = dict(run=folder.name if folder else None, diverged=False, signs=[], count=0, lines=0)
    path = folder and folder/'console.log'
    if not path or ordinary_run_file(path) is None:
        return out
    with path.open('rb') as stream:
        for number, raw in enumerate(stream):
            if not raw.endswith(b'\n'):
                break       # still being written: read it next time
            out['lines'] = number+1
            if number < since_line:
                continue
            line = raw.decode('utf8', 'replace').strip()
            kind = next((k for k, pattern in SIGNS if pattern.search(line)), None)
            if kind is None and line.startswith('|') and NONFINITE.search(line):
                kind = 'nonfinite_value'
            if kind is None:
                continue
            out['count'] += 1
            out['diverged'] = out['diverged'] or kind != 'error_exit'
            if len(out['signs']) < MAX_SIGNS:
                out['signs'].append(dict(line=number, kind=kind, text=line[:400]))
    return out


def _number(cell):
    try:
        value = float(cell)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _cells(raw):
    return [c.strip() for c in next(csv.reader([raw.decode('utf-8-sig')], skipinitialspace=True))]


def history(folder, since_row=0, max_rows=1000):
    """Worker thread. Complete rows of the history file that the sealed configuration names."""
    from .output_names import recorded_history
    out = dict(history=None, columns={}, first_row=since_row, next_row=since_row, rows=0, total_rows=0,
               truncated=False)
    name = folder and recorded_history(folder)
    if not name or ordinary_run_file(folder.resolve()/name) is None:
        return out
    with (folder/name).open('rb') as stream:
        header = stream.readline(262144)
        if header.strip() == b'VARIABLES = \\':
            header = stream.readline(262144)
        if not header.endswith(b'\n'):
            return out
        fields = _cells(header)
        if fields and fields[-1] == '':
            fields.pop()
        # SU2 repeats a header for each request that matches, and has two fields Time(sec) (COutput.cpp 1139-1150, 2198-2200).
        # Repeated ones get their column number, as in Run tables.
        counts = Counter(fields)
        fields = [f'{name} · column {i}' if counts[name] > 1 else name for i, name in enumerate(fields, 1)]
        if not fields or len(set(fields)) != len(fields):
            raise ValueError('The history table has no unique column names.')
        rows, total = [], 0
        for raw in stream:
            if not raw.endswith(b'\n'):
                break
            if not raw.strip() or raw.lstrip().startswith(b'%') or raw.lstrip()[:4].upper() == b'ZONE':
                continue
            if total >= since_row and len(rows) < max_rows:
                cells = _cells(raw)
                if len(cells) != len(fields):
                    raise ValueError(f'Row {total} of the history table is incomplete.')
                rows.append([_number(c) for c in cells])
            total += 1
    out.update(history=name, columns={key: [row[i] for row in rows] for i, key in enumerate(fields)},
               next_row=since_row+len(rows), rows=len(rows), total_rows=total,
               truncated=since_row+len(rows) < total)
    return out


class Watch:
    """Poll the current run's files on the window's timer and add one API event per change."""

    def __init__(self, window, interval):
        from PySide6.QtCore import QTimer
        self.window = window
        self.job = window.su2_job
        self.interval = interval
        self.reason = ''
        self.emitted = 0
        self.seen = {}
        self.names = (None, None)
        self.files = []
        self.poll(first=True)
        self.timer = QTimer(window)
        self.timer.setInterval(max(1, round(interval*1000)))
        self.timer.timeout.connect(self.poll)
        self.timer.start()

    @property
    def running(self):
        return not self.reason

    def stop(self, reason):
        if self.running:
            self.reason = reason
            self.timer.stop()
            self.timer.deleteLater()

    def poll(self, first=False):
        if not first and (self.window.su2_job is not self.job or self.window.su2_api is None):
            return self.stop('The project or the API session changed.')
        folder = self.job.folder
        if folder is None:
            return
        if self.names[0] != folder or self.names[1] is None:
            from .output_names import recorded_history
            if self.names[0] != folder:
                self.seen = {}
            self.names = (folder, recorded_history(folder))
        self.files = []
        for topic, name in zip(TOPICS, ('console.log', self.names[1], 'run-status.json')):
            info = name and ordinary_run_file(folder.resolve()/name)
            if not info:
                continue
            self.files.append(name)
            state = (folder, info.st_size, info.st_mtime_ns)
            if self.seen.get(topic) != state:
                self.seen[topic] = state
                if not first:
                    self.emit(topic)

    def emit(self, topic):
        api = self.window.su2_api
        if api is None:
            return
        if hasattr(api, 'publish'):
            api.publish(topic)
        else:
            with api.lock:
                api.sequence += 1
                api.events.append(dict(sequence=api.sequence, job=None, status='changed', operation=topic,
                                       timestamp=time.time()))
        self.emitted += 1

    def describe(self):
        folder = self.job.folder
        return dict(running=self.running, run=folder.name if folder else None, interval_s=self.interval,
                    events_emitted=self.emitted, stopped_reason=self.reason, files=list(self.files),
                    topics=list(TOPICS))


def watch_state(window):
    watch = getattr(window, '_su2_run_watch', None)
    if watch is None:
        return dict(running=False, run=None, interval_s=None, events_emitted=0, stopped_reason='', files=[],
                    topics=list(TOPICS))
    return watch.describe()


async def solve_wait(window, timeout=None):
    job = window.su2_job
    loop = asyncio.get_running_loop()
    began = loop.time()
    was = job.active
    while window.su2_job is job and job.active and (timeout is None or loop.time()-began < timeout):
        await asyncio.sleep(.05)
    same = window.su2_job is job
    return dict(ended=not (same and job.active), was_running=was, state=job.phase if same else 'Project changed',
                exit_code=job.code, waited_s=round(loop.time()-began, 3))


def seconds(value, name, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{name} must be {low} to {high} seconds.')
    return float(value)


def commands(window):
    run = dict(type='string', nullable=True, description='Run folder name. Omit for the run this window started last.')

    @described('object', 'Signs of divergence. diverged is false for an error exit alone. lines is the next since_line.',
               run=run, since_line=dict(type='integer', nullable=False, schema=dict(minimum=0),
                                        description='First console line to read, from zero.'))
    async def divergence_get(run=None, since_line=0):
        whole(since_line, 'since_line', 0)
        return await asyncio.to_thread(divergence, chosen(window, run), since_line)

    @described('object', 'Columns of the history table, with null for nonfinite numbers, and the last reported '
               'iteration. Repeated column names carry their column number. Convergence is not estimated.', run=run,
               since_row=dict(type='integer', nullable=False, schema=dict(minimum=0),
                              description='First table row, from zero. Use next_row of the last answer.'),
               max_rows=dict(type='integer', nullable=False, schema=dict(minimum=1, maximum=10000),
                             description='Most rows to return.'))
    async def metrics_get(run=None, since_row=0, max_rows=1000):
        whole(since_row, 'since_row', 0)
        if whole(max_rows, 'max_rows', 1) > 10000:
            raise ValueError('max_rows must be 10000 or less.')
        job = window.su2_job
        folder = chosen(window, run)
        own = folder is not None and job.folder is not None and folder.name == job.folder.name
        progress = job.progress.snapshot() if own else None
        active = own and job.active
        table = await asyncio.to_thread(history, folder, since_row, max_rows)
        record = folder and await asyncio.to_thread(read_record, folder/'manifest.json')
        return dict(run=folder.name if folder else None, active=active, progress=progress,
                    ranks=(record or {}).get('ranks'), time_domain=(record or {}).get('time_domain'), **table)

    @described('object', 'The watch. Changes appear in /v1/events with these topics as the operation.',
               interval_s=dict(type='number', nullable=False, schema=dict(minimum=.2, maximum=60),
                               description='Seconds between checks, and between events of one file.'))
    def start(interval_s=1.0):
        interval = seconds(interval_s, 'interval_s', .2, 60)
        if window.su2_api is None:
            raise ValueError('Start the program API for this session first.')
        previous = getattr(window, '_su2_run_watch', None)
        if previous is not None:
            previous.stop('Replaced by a new watch.')
        window._su2_run_watch = Watch(window, interval)
        return watch_state(window)

    @described('object', 'The watch after it was stopped.')
    def stop():
        watch = getattr(window, '_su2_run_watch', None)
        if watch is not None:
            watch.stop('Stopped by monitoring.watch.stop.')
        return watch_state(window)

    @described('object', 'The current watch.')
    def get():
        return watch_state(window)

    @described('object', 'ended is false when the time ran out first. The run is not changed.',
               timeout_s=dict(type='number', nullable=True, schema=dict(exclusiveMinimum=0),
                              description='Longest wait in seconds. Omit to wait until the run ends.'))
    async def wait(timeout_s=None):
        if timeout_s is not None:
            seconds(timeout_s, 'timeout_s', 1e-3, 1e7)
        return await solve_wait(window, timeout_s)

    return {'monitoring.divergence.get': divergence_get, 'monitoring.metrics.get': metrics_get,
            'monitoring.watch.start': start, 'monitoring.watch.stop': stop, 'monitoring.watch.get': get,
            'monitoring.solve.wait': wait}
