"""SURFACE_CGNS of SU2 8.6.0: one zone per plotted marker (CCGNSFileWriter.cpp, SetSurfaceMarkers)."""
from pathlib import Path

import h5py
import numpy as np

from .cgns import array, child, groups, one


def zones(path):
    """{marker name in the file: (coordinates, {field: values})}"""
    found = {}
    try:
        with h5py.File(Path(path), 'r') as f:
            base = one(f, b'CGNSBase_t')
            cell, dim = map(int, array(base, size=2))
            if dim not in (2, 3) or cell != dim - 1:
                raise ValueError('Expected an SU2 surface CGNS file.')
            for zone in groups(base, b'Zone_t'):
                name = zone.name.rsplit('/', 1)[1]
                if array(one(zone, b'ZoneType_t')).tobytes() != b'Unstructured':
                    raise ValueError(f'{name} is not unstructured.')
                count = int(array(zone, size=3)[0])
                place = one(zone, b'GridCoordinates_t')
                xyz = np.column_stack([array(child(place, 'Coordinate' + a), 'f', count) for a in 'XYZ'[:dim]])
                solution = one(zone, b'FlowSolution_t')
                for where in groups(solution, b'GridLocation_t'):
                    if array(where).tobytes() != b'Vertex':
                        raise ValueError(f'{name} holds values that are not on points.')
                fields = {node.name.rsplit('/', 1)[1]: array(node, 'f', count).astype(float)
                          for node in groups(solution, b'DataArray_t')}
                if not np.isfinite(xyz).all() or not all(np.isfinite(v).all() for v in fields.values()):
                    raise ValueError('The surface file holds nonfinite values.')
                found[name] = xyz.astype(float), fields
    except (OSError, KeyError, TypeError, RuntimeError) as exc:
        raise ValueError('Invalid or incomplete SU2 surface CGNS file.') from exc
    if not found:
        raise ValueError('The surface file holds no boundaries.')
    return found


def read(path):
    """(coordinates, {field: values}) with the points that markers share kept once."""
    parts = list(zones(path).values())
    names = list(parts[0][1])
    if any(set(fields) != set(names) for _, fields in parts):
        raise ValueError('The boundaries of the surface file hold different fields.')
    xyz = np.concatenate([p for p, _ in parts])
    found, first, owner = np.unique(xyz, axis=0, return_index=True, return_inverse=True)
    owner = owner.reshape(-1)
    fields = {}
    for name in names:
        values = np.concatenate([f[name] for _, f in parts])
        kept = values[first]
        if not np.allclose(kept[owner], values, rtol=2e-6, atol=2e-6 * float(np.abs(values).max())):
            raise ValueError(f'Boundaries disagree on {name} at a shared point.')
        fields[name] = kept
    return found, fields
