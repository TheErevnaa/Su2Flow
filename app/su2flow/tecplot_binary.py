"""Tecplot SZL (.szplt) volumes from SU2 8.6.0 CTecplotBinaryFileWriter.

SU2 writes these through TecIO, and the format has no public specification. This
adapter calls the TecIO reader in a library that the user already has. SU2Flow
does not ship or download TecIO.
"""
import ctypes as C
import ctypes.util
import os
from pathlib import Path

import numpy as np

from .tecplot_volume import PADDING

VARIABLE = 'SU2FLOW_TECIO'
MAGIC = b'#!SZPLT'
ZONES = {3: (9, 4, 2), 5: (12, 8, 3)}     # TecIO zone type: VTK default, width, dimension
MISSING = ('Binary Tecplot (.szplt) needs the TecIO library from Tecplot or a build. Set the '
           f'{VARIABLE} environment variable to its full path, or write PARAVIEW or TECPLOT_ASCII.')
_H, _I, _L = C.c_void_p, C.c_int32, C.c_int64


def recognized(path):
    path = Path(path)
    if path.suffix.lower() != '.szplt':
        return False
    with path.open('rb') as stream:
        return stream.read(len(MAGIC)) == MAGIC


def library(path=None):
    path = path or os.environ.get(VARIABLE) or ctypes.util.find_library('tecio')
    if not path:
        raise ValueError(MISSING)
    if os.path.dirname(path) and not Path(path).is_file():
        raise ValueError(f'TecIO library not found: {path}')
    try:
        lib = C.CDLL(str(path))
        lib.tecFileReaderOpen
        return lib
    except (OSError, AttributeError) as exc:
        raise ValueError(f'Cannot use the TecIO library {path}: {exc}') from None


class _File:
    def __init__(self, lib, path):
        self.lib, self.handle = lib, _H()
        self.call('tecFileReaderOpen', str(path).encode(), C.byref(self.handle))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.lib.tecFileReaderClose(C.byref(self.handle))

    def call(self, name, *args):
        if getattr(self.lib, name)(*args):
            raise ValueError(f'TecIO could not read this file ({name}).')

    def get(self, name, kind, *args):
        value = kind()
        self.call(name, self.handle, *args, C.byref(value))
        return value.value

    def text(self, name, *args):
        value = C.c_char_p()
        self.call(name, self.handle, *args, C.byref(value))
        try:
            return (value.value or b'').decode('utf8')
        finally:
            self.lib.tecStringFree(C.byref(value))


def read(path, lib=None):
    """names, value matrix, zero-based connectivity rows, dimension and solution time."""
    if Path(path).is_file() and not recognized(path):
        raise ValueError('This is no SZPLT file. The solver writes .szplt and never .plt. '
                         'Export PARAVIEW or TECPLOT_ASCII.')
    lib = lib or library()
    with _File(lib, path) as f:
        if f.get('tecDataSetGetNumZones', _I) != 1:
            raise ValueError('Expected the single volume zone that the solver writes.')
        zone = _I(1)
        kind = f.get('tecZoneGetType', _I, zone)
        if kind not in ZONES:
            raise ValueError('Expected an FEQUADRILATERAL or FEBRICK volume zone.')
        _, width, dim = ZONES[kind]
        i, j, k = _L(), _L(), _L()
        f.call('tecZoneGetIJK', f.handle, zone, C.byref(i), C.byref(j), C.byref(k))
        n, m = i.value, j.value
        if n < 1 or m < 1:
            raise ValueError('The Tecplot volume is empty.')
        names, columns = [], []
        for v in range(1, f.get('tecDataSetGetNumVars', _I) + 1):
            var = _I(v)
            name = f.text('tecVarGetName', var)
            if f.get('tecZoneVarIsPassive', _I, zone, var) or f.get('tecZoneVarGetValueLocation', _I, zone, var) != 1:
                raise ValueError(f'Expected nodal values for {name}.')
            if f.get('tecZoneVarGetNumValues', _L, zone, var) != n:
                raise ValueError(f'Incomplete values for {name}.')
            values = np.empty(n)
            f.call('tecZoneVarGetDoubleValues', f.handle, zone, var, _L(1), _L(n),
                   values.ctypes.data_as(C.POINTER(C.c_double)))
            names.append(name)
            columns.append(values)
        if len(set(names)) != len(names) or names[:dim] != list('xyz'[:dim]) or len(names) <= dim:
            raise ValueError('Expected coordinates and point fields from the solver.')
        if f.get('tecZoneNodeMapGetNumValues', _L, zone, _L(m)) != m * width:
            raise ValueError('Incomplete Tecplot connectivity.')
        wide = f.get('tecZoneNodeMapIs64Bit', _I, zone)
        nodes = np.empty(m * width, dtype=np.int64 if wide else np.int32)
        f.call('tecZoneNodeMapGet64' if wide else 'tecZoneNodeMapGet', f.handle, zone, _L(1), _L(m),
               nodes.ctypes.data_as(C.POINTER(_L if wide else _I)))
        # SU2 sets a strand only for transient zones.
        time = f.get('tecZoneGetSolutionTime', C.c_double, zone) if f.get('tecZoneGetStrandID', _I, zone) > 0 else None
    values = np.column_stack(columns)
    if not np.isfinite(values).all():
        raise ValueError('Nonfinite Tecplot field value.')
    nodes = nodes.astype(np.int64).reshape(m, width) - 1
    if nodes.min() < 0 or nodes.max() >= n:
        raise ValueError('Tecplot connectivity names points outside the zone.')
    return names, values, nodes, dim, time


def cells(nodes, dim):
    """VTK type and vertex rows after removing the padding SU2 adds to smaller shapes."""
    kinds = np.zeros(len(nodes), dtype=np.uint8)
    rows = {}
    # Each padding pattern fixes how many distinct vertices a row has.
    distinct = 1 + (np.diff(np.sort(nodes, axis=1), axis=1) != 0).sum(axis=1)
    for kind in ((5, 9) if dim == 2 else (10, 12, 13, 14)):
        pattern = np.array(PADDING[kind])
        size = pattern.max() + 1
        first = np.array([int(np.flatnonzero(pattern == v)[0]) for v in range(size)])
        match = (kinds == 0) & (distinct == size) & (nodes[:, first][:, pattern] == nodes).all(axis=1)
        kinds[match] = kind
        rows[kind] = nodes[match][:, first]
    if not kinds.all():
        raise ValueError('Invalid Tecplot element padding or shape.')
    return kinds, rows


def grid(names, values, nodes, dim):
    from vtkmodules.util.numpy_support import numpy_to_vtk
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkUnstructuredGrid
    from vtkmodules.util.numpy_support import numpy_to_vtkIdTypeArray
    kinds, rows = cells(nodes, dim)
    out, points = vtkUnstructuredGrid(), vtkPoints()
    xyz = np.zeros((len(values), 3))
    xyz[:, :dim] = values[:, :dim]
    points.SetData(numpy_to_vtk(xyz, deep=True))
    out.SetPoints(points)
    order = [k for k in rows if len(rows[k])]
    widths = np.concatenate([np.full(len(rows[k]), rows[k].shape[1]) for k in order])
    array = vtkCellArray()
    array.SetData(numpy_to_vtkIdTypeArray(np.r_[0, np.cumsum(widths)].astype(np.int64), deep=True),
                  numpy_to_vtkIdTypeArray(np.concatenate([rows[k].ravel() for k in order]).astype(np.int64), deep=True))
    types = numpy_to_vtk(np.concatenate([np.full(len(rows[k]), k, dtype=np.uint8) for k in order]), deep=True)
    out.SetCells(types, array)
    for i, name in enumerate(names[dim:], dim):
        data = numpy_to_vtk(np.ascontiguousarray(values[:, i]), deep=True)
        data.SetName(name)
        out.GetPointData().AddArray(data)
    # SU2 writes vectors as one variable per component.
    for name in names[dim:]:
        parts = [name[:-1] + a for a in 'xyz'[:dim]]
        if name.endswith('_x') and all(p in names for p in parts) and name[:-2] not in names:
            columns = [values[:, names.index(p)] for p in parts] + [np.zeros(len(values))] * (3 - dim)
            data = numpy_to_vtk(np.column_stack(columns), deep=True)
            data.SetName(name[:-2])
            out.GetPointData().AddArray(data)
    return out


def attached(path, base, dimension, lib=None):
    """Static mesh only. Parallel files repeat halo points, which must agree."""
    from .remap_volume import remap
    names, values, nodes, dim, _ = read(path, lib)
    if dim != dimension:
        raise ValueError('The Tecplot volume dimension differs from the mesh.')
    return remap(grid(names, values, nodes, dim), base)


def recorded_time(path, lib=None):
    return read(path, lib)[-1]
