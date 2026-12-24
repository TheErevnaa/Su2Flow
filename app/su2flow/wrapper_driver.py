"""Portable driver for SU2 8.6.0 wrapper formulas. Direct runs, restarts and adjoint replay, serial or MPI."""
import csv
import json
import math
from pathlib import Path
import sys

if __package__:
    from .thermal_driver import expression, first_step, number, open_driver, rank_count, settings, records as thermal_records
else:
    # The launcher checks both files. Do not add the case directory to sys.path.
    import importlib.util
    spec = importlib.util.spec_from_file_location('thermal_driver', Path(__file__).with_name('thermal_driver.py'))
    arithmetic = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(arithmetic)
    expression, number, thermal_records = arithmetic.expression, arithmetic.number, arithmetic.records
    first_step, open_driver = arithmetic.first_step, arithmetic.open_driver
    rank_count, settings = arithmetic.rank_count, arithmetic.settings

PREFIX = '% SU2Flow.wrapper.v1 '
# kind: (component labels or None for one per species, unit)
KINDS = {
    'TEMPERATURE': (('Temperature',), 'K'),
    'HEAT_FLUX': (('Normal heat flux',), 'W/m²'),
    'SCALAR': (None, 'mass fraction, or kg/(m² s) for a flux'),
    'DISPLACEMENT': (('X displacement', 'Y displacement', 'Z displacement'), 'm'),
    'FEA_LOAD': (('X force', 'Y force', 'Z force'), 'N per node'),
    'SOURCE_HEAT': (('Heat source',), 'W/m³'),
    'SOURCE_SPECIES': (None, 'kg/(m³ s)'),
    'SOURCE_MOMENTUM': (('X force density', 'Y force density', 'Z force density'), 'N/m³'),
    'FARFIELD_ANGLE': (('Angle of attack', 'Sideslip angle'), '°'),
    'FRAME_TRANSLATION': (('X velocity', 'Y velocity', 'Z velocity'), 'm/s'),
    'FRAME_ROTATION': (('X rotation rate', 'Y rotation rate', 'Z rotation rate'), 'rad/s'),
    'MARKER_TRANSLATION': (('X velocity', 'Y velocity', 'Z velocity'), 'm/s'),
    'MARKER_ROTATION': (('X rotation rate', 'Y rotation rate', 'Z rotation rate'), 'rad/s'),
    'HEAT_SOURCE_POSITION': (('Rotation about Z (°)', 'Center X (m)', 'Center Y (m)', 'Center Z (m)'), '° and m'),
}
DOMAIN = 'Domain'
# One value for the whole domain or marker at each time step, so these formulas use t only.
MOTION = ('FRAME_TRANSLATION', 'FRAME_ROTATION', 'MARKER_TRANSLATION', 'MARKER_ROTATION')
TIME_ONLY = (*MOTION, 'FARFIELD_ANGLE', 'HEAT_SOURCE_POSITION')
# Components that a 2D mesh cannot use.
ZERO_2D = {'DISPLACEMENT': (2,), 'FEA_LOAD': (2,), 'SOURCE_MOMENTUM': (2,), 'FRAME_TRANSLATION': (2,),
           'MARKER_TRANSLATION': (2,), 'FRAME_ROTATION': (0, 1), 'MARKER_ROTATION': (0, 1),
           'FARFIELD_ANGLE': (1,), 'HEAT_SOURCE_POSITION': (3,)}
SOLVER = {'SOURCE_HEAT': 'HEAT', 'SOURCE_SPECIES': 'SPECIES', 'SOURCE_MOMENTUM': 'INC.FLOW'}
WHOLE = (*SOLVER, 'FARFIELD_ANGLE', 'FRAME_TRANSLATION', 'FRAME_ROTATION', 'HEAT_SOURCE_POSITION')


class FieldError(ValueError):
    """Names the box that failed, so a form can mark it."""
    def __init__(self, kind, target, index, message):
        self.pair, self.index = (kind, target), index
        super().__init__(f'{target} / {label(kind, index)} / {message}')


def label(kind, index):
    names = KINDS[kind][0]
    return names[index] if names else f'Species {index+1}'


def read(text):
    return [json.loads(line[len(PREFIX):]) for line in text.splitlines() if line.startswith(PREFIX)]


def compile_rows(rows):
    if not isinstance(rows, list):
        raise ValueError('Supply a list of wrapper formulas.')
    result = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'kind', 'target', 'formulas'}:
            raise ValueError('Each rule needs a kind, target and formulas.')
        kind, target, formulas = row['kind'], row['target'], row['formulas']
        if not isinstance(kind, str) or kind not in KINDS:
            raise ValueError('Choose one of '+', '.join(KINDS)+'.')
        if not isinstance(target, str) or not target or (kind, target) in result:
            raise ValueError(f'{kind} needs a unique target name.')
        if (kind in WHOLE) != (target == DOMAIN):
            raise ValueError(f'{kind} applies to {"the "+DOMAIN if kind in WHOLE else "a marker"}.')
        names = KINDS[kind][0]
        if not isinstance(formulas, list) or not formulas or len(formulas) > 20 or (names and len(formulas) != len(names)):
            raise ValueError(f'{target} / {kind} needs {len(names) if names else "one formula per species, 20 at most"} formulas.')
        functions = []
        for i, text in enumerate(formulas):
            try:
                functions.append(expression(text))
            except ValueError as exc:
                raise FieldError(kind, target, i, str(exc)) from exc
            if kind in TIME_ONLY and functions[-1].variables-{'t'}:
                raise FieldError(kind, target, i, 'This value is the same everywhere. Use t only, not x, y or z.')
        result[kind, target] = functions
    return result


def sample(kind, target, functions, x, y, z, t, dimension, fraction=()):
    if dimension not in (2, 3) or type(dimension) is not int or t < 0 or (dimension == 2 and z != 0):
        raise ValueError('Use 2D or 3D, nonnegative time and Z = 0 in 2D.')
    values = []
    for i, fn in enumerate(functions):
        try:
            value = fn(x, y, z, t)
        except ValueError as exc:
            raise FieldError(kind, target, i, str(exc)) from exc
        where = f'at ({x}, {y}, {z}) m and {t} s'
        if kind == 'TEMPERATURE' and value <= 0:
            raise FieldError(kind, target, i, f'Temperature must be positive {where}.')
        if fraction and fraction[i] and not 0 <= value <= 1:
            raise FieldError(kind, target, i, f'Mass fraction must be from 0 to 1 {where}.')
        if dimension == 2 and i in ZERO_2D.get(kind, ()) and value != 0:
            raise FieldError(kind, target, i, 'Use zero for this component in 2D.')
        values.append(value)
    if math.fsum(v for v, fixed in zip(values, fraction) if fixed) > 1+1e-12:
        raise FieldError(kind, target, len(values)-1, 'Mass fractions add up to more than one.')
    return values


def heat_capacity(config):
    """Density times Cp. The heat equation is solved in temperature, so its source is in K/s.

    CHeatSolver.cpp:105-110 scales wall flux by the first entry of each list, but
    CSolver.hpp CustomSourceResidual adds the source unscaled. Defaults are from
    CConfig.cpp:4312 and 5275-5278.
    """
    result = 1.
    for key, default in (('MATERIAL_DENSITY', 7854.), ('SPECIFIC_HEAT_CP', 1004.703)):
        parts = config.get(key, '').strip('() ').replace(',', ' ').split()
        value = float(parts[0]) if parts else default
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f'{key} must be positive to convert a heat source in W/m³.')
        result *= value
    return result


def wall_values(config, count):
    """For each marker in MARKER_WALL_SPECIES, which components fix a mass fraction."""
    parts = [p for p in config.get('MARKER_WALL_SPECIES', '').strip('() ').replace(',', ' ').split()]
    if parts == ['NONE']:
        return {}
    width = 1+2*count
    if len(parts) % width:
        raise ValueError('MARKER_WALL_SPECIES needs one type and value per species for each boundary.')
    result = {}
    for start in range(0, len(parts), width):
        name, *rest = parts[start:start+width]
        if set(rest[::2])-{'FLUX', 'VALUE'}:
            raise ValueError('MARKER_WALL_SPECIES accepts FLUX or VALUE for '+name)
        result[name] = [kind == 'VALUE' for kind in rest[::2]]
    return result


def replay_time(step, count, dt, adjoint):
    """Upstream custom_heat_flux/run_ad.py walks the primal steps backwards."""
    return (count-step-1)*dt if adjoint else step*dt


def rows_to_run(text, adjoint):
    """Wrapper rows of this file. Thermal wall rows join them in replay, restart and MPI runs."""
    rows = read(text)
    if rows and not adjoint:
        return rows
    kinds = {'MARKER_HEATFLUX': 'HEAT_FLUX'} if adjoint else {'MARKER_HEATFLUX': 'HEAT_FLUX', 'MARKER_ISOTHERMAL': 'TEMPERATURE'}
    return rows+[dict(kind=kinds[r['key']], target=r['marker'], formulas=[r['formula']])
                 for r in thermal_records(text) if r['key'] in kinds]


def moving_markers(config):
    """SetMarkerTranslationRate and SetMarkerRotationRate index MARKER_MOVING, not the mesh markers."""
    names = config.get('MARKER_MOVING', '').strip('() ').replace(',', ' ').split()
    return {} if names == ['NONE'] else {name: i for i, name in enumerate(names)}


def _write_sensitivity(name, header, rows):
    with open(name, 'w', newline='', encoding='utf8') as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def run():
    binary = Path(sys.argv[1]).resolve(strict=True)
    text = Path('case.cfg').read_text(encoding='utf8', errors='surrogateescape')
    adjoint = settings(text).get('MATH_PROBLEM') == 'DISCRETE_ADJOINT'
    bindings = compile_rows(rows_to_run(text, adjoint))
    if not bindings:
        raise ValueError('No wrapper formulas found.')
    driver, group = open_driver(binary, rank_count(sys.argv), adjoint)
    group.guard(lambda: _steps(driver, group, settings(text), bindings, adjoint), driver.Finalize)


def _nodes(driver, group, bindings):
    """Coordinates on this rank for each formula, and node totals over all ranks."""
    ids, solvers = driver.GetMarkerIndices(), driver.GetSolverIndices()
    points, totals, domain = {}, {}, None
    for kind, target in bindings:
        if kind in TIME_ONLY:
            continue
        if kind in SOLVER:
            if SOLVER[kind] not in solvers:
                raise ValueError(f'{kind} needs the {SOLVER[kind]} solver. Found '+', '.join(sorted(solvers)))
            if domain is None:
                coords = driver.Coordinates()
                domain = [list(coords.Get(i)) for i in range(driver.GetNumberNodes()-driver.GetNumberHaloNodes())]
            points[kind, target] = domain
        elif target in ids:
            coords = (driver.MarkerInitialCoordinates if kind == 'DISPLACEMENT' else driver.MarkerCoordinates)(ids[target])
            points[kind, target] = [list(coords.Get(i)) for i in range(driver.GetNumberMarkerNodes(ids[target]))]
        else:
            # A rank lists only the markers that its part of the mesh touches.
            points[kind, target] = []
        totals[kind, target] = group.total(len(points[kind, target]))
        if not totals[kind, target]:
            raise ValueError('The mesh has no nodes on '+target)
    return ids, solvers, points, totals


def _steps(driver, group, config, bindings, adjoint):
    unsteady = config.get('TIME_DOMAIN') == 'YES'
    counts = {len(f) for (kind, _), f in bindings.items() if kind == 'SCALAR'}
    fixed = wall_values(config, counts.pop()) if counts else {}
    dim = driver.GetNumberDimensions()
    dt = driver.GetUnsteadyTimeStep() if unsteady else 0.
    count = driver.GetNumberTimeIter() if unsteady else 1
    start = 0 if adjoint else first_step(config)
    ids, solvers, points, node_totals = _nodes(driver, group, bindings)
    moving = moving_markers(config)
    for kind, target in bindings:
        if kind in ('MARKER_TRANSLATION', 'MARKER_ROTATION') and target not in moving:
            raise ValueError(target+' is not in MARKER_MOVING.')
    capacity = heat_capacity(config) if any(kind == 'SOURCE_HEAT' for kind, _ in bindings) else 1.
    force = driver.GetForceRef() if any(kind == 'SOURCE_MOMENTUM' for kind, _ in bindings) else 1.

    def assign_global(kind, target, functions, time):
        """These setters change the settings of each rank, so every rank calls them."""
        values = sample(kind, target, functions, 0., 0., 0., time, dim)
        if kind == 'FARFIELD_ANGLE':
            driver.SetFarFieldAoA(values[0])
            if dim == 3:
                driver.SetFarFieldAoS(values[1])
        elif kind == 'FRAME_TRANSLATION':
            driver.SetTranslationRate(*values)
        elif kind == 'FRAME_ROTATION':
            driver.SetRotationRate(*values)
        elif kind == 'MARKER_TRANSLATION':
            driver.SetMarkerTranslationRate(moving[target], *values)
        elif kind == 'MARKER_ROTATION':
            driver.SetMarkerRotationRate(moving[target], *values)
        else:
            driver.SetHeatSourcePosition(*values)
        text = ', '.join(f'{label(kind, i)} {v:.12g}' for i, v in enumerate(values))
        group.say(f'Wrapper {kind} {target} time {time:g} s · {text} · {KINDS[kind][1]}')

    def assign(time):
        thermal = displaced = False
        for (kind, target), functions in bindings.items():
            if adjoint and kind == 'DISPLACEMENT':
                continue  # The adjoint driver reloads the deformed mesh from the primal restart.
            if kind in TIME_ONLY:
                assign_global(kind, target, functions, time)
                continue
            source = driver.UserDefinedSource(solvers[SOLVER[kind]]) if kind in SOLVER else None
            low, high = math.inf, -math.inf
            for i, point in enumerate(points[kind, target]):
                x, y, z = point if len(point) == 3 else (*point, 0.)
                values = sample(kind, target, functions, x, y, z, time, dim,
                                fixed.get(target, ()) if kind == 'SCALAR' else ())
                low, high = min(low, *values), max(high, *values)
                if kind == 'TEMPERATURE':
                    driver.SetMarkerCustomTemperature(ids[target], i, values[0])
                elif kind == 'HEAT_FLUX':
                    driver.SetMarkerCustomNormalHeatFlux(ids[target], i, values[0])
                elif kind == 'SCALAR':
                    driver.SetMarkerCustomScalar(ids[target], i, values)
                elif kind == 'DISPLACEMENT':
                    driver.SetMarkerCustomDisplacement(ids[target], i, values[:dim])
                elif kind == 'FEA_LOAD':
                    driver.SetMarkerCustomFEALoad(ids[target], i, values[:dim])
                elif kind == 'SOURCE_MOMENTUM':
                    for axis in range(dim):
                        source.Set(i, axis+1, values[axis]/force)
                elif kind == 'SOURCE_HEAT':
                    source.Set(i, 0, values[0]/capacity)
                else:
                    for component, value in enumerate(values):
                        source.Set(i, component, value)
            thermal |= kind in ('TEMPERATURE', 'HEAT_FLUX')
            displaced |= kind == 'DISPLACEMENT'
            low, high = group.low(low), group.high(high)
            group.say(f'Wrapper {kind} {target} time {time:g} s · {node_totals[kind, target]} nodes '
                      f'min {low:.12g} max {high:.12g} {KINDS[kind][1]}')
        if thermal and 'HEAT' not in solvers:
            driver.BoundaryConditionsUpdate()
        if displaced and group.mpi:
            driver.CommunicateMeshDisplacements()

    constant = adjoint and all(kind in ('FEA_LOAD', 'DISPLACEMENT') for kind, _ in bindings)
    totals = {kind: {} for kind, _ in bindings if adjoint and kind in ('FEA_LOAD', 'DISPLACEMENT')}
    if constant:
        assign(0.)
    if start:
        group.say(f'Restart at time iteration {start}, time {start*dt:g} s')
    for step in range(start, count):
        if not constant:
            assign(replay_time(step, count, dt, adjoint))
        driver.Preprocess(step)
        driver.Run()
        driver.Postprocess()
        driver.Update()
        for kind, target in bindings:
            if kind not in totals or target not in ids:
                continue
            getter = (driver.GetMarkerFEALoadSensitivity if kind == 'FEA_LOAD'
                      else driver.GetMarkerDisplacementSensitivity)
            for i, point in enumerate(points[kind, target]):
                node = driver.GetMarkerNode(ids[target], i)
                if not driver.GetNodeDomain(node):
                    continue  # Another rank owns this node.
                key = target, driver.GetNodeGlobalIndex(node), tuple(point)
                # SU2 does not accumulate these over time steps.
                old = totals[kind].get(key, (0.,)*dim)
                totals[kind][key] = tuple(a+b for a, b in zip(old, getter(ids[target], i)))
        stop = driver.Monitor(step)
        driver.Output(step)
        if stop:
            break
    axes = 'xyz'[:dim]
    for kind, values in totals.items():
        name = 'load_sensitivity.csv' if kind == 'FEA_LOAD' else 'displacement_sensitivity.csv'
        rows = sorted((marker, node, *point, *v) for (marker, node, point), v in values.items())
        rows = sorted(group.gather(rows))
        if group.root:
            _write_sensitivity(name, ['marker', 'global_node', *axes, *('d_'+a for a in axes)], rows)
            group.say(f'Wrote {name} with {len(rows)} nodes')


if __name__ == '__main__':
    run()
