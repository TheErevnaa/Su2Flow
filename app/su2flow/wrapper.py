"""Bind per-vertex formulas to the setters confirmed in SU2 8.6.0 CDriverBase.hpp."""
from pathlib import Path
import json
from core.su2model import Case
from core.su2model.document import CfgDocument
from .operating import energy
from .thermal_driver import FUNCTIONS, number, records as thermal_records
from .wrapper_driver import (DOMAIN, KINDS, MOTION, PREFIX, TIME_ONLY, WHOLE, FieldError, compile_rows, heat_capacity,
                             label, read, rows_to_run, sample, settings)

FLOW = ('EULER', 'NAVIER_STOKES', 'RANS', 'INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS')
WALLS = {'TEMPERATURE': 'MARKER_ISOTHERMAL', 'HEAT_FLUX': 'MARKER_HEATFLUX', 'SCALAR': 'MARKER_WALL_SPECIES',
         'DISPLACEMENT': 'MARKER_DEFORM_MESH', 'FEA_LOAD': 'MARKER_FLUID_LOAD'}
CUSTOM = ('TEMPERATURE', 'HEAT_FLUX', 'SCALAR')
RESTING = ('MARKER_TRANSLATION', 'MARKER_ROTATION')
SOURCES = ('SOURCE_HEAT', 'SOURCE_SPECIES', 'SOURCE_MOMENTUM')
NEEDS = {
    'FARFIELD_ANGLE': 'Far-field angles need an unsteady flow case with MARKER_FAR and no FIXED_CL_MODE',
    'FRAME_TRANSLATION': 'Frame velocity needs an unsteady case with GRID_MOVEMENT = STEADY_TRANSLATION or ROTATING_FRAME '
                         'and no RAMP_MOTION_FRAME',
    'FRAME_ROTATION': 'Frame rotation needs an unsteady case with GRID_MOVEMENT = ROTATING_FRAME and no RAMP_MOTION_FRAME',
    'MARKER_TRANSLATION': 'Surface velocity needs an unsteady case with SURFACE_MOVEMENT = MOVING_WALL, '
                          'or DEFORMING with DEFORM_MESH = YES',
    'MARKER_ROTATION': 'Surface rotation needs an unsteady case with SURFACE_MOVEMENT = MOVING_WALL, '
                       'or DEFORMING with DEFORM_MESH = YES',
    'HEAT_SOURCE_POSITION': 'A moving heat source needs an unsteady incompressible case with RADIATION_MODEL = P1 and HEAT_SOURCE = YES',
}
DUAL = ('DUAL_TIME_STEPPING-1ST_ORDER', 'DUAL_TIME_STEPPING-2ND_ORDER')
UNSUPPORTED = {
    'Mesh velocity': 'The setter feeds fluid-structure coupling only.',
    'Flow load, displacement and velocity adjoints': 'These setters pass coupling terms between solvers, not boundary values.',
    'Rates for GRID_MOVEMENT = RIGID_MOTION': 'The solver moves the mesh with the translation rate before it is scaled '
        '(CVolumetricMovement.cpp Rigid_Translation). Use the motion settings.',
    'Turbulence variables at walls or inlets': 'CDriverBase has no per-vertex setter for them.',
    'Compressible momentum and energy sources': 'The solver adds them unscaled to a residual in its own reference units (CSolver.hpp 4417-4434). SU2Flow does not convert them.',
    'Inlet conditions': 'Use Inlet formulas.',
}


def _markers(value):
    return [getattr(item, 'marker', item) for item in value or ()]


def _species(case):
    get = lambda key: case.get(key).value
    return len(get('SPECIES_INIT') or ()) if get('KIND_SCALAR_MODEL') == 'SPECIES_TRANSPORT' else 0


def _kinds(case):
    """Kinds the current solver can use, before boundary choices."""
    get = lambda key: case.get(key).value
    solver = get('SOLVER')
    kinds = []
    if solver == 'HEAT_EQUATION':
        return ['HEAT_FLUX', 'TEMPERATURE', 'SOURCE_HEAT']
    if solver == 'ELASTICITY':
        return ['FEA_LOAD']
    if solver in FLOW:
        if solver not in ('EULER', 'INC_EULER') and (not solver.startswith('INC_') or energy(case)[0]):
            kinds += ['HEAT_FLUX', 'TEMPERATURE']
        if _species(case):
            kinds += ['SCALAR', 'SOURCE_SPECIES']
        if solver.startswith('INC_'):
            kinds.append('SOURCE_MOMENTUM')
        if get('DEFORM_MESH'):
            kinds.append('DISPLACEMENT')
        if get('TIME_DOMAIN'):
            if _markers(get('MARKER_FAR')) and not get('FIXED_CL_MODE'):
                kinds.append('FARFIELD_ANGLE')
            if not get('RAMP_MOTION_FRAME'):
                # CIteration.cpp SetGrid_Movement applies both rates again at each time step.
                if get('GRID_MOVEMENT') in ('STEADY_TRANSLATION', 'ROTATING_FRAME'):
                    kinds.append('FRAME_TRANSLATION')
                if get('GRID_MOVEMENT') == 'ROTATING_FRAME':
                    kinds.append('FRAME_ROTATION')
            if _moving(case):
                kinds += RESTING
            if solver.startswith('INC_') and get('HEAT_SOURCE') and get('RADIATION_MODEL') == 'P1':
                kinds.append('HEAT_SOURCE_POSITION')
    return kinds


def _moving(case):
    """Markers whose surface rates SU2 reads again at each time step."""
    get = lambda key: case.get(key).value
    used = ('MOVING_WALL', 'DEFORMING') if get('DEFORM_MESH') else ('MOVING_WALL',)
    return [m for m, movement in zip(_markers(get('MARKER_MOVING')), _markers(get('SURFACE_MOVEMENT'))) if movement in used]


def _targets(case, kind):
    if kind in WHOLE:
        return [DOMAIN]
    names = _moving(case) if kind in RESTING else _markers(case.get(WALLS[kind]).value)
    return list(dict.fromkeys(names))


def options(case):
    """Every target that can take a formula, with one label per value."""
    if case.zone_scopes():
        return []
    result = []
    for kind in _kinds(case):
        targets = _targets(case, kind)
        count = len(KINDS[kind][0] or ()) or _species(case)
        result += [dict(kind=kind, target=t, labels=[label(kind, i) for i in range(count)], unit=KINDS[kind][1])
                   for t in targets]
    return result


def describe(case):
    rows = read(case.document().to_text())
    compile_rows(rows)
    return dict(rows=rows, targets=options(case), functions=sorted(FUNCTIONS),
                variables=dict(x='m', y='m', z='m', t='s', pi='dimensionless'),
                unsupported=[dict(item=k, reason=v) for k, v in UNSUPPORTED.items()])


def replay_rows(case):
    """The rows that wrapper_driver.py will run, including thermal wall rows it takes over."""
    text = case.document().to_text()
    adjoint = case.get('MATH_PROBLEM').value == 'DISCRETE_ADJOINT'
    if adjoint:
        thermal = thermal_records(text)
        if any(r['key'] != 'MARKER_HEATFLUX' for r in thermal):
            raise ValueError('The solver shows adjoint replay for wall heat flux only. Remove the wall temperature formulas.')
    return rows_to_run(text, adjoint)


def validate(case, rows, *, replay=False):
    bindings = compile_rows(rows)
    if not bindings:
        return bindings
    get = lambda key: case.get(key).value
    if case.zone_scopes() or get('MULTIZONE'):
        raise ValueError('Wrapper formulas need a single-zone case.')
    solver, problem = get('SOLVER'), get('MATH_PROBLEM')
    if get('SYSTEM_MEASUREMENTS') != 'SI':
        raise ValueError('Wrapper formulas use SI units. Set SYSTEM_MEASUREMENTS = SI.')
    if problem not in ('DIRECT', 'DISCRETE_ADJOINT'):
        raise ValueError('Wrapper formulas need a direct or discrete adjoint case.')
    text = case.document().to_text()
    from .inlet_driver import read as inlet_records
    if inlet_records(text) or (problem == 'DIRECT' and thermal_records(text) and (not replay or read(text))):
        raise ValueError('One run uses one formula driver. Clear the thermal or inlet formulas first.')
    if (solver == 'HEAT_EQUATION' or solver.startswith('INC_')) and get('INC_NONDIM') != 'DIMENSIONAL':
        raise ValueError('Set INC_NONDIM = DIMENSIONAL so formula values keep their SI units.')
    kinds = {kind for kind, _ in bindings}
    # These do not sample node coordinates, so a moving mesh does not change them.
    placed = kinds-{*MOTION, 'FARFIELD_ANGLE'}
    if placed and (get('GRID_MOVEMENT') != 'NONE' or _markers(get('SURFACE_MOVEMENT'))):
        raise ValueError('Only motion rates and far-field angles can be combined with GRID_MOVEMENT or SURFACE_MOVEMENT.')
    if get('DEFORM_MESH') and placed-{'DISPLACEMENT'}:
        raise ValueError('With DEFORM_MESH = YES only displacement, motion rate and far-field angle formulas are supported.')
    available = {(o['kind'], o['target']): o for o in options(case)}
    unsteady = bool(get('TIME_DOMAIN'))
    for (kind, target), functions in bindings.items():
        option = available.get((kind, target))
        if option is None:
            if kind in NEEDS:
                raise ValueError(f'{target} / {NEEDS[kind]}.')
            where = f'{target} needs a matching {WALLS[kind]} entry' if kind in WALLS else f'{kind} needs a matching solver'
            raise ValueError(f'{where} in the current {solver} case.')
        if len(functions) != len(option['labels']):
            raise ValueError(f"{target} / {kind} needs {len(option['labels'])} formulas, one per species in SPECIES_INIT.")
        for i, fn in enumerate(functions):
            if 't' in fn.variables and not unsteady:
                raise FieldError(kind, target, i, 'A steady case has no time. Remove t.')
            if not fn.variables:
                try:
                    value = fn(0, 0, 0, 0)
                except ValueError as exc:
                    raise FieldError(kind, target, i, str(exc)) from exc
                if kind == 'TEMPERATURE' and value <= 0:
                    raise FieldError(kind, target, i, 'Temperature must be positive.')
    if unsteady:
        stepping = ('NEWMARK_IMPLICIT',) if solver == 'ELASTICITY' else DUAL
        scheme = get('TIME_DISCRE_FEA') if solver == 'ELASTICITY' else get('TIME_MARCHING')
        if not float(get('TIME_STEP')) > 0 or float(get('UNST_CFL_NUMBER')) or scheme not in stepping:
            raise ValueError('Use a positive fixed TIME_STEP with dual time stepping, or an implicit structural scheme.')
        if get('RESTART_SOL'):
            if problem != 'DIRECT':
                raise ValueError('Adjoint replay runs all time steps in reverse. Set RESTART_SOL = NO.')
            if int(get('RESTART_ITER')) >= int(get('TIME_ITER')):
                raise ValueError('TIME_ITER must be larger than RESTART_ITER.')
    walls = {target for kind, target in bindings if kind in CUSTOM}
    if walls:
        heated = {m: key for key in ('MARKER_ISOTHERMAL', 'MARKER_HEATFLUX') for m in _markers(get(key))}
        functions = set(_markers(get('MARKER_WALL_FUNCTIONS')))
        for marker in sorted(walls):
            if marker in functions:
                raise ValueError(f'{marker} uses a wall function, which ignores Python values.')
            if get('INTEGRATED_HEATFLUX') and heated.get(marker) == 'MARKER_HEATFLUX':
                raise ValueError('INTEGRATED_HEATFLUX replaces per-node heat flux. Turn it off.')
            # SU2 reads every custom array on a marker listed in MARKER_PYTHON_CUSTOM.
            if marker in heated and not kinds_for(bindings, marker) & {'TEMPERATURE', 'HEAT_FLUX'}:
                raise ValueError(f'{marker} also needs its {heated[marker]} formula. The solver reads both custom arrays.')
            if _species(case) and 'SCALAR' not in kinds_for(bindings, marker):
                raise ValueError(f'{marker} also needs species formulas. The solver ignores MARKER_WALL_SPECIES values on Python boundaries. '
                                 'Add the boundary to MARKER_WALL_SPECIES first.')
    if kinds & {'SCALAR', 'SOURCE_SPECIES'} and not solver.startswith('INC_') and get('REF_DIMENSIONALIZATION') != 'DIMENSIONAL':
        # CSpeciesSolver.cpp:453-500 and CSolver.hpp CustomSourceResidual add these without a reference scale.
        raise ValueError('Set REF_DIMENSIONALIZATION = DIMENSIONAL so species formulas keep their SI units.')
    if 'SOURCE_HEAT' in kinds:
        heat_capacity(settings(text))
    if 'SCALAR' in kinds and int(get('MGLEVEL') or 0):
        raise ValueError('Species formulas reach the finest grid only. Set MGLEVEL = 0.')
    if problem == 'DISCRETE_ADJOINT':
        _validate_adjoint(case, bindings, kinds, unsteady)
    return bindings


def kinds_for(bindings, marker):
    return {kind for kind, target in bindings if target == marker}


def _validate_adjoint(case, bindings, kinds, unsteady):
    """Replays with an SU2 8.6.0 example: custom_heat_flux, custom_load_fea and wavy_wall."""
    get = lambda key: case.get(key).value
    solver = get('SOLVER')
    if kinds == {'HEAT_FLUX'} and solver == 'HEAT_EQUATION' or kinds == {'FEA_LOAD'}:
        if not unsteady or int(get('UNST_ADJOINT_ITER') or 0) != int(get('TIME_ITER')):
            raise ValueError('Adjoint replay needs an unsteady case with UNST_ADJOINT_ITER equal to TIME_ITER.')
        if kinds == {'FEA_LOAD'} and any('t' in fn.variables for row in bindings.values() for fn in row):
            raise ValueError('Adjoint load replay supports loads that do not vary in time.')
    elif kinds == {'DISPLACEMENT'}:
        if unsteady:
            raise ValueError('Adjoint replay of mesh displacement supports steady cases only.')
    else:
        raise ValueError('The solver shows adjoint replay only for heat flux in HEAT_EQUATION, structural loads '
                         'and steady mesh displacement. Clear the other formulas.')


def preview(case, rows, x=0, y=0, z=0, t=0, dimension=2):
    x, y, z, t = map(number, (x, y, z, t))
    result = []
    fixed = {r.marker: [kind == 'VALUE' for kind, _ in r.species] for r in case.get('MARKER_WALL_SPECIES').value or ()
             if hasattr(r, 'species')}
    for (kind, target), functions in validate(case, rows).items():
        values = sample(kind, target, functions, x, y, z, t, dimension, fixed.get(target, ()) if kind == 'SCALAR' else ())
        result.append(dict(kind=kind, target=target, unit=KINDS[kind][1],
                           values=[dict(label=label(kind, i), value=v) for i, v in enumerate(values)]))
    return result


def updated(case, rows):
    if case.zone_scopes():
        raise ValueError('Wrapper formulas need a single-zone case.')
    document = case.document()
    text = document.to_text()
    previous = compile_rows(read(text))
    active = validate(case, rows)
    if not rows and not previous:
        return case
    walls = lambda bindings: list(dict.fromkeys(target for kind, target in bindings if kind in CUSTOM))
    external = [m for m in case.get('MARKER_PYTHON_CUSTOM').value or () if m not in walls(previous)]
    if external and rows:
        raise ValueError('Review external Python boundaries first. '+', '.join(external))
    body = ''.join(line for line in text.splitlines(keepends=True) if not line.startswith(PREFIX))
    header = ''.join(PREFIX+json.dumps(row, ensure_ascii=True, separators=(',', ':'))+document.newline for row in rows)
    result = Case(CfgDocument.parse(header+body), table=case.table, path=case.path)
    markers = external+walls(active)
    if markers:
        result.set('MARKER_PYTHON_CUSTOM', tuple(markers))
    elif result.is_set('MARKER_PYTHON_CUSTOM'):
        result.unset('MARKER_PYTHON_CUSTOM')
    if any(kind in SOURCES for kind, _ in active):
        result.set('PYTHON_CUSTOM_SOURCE', True)
    elif any(kind in SOURCES for kind, _ in previous) and result.is_set('PYTHON_CUSTOM_SOURCE'):
        result.unset('PYTHON_CUSTOM_SOURCE')
    result._user_changed = True
    return result


def owns(case, mode='direct', ranks=1):
    """True when this module, not the thermal driver, must stage the case."""
    text = case.document().to_text()
    return (mode == 'adjoint' or case.get('MATH_PROBLEM').value == 'DISCRETE_ADJOINT' or bool(read(text))
            or (mode == 'direct' and bool(thermal_records(text)) and (ranks > 1 or bool(case.get('RESTART_SOL').value))))


def stage(case, mode, ranks, files, errors, warnings, argv):
    try:
        rows = replay_rows(case)
        custom = tuple(case.get('MARKER_PYTHON_CUSTOM').value or ())
        if not rows:
            if custom:
                warnings.append('External Python boundaries require a user driver. The solver does not supply their formulas.')
            return argv
        bindings = validate(case, rows, replay=True)
        walls = {target for kind, target in bindings if kind in CUSTOM}
        if walls != set(custom):
            raise ValueError('Review wrapper formulas and MARKER_PYTHON_CUSTOM together before running.')
        if any(kind in SOURCES for kind, _ in bindings) != bool(case.get('PYTHON_CUSTOM_SOURCE').value):
            raise ValueError('Review source formulas and PYTHON_CUSTOM_SOURCE together before running.')
        if mode == 'check':
            warnings.append('Configuration check only. Wrapper formulas are sampled in a run with the Python wrapper.')
            return argv
        adjoint = case.get('MATH_PROBLEM').value == 'DISCRETE_ADJOINT'
        if mode != ('adjoint' if adjoint else 'direct') or type(ranks) is not int or ranks < 1:
            raise ValueError('Wrapper formulas require a Direct run, or an Adjoint run for DISCRETE_ADJOINT.')
        for name in ('wrapper_driver.py', 'thermal_driver.py'):
            if name in files:
                raise ValueError('Reserved formula driver filename.')
            files[name] = Path(__file__).with_name(name).read_bytes()
        warnings.append(f"Wrapper formulas require the solver module {'pysu2ad' if adjoint else 'pysu2'} in the program folder.")
        if ranks > 1:
            warnings.append('Several ranks need the wrapper built with MPI, and mpi4py for the same MPI.')
        if any(kind in RESTING for kind, _ in bindings) and case.get('DEFORM_MESH').value:
            warnings.append('A deforming surface moves by the rate at the end of each step times TIME_STEP.')
        if adjoint:
            warnings.append('The adjoint run needs the primal restart files made with the same formulas.')
        return ['python3', '-I', 'wrapper_driver.py']
    except (ValueError, TypeError) as exc:
        errors.append(str(exc))
        return argv
