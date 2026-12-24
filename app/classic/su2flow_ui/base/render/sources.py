# -*- coding: utf-8 -*-
"""Sources for the Results pipeline: seeds and streamline tracer.

No Qt imports.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple

from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkPolyData, vtkCellArray


logger = logging.getLogger(__name__)


# ====================================================================== #
# Seed sources (G-P1)
# ====================================================================== #
class SeedType(Enum):
    POINT = 'point'
    LINE = 'line'            # rake: N points between two ends
    CIRCLE = 'circle'
    PLANE_GRID = 'planeGrid'
    SPHERE_CLOUD = 'sphereCloud'
    POLYDATA = 'polyData'    # patch faces / scaffold: sample provided surface


@dataclass
class SeedConfig:
    seedType: SeedType = SeedType.POINT
    point1: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    point2: Tuple[float, float, float] = (1.0, 0.0, 0.0)   # line end / plane v1
    normal: Tuple[float, float, float] = (0.0, 0.0, 1.0)
    radius: float = 0.1
    count: int = 20            # line N / circle N / sphere N
    nx: int = 10               # plane grid
    ny: int = 10
    polyData: Optional[vtkPolyData] = None   # for POLYDATA sampling
    maxPolyDataPoints: int = 200


def _orthonormalBasis(n):
    nx, ny, nz = n
    norm = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    n = (nx / norm, ny / norm, nz / norm)
    # pick any vector not parallel to n
    a = (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = (n[1] * a[2] - n[2] * a[1], n[2] * a[0] - n[0] * a[2], n[0] * a[1] - n[1] * a[0])
    un = math.sqrt(sum(c * c for c in u)) or 1.0
    u = tuple(c / un for c in u)
    v = (n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0])
    return u, v, n


def makeSeedPoints(cfg: SeedConfig) -> vtkPolyData:
    """Generate seed points as vtkPolyData (verts) from a SeedConfig."""
    points = vtkPoints()

    if cfg.seedType == SeedType.POINT:
        points.InsertNextPoint(*cfg.point1)

    elif cfg.seedType == SeedType.LINE:
        n = max(2, int(cfg.count))
        p1, p2 = cfg.point1, cfg.point2
        for i in range(n):
            t = i / (n - 1)
            points.InsertNextPoint(p1[0] + t * (p2[0] - p1[0]),
                                   p1[1] + t * (p2[1] - p1[1]),
                                   p1[2] + t * (p2[2] - p1[2]))

    elif cfg.seedType == SeedType.CIRCLE:
        u, v, _ = _orthonormalBasis(cfg.normal)
        n = max(3, int(cfg.count))
        c = cfg.point1
        for i in range(n):
            a = 2.0 * math.pi * i / n
            points.InsertNextPoint(
                c[0] + cfg.radius * (math.cos(a) * u[0] + math.sin(a) * v[0]),
                c[1] + cfg.radius * (math.cos(a) * u[1] + math.sin(a) * v[1]),
                c[2] + cfg.radius * (math.cos(a) * u[2] + math.sin(a) * v[2]))

    elif cfg.seedType == SeedType.PLANE_GRID:
        u, v, _ = _orthonormalBasis(cfg.normal)
        c = cfg.point1
        half = cfg.radius  # half-extent of the grid
        nx, ny = max(2, int(cfg.nx)), max(2, int(cfg.ny))
        for i in range(nx):
            for j in range(ny):
                s = -half + 2.0 * half * i / (nx - 1)
                t = -half + 2.0 * half * j / (ny - 1)
                points.InsertNextPoint(c[0] + s * u[0] + t * v[0],
                                       c[1] + s * u[1] + t * v[1],
                                       c[2] + s * u[2] + t * v[2])

    elif cfg.seedType == SeedType.SPHERE_CLOUD:
        # Fibonacci sphere for even distribution
        n = max(1, int(cfg.count))
        c = cfg.point1
        golden = math.pi * (3.0 - math.sqrt(5.0))
        for i in range(n):
            y = 1.0 - 2.0 * (i + 0.5) / n
            r = math.sqrt(max(0.0, 1.0 - y * y))
            a = golden * i
            points.InsertNextPoint(c[0] + cfg.radius * r * math.cos(a),
                                   c[1] + cfg.radius * y,
                                   c[2] + cfg.radius * r * math.sin(a))

    elif cfg.seedType == SeedType.POLYDATA:
        pd = cfg.polyData
        if pd is None:
            raise ValueError('SeedType.POLYDATA requires cfg.polyData')
        total = pd.GetNumberOfPoints()
        stride = max(1, total // max(1, cfg.maxPolyDataPoints))
        for i in range(0, total, stride):
            points.InsertNextPoint(pd.GetPoint(i))

    else:
        raise ValueError(f'Unknown seed type {cfg.seedType}')

    out = vtkPolyData()
    out.SetPoints(points)
    verts = vtkCellArray()
    for i in range(points.GetNumberOfPoints()):
        verts.InsertNextCell(1)
        verts.InsertCellPoint(i)
    out.SetVerts(verts)
    return out


# ====================================================================== #
# Streamline tracer (G-P1..P5)
# ====================================================================== #
class IntegrationDirection(Enum):
    FORWARD = 'forward'
    BACKWARD = 'backward'
    BOTH = 'both'


@dataclass
class TracerConfig:
    vectorArray: str = 'U'
    direction: IntegrationDirection = IntegrationDirection.FORWARD
    integratorOrder: int = 45              # 2 / 4 / 45
    maxSteps: int = 2000
    maxLength: float = 1.0e9               # propagation length limit
    terminalSpeed: float = 1.0e-12
    initialStepLength: float = 0.01


# R11.14 A2.4 P3: the tracer builders live with the volume operations
# (su2flow_ui.volume_ops.flow_ops); the names stay here for their callers.
from su2flow_ui.volume_ops.flow_ops import buildStreamTracer  # noqa: E402,F401


# ====================================================================== #
# Oil-flow / surface-restricted pathlines (R2-T6, G-P7)
# ====================================================================== #
from su2flow_ui.volume_ops.flow_ops import (  # noqa: E402,F401  (R11.14 A2.4 P3)
    OIL_FLOW_AUTO_LENGTH, OIL_FLOW_LENGTHS, OIL_FLOW_MAX_STEP, OIL_FLOW_MIN_STEP, OIL_FLOW_STEP,
    buildOilFlowTracer)
