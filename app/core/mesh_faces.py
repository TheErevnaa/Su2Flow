"""Faces of linear cells as arrays, for meshes with millions of cells. No Python object per face.

The order is that of a walk through the cells: a face stands where its first cell names it, with
the node order of that cell. A face takes part once however many cells share it.
"""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import os
import sys

import numpy as np

from core.mesh_arrays import table
from core.su2_quality import FACES

STEP = 65536
THREADS = max(1, min(6, (os.cpu_count() or 2)//2))
# Odd 64-bit factors of the hash. Equal hashes are compared node by node, so chance never decides.
_FACTORS = np.array([0x9E3779B97F4A7C15, 0xC2B2AE3D27D4EB4F, 0x165667B19E3779F9, 0xD6E8FEB86659FD93,
                     0xA0761D6478BD642F, 0xE7037ED1A0B428DB, 0x8EBC6AF09C88C6E3, 0x589965CC75374CC3], dtype=np.uint64)


class _Idle:
    def checkpoint(self):
        pass

    def progress(self, fraction, text=''):
        pass

    def watch(self, *algorithms):
        pass


def job():
    """The running background job, for progress and Cancel. Outside one, a job that does nothing."""
    module = sys.modules.get('su2flow_ui.volume_ops.job')
    return module.current() if module else _Idle()


def steps(count, size=STEP, text=''):
    """Slices of ``count`` rows. Cancel takes effect before each one."""
    running = job()
    for start in range(0, count, size):
        running.checkpoint()
        if text:
            running.progress(start/count, text)
        yield start, min(count, start+size)


def spread(fn, slices, text=''):
    """``fn(*slice)`` of every slice, in the order of the slices. A few threads do the work.

    Cancel takes effect between the slices."""
    slices, running = list(slices), job()
    threads = min(THREADS, len(slices))
    if threads < 2:
        for i, part in enumerate(slices):
            running.checkpoint()
            running.progress(i/len(slices), text)
            yield fn(*part)
        return
    pool, waiting = ThreadPoolExecutor(threads, 'mesh-check'), deque()
    try:
        for i, part in enumerate(slices):
            running.checkpoint()
            waiting.append(pool.submit(fn, *part))
            if len(waiting) > threads:          # few results wait at a time
                running.progress(i/len(slices), text)
                yield waiting.popleft().result()
        while waiting:
            yield waiting.popleft().result()
    finally:
        pool.shutdown(cancel_futures=True)


def of_kinds(cells):
    """(VTK type, cell IDs) in the order the types first appear."""
    kinds, first = np.unique(cells.types, return_index=True)
    return [(int(kind), np.flatnonzero(cells.types == kind)) for kind in kinds[np.argsort(first)]]


def nodes_of(cells, ids, width):
    """Node IDs of cells that all have ``width`` nodes."""
    return cells.connectivity[cells.offsets[ids][:, None]+np.arange(width)]


def _ascending(rows):
    """Each row sorted. Faces have two to four nodes, where column minima beat a general sort."""
    c = [rows[:, k] for k in range(rows.shape[1])]
    pairs = {1: (), 2: ((0, 1),), 3: ((0, 1), (1, 2), (0, 1)), 4: ((0, 1), (2, 3), (0, 2), (1, 3), (1, 2))}.get(len(c))
    if pairs is None:
        return np.sort(rows, axis=1)
    for a, b in pairs:
        c[a], c[b] = np.minimum(c[a], c[b]), np.maximum(c[a], c[b])
    return np.column_stack(c)


def _hash(rows):
    total = np.zeros(len(rows), dtype=np.uint64)
    for k in range(rows.shape[1]):
        total += rows[:, k].astype(np.uint64)*_FACTORS[k]
    return total


def match(rows):
    """Rows with the same nodes in any order: (order, start of each set in it, size of each set, hash of each set).

    Inside a set the rows keep their order."""
    rows = _ascending(rows)
    job().checkpoint()
    key = _hash(rows)
    order = np.argsort(key, kind='stable')
    job().checkpoint()
    key = key[order]
    new = np.ones(len(key), dtype=bool)
    np.not_equal(key[1:], key[:-1], out=new[1:])
    for start, stop in steps(max(len(key)-1, 0), 1 << 20):
        a, b = order[start:stop], order[start+1:stop+1]
        if not (new[start+1:stop+1] | (rows[a] == rows[b]).all(axis=1)).all():     # two faces, one hash
            order = np.lexsort(rows.T)
            new[1:] = (rows[order[1:]] != rows[order[:-1]]).any(axis=1)
            key = None
            break
    starts = np.flatnonzero(new)
    return order, starts, np.diff(np.append(starts, len(new))), None if key is None else key[starts]


class Group:
    """All faces with the same number of nodes.

    nodes, seq: node IDs and place in the walk. count: cells at the face. more: all cells of a face with over two.
    cell, local: the first two cells and the number of the face in each, -1 where there is none."""

    def __init__(self, cells, width):
        parts = []
        for kind, ids in of_kinds(cells):
            faces = [(j, f) for j, f in enumerate(FACES[kind]) if len(f) == width]
            if not faces:
                continue
            local, corners = np.array([j for j, _ in faces]), np.array([f for _, f in faces])
            size = len(faces)
            nodes = np.empty((len(ids)*size, width), dtype=cells.small)
            cell, side = np.empty(len(nodes), dtype=ids.dtype), np.empty(len(nodes), dtype=np.int8)
            for start, stop in steps(len(ids)):         # one repeat of all rows would hold the window
                cell[start*size:stop*size] = np.repeat(ids[start:stop], size)
                side[start*size:stop*size] = np.tile(local, stop-start)
                nodes[start*size:stop*size] = nodes_of(cells.table, ids[start:stop], cells.widths[kind])[:, corners].reshape(-1, width)
            parts.append((nodes, cell, side))
        nodes, cell, local = parts[0] if len(parts) == 1 else map(np.concatenate, zip(*parts))
        seq = cells.before[cell]+local
        if len(parts) > 1:
            walk = np.argsort(seq, kind='stable')
            nodes, cell, local, seq = nodes[walk], cell[walk], local[walk], seq[walk]
        self.width = width
        order, starts, count, key = match(nodes)
        first = order[starts]
        rank = np.zeros(len(nodes), dtype=bool)
        rank[first] = True
        walk = np.flatnonzero(rank)             # first mentions, in the order of the walk
        place = np.empty(len(nodes), dtype=np.int64)
        place[walk] = np.arange(len(walk))
        ids = place[first]                      # face number of each set
        del place, rank
        self.nodes, self.seq = nodes[walk], seq[walk]
        self.count = np.empty(len(walk), dtype=np.int64)
        self.count[ids] = count
        second = np.full(len(walk), -1, dtype=np.int64)
        two = count > 1
        second[ids[two]] = order[starts[two]+1]
        self.cell = np.column_stack((cell[walk], np.where(second < 0, -1, cell[second])))
        self.local = np.column_stack((local[walk], np.where(second < 0, -1, local[second])))
        crowded = np.flatnonzero(count > 2)
        self.more = {int(ids[k]): cell[order[starts[k]:starts[k]+count[k]]] for k in crowded}
        self._key, self._ids = key, ids

    def __len__(self):
        return len(self.nodes)

    def cells_of(self, face):
        """Every cell at one face, in the order of the walk."""
        many = self.more.get(int(face))
        return (self.cell[face][:self.count[face]] if many is None else many).tolist()

    def cells_at(self, chosen):
        """The cells at all faces of a mask."""
        found = self.cell[chosen]
        more = [cells for face, cells in self.more.items() if chosen[face]]
        return np.concatenate([found[found >= 0], *more])

    def find(self, rows):
        """Face number for rows of nodes in any order, -1 for none."""
        if self._key is None:                   # a hash that stood for two faces cannot be searched
            order, starts, size, _ = match(np.concatenate((self.nodes, rows)))
            result = np.full(len(self)+len(rows), -1, dtype=np.int64)
            first = np.repeat(order[starts], size)
            result[order] = np.where(first < len(self), first, -1)
            return result[len(self):]
        key = _hash(_ascending(rows))
        at = np.minimum(np.searchsorted(self._key, key), len(self._key)-1)
        ids = self._ids[at]
        same = (self._key[at] == key) & (_ascending(self.nodes[ids]) == _ascending(rows)).all(axis=1)
        return np.where(same, ids, -1)


class Faces:
    """Every face of a zone, grouped by its number of nodes."""

    def __init__(self, elements):
        self.table = cells = table(elements)
        self.types = cells.types
        self.widths, counts = {}, np.zeros(int(cells.types.max(initial=0))+1, dtype=np.int64)
        for kind in np.unique(cells.types).tolist():
            counts[kind] = len(FACES[kind])
            self.widths[kind] = 1+max(max(f) for f in FACES[kind])
            if (cells.sizes[cells.types == kind] != self.widths[kind]).any():
                raise ValueError(f'A cell of type {kind} needs {self.widths[kind]} nodes.')
        self.before = np.concatenate(([0], np.cumsum(counts[cells.types])))[:-1]    # faces before each cell
        self.small = np.int32 if cells.connectivity.max(initial=0) < 2**31 else np.int64
        widths = sorted({len(f) for kind in self.widths for f in FACES[kind]})
        self.groups = {}
        for i, width in enumerate(widths):
            job().progress(i/len(widths), 'faces of the cells')
            self.groups[width] = Group(self, width)
        self._others = {}

    def __len__(self):
        return sum(map(len, self.groups.values()))

    def others(self, group, chosen, side):
        """Nodes of the first or second cell (``side``) at each chosen face that are not on it, in cell order.

        Shorter lists repeat their first node."""
        width = group.width
        if width not in self._others:
            size = max((self.widths[k]-width for k in self.widths for f in FACES[k] if len(f) == width))
            pick = np.zeros((max(self.widths)+1, 6, size), dtype=np.int64)
            for kind, n in self.widths.items():
                for j, face in enumerate(FACES[kind]):
                    if len(face) == width:
                        rest = [v for v in range(n) if v not in face]
                        pick[kind, j] = (rest+[rest[0]]*size)[:size]
            self._others[width] = pick
        cell = group.cell[chosen, side]
        local = self._others[width][self.types[cell], group.local[chosen, side]]
        return self.table.connectivity[self.table.offsets[cell][:, None]+local]

    def nodes(self, group, chosen, side):
        """Nodes of the chosen faces in the order the first or second cell (``side``) gives them."""
        corners = np.zeros((max(self.widths)+1, 6, group.width), dtype=np.int64)
        for kind in self.widths:
            for j, face in enumerate(FACES[kind]):
                if len(face) == group.width:
                    corners[kind, j] = face
        cell = group.cell[chosen, side]
        local = corners[self.types[cell], group.local[chosen, side]]
        return self.table.connectivity[self.table.offsets[cell][:, None]+local]

    def place(self, group, face, cell):
        """Number of a face in one of its cells."""
        kind, *nodes = self.table[cell]
        wanted = sorted(group.nodes[face].tolist())
        return next(j for j, f in enumerate(FACES[kind]) if sorted(nodes[k] for k in f) == wanted)

    def find(self, rows):
        """(width, face number) arrays of a cell table of boundary faces. Number -1: no such face."""
        rows = table(rows)
        width, found = rows.sizes, np.full(len(rows), -1, dtype=np.int64)
        for size, group in self.groups.items():
            ids = np.flatnonzero(width == size)
            if len(ids):
                found[ids] = group.find(nodes_of(rows, ids, size))
        return width, found


def repeated_cells(elements):
    """(cell, first cell with the same nodes) for each cell whose nodes an earlier cell already has."""
    cells = table(elements)
    later, first = [], []
    for width in np.unique(cells.sizes).tolist():
        ids = np.flatnonzero(cells.sizes == width)
        order, starts, size, _ = match(nodes_of(cells, ids, width))
        owner = np.repeat(order[starts], size)
        more = owner != order
        later.append(ids[order[more]])
        first.append(ids[owner[more]])
    if not later:
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    later, first = np.concatenate(later), np.concatenate(first)
    walk = np.argsort(later)
    return later[walk], first[walk]
