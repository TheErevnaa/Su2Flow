# -*- coding: utf-8 -*-
"""Rules of boundary values, as pure functions."""
from __future__ import annotations

from typing import Optional

R5_CODE = 'non_positive_temperature'
R5_EMPTY_CODE = 'temperature_distribution_required'


def _float(value) -> float:
    return float(str(value).strip())


def positive_absolute_temperature(kind: str, data) -> Optional[dict]:
    """``None`` when every temperature in ``data`` is a positive absolute
    temperature, else a refusal ``{'code', 'message'}``.

    ``kind``:
      * ``'piecewiseLinear'`` -- rows ``(t, T)``; every ``T`` must be > 0 and the
        table must not be empty;
      * ``'polynomial'``      -- coefficient text; the first coefficient (the
        temperature at t = 0) must be > 0; an empty text is refused;
      * ``'spatial'``         -- rows ``(x, y, z, T)``; every ``T`` must be > 0 and
        the table must not be empty.
    A value that does not parse as a number is refused with code ``'not_a_number'``
    (the widget reports the ValueError text and refuses too).
    """
    try:
        if kind == 'piecewiseLinear':
            rows = list(data or ())
            if not rows or any(_float(row[1]) <= 0 for row in rows):
                return {'code': R5_CODE, 'message': 'Every temperature in the piecewise linear '
                        'distribution must be a positive absolute temperature (K).'}
            return None
        if kind == 'polynomial':
            text = '' if data is None else str(data)
            if not text:
                return {'code': R5_EMPTY_CODE, 'message': 'Edit Temperature Polynomial Distribution.'}
            coefficients = text.split()
            if not coefficients or _float(coefficients[0]) <= 0:
                return {'code': R5_CODE, 'message': 'The polynomial temperature at t = 0 (its first '
                        'coefficient) must be a positive absolute temperature (K).'}
            return None
        if kind == 'spatial':
            rows = list(data or ())
            if not rows or any(_float(row[3]) <= 0 for row in rows):
                return {'code': R5_CODE, 'message': 'Every temperature in the spatial distribution '
                        'must be a positive absolute temperature (K).'}
            return None
    except (LookupError, ValueError, TypeError, AttributeError) as exc:
        return {'code': 'not_a_number', 'message': str(exc)}
    raise ValueError(f'unknown temperature kind {kind!r}')
