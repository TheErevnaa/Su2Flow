"""Feature model: applicability predicates for SU2 v8.6 options (plan §5).

Qt-free, standard library only. Predicates are JSON data, checked when the
file loads, and evaluated by a small interpreter. There is no ``eval`` or
``exec`` anywhere.

Data file
---------
``data/predicates_v8_6.json``::

    {
      "format": "su2gui-predicates/1",
      "su2_version": "8.6.0",
      "definitions": {"is_rans": <predicate>, ...},
      "groups": [
        {"axis": "B_turbulence", "title": "...",
         "applies_when": <predicate>,            # optional group default
         "keys": {"SST_OPTIONS": {"applies_when": <predicate>,   # optional
                                  "explicit_when": <predicate>,  # optional
                                  "note": "..."}}}
      ]
    }

Every key listed in a group is a tier-1 key and must end up with an
``applies_when`` (its own or the group's). Members whose name starts with
``_`` are comments and are ignored. A file with any error is rejected as a
whole (:class:`PredicateError`); nothing is half-loaded.

Predicate grammar (one operator per JSON object)
------------------------------------------------
=====================================  =======================================
``{"true": []}`` / ``{"false": []}``   constants
``{"all": [p, ...]}``                  Kleene AND (one or more operands)
``{"any": [p, ...]}``                  Kleene OR (one or more operands)
``{"not": p}``                         Kleene NOT
``{"eq": [KEY, "v"]}``                 effective value of KEY is ``v``
``{"ne": [KEY, "v"]}``                 ``not eq``
``{"in": [KEY, ["v1", "v2"]]}``        effective value is one of the list
``{"contains": [KEY, "v"]}``           list-valued KEY holds ``v``
``{"is_set": KEY}``                    KEY is written in the file (or the
                                       parent scope); SU2 defaults don't count
``{"ref": "name"}``                    a named definition (cycles rejected)
``{"object_exists": {Kind: {f: v}}}``  an L3 object of that kind with those
                                       field values exists (callback; without
                                       one the result is unknown)
=====================================  =======================================

Load-time checks: unknown operator, wrong arity or JSON type, a KEY that is
not an SU2 8.6 option, a value outside the option's enum list, a bool value
other than ``YES``/``NO``, a non-numeric value for a numeric option,
``contains`` on a scalar option, an unknown or cyclic ``ref``, a key listed
twice, a tier-1 key without ``applies_when``.

Evaluation is three-valued: ``True``, ``False`` or ``None`` (unknown). An
unknown never hides a key.

Public API (stable; later phases call these)
--------------------------------------------
``load_predicates(path=None, table=None) -> PredicateSet``
    Cached for the default path and table.
``validate_predicate_data(data, table) -> list[str]``
    All load errors of a parsed JSON document (empty when valid).
``make_lookup(values=None, *, table=None, parent=None, defaults=True) -> Lookup``
    Effective-value lookup: set values, then the parent scope's set values
    (zone -> master), then SU2's literal default from the option table.
``lookup_from_document(doc, *, table=None, parent=None) -> Lookup``
    The same, from a ``CfgDocument`` (duck-typed: ``keys()``, ``get_tokens()``).
``evaluate(predicate, lookup, objects=None, definitions=None) -> bool | None``
``PredicateSet``:
    ``applies(key, lookup, objects=None) -> bool | None``
        ``None`` when unknown or the key has no predicate (tier 2): both mean
        "applicable"; tier 2 is shown under "advanced" (plan §5.2).
    ``explicit(key, lookup, objects=None) -> bool | None``
        Whether SU2 needs an explicit value (plan §3). ``False`` without an
        ``explicit_when``.
    ``tier(key) -> int`` (1 or 2)
    ``applicable_keys(lookup, objects=None) -> list[str]``
        Tier-1 keys whose ``applies_when`` is true or unknown, in file order.
    ``check(values_or_lookup, set_keys=None, scope=None, *, objects=None,
    lines=None) -> list[Diagnostic]``
        A warning ``key_inapplicable`` for each set key whose predicate is
        false. Never an error.
    ``missing_explicit(lookup, objects=None) -> list[str]``
        Keys whose ``explicit_when`` is true but which are not set.
    ``keys()``, ``has_predicate(key)``, ``axis(key)``, ``applies_when(key)``,
    ``explicit_when(key)``, ``definitions``, ``describe(predicate)``.

``objects`` is either a callable ``objects(kind, fields) -> bool | None`` or
an object with an ``exists(kind, fields)`` method.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from .diagnostics import Diagnostic

DATA_FILE = Path(__file__).resolve().parent / "data" / "predicates_v8_6.json"
FORMAT = "su2gui-predicates/1"

#: Axes of plan §5.4, plus "H_common" for keys that apply to every solver.
AXES: tuple[str, ...] = (
    "A_solver", "B_turbulence", "C_time", "D_adjoint_design",
    "E_thermo_transport", "F_modules", "G_zones", "H_common",
)

OPERATORS: tuple[str, ...] = (
    "true", "false", "all", "any", "not", "eq", "ne", "in", "contains",
    "is_set", "ref", "object_exists",
)

#: Keys a zone does not inherit from the master (``CConfig::SetDefaultFromConfig``,
#: CConfig.cpp:3477 in v8.6.0).
NO_INHERITANCE = frozenset({"SCREEN_OUTPUT", "HISTORY_OUTPUT"})

#: SU2's value delimiters (``CConfig::TokenizeString``).
_DELIMS = re.compile(r"[ (){}:,\t\n\v\f\r]+")
_DEF_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_KIND_NAME = re.compile(r"^[A-Z][A-Za-z0-9]*$")
_NUMERIC_TYPES = {"double", "int"}
_LIST_TYPES = {
    "double_list", "string_list", "double_array", "enum_list", "int_list",
    "int_array", "marker_values",
}


class PredicateError(ValueError):
    """The predicate file is malformed. ``errors`` lists every problem."""

    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        head = f"{len(self.errors)} error(s) in predicate data"
        super().__init__(head + ":\n  " + "\n  ".join(self.errors))


class _Unknown:
    """A value that is set but cannot be read (for example, it fails to tokenize)."""

    _inst = None

    def __new__(cls):
        if cls._inst is None:
            cls._inst = super().__new__(cls)
        return cls._inst

    def __repr__(self) -> str:
        return "UNKNOWN"


#: Lookups may return this for a set key whose value cannot be decoded.
UNKNOWN = _Unknown()

# --------------------------------------------------------------------- lookup
def _normalize(value: Any) -> Any:
    """A set value as ``str`` (one token) or ``list[str]``."""
    if value is None or value is UNKNOWN:
        return value
    if isinstance(value, bool):
        return "YES" if value else "NO"
    if isinstance(value, (int, float)):
        return _fmt_number(value)
    if isinstance(value, str):
        toks = [t for t in _DELIMS.split(value.strip()) if t]
        if not toks:
            return UNKNOWN
        return toks[0] if len(toks) == 1 else toks
    if isinstance(value, (list, tuple)):
        toks = [str(_normalize(v)) if not isinstance(v, str) else v.strip() for v in value]
        toks = [t for t in toks if t and t not in ("(", ")", ",")]
        if not toks:
            return UNKNOWN
        return toks[0] if len(toks) == 1 else toks
    return UNKNOWN


def _fmt_number(x: float | int) -> str:
    if isinstance(x, bool):
        return "YES" if x else "NO"
    if isinstance(x, int):
        return str(x)
    return repr(float(x))


def _default_value(spec) -> Any:
    """SU2's literal default as a lookup value, or None when there is none."""
    d = spec.default
    if d is None:
        return None
    if spec.value_type == "bool" or isinstance(d, bool):
        return "YES" if d else "NO"
    if isinstance(d, (int, float)):
        return _fmt_number(d)
    if isinstance(d, str):
        return d if d != "" else None
    if isinstance(d, tuple):
        if not d:
            return None
        out = [_fmt_number(v) if isinstance(v, (int, float)) else str(v) for v in d]
        return out[0] if len(out) == 1 else out
    return None


class Lookup:
    """Effective values of one scope.

    Order: a value set in this scope, then a value set in the parent scope
    (a zone falls back to the master, plan §11.0; SU2 does not pass
    :data:`NO_INHERITANCE` keys down), then SU2's literal default
    from the option table (when ``defaults`` is true). Keys are
    case-insensitive. Calling the lookup returns ``str``, ``list[str]``,
    ``None`` (unset, no default) or :data:`UNKNOWN`.
    """

    def __init__(self, values: Mapping[str, Any] | None = None, *, table=None,
                 parent: "Lookup | None" = None, defaults: bool = True):
        self._values: dict[str, Any] = {}
        for k, v in (values or {}).items():
            nv = _normalize(v)
            if nv is not None:
                self._values[k.strip().upper()] = nv
        self.parent = parent
        if table is None and defaults:
            from .options import load_options
            table = load_options()
        self.table = table
        self.defaults = defaults

    def explicit_value(self, key: str) -> Any:
        """The value set in this scope or a parent scope (no defaults)."""
        name = key.strip().upper()
        if name in self._values:
            return self._values[name]
        if self.parent is not None and name not in NO_INHERITANCE:
            return self.parent.explicit_value(name)
        return None

    def __call__(self, key: str) -> Any:
        v = self.explicit_value(key)
        if v is not None:
            return v
        if self.defaults and self.table is not None and self.table.has(key):
            return _default_value(self.table.get(key))
        return None

    get = __call__

    def is_set(self, key: str) -> bool:
        return self.explicit_value(key) is not None

    def set_keys(self) -> list[str]:
        """Keys set in this scope (not the parent), upper case."""
        return list(self._values)


def make_lookup(values: Mapping[str, Any] | None = None, *, table=None,
                parent: Lookup | None = None, defaults: bool = True) -> Lookup:
    """Build a :class:`Lookup` from a mapping of set values."""
    return Lookup(values, table=table, parent=parent, defaults=defaults)


def lookup_from_document(doc, *, table=None, parent: Lookup | None = None,
                         defaults: bool = True) -> Lookup:
    """A :class:`Lookup` over the keys set in a ``CfgDocument``.

    Uses the first occurrence of each key (as SU2 reports duplicates as an
    error anyway). A value that does not tokenize becomes :data:`UNKNOWN`.
    """
    values: dict[str, Any] = {}
    for key in doc.keys():
        try:
            toks = [t for t in doc.get_tokens(key) if t not in ("(", ")", ",")]
        except Exception:  # tokenizer error: set, but unreadable
            values[key] = UNKNOWN
            continue
        values[key] = toks if toks else UNKNOWN
    lk = Lookup(None, table=table, parent=parent, defaults=defaults)
    lk._values = {k.strip().upper(): (v if v is UNKNOWN else _normalize(v)) for k, v in values.items()}
    return lk


# ------------------------------------------------------------------ validate
class _Validator:
    def __init__(self, table, definitions: Mapping[str, Any]):
        self.table = table
        self.definitions = definitions
        self.errors: list[str] = []
        self.refs: set[str] = set()

    def err(self, where: str, msg: str) -> None:
        self.errors.append(f"{where}: {msg}")

    def key(self, where: str, key: Any):
        if not isinstance(key, str):
            self.err(where, f"key must be a string, got {type(key).__name__}")
            return None
        if key != key.strip().upper():
            self.err(where, f"key {key!r} must be written in upper case")
            return None
        if not self.table.has(key):
            self.err(where, f"{key} is not an SU2 {self.table.su2_version} option")
            return None
        return self.table.get(key)

    def value(self, where: str, spec, v: Any) -> None:
        if not isinstance(v, str):
            self.err(where, f"value for {spec.name} must be a string, got {json.dumps(v)}")
            return
        if spec.enum_values is not None:
            if v not in spec.enum_values:
                self.err(where, f"{v!r} is not a value of {spec.name} "
                                f"({', '.join(spec.enum_values)})")
            return
        if spec.value_type == "bool":
            if v not in ("YES", "NO"):
                self.err(where, f"{spec.name} is a bool option: value must be YES or NO, got {v!r}")
            return
        if spec.value_type in _NUMERIC_TYPES or spec.value_type in ("double_list", "double_array",
                                                                    "int_list", "int_array"):
            try:
                x = float(v)
            except ValueError:
                self.err(where, f"{spec.name} is numeric: value {v!r} is not a number")
                return
            if math.isnan(x):
                self.err(where, f"{spec.name}: NaN is not a comparable value")

    def pred(self, where: str, p: Any) -> None:
        if not isinstance(p, dict):
            self.err(where, f"predicate must be an object, got {json.dumps(p)[:60]}")
            return
        if len(p) != 1:
            self.err(where, f"predicate must have exactly one operator, got {sorted(p)}")
            return
        (op, arg), = p.items()
        w = f"{where}.{op}"
        if op not in OPERATORS:
            self.err(where, f"unknown operator {op!r}")
            return
        if op in ("true", "false"):
            if arg != []:
                self.err(w, "takes no operands: write []")
        elif op in ("all", "any"):
            if not isinstance(arg, list) or not arg:
                self.err(w, "needs a non-empty list of predicates")
                return
            for i, sub in enumerate(arg):
                self.pred(f"{w}[{i}]", sub)
        elif op == "not":
            self.pred(w, arg)
        elif op in ("eq", "ne", "contains"):
            if not isinstance(arg, list) or len(arg) != 2:
                self.err(w, "needs [KEY, value]")
                return
            spec = self.key(w, arg[0])
            if spec is None:
                return
            if op == "contains" and spec.value_type not in _LIST_TYPES:
                self.err(w, f"{spec.name} is not list-valued ({spec.value_type}); use eq")
                return
            self.value(w, spec, arg[1])
        elif op == "in":
            if not isinstance(arg, list) or len(arg) != 2:
                self.err(w, "needs [KEY, [values]]")
                return
            spec = self.key(w, arg[0])
            if not isinstance(arg[1], list) or not arg[1]:
                self.err(w, "needs a non-empty list of values")
                return
            if spec is not None:
                for v in arg[1]:
                    self.value(w, spec, v)
        elif op == "is_set":
            self.key(w, arg)
        elif op == "ref":
            if not isinstance(arg, str):
                self.err(w, "needs a definition name (string)")
            elif arg not in self.definitions:
                self.err(w, f"unknown definition {arg!r}")
            else:
                self.refs.add(arg)
        elif op == "object_exists":
            if not isinstance(arg, dict) or len(arg) != 1:
                self.err(w, "needs {Kind: {field: value}} with exactly one kind")
                return
            (kind, fields), = arg.items()
            if not isinstance(kind, str) or not _KIND_NAME.match(kind):
                self.err(w, f"object kind {kind!r} must be CamelCase")
            if not isinstance(fields, dict):
                self.err(w, "fields must be an object")
                return
            for f, v in fields.items():
                if not isinstance(f, str) or not f:
                    self.err(w, f"field name {f!r} must be a non-empty string")
                if not isinstance(v, (str, int, float, bool)) or v is None:
                    self.err(w, f"field {f!r}: value must be a string, number or bool")


def _refs_of(p: Any, out: set[str]) -> set[str]:
    if isinstance(p, dict):
        for op, arg in p.items():
            if op == "ref" and isinstance(arg, str):
                out.add(arg)
            elif op in ("all", "any") and isinstance(arg, list):
                for sub in arg:
                    _refs_of(sub, out)
            elif op == "not":
                _refs_of(arg, out)
    return out


def _find_cycles(definitions: Mapping[str, Any]) -> list[list[str]]:
    graph = {name: sorted(_refs_of(p, set()) & set(definitions)) for name, p in definitions.items()}
    WHITE, GREY, BLACK = 0, 1, 2
    color = {n: WHITE for n in graph}
    cycles: list[list[str]] = []
    stack: list[str] = []

    def visit(n: str) -> None:
        color[n] = GREY
        stack.append(n)
        for m in graph[n]:
            if color[m] == GREY:
                cycles.append(stack[stack.index(m):] + [m])
            elif color[m] == WHITE:
                visit(m)
        stack.pop()
        color[n] = BLACK

    for n in sorted(graph):
        if color[n] == WHITE:
            visit(n)
    return cycles


@dataclass(frozen=True)
class _Entry:
    key: str
    axis: str
    group: str
    applies_when: Any
    explicit_when: Any
    note: str


def _is_comment(name: Any) -> bool:
    return isinstance(name, str) and name.startswith("_")


def _parse(data: Any, table) -> tuple[dict[str, Any], dict[str, _Entry], list[str]]:
    """(definitions, entries, errors)."""
    errors: list[str] = []
    definitions: dict[str, Any] = {}
    entries: dict[str, _Entry] = {}
    if not isinstance(data, dict):
        return definitions, entries, ["top level must be a JSON object"]
    allowed = {"format", "su2_version", "definitions", "groups"}
    for k in data:
        if not _is_comment(k) and k not in allowed:
            errors.append(f"top level: unknown member {k!r}")
    if data.get("format") != FORMAT:
        errors.append(f"format must be {FORMAT!r}, got {data.get('format')!r}")
    if data.get("su2_version") != table.su2_version:
        errors.append(f"su2_version {data.get('su2_version')!r} does not match the option "
                      f"table ({table.su2_version})")
    defs = data.get("definitions", {})
    if not isinstance(defs, dict):
        errors.append("definitions must be an object")
        defs = {}
    definitions = {k: v for k, v in defs.items() if not _is_comment(k)}
    v = _Validator(table, definitions)
    for name, p in definitions.items():
        if not _DEF_NAME.match(name):
            v.err(f"definitions.{name}", "name must be lower_snake_case")
        v.pred(f"definitions.{name}", p)
    for cyc in _find_cycles(definitions):
        v.err("definitions", "ref cycle: " + " -> ".join(cyc))

    groups = data.get("groups")
    if not isinstance(groups, list) or not groups:
        v.err("groups", "must be a non-empty list")
        groups = []
    for gi, g in enumerate(groups):
        gw = f"groups[{gi}]"
        if not isinstance(g, dict):
            v.err(gw, "must be an object")
            continue
        for k in g:
            if not _is_comment(k) and k not in ("axis", "title", "applies_when", "keys"):
                v.err(gw, f"unknown member {k!r}")
        axis = g.get("axis")
        if axis not in AXES:
            v.err(gw, f"axis {axis!r} is not one of {', '.join(AXES)}")
        title = g.get("title")
        if not isinstance(title, str) or not title:
            v.err(gw, "needs a title")
            title = gw
        gw = f"groups[{gi}] ({title})"
        gdefault = g.get("applies_when")
        if gdefault is not None:
            v.pred(f"{gw}.applies_when", gdefault)
        keys = g.get("keys")
        if not isinstance(keys, dict) or not keys:
            v.err(gw, "keys must be a non-empty object")
            continue
        for key, e in keys.items():
            if _is_comment(key):
                continue
            kw = f"{gw}.{key}"
            if v.key(kw, key) is None:
                continue
            if key in entries:
                v.err(kw, f"listed twice (also in group {entries[key].group!r})")
                continue
            if not isinstance(e, dict):
                v.err(kw, "entry must be an object")
                continue
            for k in e:
                if not _is_comment(k) and k not in ("applies_when", "explicit_when", "note"):
                    v.err(kw, f"unknown member {k!r}")
            aw = e.get("applies_when", gdefault)
            if aw is None:
                v.err(kw, "tier-1 key has no applies_when (own or group default)")
                continue
            if "applies_when" in e:
                v.pred(f"{kw}.applies_when", aw)
            ew = e.get("explicit_when")
            if ew is not None:
                v.pred(f"{kw}.explicit_when", ew)
            note = e.get("note", "")
            if not isinstance(note, str):
                v.err(kw, "note must be a string")
                note = ""
            entries[key] = _Entry(key, str(axis), title, aw, ew, note)
    errors.extend(v.errors)
    return definitions, entries, errors


def validate_predicate_data(data: Any, table=None) -> list[str]:
    """Every load error of a parsed predicate document (empty when valid)."""
    if table is None:
        from .options import load_options
        table = load_options()
    return _parse(data, table)[2]


# ------------------------------------------------------------------ evaluate
def _kleene_all(results: Iterable[bool | None]) -> bool | None:
    unknown = False
    for r in results:
        if r is False:
            return False
        if r is None:
            unknown = True
    return None if unknown else True


def _kleene_any(results: Iterable[bool | None]) -> bool | None:
    unknown = False
    for r in results:
        if r is True:
            return True
        if r is None:
            unknown = True
    return None if unknown else False


def _kleene_not(r: bool | None) -> bool | None:
    return None if r is None else (not r)


_NUMBER = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def _same(a: str, b: str) -> bool:
    """Exact text match, or equal numbers when both are plain numerals."""
    if a == b:
        return True
    if _NUMBER.match(a) and _NUMBER.match(b):
        return float(a) == float(b)
    return False


def _eq(val: Any, want: str) -> bool | None:
    if val is UNKNOWN:
        return None
    if val is None:
        return False
    if isinstance(val, list):
        return len(val) == 1 and _same(val[0], want)
    return _same(str(val), want)


def _call_lookup(lookup: Any, key: str) -> Any:
    try:
        return lookup(key)
    except KeyError:
        return None


def _is_set(lookup: Any, key: str) -> bool | None:
    fn = getattr(lookup, "is_set", None)
    if callable(fn):
        return bool(fn(key))
    v = _call_lookup(lookup, key)
    return v is not None


def _object_exists(objects: Any, kind: str, fields: Mapping[str, Any]) -> bool | None:
    if objects is None:
        return None
    fn = getattr(objects, "exists", None)
    fn = fn if callable(fn) else objects
    if not callable(fn):
        return None
    r = fn(kind, dict(fields))
    return None if r is None else bool(r)


def evaluate(predicate: Any, lookup: Callable[[str], Any], objects: Any = None,
             definitions: Mapping[str, Any] | None = None) -> bool | None:
    """Evaluate a (validated) predicate. ``True``, ``False`` or ``None`` (unknown)."""
    defs = definitions or {}

    def ev(p: Any, depth: int) -> bool | None:
        if depth > 200:
            raise RecursionError("predicate nesting too deep (ref cycle?)")
        (op, arg), = p.items()
        if op == "true":
            return True
        if op == "false":
            return False
        if op == "all":
            return _kleene_all(ev(s, depth + 1) for s in arg)
        if op == "any":
            return _kleene_any(ev(s, depth + 1) for s in arg)
        if op == "not":
            return _kleene_not(ev(arg, depth + 1))
        if op == "eq":
            return _eq(_call_lookup(lookup, arg[0]), arg[1])
        if op == "ne":
            return _kleene_not(_eq(_call_lookup(lookup, arg[0]), arg[1]))
        if op == "in":
            val = _call_lookup(lookup, arg[0])
            return _kleene_any(_eq(val, w) for w in arg[1])
        if op == "contains":
            val = _call_lookup(lookup, arg[0])
            if val is UNKNOWN:
                return None
            if val is None:
                return False
            items = val if isinstance(val, list) else [val]
            return any(_same(str(x), arg[1]) for x in items)
        if op == "is_set":
            return _is_set(lookup, arg)
        if op == "ref":
            return ev(defs[arg], depth + 1)
        if op == "object_exists":
            (kind, fields), = arg.items()
            return _object_exists(objects, kind, fields)
        raise ValueError(f"unknown operator {op!r}")  # unreachable after validation

    return ev(predicate, 0)


def describe(predicate: Any) -> str:
    """A short human-readable rendering of a predicate (for messages)."""
    (op, arg), = predicate.items()
    if op in ("true", "false"):
        return op
    if op in ("all", "any"):
        joiner = " and " if op == "all" else " or "
        parts = [describe(s) for s in arg]
        return parts[0] if len(parts) == 1 else "(" + joiner.join(parts) + ")"
    if op == "not":
        return "not " + describe(arg)
    if op == "eq":
        return f"{arg[0]}= {arg[1]}"
    if op == "ne":
        return f"{arg[0]} != {arg[1]}"
    if op == "in":
        return f"{arg[0]} in ({', '.join(arg[1])})"
    if op == "contains":
        return f"{arg[0]} contains {arg[1]}"
    if op == "is_set":
        return f"{arg} is set"
    if op == "ref":
        return arg
    if op == "object_exists":
        (kind, fields), = arg.items()
        f = ", ".join(f"{k}={v}" for k, v in fields.items())
        return f"a {kind}({f}) exists"
    return op


# ----------------------------------------------------------------- the set
class PredicateSet:
    """Tier-1 predicates of SU2 v8.6 options. Immutable after load."""

    def __init__(self, definitions: dict[str, Any], entries: dict[str, _Entry], table,
                 source: str = ""):
        self.definitions: dict[str, Any] = definitions
        self._entries = entries
        self.table = table
        self.source = source

    # -- introspection ----------------------------------------------------
    def keys(self) -> list[str]:
        """Tier-1 keys in file order."""
        return list(self._entries)

    def has_predicate(self, key: str) -> bool:
        return key.strip().upper() in self._entries

    def _entry(self, key: str) -> _Entry | None:
        return self._entries.get(key.strip().upper())

    def tier(self, key: str) -> int:
        return 1 if self.has_predicate(key) else 2

    def axis(self, key: str) -> str | None:
        e = self._entry(key)
        return e.axis if e else None

    def note(self, key: str) -> str:
        e = self._entry(key)
        return e.note if e else ""

    def applies_when(self, key: str) -> Any:
        e = self._entry(key)
        return e.applies_when if e else None

    def explicit_when(self, key: str) -> Any:
        e = self._entry(key)
        return e.explicit_when if e else None

    def explicit_keys(self) -> list[str]:
        return [k for k, e in self._entries.items() if e.explicit_when is not None]

    describe = staticmethod(describe)

    # -- evaluation -------------------------------------------------------
    def evaluate(self, predicate: Any, lookup, objects: Any = None) -> bool | None:
        return evaluate(predicate, lookup, objects, self.definitions)

    def applies(self, key: str, lookup, objects: Any = None) -> bool | None:
        e = self._entry(key)
        if e is None:
            return None
        return self.evaluate(e.applies_when, lookup, objects)

    def explicit(self, key: str, lookup, objects: Any = None) -> bool | None:
        e = self._entry(key)
        if e is None or e.explicit_when is None:
            return False
        return self.evaluate(e.explicit_when, lookup, objects)

    def applicable_keys(self, lookup, objects: Any = None) -> list[str]:
        return [k for k, e in self._entries.items()
                if self.evaluate(e.applies_when, lookup, objects) is not False]

    def missing_explicit(self, lookup, objects: Any = None) -> list[str]:
        out = []
        for k, e in self._entries.items():
            if e.explicit_when is None:
                continue
            if self.evaluate(e.explicit_when, lookup, objects) is True and not _is_set(lookup, k):
                out.append(k)
        return out

    def check(self, values_or_lookup, set_keys: Iterable[str] | None = None,
              scope: str | None = None, *, objects: Any = None,
              lines: Mapping[str, int] | None = None) -> list[Diagnostic]:
        """Warnings for set keys that do not apply here (plan §5.2: advisory).

        ``values_or_lookup`` is a :class:`Lookup`, any ``get(key)`` callable,
        or a mapping of set values (SU2 defaults are added). ``set_keys``
        defaults to the keys set in the lookup's own scope.
        """
        if isinstance(values_or_lookup, Mapping):
            lookup = Lookup(values_or_lookup, table=self.table)
        else:
            lookup = values_or_lookup
        if set_keys is None:
            fn = getattr(lookup, "set_keys", None)
            set_keys = fn() if callable(fn) else []
        diags: list[Diagnostic] = []
        for key in set_keys:
            name = key.strip().upper()
            e = self._entries.get(name)
            if e is None:
                continue
            if self.evaluate(e.applies_when, lookup, objects) is False:
                diags.append(Diagnostic(
                    "warning", "key_inapplicable",
                    f"SU2 ignores this key here; it applies when {describe(e.applies_when)}",
                    key=name, line=(lines or {}).get(name), scope=scope))
        return diags


def _load(path: Path, table) -> PredicateSet:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        raise PredicateError([f"{path}: not valid JSON: {exc}"]) from None
    definitions, entries, errors = _parse(data, table)
    if errors:
        raise PredicateError(errors)
    return PredicateSet(definitions, entries, table, str(path))


@lru_cache(maxsize=1)
def _load_default() -> PredicateSet:
    from .options import load_options
    return _load(DATA_FILE, load_options())


def load_predicates(path: str | Path | None = None, table=None) -> PredicateSet:
    """Load and validate a predicate file (the v8.6 one by default, cached)."""
    if path is None and table is None:
        return _load_default()
    if table is None:
        from .options import load_options
        table = load_options()
    return _load(Path(path) if path is not None else DATA_FILE, table)


def load_predicates_from_data(data: Any, table=None) -> PredicateSet:
    """Validate and build a :class:`PredicateSet` from parsed JSON (for tests and tools)."""
    if table is None:
        from .options import load_options
        table = load_options()
    definitions, entries, errors = _parse(data, table)
    if errors:
        raise PredicateError(errors)
    return PredicateSet(definitions, entries, table, "<data>")


__all__ = [
    "AXES", "OPERATORS", "DATA_FILE", "FORMAT", "UNKNOWN", "NO_INHERITANCE",
    "PredicateError", "PredicateSet", "Lookup",
    "make_lookup", "lookup_from_document", "evaluate", "describe",
    "load_predicates", "load_predicates_from_data", "validate_predicate_data",
]
