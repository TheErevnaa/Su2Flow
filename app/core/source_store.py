"""Private file-backed copies of imported sources, with digests. No Qt.

Mapped frames replace whole-file ``bytes`` for time series, so the retained size
is address space backed by a file rather than process memory.
"""
from __future__ import annotations

import atexit
import mmap
import os
import shutil
import tempfile
import threading
import weakref
from hashlib import sha256
from pathlib import Path

from core import load_trace

CHUNK = 4 * 1024 * 1024
FOLDER = 'SU2FLOW_STAGE_DIR'
#: from this size the private file itself is kept: copying it to memory would hold the window
LARGE = 64 * 1024 * 1024
#: left free on the staging disk after a copy
RESERVE = 256 * 1024 * 1024


class Cancelled(Exception):
    """The person stopped the load. Nothing was published."""


class SourceChanged(ValueError):
    pass


def check_cancel(cancelled):
    if cancelled is not None and cancelled():
        raise Cancelled('Loading was cancelled.')


def digest(path, cancelled=None):
    """SHA-256 in bounded reads."""
    result = sha256()
    with load_trace.stage('hash'), open(path, 'rb', buffering=0) as stream:
        load_trace.count(opens=1)
        while part := stream.read(CHUNK):
            check_cancel(cancelled)
            result.update(part)
            load_trace.count(bytes=len(part))
    return result.hexdigest()


class StoredBytes(mmap.mmap):
    """Read-only bytes in a private file. Slices, hashes, writes and compares like ``bytes``.

    It is not an instance of ``bytes``: use ``bytes(raw[:])`` where a library insists on one.
    """

    def __new__(cls, path, digest_, folder=None):
        size = os.path.getsize(path)
        if not size:
            raise ValueError(f'{Path(path).name} is empty.')
        with open(path, 'rb') as stream:
            self = super().__new__(cls, stream.fileno(), size, access=mmap.ACCESS_READ)
        self.path = Path(path)
        self.name = self.path.name
        self.digest = digest_
        self.folder = folder
        return self

    def __init__(self, *args, **kwargs):
        pass

    def __hash__(self):
        return hash(self.digest)

    def __eq__(self, other):
        if self is other:
            return True
        if isinstance(other, StoredBytes):
            return self.digest == other.digest
        if isinstance(other, (bytes, bytearray, memoryview)):
            return len(other) == len(self) and sha256(other).hexdigest() == self.digest
        return NotImplemented

    def __contains__(self, item):
        return self.find(item) >= 0

    def startswith(self, prefix):
        return self[:len(prefix)] == prefix

    def decode(self, encoding='utf-8', errors='strict'):
        return self[:].decode(encoding, errors)

    def splitlines(self, keepends=False):
        return self[:].splitlines(keepends)

    def partition(self, separator):
        return self[:].partition(separator)

    @property
    def stored(self):
        return self

    def __deepcopy__(self, memo):
        return self

    def __copy__(self):
        return self

    def __reduce_ex__(self, protocol):
        return bytes, (self[:],)        # another process receives plain bytes

    def verify(self):
        """Hash the stored payload again. A damaged copy is never decoded."""
        view = memoryview(self)
        try:
            result = sha256()
            for start in range(0, len(self), CHUNK):
                result.update(view[start:start + CHUNK])
        finally:
            view.release()
        load_trace.count(bytes=len(self))
        if result.hexdigest() != self.digest:
            raise ValueError('The stored copy no longer matches its SHA-256.')
        return self

    def discard(self):
        """Unmap, then delete. A buffer still exported keeps the file until exit."""
        try:
            self.close()
        except (BufferError, ValueError):
            return
        folder = self.folder
        try:
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)
        except Exception:   # noqa: BLE001 - interpreter shutdown
            pass

    def __del__(self):
        try:
            self.discard()
        except Exception:   # noqa: BLE001
            pass


class HashedBytes(bytes):
    """Ordinary ``bytes`` that remember their SHA-256 and, when staged, their private file.

    Make one off the window thread. Any change gives plain ``bytes``, so the digest
    never outlives the content it was taken from.
    """

    def __new__(cls, data, digest_=None, stored=None):
        self = super().__new__(cls, data)
        self.digest = digest_ or sha256(self).hexdigest()
        self.stored = stored
        return self

    def __deepcopy__(self, memo):
        return self

    def __copy__(self):
        return self

    def __reduce_ex__(self, protocol):
        return bytes, (self[:],)        # another process receives plain bytes


def digest_of(raw):
    """SHA-256 of source bytes, hashed only when nobody has done it yet."""
    return getattr(raw, 'digest', None) or sha256(raw).hexdigest()


def hold(source, cancelled=None):
    """Stage one file and return its content. ``.stored`` is the private copy."""
    staged = stage(source, cancelled)
    check_cancel(cancelled)
    return keep(staged)


def keep(staged):
    """Small content as HashedBytes. A large private file stays a file: one copy of it holds the
    interpreter lock, and so the window, for up to a second."""
    return staged if len(staged) >= LARGE else HashedBytes(staged, staged.digest, staged)


_lock = threading.Lock()
_root = None
_stored = weakref.WeakValueDictionary()


def _cleanup():
    root = _root
    if root is not None:
        for raw in list(_stored.values()):
            raw.discard()
        shutil.rmtree(root, ignore_errors=True)


def root():
    """One private folder per process, outside the project so it never blocks its deletion."""
    global _root
    with _lock:
        if _root is None:
            _root = Path(tempfile.mkdtemp(prefix='su2flow_stage_', dir=os.environ.get(FOLDER) or None))
            atexit.register(_cleanup)
        return _root


def copy(source, target, cancelled=None):
    """Copy while hashing, then hash the source again so same-size edits are seen."""
    source = Path(source)
    size = source.stat().st_size
    if shutil.disk_usage(Path(target).parent).free < size + RESERVE:
        raise OSError(f'Not enough free disk space to stage {source.name}.')
    result = sha256()
    written = 0
    with load_trace.stage('stage', file=source.name), source.open('rb', buffering=0) as stream, open(target, 'xb') as out:
        load_trace.count(opens=2)
        while part := stream.read(CHUNK):
            check_cancel(cancelled)
            result.update(part)
            out.write(part)
            written += len(part)
            load_trace.count(bytes=len(part))
    value = result.hexdigest()
    if written != size or digest(source, cancelled) != value:
        raise SourceChanged(f'{source.name} changed during import.')
    return value


def stage(source, cancelled=None):
    """Return StoredBytes for one source file. The copy keeps its filename and suffix.

    A file that is already a private copy is returned as it is, not copied again."""
    source = Path(source)
    held = lookup(source)
    if held is not None:
        check_cancel(cancelled)
        return held
    return _store(source.name, lambda target: copy(source, target, cancelled))


def put(raw, name):
    """StoredBytes for content already in memory, such as a solution read from a project.

    An existing private copy is reused. Keep the result: the file is deleted with its last reference."""
    held = raw if isinstance(raw, StoredBytes) else getattr(raw, 'stored', None)
    if held is not None and held.path.suffix.lower() == Path(name).suffix.lower():
        return held
    if shutil.disk_usage(root()).free < len(raw) + RESERVE:
        raise OSError(f'Not enough free disk space to stage {name}.')

    def write(target):
        with load_trace.stage('stage', file=name), open(target, 'xb') as out:
            out.write(raw)
        return digest_of(raw)
    return _store(name, write)


def receive(parts, name, size, expected, cancelled=None):
    """StoredBytes from pieces of known total size, such as a compressed project dataset.

    The content never has to fit in memory. A wrong checksum leaves no file."""
    if shutil.disk_usage(root()).free < size + RESERVE:
        raise OSError(f'Not enough free disk space to stage {name}.')

    def write(target):
        result = sha256()
        with load_trace.stage('stage', file=name), open(target, 'xb') as out:
            for part in parts:
                check_cancel(cancelled)
                result.update(part)
                out.write(part)
        if result.hexdigest() != expected:
            raise ValueError(f'Checksum failed for {name}.')
        return expected
    return _store(name, write)


def _store(name, write):
    """``write(target)`` creates the file and returns its SHA-256."""
    folder = Path(tempfile.mkdtemp(dir=root()))
    target = folder / name
    try:
        raw = StoredBytes(target, write(target), folder)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    with _lock:
        _stored[os.path.normcase(str(target))] = raw
    return raw


def lookup(path):
    """The StoredBytes behind a private path, or None for any other file."""
    return _stored.get(os.path.normcase(str(path)))


def read(path):
    """(HashedBytes or StoredBytes, SHA-256). An ordinary file is read once in full."""
    raw = lookup(path)
    if raw is not None:
        return raw, raw.digest
    with load_trace.stage('read', file=Path(path).name):
        data = Path(path).read_bytes()
        load_trace.count(opens=1, bytes=len(data))
    data = HashedBytes(data)
    return data, data.digest


def unchanged(path, raw, value, message):
    """Compare an ordinary source with the bytes already decoded, in bounded reads."""
    if lookup(path) is raw:
        return
    if digest(path) != value:
        raise SourceChanged(message)
