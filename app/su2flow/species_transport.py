"""Species diffusion settings of SU2 8.6.0. The library has no diffusion data, so every value comes from the user.

CConstantSchmidt.hpp: D = mu/(rho Sc). CConstantLewisDiffusivity.hpp: D = kappa/(Le rho cp).
CConfig.cpp 6031 to 6044: a constant diffusivity must be written, and CONSTANT_LEWIS needs one more value than SPECIES_INIT.
"""
import math

MODELS = {'CONSTANT_DIFFUSIVITY': 'DIFFUSIVITY_CONSTANT', 'CONSTANT_SCHMIDT': 'SCHMIDT_NUMBER_LAMINAR',
          'CONSTANT_LEWIS': 'CONSTANT_LEWIS_NUMBER', 'UNITY_LEWIS': None}


def positive(value, label):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError(f'{label} must be a positive number.')
    return float(value)


def convert(quantity, value, density, viscosity=None, conductivity=None, heat_capacity=None):
    """Diffusivity, Schmidt and Lewis number at one stated gas condition."""
    value, rho = positive(value, quantity), positive(density, 'density')
    momentum = None if viscosity is None else positive(viscosity, 'viscosity')/rho
    if (conductivity is None) != (heat_capacity is None):
        raise ValueError('Give conductivity and heat capacity together.')
    heat = None if conductivity is None else positive(conductivity, 'conductivity')/(rho*positive(heat_capacity, 'heat capacity'))
    if quantity == 'diffusivity':
        d = value
    elif quantity == 'schmidt':
        if momentum is None:
            raise ValueError('A Schmidt number needs the viscosity.')
        d = momentum/value
    elif quantity == 'lewis':
        if heat is None:
            raise ValueError('A Lewis number needs the conductivity and heat capacity.')
        d = heat/value
    else:
        raise ValueError('Start from diffusivity, schmidt or lewis.')
    return dict(diffusivity=d, schmidt=None if momentum is None else momentum/d, lewis=None if heat is None else heat/d)


def rows(case, scope, model, values, turbulent):
    """Field edits for one scope, plus notes."""
    def value(key):
        return case.get(key, scope).value
    if value('KIND_SCALAR_MODEL') != 'SPECIES_TRANSPORT':
        raise ValueError('Turn on species transport first. Other cases have no species diffusion.')
    if value('FLUID_MODEL') in ('FLUID_CANTERA', 'FLUID_FLAMELET'):
        raise ValueError(f"{value('FLUID_MODEL')} takes its diffusivity from its own data.")
    if model not in MODELS:
        raise ValueError('Use one of these models: '+', '.join(MODELS)+'.')
    if not isinstance(values, list):
        raise ValueError('Supply values as a list of numbers.')
    count = len(value('SPECIES_INIT') or ())
    if not count:
        raise ValueError('Set SPECIES_INIT first.')
    need = {'UNITY_LEWIS': 0, 'CONSTANT_LEWIS': count+1}.get(model, 1)
    if len(values) != need:
        raise ValueError(f'{model} needs {need} value{"" if need == 1 else "s"} here, not {len(values)}.')
    values = [positive(v, f'{MODELS[model]} value {i}') for i, v in enumerate(values, 1)]
    result, notes = [dict(key='DIFFUSIVITY_MODEL', value=model, raw=True, scope=scope)], []
    if values:
        text = ', '.join(f'{v:.17g}' for v in values)
        result.append(dict(key=MODELS[model], value=f'( {text} )' if model == 'CONSTANT_LEWIS' else text, raw=True, scope=scope))
    if turbulent is not None:
        if value('SOLVER') not in ('RANS', 'INC_RANS'):
            raise ValueError('The turbulent Schmidt number needs a RANS solver.')
        result.append(dict(key='SCHMIDT_NUMBER_TURBULENT', value=f'{positive(turbulent, "turbulent Schmidt number"):.17g}',
                           raw=True, scope=scope))
    if model == 'CONSTANT_LEWIS':
        if value('FLUID_MODEL') == 'FLUID_MIXTURE':
            notes.append('The last value belongs to the remaining species.')
        elif len(set(values)) > 1:
            notes.append('The solver uses only the first value unless FLUID_MODEL= FLUID_MIXTURE (CFluidModel.cpp 165).')
    elif count > 1 and model != 'UNITY_LEWIS':
        notes.append('The solver uses this one value for every species.')
    return result, notes
