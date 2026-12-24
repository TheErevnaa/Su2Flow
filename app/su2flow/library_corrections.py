"""Corrections of wrong library values, applied when a record is read. The library files stay unchanged.

A project keeps the numbers it already holds. Review of 23 December 2026, evidence in
verification/migration-22/people/materials/review.csv and people/materials2/review.csv.
"""
from functools import lru_cache
import math
import numpy as np

from .library_withheld import ROWS as WITHHELD

ISOBAR = 'The isobar of the same record, checked with CoolProp 7.1.0'
COOLPROP = 'http://www.coolprop.org'
CHANGES = 'https://coolprop.org/_sources/coolprop/changelog.rst.txt'
HFE_NU = 'https://doi.org/10.1021/acs.jced.5b00691'
GUESSES = 'https://raw.githubusercontent.com/CoolProp/CoolProp/v8.0.0/dev/incompressible_liquids/json/Acetone.json'
ASHRAE_BOTH = 'https://www.ashrae.org/File%20Library/Technical%20Resources/Publication%20Errata%20and%20Updates/PHVAC2009.pdf ; https://help.iesve.com/ve2023/table_6_thermal_conductivity__specific_heat_capacity_and_density.htm'
ASHRAE = 'https://www.ashrae.org/File%20Library/Technical%20Resources/Publication%20Errata%20and%20Updates/PHVAC2009.pdf'
STATE = 'The single state was interpolated across the boiling line. The record\'s own line at this pressure gives the new value.'
ODP = 'Placeholder for a missing value.'
PCL = 'The viscosity was stored 100 times too large. CoolProp 8.1.0 corrects the same error.'
HFE2 = 'The source lists kinematic viscosity in mm²/s. It was stored as dynamic viscosity. The density of the record converts it.'
HFE = ('Conductivity is stored as .97 W/(m K). The maker gives .069. Viscosity and density differ from measured values by '
       'up to 66 % and 7 %. Use INCOMP_HFE2, the same liquid.')
GUESS = ('The stored viscosity comes from the starting guess of an unfinished fit and is about 20 % above measured values. '
         'CoolProp 8.0.0 has no viscosity data for this liquid.')
RISES = 'The fitted viscosity rises on heating above this temperature. No liquid of this kind does that.'
MIXTURE = ('The library {} of this mixture is wrong at {:.5g}–{:.5g} K and is not offered there. CoolProp estimates it from the '
           'components at a density where they are not liquid.')

# id, category, path in the record, stored value, corrected value (None: no value), unit, reason, source
ROWS = (
    ('R123', 'fluid/pure', 'derived.liquid.rho', 682.288392, 1463.91816, 'kg/m3', STATE, ISOBAR),
    ('R123', 'fluid/pure', 'derived.liquid.cp', 845.354081, 1019.56754, 'J/(kg K)', STATE, ISOBAR),
    ('R123', 'fluid/pure', 'derived.liquid.cv', 663.855076, 705.403067, 'J/(kg K)', STATE, ISOBAR),
    ('R123', 'fluid/pure', 'derived.liquid.a', 395.692427, 703.475316, 'm/s', STATE, ISOBAR),
    ('R123', 'fluid/pure', 'derived.liquid.beta', 0.00288903122, 0.00175430115, '1/K', STATE, ISOBAR),
    ('R123', 'fluid/pure', 'derived.liquid.mu', 0.000200040877, 0.000417597783, 'Pa s', STATE, ISOBAR),
    ('R123', 'fluid/pure', 'derived.liquid.kappa', 0.0404067739, 0.0764212312, 'W/(m K)', STATE, ISOBAR),
    ('R123', 'fluid/pure', 'derived.liquid.nu', 2.93191089e-07, 2.85260333e-07, 'm2/s', STATE, ISOBAR),
    ('R123', 'fluid/pure', 'derived.liquid.Pr', 4.18507481, 5.57134632, '', STATE, ISOBAR),
    ('R123', 'fluid/pure', 'derived.liquid.h', 317029.783, 225142.277, 'J/kg', STATE, ISOBAR),
    ('R123', 'fluid/pure', 'derived.liquid.s', 1396.62488, 1087.89326, 'J/(kg K)', STATE, ISOBAR),
    ('R1233zd_E_', 'fluid/pure', 'derived.gas.rho', 47.5915771, 5.54537955, 'kg/m3', STATE, ISOBAR),
    ('R1233zd_E_', 'fluid/pure', 'derived.gas.cp', 812.335544, 799.653931, 'J/(kg K)', STATE, ISOBAR),
    ('R1233zd_E_', 'fluid/pure', 'derived.gas.cv', 726.502365, 723.297868, 'J/(kg K)', STATE, ISOBAR),
    ('R1233zd_E_', 'fluid/pure', 'derived.gas.a', 157.807966, 139.286156, 'm/s', STATE, ISOBAR),
    ('R1233zd_E_', 'fluid/pure', 'derived.gas.beta', 0.0037509993, 0.00382023902, '1/K', STATE, ISOBAR),
    ('R1233zd_E_', 'fluid/pure', 'derived.gas.h', 414300.362, 420691.352, 'J/kg', STATE, ISOBAR),
    ('R1233zd_E_', 'fluid/pure', 'derived.gas.s', 1738.33928, 1759.61855, 'J/(kg K)', STATE, ISOBAR),
    ('Air_mix', 'fluid/mixture', 'derived.liquid.rho', 543.236024, 917.138428, 'kg/m3', STATE, ISOBAR),
    ('Air_mix', 'fluid/mixture', 'derived.liquid.cp', 1556.17842, 1920.79877, 'J/(kg K)', STATE, ISOBAR),
    ('Air_mix', 'fluid/mixture', 'derived.liquid.cv', 975.895682, 1099.24384, 'J/(kg K)', STATE, ISOBAR),
    ('Air_mix', 'fluid/mixture', 'derived.liquid.beta', 0.00861252953, 0.00472576311, '1/K', STATE, ISOBAR),
    ('Air_mix', 'fluid/mixture', 'derived.liquid.mu', 0.000217578367, 0.000252741476, 'Pa s', STATE, ISOBAR),
    ('Air_mix', 'fluid/mixture', 'derived.liquid.kappa', 0.112114103, 0.172831289, 'W/(m K)', STATE, ISOBAR),
    ('Air_mix', 'fluid/mixture', 'derived.liquid.nu', 4.00522714e-07, 2.75576149e-07, 'm2/s', STATE, ISOBAR),
    ('Air_mix', 'fluid/mixture', 'derived.liquid.Pr', 3.020055, 2.80889831, '', STATE, ISOBAR),
    ('Air_mix', 'fluid/mixture', 'derived.liquid.h', -71355.0708, -143517.273, 'J/kg', STATE, ISOBAR),
    ('Air_mix', 'fluid/mixture', 'derived.liquid.s', 3633.03899, 2744.54651, 'J/(kg K)', STATE, ISOBAR),
    ('Hydrogen', 'fluid/pure', 'derived.liquid.rho', 74.2968637, 74.451889, 'kg/m3', STATE, ISOBAR),
    ('Hydrogen', 'fluid/pure', 'derived.liquid.cp', 8214.05402, 8103.63038, 'J/(kg K)', STATE, ISOBAR),
    ('Hydrogen', 'fluid/pure', 'derived.liquid.cv', 5406.94216, 5416.28223, 'J/(kg K)', STATE, ISOBAR),
    ('Hydrogen', 'fluid/pure', 'derived.liquid.a', 1203.86572, 1207.02051, 'm/s', STATE, ISOBAR),
    ('Hydrogen', 'fluid/pure', 'derived.liquid.beta', 0.0131018179, 0.0127551565, '1/K', STATE, ISOBAR),
    ('Hydrogen', 'fluid/pure', 'derived.liquid.mu', 1.94111795e-05, 1.84030905e-05, 'Pa s', STATE, ISOBAR),
    ('Hydrogen', 'fluid/pure', 'derived.liquid.kappa', 0.100963153, 0.101643845, 'W/(m K)', STATE, ISOBAR),
    ('Hydrogen', 'fluid/pure', 'derived.liquid.nu', 2.61265127e-07, 2.47180974e-07, 'm2/s', STATE, ISOBAR),
    ('Hydrogen', 'fluid/pure', 'derived.liquid.Pr', 1.57923433, 1.46719993, '', STATE, ISOBAR),
    ('Hydrogen', 'fluid/pure', 'derived.liquid.h', -29105.0234, -30302.363, 'J/kg', STATE, ISOBAR),
    ('Hydrogen', 'fluid/pure', 'derived.liquid.s', -1635.33021, -1623.30797, 'J/(kg K)', STATE, ISOBAR),
    ('OrthoHydrogen', 'fluid/pure', 'derived.liquid.rho', 74.2959875, 74.434906, 'kg/m3', STATE, ISOBAR),
    ('OrthoHydrogen', 'fluid/pure', 'derived.liquid.cp', 8258.91846, 8130.22511, 'J/(kg K)', STATE, ISOBAR),
    ('OrthoHydrogen', 'fluid/pure', 'derived.liquid.cv', 5400.34769, 5428.56641, 'J/(kg K)', STATE, ISOBAR),
    ('OrthoHydrogen', 'fluid/pure', 'derived.liquid.a', 1205.79349, 1208.3175, 'm/s', STATE, ISOBAR),
    ('OrthoHydrogen', 'fluid/pure', 'derived.liquid.beta', 0.0132430044, 0.0127701117, '1/K', STATE, ISOBAR),
    ('OrthoHydrogen', 'fluid/pure', 'derived.liquid.h', 415929.001, 414810.094, 'J/kg', STATE, ISOBAR),
    ('OrthoHydrogen', 'fluid/pure', 'derived.liquid.s', 15421.6857, 15439.0899, 'J/(kg K)', STATE, ISOBAR),
    ('R1233zd_E_', 'fluid/pure', 'constants.ODP', 99999999.0, None, '', ODP, COOLPROP),
    ('INCOMP_PCL', 'fluid/incompressible', 'derived.liquid.mu', 0.159160922, 0.00159160922, 'Pa s', PCL, CHANGES),
    ('INCOMP_PCL', 'fluid/incompressible', 'derived.liquid.nu', 0.000205567872, 2.05567872e-06, 'm2/s', PCL, CHANGES),
    ('INCOMP_PCL', 'fluid/incompressible', 'derived.liquid.Pr', 2173.95578, 21.7395578, '', PCL, CHANGES),
    ('INCOMP_HFE2', 'fluid/incompressible', 'derived.liquid.mu', 0.000371629099, 0.000550596364, 'Pa s', HFE2, HFE_NU),
    ('INCOMP_HFE2', 'fluid/incompressible', 'derived.liquid.nu', 2.50833815e-07, 3.71629097e-07, 'm2/s', HFE2, HFE_NU),
    ('INCOMP_HFE2', 'fluid/incompressible', 'derived.liquid.Pr', 6.38756984, 9.46366347, '', HFE2, HFE_NU),
    ('INCOMP_HFE', 'fluid/incompressible', 'derived.liquid.rho', 1548.52372, None, 'kg/m3', HFE, HFE_NU),
    ('INCOMP_HFE', 'fluid/incompressible', 'derived.liquid.beta', 0.000593138268, None, '1/K', HFE, HFE_NU),
    ('INCOMP_HFE', 'fluid/incompressible', 'derived.liquid.mu', 0.000918435709, None, 'Pa s', HFE, HFE_NU),
    ('INCOMP_HFE', 'fluid/incompressible', 'derived.liquid.nu', 5.93104061e-07, None, 'm2/s', HFE, HFE_NU),
    ('INCOMP_HFE', 'fluid/incompressible', 'derived.liquid.kappa', 0.968112191, None, 'W/(m K)', HFE, HFE_NU),
    ('INCOMP_HFE', 'fluid/incompressible', 'derived.liquid.Pr', 1.07000694, None, '', HFE, HFE_NU),
    ('INCOMP_Acetone', 'fluid/incompressible', 'derived.liquid.mu', 0.000370572584, None, 'Pa s', GUESS, GUESSES),
    ('INCOMP_Acetone', 'fluid/incompressible', 'derived.liquid.nu', 4.71571645e-07, None, 'm2/s', GUESS, GUESSES),
    ('particleboard_high_density', 'solid', 'constants.kappa', 1.18, 0.17, 'W/(m K)',
     'Inch-pound number 1.18 stored without conversion. 1.18 x 0.14423 = 0.170', ASHRAE_BOTH),
    ('particleboard_high_density', 'solid', 'models.constIsoSolid.kappa', 1.18, 0.17, 'W/(m K)',
     'Inch-pound number 1.18 stored without conversion. 1.18 x 0.14423 = 0.170', ASHRAE_BOTH),
    ('particleboard_underlayment', 'solid', 'constants.kappa', 0.013032786885245902, 0.11, 'W/(m K)',
     'Resistance stored as its reciprocal. R 0.82 h ft2 F/Btu = 0.1444 m2 K/W over 15.9 mm gives 0.110', ASHRAE),
    ('particleboard_underlayment', 'solid', 'models.constIsoSolid.kappa', 0.0130327869, 0.11, 'W/(m K)',
     'Resistance stored as its reciprocal. R 0.82 h ft2 F/Btu = 0.1444 m2 K/W over 15.9 mm gives 0.110', ASHRAE),
    ('gypsum_or_plaster_board', 'solid', 'constants.cp', 1880.0, 1150.0, 'J/(kg K)',
     'Cp exchanged with fibre/cement board 300 kg/m3. Source 0.27 Btu/(lb F) = 1130, SI value of the pair 1150', ASHRAE),
    ('gypsum_or_plaster_board', 'solid', 'models.eConst.Cv', 1880.0, 1150.0, 'J/(kg K)',
     'Cp exchanged with fibre/cement board 300 kg/m3. Source 0.27 Btu/(lb F) = 1130, SI value of the pair 1150', ASHRAE),
    ('board_fiber_cement_300_kgm3', 'solid', 'constants.cp', 1150.0, 1880.0, 'J/(kg K)',
     'Cp exchanged with gypsum board. Source 0.45 Btu/(lb F) = 1884, SI value of the pair 1880', ASHRAE),
    ('board_fiber_cement_300_kgm3', 'solid', 'models.eConst.Cv', 1150.0, 1880.0, 'J/(kg K)',
     'Cp exchanged with gypsum board. Source 0.45 Btu/(lb F) = 1884, SI value of the pair 1880', ASHRAE),
    ('asphalt_roll_roofing', 'solid', 'constants.rho', 920.0, 1120.0, 'kg/m3',
     'Source 70 lb/ft3 = 1121 kg/m3', ASHRAE),
    ('asphalt_shingles', 'solid', 'constants.rho', 920.0, 1120.0, 'kg/m3',
     'Source 70 lb/ft3 = 1121 kg/m3', ASHRAE),
    ('built_up_roofing', 'solid', 'constants.rho', 920.0, 1120.0, 'kg/m3',
     'Source 70 lb/ft3 = 1121 kg/m3', ASHRAE),
    ('asbestos_cement_shingles', 'solid', 'constants.rho', 1120.0, 1920.0, 'kg/m3',
     'Source 120 lb/ft3 = 1922 kg/m3', ASHRAE),
    ('pvc_rubber_floor_covering_terrazzo', 'solid', 'constants.kappa', 0.4, 1.8, 'W/(m K)',
     '0.4 belongs to the PVC and rubber row. Terrazzo R 0.08 h ft2 F/Btu over 1 inch gives 1.80', ASHRAE_BOTH),
    ('pvc_rubber_floor_covering_terrazzo', 'solid', 'models.constIsoSolid.kappa', 0.4, 1.8, 'W/(m K)',
     '0.4 belongs to the PVC and rubber row. Terrazzo R 0.08 h ft2 F/Btu over 1 inch gives 1.80', ASHRAE_BOTH),
)
# Properties without usable values above a temperature in K. All other records of the 66 fits keep their range.
LIMITS = {'INCOMP_HCB': (('mu',), 330.9, RISES), 'INCOMP_HCM': (('mu',), 351.6, RISES),
          'INCOMP_HFE': (('rho', 'mu', 'kappa'), 0., HFE), 'INCOMP_Acetone': (('mu',), 0., GUESS)}
SCALED = {'INCOMP_PCL': PCL, 'INCOMP_HFE2': HFE2}       # viscosity
# Density and heat capacity fits of fluids that miss their own data by more than this, most of them through wrong points
# that library_points drops today. The largest stated errors are 1 (a fit near zero or far too large) and 48270.
MISFIT = .25
FITS = ('hPolynomial', 'ePolynomial', 'icoPolynomial', 'rPolynomial', 'hIcoTabulated', 'eIcoTabulated', 'icoTabulated')
NAMES = dict(mu='viscosity', kappa='conductivity')


@lru_cache(maxsize=1)
def _rows():
    rows = {}
    for material, _, path, old, new, _, reason, _ in ROWS:
        rows.setdefault(material, []).append((path.split('.'), old, new, reason))
    return rows


@lru_cache(maxsize=1)
def _spans():
    spans = {}
    for material, phase, pressure, prop, low, high, _ in WITHHELD:
        spans.setdefault(material, []).append((phase, pressure, prop, low, high))
    return spans


# ------------------------------------------------------------------ records
def _set(data, path, old, new):
    """Replace one number, only where the record still holds the reviewed one."""
    at = data
    for key in path[:-1]:
        at = at.get(key) if isinstance(at, dict) else None
    if isinstance(at, dict) and at.get(path[-1]) == old:
        at[path[-1]] = new
        return True
    return False


def _pcl(key, model):
    """Viscosity over 100 in every form. The logarithmic forms start with a constant."""
    if key.endswith('.const'):
        model.update(mu=model['mu']/100, Pr=model['Pr']/100)
    elif key.endswith('.polynomial'):
        model['muCoeffs'] = [c/100 for c in model['muCoeffs']]
    else:
        for name in ('muCoeffs', 'muLogCoeffs'):
            if name in model:
                model[name] = [model[name][0]-math.log(100), *model[name][1:]]


def _models(material, models):
    for key, model in models.items():
        if not isinstance(model, dict) or model.get('invalid'):
            continue
        transport, table = model.get('category') == 'transport', key.endswith('.icoTabulatedTransport')
        if material == 'INCOMP_PCL' and transport:
            _pcl(key, model)
        elif material == 'INCOMP_HFE2' and transport and not table:
            model['invalid'] = HFE2
        elif material == 'INCOMP_HFE' and (transport or model.get('category') == 'eos'):
            model['invalid'] = HFE
        elif material in ('INCOMP_HCB', 'INCOMP_HCM') and transport:
            if key.endswith('.const'):
                model['invalid'] = RISES
            else:
                model['T_range'] = [model['T_range'][0], LIMITS[material][1]]
        elif transport and key.startswith('liquid.'):
            reason = _overlap(material, model)
            if reason:
                model['invalid'] = reason


def _overlap(material, model):
    p, t = model.get('p'), model.get('T_range') or (0, math.inf)
    ends = (min(p), max(p)) if isinstance(p, list) else (p or 0, p or math.inf)
    for phase, pressure, prop, low, high in _spans().get(material, ()):
        if phase == 'liquid' and ends[0] <= pressure <= ends[1] and low <= t[1] and high >= t[0]:
            return MIXTURE.format(NAMES[prop], low, high)
    return ''


def _misfits(models):
    for key, model in models.items():
        if isinstance(model, dict) and key.rpartition('.')[2] in FITS and not model.get('invalid'):
            error = max(model.get(k) or 0 for k in ('max_rel_err', 'max_rel_err_cp'))
            if error > MISFIT:
                model['invalid'] = (f'This stored fit misses its own data by up to {100*error:.3g} %.' if error < .9 else
                                    'This stored fit misses its own data altogether.')+' Use the property data.'


def record(data):
    """A freshly read library record, corrected in place. Records without a finding stay as they are."""
    material = data.get('id')
    rows = [reason for path, old, new, reason in _rows().get(material, ()) if _set(data, path, old, new)]
    if material in SCALED or material in LIMITS or material in _spans():
        _models(material, data.get('models') or {})
    if str(data.get('category')).startswith('fluid/'):
        _misfits(data.get('models') or {})
    state = (data.get('derived') or {}).get('liquid')
    if isinstance(state, dict):
        for phase, pressure, prop, low, high in _spans().get(material, ()):
            if phase == 'liquid' and pressure == state.get('p') and low <= state['T'] <= high:
                state.update({k: None for k in ((prop, 'nu', 'Pr') if prop == 'mu' else (prop, 'Pr'))})
    notes = [r for r in dict.fromkeys(rows) if r != ODP]
    if material in LIMITS and LIMITS[material][1]:
        notes.append(f'The viscosity ends at {LIMITS[material][1]:g} K. '+LIMITS[material][2])
    if notes:
        quality = data.setdefault('quality', {})
        quality['cautions'] = [*(quality.get('cautions') or []), *(f'Corrected in SU2Flow: {n}' for n in notes)]
    return data


# ------------------------------------------------------------------ tables
def grid(material, data):
    """The one-dimensional table of an incompressible liquid with corrected values."""
    if material not in SCALED and material not in LIMITS:
        return data
    data = dict(data)
    for key, hot in ((k, k+'_hp') for k in ('rho', 'mu', 'kappa')):
        for name, rho in ((key, 'rho'), (hot, 'rho_hp')):
            if name not in data:
                continue
            if key == 'mu' and material == 'INCOMP_PCL':
                data[name] = np.asarray(data[name], float)/100
            elif key == 'mu' and material == 'INCOMP_HFE2':
                data[name] = np.asarray(data[name], float)*np.asarray(data.get(rho, data['rho']), float)/1000
            elif material in LIMITS and key in LIMITS[material][0]:
                data[name] = np.where(np.asarray(data['T']) > LIMITS[material][1], np.nan, data[name])
    return data


def array(material, key, value, read):
    """One table of a library model. `read` returns another array of the same file."""
    if key.endswith('icoTabulatedTransport.mu.y'):
        if material == 'INCOMP_PCL':
            return np.asarray(value, float)/100
        if material == 'INCOMP_HFE2':
            rho = np.interp(read(key[:-1]+'T'), read('liquid.icoTabulated.rho.T'), read('liquid.icoTabulated.rho.y'))
            return np.asarray(value, float)*rho/1000
    return value


def withhold(data, material, phase, pressure):
    """A copy of one isobar with withheld mixture values as NaN."""
    rows = [r for r in _spans().get(material, ()) if r[0] == phase and math.isclose(r[1], pressure, rel_tol=1e-9)]
    if not rows:
        return data
    data, t = dict(data), np.asarray(data['T'], float)
    for _, _, prop, low, high in rows:
        if prop in data:
            data[prop] = np.where((t >= low) & (t <= high), np.nan, data[prop])
    return data


# ------------------------------------------------------------------ messages
def reason(material, phase, pressure, keys, minimum, maximum):
    """Why part of this interval has no mixture value, or an empty text."""
    return ' '.join(MIXTURE.format(NAMES[prop], low, high)
                    for state, p, prop, low, high in _spans().get(material, ())
                    if (state, p) == (phase, pressure) and prop in keys and low <= maximum and high >= minimum)


def changed(material, keys, maximum=math.inf):
    """Why this incompressible liquid now gives another value or none, or an empty text."""
    if material in SCALED and 'mu' in keys:
        return SCALED[material]
    if material in LIMITS and set(keys) & set(LIMITS[material][0]) and maximum > LIMITS[material][1]:
        return LIMITS[material][2]
    return ''
