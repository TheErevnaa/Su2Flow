"""Per-property provenance and initial-state checks for SU2 transport curves."""
from hashlib import sha256
import json
import math

from . import material_units
from .material_review import check_polynomial, review_lines, write_review
from .transport import MODELS, samples, valid_spans


SELECTORS = ('VISCOSITY_MODEL', 'CONDUCTIVITY_MODEL')


def _prefix(key):
    return f'% SU2Flow {key} v1 '.encode('ascii')


def _digest(case, scope, key, settings, imported=None):
    """`imported` names the unit system of the values. By default it is the one of the case."""
    if key in ('MU_POLYCOEFFS', 'KT_POLYCOEFFS'):
        coeffs = list(map(float, case.get(key, scope).value))
    else:
        coeffs = []
        for field in MODELS['SUTHERLAND'] if key == 'MU_REF' else (key,):
            value = case.get(field, scope).value
            if isinstance(value, (tuple, list)):
                value, = value
            coeffs.append(float(value))
    # This is an edit detector. The comment cannot supply new solver values.
    units = imported or case.get('SYSTEM_MEASUREMENTS', scope).value
    payload = json.dumps([key, settings, coeffs, *(['US'] if units == 'US' else [])], separators=(',', ':'), allow_nan=False)
    return sha256(payload.encode('ascii')).hexdigest()


def remember(case, scope, result, tolerance):
    key = MODELS[result['model']][0]
    settings = [result['material'], result['phase'], int(result['pressure']),
                *map(float, result['interval']), float(tolerance)]
    if result['model'] == 'SUTHERLAND':
        settings.append(result['stored'])
    elif result.get('temperature') is not None:
        settings.append(float(result['temperature']))
    write_review(case, scope, _prefix(key), [*settings, _digest(case, scope, key, settings)])


def _conductivity_note(case, scope, model):
    if (model == 'POLYNOMIAL_CONDUCTIVITY'
            and case.get('SOLVER', scope).value == 'INC_RANS'
            and case.get('CONDUCTIVITY_MODEL', scope).value == model
            and case.get('TURBULENT_CONDUCTIVITY_MODEL', scope).value == 'CONSTANT_PRANDTL_TURB'):
        return ('The fit gives molecular conductivity. The solver reports Thermal_Conductivity '
                'with an added turbulent term of Heat_Capacity × Eddy_Viscosity / PRANDTL_TURB.')
    return ''


def saved(case, scope, model):
    review, note = _saved(case, scope, model)
    return review, ' '.join(filter(None, (note, _conductivity_note(case, scope, model))))


def _saved(case, scope, model):
    """Return verified review controls for this property, independent of other fits."""
    if model not in MODELS:
        return None, ''
    key = MODELS[model][0]
    current = case.get(key, scope)
    prefix = _prefix(key)
    lines = review_lines(case.document(current.inherited_from or scope), prefix)
    if not lines:
        return None, ''
    stale = f'Saved {key} review is stale or invalid. Kept the current values. Review this fit in Materials.'
    try:
        if len(lines) != 1 or len(lines[0]) > 512 or not current.is_set:
            return None, stale
        data = json.loads(lines[0].decode('ascii'))
        lengths = {'SUTHERLAND': (8,), 'CONSTANT_VISCOSITY': (7, 8), 'CONSTANT_CONDUCTIVITY': (7, 8)}.get(model, (7,))
        if not isinstance(data, list) or len(data) not in lengths:
            return None, stale
        material, phase, pressure, lo, hi, tolerance = data[:6]
        checksum = data[-1]
        if model == 'SUTHERLAND' and type(data[6]) is not bool:
            return None, stale
        at = data[6] if model.startswith('CONSTANT_') and len(data) == 8 else None
        if (not isinstance(material, str) or not isinstance(phase, str) or
                type(pressure) is not int or pressure <= 0 or
                not all(type(x) in (int, float) and math.isfinite(x) for x in (lo, hi, tolerance)) or
                not (0 < lo < hi and 0 <= tolerance < math.inf) or
                checksum not in (_digest(case, scope, key, data[:-1], 'SI'), _digest(case, scope, key, data[:-1], 'US'))):
            return None, stale
        if not model.startswith('POLYNOMIAL_'):
            from .transport import preview
            stored = model == 'SUTHERLAND' and data[6]
            review = dict(material=material, phase=phase, pressure=pressure, minimum=lo,
                          maximum=hi, stored=stored)
            fit = preview(**review, model=model, temperature=at)
            if fit['max_sample_relative_error'] > tolerance:
                return None, stale
            return dict(review, tolerance=tolerance), ''
        x, y, *_ = samples(material, phase, pressure, 'mu' if key == 'MU_POLYCOEFFS' else 'kappa')
        if not any(a <= lo < hi <= b for a, b in valid_spans(x, y)):
            return None, stale
        return dict(material=material, phase=phase, pressure=pressure,
                    minimum=lo, maximum=hi, tolerance=tolerance), ''
    except (ValueError, TypeError, ArithmeticError, KeyError, OSError, RecursionError):
        return None, stale


def _imported(case, scope, model):
    """The unit system in which a verified review wrote its values."""
    key = MODELS[model][0]
    current = case.get(key, scope)
    data = json.loads(review_lines(case.document(current.inherited_from or scope), _prefix(key))[0])
    return 'SI' if _digest(case, scope, key, data[:-1], 'SI') == data[-1] else 'US'


def audit(case, scope='master'):
    errors, notes = [], []
    solver = case.get('SOLVER', scope).value
    if solver not in ('INC_NAVIER_STOKES', 'INC_RANS', 'NAVIER_STOKES', 'RANS'):
        return errors, notes
    for selector in SELECTORS:
        model = case.get(selector, scope).value
        if model in MODELS and not model.startswith('POLYNOMIAL_'):
            review, note = saved(case, scope, model)
            if note:
                notes.append(note)
            if review:
                key = 'INC_TEMPERATURE_INIT' if solver.startswith('INC_') else 'FREESTREAM_TEMPERATURE'
                t = material_units.state(case, scope)
                units = case.get('SYSTEM_MEASUREMENTS', scope).value
                if units != _imported(case, scope, model):
                    errors.append(f"{model} was imported in {'SI' if units == 'US' else 'US'} units. Review this transfer in Materials.")
                elif t is None or not review['minimum'] <= float(t) <= review['maximum']:
                    errors.append(f"{key} is outside the reviewed {review['material']} {model} range "
                                  f"of {review['minimum']:g}–{review['maximum']:g} K. Review Materials.")
            continue
        if not solver.startswith('INC_') or model not in ('POLYNOMIAL_VISCOSITY', 'POLYNOMIAL_CONDUCTIVITY'):
            continue
        key, = MODELS[model]
        review, note = _saved(case, scope, model)
        advisory = _conductivity_note(case, scope, model)
        if advisory:
            notes.append(advisory)
        if not review:
            from . import solution_properties, user_materials_transfer
            if note or not any(m.covers(case, scope, key) for m in (solution_properties, user_materials_transfer)):
                notes.append(note or f'{key} has no saved range. Checked only at INC_TEMPERATURE_INIT.')
        else:
            check_polynomial(case, scope, key, review, errors, notes)
            if case.get('SYSTEM_MEASUREMENTS', scope).value != 'SI':
                continue
        try:
            t = float(case.get('INC_TEMPERATURE_INIT', scope).value)
            coeffs = list(map(float, case.get(key, scope).value))
            if not 0 < t < math.inf or len(coeffs) != 5 or not all(map(math.isfinite, coeffs)):
                raise ValueError
            value = math.fsum(c * t**i for i, c in enumerate(coeffs))
        except (TypeError, ValueError, ArithmeticError):
            errors.append(f'Check INC_TEMPERATURE_INIT and the five finite {key} coefficients.')
            continue
        if review and not review['minimum'] <= t <= review['maximum']:
            errors.append(f"{key} at {t:g} K is outside the reviewed {review['material']} range "
                          f"of {review['minimum']:g}–{review['maximum']:g} K. "
                          "Restore INC_TEMPERATURE_INIT or review a new range in Materials.")
        if not math.isfinite(value) or value == 0 and key == 'MU_POLYCOEFFS':
            errors.append(f'{key} must give a positive finite value at INC_TEMPERATURE_INIT ({t:g} K). '
                          'The solver divides by the viscosity (CIncEulerSolver.cpp 407).')
        elif value <= 0:
            notes.append(f'{key} gives {value:g} at INC_TEMPERATURE_INIT ({t:g} K). The solver accepts it, but a positive '
                         'value is physical.')
        # Match the upstream sequential sum used to detect an unset array.
        total = 0.0
        for coeff in coeffs:
            total += coeff
        if total == 0:
            errors.append(f'The solver treats {key} as unset when its coefficients sum to zero.')
    return errors, notes
