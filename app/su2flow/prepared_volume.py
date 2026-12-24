"""The names FoamFlow graphics read, added to a copy of an SU2 result block.

Never import Qt here: the desktop process and the data server both use this
module, so a volume held by either has the same ``U``, ``p`` and cell values.
"""
import logging
import sys

from . import graphic_vectors, vortex

logger = logging.getLogger(__name__)

#: FoamFlow name -> the SU2 point scalar of the same quantity. Eddy_Viscosity (dynamic,
#: not nut), Heat_Flux and Skin_Friction mean something else and stay out.
SAME = {"T": "Temperature", "rho": "Density", "Ma": "Mach", "yPlus": "Y_Plus",
        "k": "Turb_Kin_Energy", "omega": "Omega"}


def q_values(gradient):
    """SU2 GetQCriterion: ||spin||² - ||strain||², which is -tr(G·G)."""
    import numpy as np
    g = np.asarray(gradient, float).reshape(-1, 3, 3)
    return -np.einsum("nij,nji->n", g, g)


def gradient_of(data):
    """du_i/dx_j of the prepared velocity at every point, nine values per row."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkCommonDataModel import vtkDataObject
    from vtkmodules.vtkFiltersGeneral import vtkGradientFilter
    source = data.NewInstance()
    source.CopyStructure(data)
    source.GetPointData().AddArray(data.GetPointData().GetArray("U"))
    gradient = vtkGradientFilter()
    gradient.SetInputData(source)
    gradient.SetInputScalars(vtkDataObject.FIELD_ASSOCIATION_POINTS, "U")
    gradient.SetResultArrayName("gradU")
    gradient.Update()
    return vtk_to_numpy(gradient.GetOutput().GetPointData().GetArray("gradU"))


def add_vortex(data, dimension):
    """Lambda2, swirling strength and helicity from the prepared velocity."""
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    points = data.GetPointData()
    if not points.HasArray("U") or not data.GetNumberOfCells():
        return data
    made = vortex.measures(vtk_to_numpy(points.GetArray("U")), gradient_of(data), dimension)
    output = data.NewInstance()
    output.ShallowCopy(data)
    for name, values in made.items():
        array = numpy_to_vtk(values, deep=True)
        array.SetName(name)
        output.GetPointData().AddArray(array)
    return output


def add_q(data):
    """Alias SU2's own Q_Criterion, else derive Q from the prepared velocity."""
    from vtkmodules.util.numpy_support import numpy_to_vtk
    points = data.GetPointData()
    if points.HasArray("Q"):
        return data
    own = points.GetArray("Q_Criterion")
    if own is not None and own.GetNumberOfComponents() == 1:
        array = own.NewInstance()
        array.DeepCopy(own)
    elif points.HasArray("U") and data.GetNumberOfCells():
        array = numpy_to_vtk(q_values(gradient_of(data)), deep=True)
    else:
        return data
    array.SetName("Q")
    output = data.NewInstance()
    output.ShallowCopy(data)
    output.GetPointData().AddArray(array)
    return output


def same_scalars(data):
    """Name the matching SU2 scalars as FoamFlow reads them. The values are shared."""
    points = data.GetPointData()
    found = [(name, points.GetArray(source)) for name, source in SAME.items()
             if points.HasArray(source) and not points.HasArray(name)]
    found = [(name, array) for name, array in found
             if array is not None and array.GetNumberOfComponents() == 1]
    if not found:
        return data
    output = data.NewInstance()
    output.ShallowCopy(data)
    for name, array in found:
        alias = array.NewInstance()
        alias.ShallowCopy(array)
        alias.SetName(name)
        output.GetPointData().AddArray(alias)
    return output


def leaf(data, dimension, volume, q, cells=(), swirl=False):
    if not data.GetNumberOfPoints():
        return data
    try:
        data = graphic_vectors.pressure_alias(data)
    except ValueError as exc:
        # An unsuitable p must not be drawn. The pressure contour reports the reason.
        logger.info("SU2 pressure alias: %s", exc)
        output = data.NewInstance()
        output.ShallowCopy(data)
        output.GetPointData().RemoveArray("p")
        output.GetCellData().RemoveArray("p")
        data = output
    data = graphic_vectors.prepared(data, dimension)
    data = same_scalars(data)
    if q and (volume or data.GetPointData().HasArray("Q_Criterion")):
        data = add_q(data)
    if swirl and volume:
        data = add_vortex(data, dimension)
    return graphic_vectors.cell_means(data, ("U", "p", "Q", *vortex.NAMES, *SAME, *cells))


def with_cell_means(block, names):
    """``block`` with cell means of further point fields. Shared where nothing is added."""
    from vtkmodules.vtkCommonDataModel import vtkMultiBlockDataSet
    output = block.NewInstance()
    output.ShallowCopy(block)
    for i in range(block.GetNumberOfBlocks()):
        child = block.GetBlock(i)
        if isinstance(child, vtkMultiBlockDataSet):
            output.SetBlock(i, with_cell_means(child, names))
        elif child is not None and child.GetNumberOfPoints():
            output.SetBlock(i, graphic_vectors.cell_means(child, names))
    return output


def prepare(block, dimension, q=False, cells=(), swirl=False):
    """A copy of ``block`` with the same regions, patches and names.

    ``cells`` are further point fields that need cell means. ``swirl`` adds the vortex measures."""
    from vtkmodules.vtkCommonDataModel import vtkCompositeDataSet, vtkMultiBlockDataSet
    if not isinstance(block, vtkMultiBlockDataSet):
        raise ValueError("Expected an SU2 result block.")
    if "su2flow_ui.volume_ops.registry" in sys.modules:
        # Every volume of the data process passes here, so it knows the SU2 operations.
        from . import volume_service_ops  # noqa: F401
    output = vtkMultiBlockDataSet()
    output.SetNumberOfBlocks(block.GetNumberOfBlocks())
    output.GetFieldData().ShallowCopy(block.GetFieldData())
    for i in range(block.GetNumberOfBlocks()):
        child, name = block.GetBlock(i), ""
        if block.HasMetaData(i):
            output.GetMetaData(i).Copy(block.GetMetaData(i))
            name = block.GetMetaData(i).Get(vtkCompositeDataSet.NAME())
        if isinstance(child, vtkMultiBlockDataSet):
            child = prepare(child, dimension, q, cells, swirl)
        elif child is not None:
            child = leaf(child, dimension, name == "internalMesh", q, cells, swirl)
        output.SetBlock(i, child)
    return output
