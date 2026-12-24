# -*- coding: utf-8 -*-
"""``--api-trust-pipe NAME``: a per-launch key from the program that launched the window.

The launching program (the parent) makes an Ed25519 key pair in memory,
creates a private pipe, starts the window with ``--api --api-trust-pipe NAME``
and writes one line of JSON to the pipe::

    {"format": 1, "public_key": "<base64 of the 32-byte Ed25519 public key>"}

The window connects to the pipe as soon as it reads its options, takes that
one key, and trusts it alone for this run (key id ``launch``). When its API is
ready it writes one line back and closes the pipe::

    {"format": 1, "api": "v1", "endpoint": "http://127.0.0.1:<port>", "host": "127.0.0.1",
     "port": <int>, "token": "<pairing token>", "pid": <int>, "key_id": "launch",
     "version": "...", "build": <int>, "commit": "..."}

or, when the API cannot start, ``{"format": 1, "error": "<why>"}``. In this mode
NO discovery file is written: the endpoint and the pairing token go only to
the parent.

Where the pipe lives:

* Windows: a named pipe, ``\\\\.\\pipe\\NAME`` (``NAME`` may also be given in
  full). The parent should create it with one instance
  (``FILE_FLAG_FIRST_PIPE_INSTANCE``), refuse remote clients, give it a random
  name and an access list for the current user only; ``PipeParent`` below
  does all four.
* elsewhere: ``NAME`` is the path of a Unix-domain socket the parent listens on.

The window opens a pipe of this computer only, and only one that this user (or
the system or an administrator) serves: a program of another account that took
the name first gets no answer and cannot act as this user.

The window waits up to ``KEY_TIMEOUT_S`` for the key; without one the API stays
off for the launch (the window itself starts normally).

``PipeParent`` is the parent side, for the packaged self-test, the tests and
anyone writing a launcher. Imports no web library and no ``cryptography``.
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import socket
import sys
import tempfile
import threading
import time
from typing import Optional

from .client_trust import LAUNCH_KEY_ID, public_key_bytes

logger = logging.getLogger(__name__)

FORMAT = 1
KEY_TIMEOUT_S = 15.0
MAX_LINE = 8192
_WINDOWS = sys.platform == 'win32'


def pipe_path(name: str) -> str:
    """The full name. ValueError for a pipe of another computer, or a name that is no pipe (Windows)."""
    name = str(name)
    if not _WINDOWS:
        return name
    prefix = '\\\\.\\pipe\\'
    plain = name[len(prefix):] if name.lower().startswith(prefix) else name
    if not plain or any(c in plain for c in '\\/:'):
        raise ValueError('the trust pipe is a named pipe of this computer')
    return prefix + plain


class _Channel:
    """One connected end: ``read_line`` / ``write_line`` / ``close``."""

    def __init__(self, raw):
        self._raw = raw
        self._buffer = b''

    def _recv(self) -> bytes:
        if isinstance(self._raw, socket.socket):
            return self._raw.recv(4096)
        return self._raw.read(4096) or b''

    def read_line(self) -> bytes:
        while b'\n' not in self._buffer:
            chunk = self._recv()
            if not chunk:
                break
            self._buffer += chunk
            if len(self._buffer) > MAX_LINE:
                raise ValueError('the line is too long')
        line, _, self._buffer = self._buffer.partition(b'\n')
        return line

    def write_line(self, payload: dict) -> None:
        data = json.dumps(payload, separators=(',', ':')).encode('utf-8') + b'\n'
        if isinstance(self._raw, socket.socket):
            self._raw.sendall(data)
        else:
            self._raw.write(data)
            self._raw.flush()

    def close(self) -> None:
        try:
            self._raw.close()
        except OSError:
            pass


def _open_windows(path: str):
    """Open the pipe so that its server may learn who this user is, but never act as this user."""
    import _winapi
    import msvcrt
    SECURITY_SQOS_PRESENT, SECURITY_IDENTIFICATION = 0x00100000, 0x00010000
    handle = _winapi.CreateFile(path, _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 0, _winapi.NULL,
                                _winapi.OPEN_EXISTING, SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, _winapi.NULL)
    try:
        return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY), 'r+b', buffering=0)
    except BaseException:
        _winapi.CloseHandle(handle)
        raise


def _connect(name: str, deadline: float) -> _Channel:
    path = pipe_path(name)
    while True:
        sock = None
        try:
            if _WINDOWS:
                raw = _open_windows(path)
            else:
                raw = sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.settimeout(max(0.05, deadline - time.monotonic()))
                sock.connect(path)
                sock.settimeout(None)
            break
        except OSError:
            if sock is not None:
                sock.close()
            if time.monotonic() > deadline:
                raise
            time.sleep(0.05)
    try:
        if _server_account(raw) not in _trusted_accounts():
            raise PermissionError('another account serves the trust pipe')
    except BaseException:
        raw.close()
        raise
    return _Channel(raw)


# --------------------------------------------------------------------------- who serves the pipe
def _server_account(raw):
    """The account that owns the server end: a SID text (Windows) or a user id."""
    if not _WINDOWS:
        import struct
        size = struct.calcsize('3i')
        return struct.unpack('3i', raw.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, size))[1]
    import ctypes
    import msvcrt
    from ctypes import wintypes
    SE_KERNEL_OBJECT, OWNER_SECURITY_INFORMATION = 6, 1
    advapi32 = ctypes.WinDLL('advapi32')
    advapi32.GetSecurityInfo.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p),
                                         ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                         ctypes.POINTER(ctypes.c_void_p))
    owner, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
    code = advapi32.GetSecurityInfo(msvcrt.get_osfhandle(raw.fileno()), SE_KERNEL_OBJECT, OWNER_SECURITY_INFORMATION,
                                    ctypes.byref(owner), None, None, None, ctypes.byref(descriptor))
    if code:
        raise ctypes.WinError(code)
    try:
        return _sid_text(owner)
    finally:
        _local_free(descriptor)


def _trusted_accounts() -> tuple:
    """This user, and those who can do everything on this computer anyway. A program that runs as
    administrator owns its pipe as the group of administrators."""
    if not _WINDOWS:
        return (os.getuid(), 0)
    import ctypes
    from ctypes import wintypes
    TOKEN_QUERY, TOKEN_USER = 0x8, 1
    advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    advapi32.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    advapi32.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD))
    token, size = wintypes.HANDLE(), wintypes.DWORD()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        buffer = ctypes.create_string_buffer(256)           # TOKEN_USER: a pointer to the SID, then the SID
        if not advapi32.GetTokenInformation(token, TOKEN_USER, buffer, 256, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        user = _sid_text(ctypes.c_void_p.from_buffer(buffer))
    finally:
        kernel32.CloseHandle(token)
    return (user, 'S-1-5-18', 'S-1-5-32-544')


def _sid_text(sid) -> str:
    import ctypes
    from ctypes import wintypes
    advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
    advapi32.ConvertSidToStringSidW.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    text = ctypes.c_void_p()
    if not advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.wstring_at(text.value)
    finally:
        _local_free(text)


def _local_free(pointer) -> None:
    import ctypes
    kernel32 = ctypes.WinDLL('kernel32')
    kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    kernel32.LocalFree(pointer)


def _key_line(channel: _Channel, deadline: float) -> bytes:
    """The first line of the parent. It never waits inside a read: on Windows such a read also holds up
    every write and the close of the same pipe, so a silent parent would freeze the window."""
    while b'\n' not in channel._buffer:
        chunk = _poll_chunk(channel, deadline)
        if chunk is None:
            raise TimeoutError('no key in time')
        if not chunk:
            break
        channel._buffer += chunk
        if len(channel._buffer) > MAX_LINE:
            raise ValueError('the line is too long')
    return channel.read_line() if b'\n' in channel._buffer else channel._buffer


class TrustPipe:
    """The window's side. ``begin()`` connects and reads the key in a thread
    of its own; ``public_key()`` waits for it; ``send_endpoint()`` answers."""

    def __init__(self, name: str, timeout: float = KEY_TIMEOUT_S):
        self.name = str(name)
        self.timeout = float(timeout)
        self.problem = ''
        self._key: Optional[str] = None
        self._channel: Optional[_Channel] = None
        self._done = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.answered = False

    def begin(self) -> 'TrustPipe':
        if self._thread is None:
            self._thread = threading.Thread(target=self._read, name='su2flow-api-trust-pipe', daemon=True)
            self._thread.start()
        return self

    def _read(self) -> None:
        try:
            deadline = time.monotonic() + self.timeout
            channel = _connect(self.name, deadline)
            with self._lock:
                self._channel = channel
            message = json.loads(_key_line(channel, deadline) or b'null')
            if not isinstance(message, dict) or message.get('format') != FORMAT:
                raise ValueError('the first line is not a format-1 key message')
            key = message.get('public_key')
            public_key_bytes(key)
            self._key = key
        except Exception as error:                           # noqa: BLE001 - reported, never raised
            self.problem = f'the trust pipe gave no usable key ({type(error).__name__})'
        finally:
            self._done.set()

    def public_key(self, timeout: Optional[float] = None) -> Optional[str]:
        """The key the parent sent, or None (``problem`` says why)."""
        self.begin()
        if not self._done.wait(self.timeout if timeout is None else timeout):
            self.problem = 'the trust pipe sent no key in time'
            return None
        return self._key

    def send(self, payload: dict) -> bool:
        """Write the one answer line and close the pipe. Once only."""
        self._done.wait(1.0)                     # the reader ends at the same moment as the wait for its key
        with self._lock:
            channel = self._channel              # FF-0254: an endpoint answer keeps it for a restart
        if channel is None or self.answered:
            return False
        self.answered = True
        try:
            channel.write_line({'format': FORMAT, **payload})
            return True
        except OSError as error:
            logger.warning('Local API: the trust pipe could not be answered (%s)', type(error).__name__)
            return False
        finally:
            self._after_answer(channel, payload)

    def send_endpoint(self, *, port: int, token: str, info: dict) -> bool:
        return self.send({'api': 'v1', 'endpoint': f'http://127.0.0.1:{port}', 'host': '127.0.0.1',
                          'port': port, 'token': token, 'pid': os.getpid(), 'key_id': LAUNCH_KEY_ID,
                          'version': info.get('version'), 'build': info.get('build'),
                          'commit': info.get('commit')})

    def send_error(self, why: str) -> bool:
        return self.send({'error': why})

    def close(self) -> None:
        with self._lock:
            channel, self._channel = self._channel, None
        if channel is not None:
            channel.close()


# --------------------------------------------------------------------------- the parent side
def _create_windows_pipe(path: str):
    """A one-instance, byte-mode, local-only named pipe the current user alone may open."""
    import _winapi
    import ctypes
    from ctypes import wintypes

    PIPE_ACCESS_DUPLEX = 0x3
    FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
    PIPE_REJECT_REMOTE_CLIENTS = 0x8

    class SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [('nLength', wintypes.DWORD), ('lpSecurityDescriptor', ctypes.c_void_p),
                    ('bInheritHandle', wintypes.BOOL)]

    advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p)
    kernel32.CreateNamedPipeW.restype = wintypes.HANDLE
    kernel32.CreateNamedPipeW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                          wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p)
    kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    descriptor = ctypes.c_void_p()
    # Owner (the current user) and the system only; nobody else may open it.
    if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            'D:P(A;;GA;;;OW)(A;;GA;;;SY)', 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        attributes = SECURITY_ATTRIBUTES(ctypes.sizeof(SECURITY_ATTRIBUTES), descriptor, False)
        handle = kernel32.CreateNamedPipeW(path, PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE,
                                           PIPE_REJECT_REMOTE_CLIENTS, 1, 65536, 65536, 0,
                                           ctypes.byref(attributes))
        if not handle or handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        return int(handle), _winapi
    finally:
        kernel32.LocalFree(descriptor)


class _WinHandleIO:
    def __init__(self, handle, winapi):
        self.handle, self._w = handle, winapi

    def read(self, n):
        try:
            data, _err = self._w.ReadFile(self.handle, n)
        except BrokenPipeError:
            return b''
        return data

    def write(self, data):
        self._w.WriteFile(self.handle, data)

    def flush(self):
        pass

    def close(self):
        try:
            self._w.CloseHandle(self.handle)
        except OSError:
            pass


class PipeParent:
    """The launching program's side of ``--api-trust-pipe``.

        parent = PipeParent()
        parent.serve(public_key_b64)                 # waits for the window in a thread
        start the window with ['--api', '--api-trust-pipe', parent.name]
        reply = parent.reply(timeout=60)             # {'endpoint', 'port', 'token', ...}
        parent.close()
    """

    def __init__(self, name: Optional[str] = None):
        token = secrets.token_hex(16)
        if _WINDOWS:
            self.name = name or f'su2flow-api-{os.getpid()}-{token}'
            self.path = pipe_path(self.name)
            self._handle, self._winapi = _create_windows_pipe(self.path)
            self._listener = None
        else:
            folder = tempfile.mkdtemp(prefix='su2flow-api-')
            os.chmod(folder, 0o700)
            self.name = self.path = name or os.path.join(folder, 'trust.sock')
            self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self._listener.bind(self.path)
            self._listener.listen(1)
        self._reply: Optional[dict] = None
        self._problem = ''
        self._done = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._closed = False

    def serve(self, public_key: str) -> 'PipeParent':
        self._thread = threading.Thread(target=self._serve, args=(public_key,), name='api-trust-parent',
                                        daemon=True)
        self._thread.start()
        return self

    def _accept(self) -> _Channel:
        if _WINDOWS:
            try:
                self._winapi.ConnectNamedPipe(self._handle, False)
            except OSError as error:
                if getattr(error, 'winerror', None) != 535:            # ERROR_PIPE_CONNECTED
                    raise
            return _Channel(_WinHandleIO(self._handle, self._winapi))
        conn, _ = self._listener.accept()
        return _Channel(conn)

    def _serve(self, public_key: str) -> None:
        channel = None
        try:
            channel = self._accept()
            if self._closed:
                return
            channel.write_line({'format': FORMAT, 'public_key': public_key})
            line = channel.read_line()
            self._reply = json.loads(line) if line else None
            if self._reply is None:
                self._problem = 'the window closed the pipe without an answer'
        except Exception as error:                           # noqa: BLE001
            self._problem = f'{type(error).__name__}: {error}'
        finally:
            self._done.set()

    def reply(self, timeout: float = 60.0) -> Optional[dict]:
        """The window's answer line, or None (``problem`` says why)."""
        if not self._done.wait(timeout):
            self._problem = 'no answer in time'
            return None
        return self._reply

    @property
    def problem(self) -> str:
        return self._problem

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if not self._done.is_set():
            # Wake a thread still waiting for the window to connect.
            try:
                if _WINDOWS:
                    open(self.path, 'r+b', buffering=0).close()
                else:
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                        s.connect(self.path)
            except OSError:
                pass
            self._done.wait(2.0)
        if _WINDOWS:
            try:
                self._winapi.CloseHandle(self._handle)
            except OSError:
                pass
        else:
            self._listener.close()
            try:
                os.unlink(self.path)
                os.rmdir(os.path.dirname(self.path))
            except OSError:
                pass


__all__ = ['TrustPipe', 'PipeParent', 'pipe_path', 'KEY_TIMEOUT_S', 'FORMAT']


# --------------------------------------------------------------------------- FF-0254: later announcements
# After its endpoint answer the window keeps the pipe open: a restart of the API (the Settings switch:
# stop, then start) writes one more line on it, the same endpoint fields with ``"restarted": true`` and
# the new port and pairing token. A parent that reads one line and closes its end loses nothing (the
# window's write then fails quietly). An error answer still closes the pipe. The window closes its end
# when it exits.
def _pipe_next_reply(self, timeout: float = 30.0) -> Optional[dict]:
    """The next line the window wrote after its first answer (a restart's announcement), or None when
    nothing came in ``timeout`` seconds or the window closed the pipe (``problem`` says which)."""
    channel = getattr(self, '_kept_channel', None)
    if channel is None or not self._done.wait(timeout):
        self._problem = 'no pipe to read'
        return None
    deadline = time.monotonic() + max(0.0, float(timeout))
    while b'\n' not in channel._buffer:
        chunk = _poll_chunk(channel, deadline)
        if chunk is None:
            self._problem = 'no announcement in time'
            return None
        if not chunk:
            self._problem = 'the window closed the pipe'
            return None
        channel._buffer += chunk
    line, _, channel._buffer = channel._buffer.partition(b'\n')
    return json.loads(line)


def _poll_chunk(channel: _Channel, deadline: float) -> Optional[bytes]:
    """Bytes the other end wrote, b'' at its close, None at the deadline. Never blocks past it (a
    blocking read on a Windows pipe handle would also hold up CloseHandle)."""
    raw = channel._raw
    if isinstance(raw, socket.socket):
        raw.settimeout(max(0.01, deadline - time.monotonic()))
        try:
            return raw.recv(4096)
        except (socket.timeout, TimeoutError):
            return None
        except OSError:
            return b''
        finally:
            raw.settimeout(None)
    if isinstance(raw, _WinHandleIO):
        handle = raw.handle
    else:                                        # the window's end is an ordinary file object
        import msvcrt
        handle = msvcrt.get_osfhandle(raw.fileno())
    import _winapi
    while True:
        try:
            available = _winapi.PeekNamedPipe(handle, 0)[0]
        except (BrokenPipeError, OSError):
            return b''
        if available:
            return raw.read(available)
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.02)


_PipeParentAccept = PipeParent._accept


def _pipe_accept_kept(self) -> _Channel:
    channel = _PipeParentAccept(self)
    self._kept_channel = channel
    return channel


PipeParent._accept = _pipe_accept_kept
PipeParent.next_reply = _pipe_next_reply


def _after_answer(self, channel: _Channel, payload: dict) -> None:
    """After the first answer: an endpoint keeps the pipe open for a restart's announcement; an
    error ends the exchange and closes it."""
    if 'endpoint' in payload:
        return
    with self._lock:
        if self._channel is channel:
            self._channel = None
    channel.close()


def _announce_endpoint(self, *, port: int, token: str, info: dict) -> bool:
    """The endpoint of this start: the first answer (``send_endpoint``), or, after it, one more line
    on the open pipe with ``"restarted": true`` (FF-0254). False when the pipe is closed."""
    if not self.answered:
        return self.send_endpoint(port=port, token=token, info=info)
    with self._lock:
        channel = self._channel
    if channel is None:
        return False
    try:
        channel.write_line({'format': FORMAT, 'api': 'v1', 'restarted': True,
                            'endpoint': f'http://127.0.0.1:{port}', 'host': '127.0.0.1', 'port': port,
                            'token': token, 'pid': os.getpid(), 'key_id': LAUNCH_KEY_ID,
                            'version': info.get('version'), 'build': info.get('build'),
                            'commit': info.get('commit')})
        return True
    except OSError as error:
        logger.warning('Local API: the restart could not be announced on the trust pipe (%s)',
                       type(error).__name__)
        with self._lock:
            if self._channel is channel:
                self._channel = None
        channel.close()
        return False


TrustPipe._after_answer = _after_answer
TrustPipe.announce_endpoint = _announce_endpoint
