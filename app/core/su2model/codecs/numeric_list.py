"""Codec family 4 (plan §4.3): numeric lists and fixed-size arrays.

Value types (``spec.value_type``):

* ``double_list`` / ``int_list`` (``COptionScalarList``): any length; a
  single ``NONE`` is the empty list. Written ``( a, b )``; the empty list
  is written ``NONE``.
* ``double_array`` / ``int_array`` (``COptionArray``): exactly
  ``spec.arity`` numbers (fewer allowed when ``spec.allow_fewer``); more is
  always rejected. Written ``( a, b, c )``.
* ``dv_value`` (``DV_VALUE``, ``COptionDVValue``): numbers, ``NONE`` is the
  empty list. **Written without parentheses** as ``a, b``: SU2's Python
  reader removes whitespace, splits on ``,`` and calls ``float()``, so
  ``( 0.1 )`` breaks it (measured; this departs from the list style of
  plan §4.2).
* ``python`` (``DV_VALUE_NEW``, ``DV_VALUE_OLD``, Python-only): read with
  the Python grammar above; written ``a, b``.
* ``python`` (``MULTIPOINT_*`` numbers, Python-only): SU2's scripts drop
  every ``(`` and ``)``, split on ``,`` and call ``float()``
  (SU2/eval/functions.py ``multipoint``). Written ``( a, b )``, the style of
  SU2's own multipoint examples; an empty list cannot be written.

Typed value: a ``tuple`` of :class:`Float` (double types) or :class:`Int`
(integer types), each keeping its token text.

Numbers are read as SU2's C++ stream reads them: a numeric start is
enough (``1.25abc`` -> 1.25), ``1e``/``inf``/``abc`` are rejected. Integer
lists read an integer prefix (``1.5`` -> 1), as SU2 does, within the range
of the field's C++ type (``check.INT_KINDS``; ``( 70000 )`` for an
unsigned short list is rejected, as SU2 does). A negative value of an
unsigned type decodes as written; SU2 accepts it but wraps it around, so
``check`` and ``encode`` refuse it (``negative_unsigned``).

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any

from ..check import int_kind
from ..diagnostics import Diagnostic
from ._common import (as_sequence, int_field_problems, is_none, paren_list, read_double, read_int,
                      read_py_float, tokens_of, write_double, write_int)
from .base import Codec, CodecError

_INT_TYPES = ("int_list", "int_array")
_LISTS = ("double_list", "int_list")
_ARRAYS = ("double_array", "int_array")


def array_arity(spec: Any) -> int | None:
    """Element count of a ``COptionArray`` (from the option table)."""
    return spec.arity


#: solver lists written ``a, b`` without parentheses, the way SU2's own scripts
#: write them (``config["OBJECTIVE_WEIGHT"] = ",".join(weights)``); it goes with
#: ``OBJECTIVE_FUNCTION`` (see ``enum_list.BARE_LIST_KEYS``). The solver reads both forms.
BARE_LIST_KEYS = frozenset({"OBJECTIVE_WEIGHT"})


def _parenthesised_python(spec: Any) -> bool:
    """Python-only number lists written in parentheses (``MULTIPOINT_*``)."""
    return spec.name.startswith("MULTIPOINT_")


class NumericListCodec(Codec):
    family = "numeric_list"

    # ------------------------------------------------------------ decode
    def decode(self, value_text: str, spec: Any) -> tuple:
        vt = spec.value_type
        if vt == "python":
            return self._decode_python(value_text, spec)
        tokens = tokens_of(value_text, spec)
        is_int = vt in _INT_TYPES
        if vt in _LISTS or vt == "dv_value":
            if is_none(tokens):
                return ()
        elif vt in _ARRAYS:
            n = array_arity(spec)
            if n is not None and (len(tokens) > n or (len(tokens) < n and not spec.allow_fewer)):
                raise CodecError("wrong_count", f"{spec.name}: wrong number of arguments: {n} "
                                 f"expected, {len(tokens)} found", key=spec.name)
        else:
            raise CodecError("wrong_family", f"value type {vt!r} is not a numeric list",
                             key=spec.name)
        if is_int:
            kind = int_kind(spec.option_class)
            return tuple(read_int(tok, spec, kind=kind) for tok in tokens)
        return tuple(read_double(tok, spec) for tok in tokens)

    def _decode_python(self, value_text: str, spec: Any) -> tuple:
        text = "".join(value_text.split())
        if _parenthesised_python(spec):
            text = text.replace("(", "").replace(")", "")
        return tuple(read_py_float(part, spec) for part in text.split(","))

    # ------------------------------------------------------------ encode
    def encode(self, value: Any, spec: Any) -> str:
        vt = spec.value_type
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = (value,)  # one number for a list key is the list of that number
        items = as_sequence(value, spec, "a list of numbers")
        if vt in _INT_TYPES:
            kind = int_kind(spec.option_class)
            texts = [write_int(v, spec, kind) for v in items]
        else:
            texts = [write_double(v, spec) for v in items]
        if vt in _LISTS:
            if texts and spec.name in BARE_LIST_KEYS:
                return ", ".join(texts)
            return paren_list(texts) if texts else "NONE"
        if vt in _ARRAYS:
            n = array_arity(spec)
            if n is not None and (len(texts) > n or (len(texts) < n and not spec.allow_fewer)):
                raise CodecError("wrong_count", f"{spec.name} takes {n} values, got {len(texts)}",
                                 key=spec.name)
            if not texts:
                raise CodecError("empty_list", f"{spec.name} needs at least one value",
                                 key=spec.name)
            return paren_list(texts)
        if vt in ("dv_value", "python"):
            if not texts:
                raise CodecError("empty_list", f"{spec.name}: SU2's Python reader cannot read "
                                 "an empty list (NONE); give one value per design variable",
                                 key=spec.name)
            if _parenthesised_python(spec):
                return paren_list(texts)
            return ", ".join(texts)
        raise CodecError("wrong_family", f"value type {vt!r} is not a numeric list", key=spec.name)

    # ------------------------------------------------------------- check
    def check(self, value: Any, spec: Any) -> list:
        """A negative value in an unsigned list: SU2 accepts it and wraps it
        around (``MG_PRE_SMOOTH= ( -1 )`` reads 65535), so it is an error.
        MESH_BOX_SIZE (a short list): SU2 v8.6 stops unless it has exactly 3
        values or none ("MESH_BOX_SIZE specified without 3 values",
        ``CConfig::SetPostprocessing``)."""
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = (value,)  # as in encode: one number is the list of that number
        elif isinstance(value, list):
            value = tuple(value)
        if spec.value_type not in _INT_TYPES or not isinstance(value, tuple):
            return []
        out = []
        if spec.name == "MESH_BOX_SIZE" and len(value) not in (0, 3):
            out.append(Diagnostic("error", "mesh_box_size_count", f"MESH_BOX_SIZE has {len(value)} "
                                  "value(s); SU2 v8.6 stops unless it has exactly 3 (nodes in x, "
                                  "y and z)", key=spec.name))
        return out + int_field_problems(value, int_kind(spec.option_class), spec)


CODEC = NumericListCodec()

__all__ = ["CODEC", "NumericListCodec", "array_arity"]
