#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The case whose results the window shows: the live case of the open project, or a batch case.

SU2 runs are started and followed by ``su2flow.desktop_run`` and ``su2flow.desktop_batch``.
"""
from threading import Lock

from PySide6.QtCore import QObject, Signal

from su2flow_ui.case_io.file_system import FileSystem
from su2flow_ui.services.user_parameters import UserParameters
from su2flow_core.case_files import CASE_DIRECTORY_NAME

from .coredb.coredb_reader import CoreDBReader
from .coredb.project import Project
from .solver_status import SolverStatus

_mutex = Lock()


class Case(QObject):
    progress = Signal(str)

    def __init__(self):
        super().__init__()

        self._name = None
        self._path = None
        self._parameters = None

        self._project = Project.instance()
        self._livePath = self._project.path / CASE_DIRECTORY_NAME

        self._status = None

    @property
    def name(self):
        return self._name

    @property
    def path(self):
        return self._path

    def status(self):
        return self._status

    def parameters(self):
        return self._parameters

    def isLive(self):
        return self._name is None

    def load(self):
        CoreDBReader().setParameters(self._parameters)
        UserParameters().setParameters(self._parameters)
        FileSystem.setCaseRoot(self._path)

    def _setStatus(self, status):
        if self._status == status:
            return

        self._status = status
        self._project.updateSolverStatus(self._name, status)


class LiveCase(Case):
    def __init__(self):
        super().__init__()

        self._path = self._livePath

    def clear(self):
        self._status = SolverStatus.NONE
        FileSystem.createCase(self._path)

    def loadStatus(self):
        self._setStatus(SolverStatus.ENDED if FileSystem.hasCalculationResults() else SolverStatus.NONE)


class BatchCase(Case):
    """The name and the values of one row of the batch table."""

    def __init__(self, name, parameters=None):
        super().__init__()

        self._name = name
        self._parameters = parameters


class CaseManager(QObject):
    progress = Signal(str)
    caseLoaded = Signal(str)
    caseCleared = Signal()
    batchCleared = Signal()
    resultCleared = Signal()

    def __new__(cls, *args, **kwargs):
        with _mutex:
            if not hasattr(cls, '_instance'):
                cls._instance = super(CaseManager, cls).__new__(cls, *args, **kwargs)

        return cls._instance

    def __init__(self):
        with _mutex:
            if hasattr(self, '_initialized'):
                return
            else:
                self._initialized = True

        super().__init__()

        self._project = None
        self._liveCase = None
        self._currentCase: Case = None

    def currentCaseName(self):
        return self._currentCase.name if self._currentCase else None

    def liveCase(self):
        return self._liveCase

    def load(self, liveCase: LiveCase):
        self._project = Project.instance()
        self._liveCase = liveCase
        liveCase.load()
        liveCase.loadStatus()
        liveCase.progress.connect(self.progress)
        self._setCurrentCase(liveCase)

    def clear(self):
        self._project = None

    def isRunning(self):
        return self._currentCase.status() == SolverStatus.RUNNING

    def isEnded(self):
        return self._currentCase.status() == SolverStatus.ENDED or self._currentCase.status() == SolverStatus.ERROR

    def isActive(self):
        return self._currentCase.status() == SolverStatus.WAITING or self._currentCase.status() == SolverStatus.RUNNING

    def status(self):
        return self._currentCase.status()

    def clearCases(self):
        self._liveCase.clear()
        self._liveCase.load()

        self.caseCleared.emit()
        self._project.clearBatchStatuses()
        self.batchCleared.emit()

    def _setCurrentCase(self, case):
        self._currentCase = case
        self.caseLoaded.emit(case.name)
