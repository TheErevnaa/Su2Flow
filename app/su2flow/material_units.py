"""Library values in the unit system of the case.

The library holds SI values. SU2 8.6.0 accepts US units only with STANDARD_AIR (CConfig.cpp 4554), and never for
incompressible flow (CConfig.cpp 5604), so conversion matters for Sutherland viscosity, the Prandtl number and solids.
"""
FOOT, RANKINE = .3048, 1.8                          # m in one foot, rankine in one kelvin
FORCE = 4.4482216152605                             # N in one lbf
SLUG = FORCE/FOOT                                   # kg in one slug
FACTORS = {
    'density': FOOT**3/SLUG, 'specific_heat': 1/(FOOT**2*RANKINE), 'gas_constant': 1/(FOOT**2*RANKINE),
    'dynamic_viscosity': FOOT**2/FORCE, 'temperature': RANKINE, 'thermal_conductivity': 1/(FORCE*RANKINE),
    'pressure': FOOT**2/FORCE, 'thermal_expansion': 1/RANKINE}
KEYS = {'INC_DENSITY_INIT': 'density', 'MATERIAL_DENSITY': 'density', 'SPECIFIC_HEAT_CP': 'specific_heat',
        'GAS_CONSTANT': 'gas_constant', 'MU_CONSTANT': 'dynamic_viscosity', 'MU_REF': 'dynamic_viscosity',
        'MU_T_REF': 'temperature', 'SUTHERLAND_CONSTANT': 'temperature', 'CRITICAL_TEMPERATURE': 'temperature',
        'INC_TEMPERATURE_INIT': 'temperature', 'FREESTREAM_TEMPERATURE': 'temperature',
        'THERMAL_CONDUCTIVITY_CONSTANT': 'thermal_conductivity', 'CRITICAL_PRESSURE': 'pressure',
        'FREESTREAM_PRESSURE': 'pressure', 'ELASTICITY_MODULUS': 'pressure', 'THERMAL_EXPANSION_COEFF': 'thermal_expansion',
        'MATERIAL_THERMAL_EXPANSION_COEFF': 'thermal_expansion'}
NAMES = {'density': 'slug/ft³', 'specific_heat': 'ft·lbf/(slug·R)', 'gas_constant': 'ft·lbf/(slug·R)',
         'dynamic_viscosity': 'lbf·s/ft²', 'temperature': 'R', 'thermal_conductivity': 'lbf/(s·R)', 'pressure': 'lbf/ft²',
         'thermal_expansion': '1/R'}


def us(case, scope):
    return case.get('SYSTEM_MEASUREMENTS', scope).value == 'US'


def unit(case, scope, key, si):
    """The unit in which the case holds this setting."""
    return NAMES[KEYS[key]] if us(case, scope) and key in KEYS else si


def to_case(case, scope, key, value):
    """An SI library value as the case writes it."""
    return float(value)*FACTORS[KEYS[key]] if us(case, scope) and key in KEYS else value


def to_si(case, scope, key, value):
    return float(value)/FACTORS[KEYS[key]] if us(case, scope) and key in KEYS else value


def state(case, scope):
    """Initial or freestream temperature of the case in kelvin, or None."""
    key = 'INC_TEMPERATURE_INIT' if str(case.get('SOLVER', scope).value).startswith('INC_') else 'FREESTREAM_TEMPERATURE'
    value = case.get(key, scope).value
    return float(to_si(case, scope, key, value)) if value is not None else None
