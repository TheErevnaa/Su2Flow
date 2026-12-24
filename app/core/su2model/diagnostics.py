"""Diagnostics shared by every layer of the SU2 config model.

Qt-free, standard library only.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

SEVERITIES = ("error", "warning", "info")


@dataclass(frozen=True)
class Diagnostic:
    """One problem found in a config.

    ``severity`` is "error" (SU2 v8.6 would reject the file), "warning"
    (accepted, but probably not what was meant) or "info" (style).
    ``code`` is stable and snake_case; tests and GUIs match on it.
    ``line`` is the 1-based physical line in the file as read.
    """

    severity: str
    code: str
    message: str
    key: str | None = None
    line: int | None = None
    scope: str | None = None

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"bad severity {self.severity!r}")

    def __str__(self) -> str:
        where = f"line {self.line}: " if self.line is not None else ""
        key = f"{self.key}: " if self.key else ""
        return f"{self.severity}: {where}{key}{self.message} [{self.code}]"


def errors(diags: Iterable[Diagnostic]) -> list[Diagnostic]:
    """The error-level diagnostics of ``diags``."""
    return [d for d in diags if d.severity == "error"]


def has_errors(diags: Iterable[Diagnostic]) -> bool:
    return any(d.severity == "error" for d in diags)


class InvalidDocumentError(ValueError):
    """Raised by a strict write when the document has error-level problems."""

    def __init__(self, message: str, diagnostics: list[Diagnostic]):
        super().__init__(message)
        self.diagnostics = list(diagnostics)
