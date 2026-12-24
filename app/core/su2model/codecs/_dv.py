"""Design-variable facts shared by the DV codecs and the cross-key rules.

Read from SU2 v8.6.0: ``COptionDVParam`` / ``COptionDVValue`` in
``Common/include/option_structure.inl`` (C++ names, ``Param_Map``) and
``get_dvMap`` in ``SU2/io/tools.py`` (Python names and ids, used by
``DEFINITION_DV``).

Standard library only; no Qt.
"""
from __future__ import annotations

# Number of DV_PARAM entries per DV_KIND (C++ ``Param_Map`` names).
DV_PARAM_COUNT: dict[str, int] = {
    "NO_DEFORMATION": 0, "FFD_SETTING": 0, "SCALE": 0, "SURFACE_FILE": 0,
    "YOUNG_MODULUS": 0, "POISSON_RATIO": 0, "STRUCTURAL_DENSITY": 0, "DEAD_WEIGHT": 0,
    "SCALE_GRID": 0,
    "HICKS_HENNE_CAMBER": 1, "ANGLE_OF_ATTACK": 1,
    "FFD_CAMBER_2D": 2, "FFD_THICKNESS_2D": 2, "HICKS_HENNE": 2, "PARABOLIC": 2, "AIRFOIL": 2,
    "FFD_GULL": 2, "FFD_ANGLE_OF_ATTACK": 2, "ELECTRIC_FIELD": 2,
    "SURFACE_BUMP": 3, "CST": 3, "TRANSLATION": 3, "NACA_4DIGITS": 3, "FFD_CAMBER": 3,
    "FFD_THICKNESS": 3, "TRANSLATE_GRID": 3,
    "FFD_CONTROL_POINT_2D": 5,
    "ROTATION": 6, "FFD_NACELLE": 6, "ROTATE_GRID": 6,
    "FFD_CONTROL_POINT": 7, "FFD_ROTATION": 7, "FFD_CONTROL_SURFACE": 7,
    "FFD_TWIST": 8,
}

# Kinds whose first DV_PARAM entry is a tag (an FFD box name), C++ side.
DV_TAG_KINDS = frozenset({
    "NO_DEFORMATION", "FFD_SETTING", "FFD_ANGLE_OF_ATTACK", "FFD_CONTROL_POINT_2D",
    "FFD_CAMBER_2D", "FFD_THICKNESS_2D", "FFD_CONTROL_POINT", "FFD_NACELLE", "FFD_GULL",
    "FFD_TWIST", "FFD_ROTATION", "FFD_CONTROL_SURFACE", "FFD_CAMBER", "FFD_THICKNESS",
})

# Kinds whose first parameter SU2's Python reader treats as an FFD tag
# (``DV_PARAM`` and ``DEFINITION_DV`` branches of ``SU2/io/config.py``).
PY_FFD_KINDS = frozenset({
    "FFD_SETTING", "FFD_ANGLE_OF_ATTACK", "FFD_CONTROL_POINT", "FFD_NACELLE", "FFD_GULL",
    "FFD_TWIST", "FFD_TWIST_ANGLE", "FFD_ROTATION", "FFD_CAMBER", "FFD_THICKNESS",
    "FFD_CONTROL_POINT_2D", "FFD_CAMBER_2D", "FFD_THICKNESS_2D",
})

# ``get_dvMap`` of SU2/io/tools.py: DEFINITION_DV kind id -> Python kind name.
PY_DV_MAP: dict[int, str] = {
    0: "NO_DEFORMATION", 1: "TRANSLATION", 2: "ROTATION", 3: "SCALE",
    10: "FFD_SETTING", 11: "FFD_CONTROL_POINT", 12: "FFD_NACELLE", 13: "FFD_GULL",
    14: "FFD_CAMBER", 15: "FFD_TWIST", 16: "FFD_THICKNESS", 18: "FFD_ROTATION",
    19: "FFD_CONTROL_POINT_2D", 20: "FFD_CAMBER_2D", 21: "FFD_THICKNESS_2D",
    23: "FFD_CONTROL_SURFACE", 24: "FFD_ANGLE_OF_ATTACK",
    30: "HICKS_HENNE", 31: "PARABOLIC", 32: "NACA_4DIGITS", 33: "AIRFOIL", 34: "CST",
    35: "SURFACE_BUMP", 36: "SURFACE_FILE", 37: "HICKS_HENNE_CAMBER",
    40: "DV_EFIELD", 41: "DV_YOUNG", 42: "DV_POISSON", 43: "DV_RHO", 44: "DV_RHO_DL",
    50: "TRANSLATE_GRID", 51: "ROTATE_GRID", 52: "SCALE_GRID",
    101: "ANGLE_OF_ATTACK",
}
PY_DV_ID: dict[str, int] = {name: i for i, name in PY_DV_MAP.items()}


def _is_zero(x) -> bool:
    try:
        return float(x) == 0.0
    except (TypeError, ValueError):
        return False


def dv_value_count(kind: str, params) -> int:
    """DV_VALUE entries one design variable takes (``COptionDVValue``):
    FFD_CONTROL_POINT takes 3 when params[4..6] are all 0, FFD_CONTROL_POINT_2D
    takes 2 when params[3..4] are both 0, every other kind takes 1."""
    p = tuple(params)
    if kind == "FFD_CONTROL_POINT" and len(p) >= 7 and all(_is_zero(v) for v in p[4:7]):
        return 3
    if kind == "FFD_CONTROL_POINT_2D" and len(p) >= 5 and all(_is_zero(v) for v in p[3:5]):
        return 2
    return 1
