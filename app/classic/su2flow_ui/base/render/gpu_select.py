# -*- coding: utf-8 -*-
"""Dedicated or integrated graphics processor for the 3D view. No Qt.

* :func:`enumerateAdapters` lists the display adapters through DXGI. Never raises.
* :func:`classifyAdapter` sorts an adapter name or OpenGL renderer string into
  dedicated / integrated / software.
* :class:`WindowsChoices` reads and writes the graphics choices of the user in Windows:

      HKCU\\Software\\Microsoft\\DirectX\\UserGpuPreferences
          "<full path of the program file>" = "GpuPreference=2;"   (2 high performance, 1 power saving)

  Windows applies them when the program next starts. Only ``su2flow_ui.tools.gpu_preference``
  writes there, and only after the user's OK in Settings > 3D view quality.
"""
from __future__ import annotations

import logging
import os
import re
import sys
import threading
from dataclasses import dataclass
from typing import List, Optional

logger = logging.getLogger(__name__)

PREF_AUTO = 'auto'              # prefer the dedicated processor
PREF_INTEGRATED = 'integrated'
PREF_SYSTEM = 'system'          # leave it to Windows; undo what SU2Flow wrote
PREFERENCES = (PREF_AUTO, PREF_INTEGRATED, PREF_SYSTEM)
PREF_LABELS = {PREF_AUTO: 'Automatic (prefer dedicated)', PREF_INTEGRATED: 'Integrated',
               PREF_SYSTEM: 'System default'}

KIND_DEDICATED = 'dedicated'
KIND_INTEGRATED = 'integrated'
KIND_SOFTWARE = 'software'
KIND_UNKNOWN = 'unknown'

REG_PATH = r'Software\Microsoft\DirectX\UserGpuPreferences'
_VENDOR_NVIDIA, _VENDOR_AMD, _VENDOR_INTEL, _VENDOR_MICROSOFT = 0x10DE, 0x1002, 0x8086, 0x1414
_DEDICATED_MEMORY = 512 * 1024 * 1024


@dataclass(frozen=True)
class Adapter:
    name: str
    vendorId: int = 0
    dedicatedMemory: int = 0
    software: bool = False

    @property
    def kind(self) -> str:
        return classifyAdapter(self.name, self.vendorId, self.dedicatedMemory, self.software)


# ---------------------------------------------------------------------- #
# classification (pure)
# ---------------------------------------------------------------------- #
_SOFTWARE = re.compile(r'basic render|gdi generic|llvmpipe|softpipe|swrast|swiftshader|'
                       r'basic display', re.I)
_DEDICATED = re.compile(r'geforce|quadro|tesla|nvidia|\brtx\b|\bgtx\b|radeon\s*(rx|pro|r9|r7|vii|hd)|'
                        r'firepro|instinct|\barc\s*(\(tm\)\s*)?a\d{3}|\barc\s*(\(tm\)\s*)?b\d{3}', re.I)
_INTEGRATED = re.compile(r'intel.*(hd|uhd|iris|xe|arc)\b.*graphics|intel\(r\) graphics|'
                         r'radeon(\(tm\))?\s*(\d{3,4}m\s*)?graphics|radeon\(tm\) vega|vega \d+ graphics|'
                         r'adreno|mali|apple m\d', re.I)


def classifyAdapter(name: str, vendorId: int = 0, dedicatedMemory: int = 0,
                    software: bool = False) -> str:
    """dedicated / integrated / software / unknown for an adapter name or GL_RENDERER."""
    text = (name or '').strip()
    if software or vendorId == _VENDOR_MICROSOFT or _SOFTWARE.search(text):
        return KIND_SOFTWARE
    if _DEDICATED.search(text):
        return KIND_DEDICATED
    if _INTEGRATED.search(text):
        return KIND_INTEGRATED
    if vendorId == _VENDOR_NVIDIA:
        return KIND_DEDICATED
    if vendorId in (_VENDOR_AMD, _VENDOR_INTEL) and dedicatedMemory:
        return KIND_DEDICATED if dedicatedMemory >= _DEDICATED_MEMORY else KIND_INTEGRATED
    return KIND_UNKNOWN


# ---------------------------------------------------------------------- #
# the running program file
# ---------------------------------------------------------------------- #
def runningExecutable() -> str:
    """The program file of this process, which Windows looks up. ``sys.executable`` can name
    another file: SU2Flow.exe sets it to its pythonw.exe, a virtual environment to its launcher."""
    if sys.platform != 'win32':
        return os.path.abspath(sys.executable or '')
    import ctypes
    from ctypes import wintypes
    name = ctypes.WinDLL('kernel32', use_last_error=True).GetModuleFileNameW
    name.argtypes, name.restype = (wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD), wintypes.DWORD
    text = ctypes.create_unicode_buffer(32768)
    if not name(None, text, len(text)):
        raise ctypes.WinError(ctypes.get_last_error())
    return text.value


# ---------------------------------------------------------------------- #
# the graphics choices in Windows (HKCU only)
# ---------------------------------------------------------------------- #
class WindowsChoices:
    """Read and write one program's value. OSError when Windows refuses."""

    def read(self, exe: str) -> Optional[str]:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
                value, kind = winreg.QueryValueEx(key, exe)
        except FileNotFoundError:
            return None
        if kind != winreg.REG_SZ:
            raise OSError('The graphics choice of this program in Windows is not text.')
        return value

    def write(self, exe: str, value: Optional[str]) -> None:
        """Store ``value``; None deletes it."""
        if 'pytest' in sys.modules or os.environ.get('QT_QPA_PLATFORM', '').lower() in ('offscreen', 'minimal'):
            raise OSError('A test run does not change the graphics choices in Windows.')
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if value is not None:
                winreg.SetValueEx(key, exe, 0, winreg.REG_SZ, value)
                return
            try:
                winreg.DeleteValue(key, exe)
            except FileNotFoundError:
                pass


# ---------------------------------------------------------------------- #
# adapter enumeration (DXGI)
# ---------------------------------------------------------------------- #
def enumerateAdapters() -> List[Adapter]:
    """Display adapters from DXGI; [] off Windows or on any failure."""
    if sys.platform != 'win32':
        return []
    try:
        return _dxgiAdapters()
    except Exception:
        logger.warning('Graphics adapter list could not be read', exc_info=True)
        return []


def enumerateAdaptersBounded(timeout: float = 3.0) -> Optional[List[Adapter]]:
    """enumerateAdapters() in a daemon thread; None when it did not finish in time."""
    result = {}

    def run():
        result['adapters'] = enumerateAdapters()
    worker = threading.Thread(target=run, name='gpu-adapters', daemon=True)
    worker.start()
    worker.join(timeout)
    return result.get('adapters')


def _dxgiAdapters() -> List[Adapter]:
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [('d1', ctypes.c_uint32), ('d2', ctypes.c_uint16), ('d3', ctypes.c_uint16),
                    ('d4', ctypes.c_ubyte * 8)]

    class LUID(ctypes.Structure):
        _fields_ = [('low', wintypes.DWORD), ('high', wintypes.LONG)]

    class DESC1(ctypes.Structure):
        _fields_ = [('Description', ctypes.c_wchar * 128), ('VendorId', wintypes.UINT),
                    ('DeviceId', wintypes.UINT), ('SubSysId', wintypes.UINT),
                    ('Revision', wintypes.UINT), ('DedicatedVideoMemory', ctypes.c_size_t),
                    ('DedicatedSystemMemory', ctypes.c_size_t), ('SharedSystemMemory', ctypes.c_size_t),
                    ('AdapterLuid', LUID), ('Flags', wintypes.UINT)]

    # IID_IDXGIFactory1 {770aae78-f26f-4dba-a829-253c83d1b387}
    iid = GUID(0x770aae78, 0xf26f, 0x4dba, (ctypes.c_ubyte * 8)(0xa8, 0x29, 0x25, 0x3c, 0x83, 0xd1, 0xb3, 0x87))
    dxgi = ctypes.WinDLL('dxgi')
    factory = ctypes.c_void_p()
    hr = dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(factory))
    if hr != 0 or not factory:
        raise OSError(f'CreateDXGIFactory1 failed: 0x{hr & 0xffffffff:08x}')

    def method(obj, index, *argtypes):
        vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtable[index])

    release = lambda obj: method(obj, 2)(obj)  # noqa: E731  IUnknown::Release
    adapters = []
    try:
        enum1 = method(factory, 12, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))  # EnumAdapters1
        index = 0
        while index < 16:
            adapter = ctypes.c_void_p()
            if enum1(factory, index, ctypes.byref(adapter)) != 0:
                break                                  # DXGI_ERROR_NOT_FOUND
            try:
                desc = DESC1()
                if method(adapter, 10, ctypes.POINTER(DESC1))(adapter, ctypes.byref(desc)) == 0:
                    adapters.append(Adapter(desc.Description, desc.VendorId,
                                            int(desc.DedicatedVideoMemory), bool(desc.Flags & 2)))
            finally:
                release(adapter)
            index += 1
    finally:
        release(factory)
    return adapters
