"""Wall heat transfer coefficient from SU2 8.6.0 output and an entered reference temperature.

h = Heat_Flux / (T_reference - T_wall). CFVMFlowSolverBase.inl 2546-2658 writes
Heat_Flux as k*(T_fluid - T_wall)/distance, positive into the wall, and negates a
prescribed flux to match. For an isothermal marker that formula uses the configured
wall temperature (line 2552), while the compressible solver imposes it weakly, so
the Temperature written at the wall node differs. Use the configured value there.
"""
import math

import numpy as np

from .operating import energy

UNIT = 'W/(m²·K)'
OPTION = 'referenceTemperature'
FIELD = 'Heat_Transfer_Coefficient'
MISSING = 'Enter the reference temperature in K. The solver does not define one for this report.'


def reference(options):
    raw = options.get(OPTION)
    if raw in (None, ''):
        raise ValueError(MISSING)
    try:
        value = math.nan if isinstance(raw, bool) else float(raw)
    except (TypeError, ValueError):
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise ValueError('The reference temperature must be a positive number in K.')
    return value


def walls(frame):
    """(point IDs, heat flux, wall temperature, {marker: positions}) on a verified run."""
    from .quantity_flow_units import verified_case
    from .quantity_collateral import wall_markers
    case = verified_case(frame.window)
    if case is None:
        raise ValueError('Load the matching steady, dimensional SI run to verify heat flux and temperature units.')

    def get(key):
        return case.get(key).value
    if get('SOLVER').startswith('INC_') and not energy(case)[0]:
        raise ValueError('Use incompressible results with the energy equation enabled.')
    if get('WEAKLY_COUPLED_HEAT_EQUATION'):
        raise ValueError('The separate heat solver uses another wall heat-flux sign.')
    if get('MARKER_PYTHON_CUSTOM') or get('MARKER_WALL_FUNCTIONS'):
        raise ValueError('Externally set walls and wall functions need separate verification.')
    ids = frame.wall_ids
    flux = frame.field('wallHeatFlux').values
    temperature = frame.array('Temperature')[ids].copy()
    fixed = {row.marker: float(row.values[0]) for row in get('MARKER_ISOTHERMAL') or ()}
    names = wall_markers(case)
    groups = {}
    for marker in frame.window.su2_geometry[1].zones[0].markers:
        if marker.name in names:
            nodes = sorted({i for face in marker.cells for i in face[1:]})
            groups[marker.name] = np.searchsorted(ids, nodes)
            if marker.name in fixed:
                temperature[groups[marker.name]] = fixed[marker.name]
    if not np.isfinite(temperature).all() or np.any(temperature <= 0):
        raise ValueError('Check the absolute wall temperature.')
    return ids, flux, temperature, groups


def coefficient(frame, value):
    from .quantity_collateral import Field
    ids, flux, temperature, groups = walls(frame)
    delta = value - temperature
    for name, rows in groups.items():
        part = delta[rows]
        if np.any(np.abs(part) <= 1e-9*value) or part.min() < 0 < part.max():
            raise ValueError(f'The wall temperature of {name} reaches the reference temperature, '
                             'so the coefficient is undefined there. Enter another reference.')
    return Field(FIELD, ids, flux/delta,
                 f'Heat_Flux / ({value:.9g} K − wall temperature). Isothermal walls use the configured temperature, '
                 'other walls the Temperature output.')
