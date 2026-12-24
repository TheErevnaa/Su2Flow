"""Object contract (plan §2, layer L3; plan §6 and §7).

An L3 object is a **live view** over the keys of one scope of a
:class:`~core.su2model.case.Case`. It holds no values of its own: every
read decodes the keys through their codecs, and every change is written
back with ``case.set`` / ``case.unset`` (so value sources, change events,
strict write and byte fidelity of untouched keys stay the business of L2).

One *object type* (``Boundary``, ``Output``, ``Material``, ``FFDBox``,
``DesignVariable``, ``Objective``, ``Constraint``) is described by one
:class:`ObjectType` instance. A type module ``objects/<module>.py``
exposes ``TYPES: dict[str, ObjectType]``; ``objects/__init__.py`` maps
type names to modules.

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any, Mapping

from ..diagnostics import Diagnostic


class ObjectError(ValueError):
    """An object operation that cannot be done (unknown field, a marker
    that already has a kind, a value SU2 would reject, ...).

    ``code`` is a stable snake_case identifier, as in ``Diagnostic.code``.
    """

    def __init__(self, code: str, message: str, key: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.key = key

    def to_diagnostic(self, *, scope: str | None = None) -> Diagnostic:
        return Diagnostic("error", self.code, self.message, key=self.key, scope=scope)


class UnknownObjectTypeError(ObjectError, KeyError):
    def __str__(self) -> str:  # KeyError would repr() the message
        return self.message


class ObjectView:
    """One object. Subclasses implement :meth:`fields`, :meth:`set` and
    :meth:`keys`.

    ``type``   the object type name (``"Boundary"``, ...).
    ``case``   the case it is a view of.
    ``scope``  the scope id (``"master"`` or ``"zone:<i>"``).
    ``id``     identity within (type, scope) that survives edits of other
               objects: the marker name of a boundary, the tag of an FFD
               box, the index of a design variable.

    A view is cheap and short-lived: ask ``case.objects(type)`` again
    after a change instead of keeping one. A view whose object is gone
    raises ``ObjectError("object_gone", ...)`` on use.
    """

    type: str = ""

    def __init__(self, case: Any, scope: str, id: Any):  # noqa: A002
        self.case = case
        self.scope = scope
        self.id = id

    def fields(self) -> dict[str, Any]:
        """Field name -> current typed value (codec typed values)."""
        raise NotImplementedError

    def get(self, field: str) -> Any:
        try:
            return self.fields()[field]
        except KeyError:
            raise ObjectError("unknown_field", f"{self.type} has no field {field!r}") from None

    def set(self, field: str, value: Any) -> None:
        """Change one field and write the owning key(s) back to the case."""
        raise NotImplementedError

    def keys(self) -> tuple[str, ...]:
        """The config keys this object currently lives in."""
        raise NotImplementedError

    def matches(self, fields: Mapping[str, Any]) -> bool:
        """True when every given field has the given value (used by the
        feature model's ``object_exists``)."""
        mine = self.fields()
        return all(k in mine and mine[k] == v for k, v in fields.items())

    def __repr__(self) -> str:
        return f"<{self.type} {self.id!r} in {self.scope}>"


class ObjectType:
    """All objects of one type. Stateless: every method takes the case."""

    name: str = ""
    #: every config key this type reads or writes (object ownership in schema v1)
    keys: tuple[str, ...] = ()

    def list(self, case: Any, scope: str) -> list[ObjectView]:
        """The objects found in the scope's own keys (lenient: a key that
        does not decode gives no objects; ``validate`` reports it)."""
        raise NotImplementedError

    def add(self, case: Any, scope: str, **fields: Any) -> ObjectView:
        """Create an object and write its key(s). Raises ``ObjectError``."""
        raise NotImplementedError

    def remove(self, case: Any, obj: ObjectView) -> None:
        """Remove the object from its key(s). A key left empty is unset,
        never written as an empty list."""
        raise NotImplementedError

    def validate(self, case: Any, scope: str) -> list[Diagnostic]:
        """Object-level problems that the codecs and ``codecs.rules`` do
        not already report (a marker with two kinds, a companion list of
        the wrong length, ...). Default: none."""
        return []

    def exists(self, case: Any, scope: str, fields: Mapping[str, Any]) -> bool:
        return any(o.matches(fields) for o in self.list(case, scope))
