"""Compare config values the way SU2 reads them (plan §8.1).

Two value texts of one key ``MATCH`` when SU2 would read the same value
from both, even if they are written differently (``(a,b)`` and
``( a, b )``; ``1.0`` and ``1.00``; ``NONE`` and ``( NONE )``).

How a pair is compared:

1. When the key has a codec, both texts are decoded and the typed
   values are compared. Numbers are compared as floats, names and enum
   values exactly; Python-only keys are compared through their Python
   grammar (``DRAG*0.001`` equals ``DRAG * 0.001``). If only one text
   decodes, the pair is ``WRONG_VALUE``.
2. Otherwise (unknown key, no codec yet, or neither text decodes) the
   texts are tokenized with SU2's tokenizer and compared token by token;
   two tokens that both read fully as numbers are compared as floats.

Diff classes: ``MATCH``, ``MISSING`` (in the reference ``doc_a`` only),
``WRONG_VALUE`` and ``EXTRA`` (in ``doc_b`` only).

Standard library only; no Qt.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .codecs import codec_for
from .codecs.base import CodecError
from .tokenizer import TokenizeError, tokenize_value

MATCH = "MATCH"
MISSING = "MISSING"
WRONG_VALUE = "WRONG_VALUE"
EXTRA = "EXTRA"
CLASSES = (MATCH, MISSING, WRONG_VALUE, EXTRA)


@dataclass(frozen=True)
class Diff:
    """One key of a document comparison. ``text_a``/``text_b`` are the raw
    value texts (``None`` where the key is absent)."""

    key: str
    cls: str
    text_a: str | None
    text_b: str | None


_NO_VALUE = object()


def _decode(spec: Any, text: str) -> Any:
    codec = codec_for(spec)
    if codec is None:
        return _NO_VALUE
    try:
        return codec.decode(text, spec)
    except CodecError:
        return _NO_VALUE


def _as_su2_reads(spec: Any, value: Any) -> Any:
    """What SU2 keeps of a decoded value. Bare markers of a one-value marker
    list (``MARKER_HEATFLUX= wall``) read as value 0.0 (P9 GB10). Extra entries of the last FFD box
    (more than 24 coordinates) or of the last FFD_DEGREE group (more than 3)
    are ignored by ``COptionFFDDef`` / ``COptionFFDDegree`` (P9 GB7; the
    codec warns ``ffd_box_size``), so ``( B, 24 coords, 0.0 )`` and
    ``( B, 24 coords )`` are one value."""
    vt = getattr(spec, "value_type", None)
    if not isinstance(value, tuple) or not value:
        return value
    if (getattr(spec, "option_class", None) == "addStringDoubleListOption"
            and all(hasattr(r, "values") for r in value)):
        # P9 GB10: a marker with no value is 0.0 in SU2, but only when no
        # marker of the list has one (COptionStringValuesList::SetValue,
        # option_structure.inl 1152-1207; dry runs: "wall_buildings" and
        # "( wall_buildings, wall_b2 )" ok, "( wall_buildings, 0.0, wall_b2 )"
        # rejected). Compared as (marker, floats).
        bare = all(not r.values for r in value)
        return tuple((r.marker, (0.0,) if bare else tuple(float(v) for v in r.values),
                      r.partner) for r in value)
    last = value[-1]
    if vt == "ffd_definition" and len(getattr(last, "coords", ())) > 24:
        return value[:-1] + (type(last)(last.tag, tuple(last.coords[:24])),)
    if vt == "ffd_degree" and isinstance(last, tuple) and len(last) > 3:
        return value[:-1] + (tuple(last[:3]),)
    return value


def _as_float(token: str) -> float | None:
    try:
        return float(token)
    except ValueError:
        return None


def _tokens_equal(text_a: str, text_b: str) -> bool:
    try:
        ta, tb = tokenize_value(text_a), tokenize_value(text_b)
    except TokenizeError:
        return text_a.strip() == text_b.strip()
    if len(ta) != len(tb):
        return False
    for a, b in zip(ta, tb):
        if a == b:
            continue
        fa, fb = _as_float(a), _as_float(b)
        if fa is None or fb is None or fa != fb:
            return False
    return True


def compare_values(key: str, text_a: str, text_b: str, table: Any) -> str:
    """``MATCH`` or ``WRONG_VALUE`` for two value texts of ``key``."""
    name = key.upper()
    spec = table.get(name) if table is not None and table.has(name) else None
    if spec is not None:
        va, vb = _decode(spec, text_a), _decode(spec, text_b)
        if va is not _NO_VALUE and vb is not _NO_VALUE:
            va, vb = _as_su2_reads(spec, va), _as_su2_reads(spec, vb)
            if va != vb and isinstance(va, str) and isinstance(vb, str):
                # a Python-only key decodes to its text: 1E-10 and 1e-10 are one number
                fa, fb = _as_float(va.strip()), _as_float(vb.strip())
                if fa is not None and fa == fb:
                    return MATCH
            return MATCH if va == vb else WRONG_VALUE
        if (va is _NO_VALUE) != (vb is _NO_VALUE) and codec_for(spec) is not None:
            return WRONG_VALUE
    return MATCH if _tokens_equal(text_a, text_b) else WRONG_VALUE


def compare_documents(doc_a: Any, doc_b: Any, table: Any) -> list[Diff]:
    """One :class:`Diff` per key of either document, in the order of
    ``doc_a`` followed by the keys only ``doc_b`` has.

    ``doc_a`` is the reference (e.g. the file as read), ``doc_b`` the
    candidate (e.g. the file as written back)."""
    keys_a, keys_b = list(doc_a.keys()), list(doc_b.keys())
    in_b = set(keys_b)
    out: list[Diff] = []
    for key in keys_a:
        ta = doc_a.entry(key).value_text
        if key not in in_b:
            out.append(Diff(key, MISSING, ta, None))
            continue
        tb = doc_b.entry(key).value_text
        out.append(Diff(key, compare_values(key, ta, tb, table), ta, tb))
    seen = set(keys_a)
    for key in keys_b:
        if key not in seen:
            out.append(Diff(key, EXTRA, None, doc_b.entry(key).value_text))
    return out


__all__ = ["Diff", "compare_values", "compare_documents", "MATCH", "MISSING", "WRONG_VALUE",
           "EXTRA", "CLASSES"]
