"""Parts of the library's solution records that a review against their sources found unusable.

The library files stay unchanged. Readers treat these points as missing, and no value is replaced.
Review of 23 December 2026. Evidence: verification/migration-22/people/materials2/review.csv.
"""
import numpy as np

TABLES = 'https://github.com/CoolProp/CoolProp/tree/master/dev/incompressible_liquids/CPIncomp/data/SecCool'
CODE = 'https://github.com/CoolProp/CoolProp/blob/master/dev/incompressible_liquids/CPIncomp/SecCoolFluids.py'
HEAT = ('cp', 'cv', 'h', 's', 'Pr', 'hf', 'sf', 'a')
ALL = ('rho', 'mu', 'kappa', 'nu', 'beta', *HEAT)
FLOW = ('mu', 'nu', 'Pr')
MELTING = 'The library Cp of this ice slurry is its heat of fusion, stored under the wrong name.'
# id: rows of (properties, smallest composition, first withheld temperature in K, reason, source)
ROWS = {
    'INCOMP_IceEA': [(HEAT, 0., 0., MELTING, CODE)],
    'INCOMP_IceNA': [(HEAT, 0., 0., MELTING, CODE)],
    'INCOMP_IcePG': [(HEAT, 0., 0., MELTING, CODE)],
    'INCOMP_MMG': [(ALL, .235, 0., 'Above 21 % the fit is not physical. It gives 7.9 Pa s for 30 % at 293 K, 7900 times water.',
                    'https://coolprop.sourceforge.net/_downloads/3f60e26eeef0be3d41f2bf5410c6456e/MMG2_fitreport.pdf')],
    'INCOMP_ZLC': [(FLOW, .57, 363.4, 'The fitted viscosity rises on heating. The source table falls.', TABLES),
                   (FLOW, .61, 359.7, 'The fitted viscosity rises on heating. The source table falls.', TABLES),
                   (FLOW, .65, 0., 'The 70 % column of the source viscosity table rises on heating, so the fit is not usable.', TABLES)],
    'INCOMP_ZMC': [(ALL, 0., 373.16, 'The source tables end at 373.15 K.', TABLES),
                   (FLOW, .65, 372.8, 'The fitted viscosity rises on heating. The source table falls.', TABLES),
                   (FLOW, .69, 372., 'The fitted viscosity rises on heating. The source table falls.', TABLES)],
}
# Freezing temperatures near 1e-10 K are placeholders of the generator, not data.
NO_FREEZING = ('INCOMP_LiBr', 'INCOMP_MITSW')


def withheld(material, prop, composition, temperature=None):
    """The reason when this property is withheld here, else an empty string. Without a temperature: for the whole range."""
    for props, low, start, reason, _ in ROWS.get(material, ()):
        if prop in props and (composition or 0.) >= low and (start == 0. if temperature is None else temperature >= start):
            return reason
    return ''


def mask(material, data):
    """Copy of the state arrays with every withheld point set to NaN."""
    if material not in ROWS:
        return data
    data = dict(data)
    for props, low, start, _, _ in ROWS[material]:
        points = (np.asarray(data['x'])[:, None] >= low) & (np.asarray(data['T'])[None, :] >= start)
        for key in props:
            for name in (key, key+'_hp'):
                if name in data and np.ndim(data[name]) >= 2:
                    where = points if np.ndim(data[name]) == 2 else np.broadcast_to(
                        points.reshape(points.shape+(1,)*(np.ndim(data[name])-2)), np.shape(data[name]))
                    if np.shape(where) == np.shape(data[name]):
                        data[name] = np.where(where, np.nan, data[name])
    return data


def record(data):
    """A library record without its withheld values. The models keep their numbers and are marked invalid."""
    material = data.get('id')
    if material in NO_FREEZING:
        data = dict(data, constants=dict(data['constants'], Tfreeze=None),
                    derived={k: v for k, v in data['derived'].items() if k != 'Tfreeze'})
    if material not in ROWS:
        return data
    derived, models = dict(data['derived']), dict(data['models'])
    for key, state in derived.items():
        if key.startswith('x=') and isinstance(state, dict) and isinstance(state.get('liquid'), dict):
            liquid = state['liquid']
            derived[key] = dict(state, liquid={k: None if v is not None and withheld(material, k, float(key[2:]), liquid['T'])
                                               else v for k, v in liquid.items()})
    for key, model in models.items():
        if not key.startswith('x=') or not isinstance(model, dict):
            continue
        prop = dict(thermo='cp', transport='mu').get(model.get('category'), 'rho')
        reason = withheld(material, prop, float(key[2:].split('.liquid.')[0]))
        if reason:
            models[key] = dict(model, invalid=reason)
    return dict(data, derived=derived, models=models)
