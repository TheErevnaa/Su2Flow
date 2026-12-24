"""Batch cases for SU2: named sets of key values applied to a copy of the session.

No Qt here. A parameter is one value of the configuration:

* ``AOA``            a key of the main configuration
* ``zone:0/AOA``     the key in a zone file (zones are numbered in CONFIG_LIST order)
* ``CFL_ADAPT_PARAM[2]``   the second value of a list of numbers

The open document is never edited. Every case starts from the same copy.
"""
import asyncio
from copy import deepcopy
from dataclasses import dataclass
import json
import math
import re

from .model import Session

NAME = re.compile(r'(?:(zone:\d+)/)?([A-Za-z][A-Za-z0-9_]*)(?:\[([1-9]\d{0,3})\])?')
MAX_CASES = 10000
MAX_NAME = 120
FULL_CHECKS = 50
NOT_RUN = 'Not run in this batch. An earlier status is kept.'
NUMBERS = {'double', 'double_array', 'double_list'}
WHOLE = {'int', 'int_array', 'int_list'}
# These select the grid or the zone files. A batch case runs on the grid that is loaded.
FIXED = {'CONFIG_LIST', 'MESH_FILENAME', 'MESH_FORMAT', 'MULTIZONE_MESH', 'MESH_OUT_FILENAME'}
# What a live run may continue or load. A batch must leave it as it was.
LIVE = ('last', 'last_mesh_hash', 'restart_folder', 'zone_last', 'series_last', 'volume_last', 'checkpoint_problem',
        'discovery', 'choice')


@dataclass(frozen=True)
class Parameter:
    name: str           # the canonical name
    scope: str
    key: str
    index: int = None   # zero based
    type: str = 'string'

    @property
    def numeric(self):
        return self.type in NUMBERS | WHOLE


def parameter(session, name):
    """The configuration value a parameter name stands for. Refuses what a batch cannot set."""
    match = NAME.fullmatch(str(name).strip())
    if not match:
        raise ValueError(f'"{name}" is not an SU2 key. Use a name such as AOA, CFL_ADAPT_PARAM[2] or zone:0/AOA.')
    scope, key, index = match[1] or 'master', match[2].upper(), match[3]
    if scope not in session.case.scopes():
        raise ValueError(f'{name}: this case has no {scope}.')
    try:
        spec = session.schema.get(key)
    except KeyError:
        raise ValueError(f'{key} is not an SU2 8.6.0 key.') from None
    if key in FIXED:
        raise ValueError(f'{key} cannot change in a batch. Every case runs on the loaded mesh.')
    if spec.type == 'python' or spec.type.startswith('dv_'):
        raise ValueError(f'{key} is read by the design scripts, not by a direct run.')
    if spec.codec == 'numeric_list':
        if index is None:
            raise ValueError(f'{key} is a list. Name one value, such as {key}[1], and add one parameter for each value.')
    elif index is not None:
        raise ValueError(f'{key} is not a list of numbers.')
    elif spec.codec not in ('scalar', 'enum'):
        raise ValueError(f'{key} holds several values of different kinds. Batch parameters are single values.')
    if key not in session.active[scope]:
        raise ValueError(f'{key} does not act on this case with the current settings.')
    prefix = '' if scope == 'master' else scope + '/'
    suffix = '' if index is None else f'[{int(index)}]'
    return Parameter(prefix + key + suffix, scope, key, None if index is None else int(index) - 1, spec.type)


def copied(session):
    """A new session on a copy of the case. The source session is not touched."""
    out = Session()
    out.replace(deepcopy(session.case, {id(session.case.table): session.case.table}))
    return out


class Checker:
    """Checks many values against one draft, so that a large table stays quick."""

    def __init__(self, session):
        self.session = session
        self.draft = deepcopy(session.case, {id(session.case.table): session.case.table})
        self.known = {}

    def parameter(self, name):
        name = str(name).strip()
        if name not in self.known:
            self.known[name] = parameter(self.session, name)
        return self.known[name]

    def value(self, name, value):
        """The text of a value SU2 accepts for this parameter, or ValueError."""
        spec = self.parameter(name)
        text = str(value).strip()
        if not text:
            raise ValueError(f'{spec.name} needs a value.')
        if spec.numeric:
            text = number(spec, text)
        write(self.draft, spec, text)
        return text


def number(spec, text):
    if ',' in text:
        raise ValueError(f'{spec.name} takes one number. "{text}" holds several.')
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f'{spec.name} takes a number, not "{text}".') from None
    if not math.isfinite(value) or '_' in text:
        raise ValueError(f'{spec.name} takes a finite number, not "{text}".')
    if spec.type in WHOLE:
        # SU2 reads "4.5" as 4 (option_structure.inl 107-111). Refuse it here.
        if value != int(value):
            raise ValueError(f'{spec.name} takes a whole number, not "{text}".')
        return text if re.fullmatch(r'[+-]?\d+', text) else str(int(value))
    return text


def write(case, spec, text):
    if spec.index is None:
        Session.write_field(case, spec.key, text, spec.scope, True)
        return
    values = list(case.get(spec.key, spec.scope).value or ())
    if spec.index >= len(values):
        raise ValueError(f'{spec.key} has {len(values)} values. {spec.name} does not exist.')
    values[spec.index] = int(text) if spec.type in WHOLE else float(text)
    Session.write_field(case, spec.key, tuple(values), spec.scope)


def case_session(base, values):
    """A copy of *base* with the values of one case. Raises ValueError and changes nothing on a refusal."""
    out = copied(base)
    specs = {}
    for name in values:
        spec = parameter(base, name)
        if spec.name in specs:
            raise ValueError(f'{spec.name} is given twice.')
        specs[spec.name] = spec, values[name]
    checker = Checker(base)

    def change(case):
        for spec, value in specs.values():
            write(case, spec, checker.value(spec.name, value))
    if specs:
        out.edit('batch', change)
    # One value may switch off another, such as a different solver.
    for spec, _ in specs.values():
        if spec.key not in out.active[spec.scope]:
            raise ValueError(f'{spec.name} does not act together with the other values of this case.')
    return out


def same_value(numeric, a, b):
    a, b = str(a).strip(), str(b).strip()
    if a == b:
        return True
    try:
        return numeric and float(a) == float(b)
    except ValueError:
        return False


def case_name(value):
    text = str(value).strip()
    if not text:
        raise ValueError('Case name is empty')
    if len(text) > MAX_NAME or not text.isprintable():
        raise ValueError(f'Case names have at most {MAX_NAME} printable characters.')
    return text


def finished_run(base, name, values, limit=5000):
    """(folder, manifest) of the newest finished run of a case with exactly these values, or None."""
    from .run_discovery import attempts
    if not base.is_dir() or base.resolve() != base:
        return None
    for count, (folder, _, data) in enumerate(attempts(base)):
        if count >= limit:
            break
        record = data.get('batch') if data else None
        if isinstance(record, dict) and record.get('case') == name and record.get('parameters') == values:
            return folder, data
    return None


def failure(job):
    """Why a run failed, in one line."""
    status = job.folder / 'run-status.json' if job.folder else None
    try:
        record = json.loads(status.read_text(encoding='utf8')) if status and status.is_file() else {}
        text = (record.get('diagnostic') or {}).get('message')
    except (OSError, ValueError, AttributeError):
        text = None
    lines = [line for line in job.tail if line.strip()]
    return text or f'Exit code {job.code}. ' + (lines[-1].strip()[:300] if lines else 'Review the console.')


class Batch:
    """Runs cases one after another through ``job.start``.

    publish(name, status, reason) is called for WAITING, RUNNING, ENDED, ERROR and NONE.
    guard() returns why the batch may not go on, or ''.
    """

    def __init__(self, job, base, cases, publish, guard=lambda: '', ranks=None, before=None):
        if ranks is None:       # the process count stored in the project, as for a single run
            from .run_control import project_ranks
            ranks = project_ranks()
        if type(ranks) is not int or ranks < 1:
            raise ValueError('MPI ranks must be a positive integer.')
        if not cases:
            raise ValueError('No case is scheduled.')
        if len(cases) > MAX_CASES:
            raise ValueError(f'A batch runs at most {MAX_CASES} cases.')
        names = [case_name(name) for name, _ in cases]
        if len(set(names)) != len(names):
            raise ValueError('A case is scheduled twice.')
        problems = []
        self.base = copied(base)
        checker = Checker(self.base)
        for i, (name, values) in enumerate(cases):
            try:
                if i < FULL_CHECKS:
                    case_session(self.base, values)
                else:       # each case is checked in full again just before it runs
                    for key, value in values.items():
                        checker.value(key, value)
            except ValueError as exc:
                problems.append(f'{name}: {exc}')
        if problems:
            more = f'\nand {len(problems) - 10} more' if len(problems) > 10 else ''
            raise ValueError('Nothing was started.\n' + '\n'.join(problems[:10]) + more)
        self.job, self.publish_status, self.guard, self.ranks = job, publish, guard, ranks
        self.cases = [(name, dict(values)) for name, values in cases]
        self.before = dict(before or {})
        self.results = {name: dict(status='WAITING', reason='', folder=None) for name in names}
        self.current = None
        self.stopping = False
        self.starting = False
        self.message = ''
        self.task = None

    @property
    def active(self):
        return self.task is not None and not self.task.done()

    def publish(self, name, status, reason='', folder=None):
        self.results[name] = dict(status=status, reason=reason, folder=folder)
        self.publish_status(name, status, reason)

    def launch(self):
        for name, _ in self.cases:
            self.publish(name, 'WAITING')
        self.task = asyncio.create_task(self.run())
        return self.task

    def stop(self, now=True):
        """Start no further case. With *now*, also stop the running one."""
        if not self.active:
            return False
        self.stopping = True
        self.message = self.message or 'Stopped.'
        if now:
            self.job.stop()
        return True

    def status(self):
        counts = {}
        for row in self.results.values():
            counts[row['status']] = counts.get(row['status'], 0) + 1
        return dict(active=self.active, stopping=self.active and self.stopping, current=self.current,
                    total=len(self.cases), counts=counts, message=self.message,
                    cases=[dict(name=name, **self.results[name]) for name, _ in self.cases])

    async def run(self):
        live = {key: getattr(self.job, key) for key in LIVE if hasattr(self.job, key)}
        unreviewed = getattr(self.job, '_review', None) and self.job._unreviewed
        try:
            for name, values in self.cases:
                if self.stopping:
                    break
                reason = self.guard()
                if reason:
                    self.message = f'The batch ended before {name}. {reason}'
                    break
                self.current = name
                self.publish(name, 'RUNNING')
                await self.run_case(name, values)
        finally:
            # A case that never ran keeps the status it had.
            for name, _ in self.cases:
                if self.results[name]['status'] in ('WAITING', 'RUNNING'):
                    self.publish(name, self.before.get(name) or 'NONE', NOT_RUN)
            self.current = None
            if not self.guard():
                for key, value in live.items():
                    setattr(self.job, key, value)
                if unreviewed:      # the first case ended this check of the saved restart files
                    self.job._review = asyncio.create_task(self.job._review_checkpoint(*unreviewed))
            self.message = self.message or 'Finished.'

    async def run_case(self, name, values):
        job = self.job
        try:
            session = case_session(self.base, values)
            self.starting = True
            try:
                task = job.start(session=session, document=True, mode='direct', ranks=self.ranks)
            finally:
                self.starting = False
            # The folder is written later in the task, so this reaches manifest.json.
            job.files.report['batch'] = dict(case=name, parameters=dict(values))
        except Exception as exc:
            self.publish(name, 'ERROR', str(exc))
            return
        await asyncio.wait({task})
        folder = job.folder.name if job.folder else None
        if job.phase == 'Finished':
            self.publish(name, 'ENDED', ', '.join(job.limits) and
                         'Iteration limit reached. Convergence was not established.', folder)
        elif job.phase == 'Cancelled':
            self.stopping = True
            self.message = 'Stopped.'
            self.publish(name, 'NONE', 'Cancelled.', folder)
        else:
            self.publish(name, 'ERROR', failure(job), folder)
