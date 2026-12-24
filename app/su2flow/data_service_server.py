"""The 1.1.7 data server with an SU2 reader behind its unchanged protocol.

Entry: python -m su2flow.data_service_server. Never import Qt here.
A case the window registered is read as SU2. Every other case keeps the
original OpenFOAM reader.
"""
from hashlib import sha256
import logging
from pathlib import Path
import shutil
import sys
import time

from su2flow_ui.services.data_server import memory_check, protocol
from su2flow_ui.services.data_server.server import RequestError, SERIAL, Server, warmUp

from . import data_service_shm
from .data_service_dataset import Dataset, DatasetError, case_key, payload

#: Shared memory of answers the window has not acknowledged yet.
PENDING_LIMIT = 1 << 30
PENDING_WAIT = 30.
#: Operations that build no geometry need no memory check.
LIGHT_OPS = frozenset(('volume.release', 'volume.meta', 'volume.region', 'select.release',
                       'section.release', 'field.range', 'boundary.patches',
                       'su2.range', 'su2.nearest', 'su2.probe', 'su2.seeds'))


class Su2Reader:
    """The reader interface the server's request handlers use."""
    source = SERIAL

    def __init__(self, dataset):
        self.dataset = dataset

    @property
    def meshRead(self):
        return self.dataset.meshRead

    def times(self):
        return self.dataset.times()

    def hasTime(self, value):
        return self.dataset.has_time(value)

    def info(self):
        # Field names are known after a read. An empty list never claims "no fields".
        return dict(times=self.times(), patches=[], cellArrays=[], pointArrays=[], label64=False,
                    su2=dict(revision=self.dataset.descriptor['revision']))


class Su2Server(Server):
    def __init__(self, inStream, outStream):
        self.descriptors = {}
        self.blobs = {}
        self._payload = None
        super().__init__(inStream, outStream)

    # registration: no answer is awaited for these frames
    def do_su2_data(self, rid, message):
        data = message['data']
        if sha256(data).hexdigest() != message['sha256']:
            raise RequestError(protocol.READ_ERROR, 'SU2 source checksum mismatch.')
        self.blobs[message['sha256']] = data

    def do_su2_register(self, rid, message):
        descriptor = message['descriptor']
        key = case_key(descriptor['case'])
        self._forget(key)
        self.descriptors[key] = descriptor
        self._trim()

    def do_su2_unregister(self, rid, message):
        key = case_key(message['case'])
        self._forget(key)
        self.descriptors.pop(key, None)
        self._trim()

    def _trim(self):
        used = {s['blob'] for d in self.descriptors.values()
                for s in [d['mesh'], *(z for f in d.get('frames', ()) for z in f['zones'].values())] if 'blob' in s}
        for name in set(self.blobs) - used:
            del self.blobs[name]

    def _forget(self, key):
        """Drop the warm reader and every read held for the case."""
        from su2flow_ui.volume_ops import client, serving
        for name in [k for k in self.readers if case_key(k[0]) == key]:
            del self.readers[name]
        with serving._lock:
            gone = [serving._reads.pop(k) for k in list(serving._reads) if case_key(k[0]) == key]
        for name in gone:
            client.release(serving._stub(name))

    # reads
    def _descriptor(self, case):
        return self.descriptors.get(case_key(case)) if self.descriptors and case else None

    def reader(self, message, refresh=False):
        descriptor = self._descriptor(message['case'])
        if descriptor is None:
            return super().reader(message, refresh)
        source = message.get('source') or SERIAL
        if source != SERIAL:
            raise RequestError(protocol.UNSUPPORTED, 'SU2 results have no processor folders.')
        key = (str(Path(message['case'])), source)
        current = self.readers.get(key)
        if current is None or refresh:
            self.readers.clear()
            current = self.readers[key] = Su2Reader(Dataset(descriptor, self.blobs))
        return current

    def _fits(self, message, estimate):
        if message.get('skipMemoryCheck'):
            return
        found = memory_check.verdict(estimate, message.get('memoryLimit'))
        if found is None:
            return
        details = dict(found[1], offers=[])
        raise RequestError(protocol.MEMORY_REFUSED,
                           f"This SU2 read does not fit in memory: {estimate['cells']:,} elements need about "
                           f"{details['needGB']} GB of RAM ({details['freeGB']} GB free).", details)

    def _build(self, rid, message, reader, phase, value, make):
        dataset = reader.dataset
        try:
            self._fits(message, dataset.estimate(value))
            sources = dataset.frame_sources(value) if value is not None else []
            if not dataset.meshRead:
                sources = [dataset.descriptor['mesh'], *sources]
            if rid is not None:
                self.send({'id': rid, 'kind': protocol.PLAN, 'phase': phase, 'files': len(sources),
                           'bytes': sum(dataset.size(s) for s in sources)})
            return make()
        except DatasetError as exc:
            raise RequestError(exc.kind, str(exc), exc.details) from exc

    def readNow(self, message, value, rid=None):
        reader = self.reader(message, refresh=bool(message.get('refresh')))
        if not isinstance(reader, Su2Reader):
            return super().readNow(message, value, rid)
        if not reader.hasTime(value):
            raise RequestError(protocol.TIME_UNAVAILABLE, f'No SU2 data for {message.get("timeName", value)}.')
        self.warnings()
        out = self._build(rid, message, reader, 'read', value, lambda: reader.dataset.volume_tree(value))
        self.lastWarnings = self.warnings()
        return out

    def do_mesh(self, rid, message):
        if self._descriptor(message['case']) is None:
            return super().do_mesh(rid, message)
        started = time.perf_counter()
        reader = self.reader(message, refresh=bool(message.get('refresh')))
        out = self._build(rid, message, reader, 'mesh', None,
                          lambda: reader.dataset.mesh_tree(bool(message.get('internalOnly'))))
        self.sendDataset(rid, out, started)

    def do_boundary(self, rid, message):
        if self._descriptor(message['case']) is None:
            return super().do_boundary(rid, message)
        started = time.perf_counter()
        reader = self.reader(message)
        out = self._build(rid, message, reader, 'mesh', None,
                          lambda: reader.dataset.boundary_tree(message.get('regions')))
        self.sendDataset(rid, out, started)

    def do_estimate(self, rid, message):
        if self._descriptor(message['case']) is None:
            return super().do_estimate(rid, message)
        self.result(rid, self.reader(message).dataset.estimate(message.get('time')))

    # operations on a held volume
    def do_volume(self, rid, message):
        ref = message.get('ref') or {}
        descriptor = self._descriptor(ref.get('case'))
        if descriptor is None:
            return super().do_volume(rid, message)
        if message.get('op') not in LIGHT_OPS:
            self._filter_fits(ref, message)
        self._payload = payload(descriptor, ref.get('region') or '', ref.get('time') or 0.)
        reader = next((r for r in self.readers.values()
                       if isinstance(r, Su2Reader) and r.dataset.descriptor is descriptor), None)
        self._payload['id_ranges'] = reader.dataset.id_ranges() if reader else None
        try:
            super().do_volume(rid, message)
        finally:
            self._payload = None

    def _filter_fits(self, state, message):
        """Refuse a filter when twice its input would not fit: one working copy, one result."""
        from su2flow_ui.volume_ops import client, serving
        try:
            view = client.viewOf(serving.refFrom(state))
        except client.VolumeReleased:
            return                  # the original handler answers this
        block = getattr(view, 'block', None)
        size = 2048 * block.GetActualMemorySize() if block is not None else 0
        meta = view.ref.meta
        self._fits(message, dict(cells=meta.nCells or 0, polyhedra=0, peakBytes=size, commitBytes=size))

    def result(self, rid, value):
        if self._payload is not None and isinstance(value, dict) and isinstance(value.get('info'), dict):
            value = dict(value, info=dict(value['info'], su2=self._payload))
        super().result(rid, value)

    def sendDataset(self, rid, obj, started, warnings=()):
        if self.descriptors:
            self._room(obj)
        for row in warnings:
            if self._payload is not None and isinstance(row, dict) and 'volume_ops' in row:
                row['volume_ops']['info']['su2'] = self._payload
        super().sendDataset(rid, obj, started, warnings)

    def _room(self, obj):
        """Bound the answers in shared memory. The pipe thread frees them on acknowledgement."""
        size = 1024 * obj.GetActualMemorySize()
        end = time.monotonic() + PENDING_WAIT
        while True:
            with self.pendingLock:
                held = sum(block.size for block in self.pending.values())
            if not held or held + size <= PENDING_LIMIT:
                break
            if time.monotonic() > end:
                raise RequestError(protocol.MEMORY_REFUSED, 'The window has not taken the previous results yet.')
            time.sleep(.005)
        if sys.platform.startswith('linux') and shutil.disk_usage('/dev/shm').free < size:
            raise RequestError(protocol.MEMORY_REFUSED, 'Shared memory (/dev/shm) has no room for this result.')


def main():
    # As the original entry: the protocol owns the real stdout.
    import os
    out = os.fdopen(os.dup(sys.stdout.fileno()), 'wb')
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr,
                        format='SU2 data server %(levelname)s %(name)s: %(message)s')
    data_service_shm.install()
    import itertools
    from su2flow_ui.volume_ops import ref
    ref._counter = itertools.count(int(os.environ.get('SU2FLOW_REF_START', '1')))   # see REFS in the client
    warmUp()
    Su2Server(sys.stdin.buffer, out).run()


if __name__ == '__main__':
    main()
