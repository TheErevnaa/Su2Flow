"""Scale of the force coefficients of a run, and the coefficients from the wall values of its result.

SU2 8.6.0: RefForce is the dynamic pressure of the free stream times the reference area, in the scaled numbers of the
run (CEulerSolver.cpp 1452-1479, CIncEulerSolver.cpp 1011-1037, CNEMOEulerSolver.cpp 1395-1405). A force in real units
is coefficient x RefForce x pressure reference. A wall vertex adds -Pressure_Coefficient x normal into the fluid
+ Skin_Friction_Coefficient, times its area / REF_AREA (CFVMFlowSolverBase.inl 2237-2264 and 2613-2660).
"""
import math

import numpy as np

UNITS = {('SI', True): ('N', 'N·m', 'W'), ('SI', False): ('N/m', 'N·m/m', 'W/m'),
         ('US', True): ('lbf', 'lbf·ft', 'ft·lbf/s'), ('US', False): ('lbf/ft', 'lbf·ft/ft', 'ft·lbf/(s·ft)')}

WALLS = ('MARKER_EULER', 'MARKER_HEATFLUX', 'MARKER_ISOTHERMAL', 'MARKER_HEATTRANSFER', 'MARKER_SMOLUCHOWSKI_MAXWELL',
         'MARKER_CHT_INTERFACE')


def flag(value):
    return str(value).upper() in ('TRUE', 'YES', '1')


def walls(case, zone):
    """The walls of a run that monitors no boundary, in the order of the mesh."""
    named = set()
    for key in WALLS:
        for row in case.get(key).value or ():
            named.add(str(getattr(row, 'marker', row)))
    return tuple(name for name in zone.marker_names() if name in named)


def units(case, dimension):
    """(force, moment, power). A rotation symmetric result covers the full turn."""
    whole = dimension == 3 or flag(case.get('AXISYMMETRIC').value)
    return UNITS['US' if case.get('SYSTEM_MEASUREMENTS').value == 'US' else 'SI', whole]


def length(case):
    """Reference length in the unit of the mesh. SU2 reads inches in US units."""
    return float(case.get('REF_LENGTH').value) / (12. if case.get('SYSTEM_MEASUREMENTS').value == 'US' else 1.)


def area(case, dimension):
    value = float(case.get('REF_AREA').value)
    if not 0 < value < math.inf:
        raise ValueError('The solver works out the reference area from the mesh. Enter a reference area to get it here.')
    if case.get('SYSTEM_MEASUREMENTS').value != 'US':
        return value
    return value / (12. if dimension == 2 and not flag(case.get('AXISYMMETRIC').value) else 144.)


def pressure_scale(run, dimension):
    """Real pressure per stored one, or None when the reference of the run is not known."""
    from .run_references import references
    from .run_units import Run, RunCase
    density, velocity, _ = references(Run(run.path, run.path, run.config, RunCase(run.case)), dimension)
    return None if None in (density, velocity) else density * velocity**2


def worked_out(case, dimension):
    """RefForce from the settings of the run, for a history that does not hold it."""
    from .motion_inputs import moves
    from .plot_reference import reference
    if case.get('GRID_MOVEMENT').value not in ('NONE', '') or moves(case):
        raise ValueError('The speed of the moving mesh sets it. It is written by the next run.')
    return reference(case, dimension).dynamic * area(case, dimension)


def wall_loads(window, run, blocks, selected, center):
    """3 x 6 coefficients (total, pressure, friction; Fx Fy Fz Mx My Mz) of the chosen walls, and what is missing."""
    from . import quantity_flux as flux
    scale, zone = area(run.case, run.dimension), window.su2_geometry[1].zones[0]
    grid = next(iter(blocks.values()))['internalMesh'].dataSet
    viscous = 'EULER' not in str(run.case.get('SOLVER').value)
    parts, note = np.zeros((2, 6)), ''
    for name in selected:
        marker = next(m for m in zone.markers if m.name == name)
        ids, size, normal = flux._normals(grid, zone, marker, flag(run.case.get('AXISYMMETRIC').value))
        pressure = flux._values(grid, 'Pressure_Coefficient', ids, (1,))
        if pressure is None:
            raise ValueError('The loaded result has no pressure coefficient on the walls.')
        friction = flux._values(grid, 'Skin_Friction_Coefficient', ids, (2, 3)) if viscous else None
        if viscous and friction is None:
            note = 'The result has no skin friction coefficient, so the friction is missing from the forces.'
        arm = np.array([grid.GetPoint(int(i)) for i in ids]) - center
        for row, load in enumerate((-pressure[:, None] * normal, friction)):
            if load is not None:
                force = np.zeros((len(ids), 3))
                force[:, :load.shape[1]] = load
                force *= size[:, None] / scale
                parts[row, :3] += force.sum(axis=0)
                parts[row, 3:] += np.cross(arm, force).sum(axis=0) / run.length
    if run.dimension == 2:
        parts[:, 2:5] = 0
    return np.vstack((parts.sum(axis=0), parts)), note
