"""Single-zone nodal output of SU2 8.6.0 CCGNSFileWriter, on a fixed mesh."""

from io import BytesIO
from collections import Counter
import h5py
import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy

from core.result_data import attach_fields
from .cgns import array, child, groups, one, sections
from .volume_layout import grouped, CGNS_ORDER


def _verify_cells(source, zone, grid):
    # The solver may reverse or reorder marker facets. Require the complete
    # original incidence on each named marker before using project patches.
    names = [m.name[:32] for m in zone.markers]     # CGNS names end after 32 characters
    if len(set(names)) != len(names):
        raise ValueError("Two boundaries have the same first 32 characters. Use PARAVIEW output.")
    boundaries = {
        name: Counter((face[0], *sorted(face[1:])) for face in m.cells)
        for name, m in zip(names, zone.markers)
    }
    interior = []
    for name, dimension, kind, ids in sections(source, len(zone.points), zone.ndime, lambda: None):
        if dimension == zone.ndime:
            if kind is None:
                raise ValueError("Expected type-grouped SU2 CGNS volume sections.")
            interior.append((kind, ids))
            continue
        if kind is None:
            rows = (tuple(map(int, line.split())) for line in ids)
        else:
            rows = ((kind, *row) for row in ids)
        facets = Counter((row[0], *sorted(row[1:])) for row in rows)
        if boundaries.pop(name, None) != facets:
            raise ValueError("The CGNS boundary differs from the active mesh: " + name)
    from .rank_order import ranked
    if boundaries or not (grouped(grid, interior, CGNS_ORDER) or ranked(grid, interior)):
        raise ValueError(
            "SU2 CGNS volume connectivity or boundary coverage differs from the active mesh."
        )


def _columns(source, coords, n, dim):
    location = one(source, b"FlowSolution_t")
    if location.name.rsplit("/", 1)[1] not in ("Fields", "SU2 Fields"):
        raise ValueError("Expected the SU2 CGNS Fields volume solution.")
    # Default location for FlowSolution_t is Vertex. SU2 writes no explicit location.
    locations = list(groups(location, b"GridLocation_t"))
    if len(locations) > 1 or (locations and array(locations[0], size=6).tobytes() != b"Vertex"):
        raise ValueError("Expected vertex fields in the SU2 CGNS volume.")
    for label in (b"Rind_t", b"IndexRange_t", b"IndexArray_t"):
        if any(groups(location, label)):
            raise ValueError("Expected full vertex arrays without rind or partial ranges.")
    fields = {}
    for node in groups(location, b"DataArray_t"):
        name = node.name.rsplit("/", 1)[1]
        if name.strip() != name or name.casefold() in ("pointid", "vtkghosttype", "x", "y", "z"):
            raise ValueError("Ambiguous SU2 CGNS field name.")
        if child(node, " data").shape != (n,):
            raise ValueError("Expected one CGNS value per vertex.")
        values = array(node, "f", n)
        if values.dtype.itemsize not in (4, 8) or not np.isfinite(values).all():
            raise ValueError("Expected finite single or double precision CGNS fields.")
        fields[name] = values
    if not fields:
        raise ValueError("No SU2 CGNS volume fields.")
    return {**{name: coords[:, i] for i, name in enumerate("xyz"[:dim])}, **fields}


def attached(raw, grid, zone, solver=None):
    if getattr(zone, "su2_fem", None) or solver in ("FEM_EULER", "FEM_NAVIER_STOKES", "FEM_LES"):
        raise ValueError("Use a verified DG restart for element-local samples.")
    if not raw.startswith(b"\x89HDF\r\n\x1a\n"):
        raise ValueError("Expected HDF5 CGNS data from SU2.")
    dim = zone.ndime
    n = len(zone.points)
    try:
        with h5py.File(BytesIO(raw), "r") as f:
            base = one(f, b"CGNSBase_t")
            if tuple(array(base, size=2)) != (dim, dim):
                raise ValueError(
                    "Choose an SU2 volume matching the project dimension, excluding surfaces."
                )
            source = one(base, b"Zone_t")
            if (
                source.name not in ("/Base/Zone", "/Base/SU2 Zone")
                or array(one(source, b"ZoneType_t"), size=12).tobytes() != b"Unstructured"
            ):
                raise ValueError("Expected one unstructured SU2 CGNS volume zone.")
            if tuple(array(source, size=3)) != (n, len(zone.elements), 0):
                raise ValueError("CGNS point or cell count differs from the active mesh.")
            if any(groups(source, b"ZoneGridConnectivity_t")) or any(
                groups(source, b"ZoneIterativeData_t")
            ):
                raise ValueError("Use a single fixed SU2 CGNS zone per snapshot.")
            geometry = one(source, b"GridCoordinates_t")
            axes = ["Coordinate" + a for a in "XYZ"[:dim]]
            if any(groups(geometry, b"Rind_t")) or {
                v.name.rsplit("/", 1)[1] for v in groups(geometry, b"DataArray_t")
            } != set(axes):
                raise ValueError("Expected Cartesian SU2 CGNS coordinates without rind.")
            arrays = [array(child(geometry, k), "f", n) for k in axes]
            coords = np.column_stack(arrays)
            reference = vtk_to_numpy(grid.GetPoints().GetData())[:, :dim]
            if (
                any(a.dtype.itemsize != 8 for a in arrays)
                or not np.array_equal(coords, reference)
                or len(np.unique(coords, axis=0)) != n
            ):
                raise ValueError("CGNS coordinates differ or point order is ambiguous.")
            _verify_cells(source, zone, grid)
            fields = _columns(source, coords, n, dim)
    except (OSError, KeyError, TypeError, RuntimeError) as exc:
        raise ValueError("Invalid or incomplete SU2 CGNS solution.") from exc
    return attach_fields(grid, fields, dim)
