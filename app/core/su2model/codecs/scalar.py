"""Codec family 1 (plan §4.3): scalar options.

Covers the option table's ``scalar`` family, by ``spec.value_type``:

=========  ============================  ======================================
type       typed value                   SU2 v8.6 reading (``COption*``)
=========  ============================  ======================================
double     :class:`Float` (a ``float``)  C++ stream: a numeric prefix is enough
                                         (``1.25abc`` reads 1.25); ``1e``,
                                         ``inf``, ``nan``, ``abc`` are rejected
int        :class:`Int` (an ``int``)     C++ stream: ``[+-]digits`` prefix
                                         (``10.5`` reads 10, ``0x10`` reads 0),
                                         within the range of the option's C++
                                         type (``check.INT_RANGES``); SU2
                                         wraps a negative unsigned value:
                                         decoded as written, an error in
                                         ``check``, refused by ``encode``
bool       ``bool``                      ``YES`` / ``NO``, case-sensitive
string     ``str``                       one token (a value in single quotes is
                                         one raw token)
python     ``str`` (the raw value text)  Python-only option; the solver does
                                         not read it
=========  ============================  ======================================

Every scalar option takes exactly one token; two or more are rejected by
SU2 (``multiple_values``). An empty value is fatal (``empty_value``).

**Numbers keep the text they were read from.** ``decode`` returns a
:class:`Float` / :class:`Int`, which compare and compute like plain
``float`` / ``int`` but carry ``.text``, the token as written. ``encode``
writes ``.text`` back when it is a clean number literal equal to the value,
so ``1e-6`` stays ``1e-6`` and ``10`` stays ``10``. Any other number is
formatted canonically (:func:`format_number`): ``int`` as digits,
``float`` with Python's shortest round-trip ``repr`` and the exponent's
leading zeros removed (``1e-06`` -> ``1e-6``). A lenient reading such as
``1.25abc`` is not written back: its value ``1.25`` is.

**Strings are written bare.** SU2's C++ reader would take a single-quoted
value raw, but SU2's Python reader keeps the quotes as part of the value,
so a quoted string would read differently in the two readers (plan §4.2).
A string that needs quoting (a delimiter, ``%``, ``\\``, ``;``, ``'``, ``=``,
a control character, or nothing at all) is an encode error, and so is a
non-ASCII string (``non_ascii_value``: SU2_CFD on Windows cannot open such
a file name and SU2's Python reader may fail on the file). An imported
non-ASCII value is only a warning (``check_document``).

Standard library only; no Qt.
"""
from __future__ import annotations

import math
import re
from typing import Any

from ..check import INT_RANGES, int_kind, int_problem, non_ascii, stream_reads_double
from ..diagnostics import Diagnostic
from ..tokenizer import DELIMITERS, TokenizeError, c_trim, tokenize_value
from .base import Codec, CodecError

#: A clean number literal (what ``encode`` writes back from ``.text``).
_CLEAN_DOUBLE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\Z")
_CLEAN_INT = re.compile(r"[+-]?\d+\Z")
_DOUBLE_PREFIX = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_INT_PREFIX = re.compile(r"[+-]?\d+")
#: characters a bare string value may not contain
_STRING_FORBIDDEN = set(DELIMITERS) | set("%\\;'=") | {"\x1a"}


class Float(float):
    """A ``float`` that remembers the token it was read from (``.text``)."""

    text: str | None

    def __new__(cls, value: float, text: str | None = None):
        obj = super().__new__(cls, value)
        obj.text = text
        return obj

    def __repr__(self) -> str:
        return f"Float({float(self)!r}, {self.text!r})"


class Int(int):
    """An ``int`` that remembers the token it was read from (``.text``)."""

    text: str | None

    def __new__(cls, value: int, text: str | None = None):
        obj = super().__new__(cls, value)
        obj.text = text
        return obj

    def __repr__(self) -> str:
        return f"Int({int(self)!r}, {self.text!r})"


def _scientific(plain: str) -> str | None:
    """``"12500000.0"`` -> ``"1.25e+7"`` (same digits, no digit lost)."""
    sign = "-" if plain.startswith("-") else ""
    whole, _, frac = plain.lstrip("-").partition(".")
    if frac.strip("0"):
        return None   # a fraction below the units: keep the plain form
    digits = whole.rstrip("0")
    if not digits:
        return None
    exp = len(whole) - 1
    mant = digits[0] + ("." + digits[1:] if len(digits) > 1 else "")
    return f"{sign}{mant}e+{exp}"


def format_number(value: int | float) -> str:
    """Canonical text of a number: digits for ``int``; for ``float`` the
    shortest round-trip ``repr`` with the exponent's leading zeros removed."""
    if isinstance(value, bool):
        raise TypeError("bool is not a number here")
    if isinstance(value, int):
        return str(int(value))
    text = repr(float(value))
    if "e" not in text and "inf" not in text and "nan" not in text and abs(value) >= 1e6:
        # P9 GB7: 1e10 prints as "1e+10", not "10000000000.0" (repr goes
        # scientific only from 1e16); the shorter of the two forms wins
        sci = _scientific(text)
        if sci is not None and len(sci) < len(text) and float(sci) == float(value):
            text = sci
    if "e" in text:
        mant, exp = text.split("e")
        sign = exp[0] if exp[:1] in "+-" else ""
        digits = exp.lstrip("+-").lstrip("0") or "0"
        text = f"{mant}e{sign}{digits}"
    return text


def _one_token(value_text: str, spec: Any) -> str:
    try:
        tokens = tokenize_value(value_text)
    except TokenizeError as exc:
        raise CodecError(exc.code, str(exc), key=spec.name) from None
    if len(tokens) != 1:
        raise CodecError("multiple_values",
                         f"a {spec.value_type} option takes one value, got {len(tokens)}: "
                         + " ".join(tokens), key=spec.name)
    return tokens[0]


def check_bare_string(text: str, key: str | None = None) -> str:
    """``text`` if it can be written as one bare token; else ``CodecError``."""
    if not isinstance(text, str):
        raise CodecError("wrong_type", f"expected a string, got {type(text).__name__}", key=key)
    if not text:
        raise CodecError("empty_value", "an empty value is fatal in SU2", key=key)
    bad = sorted({ch for ch in text if ch in _STRING_FORBIDDEN or ord(ch) < 32 or ord(ch) == 127})
    if bad:
        raise CodecError("unsafe_string",
                         f"{text!r} contains {''.join(bad)!r}, which SU2's readers split, "
                         "drop or read differently; it cannot be written as one value", key=key)
    if non_ascii(text):
        raise CodecError("non_ascii_value",
                         f"{text!r} contains non-ASCII characters: SU2_CFD on Windows cannot "
                         "open such a file name and SU2's Python scripts may fail to read the "
                         "file; use ASCII only", key=key)
    return text


#: Python-only scalar keys that SU2's scripts convert (P9 GB6), with the
#: place that converts them (SU2 v8.6.0 ``bin``):
#:
#: * ``int``: OPT_ITERATIONS (shape_optimization.py:215 ``int()``),
#:   NUMBER_PART (SU2/io/config.py:480 ``int()`` on read), NZONES
#:   (SU2/io/tools.py:1092 ``int()``, SU2/eval/gradients.py:823 ``range``);
#: * ``float``: OPT_ACCURACY (shape_optimization.py:228), OPT_GRADIENT_FACTOR
#:   (SU2/eval/design.py:244), FIN_DIFF_STEP (SU2/io/config.py:470 on read);
#: * ``yesno``: OPT_COMBINE_OBJECTIVE (SU2/eval/design.py:340 ``== "YES"``;
#:   any other text silently means NO).
#:
#: The typed value read from a file stays the raw text (lenient read);
#: encode takes the natural Python value (an ``int``, a number, a ``bool``)
#: or a text the script converts, and refuses anything else.
PYTHON_SCALAR_TYPES: dict[str, str] = {
    "OPT_ITERATIONS": "int", "NUMBER_PART": "int", "NZONES": "int",
    "OPT_ACCURACY": "float", "OPT_GRADIENT_FACTOR": "float", "FIN_DIFF_STEP": "float",
    "OPT_COMBINE_OBJECTIVE": "yesno",
}


def _python_text_problem(text: str, kind: str) -> str | None:
    """Why SU2's Python scripts cannot convert ``text`` (None: they can)."""
    t = c_trim(text)
    if kind == "yesno":
        return None if t in ("YES", "NO") else "SU2's Python scripts read anything but YES as NO"
    try:
        int(t) if kind == "int" else float(t)
    except ValueError:
        return f"SU2's Python scripts stop: {'int' if kind == 'int' else 'float'}() cannot read it"
    if kind == "float" and not math.isfinite(float(t)):
        return "not a finite number"
    return None


def _encode_python_typed(value: Any, kind: str, key: str) -> str:
    if kind == "yesno":
        if isinstance(value, bool):
            return "YES" if value else "NO"
        if isinstance(value, str) and c_trim(value) in ("YES", "NO"):
            return c_trim(value)
        raise CodecError("wrong_type", f"expected True or False (YES / NO), got {value!r}", key=key)
    if isinstance(value, bool):
        raise CodecError("wrong_type", f"expected {'an int' if kind == 'int' else 'a number'}, "
                         "got bool", key=key)
    if kind == "int":
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, int):
            return format_number(value)
    elif isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise CodecError("invalid_number", f"{value!r} is not a finite number", key=key)
        return format_number(value)
    if isinstance(value, str):
        problem = _python_text_problem(value, kind)
        if problem is None:
            return c_trim(value)
        raise CodecError("invalid_number", f"{value!r}: {problem}", key=key)
    raise CodecError("wrong_type", f"expected {'an int' if kind == 'int' else 'a number'}, got "
                     f"{type(value).__name__}", key=key)


class ScalarCodec(Codec):
    family = "scalar"

    # ------------------------------------------------------------ decode
    def decode(self, value_text: str, spec: Any) -> Any:
        vt = spec.value_type
        if vt == "python":
            raw = c_trim(value_text)
            if not raw:
                raise CodecError("empty_value", "an empty value is fatal in SU2", key=spec.name)
            return raw
        token = _one_token(value_text, spec)
        if vt == "double":
            if not stream_reads_double(token):
                raise CodecError("invalid_number",
                                 f"improper option value for type su2double: {token!r}",
                                 key=spec.name)
            return Float(float(_DOUBLE_PREFIX.match(token).group(0)), token)
        if vt == "int":
            problem = int_problem(token, getattr(spec, "option_class", None))
            if problem is not None and problem[0] != "negative_unsigned":
                raise CodecError(*problem, key=spec.name)
            # a negative unsigned value decodes as written; check() reports it
            return Int(int(_INT_PREFIX.match(token).group(0)), token)
        if vt == "bool":
            if token == "YES":
                return True
            if token == "NO":
                return False
            if token.upper() in ("YES", "NO"):
                raise CodecError("bool_case",
                                 f"{token!r}: YES and NO are case-sensitive; write {token.upper()}",
                                 key=spec.name)
            raise CodecError("invalid_bool", f"improper option value for type bool: {token!r}",
                             key=spec.name)
        if vt == "string":
            return token
        raise CodecError("wrong_family", f"value type {vt!r} is not a scalar", key=spec.name)

    # ------------------------------------------------------------ encode
    def encode(self, value: Any, spec: Any) -> str:
        vt = spec.value_type
        key = spec.name
        if vt == "double":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise CodecError("wrong_type",
                                 f"expected a number, got {type(value).__name__}", key=key)
            try:
                as_float = float(value)
            except OverflowError:  # an int beyond the double range
                as_float = math.inf
            if not math.isfinite(as_float):
                raise CodecError("invalid_number",
                                 f"{value!r}: SU2 cannot read inf, nan or a number beyond "
                                 "the double range", key=key)
            text = getattr(value, "text", None)
            if isinstance(text, str) and _CLEAN_DOUBLE.match(text) \
                    and stream_reads_double(text) and float(text) == as_float:
                return text
            return format_number(value)
        if vt == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise CodecError("wrong_type",
                                 f"expected an int, got {type(value).__name__}", key=key)
            kind = int_kind(getattr(spec, "option_class", None))
            if kind is not None:
                lo, hi = INT_RANGES[kind]
                if value < 0 and lo == 0:
                    raise CodecError("negative_unsigned",
                                     f"{int(value)} is negative, but the option is an {kind}; "
                                     "SU2 would wrap it around", key=key)
                if not lo <= value <= hi:
                    raise CodecError("invalid_number",
                                     f"{int(value)} is out of range for type {kind} "
                                     f"({lo} to {hi})", key=key)
            text = getattr(value, "text", None)
            if isinstance(text, str) and _CLEAN_INT.match(text) and int(text) == value:
                return text
            return format_number(value)
        if vt == "bool":
            if not isinstance(value, bool):
                raise CodecError("wrong_type",
                                 f"expected True or False, got {type(value).__name__}", key=key)
            return "YES" if value else "NO"
        if vt == "string":
            return check_bare_string(value, key)
        if vt == "python":
            kind = PYTHON_SCALAR_TYPES.get(key)
            if kind is not None:
                return _encode_python_typed(value, kind, key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return format_number(value)  # a number is its own text
            if not isinstance(value, str):
                raise CodecError("wrong_type",
                                 f"expected a string, got {type(value).__name__}", key=key)
            for ch in ("\n", "\r", "%", "\\", "\x1a"):
                if ch in value:
                    raise CodecError("unsafe_string",
                                     f"{value!r} contains {ch!r}, which SU2's readers do not "
                                     "keep in a value", key=key)
            text = c_trim(value)
            try:
                tokenize_value(" " + text)
            except TokenizeError:
                raise CodecError("empty_value", "an empty value is fatal in SU2", key=key) from None
            return text
        raise CodecError("wrong_family", f"value type {vt!r} is not a scalar", key=key)

    # ------------------------------------------------------------- check
    def check(self, value: Any, spec: Any) -> list[Diagnostic]:
        """A negative value of an unsigned option: SU2 accepts the text but
        wraps it around (``ITER= -1`` reads 4294967295).

        A Python-only number or YES/NO key (``PYTHON_SCALAR_TYPES``) whose
        text the Python scripts cannot convert: a warning, since SU2_CFD
        ignores the key (encode refuses such a value)."""
        if spec.value_type == "python":
            kind = PYTHON_SCALAR_TYPES.get(spec.name)
            if kind is not None and isinstance(value, str) and _python_text_problem(value, kind):
                return [Diagnostic("warning", "python_value_type",
                                   f"{spec.name}= {value}: {_python_text_problem(value, kind)}",
                                   key=spec.name)]
            return []
        if spec.value_type != "int" or isinstance(value, bool) or not isinstance(value, int):
            return []
        token = getattr(value, "text", None) or str(int(value))
        problem = int_problem(token, getattr(spec, "option_class", None))
        if problem is not None and problem[0] == "negative_unsigned":
            return [Diagnostic("error", problem[0], problem[1], key=spec.name)]
        return []


CODEC = ScalarCodec()

__all__ = ["CODEC", "Float", "Int", "ScalarCodec", "check_bare_string", "format_number"]
