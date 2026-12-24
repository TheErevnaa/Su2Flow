"""Facet normals for signed Surface quantities on saved SU2 cuts."""

import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy


def closed(ids, reverse):
    """Check orientable manifold edge incidence on a triangle or segment cut."""
    faces = ids.copy()
    faces[reverse] = faces[reverse, ::-1]
    if len(np.unique(np.sort(faces, axis=1), axis=0)) != len(faces):
        raise ValueError("Duplicate facets on a signed sampled cut.")
    if ids.shape[1] == 2:
        _, counts = np.unique(faces, return_counts=True)
        consistent = len(np.unique(faces[:, 0])) == len(faces) and len(np.unique(faces[:, 1])) == len(
            faces
        )
    else:
        a, b = faces.ravel(), np.roll(faces, -1, axis=1).ravel()
        directed = np.column_stack((a, b))
        consistent = len(np.unique(directed, axis=0)) == len(directed)
        _, counts = np.unique(np.sort(directed, axis=1), axis=0, return_counts=True)
    if not consistent or np.any(counts > 2):
        raise ValueError("Non-manifold or inconsistently oriented sampled cut.")
    return bool(np.all(counts == 2))


def increasing(poly, grid, centers, normals, delta):
    owners = poly.GetCellData().GetArray("_su2flow_parent")
    if owners is None or owners.GetNumberOfTuples() != len(normals):
        raise ValueError("Cannot determine the source cells for an isosurface.")
    if np.any(np.abs(delta) <= np.ptp(delta) * 1.0e-12):
        raise ValueError(
            "The isovalue passes through mesh vertices. Choose a distinct level for signed flow."
        )
    xyz = vtk_to_numpy(grid.GetPoints().GetData()).astype(float)
    reverse = np.empty(len(normals), dtype=bool)
    checked_prisms = set()
    for i, owner in enumerate(vtk_to_numpy(owners)):
        if not 0 <= owner < grid.GetNumberOfCells():
            raise ValueError("Invalid isosurface source cell.")
        cell = grid.GetCell(int(owner))
        if cell.GetCellType() not in (5, 9, 10, 12, 13):
            raise ValueError(
                "Signed isosurfaces require linear triangles, quads, tetrahedra, hexahedra or straight prisms."
            )
        ids = [cell.GetPointId(j) for j in range(cell.GetNumberOfPoints())]
        if cell.GetCellType() == 13 and owner not in checked_prisms:
            from .quantity_volume import straight_prism_volumes
            if len(ids) != 6:
                raise ValueError("Expected six nodes per SU2 prism.")
            straight_prism_volumes(xyz[ids][None, :, :])
            checked_prisms.add(owner)
        values = delta[ids]
        pos = xyz[ids] - centers[i]
        sides = pos @ normals[i]
        tol = np.linalg.norm(pos, axis=1).max() * 1.0e-10
        if (
            not values.min() < 0 < values.max()
            or np.any(np.abs(sides) <= tol)
            or not (np.all((sides > 0) == (values > 0)) or np.all((sides < 0) == (values > 0)))
        ):
            raise ValueError(
                "The contour does not unambiguously separate lower and higher source values."
            )
        reverse[i] = bool((sides[0] > 0) != (values[0] > 0))
    return reverse


def orient(poly, ids, points, grid, *, center=None, delta=None):
    width = ids.shape[1]
    centers = points.mean(axis=1)
    edge = points[:, 1] - points[:, 0]
    if width == 2:
        if np.any(edge[:, 2] != 0):
            raise ValueError("Expected a 2D contour in the x-y plane.")
        normals = np.column_stack((edge[:, 1], -edge[:, 0], np.zeros(len(edge))))
    else:
        normals = np.cross(edge, points[:, 2] - points[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    if np.any(lengths <= 0) or not np.isfinite(lengths).all():
        raise ValueError("Degenerate facet on a signed sampled cut.")
    normals /= lengths[:, None]
    if center is not None:
        radial = centers - center
        projection = np.einsum("ij,ij->i", normals, radial)
        if np.any(np.abs(projection) <= np.linalg.norm(radial, axis=1) * 1.0e-10):
            raise ValueError("Cannot verify outward sphere normals.")
        reverse = projection < 0
    else:
        reverse = increasing(poly, grid, centers, normals, delta)
    is_closed = closed(ids, reverse)
    if center is not None and not is_closed:
        raise ValueError("A signed spherical report requires a closed surface.")
    normals[reverse] *= -1
    return np.repeat(normals, width, axis=0), is_closed
