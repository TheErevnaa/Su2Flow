"""Open a CGNS file, stored as HDF5 or as ADF, as one h5py node tree.

ADF is the older CGNS container. SU2 8.6.0 reads both. An ADF file is checked and copied into an HDF5
tree in memory, laid out as the CGNS library lays it out, so the callers read one kind of tree. The file
is untrusted: every pointer, count, size and depth is bounded by the file, and no node is read twice.

This is a new reader. The layout follows adf/ADF_internals.c, ADF_internals.h and ADF_interface.c of the
CGNS library in SU2 8.6.0. Its licence text is in NOTICE.
"""
from io import BytesIO
import re
from uuid import uuid4

import h5py
import numpy as np

HDF5 = b'\x89HDF\r\n\x1a\n'
ADF = b'\xc0\xa8\xa3\xa9ADF Database Version '
BLOCK = 4096
HEADER, NODE, ENTRY = 186, 246, 44     # bytes of the file header, a node header and a child entry
MAX_NODES = 100_000
MAX_DEPTH = 32
SKIP = (b'FlowSolution_t', b'DiscreteData_t')     # values that the mesh import never reads


def is_adf(data):
    return bytes(data[:len(ADF)]) == ADF


def open_tree(data, arrays=True):
    """An open h5py.File. arrays=False leaves out the values of an ADF file, for callers that need names."""
    if bytes(data[:len(HDF5)]) == HDF5:
        return h5py.File(BytesIO(data), 'r')
    if not is_adf(data):
        raise ValueError('Choose a CGNS file, in HDF5 or ADF form.')
    f = h5py.File(f'adf-{uuid4().hex}', 'w', driver='core', backing_store=False, block_size=1 << 22)
    try:
        for key, text in (('name', 'HDF5 MotherNode'), ('label', 'Root Node of HDF5 File'), ('type', 'MT')):
            f.attrs[key] = np.bytes_(text)
        _Reader(data).copy(f, arrays)
    except BaseException:
        f.close()
        raise
    return f


def as_hdf5(data):
    """The same file as HDF5 bytes. HDF5 input is returned unchanged."""
    if bytes(data[:len(HDF5)]) == HDF5:
        return data
    with open_tree(data) as f:
        f.flush()
        return f.id.get_file_image()


def _bad(text):
    return ValueError(f'The ADF CGNS file is damaged: {text}.')


class _Reader:
    def __init__(self, data):
        self.data = memoryview(data)
        self.size = len(self.data)
        head = self.take(0, HEADER)
        if any(head[at:at + 4] != b'AdF%d' % i for i, at in enumerate((32, 64, 96, 102, 130, 182))):
            raise _bad('the file header is incomplete')
        version = head[25:28]
        if not re.fullmatch(rb'[AB][0-9A-Fa-f]{2}', version) or head[28:29] == b'>' or int(version[1:], 16) > 2:
            raise ValueError('This ADF version is unsupported. Save the CGNS file again with a current program.')
        self.text = version[:1] == b'A'         # version A writes numbers as hexadecimal text, B as integers
        self.separator = b' ' if self.text and int(version[1:], 16) < 2 else b'>'
        order = head[100:101]
        if order not in (b'L', b'B'):
            raise ValueError('This ADF file uses the number format of a Cray or of one machine. Save it again '
                             'as HDF5 CGNS or in an IEEE format.')
        self.order = '<' if order == b'L' else '>'
        width = [self.hex(head[at:at + 2]) for at in range(106, 118, 2)]     # char, short, int, long, float, double
        self.types = {b'C1': ('i1', width[0], 1), b'B1': ('u1', 1, 1), b'I4': ('i4', width[2], 4),
                      b'U4': ('u4', width[2], 4), b'I8': ('i8', width[3], 8), b'U8': ('u8', width[3], 8),
                      b'R4': ('f4', width[4], 4), b'R8': ('f8', width[5], 8)}
        self.root = self.pointer(head[134:146])
        if self.pointer(head[146:158]) >= self.size:        # it names the last byte
            raise _bad('the end of the file is missing')
        self.left = self.size                   # values never add up to more than the file holds
        self.seen = set()

    def take(self, at, count):
        if at < 0 or count < 0 or at + count > self.size:
            raise ValueError('The ADF CGNS file is cut short or damaged.')
        return bytes(self.data[at:at + count])

    @staticmethod
    def hex(text):
        if not re.fullmatch(rb'[0-9A-Fa-f]+', text):
            raise _bad('a position or count is unreadable')
        return int(text, 16)

    def pointer(self, raw):
        if self.text:
            block, offset = self.hex(raw[:8]), self.hex(raw[8:])
        else:
            order = 'little' if self.order == '<' else 'big'
            block, offset = int.from_bytes(raw[:8], order), int.from_bytes(raw[8:], order)
        if offset > BLOCK:
            raise _bad('a pointer is out of range')
        return block * BLOCK + offset

    def chunk(self, at, start, end, what='a record'):
        """First byte and length between the tags of a variable record."""
        head = self.take(at, 16)
        stop = self.pointer(head[4:])
        if head[:4] != start or stop < at + 16 or self.take(stop, 4) != end:
            raise _bad(f'{what} has no valid start or end')
        return at + 16, stop - at - 16

    @staticmethod
    def name(raw):
        text = raw.split(b'\0')[0].rstrip(b' ')
        if not text or text in (b'.', b'..') or b'/' in text or not all(32 <= c < 127 for c in text):
            raise _bad('a node has an invalid name')
        return text.decode('ascii')

    def node(self, at):
        if at in self.seen:
            raise _bad('two nodes share one record')
        self.seen.add(at)
        if len(self.seen) > MAX_NODES:
            raise ValueError(f'This ADF file has too many nodes, more than {MAX_NODES}.')
        raw = self.take(at, NODE)
        if raw[:4] != b'NoDe' or raw[-4:] != b'TaiL':
            raise _bad('a node is incomplete')
        rank = self.hex(raw[128:130])
        if rank > 12:
            raise _bad('a node has too many dimensions')
        dims = [raw[130 + 8 * i:138 + 8 * i] for i in range(rank)]
        order = 'little' if self.order == '<' else 'big'
        return dict(name=self.name(raw[4:36]), label=raw[36:68].split(b'\0')[0].rstrip(b' '),
                    count=self.hex(raw[68:76]), table=raw[84:96],
                    type=raw[96:128].split(b'\0')[0].rstrip(b' ').upper(),
                    dims=[self.hex(d) if self.text else int.from_bytes(d, order) for d in dims],
                    chunks=self.hex(raw[226:230]), data=raw[230:242])

    def children(self, node):
        if not node['count']:
            return []
        if node['count'] > MAX_NODES:
            raise ValueError(f'This ADF file has too many nodes, more than {MAX_NODES}.')
        first, length = self.chunk(self.pointer(node['table']), b'SNTb', b'snTE', 'a node list')
        if node['count'] * ENTRY > length:
            raise _bad('a node list is incomplete')
        raw = self.take(first, node['count'] * ENTRY)
        found = [(self.name(raw[i:i + 32]), self.pointer(raw[i + 32:i + ENTRY])) for i in range(0, len(raw), ENTRY)]
        if len({name for name, _ in found}) != len(found):
            raise _bad('two nodes have the same name')
        return found

    def values(self, node):
        """One array, its blocks joined, or None where the file stores no values."""
        if node['type'] in (b'', b'MT'):
            return None
        if node['type'] not in self.types:
            raise ValueError(f'The ADF node {node["name"]} has an unsupported data type.')
        if not node['chunks'] or not node['dims']:
            return None
        code, width, usual = self.types[node['type']]
        if width != usual:
            raise ValueError(f'The ADF node {node["name"]} uses an unsupported number size.')
        total = width
        for n in node['dims']:
            total *= n
        if not 0 < total <= self.left:
            raise _bad(f'the size of {node["name"]} does not fit the file')
        self.left -= total
        at = self.pointer(node['data'])
        if node['chunks'] == 1:
            blocks = [at]
        else:
            first, length = self.chunk(at, b'DCtb', b'dcTE')
            if node['chunks'] * 24 > length:
                raise _bad(f'the block list of {node["name"]} is incomplete')
            raw = self.take(first, node['chunks'] * 24)
            blocks = [self.pointer(raw[i:i + 12]) for i in range(0, len(raw), 24)]
        parts, need = [], total
        for at in blocks:
            if not need:
                break
            first, length = self.chunk(at, b'DaTa', b'dEnD')
            parts.append(self.data[first:first + min(need, length)])
            need -= len(parts[-1])
        if need:
            raise _bad(f'values of {node["name"]} are missing')
        raw = parts[0] if len(parts) == 1 else b''.join(parts)
        found = np.frombuffer(raw, f'{self.order}{code[0]}{width}')
        # ADF dimensions run first index fastest. HDF5 lists the same bytes in reverse.
        return found.astype(code, copy=False).reshape(node['dims'][::-1])

    def copy(self, f, arrays):
        root = self.node(self.root)
        todo = [(f, name, at, 1, arrays) for name, at in reversed(self.children(root))]
        while todo:
            parent, name, at, depth, read = todo.pop()
            if depth > MAX_DEPTH:
                raise ValueError(f'This ADF file nests more than {MAX_DEPTH} levels of nodes.')
            node = self.node(at)
            if node['name'] != name:
                raise _bad(f'the name of {name} differs from its list entry')
            if node['type'] == b'LK':
                self.link(node)
            group = parent.create_group(name)
            for key, text, size in (('name', name.encode(), 33), ('label', node['label'], 33), ('type', node['type'], 3)):
                group.attrs.create(key, np.bytes_(text), dtype=f'S{size}')
            read = read and node['label'] not in SKIP
            values = self.values(node) if read else None
            if values is not None:
                group.create_dataset(' data', data=values)
            todo.extend((group, child, place, depth + 1, read) for child, place in reversed(self.children(node)))

    def link(self, node):
        text = self.values(dict(node, type=b'C1'))
        target = b'' if text is None else text.tobytes()
        if target.split(self.separator)[0].strip(b' \0') and self.separator in target:
            raise ValueError(f'The CGNS node {node["name"]} points to another file. Save the mesh as one CGNS file.')
        raise ValueError(f'The CGNS node {node["name"]} is a link. Linked CGNS nodes are unsupported.')
