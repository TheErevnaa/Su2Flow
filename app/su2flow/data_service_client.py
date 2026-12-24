"""Window side of the SU2 data server: the 1.1.7 client plus SU2 case registration.

Requests, answers, shared memory, progress, soft cancel, force stop and crash
restart stay in DataServerClient. This class starts the SU2 entry module, sends
the registered cases to every new server process and ends requests whose data
was replaced. asyncio only, no Qt.
"""
from functools import wraps
from hashlib import sha256
import os
from pathlib import Path
import itertools
import queue
import subprocess
import asyncio
import threading
import time

from su2flow_ui.services.data_server import protocol
from su2flow_ui.services.data_server.client import DataServerClient, DataServerError, _packageRoot
from su2flow_core.no_window import no_window_flags

from . import data_service_shm
from .data_service_dataset import SUFFIXES, case_key, payload, region_names

#: One pipe frame holds less than 4 GB. Stay well inside it.
MAX_SOURCE = 3 << 30


#: Volume references are numbered from 1 in every process. A graphic keeps its old number after
#: the process has gone, so each process, and the window, gets numbers of its own.
REFS = 10 ** 9
#: Part of the RAM that stays free next to the data process.
RESERVE = .1
#: Errors after which the same request is answered in the window process.
LOCAL_AFTER = (protocol.MEMORY_REFUSED, 'Crashed', 'Stopped')


class StaleReply(DataServerError):
    """The SU2 data was replaced while the request was running."""

    def __init__(self, message='The SU2 data was replaced while this request was running.'):
        super().__init__('StaleReply', message)


def free_memory():
    import psutil
    return psutil.virtual_memory().available


def reserve():
    import psutil
    return RESERVE * psutil.virtual_memory().total


def goes_local(error):
    """Whether the process failed or lacks memory. Wrong data and Cancel are answers, not failures."""
    if not isinstance(error, DataServerError) or isinstance(error, StaleReply):
        return False
    return error.kind in LOCAL_AFTER or 'MemoryError' in str(error) or 'bad allocation' in str(error)


class Su2DataServerClient(DataServerClient):
    def __init__(self, python=None):
        super().__init__(python)
        data_service_shm.install()
        self._su2 = {}          # case key -> (descriptor, {sha256: bytes})
        self._refused = {}      # case key -> reason the case cannot be served
        self._request_case = {}  # request ID -> case key
        self.off = None         # why the process is switched off, or None
        self._lost = {}         # refs of the stopped process: key -> how to read that time again
        self.told = lambda text: None       # the window's console

    # process
    def _spawn(self):
        """DataServerClient._spawn with the SU2 entry module and its import path."""
        started = time.perf_counter()
        root = _packageRoot()
        app = Path(__file__).resolve().parents[1]
        paths = [root, *(p for p in (root / 'vendor',) if p.is_dir()), app]
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join([*map(str, paths), *filter(None, [env.get('PYTHONPATH')])])
        env.setdefault('PYTHONUNBUFFERED', '1')
        env['SU2FLOW_REF_START'] = str((self._generation + 1) * REFS)
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
        proc = subprocess.Popen([self.python, '-m', 'su2flow.data_service_server'],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=str(root), env=env, creationflags=no_window_flags(flags), bufsize=0)
        self._generation += 1
        self._proc = proc
        self._writeQueue = queue.Queue()
        for target, args, name in ((self._readLoop, (proc, self._generation), 'read'),
                                   (self._writeLoop, (proc, self._writeQueue), 'write'),
                                   (self._stderrLoop, (proc,), 'log')):
            threading.Thread(target=target, args=args, daemon=True, name='su2flow-data-server-' + name).start()
        self.lastStartSeconds = time.perf_counter() - started
        # A new process knows no case. Frames keep their order, so requests come after.
        for descriptor, blobs in self._su2.values():
            self._send_case(descriptor, blobs)

    def _send_case(self, descriptor, blobs):
        for digest, data in blobs.items():
            self._send({'kind': 'su2_data', 'sha256': digest, 'data': data})
        self._send({'kind': 'su2_register', 'descriptor': descriptor})

    # in-process reading instead
    def fall_back(self, reason, final=False):
        """Stop the process and read in the window from now on.

        ``final``: the process failed, so it stays off until the program starts again.
        Otherwise the next loaded case tries again."""
        from su2flow_ui.base.render.time_cache import GLOBAL_TIME_CACHE
        from su2flow_ui.volume_ops import client as volumes
        if self.off is None:
            self.told(f'SU2 data process · {reason} SU2 results are read in the main process now.\n')
        self.off = 'failed' if final or self.off == 'failed' else 'memory'
        with volumes._lock:
            self._lost.update(volumes._rehold)
        volumes.serverStopped()
        with volumes._lock:         # a graphic made earlier asks with its old ref
            volumes._rehold.update(self._lost)
        self._su2.clear()
        self._refused.clear()
        if self._proc is not None:
            self.enabled = False
            self.cancel()           # kills only this client's own process
        self.enabled = False
        self.generations.clear()
        GLOBAL_TIME_CACHE.clear()   # its blocks hold only the boundary

    def serve(self, loop=None):
        """Start the process and hold volumes there. False when it is off for this case or for good."""
        from su2flow_ui.volume_ops import client as volumes
        if self.off is not None:
            return False
        if not self.enabled:
            from su2flow_ui.base.render.time_cache import GLOBAL_TIME_CACHE
            loop = loop or asyncio.get_running_loop()
            try:
                self.start(loop)
            except OSError as exc:
                self.fall_back(f'It did not start: {exc}.', final=True)
                return False
            with volumes._lock:
                volumes._rehold.clear()
            self._lost.clear()
            volumes.serverStarted(loop)
            GLOBAL_TIME_CACHE.clear()
        return True

    # cases
    def offer(self, descriptor, blobs=None):
        """Serve the case when the process works and the memory suffices, else read in the window."""
        from .data_service_dataset import Dataset
        if self.off == 'failed':
            return False
        known = self._su2.get(case_key(descriptor['case']))
        if self.enabled and known is not None and known[0]['revision'] == descriptor['revision']:
            return True
        need = Dataset(descriptor, dict(blobs or {})).total_need() + reserve()
        free = free_memory()
        if need > free:
            self.fall_back(f'It needs about {need / 2**30:.1f} GB with its reserve and {free / 2**30:.1f} GB is free.')
            return False
        self.off = None
        try:
            self.register(descriptor, blobs)
        except MemoryError as exc:
            self.fall_back(str(exc))
            return False
        return self.serve()

    def register(self, descriptor, blobs=None):
        """Serve ``descriptor``'s case as SU2. The same revision again changes nothing."""
        key = case_key(descriptor['case'])
        blobs = dict(blobs or {})
        known = self._su2.get(key)
        if known is not None and known[0]['revision'] == descriptor['revision']:
            return False
        self._retire(key)
        self._refused.pop(key, None)
        self._su2.pop(key, None)
        total = sum(map(len, blobs.values()))
        if any(len(data) > MAX_SOURCE for data in blobs.values()) or 2 * total > free_memory():
            self.refuse(descriptor['case'], 'The SU2 sources are too large to copy to the data server.')
            raise MemoryError(self._refused[key])
        self._su2[key] = descriptor, blobs
        if self._proc is not None and self._proc.poll() is None:
            self._send_case(descriptor, blobs)
        return True

    def unregister(self, case):
        key = case_key(case)
        self._refused.pop(key, None)
        if self._su2.pop(key, None) is None:
            return
        self._retire(key)
        if self._proc is not None and self._proc.poll() is None:
            self._send({'kind': 'su2_unregister', 'case': str(case)})

    def refuse(self, case, reason):
        """Answer requests of an SU2 case with ``reason``, never through the OpenFOAM reader."""
        self.unregister(case)
        self._refused[case_key(case)] = str(reason)

    def descriptor(self, case):
        found = self._su2.get(case_key(case))
        return found[0] if found else None

    def describe(self, ref):
        """Zone, time, source checksums and known units behind a VolumeRef, or None."""
        descriptor = self.descriptor(ref.case)
        return payload(descriptor, ref.region, ref.time) if descriptor else None

    def _retire(self, key):
        """End the case's running requests and let go of its volumes in this window."""
        for rid in [r for r, k in self._request_case.items() if k == key]:
            self._request_case.pop(rid)
            request = self._requests.get(rid)
            if request is None or request.future.done():
                continue
            request.dropped = True      # a late answer is acknowledged and dropped
            request.future.set_exception(StaleReply())
            request.future.exception()
            try:
                self._send({'kind': protocol.SOFT_CANCEL, 'target': rid})
            except DataServerError:
                pass
        # A released ref must not be read again from the new data under its old identity.
        from su2flow_ui.volume_ops import client as volumes
        with volumes._lock:
            refs = [ref for ref in volumes._remote.values() if case_key(ref.case) == key]
        for ref in refs:
            with volumes._lock:
                volumes._holders.pop(ref.key, None)
            volumes.release(ref)
        self.generations = {case: g for case, g in self.generations.items() if case_key(case) != key}

    # requests
    def submit(self, kind, onProgress=None, **fields):
        case = fields.get('case') or (fields.get('ref') or {}).get('case')
        key = case_key(case) if case and (self._su2 or self._refused) else None
        if key in self._refused:
            raise DataServerError(protocol.UNSUPPORTED, self._refused[key])
        rid, future = super().submit(kind, onProgress=onProgress, **fields)
        if key in self._su2:
            self._request_case[rid] = key
            future.add_done_callback(lambda _: self._request_case.pop(rid, None))
        return rid, future


def install_fallback():
    """Answer a request in the window process when the data process failed or lacks memory."""
    from su2flow_ui.base.render import time_cache
    from su2flow_ui.volume_ops import client as volumes
    if getattr(volumes.holdTime, '_su2_fallback', False):
        return

    def ours():
        client = DataServerClient._instance
        return client if isinstance(client, Su2DataServerClient) else None

    def failed(error):
        """Switch to in-process reading for this error. False: the error stands."""
        client = ours()
        if client is None:
            return False
        if client.off is not None and error.kind == 'Killed':   # it waited while the process was stopped
            return True
        if not goes_local(error):
            return False
        if client.off is None:
            client.fall_back(f'{str(error).rstrip(".")}.', final=error.kind != protocol.MEMORY_REFUSED)
        return True

    from su2flow_ui.volume_ops import ref as refs
    with refs._counterLock:
        refs._counter = itertools.count(REFS ** 2 + next(refs._counter))
    hold, ask = volumes.holdTime, volumes._requestServer
    read, update = time_cache.readResolvedInServer, time_cache._ServerReaderContext.update

    @wraps(hold)
    async def hold_time(*args, **kwargs):
        try:
            return await hold(*args, **kwargs)
        except DataServerError as error:
            # _skipCache: the server path holds an old ref again. Its caller below handles that.
            if kwargs.get('_skipCache') or not failed(error):
                raise
        return await hold(*args, **kwargs)

    @wraps(ask)
    async def request_server(kind, params, ref, progress=None, latest=None, retried=False):
        client = ours()
        if client is None:
            return await ask(kind, params, ref, progress, latest, retried)
        if client.off is None:
            try:
                return await ask(kind, params, ref, progress, latest, retried)
            except (DataServerError, volumes.ServerModeUnavailable) as error:
                if client.off is None and not failed(error):
                    raise
        if kind == 'volume.release':
            with volumes._lock:
                volumes._forget(ref.key)
            client._lost.pop(ref.key, None)
            return volumes.Result('numbers', {'released': 0})
        with volumes._lock:
            known = client._lost.get(ref.key) or volumes._rehold.get(ref.key)
        if known is None:
            raise volumes.VolumeReleased('The data process that held this volume has stopped. Load the result again.')
        local = await hold(known['case'], known['value'], region=known['region'], source=known['source'],
                           generation=known['generation'], timeName=known.get('timeName'))
        try:
            return await volumes.request(kind, params, local, progress, latest)
        finally:
            volumes.release(local)

    @wraps(read)
    async def read_resolved(client, caseRoot, resolution, refresh=False, generation=None, keep=False):
        try:
            return await read(client, caseRoot, resolution, refresh, generation, keep)
        except DataServerError as error:
            if not failed(error):
                raise
        from su2flow_ui.case_io.case_reader import CaseReader
        async with CaseReader() as reader:
            return await reader.readResolved(resolution, refreshInfo=refresh)

    @wraps(update)
    async def update_reader(self):
        try:
            return await update(self)
        except DataServerError as error:
            if not failed(error):
                raise
        from su2flow_ui.case_io.case_reader import CaseReader
        async with CaseReader() as reader:
            await reader.update()
            self._output = reader.getOutput()

    hold_time._su2_fallback = True
    volumes.holdTime, volumes._requestServer = hold_time, request_server
    import su2flow_ui.volume_ops as package
    package.holdTime = hold_time
    time_cache.readResolvedInServer = read_resolved
    time_cache._ServerReaderContext.update = update_reader


def describe_case(case, mesh, solution, solver=None, units=None, coordinate_unit=None, rules=None, q=False,
                  view=None, counts=None, cells=(), vortex=False,
                  surface=None, feet=()):
    """``(descriptor, blobs)`` of the bytes the window holds.

    ``solution`` is None, (suffix, bytes), a Series or a ZoneSnapshot, as in
    window.su2_solution. A single snapshot sits at reader time 0, which is not a
    physical time. ``rules`` are the frame checks of the window's FrameStore, so
    the server refuses the same late frames.
    """
    from core.source_store import StoredBytes, digest_of
    from .project_store import ZoneSnapshot
    from .series import Series
    blobs = {}

    def source(data, suffix):
        if suffix not in SUFFIXES and suffix != '.su2':
            raise ValueError(f'Unsupported SU2 source {suffix}.')
        stored = data if isinstance(data, StoredBytes) else getattr(data, 'stored', None)
        if stored is not None:
            # Already a private checked file. The server reads it and checks the digest again.
            return dict(path=str(stored.path), sha256=stored.digest, suffix=suffix)
        digest = digest_of(data)
        blobs[digest] = data
        return dict(blob=digest, sha256=digest, suffix=suffix)

    def zones(entries):
        return {name: source(data, suffix) for name, suffix, data in entries}

    single, = region_names([0])
    moving = physical = False
    if solution is None:
        frames = []
    elif isinstance(solution, ZoneSnapshot):
        moving, physical = solution.moving, bool(solution.frames)
        frames = [dict(time=t, zones=zones(rows)) for t, rows in solution.frames or (('0', solution.sources),)]
    elif isinstance(solution, Series):
        moving, physical = solution.moving, True
        frames = [dict(time=t, zones={single: source(data, suffix)}) for t, suffix, data in solution.frames]
        # The window calls its only zone region0. The server leaves the name empty.
        if rules and rules.get('schema') is not None:
            rules = dict(rules, schema=[(single, *row[1:]) for row in rules['schema']])
    else:
        suffix, data = solution
        frames = [dict(time='0', zones={single: source(data, suffix)})]
    out = dict(case=str(case), mesh=source(mesh, '.su2'), frames=frames, solver=solver, moving=moving,
               physical_time=physical, units=dict(units or {}), coordinate_unit=coordinate_unit,
               rules=dict(rules or {}) if physical else {}, q=bool(q))
    if counts:  # (cells, points) the window knows already, for the memory estimate
        out['counts'] = [int(n) for n in counts]
    if surface is not None:     # marker elements, for the same estimate
        out['surface'] = int(surface)
    if feet:    # regions whose files hold the mesh in feet, see mesh_scale
        out['feet'] = list(feet)
    if vortex:  # a graphic or surface uses Lambda2, the swirling strength or helicity
        out['vortex'] = True
    if cells:   # point fields a graphic may show by cell
        out['cells'] = [str(name) for name in cells]
    if view:    # display settings that change the fields or points of every frame
        out['view'] = dict(view)
    out['revision'] = sha256(repr(out).encode()).hexdigest()
    return out, blobs
