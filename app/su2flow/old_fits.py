"""Find library fits of an earlier version that used stored points now known to be wrong.

A fit counts only when nothing about it is open. Its saved review is intact, the values in the configuration are those
the review gives with the bad points, and they rest on such points. Values without a review cannot be told apart from
typed ones and are never reported. Nothing here changes a value.
"""
import json
import math
import numpy as np

from . import fluid_models, mixture_properties
from .material_review import review_lines
from .transport import MODELS, _preview, samples
from .transport_review import SELECTORS, _digest, _prefix

FAULTS = (ValueError, TypeError, KeyError, ArithmeticError, OSError, RecursionError)
NAMES = dict(rho='density', beta='expansion', cp='Cp', cv='Cv', mu='viscosity', kappa='conductivity')


def _values(case, key, scope):
    value = case.get(key, scope).value
    return [float(v) for v in (value if isinstance(value, (list, tuple)) else [value])]


def _lost(clean, raw, x, low, high):
    """True when a point that carried the fit is dropped now."""
    a, b = max(0, np.searchsorted(x, low, 'right')-1), np.searchsorted(x, high)+1
    return bool((np.isfinite(raw[a:b]) & ~np.isfinite(clean[a:b])).any())


def _lost_at(args, keys, temperature):
    """Properties whose value at one temperature came from a dropped point."""
    clean, raw = fluid_models._data(*args)[0], fluid_models._data(*args, True)[0]
    return [k for k in keys if k in raw and _lost(clean[k], raw[k], np.asarray(raw['T'], float), temperature, temperature)]


def _transport(case, scope, model):
    key = MODELS[model][0]
    current = case.get(key, scope)
    lines = review_lines(case.document(current.inherited_from or scope), _prefix(key))
    if len(lines) != 1 or not current.is_set:
        return
    data = json.loads(lines[0].decode('ascii'))
    if len(data) != (8 if model == 'SUTHERLAND' else 7) or _digest(case, scope, key, data[:-1]) != data[-1]:
        return
    material, phase, pressure, low, high, tolerance = data[:6]
    if model == 'SUTHERLAND' and data[6]:
        return                          # copied from the library record, not fitted to points
    prop = 'kappa' if model.endswith('_CONDUCTIVITY') else 'mu'
    x, clean, *_ = samples(material, phase, pressure, prop)
    raw = samples(material, phase, pressure, prop, True)[1]
    middle = (low+high)/2
    if not _lost(clean, raw, x, *((middle, middle) if model.startswith('CONSTANT_') else (low, high))):
        return
    fit = _preview(material, phase, pressure, model, low, high, raw=True)
    if model.startswith('POLYNOMIAL_'):
        t = np.linspace(low, high, 65)
        old, new = (np.polynomial.polynomial.polyval(t, c) for c in (
            _values(case, key, scope), [float(v) for v in fit['fields'][key].strip('( )').split(',')]))
        same = np.allclose(old, new, rtol=1e-6, atol=0)
    else:
        same = all(math.isclose(*_values(case, k, scope), float(v), rel_tol=1e-9) for k, v in fit['fields'].items())
    if same:
        yield dict(scope=scope, kind='transport', model=model, species=[[material, phase, pressure]],
                   properties=[NAMES[prop]], minimum=low, maximum=high, tolerance=tolerance)


def _fluid(case, scope):
    for model, material, phase, pressure, low, high, temperature, tolerance in fluid_models._reviews(case, scope)[0]:
        active = (case.get('CONDUCTIVITY_MODEL', scope).value if model == 'CONSTANT_PRANDTL'
                  else fluid_models.model_for(case, scope))
        if active != model:
            continue
        # Of the gas equations only Cv sets a constant. Density and Cp are compared.
        keys = dict(IDEAL_GAS=('cv',), VW_GAS=('cv',), PR_GAS=('cv',), INC_IDEAL_GAS=('cp',)).get(model) or fluid_models.used(model)
        lost = _lost_at((material, phase, pressure), keys, temperature)
        if not lost:
            continue
        fit = fluid_models._preview(material, phase, pressure, model, low, high, temperature, raw=True)
        if all(math.isclose(*_values(case, f['key'], scope), f['value'], rel_tol=1e-12) for f in fit['fields']):
            yield dict(scope=scope, kind='fluid', model=model, species=[[material, phase, pressure]],
                       properties=[NAMES[k] for k in lost], minimum=low, maximum=high, tolerance=tolerance)


def _mixture(case, scope):
    lines = review_lines(case.document(scope), mixture_properties.PREFIX)
    if len(lines) != 1 or case.get('FLUID_MODEL', scope).value != 'FLUID_MIXTURE':
        return
    chosen, low, high, temperature, tolerance, turbulent, lewis = json.loads(lines[0])
    need = mixture_properties.setup(case, scope)
    lost = {}
    for args in chosen:
        for key in _lost_at(tuple(args), ('cp', 'mu', 'kappa'), temperature):
            lost.setdefault(key, []).append(args)
        if need['viscosity'] == 'SUTHERLAND' and 'mu' not in lost:
            x, clean, *_ = samples(*args, 'mu')
            if _lost(clean, samples(*args, 'mu', True)[1], x, low, high):
                lost.setdefault('mu', []).append(args)
    if not lost:
        return
    species = [dict(material=m, phase=p, pressure=b) for m, p, b in chosen]
    _, fields = mixture_properties._build(need, species, low, high, temperature, turbulent, lewis, raw=True)
    for field in fields:
        now = _values(case, field['key'], scope)
        if len(now) != len(field['values']) or not all(
                math.isclose(a, b, rel_tol=1e-9) for a, b in zip(now, field['values'])):
            return
    bad = [args for args in chosen if any(args in rows for rows in lost.values())]
    yield dict(scope=scope, kind='mixture', model=None, species=bad, properties=[NAMES[k] for k in lost],
               minimum=low, maximum=high, tolerance=tolerance)


def find(case):
    """Fits in use that rest on bad points, in the order of the scopes."""
    found = []
    for scope in case.scopes():
        try:
            if case.get('SYSTEM_MEASUREMENTS', scope).value != 'SI':
                continue
            models = [case.get(s, scope).value for s in SELECTORS]
            mixture = case.get('FLUID_MODEL', scope).value == 'FLUID_MIXTURE'
        except FAULTS:
            continue
        searches = [_mixture] if mixture else [
            *(lambda c, s, m=m: _transport(c, s, m) for m in models if m in MODELS), _fluid]
        for search in searches:
            try:
                rows = list(search(case, scope))
            except FAULTS:              # not certain, so not reported
                continue
            found += [r for r in rows if not any({**r, 'scope': o['scope']} == o for o in found)]
    return found


def describe(row):
    """Material, state, interval and property of one finding in words."""
    fluids = ' and '.join(f'{m}, {p}, {b:g} Pa' for m, p, b in row['species'])
    where = '' if row['scope'] == 'master' else f" in {row['scope']}"
    return f"{' and '.join(row['properties'])} of {fluids}, {row['minimum']:g} to {row['maximum']:g} K{where}"


def message(rows):
    return ('An earlier version fitted these values to library points that are wrong:\n'
            + '\n'.join('• '+describe(r) for r in rows)
            + '\nThe values are unchanged. Fit them again or replace them before you rely on the results.')
