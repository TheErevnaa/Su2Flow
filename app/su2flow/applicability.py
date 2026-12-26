"""Conditions for keys that the generator leaves unconditional. SU2 8.6.0 only.

MACH_MOTION: CConfig.cpp 4696-4700 reads it with a dynamic grid.
MARKER_WALL_SPECIES: CConfig.cpp 6052-6062 counts it inside the species model block.
LINEAR_SOLVER_ILU_GPU_SWEEPS: config_template.cfg 1755-1763, CUDA factorization only.
MARKER_SOBOLEVBC: config_template.cfg 2564-2588, Sobolev gradient smoothing only.
"""
HELP={
    'MACH_MOTION':'\nActs with GRID_MOVEMENT, SURFACE_MOVEMENT or DEFORM_MESH.',
    'MARKER_WALL_SPECIES':'\nActs with a species transport or flamelet model.',
    'LINEAR_SOLVER_ILU_GPU_SWEEPS':'\nActs with ENABLE_CUDA= YES.',
    'MARKER_SOBOLEVBC':'\nActs with SMOOTH_GRADIENT= YES.',
}


def guidance(key):
    return HELP.get(key,'')


def forced(case,scope,key):
    """(value, reason) of a switch that SU2 sets itself, whatever the configuration says. None: the configuration decides.

    CConfig.cpp 3638-3639 turns MULTIZONE on for MULTIPHYSICS. 5495-5500 decide the energy equation for a density or species model.
    """
    if key=='MULTIZONE' and case.get('SOLVER',scope).value=='MULTIPHYSICS':
        return True,'The solver turns this on itself for MULTIPHYSICS.'
    if key=='INC_ENERGY_EQUATION' and case.get('SOLVER',scope).value in ('INC_NAVIER_STOKES','INC_RANS'):
        from .operating import energy
        on,reason=energy(case,scope)
        return (on,reason) if reason and on is not None else None
    return None


def in_use(case,scope,key):
    """(text, reason) of the value that SU2 takes now: what SU2 forces, else the value of the case, else the default.
    Every box, list and grey text shows this value. Showing it writes nothing."""
    fixed=forced(case,scope,key)
    if fixed:
        return ('YES' if fixed[0] else 'NO'),fixed[1]
    value=case.get(key,scope)
    if not value.is_set:
        from .generator_overlay import solver_default
        found=solver_default(case,scope,key)
        if found:
            return found
    return value.raw or '',''


def _enabled(case,scope):
    def get(key):
        return case.get(key,scope).value
    result=set()
    if get('GRID_MOVEMENT') not in (None,'NONE') or get('SURFACE_MOVEMENT') or get('DEFORM_MESH'):
        result.add('MACH_MOTION')
    if get('KIND_SCALAR_MODEL') not in (None,'NONE'):
        result.add('MARKER_WALL_SPECIES')
    if get('ENABLE_CUDA'):
        result.add('LINEAR_SOLVER_ILU_GPU_SWEEPS')
    if get('SMOOTH_GRADIENT'):
        result.add('MARKER_SOBOLEVBC')
    return result


# CIteration.cpp 136 and 167: these surface movements deform the volume mesh with the CLinearElasticity settings.
DEFORMED={'AEROELASTIC','AEROELASTIC_RIGID_MOTION','EXTERNAL','EXTERNAL_ROTATION'}
VOLUME={'DEFORM_LINEAR_SOLVER','DEFORM_LINEAR_SOLVER_PREC','DEFORM_LINEAR_SOLVER_ERROR','DEFORM_LINEAR_SOLVER_ITER',
        'DEFORM_NONLINEAR_ITER','DEFORM_CONSOLE_OUTPUT'}
ELASTIC={'DEFORM_STIFFNESS_TYPE','DEFORM_COEFF','DEFORM_LIMIT'}
# CConfig.cpp 5963-5964: DEFORMING turns the mesh solver on by itself. CMeshSolver.cpp 162, 435 and 725, CFEALinearElasticity.cpp 292
# and CSysSolve.cpp 1427-1432 then read these keys.
MESH_SOLVER={'DEFORM_LINEAR_SOLVER','DEFORM_LINEAR_SOLVER_PREC','DEFORM_LINEAR_SOLVER_ERROR','DEFORM_LINEAR_SOLVER_ITER',
             'DEFORM_CONSOLE_OUTPUT','DEFORM_STIFFNESS_TYPE','DEFORM_LIMIT','DEFORM_POISSONS_RATIO','MARKER_DEFORM_MESH'}


def _deforming(case,scope):
    moved=set(case.get('SURFACE_MOVEMENT',scope).value or ())
    result=MESH_SOLVER if 'DEFORMING' in moved else set()
    if DEFORMED&moved:
        result=result|VOLUME|(ELASTIC if case.get('DEFORM_KIND',scope).value=='ELASTIC' else set())
    return result


def restrict(case,active):
    deforming={scope:_deforming(case,scope) for scope in active}
    for scope,keys in deforming.items():
        active[scope].update(keys)
        active['master'].update(keys.difference(case.keys(scope)) if scope!='master' else ())
    enabled={scope:_enabled(case,scope) for scope in active}
    # Master stays editable for values that a zone inherits.
    for zone in case.zone_scopes():
        if zone in enabled and 'master' in enabled:
            enabled['master'].update(enabled[zone].difference(case.keys(zone)))
    for scope,keys in active.items():
        keys.difference_update(set(HELP)-enabled[scope])
