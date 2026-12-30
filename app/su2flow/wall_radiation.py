"""Radiation of a wall in the boundary window, in the window Radiation, in the API and in the check before a run.

SU2 8.6.0 takes the emissivity 0 for a boundary without a value (CConfig.cpp 10425-10430). The P1 solver reads it at every
boundary with a condition of its own. It has none for MARKER_HEATTRANSFER: CRadP1Solver has no BC_HeatTransfer_Wall and the
one of CSolver.hpp is empty.
"""
EMISSIVITY, CONVECTION, KIND = 'MARKER_EMISSIVITY', 'MARKER_HEATTRANSFER', 'heattransfer_wall'
EMPTY = 'Without a value the solver uses 0, and the wall reflects all radiation.'
UNUSED = 'The solver does not use an emissivity on a wall with convection.'


def convective(case, scope):
    return {str(getattr(row, 'marker', '')) for row in case.get(CONVECTION, scope).value or ()}


def emissivity(case, scope, marker):
    """The stored number as text, or ''."""
    row = next((r for r in case.get(EMISSIVITY, scope).value or () if str(r.marker) == marker), None)
    return f'{float(str(getattr(row.values[0], "text", row.values[0]))):.12g}' if row is not None and row.values else ''


def note(case, scope, marker):
    """The text in place of the box on a wall with convection."""
    held = emissivity(case, scope, marker)
    return UNUSED+(f' The stored value {held} has no effect. It stays in the case.' if held else '')


def refuse(case, scope, marker, value, convection):
    """A new emissivity for a wall that does not use it."""
    if convection and (held := emissivity(case, scope, marker)) != f'{float(value):.12g}':
        raise ValueError(f'{marker}: {UNUSED}'+(f' The stored value {held} has no effect either.' if held else ''))
