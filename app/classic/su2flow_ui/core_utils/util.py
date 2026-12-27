#!/usr/bin/env python
# -*- coding: utf-8 -*-


import numpy as np

from vtkmodules.util import numpy_support
from vtkmodules.vtkCommonCore import vtkDataArray, vtkMath
from vtkmodules.vtkCommonDataModel import vtkDataSet

from su2flow_ui.base.constants import VectorComponent
from su2flow_ui.base.field import Field
from su2flow_ui.case_io.solver_field import getSolverFieldName


def getVectorRange(dataSet: vtkDataSet, field: Field, vectorComponent: VectorComponent, useNodeValues: bool) -> tuple[float, float]:
    solverFieldName = getSolverFieldName(field)
    if useNodeValues:
        vectors: vtkDataArray = dataSet.GetPointData().GetVectors(solverFieldName)
    else:
        vectors: vtkDataArray = dataSet.GetCellData().GetVectors(solverFieldName)

    if not vectors:
        return vtkMath.Nan(), vtkMath.Nan()

    if vectorComponent == VectorComponent.MAGNITUDE:
        # R11.14 A2.4 P1: numpy instead of a vtkArrayCalculator on the window
        # thread.  Same numbers: |v| in double. Points without a finite value do not count.
        return magnitudeRange(vectors)

    elif vectorComponent == VectorComponent.X:
        return finiteRange(vectors, 0)
    elif vectorComponent == VectorComponent.Y:
        return finiteRange(vectors, 1)
    elif vectorComponent == VectorComponent.Z:
        return finiteRange(vectors, 2)


def finiteRange(array: vtkDataArray, component: int = 0) -> tuple[float, float]:
    """(min, max) of the finite values of a component, -1 for the magnitude. NaN when there are none."""
    if array.GetNumberOfTuples() == 0:
        return vtkMath.Nan(), vtkMath.Nan()
    low, high = array.GetFiniteRange(component)
    return (low, high) if low <= high else (vtkMath.Nan(), vtkMath.Nan())


def magnitudeRange(vectors: vtkDataArray) -> tuple[float, float]:
    """Range of ``|v|`` over the points where it is finite."""
    if vectors.GetNumberOfTuples() == 0:     # the calculator wrote no array: no range
        return vtkMath.Nan(), vtkMath.Nan()
    values = numpy_support.vtk_to_numpy(vectors)
    if values.ndim == 1:
        values = values.reshape(-1, 1)
    values = values.astype(np.float64, copy=False)
    squares = values[:, 0] * values[:, 0]
    for k in range(1, values.shape[1]):
        squares = squares + values[:, k] * values[:, k]
    with np.errstate(invalid='ignore', over='ignore'):
        magnitude = np.sqrt(squares)
    magnitude = magnitude[np.isfinite(magnitude)]
    if not magnitude.size:
        return vtkMath.Nan(), vtkMath.Nan()
    return float(magnitude.min()), float(magnitude.max())


def getScalarRange(dataSet: vtkDataSet, field: Field, useNodeValues: bool) -> tuple[float, float]:
    solverFieldName = getSolverFieldName(field)
    if useNodeValues:
        scalars: vtkDataArray = dataSet.GetPointData().GetScalars(solverFieldName)
    else:
        scalars: vtkDataArray = dataSet.GetCellData().GetScalars(solverFieldName)

    if scalars:
        return finiteRange(scalars)
    else:
        return vtkMath.Nan(), vtkMath.Nan()

