# -*- coding: utf-8 -*-
"""The data server process (README).  Entry: ``python -m su2flow_ui.services.data_server``.

Light: standard library, numpy, psutil, VTK data/IO modules and the Qt-free FoamFlow helpers (field macro
expansion, symmTensor components, the boundary reader).  Never PySide6 or ``su2flow_ui.main``.

One request at a time, on the main thread.  While a VTK ``Update()`` runs the server cannot answer (its
Python is stopped); the window takes liveness and progress from the OS, not from messages.
"""
from __future__ import annotations

import logging
import os
import queue
import sys
import threading
import time
import traceback
from pathlib import Path

from su2flow_ui.services.data_server import protocol

logger = logging.getLogger('su2flow_ui.data_server')

SERIAL = 'SERIAL'
DECOMPOSED = 'DECOMPOSED'


class RequestError(Exception):
    def __init__(self, kind: str, message: str, details=None):
        super().__init__(message)
        self.kind = kind
        self.details = details or {}


# --------------------------------------------------------------------------------------- disk helpers


# --------------------------------------------------------------------------------------- VTK set-up
def _setUpVtk():
    from vtkmodules.vtkCommonCore import vtkSMPTools, vtkOutputWindow, vtkStringOutputWindow
    smp = vtkSMPTools()
    try:
        import psutil
        cores = max(1, (psutil.cpu_count(logical=False) or 2) - 1)     # as main.py: one core left for the user
    except Exception:  # noqa: BLE001
        cores = 0
    if cores:
        smp.Initialize(cores)
    smp.SetBackend('STDThread')         # as main.py: processor folders are read in parallel (FF-1114a)
    window = vtkStringOutputWindow()    # C++ sink: no Python on a VTK pool thread (FF-1114a)
    vtkOutputWindow.SetInstance(window)
    return window


def unknownCase() -> RequestError:
    return RequestError(protocol.UNSUPPORTED, 'The data process has no data of this case.')


class Server:
    def __init__(self, inStream, outStream):
        self.inStream = inStream
        self.outStream = outStream
        self.readers = {}
        self.pending = {}           # block name -> SharedMemory
        self.window = _setUpVtk()
        self.serial = 0
        self.lastWarnings = []
        self.pendingLock = threading.Lock()
        #: request ids the window soft-cancelled (set by the pipe thread, read by ops at checkpoints)
        self.cancelled = set()
        self.queue = None
        try:
            from su2flow_ui.volume_ops import serving
            serving.attach(self)
        except Exception:  # noqa: BLE001 - volume_ops missing: reads still work
            traceback.print_exc(file=sys.stderr)

    # ------------------------------------------------------------------ messaging
    def send(self, message: dict):
        protocol.write(self.outStream, message)

    def run(self):
        """The pipe is read on its own thread: ``ack`` and ``soft_cancel`` are taken at once (also
        while an op runs Python between its steps); every other frame queues for this thread."""
        self.queue = queue.Queue()
        threading.Thread(target=self._pipeLoop, daemon=True, name='data-server-pipe').start()
        while True:
            message = self.queue.get()
            if message is None:
                break
            kind = message.get('kind')
            if kind == protocol.SHUTDOWN:
                break
            rid = message.get('id')
            if rid in self.cancelled:
                self.cancelled.discard(rid)
                self.send({'id': rid, 'kind': protocol.ERROR, 'type': protocol.CANCELLED,
                           'message': 'soft-cancelled before it started', 'details': {}})
                continue
            if message.get('latest') and self._newerQueued(message):
                self.send({'id': rid, 'kind': protocol.ERROR, 'type': protocol.SUPERSEDED,
                           'message': f'a newer request of {message["latest"]!r} replaced it', 'details': {}})
                continue
            self.handle(message)
        self.releaseAll()

    def _pipeLoop(self):
        while True:
            try:
                message = protocol.read(self.inStream)
            except Exception:  # noqa: BLE001 - a torn frame: the window is gone
                message = None
            if message is None:
                self.queue.put(None)
                return
            kind = message.get('kind')
            if kind == protocol.ACK:
                self.ack(message.get('blocks', ()))
                continue
            if kind == protocol.SOFT_CANCEL:
                self.cancelled.add(message.get('target'))
                continue
            self.queue.put(message)
            if kind == protocol.SHUTDOWN:
                return

    def _newerQueued(self, message) -> bool:
        group = message.get('latest')
        with self.queue.mutex:
            return any(isinstance(m, dict) and m.get('latest') == group for m in self.queue.queue)

    def handle(self, message: dict):
        rid = message.get('id')
        kind = message.get('kind')
        handler = getattr(self, 'do_' + str(kind), None)
        try:
            if handler is None:
                raise RequestError(protocol.READ_ERROR, f'unknown request kind {kind!r}')
            handler(rid, message)
        except RequestError as error:
            self.send({'id': rid, 'kind': protocol.ERROR, 'type': error.kind, 'message': str(error),
                       'details': error.details})
        except Exception as error:  # noqa: BLE001 - every failure is an answer, never a dead server
            traceback.print_exc(file=sys.stderr)
            self.send({'id': rid, 'kind': protocol.ERROR, 'type': protocol.READ_ERROR,
                       'message': f'{type(error).__name__}: {error}', 'details': {}})

    def result(self, rid, value):
        self.send({'id': rid, 'kind': protocol.RESULT, 'value': value})

    # ------------------------------------------------------------------ shared memory
    def sendDataset(self, rid, obj, started, warnings=()):
        from su2flow_ui.services.data_server import shm_codec
        self.serial += 1
        tree, arrays, blocks = shm_codec.pack(obj, prefix=f'{os.getpid()}_{self.serial}')
        with self.pendingLock:
            for shm in blocks:
                self.pending[shm.name] = shm
        self.send({'id': rid, 'kind': protocol.DATASET, 'tree': tree, 'arrays': arrays,
                   'blocks': [shm.name for shm in blocks], 'warnings': list(warnings),
                   'seconds': time.perf_counter() - started})

    def ack(self, names):
        from su2flow_ui.services.data_server import shm_codec
        with self.pendingLock:
            gone = [self.pending.pop(name) for name in names if name in self.pending]
        shm_codec.releaseBlocks(gone)

    def releaseAll(self):
        from su2flow_ui.services.data_server import shm_codec
        with self.pendingLock:
            gone = list(self.pending.values())
            self.pending.clear()
        shm_codec.releaseBlocks(gone)

    # ------------------------------------------------------------------ readers
    def reader(self, message, refresh=False):
        """The warm reader of the case of ``message``. A server class with data overrides it."""
        raise unknownCase()

    def warnings(self) -> list:
        """Moves VTK's messages to the log and starts a new record. A reader reports its own warnings."""
        text = self.window.GetOutput() or ''
        from vtkmodules.vtkCommonCore import vtkOutputWindow, vtkStringOutputWindow
        self.window = vtkStringOutputWindow()
        vtkOutputWindow.SetInstance(self.window)
        if text:
            sys.stderr.write(text)
        return []

    # ------------------------------------------------------------------ request kinds
    def do_hello(self, rid, message):
        from vtkmodules.vtkCommonCore import vtkVersion
        self.result(rid, {'pid': os.getpid(), 'vtk': vtkVersion.GetVTKVersion(), 'python': sys.version})

    def do_status(self, rid, message):
        import psutil
        info = psutil.Process().memory_info()
        self.result(rid, {'forbidden': protocol.forbiddenModules(sys.modules),
                          'pending': sorted(self.pending), 'readers': len(self.readers),
                          'workingSet': int(info.rss),
                          'modules': sorted(m for m in sys.modules if m.startswith('su2flow_ui'))})

    def do_open(self, rid, message):
        reader = self.reader(message, refresh=bool(message.get('refresh')))
        self.result(rid, reader.info())

    def do_estimate(self, rid, message):
        raise unknownCase()

    def do_release(self, rid, message):
        if message.get('case') is None:
            self.readers.clear()
        else:
            case = str(Path(message['case']))
            for key in [k for k in self.readers if k[0] == case]:
                del self.readers[key]
        self.result(rid, True)

    def do_read_time(self, rid, message):
        """``CaseReader.readResolved`` in the server: the whole output of one time.

        Every read is held (``serving.readTimeAnswer``: at most ``MAX_READS`` times, a leaf-level
        copy): a time held already is answered without a second ``Update()`` unless ``refresh``.
        ``keep`` (volume_ops server mode) adds the ref state to the answer, or answers boundary
        only, or (``noBlock``) only the ref state."""
        value = float(message['time'])
        from su2flow_ui.volume_ops import serving

        def readNow():
            output = self.readNow(message, value, rid)
            return output, self.lastWarnings
        if message.get('keep'):
            serving.readTimeAnswer(self, rid, message, value, readNow)
            return
        started = time.perf_counter()
        source = message.get('source') or SERIAL
        held = None
        if not message.get('refresh'):
            held = serving.heldRead(serving.readKey(message['case'], value, source,
                                                    int(message.get('generation') or 0)))
        if held is not None:
            from su2flow_ui.volume_ops import client as vclient
            self.sendDataset(rid, vclient.viewOf(held).block, started, [])
            return
        output = self.readNow(message, value, rid)
        warnings = self.lastWarnings
        try:
            serving.keepRead(message['case'], value, output, timeName=message.get('timeName'), source=source,
                             generation=int(message.get('generation') or 0))
        except Exception:  # noqa: BLE001 - the answer does not depend on the hold
            traceback.print_exc(file=sys.stderr)
        self.sendDataset(rid, output, started, warnings)

    def readNow(self, message, value: float, rid=None):
        """The whole output of the time ``value``. ``rid`` None: no plan frame (a read inside an op)."""
        raise unknownCase()

    def do_volume(self, rid, message):
        """A volume_ops request on a held volume (su2flow_ui/volume_ops/README.md, "Modes")."""
        from su2flow_ui.volume_ops import serving
        serving.handle(self, rid, message)

    def do_mesh(self, rid, message):
        raise unknownCase()

    def do_boundary(self, rid, message):
        raise unknownCase()

    def do_sleep(self, rid, message):
        """Test stand-in for a long read: the server cannot answer meanwhile."""
        self.send({'id': rid, 'kind': protocol.PLAN, 'phase': 'read', 'files': 0, 'bytes': 0})
        time.sleep(float(message.get('seconds', 1.0)))
        self.result(rid, 'slept')

    def do_crash(self, rid, message):
        os._exit(3)


def main():
    # The protocol owns the real stdout; anything printed (or written by VTK) goes to stderr.
    out = os.fdopen(os.dup(sys.stdout.fileno()), 'wb')
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr,
                        format='data server %(levelname)s %(name)s: %(message)s')
    warmUp()
    server = Server(sys.stdin.buffer, out)
    server.run()


def warmUp():
    """Import what a read needs before the first request (the window starts the server early, so this
    overlaps the window's own start; a small case then reads as fast as in the window)."""
    import numpy  # noqa: F401
    import psutil  # noqa: F401
    from vtkmodules import vtkIOLegacy  # noqa: F401
    from su2flow_ui.services.data_server import memory_check, shm_codec  # noqa: F401
