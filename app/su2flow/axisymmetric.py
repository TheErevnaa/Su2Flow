"""Known limitations of the pinned solver, separate from config syntax."""

def uses_ideal_source(case, scope):
    return (case.get('FLUID_MODEL', scope).value in ('STANDARD_AIR', 'IDEAL_GAS')
            and not case.get('BODY_FORCE', scope).value
            and case.get('GRID_MOVEMENT', scope).value != 'ROTATING_FRAME')


def euler_notice(case, scope):
    def get(key):
        return case.get(key, scope).value
    if get('SOLVER') != 'EULER' or not get('AXISYMMETRIC'):
        return None
    if get('BODY_FORCE') or get('GRID_MOVEMENT') == 'ROTATING_FRAME':
        return ('Axisymmetric Euler with body force or a rotating frame uses a different '
                'source selection in SU2 8.6.0. Verify the source terms for this combination.')
    if not uses_ideal_source(case, scope):
        return ('Axisymmetric Euler failed for standard air and ideal gas in SU2 8.6.0. '
                'This fluid uses a different source calculation. Verify it on your solver build.')
    return ('Axisymmetric Euler with standard air or ideal gas crashed in the SU2 8.6.0 '
            'radial velocity gradient calculation. A dry check can pass before this failure. '
            'Verify a corrected solver build before relying on iterations. '
            'Changing to planar or viscous flow changes the physics.')
