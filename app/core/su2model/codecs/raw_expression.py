"""Codec family 13 (plan §4.3): raw expressions (``CUSTOM_OUTPUTS``,
``CUSTOM_OBJFUNC``).

Both are ``COptionString``: SU2 takes exactly one token ("multiple values
for type string" otherwise). An expression with spaces, ``:``, ``;``,
braces or commas therefore has to be written in single quotes, which the
tokenizer takes raw (plan §4.1).

Typed value:

* ``CUSTOM_OBJFUNC``: the expression as a ``str`` (without the quotes).
* ``CUSTOM_OUTPUTS``: a ``tuple`` of :class:`CustomOutput` records (name,
  type, expression, markers, coordinates), read the way SU2 reads them
  (:func:`parse_custom_outputs`).

Encode writes the bare text when it is one safe token, and ``'text'``
otherwise. Inside quotes the text may not contain ``'``, ``%`` (it would
start a comment, and the closing quote would then be lost), ``\\`` (line
continuation), a line break or Ctrl-Z; it may not be empty or start or
end with whitespace that SU2 would trim.

``CUSTOM_OUTPUTS`` grammar (v8.4 ``COutput::SetCustomOutputs``,
SU2_CFD/src/output/COutput.cpp:2091-2213; the v8.6.0 function, line 2214 of
the source tree in the WSL build, was read 2026-11-14 and is the same; the
v8.6 dry runs agree):

* functions are split at ``;`` (leading spaces and ``;`` skipped);
* ``name`` runs to a space or ``:``; spaces and ``:`` are skipped; the type
  runs to a space or ``{``; spaces and ``{`` are skipped; the expression
  runs to the first ``}``;
* the type is one of :data:`CUSTOM_OUTPUT_TYPES` (case-sensitive), else SU2
  stops: "Invalid operation type 'X', must be one of: AreaAvg, AreaInt,
  Function, Macro, MassFlowAvg, MassFlowInt, Probe" (dry run);
* ``Macro`` and ``Function`` end the function there (anything after the
  expression is ignored);
* the other types skip spaces, ``}`` and ``[``, read names split at spaces
  and commas up to ``]``, skip the ``]`` and go on reading in the same
  function, so any text after the ``]`` must be another record (a trailing
  space is rejected: "Invalid operation type ''", dry run);
* ``Probe`` takes coordinates, not markers: exactly nDim numbers read with
  ``std::stod`` (v8.4 CFlowOutput.cpp:897-901, a run-time error, not a dry
  run one).

Reading is lenient (a record keeps what SU2 reads, a value that SU2 rejects
raises ``CodecError``, so the file still opens with a diagnostic). An edited
value (records) is written in one canonical form,
``'n1 : AreaAvg{expr}[m1, m2]; n2 : Function{expr}'``, which SU2 accepts and
which reads back to the same records. An untouched value is written back
byte for byte by the document layer.

Standard library only; no Qt.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..check import stream_reads_double
from ..diagnostics import Diagnostic
from ._common import read_double, tokens_of, write_double
from .base import Codec, CodecError
from .scalar import check_bare_string

_QUOTED_FORBIDDEN = set("'%\\\n\r\x1a")

#: the operation types SU2 accepts, in SU2's order (COutput.cpp:2105-2113)
CUSTOM_OUTPUT_TYPES = ("Macro", "Function", "AreaAvg", "AreaInt", "MassFlowAvg",
                       "MassFlowInt", "Probe")
#: the types that read a marker list
MARKER_TYPES = ("AreaAvg", "AreaInt", "MassFlowAvg", "MassFlowInt")
#: characters a name, an expression or a marker may not hold on write (they
#: end the part in SU2's parser)
_NAME_FORBIDDEN = set(" :;{}[]")
_EXPR_FORBIDDEN = set(";{}")
_MARKER_FORBIDDEN = set(" ,;[]{}")


@dataclass(frozen=True)
class CustomOutput:
    """One ``CUSTOM_OUTPUTS`` entry. ``markers`` for the area and mass-flow
    types; ``coordinates`` for ``Probe`` (:class:`Float`, or the text when
    it is not a number); both empty for ``Macro`` and ``Function``."""
    name: str
    type: str
    expression: str
    markers: tuple[str, ...] = ()
    coordinates: tuple = ()


def parse_custom_outputs(text: str, key: str | None = "CUSTOM_OUTPUTS") -> tuple:
    """The records SU2 reads from the (unquoted) ``CUSTOM_OUTPUTS`` text."""
    functions: list[str] = []
    i, n = 0, len(text)
    while i < n:
        while i < n and text[i] in " ;":
            i += 1
        if i == n:
            break
        start = i
        while i < n and text[i] != ";":
            i += 1
        functions.append(text[start:i])
    out: list[CustomOutput] = []
    for fs in functions:
        j, m = 0, len(fs)
        while j < m:
            start = j
            while j < m and fs[j] not in " :":
                j += 1
            name = fs[start:j]
            while j < m and fs[j] in " :":
                j += 1
            start = j
            while j < m and fs[j] not in " {":
                j += 1
            typ = fs[start:j]
            if typ not in CUSTOM_OUTPUT_TYPES:
                raise CodecError("invalid_custom_output_type",
                                 f"CUSTOM_OUTPUTS: invalid operation type {typ!r}, must be one "
                                 f"of: {', '.join(sorted(CUSTOM_OUTPUT_TYPES))}", key=key)
            while j < m and fs[j] in " {":
                j += 1
            start = j
            while j < m and fs[j] != "}":
                j += 1
            expr = fs[start:j].strip(" ")
            if typ in ("Macro", "Function"):
                out.append(CustomOutput(name, typ, expr))
                break
            while j < m and fs[j] in " }[":
                j += 1
            items: list[str] = []
            while j < m and fs[j] != "]":
                start = j
                while j < m and fs[j] not in " ,]":
                    j += 1
                items.append(fs[start:j])
                while j < m and fs[j] in " ,":
                    j += 1
            if j < m:
                j += 1
            if typ == "Probe":
                coords = tuple(read_double(t, None) if stream_reads_double(t) else t
                               for t in items)
                out.append(CustomOutput(name, typ, expr, (), coords))
            else:
                out.append(CustomOutput(name, typ, expr, tuple(items)))
    return tuple(out)


def _field(rec: Any, name: str, default: Any = None) -> Any:
    if isinstance(rec, Mapping):
        return rec.get(name, default)
    return getattr(rec, name, default)


def _part(text: Any, what: str, forbidden: set, key: str) -> str:
    if not isinstance(text, str):
        raise CodecError("wrong_type", f"CUSTOM_OUTPUTS: the {what} must be text, got "
                         f"{type(text).__name__}", key=key)
    if not text.strip():
        raise CodecError("empty_value", f"CUSTOM_OUTPUTS: the {what} is empty", key=key)
    bad = sorted(ch for ch in set(text) if ch in forbidden or ch in _QUOTED_FORBIDDEN
                 or ord(ch) < 32)
    if bad:
        raise CodecError("unsafe_string", f"CUSTOM_OUTPUTS: the {what} {text!r} contains "
                         f"{''.join(bad)!r}, which ends that part in SU2's parser or cannot "
                         "be written in a quoted value", key=key)
    if text != text.strip():
        raise CodecError("unsafe_string", f"CUSTOM_OUTPUTS: leading or trailing whitespace "
                         f"in the {what} {text!r}", key=key)
    return text


def encode_custom_outputs(records: Any, key: str = "CUSTOM_OUTPUTS") -> str:
    """The canonical text (without quotes) of a list of records."""
    if isinstance(records, (str, bytes)) or not hasattr(records, "__iter__"):
        raise CodecError("wrong_type", "CUSTOM_OUTPUTS: expected a list of custom outputs",
                         key=key)
    records = list(records)
    if not records:
        raise CodecError("empty_value", "an empty value is fatal in SU2", key=key)
    parts = []
    for rec in records:
        typ = _field(rec, "type")
        if typ not in CUSTOM_OUTPUT_TYPES:
            raise CodecError("invalid_custom_output_type",
                             f"CUSTOM_OUTPUTS: invalid operation type {typ!r}, must be one of: "
                             f"{', '.join(CUSTOM_OUTPUT_TYPES)}", key=key)
        name = _part(_field(rec, "name"), "name", _NAME_FORBIDDEN, key)
        expr = _part(_field(rec, "expression"), "expression", _EXPR_FORBIDDEN, key)
        markers = tuple(_field(rec, "markers", ()) or ())
        coords = tuple(_field(rec, "coordinates", ()) or ())
        if markers and typ not in MARKER_TYPES:
            raise CodecError("custom_output_markers",
                             f"CUSTOM_OUTPUTS: {name}: a {typ} takes no markers", key=key)
        if coords and typ != "Probe":
            raise CodecError("custom_output_coordinates",
                             f"CUSTOM_OUTPUTS: {name}: only a Probe takes coordinates", key=key)
        text = f"{name} : {typ}{{{expr}}}"
        if typ in MARKER_TYPES and markers:
            text += "[" + ", ".join(_part(mk, "marker", _MARKER_FORBIDDEN, key)
                                    for mk in markers) + "]"
        elif typ == "Probe":
            if len(coords) not in (2, 3):
                raise CodecError("custom_output_coordinates",
                                 f"CUSTOM_OUTPUTS: probe {name} needs 2 or 3 coordinates "
                                 "(one per dimension, v8.4 CFlowOutput.cpp:897-899)", key=key)
            text += "[" + ", ".join(write_double(c, None) for c in coords) + "]"
        parts.append(text)
    return "; ".join(parts)


def _quoted(value: str, key: str) -> str:
    """``value`` as one bare token or in single quotes; else ``CodecError``."""
    try:
        return check_bare_string(value, key)
    except CodecError:
        pass
    if not value.strip():
        raise CodecError("empty_value", "an empty value is fatal in SU2", key=key)
    bad = sorted(ch for ch in set(value) if ch in _QUOTED_FORBIDDEN or ord(ch) < 32
                 and ch != "\t")
    if bad:
        raise CodecError("unsafe_string", f"{key}: the expression contains "
                         f"{''.join(bad)!r}, which cannot be written in a quoted value",
                         key=key)
    if value != value.strip():
        raise CodecError("unsafe_string", f"{key}: leading or trailing whitespace "
                         "would be lost", key=key)
    return f"'{value}'"


_NOT_USED = "Not used for this type"


def custom_outputs_fields() -> list[dict]:
    """Schema v1 ``fields`` of one ``CUSTOM_OUTPUTS`` record (the key has no
    owner object: the codec's records are the fields)."""
    no_markers = {t: _NOT_USED for t in CUSTOM_OUTPUT_TYPES if t not in MARKER_TYPES}
    return [
        {"name": "name", "type": "string", "label": "Output name",
         "help": "Name of the output on screen and in the history; a Macro is used as $name "
                 "in the expressions after it."},
        {"name": "type", "type": "enum", "label": "Operation",
         "allowed_values": list(CUSTOM_OUTPUT_TYPES),
         "help": "Macro (text substituted into later expressions), Function (of other "
                 "outputs), area or mass-flow average or integral over markers, or Probe (value "
                 "at the nearest point); SU2 rejects any other type (dry run)."},
        {"name": "expression", "type": "string", "label": "Expression",
         "help": "Expression of output fields and other custom outputs, e.g. "
                 "sqrt(pow(VELOCITY_X, 2) + pow(VELOCITY_Y, 2)); no ';', '{' or '}'."},
        {"name": "markers", "type": "marker_ref", "label": "Markers",
         "label_when": [{"field": "type", "labels": dict(no_markers)}],
         "help": "Markers the area or mass-flow operation works on."},
        {"name": "coordinates", "type": "float_list", "label": "Probe coordinates",
         "label_when": [{"field": "type", "labels": {
             t: _NOT_USED for t in CUSTOM_OUTPUT_TYPES if t != "Probe"}}],
         # the solver stores a US grid in feet (inches / 12, CPhysicalGeometry.cpp:103-113) and
         # compares the probe point with the stored coordinates (CFlowOutput.cpp:902), v8.6.0
         "unit": {"dimension": "length", "si": "m", "us": "ft"},
         "help": "x, y (and z in 3D) of the probe point, one per dimension. With US units the "
                 "point is in feet, although the grid file is in inches (v8.6.0 "
                 "CFlowOutput.cpp:898-902)."},
    ]


#: structured fields of raw-expression keys, for tools/build_schema.py
CODEC_FIELDS = {"CUSTOM_OUTPUTS": custom_outputs_fields}


class RawExpressionCodec(Codec):
    family = "raw_expression"

    def decode(self, value_text: str, spec: Any) -> Any:
        tokens = tokens_of(value_text, spec)
        if len(tokens) != 1:
            raise CodecError("multiple_values", f"{spec.name}: multiple values for type string; "
                             "write the expression in single quotes", key=spec.name)
        if spec.name == "CUSTOM_OUTPUTS":
            return parse_custom_outputs(tokens[0], spec.name)
        return tokens[0]

    def encode(self, value: Any, spec: Any) -> str:
        if spec.name == "CUSTOM_OUTPUTS" and not isinstance(value, str):
            return _quoted(encode_custom_outputs(value, spec.name), spec.name)
        if not isinstance(value, str):
            raise CodecError("wrong_type", f"expected a string, got {type(value).__name__}",
                             key=spec.name)
        out = _quoted(value, spec.name)
        if spec.name == "CUSTOM_OUTPUTS":
            parse_custom_outputs(value, spec.name)   # SU2 must read it
        return out

    def check(self, value: Any, spec: Any) -> list[Diagnostic]:
        if spec.name != "CUSTOM_OUTPUTS" or isinstance(value, str):
            return []
        out: list[Diagnostic] = []
        seen: set[str] = set()
        for rec in value or ():
            name, typ = _field(rec, "name"), _field(rec, "type")
            if typ in MARKER_TYPES and not _field(rec, "markers"):
                out.append(Diagnostic("warning", "custom_output_no_markers",
                                      f"CUSTOM_OUTPUTS: {name} ({typ}) names no marker; SU2 "
                                      "accepts it, but the output has no surface to work on",
                                      key=spec.name))
            if typ == "Probe":
                coords = _field(rec, "coordinates") or ()
                if len(coords) not in (2, 3) or not all(isinstance(c, float) for c in coords):
                    out.append(Diagnostic("warning", "custom_output_probe",
                                          f"CUSTOM_OUTPUTS: probe {name} needs one number per "
                                          "dimension; SU2 stops at run time otherwise (v8.4 "
                                          "CFlowOutput.cpp:897-901)", key=spec.name))
            if not name:
                out.append(Diagnostic("warning", "custom_output_no_name",
                                      f"CUSTOM_OUTPUTS: a {typ} has no name", key=spec.name))
            elif name in seen and typ != "Macro":
                out.append(Diagnostic("warning", "custom_output_duplicate",
                                      f"CUSTOM_OUTPUTS: the name {name} is used twice",
                                      key=spec.name))
            seen.add(name)
        return out


CODEC = RawExpressionCodec()

__all__ = ["CODEC", "CODEC_FIELDS", "CUSTOM_OUTPUT_TYPES", "CustomOutput", "MARKER_TYPES",
           "custom_outputs_fields",
           "RawExpressionCodec", "encode_custom_outputs", "parse_custom_outputs"]
