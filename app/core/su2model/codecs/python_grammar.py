"""Codec family 11 (plan §4.3): keys only SU2's Python scripts read.

The solver accepts these keys and ignores them; ``SU2/io/config.py``
parses them with its own grammar. Decode follows that reader exactly: it
removes **all** whitespace first, so ``DRAG * 0.001`` and ``DRAG*0.001``
are the same value. It raises ``CodecError`` where the Python reader
raises (``ValueError``, ``AssertionError``, ``SystemExit``, ``KeyError``).

* ``DEFINITION_DV``: ``( id, scale | m1, m2 | p1, p2 ); ...``. ``id`` maps
  to a kind through ``get_dvMap``; for the FFD kinds the first parameter
  is the box tag; every other parameter goes through ``float()``. Typed
  value: ``tuple`` of :class:`DesignVariable` (``kind`` is the Python
  kind name, e.g. ``HICKS_HENNE``, ``DV_EFIELD``). The reader cannot read
  an empty definition (``NONE`` fails ``int()``), so encode refuses it.
* ``OPT_OBJECTIVE``: ``NAME * scale; ( NAME op value ) * scale``. Typed
  value: ``tuple`` of :class:`Objective`. The same name twice makes the
  reader exit (decode raises ``duplicate_objective``).
* ``OPT_CONSTRAINT``: ``NONE`` or ``( NAME op value ) * scale; ...``.
  Typed value: ``tuple`` of :class:`Constraint`; ``NONE`` is the empty
  tuple. A name given twice silently overwrites the first: decode keeps
  both, ``check`` reports ``duplicate_constraint`` (warning).
* ``OPT_BOUND_LOWER`` / ``OPT_BOUND_UPPER``: one number, kept as a string
  by the reader and converted with ``float()`` later. Typed value:
  :class:`Float`.

``op`` is one of ``<``, ``>``, ``=``. A scale that was not written is
``None`` (the reader then uses 1.0) and is not written back.

Encode writes ``( 30, 1.0 | airfoil | 0, 0.05 ); ( ... )``,
``DRAG * 0.001; ( LIFT > 0.3 ) * 1.0`` and ``( LIFT > 0.3 ) * 0.001``.
Names may not contain a delimiter or ``; | * < > =``.

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any

from ..diagnostics import Diagnostic
from ._common import (Constraint, DesignVariable, Objective, as_sequence, one_as_list, read_py_float,
                      write_double, write_name)
from ._dv import PY_DV_ID, PY_DV_MAP, PY_FFD_KINDS
from .base import Codec, CodecError

SIGNS = ("<", ">", "=")
_FORBIDDEN = "|*<>="


def _err(spec: Any, code: str, msg: str) -> CodecError:
    return CodecError(code, f"{spec.name}: {msg}", key=spec.name)


class PythonGrammarCodec(Codec):
    family = "python_grammar"

    # ------------------------------------------------------------ decode
    def decode(self, value_text: str, spec: Any) -> Any:
        if not value_text.strip():
            raise CodecError("empty_value", "an empty value is fatal in SU2", key=spec.name)
        text = "".join(value_text.split())
        name = spec.name
        if name == "DEFINITION_DV":
            return self._decode_definition_dv(text, spec)
        if name == "OPT_OBJECTIVE":
            return self._decode_objective(text, spec)
        if name == "OPT_CONSTRAINT":
            return self._decode_constraint(text, spec)
        if name in ("OPT_BOUND_LOWER", "OPT_BOUND_UPPER"):
            return read_py_float(text, spec)
        raise _err(spec, "wrong_family", "not a Python-grammar key")

    def _decode_definition_dv(self, text: str, spec: Any) -> tuple:
        out = []
        for unit in text.split(";"):
            if not unit:
                continue
            parts = unit.strip("()").split("|")
            head = parts[0].split(",")
            try:
                kind = PY_DV_MAP[int(head[0])]
            except (ValueError, KeyError):
                raise _err(spec, "unknown_dv_kind", f"unrecognised design variable id "
                           f"{head[0]!r}") from None
            if len(head) < 2:
                raise _err(spec, "missing_scale", f"{unit!r} has no scale")
            scale = read_py_float(head[1], spec)
            if len(parts) < 3:
                raise _err(spec, "missing_field", f"{unit!r} needs 'id, scale | markers | "
                           "parameters'")
            markers = tuple(parts[1].split(","))
            raw = parts[2].split(",")
            params: list[Any] = []
            for i, p in enumerate(raw):
                if i == 0 and kind in PY_FFD_KINDS:
                    params.append(p)
                else:
                    params.append(read_py_float(p, spec))
            out.append(DesignVariable(kind, scale, markers, tuple(params)))
        return tuple(out)

    def _split_scale(self, term: str, spec: Any):
        parts = term.split("*")
        scale = read_py_float(parts[1], spec) if len(parts) > 1 else None
        return parts[0], scale

    def _decode_objective(self, text: str, spec: Any) -> tuple:
        out, seen = [], set()
        for term in text.split(";"):
            body, scale = self._split_scale(term, spec)
            sign = next((s for s in SIGNS if s in body), "=")
            pieces = body.strip("()").split(sign)
            if len(pieces) > 1:
                obj = Objective(pieces[0], scale, sign, read_py_float(pieces[1], spec))
            else:
                obj = Objective(pieces[0], scale)
            if not obj.name:
                raise _err(spec, "empty_term", "an objective has no name")
            if obj.name in seen:
                raise _err(spec, "duplicate_objective", f"{obj.name} appears twice; SU2's "
                           "Python reader exits on that")
            seen.add(obj.name)
            out.append(obj)
        return tuple(out)

    def _decode_constraint(self, text: str, spec: Any) -> tuple:
        if text == "NONE":
            return ()
        out = []
        for term in text.split(";"):
            if not term:
                continue
            body, scale = self._split_scale(term, spec)
            sign = next((s for s in SIGNS if s in body), "=")
            pieces = body.strip("()").split(sign)
            if len(pieces) != 2:
                raise _err(spec, "bad_constraint", f"incorrect constraint definition {term!r}")
            out.append(Constraint(pieces[0], sign, read_py_float(pieces[1], spec), scale))
        return tuple(out)

    # ------------------------------------------------------------ encode
    def encode(self, value: Any, spec: Any) -> str:
        name = spec.name
        if name in ("OPT_BOUND_LOWER", "OPT_BOUND_UPPER"):
            return write_double(value, spec)
        items = as_sequence(one_as_list(value, (DesignVariable, Objective, Constraint)), spec, "a list")
        if name == "DEFINITION_DV":
            if not items:
                raise _err(spec, "empty_list", "SU2's Python reader cannot read an empty "
                           "DEFINITION_DV")
            return "; ".join(self._encode_dv(dv, spec) for dv in items)
        if name == "OPT_OBJECTIVE":
            if not items:
                raise _err(spec, "empty_list", "at least one objective is needed")
            names = [o.name if isinstance(o, Objective) else None for o in items]
            if len(set(names)) != len(names):
                raise _err(spec, "duplicate_objective", "an objective may appear once")
            return "; ".join(self._encode_term(o, spec, Objective) for o in items)
        if name == "OPT_CONSTRAINT":
            if not items:
                return "NONE"
            return "; ".join(self._encode_term(c, spec, Constraint) for c in items)
        raise _err(spec, "wrong_family", "not a Python-grammar key")

    def _encode_dv(self, dv: Any, spec: Any) -> str:
        if not isinstance(dv, DesignVariable):
            raise _err(spec, "wrong_type", f"expected DesignVariable, got {type(dv).__name__}")
        if dv.kind not in PY_DV_ID:
            raise _err(spec, "unknown_dv_kind", f"unknown design variable kind {dv.kind!r}")
        markers = as_sequence(dv.markers, spec, "a list of markers")
        params = as_sequence(dv.params, spec, "a list of parameters")
        if not markers or not params:
            raise _err(spec, "missing_field", f"{dv.kind} needs markers and parameters")
        ptexts = []
        for i, p in enumerate(params):
            if i == 0 and dv.kind in PY_FFD_KINDS:
                ptexts.append(write_name(p, spec, extra_forbidden=_FORBIDDEN))
            else:
                ptexts.append(write_double(p, spec))
        return (f"( {PY_DV_ID[dv.kind]}, {write_double(dv.scale, spec)} | "
                + ", ".join(write_name(m, spec, extra_forbidden=_FORBIDDEN) for m in markers)
                + " | " + ", ".join(ptexts) + " )")

    def _encode_term(self, term: Any, spec: Any, cls: type) -> str:
        if not isinstance(term, cls):
            raise _err(spec, "wrong_type", f"expected {cls.__name__}, got {type(term).__name__}")
        name = write_name(term.name, spec, extra_forbidden=_FORBIDDEN)
        if term.op is None:
            if cls is Constraint:
                raise _err(spec, "bad_constraint", f"{name}: a constraint needs <, > or =")
            text = name
        else:
            if term.op not in SIGNS:
                raise _err(spec, "bad_sign", f"{name}: sign must be <, > or =, got {term.op!r}")
            text = f"( {name} {term.op} {write_double(term.value, spec)} )"
        if term.scale is not None:
            text += f" * {write_double(term.scale, spec)}"
        return text

    # ------------------------------------------------------------- check
    def check(self, value: Any, spec: Any) -> list[Diagnostic]:
        if spec.name != "OPT_CONSTRAINT":
            return []
        names = [c.name for c in value]
        dups = sorted({n for n in names if names.count(n) > 1})
        return [Diagnostic("warning", "duplicate_constraint",
                           f"OPT_CONSTRAINT: {n} is given more than once; SU2's Python reader "
                           "keeps only the last", key=spec.name) for n in dups]


CODEC = PythonGrammarCodec()

__all__ = ["CODEC", "PythonGrammarCodec", "SIGNS"]
