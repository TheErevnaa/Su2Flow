"""Names for the values of a list setting that has no named components, such as MU_CONSTANT or RK_ALPHA_COEFF.

What each place in the list means comes from SU2 8.6.0 (CConfig.cpp) and the relations in value_ranges.py.
"""
import re

FLUID = {'MOLECULAR_WEIGHT', 'MU_CONSTANT', 'MU_REF', 'MU_T_REF', 'SUTHERLAND_CONSTANT', 'PRANDTL_LAM', 'PRANDTL_TURB',
         'SPECIFIC_HEAT_CP', 'THERMAL_CONDUCTIVITY_CONSTANT'}
SOLID = {'ELASTICITY_MODULUS', 'POISSON_RATIO', 'MATERIAL_DENSITY', 'MATERIAL_THERMAL_EXPANSION_COEFF'}
SMOOTH = {'MG_PRE_SMOOTH', 'MG_POST_SMOOTH', 'MG_CORRECTION_SMOOTH'}
ORIGIN = {'REF_ORIGIN_MOMENT_X', 'REF_ORIGIN_MOMENT_Y', 'REF_ORIGIN_MOMENT_Z'}
NUMBERED = {
    'SPARK_REACTION_RATES': 'Scalar {0}', 'RK_ALPHA_COEFF': 'Stage {0}', 'MG_CFL_SCALING': 'Coarse level {0}',
    'OMEGA_HB': 'Time instance {0}', 'ELECTRIC_FIELD_CONST': 'Constant {0}', 'ELECTRIC_FIELD_MOD': 'Electric field {0}',
    'TOPOL_OPTIM_FILTER_RADIUS': 'Filter kernel {0}', 'TOPOL_OPTIM_KERNEL_PARAM': 'Filter kernel {0}',
    'DV_VALUE': 'Design value {0}', 'DV_VALUE_NEW': 'Design value {0}', 'DV_VALUE_OLD': 'Design value {0}',
    'MOVE_MOTION_ORIGIN': 'Moving boundary {0} (1 moves the origin, 0 keeps it)'}


def _entry(case, key, scope, index):
    """The entry of another list that belongs to this place, or ''. The last one repeats."""
    try:
        rows = case.get(key, scope).value or ()
    except (KeyError, ValueError):
        return ''
    rows = (rows,) if isinstance(rows, str) else tuple(rows)
    return str(getattr(rows[index], 'marker', rows[index])) if index < len(rows) else ''


def _count(case, key, scope):
    from .numeric_fields import components
    return len(components(case.get(key, scope).raw or ''))


def name(case, key, scope, index):
    """What value ``index`` (from 0) of ``key`` belongs to."""
    number = index+1
    if key in FLUID:
        if case.get('FLUID_MODEL', scope).value == 'FLUID_MIXTURE':
            from .plain_names import species
            return species(case, index, scope)
        one = 'Solid' if case.get('SOLVER', scope).value == 'HEAT_EQUATION' else 'Fluid'
        return one if index == 0 else f'{one} {number}'
    if key in SOLID:
        if index == 0 and case.get('SOLVER', scope).value == 'HEAT_EQUATION':
            return 'Solid'
        return f'Material region {number}'
    if key in SMOOTH:
        return 'Finest level' if index == 0 else f'Coarse level {index}'
    if key in ORIGIN:
        if index == 0 and _count(case, key, scope) < 2:
            return 'All monitored boundaries'
        marker = _entry(case, 'MARKER_MONITORING', scope, index)
        return f'Boundary {marker}' if marker else f'Monitored boundary {number}'
    if key == 'OBJECTIVE_WEIGHT':
        found = _entry(case, 'OBJECTIVE_FUNCTION', scope, index)
        return f'Weight of {found}' if found else f'Weight of objective {number}'
    if key == 'OUTPUT_WRT_FREQ':
        if index == 0 and _count(case, key, scope) < 2:
            return 'Interval of all output files'
        found = _entry(case, 'OUTPUT_FILES', scope, index)
        return f'Interval of {found}' if found else f'Interval of output file {number}'
    if key == 'CHT_INTERFACE_CONTACT_RESISTANCE':
        if index == 0 and _count(case, key, scope) < 2:
            return 'All interface pairs'
        from .contact_pairs import name as pair_name
        return pair_name(case, scope, index)
    if key.startswith('MULTIPOINT_'):
        return f'Operating point {number}'
    if key in ('FFD_FIX_I', 'FFD_FIX_J', 'FFD_FIX_K'):
        return f'{key[-1]} plane {number}'
    if key in NUMBERED:
        return NUMBERED[key].format(number)
    return f'Surplus value {number}'


def raised(text):
    """'kg/m^3' in a text as 'kg/m³'. A power of a number, such as 10^3, stays."""
    return re.sub(r'(?<=[A-Za-z])\^(?:\((-?[0-9]+)\)|(-?[0-9]+))(?![.0-9])',
                  lambda m: (m[1] or m[2]).translate(str.maketrans('-0123456789', '⁻⁰¹²³⁴⁵⁶⁷⁸⁹')), str(text))


def unit_text(unit):
    """'m^2*K/W' as the other forms write it: 'm²·K/W'."""
    return raised(unit).replace('*', '·')
