"""Vocabulary-level checks of a CfgDocument against the SU2 v8.6 option table.

``check_document`` = the document's syntax diagnostics + per-key checks:
unknown key, invalid or wrongly-cased enum / YES / NO values, scalar
values with several tokens, numbers SU2's stream extraction rejects
(including values beyond the range of the option's C++ type, and
negative values of unsigned options, which SU2 wraps around), and a
warning for non-ASCII values.
The value rules mirror the ``COption*::SetValue`` classes of SU2 v8.6
for scalar, enum and bool options; list and structured options are left
to the codecs of phase P3.

Standard library only; no Qt.
"""
from __future__ import annotations

import math
import re

from .diagnostics import Diagnostic
from .document import CfgDocument

# libstdc++ ``istream >> double``: a numeric prefix is enough ("1.25abc"
# reads 1.25), but a dangling exponent ("1e", "1e+") fails, and so do
# "inf"/"nan" and a value beyond the double range ("1e309"; an underflow
# such as "1e-400" is accepted). Verified against SU2_CFD -d (T fixture).
_DOUBLE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_INT = re.compile(r"[+-]?\d+")

#: C++ integer type behind each integer option class of SU2 v8.6
#: (``CConfig::add...Option``; the option table's ``option_class``).
INT_KINDS = {
    "addUnsignedLongOption": "unsigned long",
    "addULongListOption": "unsigned long",
    "addULongArrayOption": "unsigned long",
    "addUnsignedShortOption": "unsigned short",
    "addUShortListOption": "unsigned short",
    "addUShortArrayOption": "unsigned short",
    "addLongOption": "long",
    "addIntegerOption": "int",
    "addShortListOption": "short",
}
#: Range of each type in the SU2 v8.6 win64 binary. Windows is LLP64:
#: ``long`` is 32 bits (measured: ``ITER= 4294967296`` is rejected as
#: "improper option value for type unsigned long"). On LP64 systems long
#: is wider; the narrower range keeps a file valid on both.
INT_RANGES = {
    "unsigned long": (0, 2**32 - 1),
    "unsigned short": (0, 2**16 - 1),
    "long": (-2**31, 2**31 - 1),
    "int": (-2**31, 2**31 - 1),
    "short": (-2**15, 2**15 - 1),
}

_SCALAR_TYPE_NAME = {"double": "su2double", "int": "integer", "bool": "bool",
                     "string": "string", "enum": "enum"}


def stream_reads_double(token: str) -> bool:
    m = _DOUBLE.match(token)
    if not m:
        return False
    rest = token[m.end():]
    if rest[:1] in ("e", "E") and "e" not in m.group(0).lower():
        return False  # dangling exponent: strtod leaves it, libstdc++ fails
    if math.isinf(float(m.group(0))):
        return False  # overflow: libstdc++ sets failbit
    return True


def stream_reads_int(token: str) -> bool:
    """The token has an integer prefix (the type's range is not checked;
    see :func:`int_problem`)."""
    return _INT.match(token) is not None


def int_kind(option_class: str | None) -> str | None:
    """The C++ integer type of an option class, e.g. ``"unsigned long"``."""
    return INT_KINDS.get(option_class or "")


def int_problem(token: str, option_class: str | None) -> tuple[str, str] | None:
    """What is wrong with ``token`` as a value of an integer option, or None.

    Mirrors libstdc++ ``istream >> T`` for the option's C++ type: the
    integer prefix is read; a magnitude beyond the type's range fails
    (``invalid_number``, SU2 rejects the file). For an unsigned type a
    minus sign is accepted and the value wraps around (``ITER= -1`` runs
    4294967295 iterations, ``MGLEVEL= -1`` crashes SU2): SU2 accepts the
    text, but never with the value the file shows, so it is reported as
    the error ``negative_unsigned``.
    """
    kind = int_kind(option_class)
    tname = kind or "integer"
    m = _INT.match(token)
    if m is None:
        return "invalid_number", f"improper option value for type {tname}: {token!r}"
    if kind is None:
        return None
    value = int(m.group(0))
    lo, hi = INT_RANGES[kind]
    if kind.startswith("unsigned"):
        if abs(value) > hi:
            return ("invalid_number", f"improper option value for type {tname}: {token!r} "
                    f"(the range is 0 to {hi})")
        if value < 0:
            return ("negative_unsigned", f"{token!r} is negative, but the option is an {tname}: "
                    f"SU2 reads it as {value % (hi + 1)}, not {value}")
        return None
    if not lo <= value <= hi:
        return ("invalid_number", f"improper option value for type {tname}: {token!r} "
                f"(the range is {lo} to {hi})")
    return None


def non_ascii(text: str) -> bool:
    return any(ord(ch) > 127 for ch in text)


def _default_table():
    try:
        from .options import load_options
    except ImportError:
        return None
    try:
        return load_options()
    except (OSError, ValueError):
        return None


def check_document(doc: CfgDocument, table=None, *, vocabulary: bool = True) -> list[Diagnostic]:
    """All diagnostics for ``doc``: syntax first, then vocabulary.

    ``table`` is an option table (``core.su2model.options.OptionTable``);
    when None the packaged v8.6 table is loaded if available. With
    ``vocabulary=False``, or when no table can be loaded, only syntax
    checks run (an info diagnostic says so in the latter case).
    """
    out = list(doc.diagnostics())
    if not vocabulary:
        return out
    if table is None:
        table = _default_table()
        if table is None:
            out.append(Diagnostic("info", "vocabulary_unavailable",
                                  "SU2 option table not available; vocabulary not checked",
                                  scope=doc.scope))
            return out
    seen: set[str] = set()
    for e in doc.entries():
        def diag(sev: str, code: str, msg: str) -> None:
            out.append(Diagnostic(sev, code, msg, key=e.name, line=e.line, scope=doc.scope))

        # exact match: SU2 compares bytes after ASCII upper-casing; the table's
        # lookup is case-insensitive, so the spelling is compared here.
        if not table.has(e.name) or table.get(e.name).name != e.name:
            hint = ""
            is_dep = getattr(table, "is_deprecated", None)
            note = is_dep(e.name) if is_dep else None
            if note:
                hint = f" ({note})" if isinstance(note, str) else " (deprecated)"
            diag("error", "unknown_key", f"invalid option name{hint}")
            continue
        if e.name in seen:  # duplicate: SU2 does not read its value
            continue
        seen.add(e.name)
        try:
            tokens = e.tokens
        except ValueError:
            continue  # empty value: already an error in the syntax diagnostics
        spec = table.get(e.name)
        _check_value(spec, tokens, diag, table)
        if non_ascii(e.value_text):
            diag("warning", "non_ascii_value",
                 "value contains non-ASCII characters: SU2_CFD on Windows cannot open a "
                 "file of that name, and SU2's Python scripts may fail to read the file; "
                 "the GUI does not write such values")
    return out


def _check_value(spec, tokens: list[str], diag, table) -> None:
    vt = spec.value_type
    if vt in _SCALAR_TYPE_NAME and len(tokens) != 1:
        diag("error", "multiple_values",
             f"multiple values for type {_SCALAR_TYPE_NAME[vt]}: {' '.join(tokens)}")
        return
    if vt == "bool":
        v = tokens[0]
        if v in ("YES", "NO"):
            return
        if v.upper() in ("YES", "NO"):
            diag("error", "bool_case", f"{v!r}: YES and NO are case-sensitive; write {v.upper()}")
        else:
            diag("error", "invalid_bool", f"improper option value for type bool: {v!r}")
    elif vt in ("enum", "enum_list"):
        allowed = spec.enum_values
        if not allowed:
            return
        if vt == "enum_list" and tokens == ["NONE"]:
            # COptionEnumList: a single NONE is the empty list (SU2 v8.6 accepts it for
            # all 12 enum-list options, C++ and Python reader; measured)
            return
        for v in tokens:
            if v in allowed:
                continue
            exact = [a for a in allowed if a.upper() == v.upper()]
            if exact:
                diag("error", "enum_case",
                     f"invalid option value {v!r}: enum values are case-sensitive; write {exact[0]}")
            else:
                dep = getattr(table, "deprecated_value", None)
                note = dep(spec.name, v) if dep else None
                extra = f" ({note})" if note else ""
                diag("error", "invalid_enum", f"invalid option value {v!r}{extra}")
    elif vt == "double":
        if not stream_reads_double(tokens[0]):
            diag("error", "invalid_number", f"improper option value for type su2double: {tokens[0]!r}")
    elif vt == "int":
        problem = int_problem(tokens[0], spec.option_class)
        if problem is not None:
            diag("error", *problem)
