# -*- coding: utf-8 -*-
"""The signed client handshake routes (an extension of ``routes_v1``).

* ``GET  /v1/handshake`` (pairing token) -- a challenge: ``{challenge,
  expires_in, key_ids, algorithm, signs}``; lives ``CHALLENGE_SECONDS`` and can
  be answered once.
* ``POST /v1/handshake`` (pairing token) body ``{challenge, key_id,
  signature}`` -- the signature is Ed25519, base64, over
  ``su2flow-local-api-handshake-v1\\n<challenge>``. Success:
  ``{session_token, idle_timeout_s}``; send ``Authorization: Bearer
  <session_token>`` on every other route. Failure: 403
  ``client_not_trusted`` (``details.reason``: ``unknown_challenge``,
  ``unknown_key``, ``bad_signature``, ``bad_request``), or 429
  ``too_many_attempts`` while the failed-answer cool-down runs.
* ``DELETE /v1/handshake`` (session token) -- ends that session.

Imported only when the local API is switched on (it loads fastapi).
"""
from __future__ import annotations

# Module level on purpose: FastAPI resolves the annotations from this module's globals.
from fastapi import Depends, Request

from . import envelope
from .client_trust import answer_handshake
from .routes_v1 import ApiContext, ApiRefusal, _json_object, bearer, require_pairing_token, \
    require_trusted_client, respond


def extend(app, ctx: ApiContext) -> None:
    """Add the handshake routes; makes ``ctx.trust`` (the shipped keys) when
    the launch gave none."""
    if ctx.trust is None:
        from .client_trust import ClientTrust
        ctx.trust = ClientTrust.shipped()

    @app.get('/v1/handshake', dependencies=[Depends(require_pairing_token)])
    async def handshake_challenge():
        return respond(envelope.ok('handshake', ctx.trust.challenge()), 200)

    @app.post('/v1/handshake', dependencies=[Depends(require_pairing_token)])
    async def handshake_answer(request: Request):
        body = await _json_object(request, 'handshake')
        status, answer, headers = answer_handshake(ctx.trust, body)
        if status != 200:
            ctx.stats['refused'] += 1
            raise ApiRefusal(status, answer, headers)
        return respond(answer, 200)

    @app.delete('/v1/handshake', dependencies=[Depends(require_trusted_client)])
    async def handshake_end(request: Request):
        ctx.trust.end_session(bearer(request) or '')
        return respond(envelope.ok('handshake', {'ended': True}), 200)


__all__ = ['extend']
