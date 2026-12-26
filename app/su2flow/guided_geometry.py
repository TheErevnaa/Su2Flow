"""Visibility of empty rows only. Keep the SU2 document and API independent."""

_BODY = ("GEO_DESCRIPTION", ("AIRFOIL", "WING", "FUSELAGE", "NACELLE"))
_METHOD = ("DEFORM_KIND", ("ELASTIC", "RBF"))
_RULES = {
    "GEO_NACELLE_LOCATION": (_BODY, "NACELLE"),
    "GEO_WATERLINE_LOCATION": (_BODY, "FUSELAGE"),
    "MARKER_DEFORM_MESH_INTERNAL": (_METHOD, "RBF"),
}
_TWO_DIMENSIONS = " In 2D, the solver uses AIRFOIL regardless of the saved body selection."
GUIDANCE = {
    "GEO_NACELLE_LOCATION": (
        "The solver uses this location for NACELLE. Enter highlight coordinates X, Y, Z in the unit of the mesh "
        "(m in SI, in for US), then tilt and toe angles in degrees." + _TWO_DIMENSIONS
    ),
    "GEO_WATERLINE_LOCATION": (
        "The solver uses this Z coordinate for FUSELAGE waterline width, in the unit of the mesh (m in SI, in for US)." + _TWO_DIMENSIONS
    ),
    "MARKER_DEFORM_MESH_INTERNAL": (
        "The solver uses these internal boundaries for radial basis function "
        "mesh deformation (DEFORM_KIND = RBF)."
    ),
}


def show_row(case, scope, key, pending):
    from .generator_overlay import IDLE
    if key in IDLE:         # the file keeps a setting that the solver ignores
        return False
    if key not in _RULES or (scope, key) in pending or case.is_set(key, scope):
        return True
    (selector, known), required = _RULES[key]

    def relevant(target):
        if (target, selector) in pending:
            return True
        if target != "master" and ("master", selector) in pending and selector not in case.keys(target):
            return True
        parent = case.get(selector, target)
        return (parent.read_only or bool(parent.diagnostics) or parent.value not in known
                or parent.value == required)

    if relevant(scope):
        return True
    # An eligible zone may inherit its value from an otherwise inactive master.
    return scope == "master" and any(
        key not in case.keys(zone) and relevant(zone) for zone in case.zone_scopes()
    )
