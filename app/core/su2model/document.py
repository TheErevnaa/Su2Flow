"""L1 of the config model: a lossless, lenient SU2 config document.

``CfgDocument`` keeps every physical line of a file with its own line
terminator, the BOM and the trailing-newline state, so an untouched
document writes back byte for byte. Logical structure (continuations,
comments, key/value split) comes from :mod:`tokenizer`, a port of SU2's
C++ parser. The document knows no value grammar: values are raw text.

Reading never fails on content: duplicate keys, lines without ``=``,
empty values and broken continuations all load, each with a
:class:`Diagnostic`. Writing is strict: :meth:`CfgDocument.write` refuses
a document with error-level problems unless ``allow_invalid=True``.

Edits and structure: after every edit (``set_raw``, ``insert``,
``remove``) the logical lines of the whole document are derived again
from its physical lines, exactly as SU2 would read the text that will be
written, so the diagnostics always describe that text. The edits
themselves avoid changing what SU2 reads elsewhere:

* a new entry is never placed directly after an entry whose last line
  ends in an open continuation (``\\`` on the last line of the file); it
  goes before that entry instead, so the untouched entry keeps its bytes;
* a new entry at the end of the file goes before a Ctrl-Z line, never
  after it;
* rewriting an entry keeps the Ctrl-Z and everything after it on that
  line byte for byte, keeps lines that a broken continuation had absorbed
  (``KEY= 1 \\`` followed by ``OTHER= 2``: ``OTHER`` becomes its own
  entry again) and the blank line that ended a continuation; it refuses
  (:class:`UnsafeEditError`) an entry whose lines hold a lone CR.

Standard library only; no Qt.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .diagnostics import Diagnostic, InvalidDocumentError, errors
from .tokenizer import (
    CTRL_Z,
    DELIMITERS,
    LogicalLine,
    OptionLine,
    TokenizeError,
    ascii_upper,
    c_trim,
    is_raw_string,
    logical_lines,
    split_option,
    split_physical_lines,
    tokenize_value,
)

#: Keys whose relative order SU2 enforces (DV_KIND before DV_PARAM before
#: DV_VALUE); DV_MARKER is written between DV_KIND and DV_PARAM (plan §4.2).
DV_ORDER = ("DV_KIND", "DV_MARKER", "DV_PARAM", "DV_VALUE")
#: For each DV key, the key SU2 needs to have seen before it.
DV_REQUIRES = {"DV_PARAM": "DV_KIND", "DV_VALUE": "DV_PARAM"}

ENCODING = "utf-8"
_ERRORS = "surrogateescape"  # undecodable bytes survive a round trip
BOM = "﻿"

_EVENT_SEVERITY = {
    "statement_after_continuation": "error",
    "text_after_continuation": "warning",
    "continuation_into_blank": "warning",
    "continuation_at_eof": "warning",
    "comment_in_continuation": "info",
}
_EVENT_MESSAGE = {
    "statement_after_continuation":
        "line read as a continuation contains '='; SU2 reports "
        "'Statement found after continuation character'",
    "text_after_continuation": "text after the '\\' continuation mark is ignored by SU2",
    "continuation_into_blank": "continuation ends on an empty line",
    "continuation_at_eof": "continuation mark on the last line of the file",
    "comment_in_continuation": "comment line inside a continued value is skipped",
}


class UnsafeEditError(ValueError):
    """An edit the document refuses because it would drop or change text
    that is not part of the edited value."""


@dataclass(frozen=True)
class Entry:
    """A read-only view of one key occurrence."""

    key: str              # as written
    name: str             # upper-case, what SU2 looks up
    value_text: str       # text after '=', comment removed, not trimmed
    line: int | None      # 1-based first physical line as read; None if inserted
    lines: tuple[str, ...]  # the physical lines, terminators included
    edited: bool = False

    @property
    def raw(self) -> str:
        """The value text, trimmed."""
        return c_trim(self.value_text)

    @property
    def tokens(self) -> list[str]:
        """SU2's tokens for this value (raises TokenizeError when empty)."""
        return tokenize_value(self.value_text)


class _PLine:
    """One physical line: content, terminator and where it came from."""

    __slots__ = ("content", "term", "origin", "dirty", "owner")

    def __init__(self, content: str, term: str, origin: int | None = None,
                 dirty: bool = False, owner: str | None = None):
        self.content = content
        self.term = term
        self.origin = origin   # 1-based line as read; None for a new line
        self.dirty = dirty     # written or moved by an edit
        self.owner = owner     # key whose inline comment this generated line holds

    def text(self) -> str:
        return self.content + self.term


def _live(content: str) -> str:
    """The part of a line SU2 on Windows reads (up to a Ctrl-Z)."""
    col = content.find(CTRL_Z)
    return content if col < 0 else content[:col]


class _Block:
    """Consecutive physical lines that form one logical line (or the
    ignored tail after a Ctrl-Z)."""

    __slots__ = ("plines", "kind", "option", "error", "events", "parse_text")

    def __init__(self, plines: list[_PLine]):
        self.plines = plines
        self.kind = "blank"           # option | comment | blank | invalid | ignored
        self.option: OptionLine | None = None
        self.error: TokenizeError | None = None
        self.events: tuple[tuple[str, int], ...] = ()  # (code, index within the block)
        self.parse_text = ""

    @property
    def name(self) -> str | None:
        return self.option.name if self.option is not None else None

    @property
    def line(self) -> int | None:
        return self.plines[0].origin if self.plines else None

    @property
    def dirty(self) -> bool:
        return any(pl.dirty for pl in self.plines)

    @property
    def open_end(self) -> bool:
        """The last line ends in a continuation that nothing follows."""
        return any(code == "continuation_at_eof" for code, _ in self.events)

    def classify(self, logical: LogicalLine, first: int = 0) -> None:
        self.parse_text = logical.text
        self.events = tuple((ev.code, ev.index - first) for ev in logical.events)
        self.option = None
        self.error = None
        try:
            opt = split_option(logical.text)
        except TokenizeError as exc:
            self.kind = "invalid"
            self.error = exc
            return
        if opt is None:
            self.kind = "comment" if logical.text.startswith("%") else "blank"
            return
        self.kind = "option"
        self.option = opt
        try:
            tokenize_value(opt.value_text)
        except TokenizeError as exc:
            self.error = exc

    def text(self) -> str:
        return "".join(pl.text() for pl in self.plines)

    def entry(self) -> Entry:
        assert self.option is not None
        return Entry(self.option.key, self.option.name, self.option.value_text,
                     self.line, tuple(pl.text() for pl in self.plines), self.dirty)


def _build(plines: list[_PLine]) -> list[_Block]:
    """Group physical lines into blocks the way SU2 reads them."""
    contents = [pl.content for pl in plines]
    stop = len(contents)
    for k, c in enumerate(contents):
        col = c.find(CTRL_Z)
        if col >= 0:
            contents = contents[:k] + [c[:col]]
            stop = k + 1
            break
    blocks = []
    for ll in logical_lines(contents):
        block = _Block(plines[ll.first:ll.end])
        block.classify(ll, ll.first)
        blocks.append(block)
    if stop < len(plines):
        tail = _Block(plines[stop:])
        tail.kind = "ignored"
        blocks.append(tail)
    return blocks


def _check_key(key: str) -> str:
    if not isinstance(key, str) or not key:
        raise ValueError("key must be a non-empty string")
    bad = set(DELIMITERS) | set("=%\\';") | {CTRL_Z}
    if any(ch in bad for ch in key):
        raise ValueError(f"invalid key {key!r}")
    return ascii_upper(key)


def _check_value(value_text: str) -> str:
    if not isinstance(value_text, str):
        raise TypeError("value_text must be a string")
    for ch, why in (("\n", "a newline"), ("\r", "a carriage return"),
                    ("%", "'%' (starts a comment)"),
                    ("\\", "'\\' (continues the line in SU2)"), (CTRL_Z, "Ctrl-Z")):
        if ch in value_text:
            raise ValueError(f"value contains {why}: {value_text!r}")
    value = c_trim(value_text)
    try:
        tokenize_value(" " + value)
    except TokenizeError:
        raise ValueError(f"value has no token SU2 would read: {value_text!r}") from None
    return value


class CfgDocument:
    """A lossless SU2 config document (plan §2, layer L1)."""

    def __init__(self) -> None:
        self._blocks: list[_Block] = []
        self._bom = False
        self._trailing_newline = True
        self._newline = "\n"
        self._file_diags: list[Diagnostic] = []
        self._modified = False
        self.path: Path | None = None
        self.scope: str | None = None

    # ------------------------------------------------------------------ read
    @classmethod
    def read(cls, path: str | Path, *, scope: str | None = None) -> "CfgDocument":
        p = Path(path)
        doc = cls.from_bytes(p.read_bytes(), scope=scope)
        doc.path = p
        return doc

    @classmethod
    def from_bytes(cls, data: bytes, *, scope: str | None = None) -> "CfgDocument":
        try:
            text = data.decode(ENCODING)
            bad_utf8 = False
        except UnicodeDecodeError:
            text = data.decode(ENCODING, _ERRORS)
            bad_utf8 = True
        doc = cls.parse(text, scope=scope)
        if bad_utf8:
            doc._file_diags.append(doc._diag(
                "warning", "invalid_utf8",
                "file is not valid UTF-8; undecodable bytes are kept as they are"))
        return doc

    @classmethod
    def parse(cls, text: str, *, scope: str | None = None) -> "CfgDocument":
        doc = cls()
        doc.scope = scope
        if text.startswith(BOM):
            doc._bom = True
            text = text[1:]
            doc._file_diags.append(doc._diag(
                "error", "utf8_bom",
                "file starts with a UTF-8 byte-order mark; SU2 reads it as part of "
                "the first line and terminates", line=1))
        plines = [_PLine(c, t, k + 1) for k, (c, t) in enumerate(split_physical_lines(text))]
        doc._trailing_newline = not plines or plines[-1].term != ""
        counts = Counter(pl.term for pl in plines if pl.term)
        if counts:
            order = [pl.term for pl in plines if pl.term]
            doc._newline = max(counts, key=lambda t: (counts[t], -order.index(t)))
            if len(counts) > 1:
                doc._file_diags.append(doc._diag(
                    "info", "mixed_newlines", "file mixes LF and CRLF line ends"))
        doc._blocks = _build(plines)
        return doc

    # ----------------------------------------------------------------- write
    def to_text(self) -> str:
        return (BOM if self._bom else "") + "".join(b.text() for b in self._blocks)

    def to_bytes(self) -> bytes:
        return self.to_text().encode(ENCODING, _ERRORS)

    def write(self, path: str | Path | None = None, *, allow_invalid: bool = False,
              table=None) -> None:
        """Write the document. Strict: refuses error-level problems.

        With ``table`` (an option table) vocabulary errors block too.
        ``allow_invalid=True`` writes anyway (an untouched invalid file is
        then passed through byte for byte).
        """
        target = Path(path) if path is not None else self.path
        if target is None:
            raise ValueError("no path given and the document was not read from a file")
        if not allow_invalid:
            if table is not None:
                from .check import check_document
                problems = errors(check_document(self, table))
            else:
                problems = errors(self.diagnostics())
            if problems:
                raise InvalidDocumentError(
                    f"{len(problems)} error(s); SU2 would reject this file: "
                    + "; ".join(str(d) for d in problems[:5]), problems)
        target.write_bytes(self.to_bytes())

    # ------------------------------------------------------------- inspect
    @property
    def modified(self) -> bool:
        return self._modified

    @property
    def has_bom(self) -> bool:
        return self._bom

    @property
    def newline(self) -> str:
        """The dominant line terminator (used for new lines)."""
        return self._newline

    @property
    def trailing_newline(self) -> bool:
        return self._trailing_newline

    def _options(self) -> Iterable[_Block]:
        return (b for b in self._blocks if b.kind == "option")

    def keys(self) -> list[str]:
        """Upper-case key names, in file order, each once."""
        seen: dict[str, None] = {}
        for b in self._options():
            seen.setdefault(b.name, None)
        return list(seen)

    def has(self, key: str) -> bool:
        name = ascii_upper(key)
        return any(b.name == name for b in self._options())

    def entries(self, key: str | None = None) -> list[Entry]:
        """All occurrences of ``key`` (all entries when ``key`` is None)."""
        name = ascii_upper(key) if key is not None else None
        return [b.entry() for b in self._options() if name is None or b.name == name]

    def entry(self, key: str) -> Entry:
        found = self.entries(key)
        if not found:
            raise KeyError(key)
        return found[0]

    def get_raw(self, key: str) -> str:
        """The trimmed raw value text of the first occurrence of ``key``."""
        return self.entry(key).raw

    def get_tokens(self, key: str) -> list[str]:
        """SU2's tokens for the first occurrence of ``key``."""
        return self.entry(key).tokens

    def lines(self) -> list[str]:
        """All physical lines, terminators included (BOM not included)."""
        return [pl.text() for b in self._blocks for pl in b.plines]

    # ---------------------------------------------------------------- edit
    def set_raw(self, key: str, value_text: str) -> None:
        """Set the raw value text of ``key``.

        An existing key: only its first occurrence's lines are rewritten,
        as ``KEY= value`` on one line; inline and absorbed comments move to
        their own lines above it. A Ctrl-Z on those lines and the text
        after it stay at the end of the new line. Lines a broken
        continuation had absorbed from the next statement on (a line with
        ``=``), and a blank line that ended the continuation, are kept
        after it unchanged. An entry whose lines hold a lone CR is refused
        (:class:`UnsafeEditError`): SU2's C++ and Python readers split such
        a line differently. A missing key is appended (see insert).
        """
        name = _check_key(key)
        value = _check_value(value_text)
        block = next((b for b in self._options() if b.name == name), None)
        if block is None:
            self.insert(key, value)
            return
        plines = block.plines
        if any("\r" in _live(pl.content) for pl in plines):
            raise UnsafeEditError(
                f"{name}: its line(s) contain a lone carriage return (CR); SU2_CFD reads "
                "the CR as a space and SU2's Python scripts as a line end, so rewriting "
                "the entry could drop or merge other settings. Fix the line ends first.")
        n = len(plines)
        keep_from = n
        for k in range(1, n):
            s = c_trim(_live(plines[k].content))
            if s and not s.startswith("%") and "=" in s:
                keep_from = k  # a statement swallowed by a broken continuation
                break
        if keep_from == n and n > 1 and not c_trim(_live(plines[-1].content)):
            keep_from = n - 1  # the blank line that ended the continuation
        nl_first = plines[0].term or self._newline
        comments: list[_PLine] = []
        suffix = ""
        for k in range(keep_from):
            content = plines[k].content
            col = content.find(CTRL_Z)
            if col >= 0:
                suffix = content[col:]
                content = content[:col]
            stripped = c_trim(content)
            if k > 0 and stripped.startswith("%"):
                comments.append(_PLine(stripped, nl_first, None, True))  # a user comment line
                continue
            pos = content.find("%")
            if pos >= 0 and c_trim(content[pos:]):
                comments.append(_PLine(c_trim(content[pos:]), nl_first, None, True, owner=name))
        term = plines[-1].term if keep_from == n else nl_first
        new = _PLine(f"{name}= {value}{suffix}", term, plines[0].origin, True)
        block.plines = comments + [new] + plines[keep_from:]
        self._modified = True
        self._restructure(dv=name in DV_ORDER)

    def insert(self, key: str, value_text: str, *, after: str | None = None,
               before: str | None = None) -> None:
        """Insert a new key as ``KEY= value``.

        Default position: the end of the file (before a Ctrl-Z line).
        ``after``/``before`` name an anchor key (its first occurrence).
        Never directly after an entry whose continuation is still open at
        the end of the file: the new entry goes before that entry.
        """
        if after is not None and before is not None:
            raise ValueError("give after or before, not both")
        name = _check_key(key)
        value = _check_value(value_text)
        if self.has(name):
            raise ValueError(f"{name} is already present; use set_raw")
        if after is not None or before is not None:
            anchor = ascii_upper(after if after is not None else before)
            pos = next((k for k, b in enumerate(self._blocks) if b.name == anchor), None)
            if pos is None:
                raise KeyError(after if after is not None else before)
            if after is not None:
                pos += 1
        else:
            pos = next((k for k, b in enumerate(self._blocks)
                        if b.kind == "ignored" or any(CTRL_Z in pl.content for pl in b.plines)),
                       len(self._blocks))
        while pos > 0 and self._blocks[pos - 1].open_end:
            pos -= 1
        block = _Block([_PLine(f"{name}= {value}", self._newline, None, True)])
        self._blocks.insert(pos, block)
        self._modified = True
        self._restructure(dv=name in DV_ORDER)

    def remove(self, key: str) -> int:
        """Remove every occurrence of ``key`` (its lines go entirely), and
        the comment lines an earlier ``set_raw`` made from its inline
        comments. Returns the number of occurrences removed."""
        name = ascii_upper(key)
        before = len(self._blocks)
        self._blocks = [b for b in self._blocks if b.name != name]
        removed = before - len(self._blocks)
        if removed:
            self._blocks = [b for b in self._blocks
                            if not (b.kind == "comment" and len(b.plines) == 1
                                    and b.plines[0].owner == name)]
            self._modified = True
            self._restructure()
        return removed

    def _restructure(self, dv: bool = False) -> None:
        """Fix line terminators and derive the logical lines again for the
        whole document; with ``dv`` also repair the DV key order."""
        self._fix_terminators()
        self._rebuild()
        if dv and self._enforce_dv_order():
            self._fix_terminators()
            self._rebuild()

    def _rebuild(self) -> None:
        self._blocks = _build([pl for b in self._blocks for pl in b.plines])

    def _enforce_dv_order(self) -> bool:
        """Put the DV entries in SU2's order when one of them was edited.
        Each entry moves with the comment lines directly above it."""
        blocks = self._blocks
        slots = [k for k, b in enumerate(blocks) if b.name in DV_ORDER]
        if not any(blocks[k].dirty for k in slots):
            return False
        units: list[tuple[int, int]] = []
        for k in slots:
            s = k
            floor = units[-1][1] if units else 0
            while s - 1 >= floor and blocks[s - 1].kind == "comment":
                s -= 1
            units.append((s, k + 1))
        order = sorted(range(len(units)),
                       key=lambda i: DV_ORDER.index(blocks[units[i][1] - 1].name))
        if order == list(range(len(units))):
            return False
        new: list[_Block] = []
        idx = 0
        for i, (s, e) in enumerate(units):
            new.extend(blocks[idx:s])
            s2, e2 = units[order[i]]
            new.extend(blocks[s2:e2])
            idx = e
        new.extend(blocks[idx:])
        self._blocks = new
        return True

    def _fix_terminators(self) -> None:
        """After a structural edit: every line but the last ends with a
        newline; the last keeps the file's trailing-newline state."""
        flat = [pl for b in self._blocks for pl in b.plines]
        if not flat:
            return
        for pl in flat[:-1]:
            if not pl.term:
                pl.term = self._newline
        if self._trailing_newline:
            if not flat[-1].term:
                flat[-1].term = self._newline
        else:
            flat[-1].term = ""

    # --------------------------------------------------------- diagnostics
    def _diag(self, severity: str, code: str, message: str, *, key: str | None = None,
              line: int | None = None) -> Diagnostic:
        return Diagnostic(severity, code, message, key=key, line=line, scope=self.scope)

    def diagnostics(self) -> list[Diagnostic]:
        """Syntax-level diagnostics of the document as it is now."""
        out = list(self._file_diags)
        out.extend(self._line_diagnostics())
        seen: dict[str, int | None] = {}
        for b in self._blocks:
            for code, rel in b.events:
                line = b.plines[rel].origin if 0 <= rel < len(b.plines) else None
                out.append(self._diag(_EVENT_SEVERITY[code], code,
                                      _EVENT_MESSAGE[code], key=b.name, line=line))
            if b.kind == "invalid":
                out.append(self._diag("error", b.error.code, str(b.error), line=b.line))
                continue
            if b.kind != "option":
                continue
            opt = b.option
            if b.error is not None:
                out.append(self._diag("error", b.error.code, str(b.error),
                                      key=opt.name, line=b.line))
            if opt.name in seen:
                where = f" (first at line {seen[opt.name]})" if seen[opt.name] else ""
                out.append(self._diag("error", "duplicate_key",
                                      f"key appears more than once{where}",
                                      key=opt.name, line=b.line))
            else:
                seen[opt.name] = b.line
            if opt.key != opt.name:
                out.append(self._diag("info", "key_case",
                                      f"key written as {opt.key!r}; canonical is upper case",
                                      key=opt.name, line=b.line))
            if any("%" in _live(pl.content) and not c_trim(pl.content).startswith("%")
                   for pl in b.plines):
                out.append(self._diag("info", "inline_comment",
                                      "comment on a value line (SU2's Python parser keeps "
                                      "it as part of the value)", key=opt.name, line=b.line))
            if b.error is None and not is_raw_string(opt.value_text) \
                    and c_trim(opt.value_text).startswith("'"):
                out.append(self._diag("warning", "quote_not_raw",
                                      "value starts with a quote but does not end with one; "
                                      "SU2 keeps the quote characters in the value",
                                      key=opt.name, line=b.line))
        out.extend(self._dv_order_diagnostics())
        return out

    def _line_diagnostics(self) -> list[Diagnostic]:
        """Ctrl-Z and lone-CR findings of the physical lines as they are now."""
        out = []
        flat = [pl for b in self._blocks for pl in b.plines]
        for k, pl in enumerate(flat):
            col = pl.content.find(CTRL_Z)
            live = pl.content if col < 0 else pl.content[:col]
            if "\r" in live:
                pieces = live.split("\r")
                if any(c_trim(p) and not c_trim(p).startswith("%") for p in pieces[1:]):
                    out.append(self._diag(
                        "error", "lone_cr",
                        "lone carriage return (CR) inside a line: SU2_CFD reads it as a "
                        "space within one line, SU2's Python scripts as a line end, so the "
                        "two read different settings", line=pl.origin))
                else:
                    out.append(self._diag(
                        "warning", "lone_cr",
                        "lone carriage return (CR) inside a line: SU2_CFD reads it as a "
                        "space, SU2's Python scripts as a line end (here both read the same "
                        "settings)", line=pl.origin))
            if col >= 0:
                out.append(self._diag(
                    "warning", "ctrl_z_end_of_file",
                    "Ctrl-Z character: SU2 on Windows stops reading here", line=pl.origin))
                rest = [pl.content[col + 1:]] + [q.content for q in flat[k + 1:]]
                if any(c_trim(r) for r in rest):
                    out.append(self._diag(
                        "warning", "ctrl_z_tail",
                        "the file has content after the Ctrl-Z character; SU2 on Windows "
                        "ignores it (other systems read it)", line=pl.origin))
                break
        return out

    def _dv_order_diagnostics(self) -> list[Diagnostic]:
        out = []
        seen: set[str] = set()
        for b in self._options():
            need = DV_REQUIRES.get(b.name)
            if need is not None and need not in seen and b.name not in seen:
                out.append(self._diag(
                    "error", "dv_order",
                    f"{b.name} must come after {need} (SU2: array has not been allocated)",
                    key=b.name, line=b.line))
            seen.add(b.name)
        return out
