"""Codec contract (plan §4.3): one encoder/decoder per value family.

A codec turns the raw value text of one SU2 option into a typed Python
value and back. It knows the grammar of its family only; it does not
know the document, the case or other keys (cross-key rules live in
``codecs.rules``).

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any

from ..diagnostics import Diagnostic


class CodecError(ValueError):
    """The value cannot be decoded or encoded.

    ``code`` is a stable snake_case identifier, as in ``Diagnostic.code``.
    """

    def __init__(self, code: str, message: str, key: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.key = key

    def to_diagnostic(self, *, line: int | None = None, scope: str | None = None) -> Diagnostic:
        return Diagnostic("error", self.code, self.message, key=self.key, line=line, scope=scope)


class Codec:
    """Base class. A family module defines a subclass and a module-level
    ``CODEC`` instance.

    ``spec`` is the ``OptionSpec`` of the key (``core.su2model.options``):
    it carries ``name``, ``value_type``, ``enum_values``, ``stride`` and
    the other facts a family needs.
    """

    family: str = ""

    def decode(self, value_text: str, spec: Any) -> Any:
        """Raw value text (as in ``Entry.value_text``) -> typed value.

        Lenient: accepts everything SU2 accepts for this option.
        Raises ``CodecError`` where SU2 would reject the value.
        """
        raise NotImplementedError

    def encode(self, value: Any, spec: Any) -> str:
        """Typed value -> value text in the one canonical style of plan
        §4.2 (lists as ``( a, b, c )`` with commas, no comment).

        Strict: raises ``CodecError`` for a value SU2 would reject.
        The text must be valid for both SU2 readers (C++ and Python).
        """
        raise NotImplementedError

    def check(self, value: Any, spec: Any) -> list[Diagnostic]:
        """Problems of a decoded value that concern this key alone
        (wrong stride, unknown enum value, ...). Default: none."""
        return []
