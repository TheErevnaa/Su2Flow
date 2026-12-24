"""Shared typed values and helpers of the structured codec families (P3).

**The typed-value convention.** Every structured family decodes to plain,
immutable Python data built from these pieces:

* **Numbers** are :class:`Float` (``double`` fields) or :class:`Int`
  (integer fields), defined once in ``codecs.scalar`` and re-exported
  here. They compare and compute like ``float`` / ``int`` but carry
  ``.text``, the token as it was read, so that decode -> encode writes
  ``1e-6`` back as ``1e-6`` and ``10`` as ``10``. A number without
  ``.text`` (or whose text is not a clean literal of the same value, such
  as SU2's lenient ``1.25abc``) is written in the canonical form of
  :func:`format_number`. Plain ``int``/``float`` are accepted on encode.
* **Names** (markers, FFD tags, output fields, file names, enum values)
  are exact ``str``; enum values are case-sensitive.
* **Sequences** are ``tuple``; an empty tuple is SU2's ``NONE`` sentinel
  where the option class has one. Encoders accept any sequence.
* **Records** are the small frozen dataclasses below.

**Errors.** ``decode`` raises :class:`CodecError` exactly where SU2's own
option parser (``COption*::SetValue``, or ``SU2/io/config.py`` for the
Python-only keys) rejects the value or crashes on it. ``check`` reports
problems of a value SU2's parser accepts (an ignored extra value, a
record with no value, a kind SU2 rejects after parsing). ``encode`` is
strict: it raises for anything the generator must not write.

Standard library only; no Qt.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from ..check import INT_RANGES, stream_reads_double, stream_reads_int
from ..diagnostics import Diagnostic
from ..tokenizer import TokenizeError, tokenize_value
from .base import CodecError
from .scalar import Float, Int, check_bare_string, format_number

_CLEAN_DOUBLE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\Z")
_CLEAN_INT = re.compile(r"[+-]?\d+\Z")
_DOUBLE_PREFIX = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_INT_PREFIX = re.compile(r"[+-]?\d+")

# C ``strtod`` syntax (decimal, hex float, inf/infinity, nan[(chars)]), used by
# SU2's ``IsNumericToken`` to tell marker names from values.
_STRTOD = re.compile(
    r"[+-]?(?:"
    r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?"
    r"|0[xX](?:[0-9a-fA-F]+\.?[0-9a-fA-F]*|\.[0-9a-fA-F]+)(?:[pP][+-]?\d+)?"
    r"|[iI][nN][fF](?:[iI][nN][iI][tT][yY])?"
    r"|[nN][aA][nN](?:\([0-9A-Za-z_]*\))?"
    r")")


# --------------------------------------------------------------- records
@dataclass(frozen=True)
class MarkerRecord:
    """A marker with its numbers (``marker_stride`` family).

    ``partner`` is the second marker of the two-marker layouts: the donor
    of ``MARKER_PERIODIC`` and the outlet of ``MARKER_ACTDISK*``; it is
    ``None`` elsewhere. ``values`` are the numbers after the marker(s).
    """

    marker: str
    values: tuple = ()
    partner: str | None = None


@dataclass(frozen=True)
class MarkerKindRecord:
    """A marker with an enum kind and its data (``MARKER_RIEMANN``,
    ``MARKER_GILES``, ``MARKER_WALL_FUNCTIONS``).

    ``values`` are numbers, except for ``NONEQUILIBRIUM_WALL_MODEL``,
    whose first value is a turbulence model name (``str``).
    """

    marker: str
    kind: str
    values: tuple = ()


@dataclass(frozen=True)
class WallSpeciesRecord:
    """One ``MARKER_WALL_SPECIES`` record: a marker and one
    ``(kind, value)`` pair per species, kind ``FLUX`` or ``VALUE``."""

    marker: str
    species: tuple = ()


@dataclass(frozen=True)
class FFDBox:
    """One ``FFD_DEFINITION`` box: its tag and 24 corner coordinates
    (8 corners x (x, y, z), in SU2's corner order)."""

    tag: str
    coords: tuple = ()


@dataclass(frozen=True)
class DesignVariable:
    """One ``DEFINITION_DV`` entry as ``SU2/io/config.py`` reads it.

    ``kind`` is the DV kind name (``HICKS_HENNE``, ``FFD_CONTROL_POINT_2D``
    ...); the file holds its numeric id. ``params`` starts with the FFD
    tag (``str``) for the FFD kinds; every other parameter is a number.
    """

    kind: str
    scale: Any
    markers: tuple = ()
    params: tuple = ()


@dataclass(frozen=True)
class Objective:
    """One ``OPT_OBJECTIVE`` term: ``NAME * scale`` or, as a penalty,
    ``( NAME op value ) * scale``. ``scale`` ``None`` means "not written"
    (SU2's Python reader then uses 1.0); ``op`` is ``<``, ``>``, ``=`` or
    ``None``."""

    name: str
    scale: Any = None
    op: str | None = None
    value: Any = None


@dataclass(frozen=True)
class Constraint:
    """One ``OPT_CONSTRAINT`` term ``( NAME op value ) * scale``.
    ``scale`` ``None`` means "not written" (read as 1.0)."""

    name: str
    op: str
    value: Any
    scale: Any = None


# ------------------------------------------------------------- tokens
def tokens_of(value_text: str, spec: Any) -> list[str]:
    """SU2's tokens, or ``CodecError`` (``empty_value``)."""
    try:
        return tokenize_value(value_text)
    except TokenizeError as exc:
        raise CodecError(exc.code, str(exc), key=_key(spec)) from None


def is_none(tokens: Sequence[str]) -> bool:
    """SU2's ``NONE`` sentinel: exactly one token ``NONE``."""
    return len(tokens) == 1 and tokens[0] == "NONE"


def split_groups(tokens: list[str], spec: Any) -> list[list[str]]:
    """Split at ``;`` tokens as SU2's ``;``-grouped options do."""
    if tokens[0] == ";":
        raise CodecError("leading_semicolon", f"{_key(spec)}: may not have beginning semicolon",
                         key=_key(spec))
    if tokens[-1] == ";":
        raise CodecError("trailing_semicolon", f"{_key(spec)}: may not have ending semicolon",
                         key=_key(spec))
    groups: list[list[str]] = [[]]
    for tok in tokens:
        if tok == ";":
            groups.append([])
        else:
            groups[-1].append(tok)
    return groups


def is_numeric_token(token: str) -> bool:
    """SU2's ``IsNumericToken``: the whole token parses with ``strtod``."""
    m = _STRTOD.match(token)
    return bool(m) and m.end() == len(token)


def _key(spec: Any) -> str | None:
    return getattr(spec, "name", None)


# ------------------------------------------------------------- numbers
def read_double(token: str, spec: Any, what: str = "su2double") -> Float:
    """A token read the way SU2's C++ stream reads a double."""
    if not stream_reads_double(token):
        raise CodecError("invalid_number", f"improper value for type {what}: {token!r}",
                         key=_key(spec))
    return Float(float(_DOUBLE_PREFIX.match(token).group(0)), token)


def read_int(token: str, spec: Any, what: str = "integer", kind: str | None = None, *,
             range_checked: bool = True) -> Int:
    """A token read the way SU2's C++ stream reads an integer.

    ``kind`` is the C++ type of the field (a key of ``check.INT_RANGES``).
    As for scalar options (``check.int_problem``): a magnitude beyond the
    type's range is rejected (SU2: "improper option value"); a negative
    value of an unsigned type decodes as written (SU2 accepts it and wraps
    it around) and ``int_field_problems`` reports it. ``range_checked=False``
    is for readers that ignore the stream state (``COptionFFDDegree``): SU2
    then accepts an out-of-range value too, so it also decodes as written.
    """
    if not stream_reads_int(token):
        raise CodecError("invalid_number", f"improper value for type {kind or what}: {token!r}",
                         key=_key(spec))
    value = int(_INT_PREFIX.match(token).group(0))
    if kind is not None and range_checked:
        lo, hi = INT_RANGES[kind]
        if (abs(value) > hi) if lo == 0 else not lo <= value <= hi:
            raise CodecError("invalid_number", f"improper option value for type {kind}: "
                             f"{token!r} (the range is {lo} to {hi})", key=_key(spec))
    return Int(value, token)


def int_field_problem(value: Any, kind: str | None) -> tuple[str, str] | None:
    """``negative_unsigned`` / ``invalid_number`` for an integer field value."""
    if kind is None or isinstance(value, bool) or not isinstance(value, int):
        return None
    lo, hi = INT_RANGES[kind]
    v = int(value)
    if lo == 0 and v < 0 and abs(v) <= hi:
        return ("negative_unsigned", f"{v} is negative, but the field is an {kind}: SU2 reads "
                f"it as {v % (hi + 1)}, not {v}")
    if not lo <= v <= hi:
        return ("invalid_number", f"{v} is out of range for type {kind} ({lo} to {hi})")
    return None


def int_field_problems(values: Iterable[Any], kind: str | None, spec: Any) -> list[Diagnostic]:
    """Errors for the integer fields of a decoded value (``check``)."""
    out = []
    for v in values:
        problem = int_field_problem(v, kind)
        if problem is not None:
            out.append(Diagnostic("error", problem[0], f"{_key(spec)}: {problem[1]}",
                                  key=_key(spec)))
    return out


def read_py_float(text: str, spec: Any) -> Float:
    """A value read with Python's ``float()`` (SU2's Python reader)."""
    try:
        value = float(text)
    except ValueError:
        raise CodecError("invalid_number", f"SU2's Python reader cannot read {text!r} as a number",
                         key=_key(spec)) from None
    return Float(value, text)


def write_double(value: Any, spec: Any) -> str:
    """Encode a number for a double field (scalar codec convention)."""
    key = _key(spec)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CodecError("wrong_type", f"expected a number, got {type(value).__name__}: {value!r}",
                         key=key)
    if not math.isfinite(value):
        raise CodecError("invalid_number", f"{value!r}: SU2 cannot read inf or nan", key=key)
    text = getattr(value, "text", None)
    if isinstance(text, str) and _CLEAN_DOUBLE.match(text) and float(text) == value:
        return text
    return format_number(value)


def write_int(value: Any, spec: Any, kind: str | None = None) -> str:
    """Encode a number for an integer field of C++ type ``kind`` (if given:
    a negative unsigned or out-of-range value is refused)."""
    key = _key(spec)
    if isinstance(value, bool) or not isinstance(value, int):
        if isinstance(value, float) and not isinstance(value, bool) and value.is_integer():
            value = int(value)
        else:
            raise CodecError("wrong_type", f"expected an integer, got {type(value).__name__}: "
                             f"{value!r}", key=key)
    problem = int_field_problem(value, kind)
    if problem is not None:
        raise CodecError(problem[0], problem[1], key=key)
    text = getattr(value, "text", None)
    if isinstance(text, str) and _CLEAN_INT.match(text) and int(text) == value:
        return text
    return format_number(int(value))


def write_name(name: Any, spec: Any, *, extra_forbidden: str = "") -> str:
    """A name (marker, tag, field, file, enum value) as one bare token."""
    text = check_bare_string(name, _key(spec))
    bad = sorted({ch for ch in text if ch in extra_forbidden})
    if bad:
        raise CodecError("unsafe_string", f"{text!r} contains {''.join(bad)!r}, which this "
                         "option's grammar uses as a separator", key=_key(spec))
    return text


def not_in_enum(value: str, spec: Any, allowed=None) -> CodecError:
    """The error SU2 gives for a value outside an enum map (same codes as
    the ``enum`` codec: ``enum_case`` when only the case differs)."""
    allowed = tuple(spec.enum_values or ()) if allowed is None else tuple(allowed)
    exact = [a for a in allowed if a.upper() == str(value).upper()]
    if exact:
        return CodecError("enum_case", f"invalid option value {value!r}: enum values are "
                          f"case-sensitive; write {exact[0]}", key=_key(spec))
    return CodecError("invalid_enum", f"invalid option value {value!r}; allowed: "
                      f"{', '.join(allowed)}", key=_key(spec))


def schema_offered(name: str) -> frozenset | None:
    """The values the widget schema offers for an enum key: its corrected
    ``allowed_values`` (``tools/build_schema.py`` SCHEMA_CORRECTIONS drops
    the values SU2 v8.6 rejects wherever it reads the key). ``values_hidden``
    values stay in ``allowed_values`` (schema.py), so they pass. None when
    the schema cannot be read or the key has no value list: then nothing is
    checked."""
    try:
        from ..schema import load_schema
        schema = load_schema()
        if not schema.has(name):
            return None
        sk = schema.get(name)
    except Exception:  # noqa: BLE001 - no schema (or one being regenerated): no check
        return None
    if sk.allowed_values is None:
        return None
    return frozenset(sk.allowed_values)


def not_offered(values: Iterable[str], spec: Any) -> list[Diagnostic]:
    """Strict write, one source of truth (P8): an enum value that SU2 v8.6's
    map has but the schema no longer offers is an error (``value_not_offered``).
    The file still reads (decode accepts it); validate reports it and write refuses."""
    offered = schema_offered(_key(spec) or "")
    if offered is None:
        return []
    bad = [v for v in values if v not in offered]
    if not bad:
        return []
    return [Diagnostic("error", "value_not_offered",
                       f"{_key(spec)}= {bad[0]}: SU2 v8.6 rejects this value wherever it reads "
                       "the key (it is dropped from the schema's allowed values, "
                       "tools/build_schema.py SCHEMA_CORRECTIONS); choose another value",
                       key=_key(spec))]


def as_sequence(value: Any, spec: Any, what: str = "a list") -> tuple:
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise CodecError("wrong_type", f"expected {what}, got {type(value).__name__}",
                         key=_key(spec))
    return tuple(value)


def one_as_list(value: Any, single: type | tuple[type, ...]) -> Any:
    """A single item for a list key is the list of that item (P9 GB5):
    ``"V1994m"`` -> ``("V1994m",)``, ``2`` -> ``(2,)``. A string is one
    value and is never split into characters; a bool is not a number.
    Anything else is returned unchanged."""
    if isinstance(value, bool) and bool not in (single if isinstance(single, tuple) else (single,)):
        return value
    return (value,) if isinstance(value, single) else value


def paren_list(items: Iterable[str]) -> str:
    """The canonical list style of plan §4.2: ``( a, b, c )``."""
    return "( " + ", ".join(items) + " )"


__all__ = [
    "Float", "Int", "format_number", "check_bare_string",
    "MarkerRecord", "MarkerKindRecord", "WallSpeciesRecord", "FFDBox", "DesignVariable",
    "Objective", "Constraint",
    "tokens_of", "is_none", "split_groups", "is_numeric_token",
    "int_field_problem", "int_field_problems", "read_double", "read_int", "read_py_float", "write_double", "write_int", "write_name",
    "as_sequence", "one_as_list", "paren_list", "not_in_enum", "schema_offered", "not_offered",
]
