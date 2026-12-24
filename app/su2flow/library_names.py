"""Plain names for the property models that a material library entry stores."""
FORMS = {
    'rhoConst': 'Constant density', 'Boussinesq': 'Boussinesq density', 'perfectGas': 'Ideal gas',
    'incompressiblePerfectGas': 'Ideal gas at a fixed pressure', 'PengRobinsonGas': 'Peng-Robinson gas',
    'icoPolynomial': 'Polynomial density', 'rPolynomial': 'Reciprocal polynomial density',
    'perfectFluid': 'Compressible liquid', 'adiabaticPerfectFluid': 'Adiabatic compressible liquid',
    'icoTabulated': 'Density table', 'rhoTabulated': 'Density table over pressure and temperature',
    'hConst': 'Constant Cp', 'eConst': 'Constant Cv', 'hPolynomial': 'Polynomial Cp', 'ePolynomial': 'Polynomial Cv',
    'janaf': 'NASA polynomial Cp', 'hIcoTabulated': 'Cp table', 'eIcoTabulated': 'Cv table',
    'hTabulated': 'Cp table over pressure and temperature', 'eTabulated': 'Cv table over pressure and temperature',
    'const': 'Constant viscosity and conductivity', 'polynomial': 'Polynomial viscosity and conductivity',
    'sutherland': 'Sutherland viscosity', 'Andrade': 'Andrade viscosity', 'logPolynomial': 'Logarithmic polynomial viscosity and conductivity',
    'icoTabulatedTransport': 'Viscosity and conductivity table',
    'tabulated': 'Viscosity and conductivity table over pressure and temperature',
    'constIsoSolid': 'Constant conductivity', 'constAnisoSolid': 'Direction-dependent conductivity',
    'polynomialSolid': 'Polynomial conductivity', 'solidDisplacement': 'Elastic constants', 'liquidProperties': 'Liquid property functions',
    'Antoine': 'Antoine', 'AntoineExtended': 'Extended Antoine', 'function1Temperature': 'Temperature table',
    'function1': 'Pressure table', 'constant': 'Constant', 'temperatureDependent': 'Function of temperature', 'constants': 'Listed constants'}
FAMILIES = {'saturation': 'Saturation pressure', 'surfaceTension': 'Surface tension', 'mechanical': 'Elastic properties'}


def title(key):
    """liquid.hConst is shown as Constant Cp · liquid."""
    if key.startswith('isobar/'):
        return f'Property data at {key[7:]} Pa'
    head, _, form = key.rpartition('.')
    parts = [FORMS.get(form, form[:1].upper()+form[1:])]
    for part in head.replace('x=', '\0').split('\0') if head else ():
        part = part.strip('.')
        if not part:
            continue
        number, _, phase = part.rpartition('.') if part[0].isdigit() else ('', '', part)
        parts += [f'fraction {number}'] if number else []
        parts.append(FAMILIES.get(phase, phase))
    return ' · '.join(parts)
