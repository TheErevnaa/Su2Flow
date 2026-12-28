# -*- coding: utf-8 -*-
"""The ``/v1`` routes, mapped one to one onto the command layer.

Imported only when the local API is switched on (it loads fastapi).

| Route | Command |
|---|---|
| ``GET  /v1/health`` | none: version, build, commit, catalogue hash (+ served), project_folder, hosted, ready (no token) |
| ``GET  /v1/catalogue`` | ``catalogue.get`` |
| ``GET  /v1/fields/{id}`` | ``fields.get`` (``scope`` from the query string) |
| ``PUT  /v1/fields/{id}`` | ``fields.set`` (body ``{"value", "params"?}``) |
| ``POST /v1/ops/{op_id}`` | ``op_id`` itself (body = the parameters, ``confirm`` included) |
| ``GET  /v1/jobs/{id}`` | status and result of one job |
| ``DELETE /v1/jobs/{id}`` | cancel one job |

The operations are the SU2 ones (``su2flow.api_runner``), on the open SU2
document. Each runs on the GUI thread. One that takes longer than the wait
answers 202 with a job id.

``require_trusted_client`` is the one check every route except ``/v1/health``
and the two handshake routes passes through: it wants the session token a
signed handshake handed out (``handshake.py``, ``client_trust.py``). The
pairing token of the discovery file buys only the handshake
(``require_pairing_token``).
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional
from urllib.parse import urlsplit

# Module level on purpose: with ``from __future__ import annotations`` FastAPI
# resolves parameter annotations from this module's globals.
from fastapi import Depends, FastAPI, Request
from fastapi.responses import Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import client_trust, envelope
from .bridge import CommandRunner, GuiBridge, GuiTimeout

logger = logging.getLogger(__name__)

API_VERSION = 'v1'
DEFAULT_BODY_LIMIT = 1 << 20          # 1 MiB
DEFAULT_CALL_TIMEOUT = 30.0           # seconds, ordinary commands
ALLOWED_HOSTS = frozenset({'127.0.0.1', 'localhost'})


@dataclass
class ApiContext:
    """What the routes need; one per launch of the API."""
    token: str = field(repr=False)                # never in a log line that prints this object
    bridge: GuiBridge
    runner: CommandRunner
    info: dict                                    # version, build, commit, catalogue_hash
    ready: threading.Event = field(default_factory=threading.Event)
    call_timeout: float = DEFAULT_CALL_TIMEOUT
    body_limit: int = DEFAULT_BODY_LIMIT
    stats: dict = field(default_factory=lambda: {'requests': 0, 'refused': 0, 'last_request_epoch': None})
    #: ``client_trust.ClientTrust``: who may hold a session. None trusts nobody.
    trust: Optional[object] = None
    #: ``events_ws.EventHub`` when the events extension is installed.
    events: Optional[object] = None


class ApiRefusal(Exception):
    def __init__(self, status: int, body: dict, headers: Optional[dict] = None):
        super().__init__(body.get('error', {}).get('code'))
        self.status = status
        self.body = body
        self.headers = headers or {}


# --------------------------------------------------------------------------- JSON
def _finite(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(v) for v in value]
    return value


def _dumps(body) -> bytes:
    try:
        text = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    except ValueError:                   # NaN / Infinity are not JSON: sent as null
        text = json.dumps(_finite(body), ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    return text.encode('utf-8')


def respond(body: dict, status: int, headers: Optional[dict] = None) -> Response:
    return Response(_dumps(body), status_code=status, media_type='application/json',
                    headers={'Cache-Control': 'no-store', **(headers or {})})


# --------------------------------------------------------------------------- trust
def _ctx(request: Request) -> ApiContext:
    return request.app.state.ctx


def bearer(request: Request) -> Optional[str]:
    return client_trust.bearer_token(request.headers.get('authorization'))


def pairing_token_ok(request: Request) -> bool:
    """The bearer token is this launch's pairing token (constant-time compare)."""
    return client_trust.is_pairing_token(bearer(request), _ctx(request).token)


def session_ok(request) -> bool:
    """The bearer token is a session token a signed handshake handed out."""
    trust = _ctx(request).trust
    return trust is not None and trust.session_valid(bearer(request))


def _gate(request: Request, handshake: bool = False) -> None:
    ctx = _ctx(request)
    refused = client_trust.refusal(ctx.trust, ctx.token, bearer(request), handshake=handshake)
    if refused is not None:
        ctx.stats['refused'] += 1
        raise ApiRefusal(*refused)


def require_pairing_token(request: Request) -> None:
    """The gate of the handshake routes: the pairing token of this launch."""
    _gate(request, handshake=True)


def require_trusted_client(request: Request) -> None:
    """The one gate in front of every route but ``/v1/health`` and the two
    handshake routes (also used for the events WebSocket's opening request).

    * a session token from a signed handshake: through;
    * the pairing token without a completed handshake: 403 ``client_not_trusted``;
    * anything else (no token, a wrong one, an expired session): 401 ``unauthorized``.
    """
    _gate(request)


Trusted = Depends(require_trusted_client)


# --------------------------------------------------------------------------- calls
async def _json_object(request: Request, op: Optional[str]) -> dict:
    raw = await request.body()
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw, parse_constant=_not_json)
    except _NotJsonNumber as exc:
        # FF-0868: Python's json reads NaN / Infinity, which pass every "<= 0" and order check downstream
        status, body = envelope.transport_error(
            'bad_request', f'{exc} is not a JSON number: send a finite number (or a string the operation reads)',
            op=op)
        raise ApiRefusal(status, body) from None
    except (ValueError, RecursionError):                  # RecursionError: nested too deeply
        data = None
    if not isinstance(data, dict):
        status, body = envelope.transport_error('bad_request', op=op)
        raise ApiRefusal(status, body)
    return data


class _NotJsonNumber(Exception):
    pass


def _not_json(token: str):
    raise _NotJsonNumber(token)


def _show_seconds(request: Request, op: str) -> dict:
    """The call's own show time for the SU2 runner, as arguments of submit."""
    from su2flow.local_api import call_seconds
    try:
        seconds = call_seconds(request.headers)
    except ValueError as exc:
        status, body = envelope.transport_error('bad_request', str(exc), op=op)
        raise ApiRefusal(status, body) from None
    return {} if seconds is None else {'show_seconds': seconds}


async def run_command(ctx: ApiContext, op_id: str, params: dict, show: Optional[dict] = None) -> Response:
    """Hand one command to the GUI thread and map its envelope to a status."""
    if not ctx.ready.is_set():
        body = envelope.error(op_id, 'not_ready', 'the window has not finished starting', {})
        return respond(body, envelope.status_of(body), {'Retry-After': '1'})
    submit = getattr(ctx.runner, 'submit', None)      # the SU2 runner has its own queue and jobs
    try:
        if submit is not None:
            body, accepted = await submit(ctx.bridge, op_id, params, ctx.call_timeout, **(show or {}))
        else:
            body, accepted = await ctx.bridge.call(ctx.runner.run, op_id, params, timeout=ctx.call_timeout)
    except GuiTimeout as late:
        status, body = envelope.transport_error(
            'timeout', f'the window did not answer within {late.limit or ctx.call_timeout:g} s',
            {'started': late.started, 'limit_s': late.limit or ctx.call_timeout}, op=op_id)
        return respond(body, status)
    return respond(body, envelope.status_of(body, accepted=accepted))


async def run_job(ctx: ApiContext, job_id: str, cancel: bool = False) -> Response:
    """Read or cancel one job."""
    job = getattr(ctx.runner, 'job', None)
    if job is None:
        return await run_command(ctx, 'jobs.cancel' if cancel else 'jobs.get', {'job_id': job_id})
    try:
        body, _ = await job(ctx.bridge, job_id, cancel, ctx.call_timeout)
    except GuiTimeout:
        status, body = envelope.transport_error('timeout')
        return respond(body, status)
    return respond(body, envelope.status_of(body))


# --------------------------------------------------------------------------- the app
def create_app(ctx: ApiContext, extensions: tuple = ()) -> FastAPI:
    """The ``/v1`` application. ``extensions`` are callables ``fn(app, ctx)``
    that add routes (the handshake, the events WebSocket) behind the same
    guard and the same ``require_trusted_client``."""
    app = FastAPI(title='SU2Flow local API', version=API_VERSION, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.ctx = ctx

    @app.exception_handler(ApiRefusal)
    async def _refused(_request: Request, exc: ApiRefusal):
        return respond(exc.body, exc.status, exc.headers)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_request: Request, exc: StarletteHTTPException):
        code = {404: 'route_not_found', 405: 'method_not_allowed'}.get(exc.status_code)
        if code is None:
            body = envelope.error(None, 'internal_error', str(exc.detail), {'status': exc.status_code})
            return respond(body, exc.status_code)
        status, body = envelope.transport_error(code)
        return respond(body, status)

    @app.exception_handler(Exception)
    async def _unexpected(_request: Request, exc: Exception):
        logger.exception('local API route failed')
        body = envelope.error(None, 'internal_error', f'{type(exc).__name__}', {'exception': type(exc).__name__})
        return respond(body, 500)

    @app.middleware('http')
    async def _count(request: Request, call_next):
        ctx.stats['requests'] += 1
        ctx.stats['last_request_epoch'] = time.time()
        return await call_next(request)

    @app.get('/v1/health')
    async def health():
        info = {'api': API_VERSION, 'name': 'SU2Flow', 'ready': ctx.ready.is_set()}
        for key in ('version', 'build', 'commit', 'catalogue_hash', 'served_catalogue_hash', 'project_folder',
                    'hosted'):
            info[key] = ctx.info.get(key)
        return respond(envelope.ok(None, info), 200)

    @app.get('/v1/catalogue', dependencies=[Trusted])
    async def catalogue():
        return await run_command(ctx, 'catalogue.get', {})

    @app.get('/v1/fields/{field_id}', dependencies=[Trusted])
    async def field_get(field_id: str, request: Request):
        if hasattr(ctx.runner, 'submit'):
            return await run_command(ctx, 'fields.get', {**request.query_params, 'key': field_id})
        return await run_command(ctx, 'fields.get', {'field': field_id, 'params': dict(request.query_params)})

    @app.put('/v1/fields/{field_id}', dependencies=[Trusted])
    async def field_set(field_id: str, request: Request):
        body = await _json_object(request, 'fields.set')
        if 'value' not in body:
            status, err = envelope.transport_error('bad_request', 'the body needs "value"', op='fields.set')
            return respond(err, status)
        unknown = sorted(set(body) - {'value', 'params', 'label'})
        if unknown:
            status, err = envelope.transport_error('bad_request', f'unknown keys {unknown}', op='fields.set')
            return respond(err, status)
        if not isinstance(body.get('params') or {}, dict):     # FF-0868: was a TypeError answered as 500
            status, err = envelope.transport_error('bad_request', '"params" must be an object', op='fields.set')
            return respond(err, status)
        params = dict(request.query_params)
        params.update(body.get('params') or {})
        if hasattr(ctx.runner, 'submit'):
            if body.get('label') is not None:
                status, err = envelope.transport_error('bad_request', '"label" is not used: SU2Flow names the '
                                                       'undo step itself', op='fields.set')
                return respond(err, status)
            return await run_command(ctx, 'fields.set', {**params, 'key': field_id, 'value': body['value']},
                                     _show_seconds(request, 'fields.set'))
        call = {'values': {field_id: body['value']}, 'params': params}
        if body.get('label') is not None:
            call['labels'] = {field_id: body['label']}
        return await run_command(ctx, 'fields.set', call)

    @app.post('/v1/ops/{op_id}', dependencies=[Trusted])
    async def operation(op_id: str, request: Request):
        show = _show_seconds(request, op_id)
        return await run_command(ctx, op_id, await _json_object(request, op_id), show)

    @app.get('/v1/jobs/{job_id}', dependencies=[Trusted])
    async def job(job_id: str):
        return await run_job(ctx, job_id)

    @app.delete('/v1/jobs/{job_id}', dependencies=[Trusted])
    async def job_cancel(job_id: str):
        return await run_job(ctx, job_id, cancel=True)

    for extend in extensions:
        extend(app, ctx)
    return app


# --------------------------------------------------------------------------- the guard
def host_allowed(value: str) -> bool:
    """The Host header names 127.0.0.1 or localhost (DNS-rebinding guard)."""
    value = (value or '').strip().lower()
    if not value:
        return False
    if value.startswith('['):
        return False                     # IPv6 literal: the API listens on 127.0.0.1 only
    name, _, port = value.partition(':')
    if port and not port.isdigit():
        return False
    return name in ALLOWED_HOSTS


def origin_allowed(value: Optional[str]) -> bool:
    """No Origin (a program), or a page served from this machine's loopback."""
    if value is None:
        return True
    try:
        parts = urlsplit(value.strip())
        return parts.scheme in ('http', 'https') and (parts.hostname or '') in ALLOWED_HOSTS
    except ValueError:
        return False


class Guard:
    """Pure ASGI wrapper in front of the application: Host header, Origin,
    request body limit. Refuses before any route or dependency runs."""

    def __init__(self, app, ctx: ApiContext):
        self.app = app
        self.ctx = ctx

    async def _refuse(self, scope, send, code: str, message: str = ''):
        self.ctx.stats['refused'] += 1
        if scope['type'] == 'websocket':
            await send({'type': 'websocket.close', 'code': 1008})
            return
        status, body = envelope.transport_error(code, message)
        payload = _dumps(body)
        await send({'type': 'http.response.start', 'status': status,
                    'headers': [(b'content-type', b'application/json'),
                                (b'content-length', str(len(payload)).encode()),
                                (b'cache-control', b'no-store'), (b'connection', b'close')]})
        await send({'type': 'http.response.body', 'body': payload})

    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http', 'websocket'):
            return await self.app(scope, receive, send)
        headers = {}
        for key, value in scope.get('headers') or ():
            headers.setdefault(key.decode('latin-1').lower(), value.decode('latin-1'))
        if not host_allowed(headers.get('host', '')):
            return await self._refuse(scope, send, 'host_not_allowed')
        if not origin_allowed(headers.get('origin')):
            return await self._refuse(scope, send, 'origin_not_allowed')
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        limit = self.ctx.body_limit
        length = headers.get('content-length')
        if length is not None and not length.isdigit():
            return await self._refuse(scope, send, 'bad_request', 'bad Content-Length')
        # FF-1118b: an oversized body is read to its end (and dropped) before the 413, up to
        # BODY_DRAIN_LIMIT: refused from its Content-Length alone, the connection closed under a client
        # still sending and the client saw a reset (WinError 10054), not the refusal.
        too_large = length is not None and int(length) > limit
        chunks, size = [], 0
        end = time.monotonic() + BODY_SECONDS
        while True:
            try:
                message = await asyncio.wait_for(receive(), max(0.0, end - time.monotonic()))
            except (TimeoutError, asyncio.TimeoutError):
                return await self._refuse(scope, send, 'request_timeout')
            if message['type'] != 'http.request':
                break                     # the client left
            chunk = message.get('body', b'')
            size += len(chunk)
            too_large = too_large or size > limit
            if not too_large:
                chunks.append(chunk)
            if not message.get('more_body') or (too_large and size > BODY_DRAIN_LIMIT):
                break
        if too_large:
            return await self._refuse(scope, send, 'payload_too_large', f'the limit is {limit} bytes')
        body = b''.join(chunks)
        if body and scope.get('method') == 'GET':
            return await self._refuse(scope, send, 'bad_request', 'Unexpected request body')
        replayed = False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {'type': 'http.request', 'body': body, 'more_body': False}
            return await receive()

        return await self.app(scope, replay, send)


#: FF-1118b: how much of an oversized request body the guard reads (and drops) so the client can read
#: the 413; past it the connection is closed (a client sending more than this may see a reset).
BODY_DRAIN_LIMIT = 256 << 20

#: How long the body of one request may take to arrive. Nothing was run when it did not.
BODY_SECONDS = 30.0


def build(ctx: ApiContext, extensions: tuple = ()) -> Callable:
    """The ASGI application uvicorn serves: the guard around the routes."""
    return Guard(create_app(ctx, extensions), ctx)


__all__ = ['ApiContext', 'ApiRefusal', 'create_app', 'build', 'require_trusted_client', 'pairing_token_ok',
           'require_pairing_token', 'session_ok',
           'bearer', 'run_command', 'host_allowed', 'origin_allowed', 'Guard', 'API_VERSION',
           'DEFAULT_BODY_LIMIT', 'DEFAULT_CALL_TIMEOUT', 'BODY_DRAIN_LIMIT']
