#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import platform
from enum import IntEnum
from pathlib import Path



class ParallelType(IntEnum):
    LOCAL_MACHINE = 0
    # Retained only so projects written by older FoamFlow versions can be
    # loaded.  FoamFlow V1 deliberately exposes and executes local MPI only.
    CLUSTER = 1
    SLURM = 2


V1_SUPPORTED_PARALLEL_TYPES = frozenset({ParallelType.LOCAL_MACHINE})


def normalize_parallel_type(value) -> ParallelType:
    """Return the only executable FoamFlow V1 parallel type.

    Older projects may contain CLUSTER/SLURM values.  Loading those projects
    must remain safe, but it must never activate an unfinished remote path.
    """
    try:
        candidate = value if isinstance(value, ParallelType) else ParallelType(value)
    except (TypeError, ValueError):
        try:
            candidate = ParallelType[str(value)]
        except (KeyError, TypeError):
            candidate = ParallelType.LOCAL_MACHINE
    return candidate if candidate in V1_SUPPORTED_PARALLEL_TYPES else ParallelType.LOCAL_MACHINE


HOST_FILE_NAME = 'hostfile'
if platform.system() == 'Windows':
    MPICMD = 'mpiexec'
    HOST_FILE_OPTION = '-machinefile'
    VERSION_CHECK_OPTION = '-help'
    MAJOR_VERSION = 10
    MINOR_VERSION = 1
    MPI_PREFIX = None
else:
    MPICMD = 'mpirun'
    HOST_FILE_OPTION = '-hostfile'
    VERSION_CHECK_OPTION = '--version'
    MAJOR_VERSION = 4
    MINOR_VERSION = 1
    MPI_PREFIX = os.environ.get('SU2FLOW_MPI_PREFIX') or os.environ.get('BARAM_MPI_PREFIX')

    if MPI_PREFIX is not None:
        cmd = Path(MPI_PREFIX, MPICMD)
        if cmd.is_file():
            MPICMD = str(cmd)
        else:
            MPICMD = None


class ParallelEnvironment:
    def __init__(self, np: int, type_: ParallelType, hosts: str):
        self._np: int = max(1, int(np))
        self._type = normalize_parallel_type(type_)
        # Host inventories are a V2 concern.  Discard legacy content so it can
        # never leak into the v13 local launcher as a malformed path.
        self._hosts = ''

    def np(self):
        return self._np

    def type(self):
        return self._type

    def hosts(self):
        return self._hosts

    def isParallelOn(self):
        return self._np > 1

    def setNP(self, np: int):
        self._np = max(1, int(np))

    def setType(self, type_: ParallelType):
        self._type = normalize_parallel_type(type_)

    def setHosts(self, hosts):
        self._hosts = ''
