"""Read only the most recent native viewport capture in this document and API session."""
import base64
from functools import partial
import hashlib
import os
import stat
import weakref

MAX_CAPTURE = 32 * 1024 * 1024
MAX_CHUNK = 1024 * 1024


def remember(window, entry, folder):
    """Keep file I/O at capture time. A failed cache must not cancel the original save."""
    doc = window.su2_document
    doc._viewport_png = None
    if entry.size > MAX_CAPTURE:
        return dict(readable=False, reason="PNG exceeds the 32 MiB API cache limit.")
    path = entry.path
    try:
        if entry.kind != "image/png" or path.resolve(strict=True) != folder / entry.name:
            raise ValueError
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError
        with path.open("rb") as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())):
                raise ValueError
            raw = stream.read(entry.size + 1)
        if len(raw) != entry.size or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError
    except (OSError, ValueError, RuntimeError):
        return dict(readable=False, reason="Could not cache the managed PNG.")
    digest = hashlib.sha256(raw).hexdigest()
    api = getattr(window, "su2_api", None)
    doc._viewport_png = (weakref.ref(api) if api is not None else None, str(entry.uid), raw, digest)
    return dict(readable=True, sha256=digest)


def _read(window, id, offset=0, limit=262144):
    """Return a base64 PNG chunk. The next viewport.snapshot replaces the cached ID."""
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= MAX_CHUNK:
        raise ValueError("Use a nonnegative byte offset and a limit from 1 to 1048576 bytes.")
    cached = getattr(window.su2_document, "_viewport_png", None)
    api = getattr(window, "su2_api", None)
    if cached is not None:
        owner, uid, raw, digest = cached
        active = owner is None if api is None else owner is not None and owner() is api
        if active and isinstance(id, str) and id == uid:
            if offset > len(raw):
                raise ValueError("The offset exceeds the PNG byte length.")
            return dict(id=uid, total=len(raw), offset=offset, sha256=digest, mime="image/png",
                        data=base64.b64encode(raw[offset:offset + limit]).decode("ascii"))
    raise ValueError("Use the latest readable viewport.snapshot ID in this document and API session.")


def commands(window):
    return {"viewport.snapshot.read": partial(_read, window)}
