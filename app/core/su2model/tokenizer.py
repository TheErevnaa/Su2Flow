"""A line-by-line port of the SU2 v8.6.0 config tokenizer.

Source: ``Common/src/CConfig.cpp`` of tag v8.6.0,
``CConfig::SetConfig_Parsing(istream&)`` (line joining) and
``CConfig::TokenizeString`` (key/value split and value tokens).
Behaviour that the C++ leaves undefined was settled against the
``SU2_CFD -d`` binary; see the T mutation fixture in the tests.

The C++ works on bytes in the "C" locale. This port works on ``str``:
whitespace is the C ``isspace`` set and upper-casing is ASCII only, so
non-ASCII characters behave like the opaque bytes SU2 sees.

Standard library only; no Qt.
"""
from __future__ import annotations

from dataclasses import dataclass, field

#: ``CConfig::TokenizeString`` delimiters: " (){}:,\t\n\v\f\r".
DELIMITERS = " (){}:,\t\n\v\f\r"
#: C ``isspace`` in the "C" locale (used by ``PrintingToolbox::trim``).
C_SPACE = " \t\n\v\f\r"
#: msvcrt text mode stops reading at Ctrl-Z (0x1A): SU2 on Windows ignores
#: everything from it on (checked against the binary).
CTRL_Z = "\x1a"

_UPPER = {c: c - 32 for c in range(ord("a"), ord("z") + 1)}


def c_trim(text: str) -> str:
    """``PrintingToolbox::trim``: strip C-locale whitespace at both ends."""
    return text.strip(C_SPACE)


def ascii_upper(text: str) -> str:
    """``StringToUpperCase``: ``::toupper`` in the C locale (a-z only)."""
    return text.translate(_UPPER)


def split_backslash(text: str) -> list[str]:
    """``PrintingToolbox::split(text, '\\\\')`` (getline-based split).

    A trailing delimiter does not produce a trailing empty piece, and an
    empty string gives no pieces.
    """
    if not text:
        return []
    parts = text.split("\\")
    if text.endswith("\\"):
        parts.pop()
    return parts


def wants_continuation(text: str) -> bool:
    """The C++ loop condition: trailing ``\\`` or a ``\\`` anywhere."""
    return text.endswith("\\") or len(split_backslash(text)) > 1


class TokenizeError(ValueError):
    """A line SU2's tokenizer throws on (SU2_CFD terminates, exit code 3)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ContinuationEvent:
    """Something that happened while joining continued lines.

    ``code`` is one of:
      ``statement_after_continuation`` (SU2 error: an ``=`` on a line read
      as a continuation, comment lines included);
      ``comment_in_continuation`` (a ``%`` line inside a continuation is skipped);
      ``text_after_continuation`` (text after a ``\\`` that SU2 drops);
      ``continuation_into_blank`` / ``continuation_at_eof`` (the
      continuation ends on an empty line or at the end of the file).
    ``index`` is the 0-based physical line it refers to.
    """

    code: str
    index: int


@dataclass(frozen=True)
class LogicalLine:
    """One logical line: what ``CConfig`` hands to ``TokenizeString``.

    ``text`` is trimmed and has continuations joined exactly as the C++
    does. ``first``/``end`` are 0-based physical line indices (``end``
    exclusive). Comment lines absorbed by a continuation belong to the
    logical line.
    """

    text: str
    first: int
    end: int
    events: tuple[ContinuationEvent, ...] = field(default_factory=tuple)

    @property
    def continued(self) -> bool:
        return self.end - self.first > 1


def logical_lines(lines: list[str] | tuple[str, ...]) -> list[LogicalLine]:
    """Join physical lines into logical lines (``SetConfig_Parsing``).

    ``lines`` are the physical lines without their line terminator (a CR
    of a CRLF pair removed; a lone CR is part of the line, as in msvcrt
    text mode). Every physical line ends up in exactly one logical line.
    """
    out: list[LogicalLine] = []
    n = len(lines)
    i = 0
    while i < n:
        first = i
        text = c_trim(lines[i])
        i += 1
        events: list[ContinuationEvent] = []
        src = first  # physical line the tail of ``text`` came from
        if text and text[0] != "%":
            while wants_continuation(text):
                at_eof = i >= n
                tmp = "" if at_eof else lines[i]
                idx = i
                if not at_eof:
                    i += 1
                if "=" in tmp:
                    events.append(ContinuationEvent("statement_after_continuation", idx))
                tmp = c_trim(tmp)
                # C++: ``tmp.front() != '%'``; front() of an empty string is '\0'.
                if tmp.startswith("%"):
                    events.append(ContinuationEvent("comment_in_continuation", idx))
                    continue
                pieces = split_backslash(text)
                if c_trim("".join(pieces[1:])):
                    events.append(ContinuationEvent("text_after_continuation", src))
                text = (pieces[0] if pieces else "") + " " + tmp
                src = idx
                if at_eof:
                    events.append(ContinuationEvent("continuation_at_eof", idx - 1))
                elif not tmp:
                    events.append(ContinuationEvent("continuation_into_blank", idx))
        out.append(LogicalLine(text, first, i, tuple(events)))
    return out


@dataclass(frozen=True)
class OptionLine:
    """Result of splitting a logical line at its first ``=``.

    ``key`` is the key as written (delimiters around it removed), ``name``
    its upper-cased form (what SU2 looks up), ``value_text`` the text
    after the ``=`` with any ``%`` comment removed (not trimmed).
    """

    key: str
    name: str
    value_text: str


def strip_comment(text: str) -> str:
    pos = text.find("%")
    return text if pos < 0 else text[:pos]


def _first_not_delim(text: str, start: int = 0) -> int:
    for k in range(start, len(text)):
        if text[k] not in DELIMITERS:
            return k
    return -1


def _first_delim(text: str, start: int) -> int:
    for k in range(start, len(text)):
        if text[k] in DELIMITERS:
            return k
    return -1


def split_option(text: str) -> OptionLine | None:
    """Split a logical line into key and raw value text.

    Returns None for an empty, comment-only or delimiter-only line.
    Raises :class:`TokenizeError` (codes ``missing_equals``,
    ``missing_key``, ``multiple_keys``) where SU2 throws.
    """
    pos = text.find("%")
    if len(text) == 0 or pos == 0:
        return None
    if pos > 0:
        text = text[:pos]
    if _first_not_delim(text) < 0:
        return None
    eq = text.find("=")
    if eq < 0:
        raise TokenizeError("missing_equals",
                            'line with no "=" sign (SU2 terminates)')
    name_part, value_part = text[:eq], text[eq + 1:]
    start = _first_not_delim(name_part)
    if len(name_part) == 0 or start < 0:
        raise TokenizeError("missing_key",
                            'no name before the "=" sign (SU2 terminates)')
    end = _first_delim(name_part, start)
    if end < 0:
        end = len(name_part)
    if _first_not_delim(name_part, end) >= 0:
        raise TokenizeError("multiple_keys",
                            'two or more names before an "=" sign (SU2 terminates)')
    key = name_part[start:end]
    return OptionLine(key=key, name=ascii_upper(key), value_text=value_part)


def is_raw_string(value_text: str) -> bool:
    """True when SU2 takes the value as one raw single-quoted token."""
    last = _first_not_delim(value_text)
    return last >= 0 and value_text[last] == "'" and value_text.endswith("'")


def tokenize_value(value_text: str) -> list[str]:
    """Tokenize the raw value text the way ``TokenizeString`` does.

    Raises :class:`TokenizeError` ``empty_value`` when there is no token
    (SU2 terminates).
    """
    last = _first_not_delim(value_text)
    if last >= 0 and value_text[last] == "'" and value_text.endswith("'"):
        return [value_text[last + 1:len(value_text) - 1]]
    tokens: list[str] = []
    while last >= 0:
        pos = _first_delim(value_text, last)
        if pos < 0:
            tokens.append(value_text[last:])
            break
        tokens.append(value_text[last:pos])
        last = _first_not_delim(value_text, pos)
    if not tokens:
        raise TokenizeError("empty_value", "option with no value assigned (SU2 terminates)")
    # ';' attached to values becomes its own token ...
    split: list[str] = []
    for tok in tokens:
        if tok == ";" or ";" not in tok:
            split.append(tok)
            continue
        for k, piece in enumerate(tok.split(";")):
            if k:
                split.append(";")
            if piece:
                split.append(piece)
    # ... and consecutive ';' collapse to one.
    out: list[str] = []
    for tok in split:
        if tok == ";" and out and out[-1] == ";":
            continue
        out.append(tok)
    return out


def parse_line(text: str) -> tuple[str, list[str]] | None:
    """``CConfig::TokenizeString``: (upper-case name, tokens) or None."""
    opt = split_option(text)
    if opt is None:
        return None
    return opt.name, tokenize_value(opt.value_text)


def split_physical_lines(text: str) -> list[tuple[str, str]]:
    """Split decoded text into (content, terminator) pairs.

    Lines end at LF only; a CR directly before the LF is part of the
    terminator ("\\r\\n"). A lone CR stays in the content, as in msvcrt text
    mode. The last pair has terminator "" when the text does not end with
    a newline. An empty text gives no lines.
    """
    out: list[tuple[str, str]] = []
    if not text:
        return out
    parts = text.split("\n")
    last = parts.pop()
    for p in parts:
        if p.endswith("\r"):
            out.append((p[:-1], "\r\n"))
        else:
            out.append((p, "\n"))
    if last:
        out.append((last, ""))
    return out
