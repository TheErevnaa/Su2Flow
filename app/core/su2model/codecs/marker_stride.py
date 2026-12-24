"""Codec family 7 (plan §4.3): a marker followed by numbers.

Two grammars share this family:

* **Marker-value records** (``COptionStringValuesList``:
  ``addStringDoubleListOption``, ``addInletSpeciesOption``,
  ``addInletTurbOption``). A token that is fully numeric for C ``strtod``
  is a value; any other token starts a new marker (so ``1e`` and
  ``300abc`` are marker names, ``inf`` is a value that the stream then
  rejects). SU2 rejects a value before the first marker, unequal value
  counts, and, for ``addStringDoubleListOption`` keys
  (``MARKER_HEATFLUX``, ``MARKER_OUTLET`` ...), more than one value per
  marker. A marker with no value is accepted: for the one-value keys SU2
  then uses 0.0 (``CStringValuesListHelper<T>::resize`` value-initialises),
  so ``( wall )`` round-trips as written. ``( wall, notanumber )`` is two
  markers with 0.0 each in SU2 v8.6 (measured with a dry run); ``check``
  warns (``marker_value_defaulted``) when several markers have no value; for ``MARKER_INLET_SPECIES`` and
  ``MARKER_INLET_TURBULENT`` the values are then missing and ``check``
  reports ``marker_without_value`` (error).
* **Fixed-stride records** (``MARKER_INLET``/``MARKER_SUPERSONIC_INLET``/
  ``MARKER_LOAD``/``MARKER_DISPLACEMENT`` 6, ``MARKER_ENGINE_EXHAUST``/
  ``MARKER_HEATTRANSFER`` 3, ``MARKER_PERIODIC`` 11 with two markers,
  ``MARKER_ACTDISK*`` 8 with two markers). Positions are fixed, so a
  numeric marker name is accepted. A count not divisible by the stride
  is rejected ("must have a number of entries divisible by N").

Typed value: a ``tuple`` of :class:`MarkerRecord` ``(marker, values,
partner)``; ``partner`` is the donor marker of ``MARKER_PERIODIC`` and the
outlet marker of ``MARKER_ACTDISK*``. ``NONE`` is the empty tuple.

Encode writes ``( m1, v, ..., m2, v, ... )`` and ``( NONE )`` for the
empty list.

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any

from ..diagnostics import Diagnostic
from ._common import (MarkerRecord, as_sequence, one_as_list, is_none, is_numeric_token, paren_list,
                      read_double, tokens_of, write_double, write_name)
from .base import Codec, CodecError

# COptionStringValuesList classes; True when at most one value is allowed.
_VALUES_LIST = {
    "addStringDoubleListOption": True,
    "addInletSpeciesOption": False,
    "addInletTurbOption": False,
}
_TWO_MARKERS = ("periodic", "actdisk")


def is_values_list(spec: Any) -> bool:
    return spec.option_class in _VALUES_LIST


class MarkerStrideCodec(Codec):
    family = "marker_stride"

    # ------------------------------------------------------------ decode
    def decode(self, value_text: str, spec: Any) -> tuple:
        tokens = tokens_of(value_text, spec)
        if is_none(tokens):
            return ()
        if is_values_list(spec):
            return self._decode_values_list(tokens, spec)
        return self._decode_fixed(tokens, spec)

    def _decode_values_list(self, tokens: list[str], spec: Any) -> tuple:
        groups: list[list[str]] = []
        for tok in tokens:
            if is_numeric_token(tok):
                if not groups:
                    raise CodecError("value_before_marker", f"{spec.name} must begin with a "
                                     f"marker name, but starts with the value {tok!r}",
                                     key=spec.name)
                groups[-1].append(tok)
            else:
                groups.append([tok])
        counts = {len(g) - 1 for g in groups}
        if len(counts) > 1:
            raise CodecError("unequal_value_count", f"Unequal number of values defined for "
                             f"{spec.name}", key=spec.name)
        if _VALUES_LIST[spec.option_class] and counts.pop() > 1:
            raise CodecError("too_many_values", f"More than one value provided for "
                             f"\"string-value\" pair, in {spec.name}", key=spec.name)
        return tuple(MarkerRecord(g[0], tuple(read_double(t, spec) for t in g[1:]))
                     for g in groups)

    def _decode_fixed(self, tokens: list[str], spec: Any) -> tuple:
        n = spec.stride
        if len(tokens) % n:
            raise CodecError("stride", f"{spec.name}: must have a number of entries divisible "
                             f"by {n}", key=spec.name)
        two = spec.value_type in _TWO_MARKERS
        out = []
        for i in range(0, len(tokens), n):
            rec = tokens[i:i + n]
            start = 2 if two else 1
            out.append(MarkerRecord(rec[0], tuple(read_double(t, spec) for t in rec[start:]),
                                    rec[1] if two else None))
        return tuple(out)

    # ------------------------------------------------------------ encode
    def encode(self, value: Any, spec: Any) -> str:
        records = as_sequence(one_as_list(value, MarkerRecord), spec, "a list of MarkerRecord")
        if not records:
            return "( NONE )"
        values_list = is_values_list(spec)
        two = spec.value_type in _TWO_MARKERS
        out: list[str] = []
        counts = set()
        for rec in records:
            if not isinstance(rec, MarkerRecord):
                raise CodecError("wrong_type", f"expected MarkerRecord, got "
                                 f"{type(rec).__name__}", key=spec.name)
            marker = write_name(rec.marker, spec)
            values = as_sequence(rec.values, spec, "a list of numbers")
            if values_list:
                if is_numeric_token(marker):
                    raise CodecError("numeric_marker_name", f"{spec.name}: marker {marker!r} "
                                     "is a number; SU2 would read it as a value", key=spec.name)
                if not values and not _VALUES_LIST[spec.option_class]:
                    raise CodecError("marker_without_value", f"{spec.name}: marker {marker!r} "
                                     "has no value", key=spec.name)
                if _VALUES_LIST[spec.option_class] and len(values) > 1:
                    raise CodecError("too_many_values", f"{spec.name} takes one value per "
                                     f"marker, got {len(values)}", key=spec.name)
                counts.add(len(values))
                out.append(marker)
            else:
                want = spec.stride - (2 if two else 1)
                if len(values) != want:
                    raise CodecError("stride", f"{spec.name} takes {want} values per marker, "
                                     f"got {len(values)}", key=spec.name)
                out.append(marker)
                if two:
                    if rec.partner is None:
                        raise CodecError("missing_partner", f"{spec.name}: marker {marker!r} "
                                         "needs its second marker", key=spec.name)
                    out.append(write_name(rec.partner, spec))
            out.extend(write_double(v, spec) for v in values)
        if len(counts) > 1:
            raise CodecError("unequal_value_count", f"{spec.name}: every marker needs the same "
                             "number of values", key=spec.name)
        return paren_list(out)

    # ------------------------------------------------------------- check
    def check(self, value: Any, spec: Any) -> list[Diagnostic]:
        if (is_values_list(spec) and not _VALUES_LIST[spec.option_class]
                and any(not rec.values for rec in value)):
            return [Diagnostic("error", "marker_without_value",
                               f"{spec.name}: a marker without values is accepted by SU2 but "
                               "the values are then missing", key=spec.name)]
        if is_values_list(spec) and _VALUES_LIST[spec.option_class]:
            bare = [rec.marker for rec in value if not rec.values]
            if len(bare) > 1:
                # one bare marker is a deliberate shorthand (amsterdam.cfg); several
                # usually mean a mistyped number read as a marker name
                return [Diagnostic("warning", "marker_value_defaulted",
                                   f"{spec.name}: no value for {', '.join(bare)}; SU2 accepts "
                                   "this and uses 0.0 for each. A mistyped number (e.g. "
                                   "'notanumber', '3OO', '1e') is read as another marker name",
                                   key=spec.name)]
        return []


CODEC = MarkerStrideCodec()

__all__ = ["CODEC", "MarkerStrideCodec", "is_values_list"]
