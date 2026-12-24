"""One open window per person. A second start hands its FoamMesh file to that window and ends.

This is a small local channel of its own. It has nothing to do with the local API, takes no command and gives no
data. The only message is one absolute path to an existing FoamMesh file, or nothing, which brings the window
forward. The open window reads and checks the file like any other import.

A window that holds the application lock listens. The random name of its channel stands in a file of its own in the
settings folder of the person, and the operating system lets only that person connect. A name left by a window that
ended leads nowhere, so the next start goes on as usual. With several windows, the one with the same FoamMesh case
gets the file, else the one used last.

A start with EREVNAA_TAB_ID takes no part, in either direction: the host has already chosen the window. It does not
take the application lock either, so several tabs run side by side.
"""
import json
import logging
import os
from pathlib import Path
import secrets
import sys
import time

logger = logging.getLogger(__name__)

RECORDS = 'open-windows'     # one file per window: <pid>.json
TAB = 'EREVNAA_TAB_ID'
SUFFIXES = ('.foammesh', '.foamesh')
LIMIT = 32 * 1024           # bytes of one message
SILENT = 5000               # ms until a connection that sends nothing complete is closed
WAIT = 20                   # s until a second start says that the open window is busy
END = b'\0'
TAKEN, REFUSED = b'taken', b'refused'

_wanted = None
_server = None


def folder():
    return Path.home()/'.SU2Flow'       # as AppSettings, which is not loaded yet


def in_tab():
    """True when a host started this window in one of its tabs."""
    return bool(os.environ.get(TAB, '').strip())


def wanted(argv):
    """The file of a plain start, '' for a start without one, None when any other argument is given."""
    rest = argv[1:]
    if not rest:
        return ''
    if len(rest) == 1 and Path(rest[0]).suffix.lower() in SUFFIXES:
        return str(Path(rest[0]).resolve())
    return None


def checked(raw):
    """The path in a message, or '' for none. Anything else is a ValueError."""
    if len(raw) > LIMIT:
        raise ValueError('too long')
    text = raw.decode('utf8', 'surrogateescape')
    if not text:
        return ''
    if any(ord(c) < 32 for c in text) or text.startswith(('\\\\.\\', '\\\\?\\', '//./', '//?/')):
        raise ValueError('no plain path')
    path = Path(text)
    if not path.is_absolute() or path.suffix.lower() not in SUFFIXES or not path.is_file():
        raise ValueError('no FoamMesh file')
    return text


# ---- the second start --------------------------------------------------------------------------------------------
def passed_on(argv=None):
    """True when the open window took over, so this start ends. Without argv it asks again for the same start."""
    global _wanted
    if argv is not None:
        _wanted = wanted(argv)
    if _wanted is None or in_tab():
        return False
    windows = records()
    try:
        return bool(windows) and _hand_over(windows, _wanted)
    except Exception:       # the usual start goes on, whatever happens here
        logger.warning('The open window could not be asked', exc_info=True)
        return False


def records():
    """The windows that listen, the one used last first. Some may have ended."""
    found = []
    for path in (folder()/RECORDS).glob('*.json'):
        try:
            row = json.loads(path.read_text('utf8'))
            found.append(dict(server=str(row['server']), pid=int(row['pid']), used=float(row['used']), case=row.get('case'),
                              record=path))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
    return sorted(found, key=lambda row: -row['used'])


def _connected(row):
    from PySide6.QtNetwork import QLocalSocket
    socket = QLocalSocket()
    socket.connectToServer(row['server'])
    if socket.waitForConnected(2000):
        return socket
    if socket.error() in (QLocalSocket.LocalSocketError.ServerNotFoundError, QLocalSocket.LocalSocketError.ConnectionRefusedError):
        row['record'].unlink(missing_ok=True)       # that window ended without cleaning up
    return None


def _case(path):
    from .mesh_handoff import read
    try:
        return read(path)['provenance']['caseId']
    except Exception:       # the window that gets the file says what is wrong with it
        return None


def _hand_over(windows, path):
    from . import early_start
    qt = early_start.application(sys.argv)
    from PySide6.QtNetwork import QLocalSocket
    live = [(row, socket) for row in windows if (socket := _connected(row)) is not None]
    if not live:
        return False
    case = _case(path) if path and len(live) > 1 else None
    row, socket = next(((r, s) for r, s in live if case and r['case'] == case), live[0])
    for _, other in live:
        if other is not socket:
            other.abort()
    _let_forward(row['pid'])
    socket.write(path.encode('utf8', 'surrogateescape') + END)
    socket.flush()
    answer, until = b'', time.monotonic() + WAIT
    while END not in answer:
        left = int(1000*(until - time.monotonic()))
        if left <= 0:
            return _busy(qt, socket)
        if socket.waitForReadyRead(left):
            answer += bytes(socket.readAll())
        elif socket.state() != QLocalSocket.LocalSocketState.ConnectedState:
            return False        # that window is closing
    if answer.split(END)[0] != TAKEN:
        _box(f'SU2Flow cannot find this FoamMesh file:\n{path}\n\n'
             'Save the project in FoamMesh, then press Open in SU2Flow again.').exec()
    return True


def _box(text):
    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox(QMessageBox.Icon.Warning, 'SU2Flow', text)
    from app_properties import flowAppProperties
    box.setWindowIcon(flowAppProperties.icon())
    return box


def _busy(qt, socket):
    """The message waits in the channel. The box goes away as soon as the window answers."""
    box = _box('The open SU2Flow window is busy. It goes on with this start as soon as it can.')
    socket.readyRead.connect(box.accept)
    socket.disconnected.connect(box.accept)
    box.exec()
    return True


def _let_forward(pid):
    """Windows lets a program come to the front only with the leave of the one the person just used."""
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(pid)


# ---- the open window ---------------------------------------------------------------------------------------------
class NoLock:
    """In a tab of a host the application lock is not taken."""
    def release(self, force=False):
        pass


def serve(settings, received, case=lambda: None):
    """Listen from the moment this program gets the application lock. received(path) runs in the window thread, and
    case() gives the FoamMesh case of the window."""
    if in_tab():
        settings.acquireLock = lambda timeout: NoLock()
        return
    lock = settings.acquireLock

    def acquire(timeout):
        held = lock(timeout)
        try:
            listen(received, case)
        except Exception:
            logger.warning('A second start cannot reach this window', exc_info=True)
        return held
    settings.acquireLock = acquire


def listen(received, case=lambda: None):
    global _server
    if _server is not None:
        return
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtNetwork import QLocalServer
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.setMaxPendingConnections(4)
    name = 'su2flow-' + secrets.token_hex(8)
    runtime = os.environ.get('XDG_RUNTIME_DIR', '')
    if sys.platform != 'win32' and os.path.isabs(runtime) and os.path.isdir(runtime):
        name = os.path.join(runtime, name)
    if not server.listen(name):
        raise OSError(server.errorString())
    server.newConnection.connect(lambda: _accept(server, received))
    _server = server
    note(case)
    qt = QCoreApplication.instance()
    qt.aboutToQuit.connect(close)
    if hasattr(qt, 'applicationStateChanged'):      # the person comes to this window, or goes on to FoamMesh
        qt.applicationStateChanged.connect(lambda state: _server is server and note(case))


def note(case):
    """Write down that this window was used now, and its case."""
    record = folder()/RECORDS/f'{os.getpid()}.json'
    fresh = record.with_suffix('.tmp')
    try:
        record.parent.mkdir(exist_ok=True)
        fresh.write_text(json.dumps(dict(server=_server.fullServerName(), pid=os.getpid(), used=time.time(), case=case())), 'utf8')
        if sys.platform != 'win32':
            fresh.chmod(0o600)
        os.replace(fresh, record)
    except OSError:
        logger.warning('The record of this window could not be written', exc_info=True)


def close():
    global _server
    server, _server = _server, None
    if server is None:
        return
    try:
        (folder()/RECORDS/f'{os.getpid()}.json').unlink(missing_ok=True)
    except OSError:
        pass
    server.close()


def _accept(server, received):
    from PySide6.QtCore import QTimer
    while (socket := server.nextPendingConnection()) is not None:
        data = bytearray()
        socket.setReadBufferSize(LIMIT + 2)
        timer = QTimer(socket)
        timer.setSingleShot(True)
        timer.timeout.connect(socket.abort)
        timer.start(SILENT)

        def read(socket=socket, data=data, timer=timer):
            if not timer.isActive():
                return
            data += bytes(socket.readAll())
            if END not in data and len(data) <= LIMIT:
                return
            timer.stop()
            try:
                text, rest = bytes(data).split(END, 1) if END in data else (bytes(data), b'')
                if rest:
                    raise ValueError('more than one message')
                path = checked(text)
            except (ValueError, OSError) as exc:
                logger.warning('A second start sent no usable file: %s', exc)
                answer = REFUSED
            else:
                answer = TAKEN
            socket.write(answer + END)
            socket.flush()
            socket.disconnectFromServer()
            if answer == TAKEN:
                QTimer.singleShot(0, lambda: received(path))
        socket.readyRead.connect(read)
        socket.disconnected.connect(socket.deleteLater)
        read()
