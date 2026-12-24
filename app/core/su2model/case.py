"""L2 of the config model: ``Case``, value sources and the binding API.

A case is a package (plan §11.0): one master :class:`CfgDocument` plus one
document per zone file named in ``CONFIG_LIST``. Scope ids are ``"master"``
and ``"zone:<index>"`` (index = position in ``CONFIG_LIST``). A zone lookup
falls back to the master the way SU2 does (``CConfig::SetDefaultFromConfig``):
a key the zone file does not set takes the master file's value, except
``SCREEN_OUTPUT`` and ``HISTORY_OUTPUT``; :meth:`Case.get` marks such a value
with ``inherited_from="master"``. The file side of a package (zone paths,
writing several files) is in :mod:`package`. A single-file case has the
master scope only.

Value sources (plan §3)
-----------------------
``imported``       the key was in the file when it was read. Written back
                   byte for byte while nobody edits it.
``user``           set through :meth:`Case.set` / :meth:`Case.set_raw`.
                   Always written, even when it equals SU2's default.
``explicit_when``  the key is not set, but the feature model says SU2 needs an
                   explicit value here; :meth:`Case.validate` reports an
                   ``explicit_value_missing`` error, so the export is blocked.
``su2_default``    the key is not set; the value shown is SU2's built-in
                   default. **Never written.** Template examples are never a
                   value at all.

Interim rule (plan row P1): a key whose codec family has no module yet is
read-only. :meth:`Case.get` returns its raw text with ``value=None`` and
``read_only=True``; :meth:`Case.set` refuses it; :meth:`Case.set_raw` is the
escape hatch (checked by tokenizing only).

Placement of a new key: in a case read from a file, after the last key of the
same option group, otherwise at the end of the file. In a new case
(:meth:`Case.new`) the file is generated: keys in option-table order, grouped
by group in the schema's navigator order, one ``% ---- <group> ----`` line per
group. ``DV_KIND``, ``DV_MARKER``, ``DV_PARAM``, ``DV_VALUE`` always keep that
order. In a new case :meth:`Case.document` returns a fresh document after
every change.

Standard library only; no Qt.
"""
from __future__ import annotations

import importlib
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .check import check_document
from .codecs import CodecError, codec_for
from .diagnostics import Diagnostic, InvalidDocumentError, errors
from .document import DV_ORDER, CfgDocument, UnsafeEditError
from .package import NO_INHERITANCE
from .tokenizer import CTRL_Z, TokenizeError, ascii_upper, c_trim, tokenize_value

MASTER = "master"
SOURCES = ("imported", "user", "explicit_when", "su2_default")
EVENT_KINDS = ("set", "unset", "load", "zones")

#: Key-order constraints of SU2's readers, as data (review 2, D6). Each chain
#: lists keys that must appear in this order in a file:
#:   * DV_KIND, DV_MARKER, DV_PARAM, DV_VALUE: the C++ reader parses DV_PARAM
#:     with the kinds of DV_KIND and DV_VALUE with the parameters of DV_PARAM
#:     (``document.DV_REQUIRES``); the writing style fixes DV_MARKER's place.
#:   * MARKER_MONITORING before OPT_OBJECTIVE: SU2's Python reader takes the
#:     objective's marker from the MARKER_MONITORING it has already read
#:     (evidence/design_objects_v8_6.md).
#: FFD_DEFINITION / FFD_DEGREE are not here: both set the box count, and the
#: order matters only when the counts differ, which ``ffd_degree_count``
#: rejects anyway (evidence/cross_key_rules_v8_6.md).
KEY_ORDER: tuple[tuple[str, ...], ...] = (
    DV_ORDER,
    ("MARKER_MONITORING", "OPT_OBJECTIVE"),
)
#: (first, later) pairs derived from :data:`KEY_ORDER`.
ORDER_PAIRS: frozenset[tuple[str, str]] = frozenset(
    (chain[i], chain[j]) for chain in KEY_ORDER
    for i in range(len(chain)) for j in range(i + 1, len(chain)))


# ------------------------------------------------------------------ errors
class CaseError(ValueError):
    """A request the case refuses. ``code`` is stable snake_case."""

    def __init__(self, code: str, message: str, key: str | None = None,
                 diagnostics: list[Diagnostic] | None = None):
        super().__init__(message)
        self.code = code
        self.key = key
        self.diagnostics = list(diagnostics or [])


class UnknownKeyError(CaseError, KeyError):
    """The key is not an SU2 v8.6 option."""

    def __str__(self) -> str:  # KeyError would repr() the message
        return self.args[0] if self.args else ""


class UnknownScopeError(CaseError, KeyError):
    def __str__(self) -> str:
        return self.args[0] if self.args else ""


class ReadOnlyKeyError(CaseError):
    """The key's codec family has no codec yet (interim read-only rule)."""


class InvalidValueError(CaseError):
    """The codec (or the tokenizer, for ``set_raw``) rejects the value."""


# ------------------------------------------------------------------ values
@dataclass(frozen=True)
class Value:
    """What :meth:`Case.get` returns for one key in one scope.

    ``value``   typed value (codec ``decode``); ``None`` when the family has no
                codec yet, when the value does not decode, or when an unset key
                has no literal SU2 default.
    ``raw``     the value text as in the file (trimmed); for an unset key the
                encoded SU2 default, or ``None``.
    ``source``  one of :data:`SOURCES`.
    ``is_set``  the key is present in the file (of this scope or, for a zone,
                the master it falls back to; see ``scope``).
    ``read_only`` no codec for the family yet (interim rule).
    ``default`` SU2's default as a typed value, or ``None``.
    ``scope``   the scope the value comes from.
    ``inherited_from`` the scope a zone took the value from (``"master"``)
                when the zone file does not set the key; else ``None``.
    """

    key: str
    value: Any
    raw: str | None
    source: str
    is_set: bool
    read_only: bool
    diagnostics: tuple[Diagnostic, ...] = ()
    default: Any = None
    scope: str = MASTER
    inherited_from: str | None = None

    @property
    def inherited(self) -> bool:
        return self.inherited_from is not None


@dataclass(frozen=True)
class ChangeEvent:
    """Passed to :meth:`Case.subscribe` callbacks. ``kind``: set, unset, load,
    zones (the zone list changed; ``scope`` is the zone added or removed, or
    the master). ``key`` is ``None`` for a load and a zones event."""

    kind: str
    key: str | None
    scope: str


# ------------------------------------------------------------------ scopes
class Scope:
    """One scope of a case: a document, the source of each key, and an
    optional parent scope to fall back to (a zone's parent is the master)."""

    def __init__(self, scope_id: str, document: CfgDocument, parent: "Scope | None" = None,
                 *, generated: bool = False, filename: str | None = None,
                 missing: str | None = None):
        self.id = scope_id
        self.document = document
        self.parent = parent
        self.document.scope = scope_id
        #: a zone: its CONFIG_LIST entry, as written
        self.filename = filename
        #: a zone whose file could not be read: why (cleared by the first edit)
        self.missing = missing
        #: upper-case key -> source ("imported" or "user")
        self.sources: dict[str, str] = {k: "imported" for k in document.keys()}
        #: a generated (new-case) scope keeps its values here; the document
        #: is rendered from them
        self.generated = generated
        self.values: dict[str, str] = {}

    def has(self, name: str) -> bool:
        return self.document.has(name)

    def resolve(self, name: str) -> "Scope | None":
        """The scope that sets ``name``: this one, else the parent chain
        (SU2 does not pass ``NO_INHERITANCE`` keys down)."""
        if self.has(name):
            return self
        if self.parent is None or name in NO_INHERITANCE:
            return None
        return self.parent.resolve(name)

    def renumber(self, scope_id: str) -> None:
        self.id = scope_id
        self.document.scope = scope_id


def _check_raw(text: str, key: str) -> str:
    """Raw value text the document would accept (trimmed), else InvalidValueError."""
    if not isinstance(text, str):
        raise InvalidValueError("wrong_type", "raw value must be a string", key=key)
    for ch, why in (("\n", "a newline"), ("\r", "a carriage return"),
                    ("%", "'%' (starts a comment)"),
                    ("\\", "'\\' (continues the line in SU2)"), (CTRL_Z, "Ctrl-Z")):
        if ch in text:
            raise InvalidValueError("unsafe_raw", f"value contains {why}: {text!r}", key=key)
    if any(ord(ch) > 127 for ch in text):  # the rule of codecs.scalar.check_bare_string
        raise InvalidValueError("non_ascii_value",
                                f"{key}: value contains non-ASCII characters: {text!r}; SU2_CFD "
                                "on Windows cannot open such a file name and SU2's Python "
                                "scripts may fail to read the file", key=key)
    value = c_trim(text)
    try:
        tokenize_value(" " + value)
    except TokenizeError as exc:
        raise InvalidValueError(exc.code, f"{key}: {exc}", key=key) from None
    return value


def _optional_predicates():
    """The feature model's PredicateSet, or None while it is not available."""
    name = f"{__package__}.predicates"
    try:
        predicates = importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name == name:
            return None, None
        return None, exc
    except ImportError as exc:
        return None, exc
    try:
        return predicates, predicates.load_predicates()
    except Exception as exc:  # noqa: BLE001 - module being written right now
        return predicates, exc


def _optional_rules():
    name = f"{__package__}.codecs.rules"
    try:
        rules = importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name == name:
            return None
        return exc
    except ImportError as exc:
        return exc
    return rules


class Case:
    """A config case (L2). Build one with :meth:`new` or :meth:`read`."""

    def __init__(self, document: CfgDocument, *, table=None, generated: bool = False,
                 path: str | Path | None = None):
        if table is None:
            from .options import load_options
            table = load_options()
        self.table = table
        self._scopes: dict[str, Scope] = {MASTER: Scope(MASTER, document, generated=generated)}
        self._path: Path | None = Path(path) if path is not None else document.path
        self._subscribers: list[Callable[[ChangeEvent], None]] = []
        self._subscriber_errors: list[Diagnostic] = []
        self._user_changed = False
        self._fresh_zone: str | None = None
        self._remove_index: int | None = None
        #: Warnings of the last :meth:`write` (``mesh_not_in_target``): the
        #: return value stays the path; read this list after writing.
        self.last_write_diagnostics: list[Diagnostic] = []

    # ------------------------------------------------------------- create
    @classmethod
    def new(cls, *, table=None) -> "Case":
        """An empty case: no keys at all. Every key reads as its SU2 default."""
        return cls(CfgDocument.parse("", scope=MASTER), table=table, generated=True)

    @classmethod
    def read(cls, path: str | Path, *, table=None) -> "Case":
        """Read a config file. Lenient: any file loads; problems are reported
        by :meth:`validate`."""
        doc = CfgDocument.read(path, scope=MASTER)
        case = cls(doc, table=table, path=path)
        case._sync_zones(emit=False)
        return case

    def reload(self) -> None:
        """Read the file again (all edits are dropped); emits a ``load`` event."""
        if self._path is None:
            raise ValueError("the case has no file to reload")
        doc = CfgDocument.read(self._path, scope=MASTER)
        self._scopes = {MASTER: Scope(MASTER, doc)}
        self._sync_zones(emit=False)
        self._user_changed = False
        self._emit("load", None, MASTER)

    # ------------------------------------------------------------- inspect
    @property
    def path(self) -> Path | None:
        return self._path

    @property
    def modified(self) -> bool:
        """True after any set/unset since the case was read or created."""
        return self._user_changed

    def scopes(self) -> list[str]:
        return list(self._scopes)

    def _scope(self, scope: str) -> Scope:
        try:
            return self._scopes[scope]
        except (KeyError, TypeError):
            raise UnknownScopeError("unknown_scope", f"unknown scope {scope!r}; this case has "
                                    + ", ".join(self._scopes)) from None

    def document(self, scope: str = MASTER) -> CfgDocument:
        return self._scope(scope).document

    def keys(self, scope: str = MASTER) -> list[str]:
        """Keys set in this scope's file, upper case, in file order."""
        return self._scope(scope).document.keys()

    def is_set(self, key: str, scope: str = MASTER) -> bool:
        """The key is present in this scope's file (or its parent's)."""
        return self._scope(scope).resolve(self._name(key)) is not None

    @staticmethod
    def _name(key: str) -> str:
        if not isinstance(key, str) or not key:
            raise UnknownKeyError("unknown_key", f"invalid key {key!r}", key=None)
        return ascii_upper(key)

    def _spec(self, key: str):
        name = self._name(key)
        if not self.table.has(name):
            note = self.table.is_deprecated(name) if hasattr(self.table, "is_deprecated") else None
            extra = f" ({note})" if note else ""
            raise UnknownKeyError("unknown_key", f"{key!r} is not an SU2 v8.6 option{extra}",
                                  key=name)
        return self.table.get(name)

    # ------------------------------------------------------------------ get
    def get(self, key: str, scope: str = MASTER) -> Value:
        sc = self._scope(scope)
        name = self._name(key)
        owner = sc.resolve(name)
        if owner is None:
            spec = self._spec(key)
            return self._default_value(spec, sc)
        entry = owner.document.entry(name)
        source = owner.sources.get(name, "imported")
        inherited = owner.id if owner is not sc else None
        diags: list[Diagnostic] = []
        if not self.table.has(name):
            diags.append(Diagnostic("error", "unknown_key", "invalid option name", key=name,
                                    line=entry.line, scope=owner.id))
            return Value(name, None, entry.raw, source, True, True, tuple(diags), None, owner.id,
                         inherited)
        spec = self.table.get(name)
        default = self._typed_default(spec)[0]
        codec = self._codec(spec)
        if codec is None:
            return Value(name, None, entry.raw, source, True, True, (), default, owner.id,
                         inherited)
        value = None
        try:
            value = codec.decode(entry.value_text, spec)
        except CodecError as exc:
            diags.append(exc.to_diagnostic(line=entry.line, scope=owner.id))
        except Exception as exc:  # noqa: BLE001 - a codec bug must not hide the file
            diags.append(Diagnostic("warning", "codec_internal_error",
                                    f"{spec.codec} codec failed: {exc!r}", key=name,
                                    line=entry.line, scope=owner.id))
        else:
            for d in codec.check(value, spec):
                diags.append(d)
        return Value(name, value, entry.raw, source, True, False, tuple(diags), default, owner.id,
                     inherited)

    def _codec(self, spec):
        try:
            return codec_for(spec)
        except Exception:  # noqa: BLE001 - a broken family module counts as missing
            return None

    def _typed_default(self, spec) -> tuple[Any, str | None]:
        codec = self._codec(spec)
        if codec is None or spec.default is None:
            return None, None
        config = getattr(spec, "default_config", None)
        if config is not None:  # the option table's config text of the default
            try:
                return codec.decode(config, spec), config
            except Exception:  # noqa: BLE001 - fall back to the typed default
                pass
        try:
            raw = codec.encode(spec.default, spec)
            return codec.decode(raw, spec), raw
        except Exception:  # noqa: BLE001 - e.g. an empty string default
            return spec.default, None

    def _default_value(self, spec, sc: Scope) -> Value:
        value, raw = self._typed_default(spec)
        read_only = self._codec(spec) is None
        source = "su2_default"
        diags: tuple[Diagnostic, ...] = ()
        mod, ps = _optional_predicates()
        if mod is not None and not isinstance(ps, Exception) and ps is not None:
            try:
                lookup = self._lookup(mod, sc)
                if ps.explicit(spec.name, lookup, self._objects_for(sc.id)) is True:
                    source = "explicit_when"
                    diags = (self._explicit_missing(spec.name, ps, sc.id),)
            except Exception:  # noqa: BLE001 - feature model is advisory here
                pass
        return Value(spec.name, value, raw, source, False, read_only, diags, value, sc.id)

    @staticmethod
    def _explicit_missing(name: str, ps, scope: str) -> Diagnostic:
        try:
            why = ps.describe(ps.explicit_when(name))
        except Exception:  # noqa: BLE001
            why = "the feature model requires it"
        return Diagnostic("error", "explicit_value_missing",
                          f"SU2 needs an explicit value here ({why}); set it before writing",
                          key=name, scope=scope)

    # ------------------------------------------------------------------ set
    def set(self, key: str, value: Any, scope: str = MASTER) -> None:
        """Set a typed value: codec ``encode`` -> document. Source becomes ``user``."""
        sc = self._scope(scope)
        spec = self._spec(key)
        codec = self._codec(spec)
        if codec is None:
            raise ReadOnlyKeyError(
                "read_only", f"{spec.name} ({spec.codec}) has no codec yet and is read-only; "
                "use set_raw", key=spec.name)
        try:
            text = codec.encode(value, spec)
        except CodecError as exc:
            raise InvalidValueError(exc.code, f"{spec.name}: {exc.message}", key=spec.name,
                                    diagnostics=[exc.to_diagnostic(scope=sc.id)]) from None
        problems = errors(codec.check(value, spec))
        if problems:
            raise InvalidValueError(problems[0].code, f"{spec.name}: {problems[0].message}",
                                    key=spec.name, diagnostics=problems)
        text = _check_raw(text, spec.name)  # the codec contract, enforced
        self._apply(sc, spec, text)

    def set_raw(self, key: str, text: str, scope: str = MASTER) -> None:
        """Set the raw value text (interim rule, tests). Checked by tokenizing
        only; :meth:`validate` reports what SU2 would reject."""
        sc = self._scope(scope)
        spec = self._spec(key)
        self._apply(sc, spec, _check_raw(text, spec.name))

    def _apply(self, sc: Scope, spec, text: str) -> None:
        name = spec.name
        if sc.generated:
            sc.values[name] = text
            self._render(sc)
        else:
            doc = sc.document
            if doc.has(name):
                # the same text again: leave the line (and its bytes) alone
                if doc.get_raw(name) != text:
                    try:
                        doc.set_raw(name, text)
                    except UnsafeEditError as exc:  # e.g. a lone CR in the entry's lines
                        raise InvalidValueError("unsafe_edit", str(exc), key=name) from None
            else:
                self._insert_new(doc, spec, text)
        sc.sources[name] = "user"
        sc.missing = None
        self._user_changed = True
        self._emit("set", name, sc.id)
        if name == "CONFIG_LIST" and sc.id == MASTER:
            self._sync_zones()

    def _insert_new(self, doc: CfgDocument, spec, text: str) -> None:
        """Insert a key that the document does not have yet. Default place:
        after the last key of the same option group (else the end). The
        :data:`KEY_ORDER` constraints win over that: the new key goes after
        every present key it must follow and before every present key that
        must follow it. Existing lines never move (review 2, D6)."""
        name = spec.name
        keys = doc.keys()
        pos = {k: i for i, k in reversed(list(enumerate(keys)))}  # first occurrence
        follow = [k for k in keys if (k, name) in ORDER_PAIRS]     # must come before `name`
        precede = [k for k in keys if (name, k) in ORDER_PAIRS]    # must come after `name`
        lo = max((pos[k] for k in follow), default=-1)
        hi = min((pos[k] for k in precede), default=len(keys))
        anchor = None
        for k in keys:
            if self.table.has(k) and self.table.get(k).group == spec.group:
                anchor = k
        if anchor is not None and lo <= pos[anchor] < hi:
            doc.insert(name, text, after=anchor)
        elif precede and lo < hi:
            doc.insert(name, text, before=keys[hi])
        elif follow:
            # nothing after it is constrained, or the file already breaks the
            # order (lo >= hi): SU2 reads a key's prerequisites first, so stay after them
            doc.insert(name, text, after=keys[lo])
        elif anchor is not None:
            doc.insert(name, text, after=anchor)
        else:
            doc.insert(name, text)

    # ---------------------------------------------------------------- unset
    def unset(self, key: str, scope: str = MASTER) -> bool:
        """Remove the key from this scope's file; it reads as ``su2_default``
        again. Returns False when the key was not set. A key unknown to SU2
        that is in the file can be unset too."""
        sc = self._scope(scope)
        name = self._name(key)
        if not sc.has(name):
            if not self.table.has(name):
                self._spec(key)  # raises UnknownKeyError
            return False
        if sc.generated:
            sc.values.pop(name, None)
            self._render(sc)
        else:
            sc.document.remove(name)
        sc.sources.pop(name, None)
        self._user_changed = True
        self._emit("unset", name, sc.id)
        if name == "CONFIG_LIST" and sc.id == MASTER:
            self._sync_zones()
        return True

    # ---------------------------------------------------- new-case rendering
    def _render(self, sc: Scope) -> None:
        sc.document = CfgDocument.parse(render_new_case(sc.values, self.table), scope=sc.id)
        sc.document.path = self._path if sc.id == MASTER else self._zone_file(sc)

    # ------------------------------------------------------------- validate
    def validate(self, scope: str | None = None) -> list[Diagnostic]:
        """Structured diagnostics of the case (all scopes when ``scope`` is None).

        Document syntax + SU2 vocabulary (``check_document``), codec decode
        and check of every set key that has a codec, the cross-key rules of
        ``codecs.rules`` and the feature model's warnings and
        ``explicit_value_missing`` errors (each when its module exists).
        """
        scopes = [self._scope(scope)] if scope is not None else list(self._scopes.values())
        out: list[Diagnostic] = []
        from .objects import validate_all
        for sc in scopes:
            out.extend(self._validate_scope(sc))
            out.extend(validate_all(self, sc.id))
        return out

    def _validate_scope(self, sc: Scope) -> list[Diagnostic]:
        """One scope. A zone is checked as SU2 builds it: its own file for
        syntax, vocabulary and codecs; its effective values (own, then
        inherited from the master) for the cross-key rules and the feature
        model. In the master, a ``key_inapplicable`` warning is dropped when
        the key applies in at least one zone that inherits it."""
        doc = sc.document
        out = check_document(doc, self.table)
        if sc.parent is not None:
            out.extend(self._zone_diagnostics(sc))
        elif self.zone_scopes():
            out.extend(self._package_diagnostics(sc))
        flagged ={d.key for d in out if d.severity == "error" and d.key}
        typed: dict[str, Any] = {}
        lines: dict[str, int] = {}
        seen: set[str] = set()
        for e in doc.entries():
            if e.name in seen:
                continue
            seen.add(e.name)
            if e.line is not None:
                lines[e.name] = e.line
            if e.name in flagged or not self.table.has(e.name) \
                    or self.table.get(e.name).name != e.name:
                continue
            spec = self.table.get(e.name)
            codec = self._codec(spec)
            if codec is None:
                continue
            try:
                value = codec.decode(e.value_text, spec)
            except CodecError as exc:
                out.append(exc.to_diagnostic(line=e.line, scope=sc.id))
                continue
            except Exception as exc:  # noqa: BLE001
                out.append(Diagnostic("warning", "codec_internal_error",
                                      f"{spec.codec} codec failed: {exc!r}", key=e.name,
                                      line=e.line, scope=sc.id))
                continue
            typed[e.name] = value
            try:
                out.extend(codec.check(value, spec))
            except Exception as exc:  # noqa: BLE001
                out.append(Diagnostic("warning", "codec_internal_error",
                                      f"{spec.codec} codec check failed: {exc!r}",
                                      key=e.name, line=e.line, scope=sc.id))

        rules = _optional_rules()
        if isinstance(rules, Exception):
            out.append(Diagnostic("info", "rules_unavailable",
                                  f"cross-key rules not checked: {rules}", scope=sc.id))
        elif rules is not None and hasattr(rules, "check_cross_keys"):
            inherited: dict[str, Any] = {}
            if sc.parent is not None:  # the zone's effective values
                inherited = {k: v for k, v in self._typed_values(sc.parent).items()
                             if k not in NO_INHERITANCE}

            def get_typed(key: str) -> Any:
                name = ascii_upper(key)
                if name in typed:
                    return typed[name]
                if name in flagged and doc.has(name):
                    # set, but already reported as an error: the rules see its
                    # tokens (Undecoded), not "unset" (no false "missing" error)
                    try:
                        return rules.Undecoded(doc.get_tokens(name))
                    except (KeyError, ValueError, TokenizeError):
                        return rules.Undecoded()
                return inherited.get(name)
            try:
                ndim = self.mesh_dimension(sc.id)
                found = list(rules.check_cross_keys(get_typed, self.table, ndim=ndim))
                if sc.parent is not None and found:
                    # a rule broken by master keys alone is reported in the master
                    def master_typed(key: str) -> Any:
                        return self._typed_values(sc.parent).get(ascii_upper(key))
                    seen_master = {(d.code, d.key, d.message) for d in
                                   rules.check_cross_keys(master_typed, self.table, ndim=ndim)}
                    found = [d for d in found if (d.code, d.key, d.message) not in seen_master
                             or (d.key is not None and doc.has(d.key))]
                out.extend(found)
            except Exception as exc:  # noqa: BLE001 - module being written right now
                out.append(Diagnostic("warning", "rules_internal_error",
                                      f"cross-key rules failed: {exc!r}", scope=sc.id))

        mod, ps = _optional_predicates()
        if isinstance(ps, Exception):
            out.append(Diagnostic("info", "predicates_unavailable",
                                  f"feature model not checked: {ps}", scope=sc.id))
        elif ps is not None:
            try:
                lookup = self._lookup(mod, sc)
                objs = self._objects_for(sc.id)
                found = ps.check(lookup, set_keys=doc.keys(), scope=sc.id, lines=lines,
                                 objects=objs)
                if sc.parent is None:
                    found = self._drop_inherited_inapplicable(found, sc, mod, ps)
                out.extend(found)
                for name in ps.missing_explicit(lookup, objs):
                    out.append(self._explicit_missing(name, ps, sc.id))
            except Exception as exc:  # noqa: BLE001
                out.append(Diagnostic("warning", "predicates_internal_error",
                                      f"feature model failed: {exc!r}", scope=sc.id))
        return out

    def _drop_inherited_inapplicable(self, found: list[Diagnostic], master: Scope, mod,
                                     ps) -> list[Diagnostic]:
        """Master ``key_inapplicable`` warnings minus the keys that apply in a
        zone which inherits them (a multiphysics master sets physics keys for
        its zones, plan row P4)."""
        zones = [z for z in self._scopes.values() if z.parent is master]
        if not zones or not found:
            return found
        lookups = [(z, self._lookup(mod, z)) for z in zones]
        kept = []
        for d in found:
            if d.code == "key_inapplicable" and d.key and d.key not in NO_INHERITANCE and any(
                    not z.has(d.key) and ps.applies(d.key, lk, self._objects_for(z.id)) is not False
                    for z, lk in lookups):
                continue
            kept.append(d)
        return kept

    def _typed_values(self, sc: Scope) -> dict[str, Any]:
        """Decoded values of the keys set in one scope's file (codec keys only)."""
        out: dict[str, Any] = {}
        for e in sc.document.entries():
            if e.name in out or not self.table.has(e.name) \
                    or self.table.get(e.name).name != e.name:
                continue
            spec = self.table.get(e.name)
            codec = self._codec(spec)
            if codec is None:
                continue
            try:
                out[e.name] = codec.decode(e.value_text, spec)
            except Exception:  # noqa: BLE001 - reported by the scope's own check
                continue
        return out

    def _zone_diagnostics(self, sc: Scope) -> list[Diagnostic]:
        out: list[Diagnostic] = []
        if sc.missing:
            out.append(Diagnostic("error", "zone_file_missing",
                                  f"zone config {sc.filename} named in CONFIG_LIST could not "
                                  f"be read ({sc.missing}); SU2 stops", key="CONFIG_LIST",
                                  scope=sc.id))
            return out
        owner = sc.resolve("SOLVER")
        if owner is not None and owner is not sc:
            try:
                toks = owner.document.get_tokens("SOLVER")
            except (KeyError, ValueError, TokenizeError):
                toks = []
            if toks and ascii_upper(toks[0]) == "MULTIPHYSICS":
                out.append(Diagnostic("error", "zone_solver_missing",
                                      "the zone sets no SOLVER and inherits SOLVER= MULTIPHYSICS "
                                      "from the master; SU2 fails. Set the zone's SOLVER",
                                      key="SOLVER", scope=sc.id))
        if not self._multizone_mesh():
            # one mesh per zone (review 2, D3); SU2 opens it from the master's folder
            mesh = self._mesh_path(sc.id)
            if mesh is not None and not mesh.is_file():
                out.append(Diagnostic("warning", "zone_mesh_missing",
                                      f"the zone's mesh {self.mesh_filename(sc.id)} is not in "
                                      f"{mesh.parent} (MULTIZONE_MESH= NO: each zone opens its "
                                      "own mesh, relative to the master's folder); SU2 stops "
                                      "when it reads the mesh", key="MESH_FILENAME", scope=sc.id))
        return out

    def _package_diagnostics(self, master: Scope) -> list[Diagnostic]:
        """Master checks of a package against its mesh (review 2, D3):
        ``CConfig::SetnZone`` takes the zone count of a multizone problem with
        ``MULTIZONE_MESH= YES`` from the master's mesh, and stops when
        CONFIG_LIST names another count. Checked only when the mesh can be
        read; zones beyond the mesh then have no marker check."""
        typed = self._typed_values(master)
        solver = typed.get("SOLVER")
        if not (solver == "MULTIPHYSICS" or typed.get("MULTIZONE") is True) \
                or not self._multizone_mesh():
            return []
        mesh = self._mesh_path(MASTER)
        info = self._mesh_info(mesh) if mesh is not None else None
        if info is None:
            return []
        n_list, n_mesh = len(self.zone_scopes()), len(info.zones)
        if n_list == n_mesh:
            return []
        extra = self.zone_scopes()[n_mesh:]
        tail = f"; {', '.join(extra)} have no zone in the mesh" if extra else ""
        return [Diagnostic("error", "config_list_zone_count",
                           f"CONFIG_LIST names {n_list} zone(s) but the mesh "
                           f"{self.mesh_filename(MASTER)} has NZONE= {n_mesh} "
                           f"(MULTIZONE_MESH= YES){tail}; SU2 stops (\"Number of CONFIG_LIST "
                           "must match number of zones in mesh file\")", key="CONFIG_LIST",
                           scope=master.id)]

    def mesh_write_diagnostics(self, path: str | Path | None = None) -> list[Diagnostic]:
        """Warnings for writing the master to ``path`` (default: the case's
        path): ``mesh_not_in_target`` for every mesh SU2 would open from that
        folder that is not there. Writing never copies meshes (review 2, D3)."""
        target = Path(path) if path is not None else self._path
        if target is None:
            return []
        out: list[Diagnostic] = []
        seen: set[str] = set()
        for sid in [MASTER] + self.zone_scopes():
            if sid != MASTER and (self.zone_missing(sid) or self._multizone_mesh()
                                  and not self._scopes[sid].has("MESH_FILENAME")
                                  and not self._scopes[sid].has("MESH_FORMAT")):
                continue  # a zone of a multizone mesh opens the master's mesh
            if sid == MASTER and self.zone_scopes() and not self._multizone_mesh() \
                    and not self._scopes[MASTER].has("MESH_FILENAME"):
                continue  # one mesh per zone; the master opens none of its own
            dest = self._mesh_path(sid, target)
            if dest is None or str(dest) in seen:
                continue
            seen.add(str(dest))
            if not dest.is_file():
                src = self._mesh_path(sid)
                had = src is not None and src.is_file() and str(src) != str(dest)
                out.append(Diagnostic(
                    "warning", "mesh_not_in_target",
                    f"the mesh {self.mesh_filename(sid)} is not in {dest.parent}"
                    + (f" (it is in {src.parent}; meshes are not copied)" if had else "")
                    + "; SU2 needs it there to run the written case",
                    key="MESH_FILENAME", scope=sid))
        return out

    # ----------------------------------------------------------- applicable
    def applicable(self, scope: str = MASTER) -> list[str]:
        """Keys an empty widget set should show for the current feature choice,
        in navigator order: every key except those whose feature-model
        predicate is false. Without the feature model: every key."""
        sc = self._scope(scope)
        try:
            from .schema import load_schema
            keys = load_schema().keys()
        except Exception:  # noqa: BLE001
            keys = self.table.keys()
        mod, ps = _optional_predicates()
        if mod is None or ps is None or isinstance(ps, Exception):
            return list(keys)
        lookup = self._lookup(mod, sc)
        objs = self._objects_for(sc.id)
        return [k for k in keys if ps.applies(k, lookup, objs) is not False]

    def _objects_for(self, scope: str):
        """The ``object_exists`` lookup of the feature model for a scope
        (``objects.ObjectLookup``), or None while one is already being
        evaluated (an object type reading a default must not recurse)."""
        if self.__dict__.get("_in_object_lookup"):
            return None
        try:
            from .objects import ObjectLookup
        except Exception:  # noqa: BLE001 - objects are optional here
            return None
        return _GuardedObjects(self, ObjectLookup(self, scope))

    def _lookup(self, mod, sc: Scope):
        """The feature model's lookup of a scope: its file, then (a zone) the
        master's file, then SU2's defaults."""
        parent = self._lookup(mod, sc.parent) if sc.parent is not None else None
        return mod.lookup_from_document(sc.document, table=self.table, parent=parent)

    # ---------------------------------------------------------------- zones
    def zone_scopes(self) -> list[str]:
        """The zone scope ids, in CONFIG_LIST order."""
        return [s for s in self._scopes if s != MASTER]

    def zone_filename(self, scope: str) -> str:
        """The zone's CONFIG_LIST entry, as written."""
        sc = self._scope(scope)
        if sc.parent is None:
            raise UnknownScopeError("not_a_zone", f"{scope!r} is not a zone scope")
        return sc.filename

    def zone_missing(self, scope: str) -> bool:
        """True while the zone's file could not be read and nobody edited it."""
        return bool(self._scope(scope).missing)

    def add_zone(self, filename: str, *, index: int | None = None) -> str:
        """Add a zone config (a new, empty file) and name it in the master's
        ``CONFIG_LIST`` at ``index`` (default: the end). Returns its scope id;
        later zones are renumbered."""
        names = [self.zone_filename(s) for s in self.zone_scopes()]
        if not isinstance(filename, str) or not filename.strip():
            raise InvalidValueError("bad_zone_name", f"invalid zone file name {filename!r}",
                                    key="CONFIG_LIST")
        filename = filename.strip()
        if filename in names:
            raise InvalidValueError("duplicate_zone", f"{filename} is already a zone",
                                    key="CONFIG_LIST")
        pos = len(names) if index is None else max(0, min(index, len(names)))
        names.insert(pos, filename)
        self._fresh_zone = filename
        try:
            self._set_config_list(names)
        finally:
            self._fresh_zone = None
        return f"zone:{pos}"

    def remove_zone(self, scope: str) -> None:
        """Drop a zone and its CONFIG_LIST entry (the file on disk is left
        alone); later zones are renumbered. Removing the last zone removes
        ``CONFIG_LIST``."""
        self.zone_filename(scope)  # raises for the master / an unknown scope
        k = self.zone_scopes().index(scope)
        names = [self.zone_filename(s) for s in self.zone_scopes()]
        del names[k]
        self._remove_index = k
        try:
            if names:
                self._set_config_list(names)
            else:
                self.unset("CONFIG_LIST")
        finally:
            self._remove_index = None

    def _set_config_list(self, names: list[str]) -> None:
        spec = self._spec("CONFIG_LIST")
        if self._codec(spec) is not None:
            self.set("CONFIG_LIST", tuple(names))
        else:
            self.set_raw("CONFIG_LIST", "( " + ", ".join(names) + " )")

    def _config_list(self) -> list[str]:
        doc = self._scopes[MASTER].document
        if not doc.has("CONFIG_LIST"):
            return []
        spec = self.table.get("CONFIG_LIST") if self.table.has("CONFIG_LIST") else None
        codec = self._codec(spec) if spec is not None else None
        if codec is not None:
            try:
                return list(codec.decode(doc.entry("CONFIG_LIST").value_text, spec))
            except Exception:  # noqa: BLE001 - fall back to SU2's tokens
                pass
        try:
            toks = doc.get_tokens("CONFIG_LIST")
        except (KeyError, ValueError, TokenizeError):
            return []
        return [] if toks == ["NONE"] else toks

    def _zone_file(self, sc: Scope) -> Path | None:
        from .package import zone_path
        base = self._path.parent if self._path is not None else None
        return zone_path(base, sc.filename) if sc.filename else None

    def _sync_zones(self, *, emit: bool = True) -> None:
        """Make the zone scopes follow the master's CONFIG_LIST. A zone keeps
        its document while its file name stays listed; a newly listed name is
        read from the master's folder (a case with a folder) or starts empty."""
        from .package import read_zone
        master = self._scopes[MASTER]
        names = self._config_list()
        old = [self._scopes[s] for s in self.zone_scopes()]
        # snapshot before the loop renumbers the kept scopes in place (review 2, D9)
        before = [(z.id, z.filename) for z in old]
        removed = getattr(self, "_remove_index", None)
        if removed is not None and removed < len(old):
            gone = [old.pop(removed)]
        else:
            gone = []
        fresh = getattr(self, "_fresh_zone", None)
        pool = list(old)
        zones: list[Scope] = []
        for i, name in enumerate(names):
            sid = f"zone:{i}"
            match = None if name == fresh else next((z for z in pool if z.filename == name), None)
            if match is not None:
                pool.remove(match)
                match.renumber(sid)
                match.parent = master
                zones.append(match)
                continue
            doc, why = (None, "")
            if name != fresh and self._path is not None:
                doc, why = read_zone(self._path.parent, name, sid)
            if doc is not None:
                zones.append(Scope(sid, doc, master, filename=name))
                continue
            sc = Scope(sid, CfgDocument.parse("", scope=sid), master, generated=True,
                       filename=name, missing=(why or None) if name != fresh else None)
            sc.document.path = self._zone_file(sc)
            zones.append(sc)
        gone.extend(pool)
        after = [(z.id, z.filename) for z in zones]
        self._scopes = {MASTER: master, **{z.id: z for z in zones}}
        if emit and (after != before or gone):
            # one event per scope id whose zone changed: a removed or vanished id,
            # or an id that now holds another file (renumbered or new)
            ids = [z[0] for z in before if z not in after]
            ids += [z[0] for z in after if z not in before]
            ids = list(dict.fromkeys(ids))
            for sid in ids or [MASTER]:
                self._emit("zones", None, sid)

    # ----------------------------------------------------------------- mesh
    def mesh_filename(self, scope: str = MASTER) -> str:
        """The mesh file SU2 opens for this scope: the effective
        ``MESH_FILENAME`` (zone, else master, else ``mesh``) with the
        extension of the effective ``MESH_FORMAT`` (``GetMesh_FileName``).
        With ``MULTIZONE_MESH= YES`` (the default) zones share the master's
        multizone mesh unless they name their own; see :meth:`mesh_zone`."""
        from .package import mesh_file_name
        sc = self._scope(scope)

        def token(key: str, default: str) -> str:
            owner = sc.resolve(key)
            if owner is None:
                return default
            try:
                toks = owner.document.get_tokens(key)
            except (KeyError, ValueError, TokenizeError):
                return default
            return toks[0] if toks else default
        return mesh_file_name(token("MESH_FILENAME", "mesh"),
                              ascii_upper(token("MESH_FORMAT", "SU2")))

    def mesh_zone(self, scope: str = MASTER) -> int | None:
        """For a zone of a ``MULTIZONE_MESH= YES`` package: its ``IZONE``
        (1-based) in the mesh file. ``None`` for the master and for zones
        with one mesh each (``MULTIZONE_MESH= NO``)."""
        sc = self._scope(scope)
        if sc.parent is None or not self._multizone_mesh():
            return None
        return self.zone_scopes().index(scope) + 1

    def _multizone_mesh(self) -> bool:
        """The master's effective ``MULTIZONE_MESH`` (SU2's default: YES)."""
        owner = self._scopes[MASTER].resolve("MULTIZONE_MESH")
        if owner is not None:
            try:
                return ascii_upper(owner.document.get_tokens("MULTIZONE_MESH")[0]) != "NO"
            except (KeyError, ValueError, IndexError, TokenizeError):
                pass
        return True

    def _mesh_path(self, scope: str, cfg_path: Path | None = None) -> Path | None:
        """The mesh file SU2 opens for ``scope`` when the master is at
        ``cfg_path`` (default: the case's path). SU2 resolves it against its
        working folder, the master's folder, also for a zone in a sub-folder
        (proven on the binary, review 2)."""
        from .mesh import mesh_path_for
        base = cfg_path if cfg_path is not None else self._path
        return None if base is None else mesh_path_for(base, self.mesh_filename(scope))

    def _mesh_info(self, path: Path):
        """``read_mesh_info`` of ``path``, cached per path and modification
        time; ``None`` when the file is missing or unreadable."""
        from .mesh import read_mesh_info
        try:
            st = path.stat()
        except OSError:
            return None
        stamp = (st.st_mtime_ns, st.st_size)
        cache = self.__dict__.setdefault("_mesh_cache", {})
        hit = cache.get(str(path))
        if hit is not None and hit[0] == stamp:
            info = hit[1]
        else:
            info = read_mesh_info(path)
            cache[str(path)] = (stamp, info)
        if not info.zones or errors(list(info.diagnostics)):
            return None
        return info

    def mesh_markers(self, scope: str = MASTER) -> list[str] | None:
        """The marker tags of this scope's mesh, in file order: the zone's
        ``IZONE`` block of a multizone mesh (:meth:`mesh_zone`), else every
        marker of the file. ``None`` when the case has no path yet or the
        mesh is missing or unreadable (then no mesh check is made). The mesh
        is read once per path and modification time. A zone beyond the
        mesh's NZONE gives ``None``; :meth:`validate` then reports
        ``config_list_zone_count`` in the master."""
        from .mesh import marker_tags
        sc = self._scope(scope)
        path = self._mesh_path(sc.id)
        info = self._mesh_info(path) if path is not None else None
        if info is None:
            return None
        izone = self.mesh_zone(sc.id)
        if izone is None:
            return marker_tags(info)
        if izone - 1 >= len(info.zones):
            return None
        return marker_tags(info, info.zones[izone - 1].index)

    def mesh_dimension(self, scope: str = MASTER) -> int | None:
        """NDIME (2 or 3) of this scope's mesh, read like :meth:`mesh_markers`
        (the zone's block of a multizone mesh, else the first zone). ``None``
        when the mesh cannot be read; the cross-key rules then warn instead
        of failing."""
        sc = self._scope(scope)
        path = self._mesh_path(sc.id)
        info = self._mesh_info(path) if path is not None else None
        if info is None or not info.zones:
            return None
        izone = self.mesh_zone(sc.id)
        k = 0 if izone is None else izone - 1
        if k >= len(info.zones):
            return None
        ndim = info.zones[k].ndim
        return ndim if ndim in (2, 3) else None

    # -------------------------------------------------------------- objects
    def objects(self, type: str, scope: str = MASTER) -> list:  # noqa: A002
        """The L3 objects of one type in a scope (``"Boundary"``,
        ``"Output"``, ``"Material"``, ``"FFDBox"``, ``"DesignVariable"``,
        ``"Objective"``, ``"Constraint"``). Live views; see ``objects.base``."""
        from .objects import object_type
        return object_type(type).list(self, self._scope(scope).id)

    def add(self, type: str, scope: str = MASTER, **fields: Any):  # noqa: A002
        """Create an object and write its key(s). Returns its view."""
        from .objects import object_type
        return object_type(type).add(self, self._scope(scope).id, **fields)

    def remove(self, obj) -> None:
        """Remove an object (a view from :meth:`objects` or :meth:`add`)."""
        from .objects import object_type
        object_type(obj.type).remove(self, obj)

    def reorder(self, type: str, scope: str, name: str, order) -> None:  # noqa: A002
        """Put the objects of one list in a new order (``Boundary``: the
        markers of a role list or a kind's list, see
        ``BoundaryType.reorder``). Raises ``ObjectError``."""
        from .objects import ObjectError, object_type
        typ = object_type(type)
        fn = getattr(typ, "reorder", None)
        if fn is None:
            raise ObjectError("not_supported", f"{type} objects have no order to set")
        fn(self, self._scope(scope).id, name, order)

    # ------------------------------------------------------------ subscribe
    def subscribe(self, callback: Callable[[ChangeEvent], None]) -> Callable[[], None]:
        """Call ``callback(ChangeEvent)`` after every set, unset and load.
        Returns a function that unsubscribes."""
        self._subscribers.append(callback)

        def unsubscribe() -> None:
            try:
                self._subscribers.remove(callback)
            except ValueError:
                pass
        return unsubscribe

    def _emit(self, kind: str, key: str | None, scope: str) -> None:
        """Tell every subscriber. A subscriber that raises does not stop the
        others (the edit is already applied): its failure is kept as a
        ``subscriber_error`` warning, see :meth:`subscriber_errors`."""
        event = ChangeEvent(kind, key, scope)
        for cb in list(self._subscribers):
            try:
                cb(event)
            except Exception as exc:  # noqa: BLE001 - one bad listener must not break an edit
                self._subscriber_errors.append(Diagnostic(
                    "warning", "subscriber_error",
                    f"a change listener failed on {kind}"
                    + (f" of {key}" if key else "") + f": {exc!r}", key=key, scope=scope))

    def subscriber_errors(self, *, clear: bool = False) -> list[Diagnostic]:
        """Failures of change listeners so far (``subscriber_error`` warnings);
        ``clear=True`` empties the list."""
        found = list(self._subscriber_errors)
        if clear:
            self._subscriber_errors.clear()
        return found

    # ---------------------------------------------------------------- write
    def to_bytes(self, scope: str = MASTER) -> bytes:
        return self._scope(scope).document.to_bytes()

    def write(self, path: str | Path | None = None, *, allow_invalid: bool = False) -> Path:
        """Write the master file (and, for a package, every zone file beside
        it; see :func:`package.write`). Strict: refuses when :meth:`validate`
        has an error, unless ``allow_invalid=True`` (an untouched file is then
        written back byte for byte). Returns the master path. A folder of
        ``path`` that does not exist yet is created, for a single file as for
        a package (nothing is created when the write is refused).

        Meshes are never copied: after the write,
        :attr:`last_write_diagnostics` holds a ``mesh_not_in_target`` warning
        for each mesh SU2 would not find beside the written file."""
        target = Path(path) if path is not None else self._path
        if target is None:
            raise ValueError("no path given and the case was not read from a file")
        if self.zone_scopes():
            from .package import write as write_package
            write_package(self, target, allow_invalid=allow_invalid)
            return target
        self.last_write_diagnostics = []
        if not allow_invalid:
            problems = errors(self.validate())
            if problems:
                raise InvalidDocumentError(
                    f"{len(problems)} error(s); the file would not be valid SU2 v8.6 input: "
                    + "; ".join(str(d) for d in problems[:5]), problems)
        doc = self.document(MASTER)
        warnings = self.mesh_write_diagnostics(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        doc.write(target, allow_invalid=True)
        self._path = target
        doc.path = target
        self.last_write_diagnostics = warnings
        return target

    def _written_to(self, files: dict[str, Path]) -> None:
        """After a package write: the case now lives at those files."""
        self._path = files[MASTER]
        for sid, dest in files.items():
            self._scopes[sid].document.path = dest

    # -------------------------------------------------------------- dry run
    def dry_run(self, **kw):
        """Run ``SU2_CFD -d`` on the case as it is now (convenience).

        A case read from a file is checked from its own folder (so meshes and
        zone files are found) without touching the file; a new case is
        written to a temporary folder first. Zone files are checked as they
        are in memory. ``kw`` goes to :func:`core.su2model.dryrun.dry_run`."""
        from .dryrun import dry_run
        data = self.to_bytes()
        zones = {self._scopes[s].filename: self.to_bytes(s) for s in self.zone_scopes()
                 if not self._scopes[s].missing}
        if zones:
            kw.setdefault("zones", zones)
        if self._path is not None:
            return dry_run(self._path, text=data, **kw)
        with tempfile.TemporaryDirectory(prefix="su2case_") as tmp:
            cfg = Path(tmp) / "case.cfg"
            cfg.write_bytes(data)
            return dry_run(cfg, **kw)


def render_new_case(values: dict[str, str], table) -> str:
    """The text of a generated (new) case: groups in navigator order, one
    ``% ---- <group> ----`` comment line per group, keys in option-table
    order inside a group, the chains of ``KEY_ORDER`` (DV keys, ...) in their order."""
    from .schema import load_schema
    schema = load_schema()
    order = {g.id: (g.order, g.title) for g in schema.groups()}
    by_group: dict[tuple[int, str], list[str]] = {}
    for name in values:
        if schema.has(name):
            gid = schema.get(name).group
            key = order[gid]
        else:  # not in the schema: a table group, after the known ones
            key = (len(order), table.get(name).group if table.has(name) else "Other")
        by_group.setdefault(key, []).append(name)
    table_order = {k: i for i, k in enumerate(table.keys())}
    blocks: list[tuple[str, list[str]]] = []
    for gkey in sorted(by_group):
        names = sorted(by_group[gkey], key=lambda n: (table_order.get(n, len(table_order)), n))
        blocks.append((gkey[1], names))
    # KEY_ORDER chains (DV_KIND < DV_MARKER < DV_PARAM < DV_VALUE, ...) across the file
    flat = [n for _, names in blocks for n in names]
    for chain in KEY_ORDER:
        slots = [i for i, n in enumerate(flat) if n in chain]
        for i, n in zip(slots, sorted((flat[i] for i in slots), key=chain.index)):
            flat[i] = n
    lines: list[str] = []
    k = 0
    for n, (title, names) in enumerate(blocks):
        if n:
            lines.append("")
        lines.append(f"% ---- {title} ----")
        for _ in names:
            name = flat[k]
            k += 1
            lines.append(f"{name}= {values[name]}")
    return "".join(line + "\n" for line in lines)


# ---------------------------------------------------------- module-level API
def read(path: str | Path, *, table=None) -> Case:
    """Read a config file into a :class:`Case` (lenient)."""
    return Case.read(path, table=table)


def new_case(*, table=None) -> Case:
    """An empty :class:`Case` (same as ``Case.new()``)."""
    return Case.new(table=table)


def write(case: Case, path: str | Path | None = None, *, allow_invalid: bool = False) -> Path:
    """Write a :class:`Case` (strict unless ``allow_invalid``)."""
    return case.write(path, allow_invalid=allow_invalid)


__all__ = [
    "MASTER", "SOURCES", "EVENT_KINDS",
    "Case", "Value", "ChangeEvent", "Scope",
    "CaseError", "UnknownKeyError", "UnknownScopeError", "ReadOnlyKeyError", "InvalidValueError",
    "read", "write", "new_case", "render_new_case",
]


class _GuardedObjects:
    """``ObjectLookup`` that marks the case while an object type runs, so
    a default read inside it does not ask for objects again."""

    def __init__(self, case: "Case", inner: Any):
        self._case, self._inner = case, inner

    def exists(self, kind: str, fields: Any = None) -> bool | None:
        d = self._case.__dict__
        if d.get("_in_object_lookup"):
            return None
        d["_in_object_lookup"] = True
        try:
            return self._inner.exists(kind, fields)
        except Exception:  # noqa: BLE001 - an unreadable object is "unknown"
            return None
        finally:
            d["_in_object_lookup"] = False
