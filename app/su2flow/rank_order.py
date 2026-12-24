"""Volumes that a parallel SU2 8.6.0 run writes: cells rank by rank, points in mesh order.

CFVMDataSorter sends every point to a linear partition of its global index, so the point
order of the file is that of the mesh for any number of ranks. The cells follow in rank
order, grouped by type inside each rank. SU2 writes no cell values, so their order carries
no result. What must hold is that the file joins the same points as the mesh.
"""
import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy

from .remap_volume import cell_ids
from .volume_layout import vtk_numbered
from .vtk_compat import cell_types


def same_mesh(grid, types, offsets, connectivity):
    """True when every project cell occurs once, with the project point numbers."""
    if (len(connectivity) != offsets[-1] or connectivity.min() < 0
            or connectivity.max() >= grid.GetNumberOfPoints()):
        return False
    try:
        cell_ids(grid, types, offsets, connectivity)
    except ValueError:
        return False
    return True


def ranked(grid, sections):
    """The same test for [(VTK type, zero-based rows)] of a CGNS file."""
    if not sections or any(not len(rows) for _, rows in sections):
        return False
    types = np.concatenate([np.full(len(rows), kind, dtype=np.uint8) for kind, rows in sections])
    widths = np.concatenate([np.full(len(rows), rows.shape[1]) for _, rows in sections])
    ids = np.concatenate([np.asarray(rows, dtype=np.int64).ravel() for _, rows in sections])
    return same_mesh(grid, types, np.r_[0, np.cumsum(widths)], ids)


def vtk_ranked(path, source, grid, coords, points, *, moving=False):
    # Structural output keeps the reference coordinates and adds a Displacement field.
    fixed = not moving or source.GetPointData().HasArray("Displacement")
    if not ((fixed and vtk_numbered(path, source, coords, points))
            or (moving and vtk_numbered(path, source, coords, points, moving=True))):
        return False
    # Coincident points are allowed where the mesh has them, for example at a baffle.
    if len(np.unique(points, axis=0)) != len(np.unique(coords.astype(points.dtype), axis=0)):
        return False
    cells = source.GetCells()
    return same_mesh(grid, vtk_to_numpy(cell_types(source)), vtk_to_numpy(cells.GetOffsetsArray()),
                     vtk_to_numpy(cells.GetConnectivityArray()))
