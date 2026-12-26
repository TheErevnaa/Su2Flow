"""Edge lines get see-through the finer the mesh is on the screen, so that the colour stays visible."""
from __future__ import annotations

import math
import weakref

from vtkmodules.vtkCommonCore import vtkCommand
from vtkmodules.vtkFiltersVerdict import vtkCellSizeFilter

SOLID_FROM = 8.0        # a cell this wide in pixels or wider has solid lines
FAINTEST = 0.15
_sizes: dict = {}       # change time of a data set (unique among all objects) -> mean cell width
_watched: 'weakref.WeakSet' = weakref.WeakSet()


def cellWidth(data) -> float:
    """Mean width of the faces of ``data`` in model units; 0 when it has none."""
    known = _sizes.get(data.GetMTime())
    if known is None:
        sizes = vtkCellSizeFilter()
        sizes.SetInputData(data)
        sizes.SetComputeSum(True)
        sizes.SetComputeVertexCount(False)
        sizes.SetComputeLength(False)
        sizes.SetComputeVolume(False)
        sizes.Update()
        total = sizes.GetOutput().GetFieldData().GetArray('Area')
        count = data.GetNumberOfCells()
        width = math.sqrt(total.GetValue(0) / count) if total is not None and count else 0.0
        if len(_sizes) > 512:
            _sizes.clear()
        known = _sizes[data.GetMTime()] = width
    return known


def opacity(width: float, pixel: float) -> float:
    """See-through value of the lines: ``width`` of a cell over ``pixel``, the size of one pixel there."""
    if width <= 0 or pixel <= 0:
        return 1.0
    return min(1.0, max(FAINTEST, width / pixel / SOLID_FROM))


def fade(renderer) -> None:
    camera = renderer.GetActiveCamera()
    height = renderer.GetSize()[1]
    if height <= 0:
        return
    if camera.GetParallelProjection():
        half = camera.GetParallelScale()
    else:
        half = camera.GetDistance() * math.tan(math.radians(camera.GetViewAngle()) / 2)
    pixel = 2 * half / height
    for actor in renderer.GetActors():
        prop = actor.GetProperty()
        mapper = actor.GetMapper()
        if mapper is None or not actor.GetVisibility() or not prop.GetEdgeVisibility():
            continue
        data = mapper.GetInput()
        if data is None:
            continue
        # a wide line is a highlight: it stays solid
        value = 1.0 if prop.GetLineWidth() > 1 else opacity(cellWidth(data), pixel)
        if abs(prop.GetEdgeOpacity() - value) > 0.01:
            prop.SetEdgeOpacity(value)


def watch(view) -> None:
    """Fade the edge lines of ``view`` before each picture it draws."""
    renderer = getattr(view, 'renderer', None)
    renderer = renderer() if callable(renderer) else None
    if renderer is None or not hasattr(renderer, 'AddObserver') or renderer in _watched:
        return
    _watched.add(renderer)
    renderer.AddObserver(vtkCommand.StartEvent, lambda *_: fade(renderer))
