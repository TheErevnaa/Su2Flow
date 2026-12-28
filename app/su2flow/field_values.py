"""Restore JSON field values to SU2 8.6 record types before Case.set.

Only the registered codec decides the record class. Validation, serialization
and all cross-field checks remain the generator's responsibility.
"""

from core.su2model.codecs._common import (
    Constraint,
    DesignVariable,
    FFDBox,
    MarkerKindRecord,
    MarkerRecord,
    Objective,
    WallSpeciesRecord,
)
from core.su2model.codecs.scalar import PYTHON_SCALAR_TYPES

_RECORDS = {
    "FFD_DEFINITION": FFDBox,
    "DEFINITION_DV": DesignVariable,
    "OPT_CONSTRAINT": Constraint,
    "OPT_OBJECTIVE": Objective,
    "MARKER_WALL_SPECIES": WallSpeciesRecord,
}


def _tuples(value):
    if isinstance(value, (tuple, list)):
        return tuple(_tuples(x) for x in value)
    return value


def _record(spec, cls, item):
    if not isinstance(item, dict):
        return item
    try:
        result = cls(**{key: _tuples(value) for key, value in item.items()})
    except TypeError as exc:
        raise ValueError(f"{spec.name}: invalid {cls.__name__} fields. {exc}") from exc
    # The upstream encoder omits these values when they do not apply.
    # Reject contradictory JSON rather than losing part of a requested edit.
    if (
        cls is MarkerRecord
        and spec.value_type not in ("periodic", "actdisk")
        and result.partner is not None
    ):
        raise ValueError(f"{spec.name}: this boundary does not take a partner")
    if cls is Objective and result.op is None and result.value is not None:
        raise ValueError(f"{spec.name}: an objective target requires an operator")
    return result


# SU2's own files write YES and NO.
_YES_NO = {"YES": True, "NO": False, "TRUE": True, "FALSE": False}


def _yes_no(case, key, text):
    """The boolean for a yes/no option written as text. Anything else is returned unchanged and checked as before."""
    name = key.upper()
    if not case.table.has(name) or (case.table.get(name).value_type != "bool"
                                    and PYTHON_SCALAR_TYPES.get(name) != "yesno"):
        return text
    return _YES_NO.get(text.strip().upper(), text)


def field_value(case, key, value):
    """Accept fields.get JSON output and leave native typed inputs unchanged."""
    if isinstance(value, str):
        return _yes_no(case, key, value)
    if not isinstance(value, (dict, list, tuple)):
        return value
    name = key.upper()
    if not case.table.has(name):
        return value
    spec = case.table.get(name)
    cls = _RECORDS.get(name)
    if cls is None:
        cls = {
            "marker_stride": MarkerRecord,
            "marker_enum_values": MarkerKindRecord,
        }.get(spec.codec)
    if cls is None:
        return value
    if isinstance(value, dict):
        return _record(spec, cls, value)
    return tuple(_record(spec, cls, row) for row in value)


# SU2 8.6.0 COptionConvect and CDriver. See verification/field-writes/hidden.csv.
# Match only reviewed spellings. A future method must never be silently folded
# into the current scheme merely because the navigation schema hides it.
_SCALAR_KEYS = frozenset(
    {
        "CONV_NUM_METHOD_TURB",
        "CONV_NUM_METHOD_SPECIES",
        "CONV_NUM_METHOD_HEAT",
        "CONV_NUM_METHOD_ADJTURB",
    }
)
_UPWIND_ALIASES = frozenset(
    {
        "ROE",
        "TURKEL_PREC",
        "AUSM",
        "AUSMPLUSUP",
        "AUSMPLUSUP2",
        "AUSMPLUSM",
        "SLAU",
        "HLLC",
        "SW",
        "MSW",
        "CONVECTIVE_TEMPLATE",
        "L2ROE",
        "LMROE",
        "SLAU2",
        "FDS",
        "UDS",
    }
)


def displayed_scheme(key, value):
    """Return the effective scalar scheme without touching the file value."""
    if key in _SCALAR_KEYS and isinstance(value, str):
        if value in _UPWIND_ALIASES or (
            value == "BOUNDED_SCALAR"
            and key in ("CONV_NUM_METHOD_HEAT", "CONV_NUM_METHOD_ADJTURB")
        ):
            return "SCALAR_UPWIND"
    return value
