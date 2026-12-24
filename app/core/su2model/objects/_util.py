"""Private helpers shared by the P5a object types (boundary, output, material).

* reading a key of one scope as a typed value (own file only, or effective);
* committing several key changes at once: every new value is encoded and
  checked by its codec **before** the first key is written, so a refused
  change leaves the case untouched;
* labels that depend on other values (``label_when`` rules, plan §7),
  evaluated with the feature model's predicate interpreter (no ``eval``).

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from ..diagnostics import errors
from .base import ObjectError

#: solvers that read INC_INLET_TYPE / INC_OUTLET_TYPE (direct and adjoint)
INC_SOLVERS = ("INC_EULER", "INC_NAVIER_STOKES", "INC_RANS",
               "DISC_ADJ_INC_EULER", "DISC_ADJ_INC_NAVIER_STOKES", "DISC_ADJ_INC_RANS")


def own_value(case: Any, scope: str, key: str) -> tuple[bool, Any]:
    """``(is_set_here, typed_value)`` for a key of this scope's own file.
    ``typed_value`` is ``None`` when the key is set but does not decode."""
    if not case.document(scope).has(key):
        return False, None
    return True, case.get(key, scope).value


def effective_value(case: Any, scope: str, key: str) -> Any:
    """The typed value SU2 uses in this scope (own, inherited, or default)."""
    try:
        return case.get(key, scope).value
    except Exception:  # noqa: BLE001 - unknown key in an old table
        return None


def solver(case: Any, scope: str) -> str:
    v = effective_value(case, scope, "SOLVER")
    return v if isinstance(v, str) else "NONE"


def is_incompressible(case: Any, scope: str) -> bool:
    return solver(case, scope) in INC_SOLVERS


def commit(case: Any, scope: str, changes: Mapping[str, Any]) -> None:
    """Apply ``{key: typed value | None}`` (``None`` unsets the key).

    All values are encoded and checked first; nothing is written when one
    of them is refused (``ObjectError`` ``invalid_value``). Keys are then
    written in the order given."""
    from ..codecs import CodecError, codec_for
    for key, value in changes.items():
        if value is None:
            continue
        spec = case.table.get(key)
        codec = codec_for(spec)
        if codec is None:
            raise ObjectError("read_only", f"{key} has no codec yet", key=key)
        try:
            codec.encode(value, spec)
            bad = errors(codec.check(value, spec))
        except CodecError as exc:
            raise ObjectError("invalid_value", f"{key}: {exc.message}", key=key) from None
        if bad:
            raise ObjectError("invalid_value", f"{key}: {bad[0].message}", key=key)
    for key, value in changes.items():
        if value is None:
            case.unset(key, scope)
        else:
            case.set(key, value, scope)


def changes_needed(case: Any, scope: str, wanted: Mapping[str, Any], *,
                   explicit: bool = False) -> dict[str, Any]:
    """``wanted`` minus the no-op entries, for single-key fields:

    * a key set here whose typed value already equals the new one keeps
      its line byte for byte;
    * a key not set here whose effective value (inherited or SU2 default)
      already equals the new one is not written (setting a field to the value
      it shows is a no-op), unless the feature model wants it written
      explicitly or ``explicit`` is true (values given to ``add``: the user
      chose them);
    * unsetting a key that is not set here is nothing to do."""
    doc = case.document(scope)
    out: dict[str, Any] = {}
    for key, value in wanted.items():
        if value is None:
            if doc.has(key):
                out[key] = None
            continue
        cur = case.get(key, scope)
        if cur.value == value and (doc.has(key) or (not explicit
                                                    and cur.source != "explicit_when")):
            continue
        out[key] = value
    return out


# ------------------------------------------------------------------ labels
def _lookup(case: Any, scope: str):
    """The feature model's value lookup of a scope (own file, then the
    master's for a zone, then SU2's defaults), or None."""
    try:
        from .. import predicates
    except Exception:  # noqa: BLE001
        return None, None
    parent = None
    if scope != "master":
        parent = predicates.lookup_from_document(case.document("master"), table=case.table)
    return predicates, predicates.lookup_from_document(case.document(scope), table=case.table,
                                                      parent=parent)


def resolve_label(case: Any, scope: str, field: Mapping[str, Any],
                  values: Mapping[str, Any] | None = None,
                  aligned: Mapping[str, Any] | None = None) -> str:
    """The label of one field spec (``label`` plus ``label_when`` rules).

    A rule is ``{"when": <predicate>?, "key": KEY | "field": NAME,
    "labels": {VALUE: label}}``; the first rule whose ``when`` is true (or
    absent) and whose value has a label wins. ``field`` rules look at a
    sibling field of the same object (``values``); a ``key`` rule looks at
    ``aligned[KEY]`` when the key is an aligned companion of the object,
    else at the key's effective value."""
    rules = field.get("label_when") or ()
    if not rules:
        return field.get("label") or field["name"]
    mod, look = _lookup(case, scope)
    defs = None
    if mod is not None:
        try:
            defs = mod.load_predicates().definitions
        except Exception:  # noqa: BLE001
            defs = None
    for rule in rules:
        when = rule.get("when")
        if when is not None:
            if mod is None or look is None:
                continue
            try:
                if mod.evaluate(when, look, None, defs) is not True:
                    continue
            except Exception:  # noqa: BLE001
                continue
        if "field" in rule:
            v = (values or {}).get(rule["field"])
        elif aligned is not None and rule["key"] in aligned:
            v = aligned[rule["key"]]
        else:
            v = effective_value(case, scope, rule["key"])
        if isinstance(v, str) and v in rule["labels"]:
            return rule["labels"][v]
    return field.get("label") or field["name"]


def as_tuple(value: Any, what: str, code: str = "wrong_type") -> tuple:
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise ObjectError(code, f"expected {what}, got {type(value).__name__}")
    return tuple(value)


__all__ = ["INC_SOLVERS", "own_value", "effective_value", "solver", "is_incompressible",
           "commit", "changes_needed", "resolve_label", "as_tuple"]
