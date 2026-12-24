# -*- coding: utf-8 -*-
"""Report types of the surface and volume reports, and the small rules that go with them.

The stored values are part of the project file and must not change.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class SurfaceReportType(Enum):
    SUM = 'sum'
    SUM_MAG = 'sumMag'
    ORIENTED_SUM = 'orientedSum'
    AVERAGE = 'average'
    AREA_WEIGHTED_AVERAGE = 'areaWeightedAverage'
    MASS_WEIGHTED_AVERAGE = 'massWeightedAverage'
    WEIGHTED_SUM = 'weightedSum'
    WEIGHTED_AVERAGE = 'weightedAverage'
    WEIGHTED_AREA_AVERAGE = 'weightedAreaAverage'
    WEIGHTED_AREA_INTEGRATE = 'weightedAreaIntegrate'
    INTEGRAL = 'Integral'
    MASS_FLOW_RATE = 'massFlowRate'
    VOLUME_FLOW_RATE = 'volumeFlowRate'
    MINIMUM = 'minimum'
    MAXIMUM = 'maximum'
    COEFFICIENT_OF_VARIATION = 'cov'
    UNIFORMITY = 'uniformity'
    MINIMUM_MAGNITUDE = 'minimumMagnitude'
    MAXIMUM_MAGNITUDE = 'maximumMagnitude'
    AREA_NORMAL_AVERAGE = 'areaNormalAverage'
    ABS_MASS_WEIGHTED_AVERAGE = 'absMassWeightedAverage'   # weighted by the absolute mass flux
    FLOW_SPLIT = 'flowSplit'                               # net, forward, reverse and absolute flow


class VolumeReportType(Enum):
    SUM = 'sum'
    SUM_MAG = 'sumMag'
    AVERAGE = 'average'
    VOLUME_AVERAGE = 'volumeAverage'
    VOLUME_INTEGRAL = 'volumeIntegral'
    WEIGHTED_SUM = 'weightedSum'
    WEIGHTED_AVERAGE = 'weightedAverage'
    WEIGHTED_VOLUME_AVERAGE = 'weightedVolumeAverage'
    WEIGHTED_VOLUME_INTEGRAL = 'weightedVolumeIntegral'
    MINIMUM = 'minimum'
    MAXIMUM = 'maximum'
    MINIMUM_LOCATION = 'minimumLocation'
    MAXIMUM_LOCATION = 'maximumLocation'
    COEFFICIENT_OF_VARIATION = 'cov'
    UNIFORMITY_INDEX = 'uniformityIndex'
    MINIMUM_MAGNITUDE = 'minimumMagnitude'
    MAXIMUM_MAGNITUDE = 'maximumMagnitude'


#: surface report types weighted by a flux field
WEIGHTED_SURFACE_REPORT_TYPES = (
    SurfaceReportType.MASS_WEIGHTED_AVERAGE,
    SurfaceReportType.WEIGHTED_SUM,
    SurfaceReportType.WEIGHTED_AVERAGE,
    SurfaceReportType.WEIGHTED_AREA_AVERAGE,
    SurfaceReportType.WEIGHTED_AREA_INTEGRATE,
    SurfaceReportType.ABS_MASS_WEIGHTED_AVERAGE,
)

#: report types whose result is more than one number per surface
MULTI_VALUE_SURFACE_REPORT_TYPES = (SurfaceReportType.FLOW_SPLIT,)

#: names of the companion series of a surface monitor
WEIGHT_SUM_SUFFIX = '_weightSum'
FLOW_ABSOLUTE_SUFFIX = '_absolute'

#: |sum of weights| below this fraction of the sum of |weights| is a near-zero denominator
NEAR_ZERO_RATIO = 1e-3
ZERO_DENOMINATOR = 1e-300
#: forward / reverse are not meaningful when the absolute flow is at or below this
NEAR_ZERO_FLOW = 1e-12


def singleValueSurfaceReportTypes() -> list:
    """The surface report types whose result is one number (every type but the flow split)."""
    return [t for t in SurfaceReportType if t not in MULTI_VALUE_SURFACE_REPORT_TYPES]


def surfaceReportTypeText(reportType) -> str:
    """The text a GUI shows for `reportType`."""
    from su2flow_ui.coredb.monitor_db import MonitorDB
    return MonitorDB.surfaceReportTypeToText(reportType) or reportType.value


def sampledSurfaceRefusal(reportType: SurfaceReportType, field: str) -> Optional[str]:
    """Why `reportType` of `field` cannot run on a sampled surface, or None."""
    if reportType in WEIGHTED_SURFACE_REPORT_TYPES:
        return (f'{reportType.value} weights by the face flux phi, a surface field; '
                'only vol fields can be sampled onto a cut surface')
    if reportType == SurfaceReportType.FLOW_SPLIT:
        return ('net, forward, reverse and absolute flow sum the face flux phi, a surface field; '
                'only vol fields can be sampled onto a cut surface, so this version refuses it. '
                'Use a boundary patch or a face zone.')
    if reportType == SurfaceReportType.MASS_FLOW_RATE or field == 'phi':
        return ('the mass flow rate sums the face flux phi, a surface field; '
                'only vol fields can be sampled onto a cut surface')
    return None


def isScaffoldReportable(scaffold) -> bool:
    """Whether a surface report can be computed on this scaffold (plane, sphere, iso-surface)."""
    from su2flow_ui.base.scaffold.iso_surface import IsoSurface
    from su2flow_ui.base.scaffold.plane_scaffold import PlaneScaffold
    from su2flow_ui.base.scaffold.sphere_scaffold import SphereScaffold

    if isinstance(scaffold, IsoSurface):
        return bool(scaffold.isoValues.split())
    return isinstance(scaffold, (PlaneScaffold, SphereScaffold))


@dataclass(frozen=True)
class FlowSplit:
    """Net, absolute, forward and reverse flow; `reverse` is a positive magnitude.
    A value is None when an input was unknown; `note` then says why."""
    net: Optional[float]
    absolute: Optional[float]
    forward: Optional[float]
    reverse: Optional[float]
    note: str = ''


def combine(net: Optional[float], absolute: Optional[float], *,
            nearZero: float = NEAR_ZERO_FLOW) -> FlowSplit:
    """forward = (absolute + net) / 2 and reverse = (absolute - net) / 2 >= 0."""
    if net is None or absolute is None:
        missing = ' and '.join(n for n, v in (('net', net), ('absolute', absolute)) if v is None)
        return FlowSplit(net, absolute, None, None,
                         f'the {missing} flow is unknown, so forward and reverse flow are unknown')
    net, absolute = float(net), float(absolute)
    if not (math.isfinite(net) and math.isfinite(absolute)):
        return FlowSplit(net, absolute, None, None, 'the net or absolute flow is not a finite number')
    if absolute < 0:
        return FlowSplit(net, absolute, None, None,
                         f'the absolute flow {absolute:g} is negative; it is a sum of magnitudes')
    if abs(net) > absolute + 1e-9 * max(absolute, abs(net)) + nearZero:
        return FlowSplit(net, absolute, None, None,
                         f'the net flow {net:g} exceeds the absolute flow {absolute:g}; the two values '
                         'do not come from the same surface, field and time')
    note = ''
    if absolute <= nearZero:
        note = (f'the absolute flow is near zero ({absolute:g} <= {nearZero:g}); '
                'there is no flow to split into forward and reverse')
    return FlowSplit(net, absolute, max(0.0, (absolute + net) / 2.0), max(0.0, (absolute - net) / 2.0), note)


def denominatorState(signedSum, absSum=None, peak=None):
    """'zero' / 'near-zero' / None for the denominator of a weighted average."""
    def magnitude(value):
        try:
            return abs(float(value))
        except (TypeError, ValueError):
            return None

    total = magnitude(signedSum)
    if total is None or math.isnan(total):
        return None
    if total <= ZERO_DENOMINATOR:
        return 'zero'
    scale = magnitude(absSum if absSum is not None else peak)
    return 'near-zero' if scale and total <= NEAR_ZERO_RATIO * scale else None
