"""Codec family 12 (plan §4.3): open-vocabulary token lists.

Keys: ``SCREEN_OUTPUT``, ``HISTORY_OUTPUT``, ``VOLUME_OUTPUT``,
``CONV_FIELD``, ``CANTERA_SPECIES_NAMES`` ... (``COptionStringList``).

Typed value: a ``tuple`` of tokens (``str``, exact, e.g. ``RMS_DENSITY``,
``BGS_RES[0]``, ``RMS_MOMENTUM-X``). The vocabulary is open: output
fields depend on the solver, so the codec checks the grammar only. The
empty tuple is ``NONE``.

Encode writes ``( A, B )`` and ``( NONE )`` for the empty list. SU2's
Python reader strips the parentheses of ``HISTORY_OUTPUT`` and splits on
commas, so that form suits both readers.

Standard library only; no Qt.
"""
from __future__ import annotations

from .marker_list import StringListCodec


class TokenListCodec(StringListCodec):
    family = "token_list"
    what = "token"


CODEC = TokenListCodec()

__all__ = ["CODEC", "TokenListCodec"]
