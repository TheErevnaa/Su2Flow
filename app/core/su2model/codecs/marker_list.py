"""Codec family 5 (plan §4.3): marker lists with the ``NONE`` sentinel.

Keys: ``MARKER_EULER``, ``MARKER_FAR``, ``MARKER_MONITORING``,
``MARKER_PLOTTING``, ``DV_MARKER`` ... (``COptionStringList``).

Typed value: a ``tuple`` of marker names (``str``, exact). The empty
tuple is ``NONE`` (``KEY= NONE`` or ``( NONE )``).

Encode writes ``( a, b )``, and ``( NONE )`` for the empty list. Both SU2
readers accept that form: SU2's Python reader removes whitespace and
parentheses and splits on commas for ``MARKER_EULER``, ``MARKER_FAR``,
``MARKER_SYM``, ``MARKER_MONITORING`` and ``MARKER_PLOTTING``, so a name
may not contain a delimiter, ``;``, ``%``, ``=`` or a quote.

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any

from ._common import as_sequence, is_none, one_as_list, paren_list, tokens_of, write_name
from .base import Codec, CodecError


class StringListCodec(Codec):
    """Shared grammar of the ``COptionStringList`` families."""

    family = ""
    empty_text: str | None = "( NONE )"   # None: the empty list is refused
    what = "name"

    def decode(self, value_text: str, spec: Any) -> tuple:
        tokens = tokens_of(value_text, spec)
        if is_none(tokens):
            return ()
        return tuple(tokens)

    def encode(self, value: Any, spec: Any) -> str:
        # one name for a list key is the list of that name (P9 GB5); never split
        items = as_sequence(one_as_list(value, str), spec, f"a list of {self.what}s")
        if not items:
            if self.empty_text is None:
                raise CodecError("empty_list", f"{spec.name} needs at least one {self.what}",
                                 key=spec.name)
            return self.empty_text
        names = [write_name(item, spec) for item in items]
        if names == ["NONE"]:
            raise CodecError("reserved_name", f"{spec.name}: a single entry NONE is read as the "
                             "empty list", key=spec.name)
        return paren_list(names)


class MarkerListCodec(StringListCodec):
    family = "marker_list"
    what = "marker"


CODEC = MarkerListCodec()

__all__ = ["CODEC", "MarkerListCodec", "StringListCodec"]
