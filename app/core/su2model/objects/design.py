"""Design objects (plan §2 L3, phase P5b): FFD boxes, design variables,
objectives and constraints.

Every object is a live view over keys of one scope (see ``objects.base``).
Edits re-encode the owning keys through their codecs and write them with
``case.set``; a key whose typed value does not change is not written, so
it stays byte for byte. Removing the last object of a list unsets the
key(s); nothing is written as an empty list (no ``DEFINITION_DV= NONE``,
which SU2's own Python reader cannot read back).

Types
-----
``FFDBox``  id = box tag. One box of ``FFD_DEFINITION`` (tag + 8 corners)
    and its group of ``FFD_DEGREE``; the two keys are always written
    together and kept aligned. Fields: ``tag``, ``coords`` (24 numbers),
    ``corners`` (8 points), ``degree`` (3 integers), ``layout`` (``"2d"``
    when corners 5-8 are all zero, as SU2 writes a 2D box, else ``"3d"``).
    ``add(tag=, corners= | coords=, degree=)``: ``corners`` is 4 points
    ``(x, y)`` for a 2D box (written as SU2's 2D layout: the bottom face,
    z = 0, and 12 zeros) or 8 points ``(x, y, z)`` for a 3D box; a 2D
    ``degree`` may be given as ``(i, j)`` (written ``( i, j, 0 )``).
    Renaming a box renames the tag in ``DV_PARAM`` and ``DEFINITION_DV``.
    The global FFD settings (``FFD_CONTINUITY``, ``FFD_TOLERANCE``,
    ``FFD_ITERATIONS``, ``FFD_BLENDING``, ...) are plain keys.
``DesignVariable``  id = ``(side, index)``. SU2 keeps two lists:

    * ``side="solver"``: ``DV_KIND``, ``DV_MARKER``, ``DV_PARAM``,
      ``DV_VALUE``, read by ``SU2_DEF``/``SU2_DOT``/``SU2_CFD``.
      ``DV_MARKER`` is **one list for all variables** (the surfaces that
      deform); ``markers`` of a solver variable is that shared list, and
      ``add`` merges the given markers into it.
    * ``side="optimizer"``: ``DEFINITION_DV``, read only by SU2's Python
      scripts. Kind names are the Python names (``get_dvMap``: e.g.
      ``DV_EFIELD`` for the solver's ``ELECTRIC_FIELD``).

    How they relate (``SU2/io/config.py`` ``unpack_dvs`` and
    ``SU2/run/deform.py`` of v8.6.0): ``shape_optimization.py`` takes the
    variables from ``DEFINITION_DV`` and overwrites ``DV_KIND``,
    ``DV_PARAM`` and ``DV_VALUE`` in every design it runs; it takes
    ``DV_MARKER`` from the file as it is. So the two lists are
    independent: a file may have one, the other or both, and SU2's own
    tutorials routinely hold a different solver list (e.g. one
    ``FFD_SETTING``) beside the optimizer list. They are therefore
    separate objects; ``add(side="both", ...)`` appends one variable to
    each list (and returns the solver view). ``DV_MARKER`` stays the
    deforming-surface list for both.

    Fields: ``side``, ``index``, ``kind``, ``markers``, ``params``
    (tuple; the FFD tag first for FFD kinds), ``named_params`` (name ->
    value, names from ``config_template.cfg``), ``ffd_tag``, ``value``
    (solver: tuple of this variable's ``DV_VALUE`` entries, 1, or 2/3 for
    an FFD control point with a zero direction; ``None`` when
    ``DV_VALUE`` is not set), ``scale`` (optimizer only).
``Objective``  id = ``(side, index)``. ``side="solver"``:
    ``OBJECTIVE_FUNCTION`` entry + its ``OBJECTIVE_WEIGHT`` (``weight``,
    ``None`` while no weight list is written). ``side="optimizer"``:
    ``OPT_OBJECTIVE`` term (``name``, ``scale``, and ``op``/``value`` for
    a penalty term). ``side="both"`` adds to both. With more than one
    objective, ``shape_optimization.py`` replaces ``OBJECTIVE_FUNCTION``,
    ``OBJECTIVE_WEIGHT`` (by the ``OPT_OBJECTIVE`` scales) and
    ``MARKER_MONITORING`` (``SU2/opt/project.py``). ``MARKER_MONITORING``
    belongs to the boundary objects; it is only read here.
``Constraint``  id = index. One ``OPT_CONSTRAINT`` term: ``name``, ``op``
    (``<``, ``>``, ``=``), ``value``, ``scale``.

Optimizer scalars (``OPT_ITERATIONS``, ``OPT_ACCURACY``,
``OPT_BOUND_UPPER``/``LOWER``, ``OPT_GRADIENT_FACTOR``,
``OPT_RELAX_FACTOR``, ``OPT_COMBINE_OBJECTIVE``) and the geometric keys
(``GEO_MARKER``, ``GEO_DESCRIPTION``, ``GEO_LOCATION_STATIONS``, ...) are
plain keys.

Views also have ``update(**fields)``: several fields in one edit (needed
when a change of ``kind`` or ``params`` changes how many ``DV_VALUE``
entries a variable takes). ``set(field, value)`` is ``update(field=value)``.

Standard library only; no Qt.
"""
from __future__ import annotations

from numbers import Real
from typing import Any, Iterable, Mapping

from ..codecs import rules as _rules
from ..codecs._common import Constraint as _Constraint
from ..codecs._common import DesignVariable as _PyDV
from ..codecs._common import FFDBox as _FFDBox
from ..codecs._common import Objective as _Objective
from ..codecs._dv import DV_PARAM_COUNT, DV_TAG_KINDS, PY_DV_ID, PY_FFD_KINDS, dv_value_count
from ..diagnostics import Diagnostic
from ._design_tables import CPP_KINDS, cpp_kind, param_names, py_kind
from .base import ObjectError, ObjectType, ObjectView

SOLVER, OPTIMIZER, BOTH = "solver", "optimizer", "both"
SIDES = (SOLVER, OPTIMIZER)
SCOPE_TAG = "objects"


class _Bad:
    """A key that is set but does not decode."""

    def __repr__(self) -> str:
        return "<undecodable>"


BAD = _Bad()


# ================================================================= helpers
def _own(case: Any, scope: str, key: str) -> Any:
    """Typed value of a key in the scope's own file: ``None`` when not
    set there, :data:`BAD` when it does not decode."""
    v = case.get(key, scope)
    if not v.is_set or v.inherited_from is not None:
        return None
    if v.value is None:
        return BAD
    return v.value


def _need(case: Any, scope: str, key: str) -> Any:
    """Like :func:`_own`, but an undecodable value stops the edit."""
    v = _own(case, scope, key)
    if v is BAD:
        raise ObjectError("undecodable", f"{key} does not decode; fix it (or unset it) first",
                          key=key)
    return v


def _diag(severity: str, code: str, message: str, key: str, scope: str) -> Diagnostic:
    return Diagnostic(severity, code, message, key=key, scope=scope)


def _put(case: Any, scope: str, key: str, new: Any, old: Any) -> None:
    """Write ``new`` when it differs from ``old``; ``None`` or an empty
    tuple unsets the key."""
    from ..case import CaseError
    if new is None or (isinstance(new, tuple) and not new):
        if old is not None:
            case.unset(key, scope)
        return
    if old is not None and old is not BAD and new == old:
        return
    try:
        case.set(key, new, scope)
    except CaseError as exc:
        raise ObjectError(exc.code, str(exc), key=key) from None


def _number(x: Any, what: str, key: str | None = None) -> Any:
    if isinstance(x, bool) or not isinstance(x, Real):
        raise ObjectError("wrong_type", f"{what} must be a number, got {x!r}", key=key)
    return x


def _names(x: Any, what: str, key: str | None = None) -> tuple:
    if isinstance(x, str):
        x = (x,)
    if not isinstance(x, Iterable):
        raise ObjectError("wrong_type", f"{what} must be a list of names, got {x!r}", key=key)
    out = tuple(x)
    if not all(isinstance(m, str) and m for m in out):
        raise ObjectError("wrong_type", f"{what} must be a list of names, got {x!r}", key=key)
    return out


def _seq(x: Any) -> bool:
    return isinstance(x, Iterable) and not isinstance(x, (str, bytes, Mapping))


def _merge(old: tuple, extra: tuple) -> tuple:
    out = list(old)
    for m in extra:
        if m not in out:
            out.append(m)
    return tuple(out)


def _getter(values: Mapping[str, Any]):
    def get(key: str) -> Any:
        return values.get(key)
    return get


def _raise_rule_errors(diags: list[Diagnostic]) -> None:
    for d in diags:
        if d.severity == "error":
            raise ObjectError(d.code, d.message, key=d.key)


def _check_kwargs(given: Mapping[str, Any], allowed: Iterable[str], what: str) -> None:
    extra = sorted(set(given) - set(allowed))
    if extra:
        raise ObjectError("unknown_field", f"{what} has no field {extra[0]!r}")


# ================================================================ FFD box
_FFD_KEYS = ("FFD_DEFINITION", "FFD_DEGREE")


def _is_zero(x: Any) -> bool:
    try:
        return float(x) == 0.0
    except (TypeError, ValueError):
        return False


def box_layout(coords: tuple) -> str:
    """``"2d"`` when corners 5-8 are all zero (SU2's 2D box), else ``"3d"``."""
    return "2d" if len(coords) == 24 and all(_is_zero(c) for c in coords[12:]) else "3d"


def _newell(points: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    nx = ny = nz = 0.0
    for k, (x1, y1, z1) in enumerate(points):
        x2, y2, z2 = points[(k + 1) % len(points)]
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    return nx, ny, nz


def box_orientation_ok(coords: tuple) -> bool:
    """SU2_DEF's rule (v8.6.0, measured): the first 4 corners go counter
    clockwise so that the right-hand rule points into the box; in 2D only
    the bottom face counts (normal +z)."""
    pts = [tuple(float(c) for c in coords[3 * k:3 * k + 3]) for k in range(8)]
    n = _newell(pts[:4])
    if box_layout(coords) == "2d":
        return n[2] > 0
    bottom = [sum(p[d] for p in pts[:4]) / 4 for d in range(3)]
    top = [sum(p[d] for p in pts[4:]) / 4 for d in range(3)]
    return sum(n[d] * (top[d] - bottom[d]) for d in range(3)) > 0


def _box_coords(corners: Any = None, coords: Any = None) -> tuple:
    if (corners is None) == (coords is None):
        raise ObjectError("missing_field", "give either corners or coords of the FFD box",
                          key="FFD_DEFINITION")
    if coords is not None:
        if not _seq(coords):
            raise ObjectError("wrong_type", "coords must be 24 numbers", key="FFD_DEFINITION")
        out = tuple(_number(c, "an FFD coordinate", "FFD_DEFINITION") for c in coords)
        if len(out) != 24:
            raise ObjectError("ffd_box_size", f"an FFD box has 24 coordinates, got {len(out)}",
                              key="FFD_DEFINITION")
        return out
    if not _seq(corners):
        raise ObjectError("wrong_type", "corners must be 4 points (2D) or 8 points (3D)",
                          key="FFD_DEFINITION")
    pts = [tuple(p) if _seq(p) else p for p in corners]
    if len(pts) == 4 and all(isinstance(p, tuple) and len(p) in (2, 3) for p in pts):
        flat: list = []
        for p in pts:
            flat += [_number(c, "an FFD coordinate", "FFD_DEFINITION") for c in p]
            if len(p) == 2:
                flat.append(0.0)
        return tuple(flat) + (0.0,) * 12
    if len(pts) == 8 and all(isinstance(p, tuple) and len(p) == 3 for p in pts):
        return tuple(_number(c, "an FFD coordinate", "FFD_DEFINITION") for p in pts for c in p)
    raise ObjectError("ffd_box_size", "corners must be 4 points (x, y) for a 2D box or 8 points "
                      "(x, y, z) for a 3D box", key="FFD_DEFINITION")


def _box_degree(degree: Any, layout: str) -> tuple:
    if not _seq(degree):
        raise ObjectError("wrong_type", "degree must be 3 integers (2 for a 2D box)",
                          key="FFD_DEGREE")
    d = tuple(degree)
    if len(d) == 2 and layout == "2d":
        d = d + (0,)
    if len(d) != 3:
        raise ObjectError("ffd_degree_size", f"an FFD box takes 3 degrees, got {len(d)}",
                          key="FFD_DEGREE")
    for x in d:
        if isinstance(x, bool) or not isinstance(x, Real) or int(x) != x or x < 0:
            raise ObjectError("wrong_type", f"an FFD degree must be a whole number >= 0, got {x!r}",
                              key="FFD_DEGREE")
    return tuple(int(x) for x in d)


def _ffd_state(case: Any, scope: str, *, strict: bool) -> tuple[tuple, tuple | None]:
    get = _need if strict else _own
    boxes = get(case, scope, "FFD_DEFINITION")
    degrees = get(case, scope, "FFD_DEGREE")
    if boxes is BAD or not boxes:
        boxes = ()
    if degrees is BAD:
        degrees = None
    return tuple(boxes), (tuple(degrees) if degrees is not None else None)


def _box_index(boxes: tuple, tag: str) -> int | None:
    for k, b in enumerate(boxes):
        if b.tag == tag:
            return k
    return None


class FFDBoxView(ObjectView):
    type = "FFDBox"

    def _where(self) -> tuple[int, tuple, tuple | None]:
        boxes, degrees = _ffd_state(self.case, self.scope, strict=False)
        i = _box_index(boxes, self.id)
        if i is None:
            raise ObjectError("object_gone", f"there is no FFD box {self.id!r}",
                              key="FFD_DEFINITION")
        return i, boxes, degrees

    def fields(self) -> dict[str, Any]:
        i, boxes, degrees = self._where()
        coords = tuple(boxes[i].coords)
        corners = (tuple(tuple(coords[3 * k:3 * k + 3]) for k in range(8))
                   if len(coords) == 24 else None)
        degree = tuple(degrees[i]) if degrees is not None and i < len(degrees) else None
        return {"tag": boxes[i].tag, "coords": coords, "corners": corners, "degree": degree,
                "layout": box_layout(coords)}

    def set(self, field: str, value: Any) -> None:
        self.update(**{field: value})

    def update(self, **fields: Any) -> None:
        TYPES["FFDBox"].update(self.case, self, fields)

    def keys(self) -> tuple[str, ...]:
        self._where()
        return _FFD_KEYS


class FFDBoxType(ObjectType):
    name = "FFDBox"
    keys = _FFD_KEYS
    FIELDS = ("tag", "corners", "coords", "degree")

    def list(self, case: Any, scope: str) -> list[ObjectView]:
        boxes, _ = _ffd_state(case, scope, strict=False)
        seen: list[str] = []
        for b in boxes:
            if b.tag not in seen:
                seen.append(b.tag)
        return [FFDBoxView(case, scope, t) for t in seen]

    def _aligned(self, case: Any, scope: str) -> tuple[tuple, tuple]:
        boxes, degrees = _ffd_state(case, scope, strict=True)
        degrees = degrees or ()
        if len(boxes) != len(degrees):
            raise ObjectError("ffd_degree_count", f"FFD_DEFINITION has {len(boxes)} box(es) and "
                              f"FFD_DEGREE {len(degrees)} group(s); make them agree first",
                              key="FFD_DEGREE")
        return boxes, degrees

    def add(self, case: Any, scope: str, **fields: Any) -> ObjectView:
        _check_kwargs(fields, self.FIELDS, "FFDBox")
        tag = fields.get("tag")
        if not isinstance(tag, str) or not tag:
            raise ObjectError("missing_field", "an FFD box needs a tag", key="FFD_DEFINITION")
        if "degree" not in fields:
            raise ObjectError("missing_field", "an FFD box needs its degree (FFD_DEGREE)",
                              key="FFD_DEGREE")
        boxes, degrees = self._aligned(case, scope)
        if _box_index(boxes, tag) is not None:
            raise ObjectError("duplicate_tag", f"there is already an FFD box {tag!r}",
                              key="FFD_DEFINITION")
        coords = _box_coords(fields.get("corners"), fields.get("coords"))
        degree = _box_degree(fields["degree"], box_layout(coords))
        old_b, old_d = _own(case, scope, "FFD_DEFINITION"), _own(case, scope, "FFD_DEGREE")
        _put(case, scope, "FFD_DEFINITION", boxes + (_FFDBox(tag, coords),), old_b)
        _put(case, scope, "FFD_DEGREE", degrees + (degree,), old_d)
        return FFDBoxView(case, scope, tag)

    def update(self, case: Any, view: FFDBoxView, fields: Mapping[str, Any]) -> None:
        _check_kwargs(fields, self.FIELDS, "FFDBox")
        if "corners" in fields and "coords" in fields:
            raise ObjectError("conflicting_fields", "give corners or coords, not both",
                              key="FFD_DEFINITION")
        view._where()
        boxes, degrees = self._aligned(case, view.scope)
        i = _box_index(boxes, view.id)
        box = boxes[i]
        tag = fields.get("tag", box.tag)
        if not isinstance(tag, str) or not tag:
            raise ObjectError("wrong_type", "an FFD box tag must be a name", key="FFD_DEFINITION")
        if tag != box.tag and _box_index(boxes, tag) is not None:
            raise ObjectError("duplicate_tag", f"there is already an FFD box {tag!r}",
                              key="FFD_DEFINITION")
        coords = tuple(box.coords)
        if "corners" in fields or "coords" in fields:
            coords = _box_coords(fields.get("corners"), fields.get("coords"))
        degree = degrees[i]
        if "degree" in fields:
            degree = _box_degree(fields["degree"], box_layout(coords))
        new_boxes = boxes[:i] + (_FFDBox(tag, coords),) + boxes[i + 1:]
        new_degrees = degrees[:i] + (degree,) + degrees[i + 1:]
        scope = view.scope
        _put(case, scope, "FFD_DEFINITION", new_boxes, _own(case, scope, "FFD_DEFINITION"))
        _put(case, scope, "FFD_DEGREE", new_degrees, _own(case, scope, "FFD_DEGREE"))
        if tag != box.tag:
            _rename_tag(case, scope, box.tag, tag)
            view.id = tag

    def remove(self, case: Any, obj: ObjectView) -> None:
        obj._where()
        boxes, degrees = _ffd_state(case, obj.scope, strict=True)
        degrees = degrees or ()
        i = _box_index(boxes, obj.id)
        new_boxes = boxes[:i] + boxes[i + 1:]
        new_degrees = degrees[:i] + degrees[i + 1:] if i < len(degrees) else degrees
        scope = obj.scope
        if not new_boxes:
            new_degrees = ()
        _put(case, scope, "FFD_DEFINITION", new_boxes, _own(case, scope, "FFD_DEFINITION"))
        _put(case, scope, "FFD_DEGREE", new_degrees, _own(case, scope, "FFD_DEGREE"))

    def validate(self, case: Any, scope: str) -> list[Diagnostic]:
        boxes, _ = _ffd_state(case, scope, strict=False)
        out: list[Diagnostic] = []
        tags = [b.tag for b in boxes]
        for t in sorted({t for t in tags if tags.count(t) > 1}):
            out.append(_diag("warning", "ffd_box_duplicate_tag", f"FFD box tag {t!r} is used "
                             f"{tags.count(t)} times; design variables name a box by its tag, so "
                             "only one of them can be addressed", "FFD_DEFINITION", scope))
        # P9 GB3: SU2_DEF checks the corner order only when it builds the box
        # (DV_KIND= FFD_SETTING, SetParametricCoord) and, for a CYLINDRICAL /
        # SPHERICAL / POLAR box, in the transformed coordinates; SU2_CFD never
        # checks it (real-mesh runs: a clockwise Cartesian box stops SU2_DEF
        # with "The FFD box 'BOX' is not properly defined", SU2_CFD -d accepts
        # it; SU2's own TestCases ship such boxes). So: a warning, Cartesian only.
        system = case.get("FFD_COORD_SYSTEM", scope).value
        if system in (None, "CARTESIAN"):
            kinds = case.get("DV_KIND", scope).value
            setting = isinstance(kinds, tuple) and bool(kinds) and kinds[0] == "FFD_SETTING"
            for b in boxes:
                if len(b.coords) == 24 and not box_orientation_ok(tuple(b.coords)):
                    out.append(_diag("warning", "ffd_box_orientation", f"FFD box {b.tag!r}: the "
                                     "first 4 corners do not go counter clockwise with the "
                                     "right-hand rule pointing into the box; SU2_CFD runs, but "
                                     "SU2_DEF stops when it builds the box (DV_KIND= FFD_SETTING: "
                                     "\"The FFD box is not properly defined\")"
                                     + (" - this file does that" if setting else ""),
                                     "FFD_DEFINITION", scope))
        return out


def _rename_tag(case: Any, scope: str, old: str, new: str) -> None:
    kinds, params = _own(case, scope, "DV_KIND"), _own(case, scope, "DV_PARAM")
    if kinds and kinds is not BAD and params and params is not BAD:
        groups = []
        for k, g in enumerate(params):
            kind = kinds[k] if k < len(kinds) else None
            if kind in DV_TAG_KINDS and g and g[0] == old:
                g = (new,) + tuple(g[1:])
            groups.append(tuple(g))
        _put(case, scope, "DV_PARAM", tuple(groups), params)
    defs = _own(case, scope, "DEFINITION_DV")
    if defs and defs is not BAD:
        new_defs = tuple(
            _PyDV(d.kind, d.scale, d.markers, (new,) + tuple(d.params[1:]))
            if d.kind in PY_FFD_KINDS and d.params and d.params[0] == old else d for d in defs)
        _put(case, scope, "DEFINITION_DV", new_defs, defs)


def marker_references(case: Any, scope: str, marker: str) -> tuple[str, ...]:
    """The design keys of the scope's own file that name a boundary marker
    (``DV_MARKER``, ``DEFINITION_DV``). Used by ``Boundary`` remove."""
    out = []
    dvm = _own(case, scope, "DV_MARKER")
    if dvm and dvm is not BAD and marker in dvm:
        out.append("DV_MARKER")
    defs = _own(case, scope, "DEFINITION_DV")
    if defs and defs is not BAD and any(marker in d.markers for d in defs):
        out.append("DEFINITION_DV")
    return tuple(out)


def marker_rename_changes(case: Any, scope: str, old: str, new: str) -> dict[str, Any]:
    """``{key: typed value}`` that rename a boundary marker in ``DV_MARKER``
    and in the marker lists of ``DEFINITION_DV`` (``Boundary`` rename puts
    them in the same commit as the boundary keys). An undecodable key
    stops the rename."""
    out: dict[str, Any] = {}
    dvm = _need(case, scope, "DV_MARKER")
    if dvm and old in dvm:
        out["DV_MARKER"] = tuple(new if m == old else m for m in dvm)
    defs = _need(case, scope, "DEFINITION_DV")
    if defs and any(old in d.markers for d in defs):
        out["DEFINITION_DV"] = tuple(
            _PyDV(d.kind, d.scale, tuple(new if m == old else m for m in d.markers), d.params)
            if old in d.markers else d for d in defs)
    return out


# ======================================================= design variable
_DV_SOLVER_KEYS = ("DV_KIND", "DV_MARKER", "DV_PARAM", "DV_VALUE")
_DV_KEYS = _DV_SOLVER_KEYS + ("DEFINITION_DV",)
# Kinds whose parameters hold FFD lattice indices (position in DV_PARAM)
# that SU2_DEF checks against the box degree ("Design variables out off
# FFD limits", measured for FFD_CONTROL_POINT_2D on v8.6.0).
_FFD_INDEX_PARAMS = {"FFD_CONTROL_POINT_2D": (1, 2), "FFD_CONTROL_POINT": (1, 2, 3)}


class _Solver:
    """Decoded solver-side lists of one scope."""

    def __init__(self, case: Any, scope: str, *, strict: bool):
        get = _need if strict else _own
        self.kinds = get(case, scope, "DV_KIND")
        self.markers = get(case, scope, "DV_MARKER")
        self.params = get(case, scope, "DV_PARAM")
        self.values = get(case, scope, "DV_VALUE")
        self.raw = {"DV_KIND": self.kinds, "DV_MARKER": self.markers, "DV_PARAM": self.params,
                    "DV_VALUE": self.values}

    @property
    def usable(self) -> bool:
        return bool(self.kinds) and self.kinds is not BAD and self.params is not BAD

    def count(self) -> int:
        return len(self.kinds) if self.usable else 0

    def param(self, i: int) -> tuple | None:
        p = self.params
        return tuple(p[i]) if p and i < len(p) else None

    def value_slices(self) -> list[tuple] | None:
        """This list's DV_VALUE cut per variable; ``None`` when not set."""
        v = self.values
        if v is None or v is BAD or not v:
            return None
        out, off = [], 0
        for i, kind in enumerate(self.kinds):
            n = dv_value_count(kind, self.param(i) or ())
            out.append(tuple(v[off:off + n]))
            off += n
        return out


class DesignVariableView(ObjectView):
    type = "DesignVariable"

    @property
    def side(self) -> str:
        return self.id[0]

    @property
    def index(self) -> int:
        return self.id[1]

    def _gone(self) -> ObjectError:
        return ObjectError("object_gone", f"design variable {self.id!r} no longer exists",
                           key="DEFINITION_DV" if self.side == OPTIMIZER else "DV_KIND")

    def fields(self) -> dict[str, Any]:
        i = self.index
        if self.side == SOLVER:
            s = _Solver(self.case, self.scope, strict=False)
            if i >= s.count():
                raise self._gone()
            kind = s.kinds[i]
            params = s.param(i)
            slices = s.value_slices()
            value = slices[i] if slices is not None else None
            markers = tuple(s.markers) if s.markers and s.markers is not BAD else ()
            scale = None
            tag_kinds = DV_TAG_KINDS
        else:
            defs = _own(self.case, self.scope, "DEFINITION_DV")
            if not defs or defs is BAD or i >= len(defs):
                raise self._gone()
            d = defs[i]
            kind, params, markers, scale, value = d.kind, tuple(d.params), tuple(d.markers), \
                d.scale, None
            tag_kinds = PY_FFD_KINDS
        named = None
        if params is not None:
            named = dict(zip(param_names(kind, len(params)), params))
        tag = params[0] if params and kind in tag_kinds and isinstance(params[0], str) else None
        return {"side": self.side, "index": i, "kind": kind, "markers": markers,
                "params": params, "named_params": named, "ffd_tag": tag, "value": value,
                "scale": scale}

    def set(self, field: str, value: Any) -> None:
        self.update(**{field: value})

    def update(self, **fields: Any) -> None:
        TYPES["DesignVariable"].update(self.case, self, fields)

    def keys(self) -> tuple[str, ...]:
        self.fields()
        return _DV_SOLVER_KEYS if self.side == SOLVER else ("DEFINITION_DV",)


def _norm_params(kind: str, params: Any, key: str) -> tuple:
    if isinstance(params, Mapping):
        names = param_names(kind)
        extra = sorted(set(params) - set(names))
        if extra:
            raise ObjectError("unknown_param", f"{kind} has no parameter {extra[0]!r} "
                              f"(parameters: {', '.join(names)})", key=key)
        missing = [n for n in names if n not in params]
        if missing:
            raise ObjectError("missing_param", f"{kind}: parameter {missing[0]!r} is missing",
                              key=key)
        params = tuple(params[n] for n in names)
    if not _seq(params):
        raise ObjectError("wrong_type", f"params must be a list (or a mapping by name), got "
                          f"{params!r}", key=key)
    out = tuple(params)
    if not out:
        raise ObjectError("missing_param", f"{kind}: give at least one parameter (SU2 cannot "
                          "read an empty group)", key=key)
    for k, p in enumerate(out):
        if isinstance(p, str):
            continue
        _number(p, f"{kind} parameter {k + 1}", key)
    return out


def _norm_value(value: Any) -> tuple | None:
    if value is None:
        return None
    if _seq(value):
        return tuple(_number(v, "a DV_VALUE entry", "DV_VALUE") for v in value)
    return (_number(value, "a DV_VALUE entry", "DV_VALUE"),)


def _python_param_problem(kind0: str, group: tuple) -> str | None:
    """What SU2's Python reader does with one DV_PARAM group: it applies
    the rules of the **first** DV_KIND to every group (``read_config``)."""
    g = [p if isinstance(p, str) else (getattr(p, "text", None) or repr(float(p))) for p in group]
    if kind0 in PY_FFD_KINDS and g:
        g[0] = "0"
    vals: list[float] = []
    if kind0 != "NO_DEFORMATION":
        for t in g:
            try:
                vals.append(float(t))
            except ValueError:
                return f"could not convert string to float: {t!r}"
    try:
        if kind0 == "FFD_CONTROL_POINT_2D":
            vals[3] == 0 and vals[4] == 0  # noqa: B015 - the reader's index access
        if kind0 == "FFD_CONTROL_POINT":
            vals[4] == 0 and vals[5] == 0 and vals[6] == 0  # noqa: B015
    except IndexError:
        return "list index out of range"
    return None


def mixed_kind_problem(kinds: tuple, params: tuple) -> str | None:
    """Why a DV_KIND list that mixes kinds cannot be used, or ``None``.

    Measured on v8.6.0: SU2's Python reader reads every DV_PARAM group
    with the rules of the first kind (a tag where it expects a number:
    ``ValueError``; too few entries for an FFD control point:
    ``IndexError``); SU2_DEF stops ("There is no FFD box with tag ''")
    when an FFD kind comes first and a later kind is not an FFD kind."""
    if not kinds or not params:
        return None
    k0 = kinds[0]
    for i in range(1, min(len(kinds), len(params))):
        if kinds[i] == k0:
            continue
        why = _python_param_problem(k0, tuple(params[i]))
        if why:
            return (f"DV_KIND mixes {k0} and {kinds[i]}: SU2's Python reader reads every "
                    f"DV_PARAM group as a {k0} group and fails on group {i + 1} ({why})")
    if k0 in DV_TAG_KINDS and any(k not in DV_TAG_KINDS for k in kinds[1:]):
        other = next(k for k in kinds[1:] if k not in DV_TAG_KINDS)
        return (f"DV_KIND starts with the FFD kind {k0} and also lists {other}; SU2_DEF then "
                "treats every variable as an FFD variable and stops (\"There is no FFD box "
                "with tag ''\")")
    return None


class DesignVariableType(ObjectType):
    name = "DesignVariable"
    keys = _DV_KEYS
    SOLVER_FIELDS = ("kind", "markers", "params", "value")
    OPTIMIZER_FIELDS = ("kind", "markers", "params", "scale")

    # ------------------------------------------------------------ list
    def list(self, case: Any, scope: str) -> list[ObjectView]:
        out: list[ObjectView] = []
        s = _Solver(case, scope, strict=False)
        out += [DesignVariableView(case, scope, (SOLVER, i)) for i in range(s.count())]
        defs = _own(case, scope, "DEFINITION_DV")
        if defs and defs is not BAD:
            out += [DesignVariableView(case, scope, (OPTIMIZER, i)) for i in range(len(defs))]
        return out

    # ------------------------------------------------------- solver plan
    def _solver_plan(self, case: Any, scope: str, index: int | None,
                     fields: Mapping[str, Any], *, adding: bool) -> dict[str, Any]:
        """New typed values of the four DV_* keys after adding (index None)
        or changing variable ``index``. Raises ObjectError."""
        _check_kwargs(fields, self.SOLVER_FIELDS, "a solver design variable")
        s = _Solver(case, scope, strict=True)
        n_old = s.count()
        if s.kinds and s.params is not None and len(s.params) != len(s.kinds):
            raise ObjectError("dv_param_group_count", f"DV_KIND lists {len(s.kinds)} kinds and "
                              f"DV_PARAM {len(s.params)} groups; make them agree first",
                              key="DV_PARAM")
        kinds = list(s.kinds or ())
        params = [tuple(p) for p in (s.params or ())]
        slices = s.value_slices()
        has_values = slices is not None
        if has_values and sum(len(x) for x in slices) != len(s.values):
            raise ObjectError("dv_value_count", f"DV_VALUE has {len(s.values)} entries but the "
                              "variables need " + str(sum(dv_value_count(k, p) for k, p in
                                                          zip(kinds, params)))
                              + "; make them agree first", key="DV_VALUE")
        if adding:
            for f in ("kind", "params"):
                if f not in fields:
                    raise ObjectError("missing_field", f"a design variable needs {f}",
                                      key="DV_KIND" if f == "kind" else "DV_PARAM")
            kind = fields["kind"]
            i = len(kinds)
            kinds.append(None)
            params.append(None)
            if slices is not None:
                slices.append(None)
        else:
            i = index
            kind = fields.get("kind", kinds[i])
        if kind not in CPP_KINDS:
            raise ObjectError("unknown_dv_kind", f"{kind!r} is not a DV_KIND of SU2 v8.6",
                              key="DV_KIND")
        kinds[i] = kind
        if "params" in fields:
            params[i] = _norm_params(kind, fields["params"], "DV_PARAM")
        value = _norm_value(fields["value"]) if "value" in fields else (
            slices[i] if slices is not None else None)
        need = dv_value_count(kind, params[i])
        if value is None:
            if has_values and (n_old > 1 or adding):
                raise ObjectError("value_required", "DV_VALUE is set for the other design "
                                  f"variables; give this {kind} its value", key="DV_VALUE")
            if has_values:          # the only variable: drop DV_VALUE
                slices = None
        else:
            if len(value) != need:
                raise ObjectError("dv_value_count", f"{kind} with these parameters takes {need} "
                                  f"DV_VALUE entr{'y' if need == 1 else 'ies'}, got {len(value)}",
                                  key="DV_VALUE")
            if not has_values and n_old - (0 if adding else 1) > 0:
                raise ObjectError("value_required", "DV_VALUE is not set for the other design "
                                  "variables; set their values first (or leave this one "
                                  "without a value)", key="DV_VALUE")
            if slices is None:
                slices = [None] * len(kinds)
            slices[i] = value
        markers = tuple(s.markers or ())
        if "markers" in fields and fields["markers"] is not None:
            given = _names(fields["markers"], "markers", "DV_MARKER")
            markers = _merge(markers, given) if adding else given
        new = {"DV_KIND": tuple(kinds), "DV_MARKER": markers,
               "DV_PARAM": tuple(params),
               "DV_VALUE": tuple(v for sl in slices for v in sl) if slices else None}
        _raise_rule_errors(_rules.rule_dv_param(_getter(new), case.table))
        _raise_rule_errors(_rules.rule_dv_value_count(_getter(new), case.table))
        why = mixed_kind_problem(new["DV_KIND"], new["DV_PARAM"])
        if why:
            raise ObjectError("dv_kind_mixed", why, key="DV_KIND")
        return new

    def _write_solver(self, case: Any, scope: str, new: Mapping[str, Any]) -> None:
        for key in _DV_SOLVER_KEYS:          # DV_KIND, DV_MARKER, DV_PARAM, DV_VALUE
            _put(case, scope, key, new.get(key) or None, _own(case, scope, key))

    # ---------------------------------------------------- optimizer plan
    def _optimizer_plan(self, case: Any, scope: str, index: int | None,
                        fields: Mapping[str, Any], *, adding: bool) -> tuple:
        _check_kwargs(fields, self.OPTIMIZER_FIELDS, "an optimizer design variable")
        defs = list(_need(case, scope, "DEFINITION_DV") or ())
        if adding:
            for f in ("kind", "params", "markers", "scale"):
                if fields.get(f) is None:
                    raise ObjectError("missing_field", f"a DEFINITION_DV entry needs {f}",
                                      key="DEFINITION_DV")
            old = None
        else:
            old = defs[index]
        kind = fields.get("kind", old.kind if old else None)
        kind = py_kind(kind) if isinstance(kind, str) else kind
        if kind not in PY_DV_ID:
            raise ObjectError("unknown_dv_kind", f"{kind!r} is not a DEFINITION_DV kind of "
                              "SU2 v8.6 (get_dvMap)", key="DEFINITION_DV")
        params = (_norm_params(kind, fields["params"], "DEFINITION_DV") if "params" in fields
                  else tuple(old.params))
        markers = (_names(fields["markers"], "markers", "DEFINITION_DV") if "markers" in fields
                   else tuple(old.markers))
        if not markers:
            raise ObjectError("missing_field", "a DEFINITION_DV entry needs markers",
                              key="DEFINITION_DV")
        scale = _number(fields["scale"], "scale", "DEFINITION_DV") if "scale" in fields \
            else old.scale
        for k, p in enumerate(params):
            if isinstance(p, str) and not (k == 0 and kind in PY_FFD_KINDS):
                raise ObjectError("dv_param_value", f"{kind} parameter {k + 1} must be a "
                                  f"number, got {p!r}", key="DEFINITION_DV")
        ck = cpp_kind(kind)
        if ck in DV_PARAM_COUNT:
            _raise_rule_errors(_rules.rule_dv_param(_getter(
                {"DV_KIND": (ck,), "DV_PARAM": (params,)}), case.table))
        entry = _PyDV(kind, scale, markers, params)
        if adding:
            defs.append(entry)
        else:
            defs[index] = entry
        return tuple(defs)

    # ------------------------------------------------------------ add
    def add(self, case: Any, scope: str, **fields: Any) -> ObjectView:
        side = fields.pop("side", None)
        if side not in (SOLVER, OPTIMIZER, BOTH):
            raise ObjectError("missing_field", "a design variable needs side='solver' (DV_KIND, "
                              "DV_MARKER, DV_PARAM, DV_VALUE), 'optimizer' (DEFINITION_DV) or "
                              "'both'", key="DV_KIND")
        if side == BOTH:
            _check_kwargs(fields, set(self.SOLVER_FIELDS) | {"scale"}, "a design variable")
            scale = fields.pop("scale", None)
            sol = dict(fields)
            sol["kind"] = cpp_kind(fields.get("kind")) if isinstance(fields.get("kind"), str) \
                else fields.get("kind")
            opt = {k: v for k, v in fields.items() if k != "value"}
            opt["scale"] = scale
            new_sol = self._solver_plan(case, scope, None, sol, adding=True)
            new_opt = self._optimizer_plan(case, scope, None, opt, adding=True)
            self._write_solver(case, scope, new_sol)
            _put(case, scope, "DEFINITION_DV", new_opt, _own(case, scope, "DEFINITION_DV"))
            return DesignVariableView(case, scope, (SOLVER, len(new_sol["DV_KIND"]) - 1))
        if side == SOLVER:
            new = self._solver_plan(case, scope, None, fields, adding=True)
            self._write_solver(case, scope, new)
            return DesignVariableView(case, scope, (SOLVER, len(new["DV_KIND"]) - 1))
        defs = self._optimizer_plan(case, scope, None, fields, adding=True)
        _put(case, scope, "DEFINITION_DV", defs, _own(case, scope, "DEFINITION_DV"))
        return DesignVariableView(case, scope, (OPTIMIZER, len(defs) - 1))

    # --------------------------------------------------------- update
    def update(self, case: Any, view: DesignVariableView, fields: Mapping[str, Any]) -> None:
        view.fields()  # object_gone
        fields = dict(fields)
        for f in ("side", "index"):
            if f in fields:
                raise ObjectError("read_only_field", f"{f} of a design variable cannot change; "
                                  "remove it and add a new one")
        if view.side == SOLVER:
            new = self._solver_plan(case, view.scope, view.index, fields, adding=False)
            self._write_solver(case, view.scope, new)
        else:
            defs = self._optimizer_plan(case, view.scope, view.index, fields, adding=False)
            _put(case, view.scope, "DEFINITION_DV", defs,
                 _own(case, view.scope, "DEFINITION_DV"))

    # --------------------------------------------------------- remove
    def remove(self, case: Any, obj: ObjectView) -> None:
        obj.fields()  # object_gone
        scope, i = obj.scope, obj.index
        if obj.side == OPTIMIZER:
            defs = _need(case, scope, "DEFINITION_DV")
            _put(case, scope, "DEFINITION_DV", tuple(defs[:i]) + tuple(defs[i + 1:]), defs)
            return
        s = _Solver(case, scope, strict=True)
        kinds = tuple(s.kinds)
        params = tuple(s.params or ())
        slices = s.value_slices()
        new_kinds = kinds[:i] + kinds[i + 1:]
        new_params = params[:i] + params[i + 1:] if i < len(params) else params
        new_values = None
        if slices is not None:
            new_values = tuple(v for k, sl in enumerate(slices) if k != i for v in sl)
            extra = tuple(s.values[sum(len(x) for x in slices):])   # beyond the last variable
            new_values = new_values + extra if new_kinds else None
        markers = s.markers
        if not new_kinds:
            new_params, new_values = (), None
            defs = _own(case, scope, "DEFINITION_DV")
            if not defs:     # shape_optimization.py still needs DV_MARKER otherwise
                markers = None
        new = {"DV_KIND": new_kinds, "DV_MARKER": markers, "DV_PARAM": new_params,
               "DV_VALUE": new_values}
        self._write_solver(case, scope, new)

    # ------------------------------------------------------- validate
    def validate(self, case: Any, scope: str) -> list[Diagnostic]:
        out: list[Diagnostic] = []
        s = _Solver(case, scope, strict=False)
        defs = _own(case, scope, "DEFINITION_DV")
        defs = () if defs is BAD or not defs else tuple(defs)
        dv_markers = s.markers if s.markers and s.markers is not BAD else None
        boxes, degrees = _ffd_state(case, scope, strict=False)
        tags = {b.tag: k for k, b in enumerate(boxes)}

        if s.usable and s.params:
            why = mixed_kind_problem(tuple(s.kinds), tuple(s.params))
            if why:
                out.append(_diag("error", "dv_kind_mixed", why, "DV_KIND", scope))
        if s.values is not None and s.values is not BAD and not s.values:
            out.append(_diag("error", "dv_value_none", "DV_VALUE= NONE: SU2's Python reader "
                             "cannot read it (float('NONE')); unset DV_VALUE instead",
                             "DV_VALUE", scope))
        if (s.usable or defs) and dv_markers is None and s.markers is not BAD:
            what = "DV_KIND" if s.usable else "DEFINITION_DV"
            out.append(_diag("warning", "dv_marker_missing", f"{what} is set but DV_MARKER is "
                             "not: SU2_DEF stops (\"No markers are specified in DV_MARKER\") "
                             "and shape_optimization.py needs DV_MARKER for every deformation",
                             "DV_MARKER", scope))
        if dv_markers is not None:
            out.extend(_dv_markers_without_boundary(case, scope, dv_markers))
        if dv_markers is not None and defs:
            missing = []
            for d in defs:
                for m in d.markers:
                    if m not in dv_markers and m not in missing:
                        missing.append(m)
            if missing:
                out.append(_diag("warning", "dv_marker_mismatch", "DEFINITION_DV names "
                                 f"marker(s) {', '.join(missing)} that DV_MARKER does not list; "
                                 "shape_optimization.py deforms only the DV_MARKER surfaces",
                                 "DV_MARKER", scope))
        # FFD tags and lattice indices
        refs: list[tuple[str, str, str, tuple]] = []      # (key, kind, tag, params)
        if s.usable and s.params:
            for k, kind in enumerate(s.kinds):
                p = s.param(k)
                if kind in DV_TAG_KINDS and p and isinstance(p[0], str):
                    refs.append(("DV_PARAM", kind, p[0], p))
        for d in defs:
            if d.kind in PY_FFD_KINDS and d.params and isinstance(d.params[0], str):
                refs.append(("DEFINITION_DV", cpp_kind(d.kind), d.params[0], tuple(d.params)))
        unknown = []
        for key, kind, tag, p in refs:
            if tag not in tags and (key, tag) not in unknown:
                unknown.append((key, tag))
        if boxes:
            for key, kind, tag, p in refs:
                if tag not in tags:
                    continue
                k = tags[tag]
                if degrees is None or k >= len(degrees) or kind not in _FFD_INDEX_PARAMS:
                    continue
                deg = degrees[k]
                for axis, pos in enumerate(_FFD_INDEX_PARAMS[kind]):
                    if pos >= len(p) or isinstance(p[pos], str) or axis >= len(deg):
                        continue
                    idx = float(p[pos])
                    if idx > int(deg[axis]):
                        out.append(_diag("error", "dv_ffd_index", f"{key}: {kind} on box {tag!r} "
                                         f"uses index {idx:g} in direction {'ijk'[axis]}, but "
                                         f"the box degree there is {int(deg[axis])}; SU2_DEF "
                                         "stops (\"Design variables out off FFD limits\")",
                                         key, scope))
                        break
        # P9 GB8: also when FFD_DEFINITION is not set at all (a warning: the
        # box may be in the mesh file, which this model does not read)
        for key, tag in unknown:
            out.append(_diag("warning", "dv_ffd_tag_unknown", f"{key} names FFD box {tag!r}, "
                             "which FFD_DEFINITION does not define; SU2_DEF stops unless "
                             "the mesh file holds that box", key, scope))
        if defs:
            out.extend(_definition_markers_without_boundary(case, scope, defs))
        return out


def _definition_markers_without_boundary(case: Any, scope: str, defs: tuple) -> list[Diagnostic]:
    """P9 GB8: ``DEFINITION_DV`` markers that no scope gives a boundary kind
    (``turb_ONERAM6.cfg`` names ``airfoil``). A warning only: SU2_CFD does
    not read DEFINITION_DV; the Python optimizer deforms the named surface,
    which then has to be a boundary of the mesh."""
    from .boundary import _effective_kind_markers
    known: set = set()
    for s in case.scopes():
        known |= set(_effective_kind_markers(case, s))
    missing: list[str] = []
    for d in defs:
        for m in getattr(d, "markers", ()) or ():
            if m not in known and m not in missing:
                missing.append(m)
    if not missing:
        return []
    return [_diag("warning", "dv_definition_marker_unknown", f"DEFINITION_DV names marker(s) "
                  f"{', '.join(missing)}, which no boundary of the case has; the optimizer "
                  "deforms only existing surfaces", "DEFINITION_DV", scope)]


def _dv_markers_without_boundary(case: Any, scope: str, dv_markers: tuple) -> list[Diagnostic]:
    """SU2 (``CConfig::SetMarkers``) checks every ``DV_MARKER`` name against
    the config-file boundary markers (kind keys, ``MARKER_ZONE_INTERFACE``,
    ``MARKER_FLUID_LOAD``; roles such as ``MARKER_MONITORING`` do not count).
    One zone: an error ("DV_MARKER contains marker names that do not exist
    in the lists of BCs in the config file"). Several zones: SU2 only warns
    about the master, as the marker may be in a zone file; this reports a
    warning when no scope gives the marker a boundary kind.
    ``DEFINITION_DV`` markers are covered through ``dv_marker_mismatch``."""
    from .boundary import _effective_kind_markers
    zones = case.zone_scopes()
    known = set(_effective_kind_markers(case, scope))
    if zones:
        for s in case.scopes():
            known |= _effective_kind_markers(case, s)
    missing = [m for m in dv_markers if m not in known]
    if not missing:
        return []
    names = ", ".join(missing)
    if zones:
        return [_diag("warning", "dv_marker_no_boundary", f"DV_MARKER names {names}, which no "
                      "zone gives a boundary kind", "DV_MARKER", scope)]
    return [_diag("error", "dv_marker_no_boundary", f"DV_MARKER names {names}, which has no "
                  "boundary kind; SU2 stops (\"DV_MARKER contains marker names that do not "
                  "exist in the lists of BCs in the config file\")", "DV_MARKER", scope)]


# ============================================================= objective
_OBJ_KEYS = ("OBJECTIVE_FUNCTION", "OBJECTIVE_WEIGHT", "OPT_OBJECTIVE")


class ObjectiveView(ObjectView):
    type = "Objective"

    @property
    def side(self) -> str:
        return self.id[0]

    @property
    def index(self) -> int:
        return self.id[1]

    def fields(self) -> dict[str, Any]:
        i = self.index
        if self.side == SOLVER:
            names = _own(self.case, self.scope, "OBJECTIVE_FUNCTION")
            if not names or names is BAD or i >= len(names):
                raise self._gone()
            weights = _own(self.case, self.scope, "OBJECTIVE_WEIGHT")
            w = weights[i] if weights and weights is not BAD and i < len(weights) else None
            return {"side": SOLVER, "index": i, "name": names[i], "weight": w, "scale": None,
                    "op": None, "value": None}
        objs = _own(self.case, self.scope, "OPT_OBJECTIVE")
        if not objs or objs is BAD or i >= len(objs):
            raise self._gone()
        o = objs[i]
        return {"side": OPTIMIZER, "index": i, "name": o.name, "weight": None, "scale": o.scale,
                "op": o.op, "value": o.value}

    def _gone(self) -> ObjectError:
        return ObjectError("object_gone", f"objective {self.id!r} no longer exists",
                           key="OPT_OBJECTIVE" if self.side == OPTIMIZER else "OBJECTIVE_FUNCTION")

    def set(self, field: str, value: Any) -> None:
        self.update(**{field: value})

    def update(self, **fields: Any) -> None:
        TYPES["Objective"].update(self.case, self, fields)

    def keys(self) -> tuple[str, ...]:
        self.fields()
        return ("OBJECTIVE_FUNCTION", "OBJECTIVE_WEIGHT") if self.side == SOLVER \
            else ("OPT_OBJECTIVE",)


def _norm_op(op: Any, value: Any, key: str) -> tuple[Any, Any]:
    if op is None:
        if value is not None:
            raise ObjectError("bad_sign", "a penalty value needs op (<, > or =)", key=key)
        return None, None
    if op not in ("<", ">", "="):
        raise ObjectError("bad_sign", f"op must be <, > or =, got {op!r}", key=key)
    if value is None:
        raise ObjectError("missing_field", f"op {op} needs a value", key=key)
    return op, _number(value, "value", key)


class ObjectiveType(ObjectType):
    name = "Objective"
    keys = _OBJ_KEYS
    SOLVER_FIELDS = ("name", "weight")
    OPTIMIZER_FIELDS = ("name", "scale", "op", "value")

    def list(self, case: Any, scope: str) -> list[ObjectView]:
        out: list[ObjectView] = []
        names = _own(case, scope, "OBJECTIVE_FUNCTION")
        if names and names is not BAD:
            out += [ObjectiveView(case, scope, (SOLVER, i)) for i in range(len(names))]
        objs = _own(case, scope, "OPT_OBJECTIVE")
        if objs and objs is not BAD:
            out += [ObjectiveView(case, scope, (OPTIMIZER, i)) for i in range(len(objs))]
        return out

    # solver side ------------------------------------------------------
    def _solver_plan(self, case: Any, scope: str, index: int | None,
                     fields: Mapping[str, Any]) -> tuple[tuple, tuple | None]:
        _check_kwargs(fields, self.SOLVER_FIELDS, "a solver objective")
        names = list(_need(case, scope, "OBJECTIVE_FUNCTION") or ())
        weights = _need(case, scope, "OBJECTIVE_WEIGHT")
        weights = list(weights) if weights else None
        n = len(names)
        if index is None:
            name = fields.get("name")
            if not isinstance(name, str) or not name:
                raise ObjectError("missing_field", "an objective needs a name",
                                  key="OBJECTIVE_FUNCTION")
            w = fields.get("weight")
            if weights is not None and len(weights) != n:
                raise ObjectError("objective_weight_count", f"OBJECTIVE_WEIGHT has {len(weights)} "
                                  f"weight(s) for {n} objective(s); make them agree first",
                                  key="OBJECTIVE_WEIGHT")
            if weights is None and w is not None and n:
                raise ObjectError("weight_required", "OBJECTIVE_WEIGHT is not set for the other "
                                  "objectives; set it for all of them (case.set) first",
                                  key="OBJECTIVE_WEIGHT")
            if weights is not None and w is None:
                raise ObjectError("weight_required", "OBJECTIVE_WEIGHT is set; give this "
                                  "objective its weight", key="OBJECTIVE_WEIGHT")
            names.append(name)
            if w is not None:
                weights = (weights or []) + [_number(w, "weight", "OBJECTIVE_WEIGHT")]
        else:
            if "name" in fields:
                name = fields["name"]
                if not isinstance(name, str) or not name:
                    raise ObjectError("wrong_type", "an objective name must be a name",
                                      key="OBJECTIVE_FUNCTION")
                names[index] = name
            if "weight" in fields:
                w = fields["weight"]
                if w is None:
                    if n > 1 and weights:
                        raise ObjectError("weight_required", "the other objectives have "
                                          "weights; unset OBJECTIVE_WEIGHT as a whole instead",
                                          key="OBJECTIVE_WEIGHT")
                    weights = None
                else:
                    w = _number(w, "weight", "OBJECTIVE_WEIGHT")
                    if weights is None or len(weights) != n:
                        if n > 1:
                            raise ObjectError("weight_required", "OBJECTIVE_WEIGHT does not "
                                              f"list one weight per objective ({n}); set it for "
                                              "all of them (case.set) first",
                                              key="OBJECTIVE_WEIGHT")
                        weights = [w]
                    else:
                        weights[index] = w
        return tuple(names), (tuple(weights) if weights else None)

    def _write_solver(self, case: Any, scope: str, names: tuple, weights: tuple | None) -> None:
        _put(case, scope, "OBJECTIVE_FUNCTION", names, _own(case, scope, "OBJECTIVE_FUNCTION"))
        _put(case, scope, "OBJECTIVE_WEIGHT", weights, _own(case, scope, "OBJECTIVE_WEIGHT"))

    # optimizer side ---------------------------------------------------
    def _optimizer_plan(self, case: Any, scope: str, index: int | None,
                        fields: Mapping[str, Any]) -> tuple:
        _check_kwargs(fields, self.OPTIMIZER_FIELDS, "an optimizer objective")
        objs = list(_need(case, scope, "OPT_OBJECTIVE") or ())
        old = objs[index] if index is not None else None
        name = fields.get("name", old.name if old else None)
        if not isinstance(name, str) or not name:
            raise ObjectError("missing_field", "an objective needs a name", key="OPT_OBJECTIVE")
        scale = fields.get("scale", old.scale if old else None)
        if scale is not None:
            scale = _number(scale, "scale", "OPT_OBJECTIVE")
        op = fields.get("op", old.op if old else None)
        value = fields.get("value", old.value if old else None)
        if "op" in fields and fields["op"] is None and "value" not in fields:
            value = None
        op, value = _norm_op(op, value, "OPT_OBJECTIVE")
        if any(o.name == name for k, o in enumerate(objs) if k != index):
            raise ObjectError("duplicate_objective", f"OPT_OBJECTIVE already has {name}; SU2's "
                              "Python reader exits on a name given twice", key="OPT_OBJECTIVE")
        entry = _Objective(name, scale, op, value)
        if index is None:
            objs.append(entry)
        else:
            objs[index] = entry
        return tuple(objs)

    def add(self, case: Any, scope: str, **fields: Any) -> ObjectView:
        side = fields.pop("side", None)
        if side not in (SOLVER, OPTIMIZER, BOTH):
            raise ObjectError("missing_field", "an objective needs side='solver' "
                              "(OBJECTIVE_FUNCTION), 'optimizer' (OPT_OBJECTIVE) or 'both'",
                              key="OBJECTIVE_FUNCTION")
        if side == BOTH:
            _check_kwargs(fields, set(self.SOLVER_FIELDS) | set(self.OPTIMIZER_FIELDS),
                          "an objective")
        if side in (SOLVER, BOTH):
            sol = {k: v for k, v in fields.items() if k in self.SOLVER_FIELDS
                   or side == SOLVER}
            names, weights = self._solver_plan(case, scope, None, sol)
        if side in (OPTIMIZER, BOTH):
            opt = {k: v for k, v in fields.items() if k in self.OPTIMIZER_FIELDS
                   or side == OPTIMIZER}
            objs = self._optimizer_plan(case, scope, None, opt)
            _put(case, scope, "OPT_OBJECTIVE", objs, _own(case, scope, "OPT_OBJECTIVE"))
        if side in (SOLVER, BOTH):
            self._write_solver(case, scope, names, weights)
            return ObjectiveView(case, scope, (SOLVER, len(names) - 1))
        return ObjectiveView(case, scope, (OPTIMIZER, len(objs) - 1))

    def update(self, case: Any, view: ObjectiveView, fields: Mapping[str, Any]) -> None:
        view.fields()
        if "side" in fields or "index" in fields:
            raise ObjectError("read_only_field", "side and index of an objective cannot change")
        if view.side == SOLVER:
            names, weights = self._solver_plan(case, view.scope, view.index, fields)
            self._write_solver(case, view.scope, names, weights)
        else:
            objs = self._optimizer_plan(case, view.scope, view.index, fields)
            _put(case, view.scope, "OPT_OBJECTIVE", objs, _own(case, view.scope, "OPT_OBJECTIVE"))

    def remove(self, case: Any, obj: ObjectView) -> None:
        obj.fields()
        scope, i = obj.scope, obj.index
        if obj.side == OPTIMIZER:
            objs = _need(case, scope, "OPT_OBJECTIVE")
            _put(case, scope, "OPT_OBJECTIVE", tuple(objs[:i]) + tuple(objs[i + 1:]), objs)
            return
        names = tuple(_need(case, scope, "OBJECTIVE_FUNCTION"))
        weights = _need(case, scope, "OBJECTIVE_WEIGHT")
        new_names = names[:i] + names[i + 1:]
        new_weights = weights
        if weights and len(weights) == len(names):
            new_weights = tuple(weights[:i]) + tuple(weights[i + 1:])
        if not new_names:
            new_weights = None
        self._write_solver(case, scope, new_names, new_weights or None)

    def validate(self, case: Any, scope: str) -> list[Diagnostic]:
        out: list[Diagnostic] = []
        defs = _own(case, scope, "DEFINITION_DV")
        objs = _own(case, scope, "OPT_OBJECTIVE")
        names = _own(case, scope, "OBJECTIVE_FUNCTION")
        if defs and objs is None:
            out.append(_diag("warning", "opt_objective_missing", "DEFINITION_DV is set but "
                             "OPT_OBJECTIVE is not; shape_optimization.py needs OPT_OBJECTIVE "
                             "(SU2/opt/project.py reads config['OPT_OBJECTIVE'])",
                             "OPT_OBJECTIVE", scope))
        if objs and objs is not BAD and names and names is not BAD:
            opt_names = [o.name for o in objs]
            if list(names) != opt_names:
                out.append(_diag("info", "objective_sides_differ", "OBJECTIVE_FUNCTION ("
                                 f"{', '.join(names)}) differs from OPT_OBJECTIVE ("
                                 f"{', '.join(opt_names)}); shape_optimization.py evaluates the "
                                 "OPT_OBJECTIVE functions and sets OBJECTIVE_FUNCTION itself",
                                 "OBJECTIVE_FUNCTION", scope))
        if objs and objs is not BAD:
            doc = case.document(scope)
            order = doc.keys()
            if "MARKER_MONITORING" in order and "OPT_OBJECTIVE" in order and \
                    order.index("OPT_OBJECTIVE") < order.index("MARKER_MONITORING"):
                out.append(_diag("error", "opt_objective_order", "OPT_OBJECTIVE comes before "
                                 "MARKER_MONITORING in the file; SU2's Python reader looks "
                                 "MARKER_MONITORING up while it reads OPT_OBJECTIVE (KeyError)",
                                 "OPT_OBJECTIVE", scope))
        return out


# ============================================================ constraint
class ConstraintView(ObjectView):
    type = "Constraint"

    def fields(self) -> dict[str, Any]:
        cons = _own(self.case, self.scope, "OPT_CONSTRAINT")
        if not cons or cons is BAD or self.id >= len(cons):
            raise ObjectError("object_gone", f"constraint {self.id} no longer exists",
                              key="OPT_CONSTRAINT")
        c = cons[self.id]
        return {"index": self.id, "name": c.name, "op": c.op, "value": c.value,
                "scale": c.scale}

    def set(self, field: str, value: Any) -> None:
        self.update(**{field: value})

    def update(self, **fields: Any) -> None:
        TYPES["Constraint"].update(self.case, self, fields)

    def keys(self) -> tuple[str, ...]:
        self.fields()
        return ("OPT_CONSTRAINT",)


class ConstraintType(ObjectType):
    name = "Constraint"
    keys = ("OPT_CONSTRAINT",)
    FIELDS = ("name", "op", "value", "scale")

    def list(self, case: Any, scope: str) -> list[ObjectView]:
        cons = _own(case, scope, "OPT_CONSTRAINT")
        if not cons or cons is BAD:
            return []
        return [ConstraintView(case, scope, i) for i in range(len(cons))]

    def _plan(self, case: Any, scope: str, index: int | None, fields: Mapping[str, Any]) -> tuple:
        _check_kwargs(fields, self.FIELDS, "Constraint")
        cons = list(_need(case, scope, "OPT_CONSTRAINT") or ())
        old = cons[index] if index is not None else None
        name = fields.get("name", old.name if old else None)
        if not isinstance(name, str) or not name:
            raise ObjectError("missing_field", "a constraint needs a name", key="OPT_CONSTRAINT")
        op = fields.get("op", old.op if old else None)
        value = fields.get("value", old.value if old else None)
        if op is None:
            raise ObjectError("bad_constraint", "a constraint needs op (<, > or =)",
                              key="OPT_CONSTRAINT")
        op, value = _norm_op(op, value, "OPT_CONSTRAINT")
        scale = fields.get("scale", old.scale if old else None)
        if scale is not None:
            scale = _number(scale, "scale", "OPT_CONSTRAINT")
        if any(c.name == name for k, c in enumerate(cons) if k != index):
            raise ObjectError("duplicate_constraint", f"OPT_CONSTRAINT already has {name}; SU2's "
                              "Python reader keeps only the last", key="OPT_CONSTRAINT")
        entry = _Constraint(name, op, value, scale)
        if index is None:
            cons.append(entry)
        else:
            cons[index] = entry
        return tuple(cons)

    def add(self, case: Any, scope: str, **fields: Any) -> ObjectView:
        cons = self._plan(case, scope, None, fields)
        _put(case, scope, "OPT_CONSTRAINT", cons, _own(case, scope, "OPT_CONSTRAINT"))
        return ConstraintView(case, scope, len(cons) - 1)

    def update(self, case: Any, view: ConstraintView, fields: Mapping[str, Any]) -> None:
        view.fields()
        if "index" in fields:
            raise ObjectError("read_only_field", "the index of a constraint cannot change")
        cons = self._plan(case, view.scope, view.id, fields)
        _put(case, view.scope, "OPT_CONSTRAINT", cons, _own(case, view.scope, "OPT_CONSTRAINT"))

    def remove(self, case: Any, obj: ObjectView) -> None:
        obj.fields()
        cons = _need(case, obj.scope, "OPT_CONSTRAINT")
        i = obj.id
        _put(case, obj.scope, "OPT_CONSTRAINT", tuple(cons[:i]) + tuple(cons[i + 1:]), cons)


TYPES: dict[str, ObjectType] = {
    "FFDBox": FFDBoxType(),
    "DesignVariable": DesignVariableType(),
    "Objective": ObjectiveType(),
    "Constraint": ConstraintType(),
}


# ------------------------------------------------------------ schema fields
# Labels and units of the design keys for schema v1 ``fields`` (labels only;
# the record shapes are the codec records FFDBox, DesignVariable, Objective
# and Constraint of codecs/_common.py).
_LENGTH = {"dimension": "length", "si": "m", "us": "in"}   # mesh coordinates: with US units SU2 takes the grid in inches, and SU2_DEF does not rescale it (v8.6.0 CPhysicalGeometry.cpp:103-113)
_OPS = ["<", ">", "="]


_DEG = {"dimension": "angle", "si": "deg", "us": "deg"}
#: DV_VALUE per DV_KIND: (label, unit), from how v8.4 applies the value
#: (Common/src/grid_movement/CSurfaceMovement.cpp unless stated):
#: lengths - HICKS_HENNE 2847, SURFACE_BUMP 2932, TRANSLATION 3261,
#: HICKS_HENNE_CAMBER 3724, FFD_CONTROL_POINT(_2D) 1771/1911, FFD_GULL 2048,
#: FFD_CAMBER/THICKNESS(_2D) 2219-2395, FFD_TWIST 2492 (atan(value/RefLength)),
#: TRANSLATE_GRID CVolumetricMovement.cpp:1055; degrees - ROTATION 3207,
#: FFD_ROTATION 2596, FFD_CONTROL_SURFACE 2676, ROTATE_GRID
#: CVolumetricMovement.cpp:1106, ANGLE_OF_ATTACK / FFD_ANGLE_OF_ATTACK (an angle
#: of attack offset, CSolver.cpp:3464); factors - SCALE 3299, SCALE_GRID
#: CVolumetricMovement.cpp:1021; CST: a Kulfan coefficient. FFD_NACELLE mixes a
#: radial and an angular displacement: no single unit.
_DV_VALUE_UNITS: dict[str, tuple[str, dict | None]] = {
    **{k: ("Displacement", _LENGTH) for k in (
        "HICKS_HENNE", "SURFACE_BUMP", "TRANSLATION", "HICKS_HENNE_CAMBER",
        "FFD_CONTROL_POINT", "FFD_CONTROL_POINT_2D", "FFD_GULL", "FFD_CAMBER",
        "FFD_THICKNESS", "FFD_CAMBER_2D", "FFD_THICKNESS_2D", "TRANSLATE_GRID")},
    "FFD_TWIST": ("Twist (tip displacement)", _LENGTH),
    **{k: ("Rotation angle", _DEG) for k in (
        "ROTATION", "FFD_ROTATION", "FFD_CONTROL_SURFACE", "ROTATE_GRID")},
    "ANGLE_OF_ATTACK": ("Angle of attack change", _DEG),
    "FFD_ANGLE_OF_ATTACK": ("Angle of attack change", _DEG),
    "SCALE": ("Scale factor", None),
    "SCALE_GRID": ("Scale factor", None),
    "CST": ("Kulfan coefficient change", None),
}


def _dv_value_rule(table: Any = None) -> dict:
    """``label_when`` on DV_KIND for DV_VALUE (labels and units per kind)."""
    known = (set(table.get("DV_KIND").enum_values or ())
             if table is not None and table.has("DV_KIND") else set(_DV_VALUE_UNITS))
    rows = {k: v for k, v in _DV_VALUE_UNITS.items() if k in known}
    return {"key": "DV_KIND", "labels": {k: lab for k, (lab, _) in rows.items()},
            "units": {k: dict(u) if u else None for k, (_, u) in rows.items()}}


def _design_key_fields(table: Any = None) -> dict[str, list[dict]]:
    from ._design_tables import param_parts
    kinds = sorted(DV_PARAM_COUNT)
    py_kinds = sorted({py_kind(k) for k in kinds})
    corners = [{"name": f"c{i}_{a}", "label": f"Corner {i} {a.upper()}", "unit": dict(_LENGTH)}
               for i in range(1, 9) for a in "xyz"]

    def enum(name, label, key):
        d = {"name": name, "type": "enum", "label": label}
        if table is not None and table.has(key) and table.get(key).enum_values:
            d["allowed_values"] = list(table.get(key).enum_values)
        return d

    return {
        "FFD_DEFINITION": [
            {"name": "tag", "type": "string", "label": "Box tag"},
            {"name": "coords", "type": "float_list", "label": "Corner coordinates", "count": 24,
             "components": corners,
             "help": "x, y, z of the 8 corners in SU2's order; 2D: 4 corners with z = 0, then 12 zeros."}],
        "FFD_DEGREE": [
            {"name": "degree", "type": "int_list", "label": "Box degree", "count": 3,
             "components": [{"name": a, "label": f"Degree in {a}"} for a in "ijk"],
             "help": "Polynomial degree in i, j and k (2D: k = 0)."}],
        "DV_KIND": [enum("kind", "Design variable kind", "DV_KIND")],
        "DV_MARKER": [{"name": "markers", "type": "marker_ref", "label": "Deformed marker"}],
        "DV_PARAM": [
            {"name": "params", "type": "float_list", "label": "Parameters",
             "components_when": [{"key": "DV_KIND", "components": {
                 k: param_parts(k) for k in kinds}}]}],
        "DV_VALUE": [
            {"name": "value", "type": "float_list", "label": "Deformation value",
             "label_when": [_dv_value_rule(table)],
             "help": "One value per variable; FFD_CONTROL_POINT with direction (0, 0, 0) takes "
                     "three, FFD_CONTROL_POINT_2D with (0, 0) two (option_structure.inl "
                     "COptionDVValue). The unit follows DV_KIND: a length for bumps, "
                     "translations and FFD control points, degrees for rotations and the angle "
                     "of attack, a plain factor for scalings (v8.4 CSurfaceMovement.cpp and "
                     "CVolumetricMovement.cpp; the units rest on v8.4 code)."}],
        "DEFINITION_DV": [
            {"name": "kind", "type": "enum", "label": "Design variable kind",
             "allowed_values": py_kinds},
            {"name": "scale", "type": "float", "label": "Scale"},
            {"name": "markers", "type": "marker_ref", "label": "Deformed markers"},
            {"name": "params", "type": "float_list", "label": "Parameters",
             "components_when": [{"field": "kind", "components": {
                 k: param_parts(k) for k in py_kinds}}]}],
        "OBJECTIVE_FUNCTION": [enum("name", "Objective function", "OBJECTIVE_FUNCTION")],
        "OBJECTIVE_WEIGHT": [{"name": "weight", "type": "float", "label": "Objective weight"}],
        "OPT_OBJECTIVE": [
            {"name": "name", "type": "enum", "label": "Objective function"},
            {"name": "scale", "type": "float", "label": "Scale"},
            {"name": "op", "type": "enum", "label": "Penalty operator", "allowed_values": _OPS},
            {"name": "value", "type": "float", "label": "Penalty bound"}],
        "OPT_CONSTRAINT": [
            {"name": "name", "type": "enum", "label": "Constrained function"},
            {"name": "op", "type": "enum", "label": "Operator", "allowed_values": _OPS},
            {"name": "value", "type": "float", "label": "Bound"},
            {"name": "scale", "type": "float", "label": "Scale"}],
    }


def _fields_hook(type_keys: tuple):
    def key_fields(table: Any = None) -> dict[str, list[dict]]:
        return {k: v for k, v in _design_key_fields(table).items() if k in type_keys}
    return key_fields


for _t in TYPES.values():
    _t.key_fields = _fields_hook(tuple(_t.keys))

__all__ = ["TYPES", "SOLVER", "OPTIMIZER", "BOTH", "FFDBoxView", "DesignVariableView",
           "ObjectiveView", "ConstraintView", "box_layout", "box_orientation_ok",
           "mixed_kind_problem"]
