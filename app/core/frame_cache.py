"""Index of a time series plus a byte-budgeted cache of its volumes. No Qt.

``FrameStore`` maps each time key to a lazy handle, so ``values()`` and
``items()`` do not load anything. ``blocks(key)`` loads one frame. Loading,
digest checks and VTK decoding sit in the injected ``loader``. A data server can
supply its own loader and use the same index.

States of a frame:
  indexed   source digest and header were read, payload not decoded yet
  verified  payload decoded and accepted against the mesh and series schema
  failed    decoding was refused. Later requests repeat the recorded reason
"""
from __future__ import annotations

import math
import os
import re
import threading
import weakref
from collections import OrderedDict
from collections.abc import Mapping
from contextlib import contextmanager

from core import load_trace

VARIABLE = 'SU2FLOW_FRAME_CACHE_MB'
#: share of physical memory for decoded frames when the variable is not set
SHARE = .25
#: above this machine-wide use only pinned frames and the newest frame stay
PRESSURE = 80.


class FrameError(ValueError):
    """A frame of an imported series cannot be used."""

    def __init__(self, time, source, reason):
        super().__init__(f'{time} s · {source} · {reason}' if source else f'{time} s · {reason}')
        self.time, self.source, self.reason = time, source, str(reason)


class FrameBlocks(dict):
    """The regions of one decoded frame. Weakly referenced by the store after eviction."""
    __slots__ = ('derived', 'key', 'store', '__weakref__')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.derived = {}
        self.key = self.store = None     # set by the store that decodes the frame


class FrameHandle(Mapping):
    """Stands for a frame without holding its volumes."""
    __slots__ = ('store', 'time', '__weakref__')

    def __init__(self, store, time):
        self.store, self.time = store, time

    def __getitem__(self, region):
        if region not in self.store.regions:
            raise KeyError(region)
        return self.store.blocks(self.time)[region]

    def __iter__(self):
        return iter(self.store.regions)

    def __len__(self):
        return len(self.store.regions)

    def __contains__(self, region):
        return region in self.store.regions

    __hash__ = object.__hash__

    def __eq__(self, other):
        return self is other


def memory_percent():
    try:
        import psutil
        return psutil.virtual_memory().percent
    except Exception:   # noqa: BLE001 - the byte budget still applies
        return 0.


def default_budget():
    text = os.environ.get(VARIABLE, '')
    try:
        if text and float(text) >= 0:
            return int(float(text) * 1024 * 1024)
    except (ValueError, OverflowError):
        pass
    try:
        import psutil
        return int(psutil.virtual_memory().total * SHARE)
    except Exception:   # noqa: BLE001
        return 2 * 1024 ** 3


def _arrays(data):
    if data is None:
        return
    points = data.GetPoints() if hasattr(data, 'GetPoints') else None
    if points is not None:
        yield points.GetData()
    lists = [data.GetCells()] if data.IsA('vtkUnstructuredGrid') else []
    if data.IsA('vtkPolyData'):
        lists = [data.GetVerts(), data.GetLines(), data.GetPolys(), data.GetStrips()]
    for cells in lists:
        if cells is not None:
            yield cells.GetConnectivityArray()
            yield cells.GetOffsetsArray()
    for owner in (data.GetPointData(), data.GetCellData(), data.GetFieldData()):
        for i in range(owner.GetNumberOfArrays()):
            array = owner.GetAbstractArray(i)
            if array is not None:
                yield array


def datasets(blocks):
    for block in blocks.values():
        for actor in (block.get('internalMesh'), *block.get('boundary', {}).values()):
            if actor is not None and actor.dataSet is not None:
                yield actor.dataSet


def addresses(data):
    """Identity of each VTK array behind a dataset, for storage shared by all frames."""
    return {array.__this__ for array in _arrays(data)}


def cost(items, shared=()):
    """Bytes of the distinct arrays not in ``shared``."""
    seen, total = set(shared), 0
    for data in items:
        for array in _arrays(data):
            if array.__this__ not in seen:
                seen.add(array.__this__)
                total += array.GetActualMemorySize() * 1024
    return total


def finite_range(field):
    if field is None or field.GetNumberOfComponents() != 1:
        return None
    low, high = field.GetFiniteRange()
    return (low, high) if low <= high and math.isfinite(low) and math.isfinite(high) else None


def describe(blocks):
    """Plain metadata per region: counts, cell types, bounds and fields."""
    result = {}
    for name, block in blocks.items():
        data = block['internalMesh'].dataSet
        fields = []
        for kind, owner in (('point', data.GetPointData()), ('cell', data.GetCellData()),
                            ('corner', data.GetFieldData())):
            for i in range(owner.GetNumberOfArrays()):
                array = owner.GetArray(i)
                if array is not None:
                    fields.append(dict(name=array.GetName(), association=kind,
                                       components=array.GetNumberOfComponents(), dtype=array.GetDataTypeAsString(),
                                       range=finite_range(array)))
        kinds = data.GetDistinctCellTypesArray() if hasattr(data, 'GetDistinctCellTypesArray') else None
        result[name] = dict(points=data.GetNumberOfPoints(), cells=data.GetNumberOfCells(),
                            cellTypes=sorted(kinds.GetValue(i) for i in range(kinds.GetNumberOfValues())) if kinds else [],
                            bounds=tuple(data.GetBounds()), fields=fields)
    return result


def schema(volumes):
    """Sorted (region, association, name, components) of {region: dataset}. Reads no values."""
    return sorted((region, kind, array.GetName() or '', array.GetNumberOfComponents())
                  for region, data in volumes.items()
                  for kind, owner in (('point', data.GetPointData()), ('cell', data.GetCellData()),
                                      ('corner', data.GetFieldData()))
                  for array in map(owner.GetArray, range(owner.GetNumberOfArrays())) if array is not None)


class FrameStore(Mapping):
    """Times in order. ``loader(key)`` returns validated {region: block} for one time.

    ``sources``  {time: [dict(region=, name=, digest=, bytes=), …]} plain data
    ``finish``   called with each decoded frame after its metadata was recorded
    ``shared``   addresses of arrays every frame shares, left out of the budget
    ``structural`` regions the loader checks as input mesh plus displacement
    """

    def __init__(self, keys, loader, regions, *, sources=None, budget=None, shared=(), finish=None, moving=False,
                 structural=()):
        self.regions = tuple(regions)
        self.moving = moving
        self.structural = tuple(structural)
        self.budget = default_budget() if budget is None else budget
        self._loader, self._finish = loader, finish
        self._shared = frozenset(shared)
        self._handles = OrderedDict((key, FrameHandle(self, key)) for key in keys)
        self._index = {key: dict(time=key, state='indexed', sources=list((sources or {}).get(key, ())),
                                 regions=None, error=None) for key in self._handles}
        self._resident = OrderedDict()      # key -> (blocks, bytes)
        self._alive = weakref.WeakValueDictionary()
        self._pins = {}
        self._selected = None
        self._schema = None
        self._ranges = {}
        self._lock = threading.RLock()
        self._decoding = threading.RLock()  # the loader and ``finish`` keep state between regions
        self._epoch = 0                     # counts the changes of fields that ``finish`` adds

    # -- mapping of lazy handles
    def __getitem__(self, key):
        return self._handles[key]

    def __iter__(self):
        return iter(self._handles)

    def __len__(self):
        return len(self._handles)

    def __reversed__(self):
        return reversed(self._handles)

    __hash__ = object.__hash__

    def __eq__(self, other):
        return self is other

    @property
    def rules(self):
        """Checks every frame must pass. Another process that reads the sources applies the same ones."""
        return dict(structural=list(self.structural), schema=self._schema)

    # -- volumes
    def blocks(self, key):
        """The decoded frame. It stays alive as long as the caller holds it."""
        if key in self._handles and not self._lock._is_owned():
            # Decode without the lock, so another thread can use the frames in memory meanwhile.
            while self.held(key) is None and self._index[key]['state'] != 'failed':
                blocks = self.adopt(self.fetch(key))
                if blocks is not None:
                    return blocks
        with self._lock:
            if key not in self._handles:
                raise KeyError(key)
            found = self._resident.get(key)
            if found is not None:
                self._resident.move_to_end(key)
                return found[0]
            blocks = self._alive.get(key)
            if blocks is None:
                blocks = self._load(key)
                self._alive[key] = blocks
            self._resident[key] = blocks, self._cost(blocks)
            self.trim()
            return blocks

    def _decode(self, key):
        """(blocks, metadata, schema) of one frame. Changes nothing in the store."""
        with load_trace.stage('frame', time=key):
            blocks = FrameBlocks(self._loader(key))
            blocks.key, blocks.store = key, weakref.ref(self)
            if tuple(blocks) != self.regions:
                raise ValueError('The frame regions differ from the series.')
            fields = schema({name: block['internalMesh'].dataSet for name, block in blocks.items()})
            return blocks, describe(blocks), fields

    def _load(self, key):
        def decoded():
            with self._decoding:
                return self._decode(key)
        return self._accept(key, decoded)

    def _accept(self, key, decoded, finished=False):
        row = self._index[key]
        names = ', '.join(s['name'] for s in row['sources'])
        if row['state'] == 'failed':
            raise FrameError(key, names, row['error'])
        try:
            blocks, details, fields = decoded()
            if self._schema is not None and fields != self._schema:
                raise ValueError('Solution fields differ from the first frame.')
        except FrameError as exc:
            row.update(state='failed', error=exc.reason)
            raise
        except OSError as exc:      # may pass, so the frame can be asked for again
            raise FrameError(key, names, exc) from exc
        except (ValueError, KeyError, ArithmeticError) as exc:
            row.update(state='failed', error=str(exc) or type(exc).__name__)
            raise FrameError(key, names, row['error']) from exc
        self._schema = fields
        row.update(state='verified', regions=details)
        if self._finish is not None and not finished:
            with self._decoding:
                self._finish(blocks)
        return blocks

    # -- frames read by a worker
    def held(self, key):
        """The frame when it is in memory, else None. Loads nothing."""
        with self._lock:
            return self._alive.get(key)

    def changed(self):
        """Fields added by ``finish`` changed. A frame a worker is reading now is read again."""
        with self._lock:
            self._epoch += 1

    def fetch(self, key, prepare=None):
        """Decode a frame in a worker without holding the store. ``adopt`` takes the result.

        ``prepare(blocks)`` can add display data. The current frame stays usable meanwhile."""
        epoch = self._epoch
        with self._decoding:
            try:
                found = self._decode(key)
            except (ValueError, KeyError, ArithmeticError, OSError) as exc:
                return key, epoch, exc, 0
            if self._finish is not None:
                self._finish(found[0])
        if prepare is not None:
            prepare(found[0])
        return key, epoch, found, self._cost(found[0])

    def adopt(self, fetched):
        """Take a fetched frame. None when its fields are out of date. FrameError as from ``blocks``."""
        key, epoch, found, size = fetched
        with self._lock:
            if key in self._alive:
                return self.blocks(key)

            def decoded():
                if isinstance(found, Exception):
                    raise found
                return found
            if epoch != self._epoch and not isinstance(found, Exception):
                return None
            blocks = self._accept(key, decoded, finished=True)
            self._alive[key] = blocks
            self._resident.pop(key, None)
            self._resident[key] = blocks, size
            self.trim()
            return blocks

    def recount(self, key):
        """Count display data that was added to a frame in memory."""
        with self._lock:
            if key in self._resident:
                blocks = self._resident[key][0]
                self._resident[key] = blocks, self._cost(blocks)
                self.trim()

    def _cost(self, blocks):
        extra = [d for item in list(blocks.derived.values()) for d in _leaves(item)]
        return cost([*datasets(blocks), *extra], self._shared)

    def derive(self, key, name, build):
        """Display data made from a frame, cached and counted with it."""
        kept = self.blocks(key)     # noqa: F841 - read before the lock is taken, alive until it is
        with self._lock:
            blocks = self.blocks(key)
            if name not in blocks.derived:
                blocks.derived[name] = build(blocks)
                if key in self._resident:
                    self._resident[key] = blocks, self._cost(blocks)
                    self.trim()
            return blocks.derived[name]

    def trim(self):
        """Evict least recently used frames. Pinned frames and the newest one stay."""
        with self._lock:
            limit = 0 if len(self._resident) > 1 and memory_percent() >= PRESSURE else self.budget
            total = sum(size for _, size in self._resident.values())
            for key in list(self._resident)[:-1]:
                if total <= limit:
                    break
                if not self._pins.get(key):
                    total -= self._resident.pop(key)[1]

    # -- pins
    def pin(self, key):
        """Load and keep a frame until the matching ``unpin``. Pins are counted."""
        kept = self.blocks(key)     # noqa: F841
        with self._lock:
            blocks = self.blocks(key)
            self._pins[key] = self._pins.get(key, 0) + 1
            return blocks

    def unpin(self, key):
        with self._lock:
            left = self._pins.get(key, 0) - 1
            if left < 0:
                raise ValueError(f'{key} s is not pinned.')
            if left:
                self._pins[key] = left
            else:
                del self._pins[key]
                self.trim()

    @contextmanager
    def pinned(self, key):
        blocks = self.pin(key)
        try:
            yield blocks
        finally:
            self.unpin(key)

    def select(self, key):
        """Pin the displayed frame. The previous one keeps its pin when loading fails."""
        kept = self.blocks(key)     # noqa: F841
        with self._lock:
            blocks = self.pin(key)
            previous, self._selected = self._selected, key
            if previous is not None:
                self.unpin(previous)
            return blocks

    # -- index
    @property
    def selected(self):
        return self._selected

    def resident(self):
        """{time: blocks} already in memory. Loads nothing."""
        with self._lock:
            return {key: self._alive[key] for key in self._handles if key in self._alive}

    def info(self, key):
        """Plain, serialisable index row. ``regions`` is None until the frame was decoded."""
        with self._lock:
            row = self._index[key]
            return dict(row, sources=[dict(s) for s in row['sources']], resident=key in self._resident,
                        pins=self._pins.get(key, 0))

    def states(self):
        return {key: row['state'] for key, row in self._index.items()}

    def fields(self, key, region=None):
        """Field rows of a frame. Decodes it once when its payload was never read."""
        kept = self.blocks(key) if self._index[key]['regions'] is None else None    # noqa: F841
        with self._lock:
            if self._index[key]['regions'] is None:
                self.blocks(key)
            return self._index[key]['regions'][region or self.regions[0]]['fields']

    def bounds(self, key, region):
        with self._lock:
            if self._index[key]['regions'] is None:
                self.blocks(key)
            return self._index[key]['regions'][region]['bounds']

    def range(self, key, region, name, cell=False):
        """Finite scalar range of one frame, or None. Kept after eviction."""
        kind = 'cell' if cell else 'point'
        with self._lock:
            token = key, region, kind, name
            if token in self._ranges:
                return self._ranges[token]
            row = next((f for f in self.fields(key, region)
                        if f['name'] == name and f['association'] == kind), None)
            if row is not None:
                value = row['range']
            else:   # added after decoding, such as mesh quality. It can still appear later.
                data = self.blocks(key)[region]['internalMesh'].dataSet
                field = (data.GetCellData() if cell else data.GetPointData()).GetArray(name)
                if field is None:
                    return None
                value = finite_range(field)
            self._ranges[token] = value
            return value

    def usage(self):
        with self._lock:
            return dict(budget=self.budget, bytes=sum(s for _, s in self._resident.values()),
                        resident=list(self._resident), pins=dict(self._pins))


def _leaves(item):
    if item is None:
        return
    if item.IsA('vtkCompositeDataSet'):
        for i in range(item.GetNumberOfBlocks()):
            yield from _leaves(item.GetBlock(i))
    else:
        yield item


_VARYING = re.compile(rb'\s(?:offset|RangeMin|RangeMax)="[^"]*"')


def signature(path, raw):
    """Comparable header of a frame file, or None when only decoding can tell.

    A matching header is not a verified payload.
    """
    suffix = os.path.splitext(str(path))[1].lower()
    if suffix == '.dat':
        from core.result_data import RESTART_MAGIC, restart_header
        if raw[:4] in RESTART_MAGIC:
            _, count, precision, names = restart_header(raw[:20 + 33 * 65535], len(raw))
            return 'restart', count, precision, tuple(names)
    if suffix == '.vtu':
        head = raw[:1 << 20]
        end = head.find(b'<AppendedData')
        if end > 0:
            return 'vtu', _VARYING.sub(b'', head[:end])
    return None
