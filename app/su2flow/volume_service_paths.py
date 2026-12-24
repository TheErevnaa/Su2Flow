"""Length limit of traced paths. VTK only: no Qt and no FoamFlow import."""
import math


def limit_paths(lines, maximum, step=None):
    """Respect the user limit even when the final adaptive integration step overshoots.

    ``step(i, count)`` is called now and then, for progress and cancel."""
    if not maximum or not lines.GetNumberOfLines():
        return lines
    from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
    from vtkmodules.vtkCommonCore import vtkPoints, vtkIdList
    result = vtkPolyData()
    pts = vtkPoints()
    pts.SetDataTypeToDouble()
    paths = vtkCellArray()
    src, dst = lines.GetPointData(), result.GetPointData()
    dst.InterpolateAllocate(src, lines.GetNumberOfPoints())
    result.GetCellData().ShallowCopy(lines.GetCellData())
    result.GetFieldData().ShallowCopy(lines.GetFieldData())
    count = lines.GetNumberOfLines()
    for i in range(count):
        if step is not None and not i % 200:
            step(i, count)
        ids = lines.GetCell(i).GetPointIds()
        path = vtkIdList()
        left = maximum
        for k in range(ids.GetNumberOfIds()):
            key = ids.GetId(k)
            xyz = lines.GetPoint(key)
            if k:
                length = math.dist(previous, xyz)
                if length > left:
                    t = left / length
                    end = tuple(a + t * (b - a) for a, b in zip(previous, xyz))
                    index = pts.InsertNextPoint(end)
                    dst.InterpolateEdge(src, index, ids.GetId(k - 1), key, t)
                    path.InsertNextId(index)
                    break
                left -= length
            index = pts.InsertNextPoint(xyz)
            dst.CopyData(src, key, index)
            path.InsertNextId(index)
            if left <= 0:
                break
            previous = xyz
        paths.InsertNextCell(path)
    result.SetPoints(pts)
    result.SetLines(paths)
    return result
