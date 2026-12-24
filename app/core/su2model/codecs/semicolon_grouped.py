"""Codec family 10 (plan §4.3): ``;``-grouped values.

``;`` is its own token in SU2's tokenizer; these options split on it.
A leading or trailing ``;`` is rejected; ``NONE`` is the empty tuple.

* ``FFD_DEFINITION`` (``COptionFFDDef``): per box a tag and 24 corner
  coordinates (25 tokens). Typed value: ``tuple`` of :class:`FFDBox`.
  A wrong count in any box but the last is rejected (decode raises
  ``ffd_box_size``). A wrong count in the last (or only) box is accepted
  by SU2 v8.6.0 (dry runs with 24 and 26 tokens): a missing coordinate is
  read past the list, an extra one is ignored. Decode keeps such a box
  and ``check`` reports ``ffd_box_size`` (error when short, warning when
  long). (The crash plan §4.4 attributes to the box size comes from
  ``FFD_DEFINITION`` without ``FFD_DEGREE``: rule ``ffd_degree_missing``.)
* ``FFD_DEGREE`` (``COptionFFDDegree``): per box 3 integers. Typed value:
  ``tuple`` of 3-tuples of :class:`Int`. A wrong count in a non-last
  group is rejected (decode raises ``ffd_degree_size``); a last group of 2
  or 4 is accepted by SU2 (the third degree is then read past the list, or
  the fourth is ignored): decode keeps it and ``check`` reports
  ``ffd_degree_size`` (error). The group count against ``FFD_DEFINITION``
  is a cross-key rule (``codecs.rules``).
* ``DV_PARAM`` (``COptionDVParam``): one group per design variable.
  Typed value: ``tuple`` of tuples; an entry is a :class:`Float` when the
  token is a plain decimal number and a ``str`` otherwise (the FFD tag,
  or ``NONE``-like words). How many entries a group needs depends on
  ``DV_KIND``: that is checked in ``codecs.rules`` (``dv_param_*``).

Encode writes ``( a, b, c ); ( d, e, f )``. SU2's Python reader removes
whitespace, splits ``DV_PARAM`` on ``;`` and strips the parentheses, so
the form suits both readers. Empty: ``FFD_DEFINITION``/``FFD_DEGREE``
write ``NONE``; ``DV_PARAM`` refuses (the Python reader would call
``float('NONE')``).

Standard library only; no Qt.
"""
from __future__ import annotations

import re
from typing import Any

from ..diagnostics import Diagnostic
from ._common import (FFDBox, as_sequence, one_as_list, int_field_problems, is_none, read_double, read_int,
                      split_groups, tokens_of, write_double, write_int, write_name)
from .base import Codec, CodecError

_PLAIN_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\Z")
FFD_BOX_TOKENS = 25
FFD_DEGREE_SIZE = 3


def _groups_text(groups: list[list[str]]) -> str:
    return "; ".join("( " + ", ".join(g) + " )" for g in groups)


class SemicolonGroupedCodec(Codec):
    family = "semicolon_grouped"

    # ------------------------------------------------------------ decode
    def decode(self, value_text: str, spec: Any) -> tuple:
        tokens = tokens_of(value_text, spec)
        if is_none(tokens):
            return ()
        groups = split_groups(tokens, spec)
        vt = spec.value_type
        if vt == "ffd_definition":
            out = []
            for k, g in enumerate(groups):
                if len(g) != FFD_BOX_TOKENS and k < len(groups) - 1:
                    raise CodecError("ffd_box_size", f"{spec.name}: FFD box {k + 1} has "
                                     f"{len(g)} entries; a box is a tag and 24 coordinates",
                                     key=spec.name)
                out.append(FFDBox(g[0], tuple(read_double(t, spec) for t in g[1:])))
            return tuple(out)
        if vt == "ffd_degree":
            for k, g in enumerate(groups[:-1]):
                if len(g) != FFD_DEGREE_SIZE:
                    raise CodecError("ffd_degree_size", f"{spec.name}: a FFD degree in the "
                                     "configuration file has the wrong number of parameters",
                                     key=spec.name)
            # COptionFFDDegree ignores the stream state: SU2 accepts a negative or
            # out-of-range degree without a message (measured), so both decode as
            # written and check() reports them
            return tuple(tuple(read_int(t, spec, kind="unsigned short", range_checked=False)
                               for t in g) for g in groups)
        if vt == "dv_param":
            return tuple(tuple(read_double(t, spec) if _PLAIN_NUMBER.match(t) else t for t in g)
                         for g in groups)
        raise CodecError("wrong_family", f"value type {vt!r} is not ;-grouped", key=spec.name)

    # ------------------------------------------------------------ encode
    def encode(self, value: Any, spec: Any) -> str:
        items = as_sequence(one_as_list(value, FFDBox), spec, "a list of groups")
        vt = spec.value_type
        if not items:
            if vt == "dv_param":
                raise CodecError("empty_list", "DV_PARAM needs one group per design variable",
                                 key=spec.name)
            return "NONE"
        groups: list[list[str]] = []
        if vt == "ffd_definition":
            for box in items:
                if not isinstance(box, FFDBox):
                    raise CodecError("wrong_type", f"expected FFDBox, got {type(box).__name__}",
                                     key=spec.name)
                coords = as_sequence(box.coords, spec, "24 coordinates")
                if len(coords) != FFD_BOX_TOKENS - 1:
                    raise CodecError("ffd_box_size", f"{spec.name}: box {box.tag!r} needs 24 "
                                     f"coordinates, got {len(coords)}", key=spec.name)
                groups.append([write_name(box.tag, spec)] + [write_double(c, spec)
                                                              for c in coords])
        elif vt == "ffd_degree":
            for g in items:
                g = as_sequence(g, spec, "3 degrees")
                if len(g) != FFD_DEGREE_SIZE:
                    raise CodecError("ffd_degree_size", f"{spec.name}: each box takes 3 degrees, "
                                     f"got {len(g)}", key=spec.name)
                groups.append([write_int(d, spec, "unsigned short") for d in g])
        elif vt == "dv_param":
            for g in items:
                g = as_sequence(g, spec, "a parameter group")
                if not g:
                    raise CodecError("empty_group", "DV_PARAM: a group may not be empty",
                                     key=spec.name)
                groups.append([write_name(p, spec) if isinstance(p, str) else write_double(p, spec)
                               for p in g])
        else:
            raise CodecError("wrong_family", f"value type {vt!r} is not ;-grouped", key=spec.name)
        return _groups_text(groups)

    # ------------------------------------------------------------- check
    def check(self, value: Any, spec: Any) -> list[Diagnostic]:
        if spec.value_type == "ffd_definition" and value:
            n = len(value[-1].coords) + 1
            if n < FFD_BOX_TOKENS:
                return [Diagnostic("error", "ffd_box_size",
                                   f"{spec.name}: box {value[-1].tag!r} has {n} entries instead "
                                   "of 25; SU2 reads the missing coordinates past the list",
                                   key=spec.name)]
            if n > FFD_BOX_TOKENS:
                return [Diagnostic("warning", "ffd_box_size",
                                   f"{spec.name}: box {value[-1].tag!r} has {n} entries instead "
                                   "of 25; SU2 ignores the extra values", key=spec.name)]
            return []
        if spec.value_type == "ffd_degree" and value and len(value[-1]) != FFD_DEGREE_SIZE:
            return [Diagnostic("error", "ffd_degree_size",
                               f"{spec.name}: the last box has {len(value[-1])} degrees instead "
                               "of 3; SU2 reads past the list or ignores the extra value",
                               key=spec.name)]
        if spec.value_type == "ffd_degree" and value:
            return int_field_problems([d for g in value for d in g], "unsigned short", spec)
        return []


CODEC = SemicolonGroupedCodec()

__all__ = ["CODEC", "SemicolonGroupedCodec", "FFD_BOX_TOKENS", "FFD_DEGREE_SIZE"]
