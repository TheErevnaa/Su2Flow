"""Widget schema (plan §7): what a GUI needs to build an entry for each key.

Toolkit-agnostic and Qt-free. The schema is data in
``data/schema_v0.json``, generated from the SU2 v8.6 option table by
``tools/build_schema.py`` (do not edit the JSON by hand). Descriptive text
(labels, UI hints, display units) comes from the old registry for keys that
exist in SU2 8.6; types, enum lists and defaults come from the option table
only.

Schema v0 per key: ``key``, ``type``, ``codec``, ``allowed_values``,
``su2_default`` (never written to a file), ``su2_default_text``,
``su2_default_kind`` and ``su2_default_note`` (what SU2 does when the key
is absent: value / empty / computed / required / none), ``group``,
``description``, ``template_example`` (placeholder hint only), ``consumer``
(``cpp`` / ``python`` / ``both``), ``stride``, ``arity``, ``label``,
``label_source``, ``unit`` (display only; ``si`` or ``us`` per the
case's ``SYSTEM_MEASUREMENTS``; set only for double-valued keys whose name
implies that dimension, see ``UNIT_RULES`` and ``UNIT_FROM_DESCRIPTION`` in
the generator). The file's ``field_notes`` explain each field. Where the
tree goes is decided by the navigation tree (``data/navigation``), not by
the schema.

``read_only`` is ``null`` in the file: it is a run-time fact (the interim
rule of plan row P1: a key whose codec family has no module yet is
read-only). :attr:`SchemaKey.read_only` computes it.

Schema v1 (``data/schema_v1.json``, P5a; :func:`load_schema` returns it)
adds per key ``applies_when`` and ``explicit_when`` (feature-model
predicates, data only; the top-level ``definitions`` resolve their
``ref`` names), ``owner`` (the L3 object type that edits the key) and
``fields`` (the named fields of one record of a structured key, with
``label_when`` rules), ``values_when`` (per enum value, a predicate of
the same grammar: the GUI offers the value when it is not false; a value
with no entry is always offered) and ``values_hidden`` (values SU2 accepts
that the GUI does not offer, each ``{value, reason}``; they stay in
``allowed_values``, so a file with one still opens and is written back).
They are checked when the file loads (:func:`validate_v1`); nothing is
evaluated with ``eval``. Schema v0 stays
loadable (:func:`load_schema_v0`). Unknown per-key fields are kept in
:attr:`SchemaKey.extra`.

Standard library only; no Qt.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from .tokenizer import ascii_upper

DATA_FILE = Path(__file__).resolve().parent / "data" / "schema_v0.json"
DATA_FILE_V0 = DATA_FILE
DATA_FILE_V1 = Path(__file__).resolve().parent / "data" / "schema_v1.json"
FORMATS = ("su2gui-schema/0", "su2gui-schema/1")
FORMAT_V1 = "su2gui-schema/1"

_KNOWN = ("key", "type", "codec", "allowed_values", "su2_default", "su2_default_text",
          "su2_default_kind", "su2_default_note",
          "group", "description", "template_example", "consumer", "stride", "arity",
          "read_only", "label", "label_source", "unit")
#: schema v1 per-key fields (kept as JSON data, not frozen)
_V1 = ("applies_when", "explicit_when", "owner", "fields", "values_when", "values_hidden",
       "value_range")


def _freeze(value: Any) -> Any:
    if isinstance(value, list):
        return tuple(_freeze(v) for v in value)
    return value


@dataclass(frozen=True)
class SchemaKey:
    key: str
    type: str
    codec: str
    allowed_values: tuple[str, ...] | None
    su2_default: Any
    su2_default_text: str | None
    group: str
    description: str
    template_example: str | None
    consumer: str
    stride: int | None
    arity: int | None
    label: str
    label_source: str
    su2_default_kind: str | None = None
    su2_default_note: str | None = None
    unit: dict | None = None
    #: fields this reader does not know
    extra: dict = field(default_factory=dict)
    #: schema v1: feature-model predicates (None: always applies / never)
    applies_when: Any = None
    explicit_when: Any = None
    #: schema v1: the L3 object that edits the key, e.g. {"object": "Boundary", ...}
    owner: dict | None = None
    #: schema v1: named fields of one record ({name, type, label, label_when?})
    fields: tuple | None = None
    #: schema v1: {VALUE: predicate}; the value is offered when its predicate is not
    #: false (evaluate like applies_when). A value with no entry is always offered.
    #: None: every value is offered.
    values_when: dict[str, Any] | None = None
    #: schema v1: [{"value", "reason"}]: accepted values the GUI does not offer.
    #: They stay in allowed_values (lenient read, unchanged write-back). None: none.
    values_hidden: list[dict] | None = None
    #: schema v1: {"min", "max", "evidence"}: the numbers the GUI offers for a
    #: number key whose accepted range is wider than its useful one (advisory,
    #: like values_hidden: a value outside is shown and written back). None: any.
    value_range: dict | None = None

    @property
    def read_only(self) -> bool:
        """True while the key's codec family has no module (interim rule)."""
        from .codecs import family_codec
        return family_codec(self.codec) is None

    @property
    def is_enum(self) -> bool:
        return self.allowed_values is not None


@dataclass(frozen=True)
class SchemaGroup:
    id: str
    title: str
    order: int
    keys: tuple[str, ...]


class SchemaError(ValueError):
    pass


class Schema:
    """A loaded widget schema. Immutable."""

    def __init__(self, data: dict):
        fmt = data.get("format")
        if fmt not in FORMATS:
            raise SchemaError(f"unknown schema format {fmt!r}")
        self.format: str = fmt
        self.version: str = data["version"]
        self.su2_version: str = data.get("su2_version", "")
        self.field_notes: dict = dict(data.get("field_notes", {}))
        self.definitions: dict = dict(data.get("definitions") or {})
        if fmt == FORMAT_V1:
            problems = validate_v1(data)
            if problems:
                raise SchemaError("schema v1: " + "; ".join(problems[:10]))
        self._keys: dict[str, SchemaKey] = {}
        for name, d in data["keys"].items():
            kw = {k: _freeze(d.get(k)) for k in _KNOWN if k != "read_only"}
            kw["extra"] = {k: v for k, v in d.items() if k not in _KNOWN}  # v1 fields too
            for k in _V1:
                kw[k] = d.get(k)
            if kw["fields"] is not None:
                kw["fields"] = tuple(kw["fields"])
            kw["description"] = kw["description"] or ""
            kw["label"] = kw["label"] or name
            kw["label_source"] = kw["label_source"] or "generated"
            if isinstance(kw.get("unit"), tuple):
                raise SchemaError(f"{name}: unit must be an object")
            self._keys[name] = SchemaKey(**kw)
        self._groups: list[SchemaGroup] = sorted(
            (SchemaGroup(g["id"], g["title"], g["order"], tuple(g["keys"]))
             for g in data["groups"]), key=lambda g: g.order)
        self._group_by_id = {g.id: g for g in self._groups}
        problems = []
        for g in self._groups:
            for k in g.keys:
                if k not in self._keys:
                    problems.append(f"group {g.id} lists unknown key {k}")
                elif self._keys[k].group != g.id:
                    problems.append(f"{k} is listed in group {g.id} but says {self._keys[k].group}")
        listed = {k for g in self._groups for k in g.keys}
        problems += [f"{k} is in no group" for k in self._keys if k not in listed]
        if problems:
            raise SchemaError("; ".join(problems[:10]))

    # -- keys -------------------------------------------------------------
    def has(self, key: str) -> bool:
        return isinstance(key, str) and ascii_upper(key) in self._keys

    __contains__ = has

    def get(self, key: str) -> SchemaKey:
        if not isinstance(key, str):
            raise KeyError(key)
        try:
            return self._keys[ascii_upper(key)]
        except KeyError:
            raise KeyError(key) from None

    def keys(self, group: str | None = None) -> list[str]:
        """Keys in navigator order (group order, then name); one group's
        keys when ``group`` (an id) is given."""
        if group is not None:
            return list(self._group_by_id[group].keys)
        return [k for g in self._groups for k in g.keys]

    def __len__(self) -> int:
        return len(self._keys)

    def __iter__(self):
        return iter(self.keys())

    # -- groups -----------------------------------------------------------
    def groups(self) -> list[SchemaGroup]:
        """Navigator groups in their stable order."""
        return list(self._groups)

    def group(self, group_id: str) -> SchemaGroup:
        return self._group_by_id[group_id]

    def group_of(self, key: str) -> SchemaGroup:
        return self._group_by_id[self.get(key).group]


def load_schema_from(path: str | Path) -> Schema:
    with open(path, encoding="utf-8") as f:
        return Schema(json.load(f))


@lru_cache(maxsize=1)
def load_schema() -> Schema:
    """The cached widget schema (v1)."""
    return load_schema_from(DATA_FILE_V1)


@lru_cache(maxsize=1)
def load_schema_v0() -> Schema:
    """The cached widget schema v0 (no predicates, owners or fields)."""
    return load_schema_from(DATA_FILE_V0)


# ------------------------------------------------------------ v1 checks
_FIELD_MEMBERS = {"name", "type", "label", "label_when", "allowed_values", "aligned_with",
                  "count", "unit", "components", "components_when", "repeat", "help"}
_UNIT_MEMBERS = {"dimension", "si", "us"}


def _unit_ok(u) -> bool:
    return u is None or (isinstance(u, dict) and set(u) == _UNIT_MEMBERS
                         and all(isinstance(u[m], str) and u[m] for m in _UNIT_MEMBERS))


def _components_ok(cs) -> bool:
    """A field's ``components``: [{name, label, unit?}] with unique names."""
    if not isinstance(cs, list) or not cs:
        return False
    names = [c.get("name") if isinstance(c, dict) else None for c in cs]
    return (len(set(names)) == len(names) and all(
        isinstance(c, dict) and set(c) <= {"name", "label", "unit"}
        and isinstance(c.get("name"), str) and isinstance(c.get("label"), str)
        and c["label"] and _unit_ok(c.get("unit")) for c in cs))
_OWNER_MEMBERS = {"object", "kind", "kinds", "role", "field", "aligned_with", "shared_with"}


def validate_v1(data: dict) -> list[str]:
    """Load-time problems of a schema v1 document (empty when valid).

    * every ``applies_when`` / ``explicit_when`` and every ``label_when``
      ``when`` is a valid predicate of the feature-model grammar (checked by
      ``predicates.validate_predicate_data`` against the option table, with
      the file's ``definitions``);
    * ``owner.object`` is a known L3 type (``objects.TYPE_MODULES``);
    * ``fields`` are well formed; a ``label_when`` rule names a schema key
      (and values of its enum) or a sibling field;
    * ``values_when`` maps values of the key's ``allowed_values`` to valid
      predicates; ``values_hidden`` lists values of ``allowed_values``, each
      with a reason, none also in ``values_when``, not all of them;
    * ``value_range`` is ``{min <= max, evidence}`` on an int or double key."""
    from . import predicates as P
    from .objects import TYPE_MODULES
    problems: list[str] = []
    keys = data.get("keys") or {}
    defs = data.get("definitions", {})
    if not isinstance(defs, dict):
        return ["definitions must be an object"]
    defs = dict(defs)
    entries: dict[str, dict] = {}
    n_when = 0
    for name, d in keys.items():
        aw, ew = d.get("applies_when"), d.get("explicit_when")
        if aw is None and ew is not None:
            problems.append(f"{name}: explicit_when without applies_when")
        if aw is not None:
            e = {"applies_when": aw}
            if ew is not None:
                e["explicit_when"] = ew
            entries[name] = e
        vw, vh = d.get("values_when"), d.get("values_hidden")
        allowed = set(d.get("allowed_values") or ())
        if vw is not None:
            if not isinstance(vw, dict) or not vw or not allowed:
                problems.append(f"{name}: values_when must be a non-empty object on an enum key")
            else:
                odd = sorted(set(vw) - allowed)
                if odd:
                    problems.append(f"{name}: values_when names values not in allowed_values {odd}")
                for v, p in vw.items():
                    n_when += 1
                    defs[f"schema_values_when_{n_when}"] = p
        if vh is not None:
            ok = isinstance(vh, list) and vh and allowed and all(
                isinstance(e, dict) and set(e) == {"value", "reason"}
                and isinstance(e["reason"], str) and e["reason"] for e in vh)
            if not ok:
                problems.append(f"{name}: values_hidden must be a non-empty list of "
                                "{value, reason} on an enum key")
            else:
                hv = [e["value"] for e in vh]
                odd = sorted(set(hv) - allowed)
                if odd:
                    problems.append(f"{name}: values_hidden names values not in allowed_values {odd}")
                if len(set(hv)) != len(hv) or set(hv) >= allowed:
                    problems.append(f"{name}: values_hidden repeats a value or hides every value")
                both = sorted(set(hv) & set(vw or {}))
                if both:
                    problems.append(f"{name}: values both hidden and in values_when {both}")
        vr = d.get("value_range")
        if vr is not None:
            nums = [vr.get(m) for m in ("min", "max")] if isinstance(vr, dict) else []
            if (not isinstance(vr, dict) or set(vr) != {"min", "max", "evidence"}
                    or d.get("type") not in ("int", "double")
                    or not all(isinstance(n, (int, float)) and not isinstance(n, bool)
                               for n in nums)
                    or nums[0] > nums[1] or not isinstance(vr["evidence"], str)
                    or not vr["evidence"]):
                problems.append(f"{name}: value_range must be {{min <= max, evidence}} on a "
                                "number key")
        owner = d.get("owner")
        if owner is not None:
            if not isinstance(owner, dict) or owner.get("object") not in TYPE_MODULES:
                problems.append(f"{name}: owner must name an object type, got {owner!r}")
            else:
                bad = set(owner) - _OWNER_MEMBERS
                if bad:
                    problems.append(f"{name}: owner has unknown member(s) {sorted(bad)}")
        fields = d.get("fields")
        if fields is None:
            continue
        if not isinstance(fields, list) or not fields:
            problems.append(f"{name}: fields must be a non-empty list")
            continue
        names = [f.get("name") for f in fields if isinstance(f, dict)]
        if len(names) != len(fields) or len(set(names)) != len(names) \
                or not all(isinstance(n, str) and n for n in names):
            problems.append(f"{name}: every field needs a unique non-empty name")
            continue
        for f in fields:
            fw = f"{name}.fields.{f['name']}"
            bad = set(f) - _FIELD_MEMBERS
            if bad:
                problems.append(f"{fw}: unknown member(s) {sorted(bad)}")
            if not isinstance(f.get("type"), str) or not isinstance(f.get("label"), str):
                problems.append(f"{fw}: needs a type and a label (strings)")
            if "unit" in f and not _unit_ok(f["unit"]):
                problems.append(f"{fw}: unit must be null or {{dimension, si, us}}")
            if "components" in f and not _components_ok(f["components"]):
                problems.append(f"{fw}: components must be a list of {{name, label, unit?}}")
            for i, cw in enumerate(f.get("components_when") or ()):
                cs = cw.get("components") if isinstance(cw, dict) else None
                if (not isinstance(cs, dict) or not cs or ("key" in cw) == ("field" in cw)
                        or set(cw) - {"key", "field", "components"}
                        or not all(c == [] or _components_ok(c) for c in cs.values())):
                    problems.append(f"{fw}.components_when[{i}]: a rule is "
                                    "{key|field, components: {VALUE: [components]}}")
            rules = f.get("label_when")
            if rules is None:
                continue
            if not isinstance(rules, list) or not rules:
                problems.append(f"{fw}: label_when must be a non-empty list of rules")
                continue
            for i, r in enumerate(rules):
                rw = f"{fw}.label_when[{i}]"
                if not isinstance(r, dict) or set(r) - {"when", "key", "field", "labels", "units"}:
                    problems.append(f"{rw}: a rule is {{when?, key|field, labels, units?}}")
                    continue
                labels = r.get("labels")
                units = r.get("units", {})
                if not isinstance(units, dict) or set(units) - set(labels or {}) \
                        or not all(_unit_ok(u) for u in units.values()):
                    problems.append(f"{rw}: units must map labelled values to null or "
                                    "{dimension, si, us}")
                if not isinstance(labels, dict) or not labels or not all(
                        isinstance(k, str) and isinstance(v, str) for k, v in labels.items()):
                    problems.append(f"{rw}: labels must map values to label strings")
                    continue
                if ("key" in r) == ("field" in r):
                    problems.append(f"{rw}: give exactly one of key or field")
                elif "key" in r:
                    target = keys.get(r["key"])
                    if target is None:
                        problems.append(f"{rw}: unknown key {r['key']!r}")
                    elif target.get("allowed_values"):
                        odd = sorted(set(labels) - set(target["allowed_values"]))
                        if odd:
                            problems.append(f"{rw}: {r['key']} has no value(s) {odd}")
                elif r["field"] not in names:
                    problems.append(f"{rw}: unknown sibling field {r['field']!r}")
                if "when" in r:
                    n_when += 1
                    defs[f"schema_label_when_{n_when}"] = r["when"]
    if entries or n_when:
        doc = {"format": P.FORMAT, "su2_version": data.get("su2_version"),
               "definitions": defs,
               "groups": [{"axis": P.AXES[-1], "title": "schema v1",
                           "keys": entries or {"SOLVER": {"applies_when": {"true": []}}}}]}
        problems += P.validate_predicate_data(doc)
    return problems


__all__ = ["DATA_FILE", "DATA_FILE_V0", "DATA_FILE_V1", "Schema", "SchemaError",
           "SchemaGroup", "SchemaKey", "load_schema", "load_schema_from", "load_schema_v0",
           "validate_v1"]
