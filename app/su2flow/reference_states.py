"""Enthalpy and entropy between reference states, from the NASA-9 records of the material library.

SU2 8.6.0 has no reference-state input. Its incompressible gases use Cp (T - 298.15 K) (STD_REF_TEMP,
option_structure.hpp 99, CIncIdealGas.hpp 62, CFluidScalar.cpp 223). Cantera uses the formation enthalpy at 298.15 K.
"""
import math

from .materials import R, record

T0, P0 = 298.15, 1e5       # the NASA-9 records state entropy at 1 bar
ENTHALPY = ('formation_298', 'sensible_298', 'sensible_0K', 'zero_at')
ENTROPY = ('third_law', 'zero_at')


def _positive(value, label):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError(f'{label} must be a positive number.')
    return float(value)


def state(species, temperature):
    """Cp, formation-based enthalpy and entropy at 1 bar, per kg. Never beyond the published range."""
    data, t = record(species), _positive(temperature, 'Temperature in K')
    ranges = sorted(data['nasa9']['ranges'], key=lambda r: r['T_range'][0])
    part = next((r for r in ranges if r['T_range'][0] <= t <= r['T_range'][1]), None)
    if part is None:
        raise ValueError(f"{species} has data from {ranges[0]['T_range'][0]:g} K to {ranges[-1]['T_range'][1]:g} K. "
                         f'{t:g} K is outside. Nothing is extrapolated.')
    gas = R/float(data['constants']['molWeight'])
    cp = h = s = 0.
    for a, e in zip(map(float, part['a']), map(float, part['exponents'])):
        cp += a*t**e
        h += a*math.log(t)/t if e == -1 else a*t**e/(e+1)
        s += a*math.log(t) if e == 0 else a*t**e/e
    b1, b2 = map(float, part['b'])
    return dict(cp=cp*gas, h=(h+b1/t)*gas*t, s=(s+b2)*gas, gas=gas, source=part)


def _enthalpy_zero(species, reference, temperature):
    """Formation-based enthalpy at which the chosen scale is zero."""
    if reference not in ENTHALPY:
        raise ValueError('Use one of these enthalpy references: '+', '.join(ENTHALPY)+'.')
    if (reference == 'zero_at') != (temperature is not None):
        raise ValueError('Give a reference temperature with zero_at, and only then.')
    if reference == 'formation_298':
        return 0.
    if reference == 'zero_at':
        return state(species, temperature)['h']
    standard = state(species, T0)
    if reference == 'sensible_298':
        return standard['h']
    span = standard['source'].get('H298_minus_H0_J_per_mol')
    if span is None:
        raise ValueError(f'The record of {species} has no enthalpy between 0 K and 298.15 K.')
    return standard['h']-float(span)*1000/float(record(species)['constants']['molWeight'])


def _entropy_zero(species, reference, temperature, pressure):
    if reference not in ENTROPY:
        raise ValueError('Use one of these entropy references: '+', '.join(ENTROPY)+'.')
    if (reference == 'zero_at') != (temperature is not None and pressure is not None) or (
            reference != 'zero_at' and (temperature is not None or pressure is not None)):
        raise ValueError('Give a reference temperature and pressure with zero_at, and only then.')
    if reference == 'third_law':
        return 0.
    part = state(species, temperature)
    return part['s']-part['gas']*math.log(_positive(pressure, 'Reference pressure in Pa')/P0)


def _end(item, label, allowed):
    if not isinstance(item, dict) or 'reference' not in item or set(item)-allowed:
        raise ValueError(f'{label} takes '+', '.join(sorted(allowed))+'.')
    return item


def convert(species, quantity, value, source, target):
    """Shift one value in J/kg or J/(kg K). The shift does not depend on the state of the gas."""
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError('The value must be a finite number.')
    if quantity == 'enthalpy':
        a, b = (_end(x, n, {'reference', 'temperature'}) for x, n in ((source, 'source'), (target, 'target')))
        shift = _enthalpy_zero(species, a['reference'], a.get('temperature')) - \
            _enthalpy_zero(species, b['reference'], b.get('temperature'))
        unit = 'J/kg'
    elif quantity == 'entropy':
        a, b = (_end(x, n, {'reference', 'temperature', 'pressure'}) for x, n in ((source, 'source'), (target, 'target')))
        shift = _entropy_zero(species, a['reference'], a.get('temperature'), a.get('pressure')) - \
            _entropy_zero(species, b['reference'], b.get('temperature'), b.get('pressure'))
        unit = 'J/(kg K)'
    else:
        raise ValueError('Convert enthalpy or entropy.')
    return dict(species=species, quantity=quantity, value=float(value)+shift, shift=shift, unit=unit)


def evaluate(species, temperature, pressure=P0):
    """All references at one state."""
    part = state(species, temperature)
    zero = {r: _enthalpy_zero(species, r, None) for r in ENTHALPY[:2]}
    try:
        zero['sensible_0K'] = _enthalpy_zero(species, 'sensible_0K', None)
    except ValueError:
        zero['sensible_0K'] = None
    entropy = part['s']-part['gas']*math.log(_positive(pressure, 'Pressure in Pa')/P0)
    return dict(species=species, temperature=float(temperature), pressure=float(pressure), cp=part['cp'], entropy=entropy,
                enthalpy={k: None if z is None else part['h']-z for k, z in zero.items()},
                source=record(species)['source'].get('url'))
