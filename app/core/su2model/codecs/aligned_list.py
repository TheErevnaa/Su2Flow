"""Codec family 9 (plan §4.3): per-marker aligned enum lists.

Keys: ``INC_INLET_TYPE`` (one entry per ``MARKER_INLET`` marker) and
``INC_OUTLET_TYPE`` (one per ``MARKER_OUTLET`` marker).

The value grammar is that of an enum list (``COptionEnumList``), so the
typed value is a ``tuple`` of enum values and the text form is
``( A, B )``. The alignment with the marker list, and the inlet/outlet
kinds SU2 accepts for an incompressible solver, are cross-key facts:
they live in ``codecs.rules`` (``inc_inlet_type_count``,
``inc_inlet_type_value``, ``inc_outlet_type_count``,
``inc_outlet_type_value``).

Standard library only; no Qt.
"""
from __future__ import annotations

from .enum_list import EnumListCodec


class AlignedListCodec(EnumListCodec):
    family = "aligned_list"


CODEC = AlignedListCodec()

__all__ = ["CODEC", "AlignedListCodec"]
