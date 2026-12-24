"""Tables of the design objects (P5b): parameter names per DV kind and
the C++/Python kind-name pairs.

Parameter names: the ``DV_PARAM`` list of ``config_template.cfg`` of SU2
v8.6.0 and the ``DV_PARAM`` description in ``CConfig.cpp`` (the kinds they
document). The arity of every kind is ``codecs._dv.DV_PARAM_COUNT``
(``COptionDVParam``); a kind the sources do not document gets ``p1 .. pN``.

Standard library only; no Qt.
"""
from __future__ import annotations

from ..codecs._dv import DV_PARAM_COUNT, PY_DV_MAP

# config_template.cfg (v8.6.0), "Parameters of the shape deformation".
PARAM_NAMES: dict[str, tuple[str, ...]] = {
    "TRANSLATE_GRID": ("x_disp", "y_disp", "z_disp"),
    "ROTATE_GRID": ("x_orig", "y_orig", "z_orig", "x_end", "y_end", "z_end"),
    "FFD_CONTROL_POINT": ("ffd_tag", "i_ind", "j_ind", "k_ind", "x_disp", "y_disp", "z_disp"),
    "FFD_NACELLE": ("ffd_tag", "rho_ind", "theta_ind", "phi_ind", "rho_disp", "phi_disp"),
    "FFD_GULL": ("ffd_tag", "j_ind"),
    "FFD_ANGLE_OF_ATTACK": ("ffd_tag", "scale"),
    "FFD_CAMBER": ("ffd_tag", "i_ind", "j_ind"),
    "FFD_THICKNESS": ("ffd_tag", "i_ind", "j_ind"),
    "FFD_TWIST": ("ffd_tag", "j_ind", "x_orig", "y_orig", "z_orig", "x_end", "y_end", "z_end"),
    "FFD_CONTROL_POINT_2D": ("ffd_tag", "i_ind", "j_ind", "x_disp", "y_disp"),
    "FFD_CAMBER_2D": ("ffd_tag", "i_ind"),
    "FFD_THICKNESS_2D": ("ffd_tag", "i_ind"),
    "HICKS_HENNE": ("surface", "x_loc"),
    "SURFACE_BUMP": ("x_start", "x_end", "x_loc"),
    "ANGLE_OF_ATTACK": ("scale",),
    # CConfig.cpp (v8.6.0) 2587-2607, the DV_PARAM description; counts as in
    # COptionDVParam (option_structure.inl 556-658). config_template.cfg
    # 2796/2801 calls the ROTATION and FFD_ROTATION axis points x_Axis..z_Turn.
    "HICKS_HENNE_CAMBER": ("x_loc",),
    "CST": ("surface", "kulfan_index", "n_kulfan"),
    "NACA_4DIGITS": ("digit_1", "digit_2", "digits_3_4"),
    "PARABOLIC": ("center", "thickness"),
    "TRANSLATION": ("x_disp", "y_disp", "z_disp"),
    "ROTATION": ("x_orig", "y_orig", "z_orig", "x_end", "y_end", "z_end"),
    "FFD_ROTATION": ("ffd_tag", "x_orig", "y_orig", "z_orig", "x_end", "y_end", "z_end"),
    "FFD_CONTROL_SURFACE": ("ffd_tag", "x_orig", "y_orig", "z_orig", "x_end", "y_end", "z_end"),
    # AIRFOIL and ELECTRIC_FIELD (2 parameters each) keep p1, p2: SU2 reads
    # and ignores them (see KIND_PARAM_LABELS).
    # template: "FFD_SETTING ( 1.0 )"; SU2's tutorials write the box tag,
    # which SU2's Python scripts read. The solver takes no parameter.
    "FFD_SETTING": ("ffd_tag",),
}

# DV kind names that differ between the C++ map (Param_Map, DV_KIND) and
# SU2's Python map (get_dvMap, DEFINITION_DV); the others are the same.
CPP_TO_PY_KIND: dict[str, str] = {
    "ELECTRIC_FIELD": "DV_EFIELD",
    "YOUNG_MODULUS": "DV_YOUNG",
    "POISSON_RATIO": "DV_POISSON",
    "STRUCTURAL_DENSITY": "DV_RHO",
    "DEAD_WEIGHT": "DV_RHO_DL",
}
PY_TO_CPP_KIND: dict[str, str] = {v: k for k, v in CPP_TO_PY_KIND.items()}

PY_KINDS = frozenset(PY_DV_MAP.values())
CPP_KINDS = frozenset(DV_PARAM_COUNT)


def py_kind(cpp_kind: str) -> str:
    """The DEFINITION_DV kind name of a DV_KIND name."""
    return CPP_TO_PY_KIND.get(cpp_kind, cpp_kind)


def cpp_kind(python_kind: str) -> str:
    """The DV_KIND name of a DEFINITION_DV kind name."""
    return PY_TO_CPP_KIND.get(python_kind, python_kind)


def param_names(kind: str, n: int | None = None) -> tuple[str, ...]:
    """Names of the parameters of a kind (C++ or Python name). ``n`` is
    the number of parameters actually given; missing names are ``pK``."""
    names = PARAM_NAMES.get(cpp_kind(kind))
    if names is None:
        count = DV_PARAM_COUNT.get(cpp_kind(kind), 0)
        names = tuple(f"p{k + 1}" for k in range(count))
    if n is not None and n > len(names):
        names = names + tuple(f"p{k + 1}" for k in range(len(names), n))
    return names


#: Display labels of the parameter names (config_template.cfg, "Parameters
#: of the shape deformation", and the CConfig.cpp DV_PARAM description).
_LEN = {"dimension": "length", "si": "m", "us": "in"}   # mesh coordinates: with US units SU2 takes the grid in inches, and SU2_DEF does not rescale it (v8.6.0 CPhysicalGeometry.cpp:103-113)
PARAM_LABELS: dict[str, tuple[str, dict | None]] = {
    "x_disp": ("Displacement X", _LEN), "y_disp": ("Displacement Y", _LEN),
    "z_disp": ("Displacement Z", _LEN),
    "x_orig": ("Axis start point X", _LEN), "y_orig": ("Axis start point Y", _LEN),
    "z_orig": ("Axis start point Z", _LEN),
    "x_end": ("Axis end point X", _LEN), "y_end": ("Axis end point Y", _LEN),
    "z_end": ("Axis end point Z", _LEN),
    "ffd_tag": ("FFD box tag", None),
    "i_ind": ("Control point index i", None), "j_ind": ("Control point index j", None),
    "k_ind": ("Control point index k", None),
    "rho_ind": ("Control point index rho", None), "theta_ind": ("Control point index theta", None),
    "phi_ind": ("Control point index phi", None),
    "rho_disp": ("Radial displacement", None), "phi_disp": ("Angular displacement", None),
    "scale": ("Scale", None),
    "surface": ("Surface (0 lower, 1 upper)", None),
    "x_loc": ("Bump location x", None),
    "x_start": ("Bump start x", _LEN),
    "kulfan_index": ("Kulfan coefficient index", None),
    "n_kulfan": ("Number of Kulfan coefficients", None),
    "digit_1": ("First digit (maximum camber)", None),
    "digit_2": ("Second digit (camber position)", None),
    "digits_3_4": ("Last two digits (thickness)", None),
    "center": ("Centre", None), "thickness": ("Thickness", None),
}
#: Labels that differ for one kind (SURFACE_BUMP: start, end and peak x of the bump).
KIND_PARAM_LABELS: dict[tuple[str, str], tuple[str, dict | None]] = {
    ("SURFACE_BUMP", "x_end"): ("Bump end x", _LEN),
    ("SURFACE_BUMP", "x_loc"): ("Bump peak x", _LEN),
    # AIRFOIL and ELECTRIC_FIELD: COptionDVParam reads two numbers
    # (option_structure.inl 602-603, 635-636) that no code uses. AIRFOIL:
    # CSurfaceMovement::SetAirfoil (v8.4 CSurfaceMovement.cpp:3899-4172) asks
    # for the airfoil file on standard input (line 3933) and reads no DV_PARAM;
    # DV_EFIELD appears only in the kind map (v8.4 option_structure.hpp:2326,
    # 2363), never in solver code; the electric field is a structural design
    # variable through DESIGN_VARIABLE_FEA (D_EFIELD, CFEASolver.cpp:2762).
    ("AIRFOIL", "p1"): ("Not used by SU2 (write 0)", None),
    ("AIRFOIL", "p2"): ("Not used by SU2 (write 0)", None),
    ("ELECTRIC_FIELD", "p1"): ("Not used by SU2 (write 0)", None),
    ("ELECTRIC_FIELD", "p2"): ("Not used by SU2 (write 0)", None),
}


def param_parts(kind: str) -> list[dict]:
    """``{name, label, unit}`` of every parameter of a kind (labels only; an
    undocumented parameter pK is 'Parameter K')."""
    ck = cpp_kind(kind)
    out = []
    for n in param_names(kind):
        lab, unit = KIND_PARAM_LABELS.get((ck, n)) or PARAM_LABELS.get(n) or (
            f"Parameter {n[1:]}" if n[:1] == "p" and n[1:].isdigit() else n, None)
        out.append({"name": n, "label": lab, "unit": dict(unit) if unit else None})
    return out


__all__ = ["PARAM_NAMES", "CPP_TO_PY_KIND", "PY_TO_CPP_KIND", "PY_KINDS", "CPP_KINDS",
           "PARAM_LABELS", "KIND_PARAM_LABELS", "py_kind", "cpp_kind", "param_names",
           "param_parts"]
