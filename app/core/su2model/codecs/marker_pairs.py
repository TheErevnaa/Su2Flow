"""Codec family 6 (plan §4.3): marker pairs.

Keys: ``MARKER_ZONE_INTERFACE``, ``MARKER_CHT_INTERFACE``,
``MARKER_FLUID_INTERFACE``, ``MARKER_MIXINGPLANE_INTERFACE``,
``MARKER_CREATE_COPY`` (original, name of the copy; config_template.cfg
1564-1566) (``COptionStringList``) and ``MARKER_TURBOMACHINERY``
(``COptionTurboPerformance``: inflow, outflow per row).

Typed value: a ``tuple`` of 2-tuples ``(first, second)`` of marker names.
The empty tuple is ``NONE``.

SU2 behaviour (v8.6.0 dry runs):

* ``MARKER_TURBOMACHINERY`` with an odd count is rejected ("must have a
  number of entries divisible by 2"): decode raises ``stride``.
* The string-list keys accept an odd count; the last marker then has no
  partner. Decode keeps it as ``(name, None)``; encode refuses it,
  except for ``UNPAIRED_TAIL_KEYS`` (P9 GB9), which write it alone.
  ``check`` reports ``odd_marker_count`` as a **warning**, because SU2
  accepts the file: ``MARKER_CHT_INTERFACE`` and ``MARKER_FLUID_INTERFACE``
  make every listed marker an interface boundary (the odd one too),
  ``MARKER_CREATE_COPY`` passes the dry run (the copies are made on mesh
  read, which the dry run's stub mesh does not exercise),
  ``MARKER_MIXINGPLANE_INTERFACE`` gives the odd marker an interface index
  of its own, ``MARKER_ZONE_INTERFACE`` is accepted in a single-zone case.
  The one rejection is ``MARKER_ZONE_INTERFACE`` with ``MULTIZONE= YES``
  ("Number of markers in MARKER_ZONE_INTERFACE must be a multiple of 2",
  ``CConfig::SetnZone``) - a cross-key fact, outside this codec
  (``codecs.rules``: error ``zone_interface_odd``).

Encode writes ``( a1, b1, a2, b2 )`` and ``( NONE )`` for the empty list.

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any

from ..diagnostics import Diagnostic
from ._common import as_sequence, is_none, paren_list, tokens_of, write_name
from .base import Codec, CodecError


#: keys whose last marker may stand alone on write (P9 GB9). SU2 reads them
#: as a plain string list (CConfig.cpp 1645, 1657 ``addStringListOption``)
#: and gives every listed marker its interface kind (6345-6355); SU2's own
#: tests write a one-marker list in a zone file with the partner in the
#: other zone (fea_fsi/stat_fsi, sliding_interface/incompressible_steady).
#: MARKER_ZONE_INTERFACE (rejected odd with MULTIZONE= YES),
#: MARKER_MIXINGPLANE_INTERFACE (pairs form one interface) and
#: MARKER_TURBOMACHINERY (odd count rejected) keep the refusal.
UNPAIRED_TAIL_KEYS = frozenset({"MARKER_CHT_INTERFACE", "MARKER_FLUID_INTERFACE"})


class MarkerPairsCodec(Codec):
    family = "marker_pairs"

    def decode(self, value_text: str, spec: Any) -> tuple:
        tokens = tokens_of(value_text, spec)
        if is_none(tokens):
            return ()
        if len(tokens) % 2:
            if spec.value_type == "turbo_perf":
                raise CodecError("stride", f"{spec.name}: must have a number of entries "
                                 "divisible by 2", key=spec.name)
            tokens = tokens + [None]
        return tuple((tokens[i], tokens[i + 1]) for i in range(0, len(tokens), 2))

    def encode(self, value: Any, spec: Any) -> str:
        pairs = as_sequence(value, spec, "a list of marker pairs")
        if not pairs:
            return "( NONE )"
        names: list[str] = []
        for i, pair in enumerate(pairs):
            pair = as_sequence(pair, spec, "a marker pair")
            last = i == len(pairs) - 1
            if (len(pair) == 2 and pair[1] is None and last
                    and spec.name in UNPAIRED_TAIL_KEYS):
                names.append(write_name(pair[0], spec))
                continue
            if len(pair) != 2 or pair[1] is None:
                raise CodecError("odd_marker_count", f"{spec.name}: every marker needs a partner",
                                 key=spec.name)
            names.extend(write_name(m, spec) for m in pair)
        return paren_list(names)

    def check(self, value: Any, spec: Any) -> list[Diagnostic]:
        if value and value[-1][1] is None:
            extra = (" (SU2 rejects this with MULTIZONE= YES)"
                     if spec.name == "MARKER_ZONE_INTERFACE" else "")
            return [Diagnostic("warning", "odd_marker_count",
                               f"{spec.name} lists markers in pairs; {value[-1][0]!r} has no "
                               f"partner. SU2 accepts the list{extra}", key=spec.name)]
        return []


CODEC = MarkerPairsCodec()

__all__ = ["CODEC", "MarkerPairsCodec"]
