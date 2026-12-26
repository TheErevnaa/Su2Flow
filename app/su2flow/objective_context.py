"""Check that the selected SU2 8.6.0 solver evaluates the chosen objective functions.

SU2 accepts any name in Objective_Map. A solver that does not handle it leaves the
objective at zero, which gives a zero gradient without an error.
"""
FORCES = {'DRAG', 'LIFT', 'SIDEFORCE', 'MOMENT_X', 'MOMENT_Y', 'MOMENT_Z', 'FORCE_X', 'FORCE_Y', 'FORCE_Z'}
FIRST_ONLY = {'INVERSE_DESIGN_PRESSURE', 'INVERSE_DESIGN_HEATFLUX', 'THRUST', 'TORQUE', 'FIGURE_OF_MERIT',
              'SURFACE_TOTAL_PRESSURE', 'SURFACE_STATIC_PRESSURE', 'SURFACE_STATIC_TEMPERATURE', 'SURFACE_MASSFLOW',
              'SURFACE_UNIFORMITY', 'SURFACE_SECONDARY', 'SURFACE_MOM_DISTORTION', 'SURFACE_SECOND_OVER_UNIFORM',
              'SURFACE_PRESSURE_DROP', 'SURFACE_SPECIES_0', 'SURFACE_SPECIES_VARIANCE', 'CUSTOM_OBJFUNC'}
FLOW = FORCES | FIRST_ONLY | {'TOTAL_HEATFLUX', 'MAXIMUM_HEATFLUX', 'EFFICIENCY', 'EQUIVALENT_AREA'}
# CEulerSolver.cpp:4979-4998 and CTurboOutput.cpp:216. CIncEulerSolver.hpp:305 has none of them.
TURBO = {'ENTROPY_GENERATION', 'TOTAL_PRESSURE_LOSS', 'KINETIC_ENERGY_LOSS'}
COMPRESSIBLE = TURBO | {'SURFACE_MACH', 'NEARFIELD_PRESSURE'}
HEAT = {'TOTAL_HEATFLUX', 'AVG_TEMPERATURE', 'CUSTOM_OBJFUNC'}
STRUCTURE = {'REFERENCE_GEOMETRY', 'REFERENCE_NODE', 'TOPOL_COMPLIANCE', 'VOLUME_FRACTION', 'TOPOL_DISCRETENESS',
             'STRESS_PENALTY', 'CUSTOM_OBJFUNC'}
# CFVMFlowSolverBase.inl:2811 and CNSSolver.cpp:276 sum these over MARKER_MONITORING.
MONITORED = FORCES | {'EFFICIENCY', 'TOTAL_HEATFLUX', 'MAXIMUM_HEATFLUX', 'BUFFET'}
FLOW_SOLVERS = {'EULER', 'NAVIER_STOKES', 'RANS', 'INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS'}
VISCOUS = {'TOTAL_HEATFLUX', 'MAXIMUM_HEATFLUX', 'INVERSE_DESIGN_HEATFLUX'}


def supported(solver):
    if solver in FLOW_SOLVERS:
        if solver.startswith('INC_'):
            return FLOW
        # CNSSolver.cpp:276-300
        return FLOW | COMPRESSIBLE | ({'BUFFET'} if solver != 'EULER' else set())
    return {'HEAT_EQUATION': HEAT, 'ELASTICITY': STRUCTURE}.get(solver)


def check(solver, names, *, weights=(), monitoring=(), analyze=(), species=None, expression=True,
          algorithm=None, adjoint=True, heat=False, turbo=True):
    """Return (errors, notes) for one physical zone. Errors apply to adjoint runs."""
    errors, notes = [], []
    table = supported(solver)
    flow = solver in FLOW_SOLVERS
    if adjoint and algorithm == 'PRESSURE_BASED' and str(solver).startswith('INC_'):
        errors.append('The solver has no adjoint for the pressure-based incompressible solver.')
    if table is None:
        if names and adjoint:
            errors.append(f'The solver does not evaluate an objective for {solver} in the discrete adjoint. The gradient would be zero.')
        return errors, notes
    for name in dict.fromkeys(names):
        if name not in table:
            if name == 'AVG_TEMPERATURE' and str(solver).startswith('INC_') and heat:
                # CIncEulerSolver.hpp:308 adds the coupled heat solver's first objective.
                if name != names[0]:
                    errors.append(f'{name} can only be the first objective.')
                continue
            errors.append(f'{solver} does not evaluate {name}. The solver leaves the objective at zero.')
        elif name in VISCOUS and solver in ('EULER', 'INC_EULER'):
            errors.append(f'{name} needs a viscous solver. {solver} has no wall heat flux.')
        elif name == 'SURFACE_PRESSURE_DROP' and len(analyze) < 2:
            errors.append('SURFACE_PRESSURE_DROP needs at least two MARKER_ANALYZE entries.')
        elif name in TURBO and not turbo:
            errors.append(f'{name} needs MARKER_TURBOMACHINERY. The solver leaves the objective at zero without it.')
        elif name in ('SURFACE_SPECIES_0', 'SURFACE_SPECIES_VARIANCE'):
            if species in (None, 'NONE'):
                errors.append(f'{name} needs an active species model.')
            if len(analyze) > 1:
                errors.append(f'{name} accepts one MARKER_ANALYZE entry.')
        if name.startswith('SURFACE_') and name in table and not analyze:
            errors.append(f'{name} needs MARKER_ANALYZE.')
    if not flow and len(set(names)) > 1:
        errors.append(f'{solver} evaluates only the first objective. Keep one.')
    if len(names) > 1:
        if len(monitoring) > 1 and len(monitoring) != len(names):
            errors.append(f'{len(names)} objectives need one MARKER_MONITORING entry, or one for each objective.')
        for name in dict.fromkeys(names[1:]):
            if name in FIRST_ONLY | COMPRESSIBLE and name in table and name != names[0]:
                errors.append(f'{name} can only be the first objective.')
        if 1 < len(weights) < len(names):
            errors.append('OBJECTIVE_WEIGHT needs one value, or one for each objective.')
    if names and flow and names[0] in MONITORED & table and not monitoring:
        errors.append(f'{names[0]} needs MARKER_MONITORING.')
    if names and names[0] == 'CUSTOM_OBJFUNC' and not expression:
        errors.append('CUSTOM_OBJFUNC needs an expression.')
    if 'CUSTOM_OBJFUNC' in names[1:] and names[0] == 'CUSTOM_OBJFUNC':
        notes.append('The solver evaluates one CUSTOM_OBJFUNC expression. Repeated entries add no new quantity.')
    return list(dict.fromkeys(errors)), notes


def describe(case, scope='master'):
    """Objectives for this solver, with the result of the current selection."""
    get = lambda key: case.get(key, scope).value
    chosen = case.get('OBJECTIVE_FUNCTION', scope)
    solver, names = get('SOLVER'), list(chosen.value or ()) if chosen.is_set else []
    problem = get('MATH_PROBLEM')
    effective = names or ['DRAG']
    errors, notes = check(solver, effective, weights=get('OBJECTIVE_WEIGHT') or (), monitoring=get('MARKER_MONITORING') or (),
                          analyze=get('MARKER_ANALYZE') or (), species=get('KIND_SCALAR_MODEL'),
                          expression=bool(get('CUSTOM_OBJFUNC')) or bool(case.zone_scopes()),
                          algorithm=get('KIND_INCOMP_SYSTEM'), adjoint=problem != 'DIRECT',
                          heat=bool(get('WEAKLY_COUPLED_HEAT_EQUATION')), turbo=bool(get('MARKER_TURBOMACHINERY')))
    if not names and problem != 'DIRECT':
        notes.append('OBJECTIVE_FUNCTION is not set. The solver uses DRAG.')
    return dict(solver=solver, math_problem=problem, objectives=names, allowed=sorted(supported(solver) or ()),
                errors=errors, notes=notes)


def audit(case, scope='master'):
    if case.zone_scopes() and scope == 'master' or case.get('SOLVER', scope).value == 'MULTIPHYSICS':
        return [], []
    result = describe(case, scope)
    # CDiscAdjMultizoneDriver.cpp 918-972 adds the objectives of all zones, so one zone that evaluates it is enough.
    others = set().union(*(supported(case.get('SOLVER', zone).value) or () for zone in case.zone_scopes() if zone != scope))
    elsewhere = {f'{result["solver"]} does not evaluate {name}. The solver leaves the objective at zero.'
                 for name in (result['objectives'] or ['DRAG']) if name in others}
    result['errors'] = [e for e in result['errors'] if e not in elsewhere]
    # shape_optimization.py replaces OBJECTIVE_FUNCTION with OPT_OBJECTIVE, so only advise there.
    if result['math_problem'] == 'DISCRETE_ADJOINT' and not case.get('OPT_OBJECTIVE', scope).value:
        return ([f'OBJECTIVE_FUNCTION / {e}' for e in result['errors']],
                [f'OBJECTIVE_FUNCTION / {n}' for n in result['notes']])
    if result['math_problem'] != 'CONTINUOUS_ADJOINT' and result['objectives']:
        # A direct run only reports the combined objective, so the flow is unaffected.
        return [], [f'OBJECTIVE_FUNCTION / {e}' for e in result['errors']+result['notes']]
    return [], []
