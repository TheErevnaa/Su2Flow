"""Files that the host program hands to this window.

The host writes <tab folder>/open/<id>.request.json. A thread looks for requests once a second, checks them, asks the
window (open_here.py) and writes <id>.answer.json. It answers within 10 s, also when the window is busy drawing. A
request is data only: the full path of one FoamMesh file or SU2Flow project. It cannot name a command or an option.
"""
import json
import logging
import ntpath
import os
from pathlib import Path
import re
import stat
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal

from .host_tab import write
from .open_window import SUFFIXES as MESHES

logger = logging.getLogger(__name__)

NAME = re.compile(r'([0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\.request\.json')
SUFFIXES = (*MESHES, '.su2flow')
LIMIT = 64*1024             # bytes of a request
LONGEST = 4096              # characters of a path
LOOK = 1.                   # s
HALF = 4.                   # s that an unreadable request may still be unfinished
DISK = 3.                   # s until a drive that does not answer counts as unreadable
WAIT = 6.                   # s until a window that does not react counts as busy
BUSY = 'SU2Flow is busy at the moment and has not taken the file. Try again in a moment.'
KINDS = 'SU2Flow opens FoamMesh files (.foammesh) and SU2Flow projects (.su2flow).'


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Unfinished(Exception):
    pass


def request(raw, ident):
    """The path that a request names. Refused says why there is none, Unfinished that it is no complete JSON."""
    if len(raw) > LIMIT:
        raise Refused('failed', 'The request is too long.')
    try:
        data = json.loads(raw.decode('utf8'))
    except (ValueError, RecursionError):
        raise Unfinished from None
    if not isinstance(data, dict):
        raise Refused('failed', 'The request cannot be read.')
    if type(data.get('version')) is not int or data['version'] != 1:
        raise Refused('failed', 'This version of SU2Flow does not know this kind of request.')
    if data.get('id', ident) != ident:
        raise Refused('failed', 'The request does not belong to its file name.')
    if data.get('action') == 'import':
        raise Refused('failed', 'SU2Flow cannot bring a file into the open project this way. Open the file instead.')
    if data.get('action') != 'open':
        raise Refused('failed', 'SU2Flow does not know this action.')
    text = data.get('file')
    if not isinstance(text, str) or not text or len(text) > LONGEST or any(ord(c) < 32 for c in text):
        raise Refused('file_refused', 'The request names no usable file.')
    plain = text.replace('/', '\\')
    if (not Path(text).is_absolute() or plain.startswith(('\\\\.\\', '\\\\?\\'))
            or os.name == 'nt' and ':' in ntpath.splitdrive(text)[1]):
        raise Refused('file_refused', 'The request names no full path of a file.')
    path = Path(text)
    if path.suffix.lower() not in SUFFIXES:
        raise Refused('file_refused', KINDS)
    return path


def take(path, elsewhere):
    """Ask this window, in its own thread. (code, message), or ('', '') when it takes the file."""
    from su2flow_ui.app import app
    from .open_here import open_here, project
    batch = getattr(app.window, 'su2_batch', None)
    if batch is not None and batch.active:
        return 'busy', 'A batch of SU2 runs is in progress in this window. Wait until it ends or stop it.'
    if elsewhere and project() != path.resolve():
        return 'file_refused', f'{path.name} is open in another SU2Flow window. Nothing was opened here.'
    return open_here(path, chosen=True)


def locked(path):
    from .open_here import open_elsewhere
    return path.suffix.lower() == '.su2flow' and open_elsewhere(path)


def within(seconds, work):
    """The result of work(), or None when a drive does not answer in time."""
    found = []

    def go():
        try:
            found.append(work())
        except (OSError, ValueError):
            pass
    thread = threading.Thread(target=go, daemon=True)
    thread.start()
    thread.join(seconds)
    return found[0] if found else None


class Question:
    """One request on its way through the window. A window that comes too late no longer acts on it."""
    def __init__(self, path, elsewhere):
        self.path, self.elsewhere = path, elsewhere
        self.turn, self.begun, self.dropped = threading.Lock(), False, False
        self.done, self.answer = threading.Event(), None


class Desk(QObject):
    asked = Signal(object)

    def __init__(self, opener=take):
        super().__init__()
        self.opener = opener
        self.asked.connect(self.act, Qt.ConnectionType.QueuedConnection)

    def act(self, question):
        with question.turn:
            if question.dropped:
                return
            question.begun = True
        try:
            question.answer = self.opener(question.path, question.elsewhere)
        except Exception:
            logger.warning('A file of the host was not taken', exc_info=True)
            question.answer = 'failed', f'{question.path.name} could not be opened.'
        question.done.set()

    def ask(self, path, elsewhere):
        """Called in the thread of the watcher."""
        question = Question(path, elsewhere)
        self.asked.emit(question)
        if not question.done.wait(WAIT):
            with question.turn:
                question.dropped = not question.begun
            if question.dropped:
                return 'busy', BUSY
            question.done.wait()        # it acts just now, and only the true answer counts
        return question.answer


class Watcher(threading.Thread):
    def __init__(self, folder, desk, elsewhere=locked):
        super().__init__(name='su2flow-host-open', daemon=True)
        self.folder, self.desk, self.elsewhere = Path(folder), desk, elsewhere
        self.ended = threading.Event()
        self.answered, self.half = set(), {}
        self.told = False

    def run(self):
        while not self.ended.is_set():
            try:
                self.look()
                self.told = False
            except Exception:
                if not self.told:
                    logger.warning('Requests of the host cannot be read in %s', self.folder, exc_info=True)
                self.told = True
            self.ended.wait(LOOK)

    def look(self):
        self.folder.mkdir(exist_ok=True)
        names = {m[0]: m[1] for m in map(NAME.fullmatch, os.listdir(self.folder)) if m}
        self.answered &= names.keys()
        self.half = {k: v for k, v in self.half.items() if k in names}
        for name, ident in sorted(names.items()):
            if self.ended.is_set():
                return
            if name not in self.answered:
                self.serve(self.folder/name, ident)

    def serve(self, path, ident):
        try:
            if not stat.S_ISREG(os.lstat(path).st_mode):
                return
            with path.open('rb') as file:
                raw = file.read(LIMIT+1)
        except OSError:
            return              # withdrawn, or still being written
        try:
            code, message = self.desired(raw, path, ident)
        except Unfinished:
            return
        except Refused as exc:
            code, message = exc.code, str(exc)
        if code is None:
            return
        self.answered.add(path.name)
        self.half.pop(path.name, None)
        answer = dict(version=1, id=ident, ok=not code, **(dict(code=code) if code else {}), message=message)
        write(path.with_name(ident+'.answer.json'), json.dumps(answer, ensure_ascii=False).encode('utf8'))
        logger.info('Request of the host: %s', code or 'taken')
        try:
            path.unlink(missing_ok=True)
        except OSError:
            return              # the host reads it just now. It stays and is not served again
        self.answered.discard(path.name)

    def desired(self, raw, path, ident):
        try:
            file = request(raw, ident)
        except Unfinished:
            first = self.half.setdefault(path.name, time.monotonic())
            if time.monotonic()-first < HALF:
                raise
            raise Refused('failed', 'The request cannot be read.') from None
        found = within(DISK, lambda: ((file.is_dir() if file.suffix.lower() == '.su2flow' else file.is_file()),
                                      self.elsewhere(file)))
        if not found or not found[0]:
            raise Refused('file_refused', f'{file.name} cannot be found or read.')
        if not path.exists():
            return None, ''             # withdrawn
        return self.desk.ask(file, found[1])

    def end(self):
        self.ended.set()


_running = None


def begin(folder):
    global _running
    from PySide6.QtCore import QCoreApplication
    desk = Desk()
    _running = Watcher(folder, desk), desk
    QCoreApplication.instance().aboutToQuit.connect(_running[0].end)
    _running[0].start()
