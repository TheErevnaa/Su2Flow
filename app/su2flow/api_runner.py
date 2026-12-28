"""Settings > Local API: the SU2 operations behind the trusted local listener.

The listener keeps its own trust, handshake, loopback and folder rules. This runner
hands each request to the same command core as the SU2 document API (window.su2_api),
so both use one command list, one job list and the open SU2 document.
"""
import asyncio
import hashlib
import json
import re
from pathlib import Path

from su2flow_ui.commands import person_only
from su2flow_ui.local_api import envelope
from su2flow_ui.local_api.allow_roots import AllowRoots, PathNotAllowed, inside, is_path_param, resolve
from su2flow_ui.local_api.bridge import _modal_dialog_open, busy_answer

from . import local_api
from .desktop_project_commands import WindowOnly
from .job_steps import NotFound, explain, text

ALWAYS = 'window.project.status'            # answers while a dialog is open or a project changes
UNDER_DIALOG = (ALWAYS, 'mesh.import.cancel')       # the import shows a dialog itself
PLACES = ('location', 'dest', 'case_dir')   # folder arguments whose names do not say so
CONFIRM = re.compile(r'[Ss]et confirm(=| to )true')
# Window events that also describe an SU2 project. The rest name internal steps.
TOPICS = ('case.opened', 'case.closed', 'run.state', 'run.progress', 'mesh.changed')


def main_window():
    from su2flow_ui.app import app
    return getattr(app, 'window', None)


def places(value, name=''):
    """(argument, path) of each path in the arguments of one call, at any depth."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from places(item, key if isinstance(key, str) else '')
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from places(item, name)
    elif isinstance(value, str) and value and (is_path_param(name) or name in PLACES):
        yield name, value


class Runner:
    """``submit`` runs on the server thread, everything that touches the window on the Qt thread."""

    event_topics = TOPICS

    def __init__(self, allow_roots=None, window=main_window, modal_probe=_modal_dialog_open):
        self.allow_roots = allow_roots or AllowRoots()
        self._window = window
        self._modal = modal_probe
        self._sink = None
        self._core = None

    # ------------------------------------------------------------------ on the Qt thread
    def core(self):
        """The command core of the open project. None while the window has none."""
        from . import desktop_api
        window = self._window()
        if (window is None or getattr(window, 'su2_document', None) is None
                or getattr(window, '_project', None) is None):
            return None
        core = desktop_api.hold(window)
        if core is not self._core:
            self._core = core
            core.sink = self._sink
        return core

    def forward(self, publish):
        """Send job and run events to the event sockets."""
        self._sink = publish
        if self._core is not None:
            self._core.sink = publish

    def catalogue_hashes(self):
        core = self.core()
        if core is None:
            return {}
        data = core.commands.catalogue()
        raw = json.dumps({key: data[key] for key in ('operations', 'parameter_schemas', 'result_schemas')},
                         sort_keys=True, default=str).encode('utf8')
        digest = hashlib.sha256(raw).hexdigest()
        return dict(catalogue_hash=digest, served_catalogue_hash=digest)

    def close(self):
        """The listener stopped: give the core back."""
        from . import desktop_api
        core, self._core = self._core, None
        if core is not None:
            core.sink = None
            desktop_api.release(core.commands.w)

    def _ready(self, op):
        """(core, None), or (None, answer) when the window cannot take the command now."""
        modal = self._modal()
        if modal and op not in UNDER_DIALOG:
            return None, busy_answer(op, modal)
        core = self.core()
        if core is None:
            return None, envelope.error(op, 'not_ready', 'The window has no open project yet.')
        return core, None

    # ------------------------------------------------------------------ on the server thread
    def check_paths(self, core, params):
        """Paths stay in the folders this listener may use. A relative one starts at the project folder."""
        for name, value in places(params):
            if ':' in value or '\x00' in value or value.startswith(('/', '\\')):
                self.allow_roots.check(name, value)
                continue
            path = resolve(Path(core.root)/value)
            if not any(inside(path, root) for root in (resolve(core.root), *self.allow_roots.roots())):
                raise PathNotAllowed(name, value, 'the path is outside the folders the local API may use')

    async def submit(self, bridge, op, params, timeout, show_seconds=None):
        """(envelope, accepted). A command that outlasts the wait goes on as a job."""
        core, refusal = await bridge.call(self._ready, op, timeout=timeout)
        if refusal:
            return refusal, False
        params = dict(params or {})
        try:
            self.check_paths(core, params)
            jid, future = core.enqueue(op, params, show_seconds)
        except Exception as exc:
            return failure(op, exc, params), False
        done, loop = asyncio.Event(), asyncio.get_running_loop()

        def finished(_future):
            try:
                loop.call_soon_threadsafe(done.set)
            except RuntimeError:            # the listener has stopped
                pass
        future.add_done_callback(finished)
        try:
            await asyncio.wait_for(done.wait(), min(timeout, local_api.WAIT))
        except (TimeoutError, asyncio.TimeoutError):
            return envelope.ok(op, dict(job_id=jid, status=core.job(jid)['status'])), True
        try:
            return envelope.ok(op, future.result()), False
        except BaseException as exc:
            return failure(op, exc, params, job=jid), False

    async def job(self, bridge, jid, cancel=False, timeout=30.0):
        op = 'jobs.cancel' if cancel else 'jobs.get'
        core = self._core or (await bridge.call(self._ready, ALWAYS, timeout=timeout))[0]
        try:
            if core is None:
                raise NotFound(f'There is no job {jid}.')
            return envelope.ok(op, dict(core.job(jid, cancel), id=jid)), False
        except Exception as exc:
            return failure(op, exc), False


def failure(op, exc, params=None, job=None):
    """The error envelope of a refused or failed command."""
    details = {} if job is None else dict(job_id=job)
    if isinstance(exc, PathNotAllowed):
        return envelope.error(op, 'path_not_allowed', str(exc), dict(param=exc.param, reason=exc.reason),
                              field=exc.param)
    message = text(exc)
    if isinstance(exc, WindowOnly):
        return envelope.error(op, person_only.CODE, message, dict(details, reason=person_only.REASON))
    if isinstance(exc, (local_api.CancelledError, asyncio.CancelledError)):
        code, message = 'cancelled', str(exc) or 'The command was cancelled.'
    elif isinstance(exc, KeyError):
        code = 'not_found'
    elif isinstance(exc, PermissionError):
        code = 'path_not_allowed'
    elif CONFIRM.search(message) and (params or {}).get('confirm') is not True:
        code = 'confirm_required'
    elif message.startswith(('Close the active dialog', 'Wait for the ')):
        code = 'busy'
    elif message.startswith(('The project changed after', 'This API session has expired')):
        code = 'conflict'
    elif isinstance(exc, (ValueError, TypeError, OSError, IndexError)):
        code = 'validation_failed'
    else:
        code = 'execution_failed'
    if code == 'validation_failed':
        details['diagnostics'] = explain(exc, params)
    if getattr(exc, '_su2_state', None):
        details['state'] = exc._su2_state
    return envelope.error(op, code, message, details)
