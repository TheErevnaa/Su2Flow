"""Read the binary mesh of SU2 8.6.0 (.su2b, OUTPUT_FILES= MESH_BINARY of SU2_DEF).

Layout from CSU2MeshBinaryFileWriter.cpp and CSU2BinaryMeshReaderBase.cpp. The project keeps
ASCII meshes, so the file is converted without losing a digit.
"""
import numpy as np

from .mesh_text import WIDTH, Zone, check

NAME = 65       # SU2_BINARY_STRING_SIZE, option_structure.hpp 271
SHORT = 'The SU2 binary mesh is incomplete.'


class _Data:
    def __init__(self, raw):
        self.raw, self.at = memoryview(raw), 0
        size = int(self.take('<i4', 1)[0])
        self.order = '<'
        if size not in (4, 8):
            self.order, self.at = '>', 0
            size = int(self.take('>i4', 1)[0])
            if size not in (4, 8):
                raise ValueError('This is not an SU2 binary mesh.')
        self.conn = f'{self.order}u{size}'

    def take(self, kind, count):
        kind = np.dtype(kind)
        end = self.at + kind.itemsize * count
        if count < 0 or end > len(self.raw):
            raise ValueError(SHORT)
        values = np.frombuffer(self.raw, kind, count, self.at)
        self.at = end
        return values

    def integer(self):
        return int(self.take(self.order + 'i4', 1)[0])

    def count(self):
        return int(self.take(self.conn, 1)[0])


def _elements(data, count, tail):
    """[(type, rows)] in file order. tail is 1 where a global index follows the nodes."""
    offsets = data.take(data.conn, count + 1).astype(np.uint64)
    if offsets[0] != 0 or offsets[-1] > len(data.raw):
        raise ValueError(SHORT)
    offsets = offsets.astype(np.int64)
    values = data.take(data.conn, int(offsets[-1])).astype(np.int64)
    sizes = np.diff(offsets)
    if (sizes < 1).any():
        raise ValueError('The SU2 binary mesh holds invalid element offsets.')
    kinds = values[offsets[:-1]] if count else np.empty(0, np.int64)
    expected = np.array([WIDTH.get(int(k), -9) for k in np.unique(kinds)])
    if (expected < 0).any():
        raise ValueError('The SU2 binary mesh holds an unsupported element type.')
    widths = expected[np.searchsorted(np.unique(kinds), kinds)] if count else sizes
    if (sizes != widths + 1 + tail).any():
        raise ValueError('The SU2 binary mesh holds an element of the wrong size.')
    parts = []
    cuts = np.flatnonzero(np.diff(kinds)) + 1
    for first, last in zip(np.r_[0, cuts], np.r_[cuts, count]) if count else ():
        width = int(widths[first])
        parts.append((int(kinds[first]), values[offsets[first:last, None] + 1 + np.arange(width)]))
    return parts


def zones(raw):
    data = _Data(raw)
    total = data.integer()
    if not 1 <= total <= 1000:
        raise ValueError('The SU2 binary mesh holds an invalid zone count.')
    found = []
    for number in range(1, total + 1):
        if data.integer() != number:
            raise ValueError('The zones of the SU2 binary mesh are not in order.')
        dim = data.integer()
        if dim not in (2, 3):
            raise ValueError('The SU2 binary mesh holds an invalid dimension.')
        cells = _elements(data, data.count(), 1)
        table = data.take([('x', data.order + 'f8', (dim,)), ('id', data.conn)], data.count())
        if not np.array_equal(table['id'], np.arange(len(table))):
            raise ValueError('The point numbers of the SU2 binary mesh are not in order.')
        markers = {}
        for _ in range(data.integer()):
            name = data.take('u1', NAME).tobytes().split(b'\0')[0]
            try:
                name = name.decode('ascii')
            except UnicodeDecodeError:
                raise ValueError('A boundary name in the SU2 binary mesh is not ASCII.') from None
            if name == 'SEND_RECEIVE' or name in markers:
                raise ValueError(f'The solver cannot read boundary {name} from a binary mesh.')
            markers[name] = _elements(data, data.count(), 0)
        zone = Zone(dim, table['x'].astype(float), cells, markers)
        check(zone, f'Zone {number}')
        found.append(zone)
    if data.at != len(data.raw):
        raise ValueError('The SU2 binary mesh holds extra data at its end.')
    return found
