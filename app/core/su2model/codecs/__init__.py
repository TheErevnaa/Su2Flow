"""Codec registry: one module per family of plan §4.3.

Each family lives in ``codecs/<family>.py`` and exposes a module-level
``CODEC`` (an instance of a ``Codec`` subclass). Family names are the
``codec`` values of the option table (``options.CODECS``).

``codec_for(spec)`` returns ``None`` while a family's module does not
exist yet. The case layer then applies the interim rule of plan §11
(row P1): the key is read-only and passes through untouched.

Standard library only; no Qt.
"""
from __future__ import annotations

import importlib
from typing import Any

from .base import Codec, CodecError

FAMILIES: tuple[str, ...] = (
    "scalar",
    "enum",
    "enum_list",
    "numeric_list",
    "marker_list",
    "marker_pairs",
    "marker_stride",
    "marker_enum_values",
    "aligned_list",
    "semicolon_grouped",
    "python_grammar",
    "token_list",
    "raw_expression",
    "file_list",
)

_cache: dict[str, Codec | None] = {}


def family_codec(family: str) -> Codec | None:
    """The codec of a family, or ``None`` if its module is not there yet."""
    if family not in FAMILIES:
        raise KeyError(f"unknown codec family: {family!r}")
    if family not in _cache:
        name = f"{__name__}.{family}"
        try:
            module = importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name != name:
                raise
            _cache[family] = None
        else:
            _cache[family] = module.CODEC
    return _cache[family]


def codec_for(spec: Any) -> Codec | None:
    """The codec for an ``OptionSpec``, or ``None`` (interim read-only rule)."""
    return family_codec(spec.codec)


def decode(spec: Any, value_text: str) -> Any:
    codec = codec_for(spec)
    if codec is None:
        raise CodecError("codec_missing", f"no codec yet for family {spec.codec!r}", key=spec.name)
    return codec.decode(value_text, spec)


def encode(spec: Any, value: Any) -> str:
    codec = codec_for(spec)
    if codec is None:
        raise CodecError("codec_missing", f"no codec yet for family {spec.codec!r}", key=spec.name)
    return codec.encode(value, spec)


__all__ = ["Codec", "CodecError", "FAMILIES", "family_codec", "codec_for", "decode", "encode"]
