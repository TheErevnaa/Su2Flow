"""Object registry (L3): one module per group of object types.

``TYPE_MODULES`` maps an object type name to the module
``objects/<module>.py`` that defines it. A module exposes
``TYPES: dict[str, ObjectType]``. Modules are imported on first use; a
type whose module does not exist yet is simply not available
(``object_type`` raises ``UnknownObjectTypeError``).

The case reaches objects through ``case.objects(type, scope)``,
``case.add(type, scope=..., **fields)`` and ``case.remove(obj)``.

Standard library only; no Qt.
"""
from __future__ import annotations

import importlib
from typing import Any, Mapping

from ..diagnostics import Diagnostic
from .base import ObjectError, ObjectType, ObjectView, UnknownObjectTypeError

TYPE_MODULES: dict[str, str] = {
    # P5a
    "Boundary": "boundary",
    "Output": "output",
    "Material": "material",
    # P5b
    "FFDBox": "design",
    "DesignVariable": "design",
    "Objective": "design",
    "Constraint": "design",
}

_modules: dict[str, dict[str, ObjectType] | None] = {}


def _module_types(module: str) -> dict[str, ObjectType] | None:
    if module not in _modules:
        name = f"{__name__}.{module}"
        try:
            mod = importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name != name:
                raise
            _modules[module] = None
        else:
            _modules[module] = dict(mod.TYPES)
    return _modules[module]


def object_type(name: str) -> ObjectType:
    """The ``ObjectType`` of a type name. Raises ``UnknownObjectTypeError``."""
    module = TYPE_MODULES.get(name)
    types = _module_types(module) if module is not None else None
    if not types or name not in types:
        raise UnknownObjectTypeError("unknown_object_type", f"unknown object type: {name!r}")
    return types[name]


def available_types() -> list[str]:
    """Type names whose module exists, in ``TYPE_MODULES`` order."""
    out = []
    for name, module in TYPE_MODULES.items():
        types = _module_types(module)
        if types and name in types:
            out.append(name)
    return out


def validate_all(case: Any, scope: str) -> list[Diagnostic]:
    """Object-level diagnostics of every available type for one scope."""
    out: list[Diagnostic] = []
    for name in available_types():
        out.extend(object_type(name).validate(case, scope))
    return out


class ObjectLookup:
    """The ``objects`` argument of the feature model (``predicates``):
    answers ``object_exists`` for one scope of a case. ``None`` (unknown)
    for a type that is not available."""

    def __init__(self, case: Any, scope: str):
        self.case = case
        self.scope = scope

    def exists(self, kind: str, fields: Mapping[str, Any]) -> bool | None:
        try:
            typ = object_type(kind)
        except UnknownObjectTypeError:
            return None
        return typ.exists(self.case, self.scope, fields)


__all__ = ["ObjectError", "ObjectType", "ObjectView", "UnknownObjectTypeError",
           "TYPE_MODULES", "object_type", "available_types", "validate_all", "ObjectLookup"]
