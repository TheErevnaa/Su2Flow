"""SU2 8.6.0 direct DG pressure recording hints for existing settings and preflight."""

_OUTPUTS = {"OUTPUT_FILES", "OUTPUT_WRT_FREQ", "VOLUME_OUTPUT", "WRT_RESTART_COMPACT"}
_FEM = {"FEM_EULER", "FEM_NAVIER_STOKES", "FEM_LES"}


def _value(case, scope, key):
    # Leave missing or undecodable fields to the generator's validation report.
    try:
        field = case.get(key, scope)
        if key == "VOLUME_OUTPUT" and not field.is_set:
            return None
        return field.value
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _tokens(case, scope, key):
    values = _value(case, scope, key)
    if isinstance(values, (list, tuple)) and all(isinstance(v, str) for v in values):
        return values
    return ()


def _direct_dg(case, scope):
    solver = _value(case, scope, "SOLVER")
    return (
        isinstance(solver, str)
        and solver in _FEM
        and _value(case, scope, "NUM_METHOD_FEM_FLOW") == "DG"
        and _value(case, scope, "MATH_PROBLEM") == "DIRECT"
    )


def guidance(case, scope, key):
    """Append to the existing label and editor tips without changing their values."""
    if key not in _OUTPUTS or not _direct_dg(case, scope):
        return ""
    if key == "OUTPUT_WRT_FREQ":
        return (
            "\nFor DG pressure spectra, write RESTART at regular physical time intervals. "
            "Use a frequency of 1 to save each step with a fixed time step."
        )
    return (
        "\nFor DG element pressure, include RESTART in Output Files, turn off Compact "
        "Restart Files (WRT_RESTART_COMPACT= NO) and include PRESSURE or PRIMITIVE "
        "in Fields in the Result Files. Keep COORDINATES and SOLUTION. "
        "Rerun to record pressure at each element corner."
    )


def warnings(case, scope):
    """Warn on explicit intent only. SU2 defaults to PRIMITIVE for ordinary volume files."""
    if not _direct_dg(case, scope):
        return []
    fields = _tokens(case, scope, "VOLUME_OUTPUT")
    request = next((k for k in ("PRESSURE", "PRIMITIVE") if k in fields), None)
    if not request or _value(case, scope, "WRT_RESTART_COMPACT") is not True:
        return []
    # COutput.cpp routes CSV through the same writer as RESTART_ASCII.
    files = _tokens(case, scope, "OUTPUT_FILES")
    compact = [k for k in files if k in ("RESTART", "RESTART_ASCII", "CSV")]
    if not compact:
        return []
    return [
        f"VOLUME_OUTPUT includes {request}, but compact restart files "
        f"({', '.join(compact)}) omit DG element pressure. To record pressure, "
        "turn off Compact Restart Files (WRT_RESTART_COMPACT= NO) and rerun. "
        "For a pressure spectrum, save RESTART at regular physical time intervals."
    ]
