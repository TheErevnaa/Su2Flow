# -*- coding: utf-8 -*-
"""Memory check before a read. The SU2 dataset gives the estimate (``su2flow.data_service_dataset``)."""
from __future__ import annotations

GB = 1024 ** 3


def available(limits=None) -> dict:
    """Free RAM and free commit (RAM + page file) now, in bytes; ``limits`` overrides (tests)."""
    if limits:
        return {'freeRam': int(limits['freeRam']), 'freeCommit': int(limits.get('freeCommit', limits['freeRam']))}
    windows = _windowsMemory()
    if windows is not None:
        return windows
    import psutil
    vm = psutil.virtual_memory()
    try:
        swap = psutil.swap_memory()
        freeCommit = vm.available + swap.free
    except Exception:  # noqa: BLE001
        freeCommit = vm.available
    return {'freeRam': int(vm.available), 'freeCommit': int(freeCommit)}


def _windowsMemory():
    """``GlobalMemoryStatusEx``: free RAM and free commit in one call (psutil's swap_memory takes 0.3 s on
    Windows, longer than a small case's whole read)."""
    import os
    if os.name != 'nt':
        return None
    import ctypes
    from ctypes import wintypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [('dwLength', wintypes.DWORD), ('dwMemoryLoad', wintypes.DWORD),
                    ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                    ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                    ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                    ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]

    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    # ullTotalPageFile / ullAvailPageFile are the commit limit and the commit still free (RAM + page file)
    return {'freeRam': int(status.ullAvailPhys), 'freeCommit': int(status.ullAvailPageFile)}


def verdict(est: dict, limits=None):
    """None when the read fits, else ``(message, details)``."""
    free = available(limits)
    if est['peakBytes'] <= free['freeRam'] and est['commitBytes'] <= free['freeCommit']:
        return None
    details = {
        'cells': est['cells'],
        'polyhedra': est['polyhedra'],
        'needGB': round(est['peakBytes'] / GB, 2),
        'freeGB': round(free['freeRam'] / GB, 2),
        'commitGB': round(est['commitBytes'] / GB, 2),
        'freeCommitGB': round(free['freeCommit'] / GB, 2),
        'offers': ['boundary only', 'fewer fields'],
    }
    message = (f'This read does not fit in memory: {est["cells"] / 1e6:.2f} M cells need about '
               f'{details["needGB"]} GB of RAM ({details["freeGB"]} GB free) and {details["commitGB"]} GB of '
               f'commit ({details["freeCommitGB"]} GB free in RAM and page file). The boundary alone can be shown, '
               f'or fewer fields read.')
    return message, details
