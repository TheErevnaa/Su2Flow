"""Codec family 8 (plan §4.3): marker + enum kind + values.

* ``MARKER_RIEMANN`` (``COptionRiemann``, stride 7): marker, kind, 5
  numbers. ``MARKER_GILES`` (``COptionGiles``, stride 9): marker, kind, 7
  numbers. A count not divisible by the stride and a kind outside the map
  (case-sensitive) are rejected.
* ``MARKER_WALL_FUNCTIONS`` (``COptionWallFunction``): marker, kind, then
  ``EQUILIBRIUM_WALL_MODEL`` / ``LOGARITHMIC_WALL_MODEL``: 2 numbers and 1
  integer; ``NONEQUILIBRIUM_WALL_MODEL``: a turbulence model name
  (``NONE``, ``SA``, ``SST``) and 1 number; other kinds: nothing. SU2
  rejects an unknown or missing kind ("Invalid wall function type"), a
  short record ("Additional information is missing") and a bad model.
  After parsing, SU2 v8.6 rejects ``ADAPTIVE_WALL_FUNCTION``,
  ``SCALABLE_WALL_FUNCTION`` and ``NONEQUILIBRIUM_WALL_MODEL`` for every
  solver tried (EULER, RANS, INC): ``check`` reports
  ``unsupported_wall_function`` (error).
* ``MARKER_WALL_SPECIES`` (``COptionWallSpecies``): marker, then one
  ``(FLUX|VALUE, number)`` pair per species. Markers are the non-numeric
  tokens that are not kinds. SU2 rejects an odd pair list and unequal
  species counts. Tokens before the first marker are silently ignored by
  SU2; decode drops them too.

Typed values: a ``tuple`` of :class:`MarkerKindRecord` ``(marker, kind,
values)`` for the first three keys, and of :class:`WallSpeciesRecord`
``(marker, ((kind, number), ...))`` for ``MARKER_WALL_SPECIES``. ``NONE``
is the empty tuple.

Encode writes ``( m1, KIND, v, ... )`` and ``( NONE )`` for the empty list.

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any

from ..diagnostics import Diagnostic
from ._common import (MarkerKindRecord, WallSpeciesRecord, as_sequence, one_as_list, int_field_problems,
                      is_none, is_numeric_token, not_in_enum, paren_list, read_double, read_int,
                      tokens_of, write_double, write_int, write_name)
from .base import Codec, CodecError

TURB_MODELS = ("NONE", "SA", "SST")
UNSUPPORTED_WALL_FUNCTIONS = ("ADAPTIVE_WALL_FUNCTION", "SCALABLE_WALL_FUNCTION",
                              "NONEQUILIBRIUM_WALL_MODEL")
# Extra entries after the kind: a layout string, d = double, i = integer, m = model.
_WF_LAYOUT = {"EQUILIBRIUM_WALL_MODEL": "ddi", "LOGARITHMIC_WALL_MODEL": "ddi",
              "NONEQUILIBRIUM_WALL_MODEL": "md"}


class MarkerEnumValuesCodec(Codec):
    family = "marker_enum_values"

    # ------------------------------------------------------------ decode
    def decode(self, value_text: str, spec: Any) -> tuple:
        tokens = tokens_of(value_text, spec)
        if is_none(tokens):
            return ()
        vt = spec.value_type
        if vt in ("riemann", "giles"):
            return self._decode_stride(tokens, spec)
        if vt == "wall_function":
            return self._decode_wall_functions(tokens, spec)
        if vt == "wall_species":
            return self._decode_wall_species(tokens, spec)
        raise CodecError("wrong_family", f"value type {vt!r} is not a marker-enum list",
                         key=spec.name)

    def _decode_stride(self, tokens, spec) -> tuple:
        n = spec.stride
        if len(tokens) % n:
            raise CodecError("stride", f"{spec.name}: must have a number of entries divisible "
                             f"by {n}", key=spec.name)
        out = []
        for i in range(0, len(tokens), n):
            rec = tokens[i:i + n]
            if rec[1] not in (spec.enum_values or ()):
                raise not_in_enum(rec[1], spec)
            out.append(MarkerKindRecord(rec[0], rec[1], tuple(read_double(t, spec)
                                                               for t in rec[2:])))
        return tuple(out)

    def _decode_wall_functions(self, tokens, spec) -> tuple:
        kinds = spec.enum_values or ()
        out, i = [], 0
        while i < len(tokens):
            marker = tokens[i]
            if i + 1 >= len(tokens) or tokens[i + 1] not in kinds:
                bad = tokens[i + 1] if i + 1 < len(tokens) else ""
                err = not_in_enum(bad, spec) if bad else None
                code = err.code if err is not None and err.code == "enum_case" else "invalid_enum"
                raise CodecError(code, f"{spec.name}: Invalid wall function type, {bad}, "
                                 f"encountered for marker {marker}", key=spec.name)
            kind = tokens[i + 1]
            layout = _WF_LAYOUT.get(kind, "")
            extra = tokens[i + 2:i + 2 + len(layout)]
            if len(extra) < len(layout):
                raise CodecError("missing_values", f"{spec.name}, marker {marker}, wall function "
                                 f"type {kind}: Additional information is missing.", key=spec.name)
            values = []
            for code, tok in zip(layout, extra):
                if code == "d":
                    values.append(read_double(tok, spec))
                elif code == "i":
                    values.append(read_int(tok, spec, kind="unsigned short"))
                else:
                    if tok not in TURB_MODELS:
                        raise CodecError("invalid_enum", f"{spec.name}: Invalid RANS turbulence "
                                         f"model {tok!r}", key=spec.name)
                    values.append(tok)
            out.append(MarkerKindRecord(marker, kind, tuple(values)))
            i += 2 + len(layout)
        return tuple(out)

    def _decode_wall_species(self, tokens, spec) -> tuple:
        kinds = spec.enum_values or ()
        starts = [i for i, t in enumerate(tokens) if not is_numeric_token(t) and t not in kinds]
        if not starts:
            raise CodecError("no_marker", f"{spec.name}: no valid markers found", key=spec.name)
        out, counts = [], set()
        for k, start in enumerate(starts):
            end = starts[k + 1] if k + 1 < len(starts) else len(tokens)
            entries = tokens[start + 1:end]
            if len(entries) % 2:
                raise CodecError("wall_species_pairs", f"{spec.name}: each marker must have pairs "
                                 "of (TYPE, value) entries", key=spec.name)
            counts.add(len(entries) // 2)
            if len(counts) > 1:
                raise CodecError("unequal_species_count", f"{spec.name}: all markers must specify "
                                 "the same number of species", key=spec.name)
            pairs = []
            for j in range(0, len(entries), 2):
                if entries[j] not in kinds:
                    raise not_in_enum(entries[j], spec)
                pairs.append((entries[j], read_double(entries[j + 1], spec)))
            out.append(WallSpeciesRecord(tokens[start], tuple(pairs)))
        return tuple(out)

    # ------------------------------------------------------------ encode
    def encode(self, value: Any, spec: Any) -> str:
        records = as_sequence(one_as_list(value, (MarkerKindRecord, WallSpeciesRecord)), spec,
                              "a list of records")
        if not records:
            return "( NONE )"
        vt = spec.value_type
        kinds = spec.enum_values or ()
        out: list[str] = []
        if vt == "wall_species":
            counts = set()
            for rec in records:
                if not isinstance(rec, WallSpeciesRecord):
                    raise CodecError("wrong_type", f"expected WallSpeciesRecord, got "
                                     f"{type(rec).__name__}", key=spec.name)
                marker = write_name(rec.marker, spec)
                if is_numeric_token(marker) or marker in kinds:
                    raise CodecError("reserved_name", f"{spec.name}: marker {marker!r} would be "
                                     "read as a value or a kind", key=spec.name)
                species = as_sequence(rec.species, spec, "a list of (kind, value) pairs")
                if not species:
                    raise CodecError("marker_without_value", f"{spec.name}: marker {marker!r} "
                                     "has no species", key=spec.name)
                counts.add(len(species))
                out.append(marker)
                for kind, val in species:
                    if kind not in kinds:
                        raise not_in_enum(kind, spec)
                    out += [kind, write_double(val, spec)]
            if len(counts) > 1:
                raise CodecError("unequal_species_count", f"{spec.name}: all markers must "
                                 "specify the same number of species", key=spec.name)
            return paren_list(out)
        for rec in records:
            if not isinstance(rec, MarkerKindRecord):
                raise CodecError("wrong_type", f"expected MarkerKindRecord, got "
                                 f"{type(rec).__name__}", key=spec.name)
            if rec.kind not in kinds:
                raise not_in_enum(rec.kind, spec)
            values = as_sequence(rec.values, spec, "a list of values")
            out += [write_name(rec.marker, spec), rec.kind]
            if vt == "wall_function":
                if rec.kind in UNSUPPORTED_WALL_FUNCTIONS:
                    raise CodecError("unsupported_wall_function", _unsupported(rec.kind),
                                     key=spec.name)
                layout = _WF_LAYOUT.get(rec.kind, "")
                if len(values) != len(layout):
                    raise CodecError("wrong_count", f"{spec.name}: {rec.kind} takes "
                                     f"{len(layout)} values, got {len(values)}", key=spec.name)
                for code, v in zip(layout, values):
                    if code == "d":
                        out.append(write_double(v, spec))
                    elif code == "i":
                        out.append(write_int(v, spec, "unsigned short"))
                    else:
                        if v not in TURB_MODELS:
                            raise CodecError("invalid_enum", f"invalid turbulence model {v!r}",
                                             key=spec.name)
                        out.append(v)
            else:
                want = spec.stride - 2
                if len(values) != want:
                    raise CodecError("stride", f"{spec.name} takes {want} values after the kind, "
                                     f"got {len(values)}", key=spec.name)
                out.extend(write_double(v, spec) for v in values)
        return paren_list(out)

    # ------------------------------------------------------------- check
    def check(self, value: Any, spec: Any) -> list[Diagnostic]:
        if spec.value_type != "wall_function":
            return []
        out = [Diagnostic("error", "unsupported_wall_function", _unsupported(rec.kind),
                          key=spec.name)
               for rec in value if rec.kind in UNSUPPORTED_WALL_FUNCTIONS]
        # the integer field (unsigned short): SU2 accepts -3 and wraps it (measured)
        ints = [v for rec in value
                for code, v in zip(_WF_LAYOUT.get(rec.kind, ""), rec.values) if code == "i"]
        return out + int_field_problems(ints, "unsigned short", spec)


def _unsupported(kind: str) -> str:
    return (f"MARKER_WALL_FUNCTIONS: SU2 v8.6 rejects {kind} (\"use NONE, "
            "STANDARD_WALL_FUNCTION or EQUILIBRIUM_WALL_MODEL\")")


CODEC = MarkerEnumValuesCodec()

__all__ = ["CODEC", "MarkerEnumValuesCodec", "UNSUPPORTED_WALL_FUNCTIONS", "TURB_MODELS"]
