# -*- coding: utf-8 -*-
"""Iso-values of the vortex surfaces: the default, and the refusals of a value that draws nothing.

The fields are computed by ``su2flow.vortex``. Vortex cores are where they are
positive. ``check_iso`` raises ``Lambda2Uniform`` when the range of the field is
at most ``UNIFORM_RTOL`` of its magnitude (rigid rotation has no core boundary)
and ``Lambda2NoSurface`` when the value is outside the range. ``default_iso`` is
``DEFAULT_FRACTION`` of the largest value.

No Qt import.
"""
from __future__ import annotations

import numpy as np

UNIFORM_RTOL = 1e-6
DEFAULT_FRACTION = 0.1


class Lambda2Error(RuntimeError):
    """A vortex field could not be computed or has no surface."""


class Lambda2Uniform(Lambda2Error):
    """The field is uniform: no vortex-core boundary to draw (solid-body rotation)."""


class Lambda2NoSurface(Lambda2Error):
    """The iso-value lies outside the field's range: the surface would be empty."""


def check_iso(lo: float, hi: float, value: float, label: str = '\u03bb2') -> None:
    """Raise unless an iso-surface at ``value`` exists in a field spanning [lo, hi]."""
    if not (np.isfinite(lo) and np.isfinite(hi) and np.isfinite(value)):
        raise Lambda2Error(f'{label}: the range or the iso-value is not finite.')
    if hi - lo <= UNIFORM_RTOL * max(abs(lo), abs(hi), 1e-300):
        raise Lambda2Uniform(f'{label} is uniform ({lo:.6g} to {hi:.6g}), so there is no vortex-core boundary to draw.')
    if not lo < value < hi:
        raise Lambda2NoSurface(f'{value:.6g} is outside the values of {label} ({lo:.6g} to {hi:.6g}). '
                               'Vortex cores have positive values.')


def default_iso(lo: float, hi: float, label: str = '\u03bb2') -> float:
    """``DEFAULT_FRACTION`` of the largest positive value."""
    if hi <= 0:
        raise Lambda2NoSurface(f'{label} has no positive value (largest {hi:.6g}), so there is no vortex core.')
    return DEFAULT_FRACTION * hi
