"""Recognize self-contained VTK scenes and locally rendered vector plot documents."""
import base64
from collections import deque
from hashlib import sha256
from functools import lru_cache, wraps
import json
import math
import os
from pathlib import Path
import re
import stat
from struct import Struct
from tempfile import NamedTemporaryFile
from threading import RLock
import xml.etree.ElementTree as ET

KINDS = {".gltf": "model/gltf+json", ".x3d": "model/x3d+xml", ".wrl": "model/vrml"}
FORMATS = {"model/gltf+json": "gltf", "model/x3d+xml": "x3d", "model/vrml": "vrml"}


# Keep document MIME stable. The Images adapter handles verified bytes separately.
_DOCUMENTS = {".pdf": "application/pdf", ".svg": "application/xml"}
_DOCUMENT_FORMATS = {mime: ext[1:] for ext, mime in _DOCUMENTS.items()}
_RENDERED = deque(maxlen=256)
_MAX_DOCUMENT = 32 * 1024 * 1024


_RECORD = Struct(">4sI32s")
_LOCK = RLock()
_loaded = False


def _cache_file():
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home()/"AppData"/"Local")
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache")
    if not base.is_absolute():
        raise ValueError("A relative cache path could refer to the project.")
    folder = base / "SU2Flow"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = folder.lstat()
    if (not stat.S_ISDIR(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o022))):
        raise ValueError("Expected a private application cache directory.")
    return folder / "plot-digests-v1.bin"


def _read_cache(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return ()
    limit = 32 + _RECORD.size * _RENDERED.maxlen
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Refusing a redirected cache.")
    if info.st_size > limit:
        return ()
    with path.open("rb") as stream:
        if _identity(os.fstat(stream.fileno())) != _identity(info):
            return ()
        data = stream.read(limit + 1)
    body = data[32:]
    if (len(data) != info.st_size or len(body) % _RECORD.size
            or sha256(body).digest() != data[:32]):
        return ()
    records = []
    for ext, size, digest in _RECORD.iter_unpack(body):
        if ext not in (b".pdf", b".svg") or not 0 < size <= _MAX_DOCUMENT:
            return ()
        records.append(((ext.decode("ascii"), size), digest))
    return records


def _records(new=None):
    """Restore metadata once. Merge other desktop exports under a short write lock."""
    global _loaded
    with _LOCK:
        try:
            if not _loaded:
                _RENDERED.extend(_read_cache(_cache_file()))
                _loaded = True
            if new is not None:
                from PySide6.QtCore import QLockFile

                path = _cache_file()
                lock = QLockFile(str(path) + ".lock")
                if lock.tryLock(0):
                    try:
                        recent = list(_read_cache(path))
                        recent = [r for r in recent if r != new] + [new]
                        body = b"".join(_RECORD.pack(ext.encode("ascii"), size, digest)
                                        for (ext, size), digest in recent[-_RENDERED.maxlen:])
                        tmp = NamedTemporaryFile(dir=path.parent, delete=False)
                        try:
                            with tmp:
                                tmp.write(sha256(body).digest() + body)
                            os.replace(tmp.name, path)
                        finally:
                            Path(tmp.name).unlink(missing_ok=True)
                    finally:
                        lock.unlock()
        except (OSError, ValueError, RuntimeError, ImportError):
            # An unavailable cache must never break export or validate a new file.
            _loaded = True
        if new is not None:
            if new in _RENDERED:
                _RENDERED.remove(new)
            _RENDERED.append(new)
        return tuple(_RENDERED)


def _fingerprint(path, *, remember=False):
    """Match local render bytes after publication or rename, without a document parser."""
    try:
        ext = path.suffix.lower()
        info = path.lstat()
        if (ext not in _DOCUMENTS or not stat.S_ISREG(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not 0 < info.st_size <= _MAX_DOCUMENT):
            return False
        key = (ext, info.st_size)
        if not remember and not any(k == key for k, _ in _records()):
            return False
        digest = sha256()
        with path.open("rb") as stream:
            if _identity(os.fstat(stream.fileno())) != _identity(info):
                return False
            if remember:
                header = stream.read(1024)
                stream.seek(max(0, info.st_size - 64))
                trailer = stream.read(64).rstrip()
                if ext == ".pdf":
                    if not header.startswith(b"%PDF-") or not trailer.endswith(b"%%EOF"):
                        return False
                elif b"<svg " not in header or not trailer.endswith(b"</svg>"):
                    return False
                stream.seek(0)
            remaining = info.st_size
            while remaining:
                data = stream.read(min(remaining, 262144))
                if not data:
                    return False
                remaining -= len(data)
                digest.update(data)
        if _identity(path.lstat()) != _identity(info):
            return False
        record = key, digest.digest()
        return record in _records(record if remember else None)
    except (OSError, ValueError):
        return False


def document_bytes(path):
    """Read and check one bounded snapshot, including on thumbnail cache hits."""
    ext=path.suffix.lower()
    info=path.lstat()
    key=(ext,info.st_size)
    if (ext in _DOCUMENTS and stat.S_ISREG(info.st_mode)
            and not getattr(info,'st_file_attributes',0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            and 0<info.st_size<=_MAX_DOCUMENT and any(k==key for k,_ in _records())):
        with path.open('rb') as stream:
            if _identity(os.fstat(stream.fileno()))==_identity(info):
                payload=stream.read(info.st_size+1)
                digest=sha256(payload).digest()
                if (len(payload)==info.st_size and _identity(path.lstat())==_identity(info)
                        and (key,digest) in _records()):
                    return payload,digest
    raise ValueError('Saved plot changed or is no longer recognized. Refresh Images.')


def _track_exports():
    from su2flow_ui.base.render import image_export

    original = image_export.export

    @wraps(original)
    def export(spec, source, framing=None):
        result = original(spec, source, framing)
        if (result.backend == "matplotlib" and not result.zipPath
                and not spec.multiPagePdf and len(result.paths) == 1):
            from matplotlib.figure import Figure

            path = Path(result.paths[0])
            if isinstance(source, Figure) and path.suffix.lower() in _DOCUMENTS:
                _fingerprint(path, remember=True)
        return result

    image_export.export = export


def _uint(value):
    if type(value) is not int or value < 0:
        raise ValueError("Expected a nonnegative integer.")
    return value


def _gltf(text):
    data = json.loads(text)
    if data["asset"]["version"] != "2.0" or not data["meshes"]:
        return False
    if any("uri" in image and not image["uri"].startswith("data:image/") for image in data.get("images", [])):
        return False
    lengths = []
    for buffer in data["buffers"]:
        prefix, encoded = buffer["uri"].split(",", 1)
        if prefix not in ("data:application/octet-stream;base64", "data:application/gltf-buffer;base64"):
            return False
        size = _uint(buffer["byteLength"])
        if not size or len(base64.b64decode(encoded, validate=True)) != size:
            return False
        lengths.append(size)
    views = data["bufferViews"]
    for view in views:
        size = _uint(view["byteLength"])
        if not size or _uint(view.get("byteOffset", 0)) + size > lengths[_uint(view["buffer"])]:
            return False
    accessors = data["accessors"]
    for item in accessors:
        view = views[_uint(item["bufferView"])]
        count = _uint(item["count"])
        components = {"SCALAR":1, "VEC2":2, "VEC3":3, "VEC4":4}[item["type"]]
        width = components * {5120:1, 5121:1, 5122:2, 5123:2, 5125:4, 5126:4}[item["componentType"]]
        stride = _uint(view.get("byteStride", width))
        end = _uint(item.get("byteOffset", 0)) + (count - 1) * stride + width
        if not count or stride < width or end > view["byteLength"]:
            return False
    for mesh in data["meshes"]:
        if not mesh["primitives"]:
            return False
        for primitive in mesh["primitives"]:
            pos = accessors[_uint(primitive["attributes"]["POSITION"])]
            if pos["type"] != "VEC3" or pos["componentType"] != 5126:
                return False
            if "indices" in primitive and accessors[_uint(primitive["indices"])]["type"] != "SCALAR":
                return False
    pending = list(data["scenes"][_uint(data.get("scene", 0))]["nodes"])
    visited = set()
    mesh_found = False
    while pending:
        idx = _uint(pending.pop())
        if idx in visited:
            return False
        visited.add(idx)
        node = data["nodes"][idx]
        if "mesh" in node:
            if _uint(node["mesh"]) >= len(data["meshes"]):
                return False
            mesh_found = True
        pending.extend(node.get("children", []))
    return mesh_found


def _points(values):
    count = 0
    for token in re.finditer(r"[^,\s]+", values):
        if not math.isfinite(float(token.group())):
            return False
        count += 1
    return count > 0 and count % 3 == 0


def _x3d(text):
    if "<!" in text or "\x00" in text:
        return False
    root = ET.fromstring(text)
    if root.tag != "X3D" or root.find("Scene") is None:
        return False
    if any(node.tag in ("Script", "Inline") or "url" in node.attrib for node in root.iter()):
        return False
    points = root.findall("./Scene//Shape//Coordinate[@point]")
    return bool(points) and all(_points(coord.get("point")) for coord in points)


def _vrml(text):
    if text.partition("\n")[0].strip() != "#VRML V2.0 utf8" or "\x00" in text:
        return False
    text = re.sub(r'"(?:[^"\\]|\\.)*"|#[^\n]*', "", text)
    if '"' in text or re.search(r"\b(?:Script|Inline|url|EXTERNPROTO)\b", text):
        return False
    stack = []
    for token in re.finditer(r"[][{}]", text):
        ch = token.group()
        if ch in "[{":
            stack.append(ch)
        elif not stack or stack.pop() != {"]":"[", "}":"{"}[ch]:
            return False
    if stack or not text.rstrip().endswith("}") or not re.search(r"\bShape\s*\{", text):
        return False
    matches = re.finditer(r"\bCoordinate\s*\{\s*point\s*\[([^\]]*)\]", text)
    seen = False
    for match in matches:
        if not _points(match[1]):
            return False
        seen = True
    return seen


@lru_cache(maxsize=128)
def _classify(path, identity):
    # Use only the local file. No XML entities, external buffers or VTK readers.
    with path.open("rb") as stream:
        if _identity(os.fstat(stream.fileno())) != identity:
            return False
        text = stream.read(identity[2] + 1)
    return len(text) == identity[2] and {".gltf": _gltf, ".x3d": _x3d, ".wrl": _vrml}[
        path.suffix.lower()](text.decode("utf-8-sig"))


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def classify(path):
    path = Path(path)
    if path.suffix.lower() in _DOCUMENTS:
        return (_DOCUMENTS[path.suffix.lower()], True) if _fingerprint(path) else ("unknown", False)
    kind = KINDS.get(path.suffix.lower())
    if kind is None:
        return "unknown", False
    try:
        info = path.lstat()
        if stat.S_ISREG(info.st_mode) and info.st_size and _classify(path, _identity(info)):
            return kind, True
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
            OverflowError, RecursionError, ET.ParseError):
        pass
    return "unknown", False


def install():
    from su2flow_ui.services.results import media_service
    from su2flow_ui.services.results_api import media

    signature = media_service._kind_from_signature
    properties = media._props
    if getattr(signature, "_su2Scenes", False):
        return

    @wraps(signature)
    def with_scenes(path):
        if path.suffix.lower() not in (*KINDS, *_DOCUMENTS) or path.is_dir():
            return signature(path)
        if path.is_symlink() or not path.is_file():
            return "unknown", False
        # Keep signature-based recognition of existing image/video media,
        # including files with an incorrect extension.
        kind, valid = signature(path)
        return (kind, valid) if valid else classify(path)

    @wraps(properties)
    def scene_properties(path, kind):
        if kind in _DOCUMENT_FORMATS:
            return dict(kind="document", format=_DOCUMENT_FORMATS[kind], dims=None, alpha=None,
                        frames=None, fps=None, codec="", duration=None, frame_sha256={})
        if kind not in FORMATS:
            return properties(path, kind)
        return dict(kind="model", format=FORMATS[kind], dims=None, alpha=None,
                    frames=None, fps=None, codec="", duration=None, frame_sha256={})

    _track_exports()
    with_scenes._su2Scenes = True
    media_service._kind_from_signature = with_scenes
    media._props = scene_properties
