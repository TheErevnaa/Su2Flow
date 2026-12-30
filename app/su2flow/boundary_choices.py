"""The names of the boundary conditions on the screen, and the choices that are one SU2 condition with a fixed value.

SU2 8.6.0 has no word for a no-slip wall. A viscous solver stops the flow at every MARKER_HEATFLUX, MARKER_ISOTHERMAL and
MARKER_HEATTRANSFER (CNSSolver.cpp 548 and 766, CIncNSSolver.cpp 548 and 706). MARKER_EULER lets it slip.
The generator keeps its own names. Only the window, its messages and the labels of the API use these.
"""
from collections import namedtuple
from dataclasses import replace

from core.su2model.objects.boundary import KINDS as GENERATOR_KINDS

LABELS = dict(euler_wall='Slip wall (Euler)', heatflux_wall='No-slip wall (heat flux)',
              isothermal_wall='No-slip wall (temperature)', heattransfer_wall='No-slip wall (convection)',
              smoluchowski_maxwell='Slip wall, rarefied gas (Smoluchowski/Maxwell)',
              riemann='Inlet or outlet (Riemann)', giles='Turbomachine in/outlet (Giles)',
              engine_inflow='Engine inflow (fan face)', engine_exhaust='Engine exhaust (nozzle)',
              nearfield='Near-field pressure surface',
              internal='Internal surface', custom='Verification case (custom)')
#: A solid has no flow, so its walls have no slip.
SOLID = dict(heatflux_wall='Heat flux', isothermal_wall='Fixed temperature', heattransfer_wall='Convection')
SOLID_SOLVERS = ('HEAT_EQUATION', 'ELASTICITY')

KINDS = tuple(replace(kind, label=LABELS.get(kind.name, kind.label)) for kind in GENERATOR_KINDS)
KIND_BY_NAME = {kind.name: kind for kind in KINDS}
KIND_BY_KEY = {kind.key: kind for kind in KINDS}

#: A choice that writes the condition ``kind`` with ``values`` in SU2 order and asks for no numbers.
Fixed = namedtuple('Fixed', 'name kind values label solid')
FIXED = {f.name: f for f in (Fixed('adiabatic_wall', 'heatflux_wall', ('0',), 'No-slip wall (adiabatic)', 'Insulated'),)}


def solid(session, scope):
    return session.case.get('SOLVER', scope).value in SOLID_SOLVERS


def real(name):
    """The SU2 condition behind a choice."""
    return FIXED[name].kind if name in FIXED else name


def label(session, scope, name):
    """The name of a choice in this zone."""
    inside = solid(session, scope)
    if name in FIXED:
        return FIXED[name].solid if inside else FIXED[name].label
    if inside and name in SOLID:
        return SOLID[name]
    return KIND_BY_NAME[name].label if name in KIND_BY_NAME else str(name).replace('_', ' ').capitalize()


def choice_of(session, scope, marker, values):
    """The choice that a stored condition is. ``values`` come from boundary_form.condition."""
    kind = (values or {}).get('kind')
    if kind != 'heatflux_wall':
        return kind
    try:
        zero = float(values.get('heat_flux')) == 0
    except (TypeError, ValueError):
        return kind
    # A program or a formula can give this wall another flux during the run.
    driven = marker in map(str, session.case.get('MARKER_PYTHON_CUSTOM', scope).value or ())
    return 'adiabatic_wall' if zero and not driven else kind
