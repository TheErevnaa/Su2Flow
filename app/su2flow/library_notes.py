"""What a user should know about the library data inside the interval of a fit."""
import numpy as np

# ln of the change from one stored point to the next. Away from the critical region no line of the library reaches it.
STEPS = dict(rho=.15, cp=.3, cv=.3, mu=.3, kappa=.3)
NAMES = dict(rho='density', cp='Cp', cv='Cv', mu='viscosity', kappa='conductivity')


def steps(data, keys, minimum, maximum):
    """One sentence per property that changes abruptly between neighbouring points inside the interval."""
    found = []
    t = np.asarray(data['T'], float)
    inside = (t[1:] > minimum) & (t[:-1] < maximum)
    for key in keys:
        if key not in data or key not in STEPS:
            continue
        with np.errstate(all='ignore'):
            change = np.diff(np.log(np.asarray(data[key], float)))
        rows = np.flatnonzero(inside & (abs(change) > STEPS[key]))
        if len(rows):
            i = rows[abs(change[rows]).argmax()]
            cause = ('near the critical point' if key != 'mu' else 'in the cold liquid')
            found.append(f'The library {NAMES[key]} changes by {100*abs(np.expm1(change[i])):.0f}% between {t[i]:.4g} '
                         f'and {t[i+1]:.4g} K {cause}. One fit does not describe both sides.')
    return found


def bounds(material, phase, pressure, keys, minimum, maximum):
    """One sentence per property that lies outside the range of the mixture components, from library_bounds."""
    from .library_bounds import ROWS
    found = []
    for name, state, p, key, low, high, factor in ROWS:
        if (name, state, p) == (material, phase, pressure) and key in keys and low <= maximum and high >= minimum:
            side = f'up to {factor:.2g} times its largest' if factor > 1 else f'down to {factor:.2g} times its smallest'
            found.append(f'The library {NAMES[key]} of this mixture is {side} component value between {low:.4g} and '
                         f'{high:.4g} K. That is not physical. Use measured values there.')
    return found


def notes(material, phase, pressure, data, keys, minimum, maximum):
    return [*steps(data, keys, minimum, maximum), *bounds(material, phase, pressure, keys, minimum, maximum)]
