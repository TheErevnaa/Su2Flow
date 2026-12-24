"""Untracked shared memory on Python before 3.13.

The 1.1.7 data server passes track=False, which Python 3.13 added. SU2Flow also
runs on earlier versions. The replacement gives the same behaviour: the server
and the window free the blocks themselves, not the multiprocessing tracker.
"""
from multiprocessing import shared_memory
import os
import sys
from types import SimpleNamespace


class Untracked(shared_memory.SharedMemory):
    def __init__(self, name=None, create=False, size=0, *, track=False):
        super().__init__(name=name, create=create, size=size)
        if os.name == 'posix':
            from multiprocessing import resource_tracker
            resource_tracker.unregister(self._name, 'shared_memory')

    def unlink(self):
        # The base method would tell the tracker about a block it no longer knows.
        if os.name == 'posix' and self._name:
            import _posixshmem
            _posixshmem.shm_unlink(self._name)


def install():
    from su2flow_ui.services.data_server import shm_codec
    if sys.version_info < (3, 13) and shm_codec.shared_memory is shared_memory:
        shm_codec.shared_memory = SimpleNamespace(SharedMemory=Untracked)
