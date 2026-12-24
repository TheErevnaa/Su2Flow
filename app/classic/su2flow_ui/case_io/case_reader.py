#!/usr/bin/env python
# -*- coding: utf-8 -*-

import asyncio
import logging
import math
import threading
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal
from vtkmodules.vtkCommonDataModel import vtkMultiBlockDataSet

from su2flow_ui.case_io.file_system import FileSystem

from su2flow_core import vtk_threads

logger = logging.getLogger(__name__)


# Singleton construction only (GFX-003): a short threading.Lock that is never
# held across an await.  Reader OWNERSHIP is the asyncio lock below.
_constructionLock = threading.Lock()

# Reader ownership: an asyncio.Lock created lazily for the running loop.  The
# module attribute always names the current lock so callers can ask
# ``case_reader._mutex.locked()``.
_mutex: Optional[asyncio.Lock] = None
_mutexLoop = None


def _ownershipLock() -> asyncio.Lock:
    global _mutex, _mutexLoop
    loop = asyncio.get_running_loop()
    if _mutex is None or _mutexLoop is not loop:
        _mutex = asyncio.Lock()
        _mutexLoop = loop
    return _mutex


class TimeMismatch(RuntimeError):
    """The reader loaded a different time than the one requested."""


SERIAL = 'SERIAL'
DECOMPOSED = 'DECOMPOSED'


class NoResults:
    """The reader of a project without result data: no times and an empty output."""

    def __init__(self):
        self._output = vtkMultiBlockDataSet()

    def GetOutput(self):
        return self._output

    def GetTimeValues(self):
        return None

    def GetTimeValue(self):
        return 0.0

    def SetTimeValue(self, value):
        pass

    def Modified(self):
        self._output.Modified()

    def Update(self):
        pass


class CaseReader(QObject):
    readerProgressEvent = Signal(int)
    readerError = Signal(str)       # FA-A55-7: a file that could not be read

    def __new__(cls, *args, **kwargs):
        with _constructionLock:
            if not hasattr(cls, '_instance'):
                cls._instance = super(CaseReader, cls).__new__(cls, *args, **kwargs)

        return cls._instance

    def __init__(self):
        with _constructionLock:
            if hasattr(self, '_initialized'):
                return
            else:
                self._initialized = True

        super().__init__()

        self._acquired = False
        self._readerSetUpOnEnter = False
        self._lock: Optional[asyncio.Lock] = None

        self._reader: Optional[object] = None
        self._caseRoot: Optional[Path] = None
        self._source: Optional[str] = None
        # Invalidation flags applied on the next __aenter__ (set by
        # ResultsService.invalidate without touching VTK outside the lock).
        self._needsSetup = False
        self._needsRefresh = False
        # Cache generation the reader's time/array information was refreshed at.
        self._infoGeneration = None

    async def __aenter__(self):
        lock = _ownershipLock()
        await lock.acquire()
        self._lock = lock

        self._acquired = True

        try:
            if self._reader is None or self._needsSetup or self._rootChanged():
                await self.setupReader()
                self._readerSetUpOnEnter = True
            elif self._needsRefresh:
                await self._refreshInformation()
        except BaseException:
            # __aexit__ is NOT called when __aenter__ raises; release here.
            self._release()
            raise

        return self

    async def __aexit__(self, eType, eValue, eTraceback):
        self._release()
        logger.debug('exit without error')
        return None

    def _release(self):
        self._acquired = False
        self._readerSetUpOnEnter = False
        lock, self._lock = self._lock, None
        if lock is None:
            return

        def free():
            if lock.locked():
                lock.release()
        # GFX-FU-001: a cancelled read leaves its VTK job running; ownership is
        # released only when that job exits.
        vtk_threads.callWhenIdle(free)

    def _rootChanged(self) -> bool:
        root = FileSystem.caseRoot()
        return root is not None and self._caseRoot is not None and Path(root) != Path(self._caseRoot)

    def getOutput(self):
        if not self._acquired:
            raise AssertionError

        return self._reader.GetOutput()

    def source(self) -> Optional[str]:
        return self._source

    async def setupReader(self, source: Optional[str] = None):
        if not self._acquired:
            raise AssertionError

        caseRoot = FileSystem.caseRoot()
        if caseRoot is None:
            return

        if self._readerSetUpOnEnter and source in (None, self._source):
            return

        if source is None:
            source = await self._defaultSourceOffThread(caseRoot)

        self._caseRoot = caseRoot
        self._source = source
        self._needsSetup = False
        self._needsRefresh = False
        self._reader = NoResults()      # the SU2 snapshot takes its place when a result is loaded
        self._infoGeneration = self._cacheGeneration()

    @staticmethod
    def _defaultSource(caseRoot) -> str:
        try:
            from su2flow_ui.services.results.results_service import ResultsService
            return ResultsService.instance().context(caseRoot).default_source()
        except Exception:
            logger.debug('results context unavailable; probing processor0', exc_info=True)
            return DECOMPOSED if (Path(caseRoot) / 'processor0').is_dir() else SERIAL

    @staticmethod
    def _cacheGeneration():
        try:
            from su2flow_ui.base.render.time_cache import GLOBAL_TIME_CACHE
            return GLOBAL_TIME_CACHE.generation
        except Exception:
            return None

    def setTimeValue(self, value: float):
        if not self._acquired:
            raise AssertionError

        time = self._reader.GetTimeValue()
        logger.debug('read %s set %s', time, value)

        self._reader.SetTimeValue(value)
        if time != value:
            self._reader.Modified()

    def getTimeValue(self):
        if not self._acquired:
            raise AssertionError

        return self._reader.GetTimeValue()

    def timeValues(self) -> list:
        tv = self._reader.GetTimeValues()
        if tv is None:
            return []
        return [tv.GetValue(i) for i in range(tv.GetNumberOfTuples())]

    async def update(self):
        self._reader.Update()

    async def updateMeshOnly(self):
        """The mesh blocks only (the Setup mesh)."""
        if not self._acquired:
            raise AssertionError

        self._reader.Update()

    async def _refreshInformation(self):
        self._needsRefresh = False
        self._infoGeneration = self._cacheGeneration()

    async def refresh(self, reason: str = 'reader refresh'):
        """Re-read the case from disk.

        Besides rescanning the reader information this is a full results
        invalidation (GFX-001 / A-01 / A-03): a refresh means "the disk
        changed", so no cached block may be served for any time afterwards
        and bound graphics rebind (ResultsService.resultsInvalidated)."""
        if not self._acquired:
            raise AssertionError

        from su2flow_ui.services.results.results_service import notify_invalidate
        notify_invalidate(reason)
        if self._needsSetup or self._rootChanged() or self._sourceStale():
            await self.setupReader()
            return
        await self._refreshInformation()

    def _sourceStale(self) -> bool:
        try:
            from su2flow_ui.services.results.results_service import ResultsService
            ctx = ResultsService.instance().context(self._caseRoot)
        except Exception:
            return False
        return ctx.default_source() != self._source and self._source is not None

    async def readResolved(self, resolution, refreshInfo: bool = False):
        """Read exactly ``resolution`` (a ResultsContext.resolve result).

        Rebinds the source when needed, refreshes the reader information when
        the requested time is unknown or the caller saw stale data, and
        verifies the loaded time afterwards.
        """
        if not self._acquired:
            raise AssertionError

        root = FileSystem.caseRoot()
        if self._reader is None or resolution.source != self._source or \
                (root is not None and Path(root) != Path(self._caseRoot or root)):
            self._readerSetUpOnEnter = False
            await self.setupReader(resolution.source)
        requested = float(resolution.value)
        if refreshInfo or self._infoGeneration != self._cacheGeneration() \
                or self._reader.GetTimeValue() == requested:
            await self._refreshInformation()
        if not self._hasTime(requested):
            await self._refreshInformation()
            if not self._hasTime(requested):
                from su2flow_ui.services.results.results_context import TimeUnavailable
                raise TimeUnavailable(
                    f't={resolution.dir_name} is not listed by the reader '
                    f'({resolution.source.lower()} source)')
        self._reader.SetTimeValue(requested)
        self._reader.Modified()
        self._reader.Update()
        loaded = self._reader.GetTimeValue()
        if not math.isclose(loaded, requested, rel_tol=1e-9, abs_tol=1e-12):
            raise TimeMismatch(f'requested t={requested} but the reader loaded t={loaded}')
        return self._reader.GetOutput()

    def _hasTime(self, value: float) -> bool:
        return any(math.isclose(v, value, rel_tol=1e-9, abs_tol=1e-12) for v in self.timeValues())

# R11.14 A2 a23x (FF-1116t): the default source needs the results context, which reads the
# header of every file in every time directory; built on the GUI thread it stalled the
# window (cold files: up to 0.25 s on the 3.8 M cases).  The context is built in a worker
# thread first (ResultsService.refresh_context, paths only, adopted on the loop), then
# _defaultSource answers from it.  Appended so no register-cited line moves.
async def _defaultSourceOffThread(self, caseRoot):
    try:
        from su2flow_ui.services.results.results_service import ResultsService
        await ResultsService.instance().refresh_context(caseRoot)
    except asyncio.CancelledError:
        raise
    except Exception:   # noqa: BLE001 - _defaultSource still answers (or probes processor0)
        logger.debug('results context not built off the GUI thread', exc_info=True)
    return self._defaultSource(caseRoot)


CaseReader._defaultSourceOffThread = _defaultSourceOffThread
