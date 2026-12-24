"""Immutable array storage behind the point and cell sequences of an SU2 mesh.

Both tables read like the previous lists of tuples: iteration, length, indexing,
slices and equality give plain Python values. Array users take ``.array``,
``.types``, ``.offsets`` and ``.connectivity`` without a copy.
"""
from __future__ import annotations

import numpy as np

BLOCK = 65536


def _lock(array):
    array = np.ascontiguousarray(array)
    if array.base is not None or not array.flags.owndata:
        array = array.copy()
    array.flags.writeable = False
    return array


class _Rows:
    __slots__ = ()
    __hash__ = None

    def __bool__(self):
        return len(self) > 0

    def __getitem__(self, item):
        if isinstance(item, slice):
            start, stop, step = item.indices(len(self))
            if step == 1:
                return list(self._rows(start, max(start, stop)))
            return [self._row(i) for i in range(start, stop, step)]
        index = item.__index__()
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError('list index out of range')
        return self._row(index)

    def __iter__(self):
        for start in range(0, len(self), BLOCK):
            yield from self._rows(start, min(len(self), start + BLOCK))

    def __eq__(self, other):
        if self is other:
            return True
        if type(other) is type(self):
            return self._same(other)
        if isinstance(other, (list, tuple)):
            return len(other) == len(self) and all(a == b for a, b in zip(self, other))
        return NotImplemented

    def __repr__(self):
        return f'<{type(self).__name__} {len(self)} rows>'


class PointTable(_Rows):
    __slots__ = ('array',)

    def __init__(self, array):
        array = np.asarray(array, dtype=np.float64)
        if array.ndim != 2 or array.shape[1] != 3:
            raise ValueError('Expected three coordinates per point.')
        self.array = _lock(array)

    def __len__(self):
        return len(self.array)

    def _row(self, index):
        return tuple(self.array[index].tolist())

    def _rows(self, start, stop):
        return map(tuple, self.array[start:stop].tolist())

    def _same(self, other):
        return np.array_equal(self.array, other.array)

    def __array__(self, dtype=None, copy=None):
        # A writable copy, as numpy made from the former list.
        return np.array(self.array, dtype=dtype, copy=True)

    def __deepcopy__(self, memo):
        return self

    def __reduce__(self):
        return PointTable, (np.array(self.array),)


class CellTable(_Rows):
    """Cells as (type, node, node, …) tuples over offsets and connectivity arrays."""
    __slots__ = ('types', 'offsets', 'connectivity', '_compact')

    def __init__(self, types, offsets, connectivity):
        self.types = _lock(np.asarray(types, dtype=np.int64))
        self.offsets = _lock(np.asarray(offsets, dtype=np.int64))
        self.connectivity = _lock(np.asarray(connectivity, dtype=np.int64))
        if (self.types.ndim != 1 or self.connectivity.ndim != 1 or len(self.offsets) != len(self.types) + 1
                or self.offsets[0] != 0 or self.offsets[-1] != len(self.connectivity)
                or np.any(np.diff(self.offsets) < 0)):
            raise ValueError('Inconsistent cell offsets.')
        self._compact = None

    @classmethod
    def from_rows(cls, rows):
        rows = list(rows)
        lengths = np.fromiter((len(r) - 1 for r in rows), dtype=np.int64, count=len(rows))
        offsets = np.concatenate(([0], np.cumsum(lengths))).astype(np.int64)
        types = np.fromiter((r[0] for r in rows), dtype=np.int64, count=len(rows))
        ids = np.fromiter((i for r in rows for i in r[1:]), dtype=np.int64, count=int(offsets[-1]))
        return cls(types, offsets, ids)

    @classmethod
    def join(cls, tables):
        tables = list(tables)
        if len(tables) == 1:
            return tables[0]
        starts = np.cumsum([0, *(len(t.connectivity) for t in tables)])
        offsets = [t.offsets[:-1] + s for t, s in zip(tables, starts)] + [starts[-1:]]
        return cls(np.concatenate([t.types for t in tables]), np.concatenate(offsets),
                   np.concatenate([t.connectivity for t in tables]))

    def __len__(self):
        return len(self.types)

    @property
    def sizes(self):
        return np.diff(self.offsets)

    def _row(self, index):
        a, b = self.offsets[index:index + 2]
        return (int(self.types[index]), *self.connectivity[a:b].tolist())

    def _rows(self, start, stop):
        if stop <= start:
            return
        first = int(self.offsets[start])
        ids = self.connectivity[first:int(self.offsets[stop])].tolist()
        ends = (self.offsets[start:stop + 1] - first).tolist()
        for kind, a, b in zip(self.types[start:stop].tolist(), ends, ends[1:]):
            yield (kind, *ids[a:b])

    def _same(self, other):
        return (np.array_equal(self.types, other.types) and np.array_equal(self.offsets, other.offsets)
                and np.array_equal(self.connectivity, other.connectivity))

    def compact(self):
        """(sorted original point IDs, connectivity in that local numbering). Computed once."""
        if self._compact is None:
            ids, local = np.unique(self.connectivity, return_inverse=True)
            self._compact = _lock(ids), _lock(local.reshape(-1).astype(np.int64))
        return self._compact

    def __deepcopy__(self, memo):
        return self

    def __reduce__(self):
        return CellTable, tuple(np.array(a) for a in (self.types, self.offsets, self.connectivity))


def points(rows):
    """Freeze coordinates. Rows numpy cannot hold exactly stay as they are."""
    if isinstance(rows, PointTable) or not len(rows):
        return rows
    try:
        return PointTable(rows)
    except (TypeError, ValueError, OverflowError):
        return rows


def cells(rows):
    if isinstance(rows, CellTable):
        return rows
    try:
        return CellTable.from_rows(rows)
    except (TypeError, ValueError, OverflowError, IndexError):
        return rows


def table(rows):
    """A CellTable, or the conversion error for rows no VTK grid could hold."""
    return rows if isinstance(rows, CellTable) else CellTable.from_rows(rows)
