"""Bad points of the installed material library, found from the library's own data.

At some temperatures the generator stored another state than its neighbours: liquid density in a gas line, a heat
capacity of 1e7 J/(kg K), an estimated viscosity of 1e31 Pa s or a conductivity that starts near zero. Such points become NaN here, so every reader treats
them as missing. No value is replaced.
"""
import numpy as np

SLOPE = .1          # dh/dT and Cp of one pressure line, from one kept point to the next
RUN = 6             # points, the least that a fit in transport.py accepts
GAP = 24             # points, the longest row of bad points that a line continues across
STEEP, LIQUID, FAILED = 25000., 5000., 2100.      # K
CLIMB = .02         # 1/K
SPIKE = .2          # ln of the conductivity of one point against both neighbours
RELAXED = 1.5       # times the slope on the good side of a step, where the conductivity is accepted again
FIELDS = ('rho', 'cp', 'cv', 'mu', 'kappa', 'beta', 'a', 'h', 's')


def states(t, h, cp, rho=None):
    """True for points on a line where each enthalpy step equals the mean Cp times the temperature step.

    A line continues behind bad points when density and Cp stay within a factor of two. It is kept with RUN points,
    or with more than half of all points.
    """
    good = np.isfinite(h) & np.isfinite(cp) & (cp > 0)
    n = len(t)
    group = np.arange(n)
    for gap in range(1, min(GAP, n-1)+1):
        with np.errstate(all='ignore'):
            joined = abs((h[gap:]-h[:-gap])/(t[gap:]-t[:-gap])/(.5*(cp[gap:]+cp[:-gap]))-1) <= SLOPE
            if gap > 1:
                for y in (cp, rho):
                    if y is not None:
                        joined &= abs(np.log(y[gap:]/y[:-gap])) <= np.log(2)
        joined &= good[gap:] & good[:-gap]
        for i in np.flatnonzero(joined):
            a, b = group[i], group[i+gap]
            if a != b:
                group[group == b] = a
    size = np.bincount(group[good], minlength=n)
    result, taken = np.zeros(n, dtype=bool), []
    for name in np.argsort(-size, kind='stable'):
        if size[name] < RUN and 2*size[name] <= good.sum():
            break
        own = np.flatnonzero(good & (group == name))
        # A second line at the same temperatures is another state of the fluid. The longer line is kept.
        if all(own[-1] < a or own[0] > b for a, b in taken):
            taken.append((own[0], own[-1]))
            result[own] = True
    return result


def diverged(t, mu, rho):
    """True for the cold end of a line where an estimated viscosity runs away.

    ln(mu) rises there by more than STEEP times the change of 1/T while the density hardly changes. No pure fluid of
    the library comes near that. The end is counted up to where the rise is again that of a liquid, LIQUID.
    """
    result = np.zeros(len(t), dtype=bool)
    own = np.flatnonzero(np.isfinite(mu) & (mu > 0) & np.isfinite(rho))
    if len(own) < 2:
        return result
    rise = np.diff(np.log(mu[own]))/np.diff(1/t[own])
    still = abs(np.diff(np.log(rho[own]))) < .01*np.diff(own)
    steps = np.flatnonzero((rise > STEEP) & still)
    if len(steps):
        last = steps[-1]
        while last+1 < len(rise) and rise[last+1] > LIQUID and still[last+1]:
            last += 1
        result[:own[last]+1] = True
    return result


def failed(t, mu, rho):
    """True for viscosities of a liquid beside a stretch of good states where the estimate gave none.

    The estimate has a pole there. The stretch has RUN states, or half of it where LIQUID is exceeded as well. A run shorter than RUN is dropped. A longer one loses the end next to the stretch
    while ln(mu) changes by more than FAILED times the change of 1/T, which is over twice the value of a liquid.
    """
    result = np.zeros(len(t), dtype=bool)
    own = np.flatnonzero(np.isfinite(rho) & (rho > 0))
    if len(own) < RUN:
        return result
    has = np.isfinite(mu[own]) & (mu[own] > 0)
    x, y, z = t[own], np.log(np.where(has, mu[own], 1.)), np.log(rho[own])
    with np.errstate(all='ignore'):
        rise = np.diff(y)/np.diff(1/x)
        liquid = -np.gradient(z)/np.gradient(x)*x < .9        # an ideal gas has 1
    still = abs(np.diff(z)) < .01*np.diff(own)
    runs = np.flatnonzero(np.diff(np.r_[False, has, False])).reshape(-1, 2)
    for k, (a, b) in enumerate(runs):
        below = a-(runs[k-1][1] if k else 0) >= RUN
        above = (runs[k+1][0] if k+1 < len(runs) else len(own))-b >= RUN
        few = a-(runs[k-1][1] if k else 0) >= RUN//2 and b-a >= RUN and liquid[a:a+RUN].all() \
            and bool((rise[a:a+RUN] > LIQUID).any())
        below, above = few or below and liquid[a:min(b, a+RUN)].all(), above and liquid[max(a, b-RUN):b].all()
        if b-a < RUN and (below or above):
            result[own[a:b]] = True
            continue
        if below:
            steep = np.flatnonzero((rise[a:b-1] > LIQUID) & still[a:b-1])
            i = a+(steep[-1]+1 if len(steep) else 0)
            while i < b-1 and rise[i] > FAILED and still[i]:
                i += 1
            result[own[a:i]] = True
        if above:
            i = b-1
            while i > a and rise[i-1] > FAILED and still[i-1]:
                i -= 1
            result[own[i+1:b]] = True
    return result


def climbs(t, kappa, rho):
    """True for the cold end of a line where an estimated conductivity climbs from near zero, CLIMB per K, to over twice."""
    result = np.zeros(len(t), dtype=bool)
    own = np.flatnonzero(np.isfinite(kappa) & (kappa > 0) & np.isfinite(rho))
    if len(own) < 2:
        return result
    rise = np.diff(np.log(kappa[own]))/np.diff(t[own])
    still = abs(np.diff(np.log(rho[own]))) < .01*np.diff(own)
    end = int(np.argmin(np.r_[(rise > CLIMB) & still, False]))
    if kappa[own[end]] > 2*kappa[own[0]]:
        result[:own[end]] = True
    return result


def breaks(t, kappa, rho):
    """True beside a step of an estimated conductivity while the density changes little.

    One phase has no such step. The wrong side is the one that ends after a few points or falls back steeply behind
    the step. It is counted until its slope is again near that of the other side.
    """
    result = np.zeros(len(t), dtype=bool)
    with np.errstate(all='ignore'):
        slope = np.diff(np.log(kappa))/np.diff(t)
        step = (abs(np.diff(np.log(kappa))) > SPIKE) & (abs(np.diff(np.log(rho))) < .05)

    def side(i, way):
        """Points from i outwards up to the next gap, and the slopes between them."""
        points = [i]
        while 0 <= points[-1]+way < len(t) and np.isfinite(kappa[points[-1]+way]):
            points.append(points[-1]+way)
        return points, [abs(slope[min(a, a+way)]) for a in points[:-1]]
    for i in np.flatnonzero(step):
        (cold, falls), (warm, rises) = side(i, -1), side(i+1, 1)
        for points, own, other, there in ((cold, falls, rises, warm), (warm, rises, falls, cold)):
            if len(points) >= RUN and (len(there) < RUN or own[0] <= other[0]):
                continue
            count = len(points)
            if len(there) >= RUN:
                usual = RELAXED*np.median(other[:RUN])
                count = max(1, next((n for n, v in enumerate(own) if v <= usual), count))
            result[points[:count]] = True
    return result


def clean(data):
    """A copy of one isobar, {'T': …, 'rho': …}, with bad points as NaN."""
    data = dict(data)
    if 'h' in data and 'cp' in data:
        bad = ~states(np.asarray(data['T'], float), np.asarray(data['h'], float), np.asarray(data['cp'], float),
                      np.asarray(data['rho'], float) if 'rho' in data else None)
        for key in FIELDS:
            if key in data and bad.any():
                data[key] = np.where(bad, np.nan, data[key])
    if 'mu' in data and 'rho' in data:
        bad = diverged(*(np.asarray(data[k], float) for k in ('T', 'mu', 'rho')))
        if bad.any():
            data['mu'] = np.where(bad, np.nan, data['mu'])
        bad = failed(*(np.asarray(data[k], float) for k in ('T', 'mu', 'rho')))
        if bad.any():
            data['mu'] = np.where(bad, np.nan, data['mu'])
    if 'kappa' in data and len(data['kappa']) > 2:
        with np.errstate(all='ignore'):
            k = np.log(np.asarray(data['kappa'], float))
            up, down = k[1:-1]-k[:-2], k[1:-1]-k[2:]
            spike = (up*down > 0) & (np.minimum(abs(up), abs(down)) > SPIKE)
        if spike.any():
            data['kappa'] = np.where(np.r_[False, spike, False], np.nan, data['kappa'])
    if 'kappa' in data and 'rho' in data:
        for wrong in (climbs, breaks):
            bad = wrong(*(np.asarray(data[k], float) for k in ('T', 'kappa', 'rho')))
            if bad.any():
                data['kappa'] = np.where(bad, np.nan, data['kappa'])
    return data
