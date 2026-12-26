"""The cells of a flat mesh as one more drawn surface of each zone.

The markers of a 2D SU2 mesh are lines. MeshModel holds this sheet beside them, so the drawing mode, Mesh edges,
Model and the bounds treat the cells like any other surface. A sheet is no boundary: a click on it selects nothing.
"""
from su2flow_ui.mesh import mesh_model

PREFIX = 'su2-cells:'
SHIFT = 4.      # polygon offset: the sheet lies just behind its lines and behind a field drawn on it
_IDS = 'su2SheetPointIds'


def is_sheet_id(id_):
    return isinstance(id_, str) and id_.startswith(PREFIX)


def is_sheet(actor):
    return bool(getattr(actor, '_su2Sheet', False))


def flat(data):
    """``data`` is a volume block whose cells all lie in one plane."""
    if data is None or not data.IsA('vtkPointSet') or not data.GetNumberOfCells():
        return False
    if data.IsA('vtkUnstructuredGrid'):
        from vtkmodules.vtkCommonDataModel import vtkCellTypes, vtkGenericCell
        types = vtkCellTypes()
        data.GetCellTypes(types)
        cell = vtkGenericCell()
        for i in range(types.GetNumberOfTypes()):
            cell.SetCellType(types.GetCellType(i))
            if cell.GetCellDimension() != 2:
                return False
    box = data.GetBounds()
    size = [box[2*i+1] - box[2*i] for i in range(3)]
    return min(size) <= 1e-9 * max(size)


def cells_of(data):
    """The cells of a flat block as vtkPolyData without fields, or None for any other block."""
    if not flat(data):
        return None
    from vtkmodules.vtkCommonDataModel import vtkPolyData
    from vtkmodules.vtkFiltersGeometry import vtkGeometryFilter
    bare = data.NewInstance()
    bare.CopyStructure(data)
    found = vtkGeometryFilter()
    found.SetInputData(bare)
    found.PassThroughPointIdsOn()
    found.SetOriginalPointIdsName(_IDS)
    found.Update()
    sheet = vtkPolyData()
    sheet.ShallowCopy(found.GetOutput())
    sheet.GetBounds()
    return sheet


def moved(sheet, data):
    """``sheet`` with the points that ``data``, the same mesh at another time, has."""
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkCommonDataModel import vtkPolyData
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    ids = sheet.GetPointData().GetArray(_IDS)
    if ids is None or not data.GetNumberOfPoints() or data.GetNumberOfPoints() <= ids.GetRange()[1]:
        return cells_of(data)
    points = vtkPoints()
    points.SetData(numpy_to_vtk(vtk_to_numpy(data.GetPoints().GetData())[vtk_to_numpy(ids)], deep=True))
    result = vtkPolyData()
    result.ShallowCopy(sheet)
    result.SetPoints(points)
    return result


class SheetInfo(mesh_model.ActorInfo):
    """Display data of one sheet. The Feature mode shows its boundaries only."""

    def __init__(self, sheet):
        from vtkmodules.vtkCommonDataModel import vtkPolyData
        super().__init__(sheet, featureEdges=vtkPolyData(), lazy=True)
        face = self._face
        face._su2Sheet = self._feature._su2Sheet = True
        mapper = face.GetMapper()
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(0., SHIFT)


async def add(model, volumes):
    """Give ``model`` one sheet for each flat block of ``volumes`` {zone: ActorInfo}. A worker finds the cells."""
    for zone, info in volumes.items():
        sheet = await mesh_model._inVtkWorker(cells_of, info.dataSet)
        if sheet is not None:
            model.setActorInfo(PREFIX + zone, SheetInfo(sheet))


def follow(model, blocks, view):
    """Move the sheets to the points of the displayed time."""
    for zone, block in blocks.items():
        info = model.actorInfo(PREFIX + zone)
        if info is None:
            continue
        sheet = moved(info.dataSet, block['internalMesh'].dataSet)
        if sheet is None:
            continue
        info._dataSet = sheet
        info.face.GetMapper().SetInputData(sheet)


def boundaries(infos):
    """``infos`` {ID: ActorInfo} without the sheets."""
    return {id_: info for id_, info in infos.items() if not is_sheet_id(id_)}
