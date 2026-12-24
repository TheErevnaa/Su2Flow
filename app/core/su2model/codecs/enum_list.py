"""Codec family 3 (plan §4.3): enum lists (``COptionEnumList``).

Keys: ``SST_OPTIONS``, ``SA_OPTIONS``, ``OUTPUT_FILES``, ``DV_KIND``,
``OBJECTIVE_FUNCTION`` ...

Typed value: a ``tuple`` of enum values (``str``, case-sensitive). The
empty tuple is SU2's ``NONE`` sentinel (``KEY= NONE`` or ``( NONE )``).

Decode follows ``COptionEnumList::SetValue``: a single token ``NONE`` is
the empty list; every other token must be a value of the option's map
(``invalid_enum``, or ``enum_case`` when only the case differs).

Encode writes ``( A, B )``; that form also suits SU2's Python reader,
which strips the parentheses and splits on commas (``DV_KIND``,
``OUTPUT_FILES``). The empty list is written ``NONE``.

``OBJECTIVE_FUNCTION`` is the exception: it is written ``A`` or ``A, B``,
without parentheses. SU2's Python reader keeps this key as plain text and
its scripts use the text as the objective's name (``SU2/run/adjoint.py``:
``get_adjointSuffix(konfig["OBJECTIVE_FUNCTION"])``), so ``( DRAG )``
stops ``discrete_adjoint.py`` and ``continuous_adjoint.py`` with
"Unrecognized adjoint function name" (found by a real run with the WSL
SU2, 2026-11-14). The solver reads both forms the same.

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any

from ..diagnostics import Diagnostic
from ._common import (as_sequence, is_none, not_in_enum, not_offered, one_as_list, paren_list,
                      tokens_of, write_name)
from .base import Codec, CodecError


#: keys SU2's Python scripts use as plain text: written without parentheses
BARE_LIST_KEYS = frozenset({"OBJECTIVE_FUNCTION"})


class EnumListCodec(Codec):
    family = "enum_list"

    def decode(self, value_text: str, spec: Any) -> tuple:
        tokens = tokens_of(value_text, spec)
        if is_none(tokens):
            return ()
        allowed = spec.enum_values or ()
        for tok in tokens:
            if allowed and tok not in allowed:
                raise not_in_enum(tok, spec)
        return tuple(tokens)

    def encode(self, value: Any, spec: Any) -> str:
        items = as_sequence(one_as_list(value, str), spec, "a list of enum values")
        if not items:
            return "NONE"
        allowed = spec.enum_values or ()
        if not allowed:
            raise CodecError("no_enum_values", "the option table lists no values for this enum",
                             key=spec.name)
        out = []
        for item in items:
            if not isinstance(item, str):
                raise CodecError("wrong_type", f"expected an enum value (str), got "
                                 f"{type(item).__name__}", key=spec.name)
            if item not in allowed:
                raise not_in_enum(item, spec)
            out.append(write_name(item, spec))
        if spec.name in BARE_LIST_KEYS:
            return ", ".join(out)
        return paren_list(out)

    def check(self, value: Any, spec: Any) -> list[Diagnostic]:
        """OUTPUT_FILES with STL_BINARY: in SU2 v8.6's map but rejected by
        ``CConfig::SetPostprocessing`` ("'STL_BINARY' output not implemented").
        STL_ASCII depends on the mesh dimension: rule ``output_stl_dimension``."""
        value = one_as_list(value, str)
        if isinstance(value, list):
            value = tuple(value)
        if spec.name == "OUTPUT_FILES" and isinstance(value, tuple) and "STL_BINARY" in value:
            return [Diagnostic("error", "output_stl_binary", "OUTPUT_FILES: SU2 v8.6 stops on "
                               "STL_BINARY (\"output not implemented\"); use STL_ASCII (3D only)",
                               key=spec.name)]
        return not_offered(value, spec) if isinstance(value, tuple) else []


CODEC = EnumListCodec()

__all__ = ["CODEC", "EnumListCodec"]
