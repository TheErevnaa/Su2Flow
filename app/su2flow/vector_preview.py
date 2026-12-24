"""Rasterize a verified gallery document in memory. Never open a URL or file."""
import base64
import io
import math
import re
import struct
from zlib import crc32

from lxml import etree
from PIL import Image
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter

_SVG = "{http://www.w3.org/2000/svg}"
_TAGS = {"svg", "g", "defs", "style", "path", "rect", "clipPath", "use", "line", "image",
         "polygon", "polyline", "circle", "ellipse", "text", "tspan", "title", "desc"}
_DOCTYPE = re.compile(rb'<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN"\s+'
                      rb'"http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">')
_LOCAL = re.compile(r'url\(#[a-zA-Z0-9_.:-]+\)')
_UNSAFE = re.compile(r'url\s*\(|@|/\*|\\', re.I)
_XLINK = "{http://www.w3.org/1999/xlink}href"
_PNG = "data:image/png;base64,"
_MAX_LAYER_PIXELS = 4 * 1024 * 1024


def _inline_png(node, remaining):
    """Accept only simple Matplotlib/Pillow PNGs, never arbitrary SVG image sources."""
    value = node.get(_XLINK, '')
    if not value.startswith(_PNG) or len(node):
        raise ValueError('Unsupported SVG image')
    data = base64.b64decode(value[len(_PNG):].strip(), validate=True)
    if not data.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR') or len(data) < 57:
        raise ValueError('Expected PNG')
    w, h = struct.unpack_from('>II', data, 16)
    if not (0 < w <= 4096 and 0 < h <= 4096 and w*h <= remaining):
        raise ValueError('Embedded image exceeds preview budget')
    if data[24:29] not in (bytes((8, 2, 0, 0, 0)), bytes((8, 6, 0, 0, 0))):
        raise ValueError('Expected noninterlaced 8-bit RGB or RGBA')
    # Only IHDR, consecutive IDAT chunks and IEND. Reject compressed metadata,
    # animations, redirects and trailing data before running a decoder.
    offset = 33
    for _ in range(512):
        if data[offset+4:offset+8] != b'IDAT':
            break
        end = offset + 8 + int.from_bytes(data[offset:offset+4], 'big')
        if end+4 > len(data) or crc32(data[offset+4:end]) != int.from_bytes(data[end:end+4], 'big'):
            raise ValueError('Damaged PNG chunk')
        offset = end+4
    if offset == 33 or data[offset:] != bytes.fromhex('00000000 49454e44 ae426082'):
        raise ValueError('Unsupported PNG chunks')
    with Image.open(io.BytesIO(data), formats=['PNG']) as image:
        # Forward only the decoded pixels through a new in-memory PNG.
        clean = io.BytesIO()
        image.save(clean, format='PNG', compress_level=1)
    node.set(_XLINK, _PNG + base64.b64encode(clean.getvalue()).decode('ascii'))
    return remaining - w*h


def _sanitize(payload):
    # Matplotlib adds a standard external DTD declaration and RDF metadata.
    # Remove both before the Qt SVG parser sees them.
    payload = _DOCTYPE.sub(b'', payload, count=1)
    if b'<!' in payload.replace(b'<!--', b'') or b'\0' in payload:
        return None
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False,
                             remove_comments=True, remove_pis=True, encoding='utf-8')
    root = etree.fromstring(payload, parser)
    if root.tag != _SVG+'svg':
        return None
    for child in root.findall(_SVG+'metadata'):
        root.remove(child)
    paths = set()
    ids = set()
    references = []
    remaining = _MAX_LAYER_PIXELS
    images = 0
    for index, node in enumerate(root.iter()):
        tag = etree.QName(node).localname
        if node.tag != _SVG+tag or tag not in _TAGS or index >= 100000:
            return None
        if node.get('id') is not None:
            if node.get('id') in ids:
                return None
            ids.add(node.get('id'))
        if tag == 'path':
            paths.add(node.get('id'))
        if tag == 'image':
            images += 1
            if images > 16:
                return None
            remaining = _inline_png(node, remaining)
        if tag == 'style' and (len(node) or _UNSAFE.search(node.text or '')):
            return None
        for key, value in node.attrib.items():
            if tag == 'image' and key == _XLINK:
                continue
            name = etree.QName(key).localname.lower()
            if name.startswith('on') or name in ('base', 'src') or _UNSAFE.search(_LOCAL.sub('', value)):
                return None
            if name == 'href':
                if tag != 'use' or not re.fullmatch(r'#[a-zA-Z0-9_.:-]+', value):
                    return None
                references.append(value[1:])
    if not all(key in paths for key in references):
        return None
    return etree.tostring(root, encoding='utf-8')


def _fit(size, width, height):
    w, h = size.width(), size.height()
    if not (0 < w <= 1e6 and 0 < h <= 1e6):
        raise ValueError('Invalid page dimensions')
    scale = min(width/w, height/h)
    if not math.isfinite(scale):
        raise ValueError('Invalid scale')
    return QSize(max(1, round(w*scale)), max(1, round(h*scale)))


def render(payload: bytes, suffix: str, width: int, height: int, *, page=0) -> QImage:
    """Fit an original SU2Flow plot in the requested bounds or return a null image."""
    if (not isinstance(payload, bytes) or not 0 < len(payload) <= 32*1024*1024
            or not isinstance(suffix, str) or not isinstance(QGuiApplication.instance(), QGuiApplication)
            or type(page) is not int or page < 0 or (page and suffix.lower() != '.pdf')
            or any(type(n) is not int or n <= 0 for n in (width, height))):
        return QImage()
    width, height = min(width, 2048), min(height, 2048)
    try:
        if suffix.lower() == '.pdf' and payload.startswith(b'%PDF-') and payload.rstrip().endswith(b'%%EOF'):
            from PySide6.QtPdf import QPdfDocument
            buffer = QBuffer()
            buffer.setData(payload)
            if not buffer.open(QIODevice.ReadOnly):
                return QImage()
            doc = QPdfDocument()
            try:
                doc.load(buffer)
                if doc.status() != QPdfDocument.Status.Ready or page >= doc.pageCount():
                    return QImage()
                size = _fit(doc.pagePointSize(page), width, height)
                layer = doc.render(page, size)
                if layer.isNull():
                    return QImage()
            finally:
                doc.close()
                buffer.close()
        elif suffix.lower() == '.svg':
            from PySide6.QtSvg import QSvgRenderer
            data = _sanitize(payload)
            if not data:
                return QImage()
            renderer = QSvgRenderer(QByteArray(data))
            if not renderer.isValid() or renderer.animated():
                return QImage()
            size = _fit(renderer.viewBoxF(), width, height)
            layer = None
        else:
            return QImage()
        image = QImage(size, QImage.Format_RGB32)
        image.fill(Qt.white)
        with QPainter(image) as painter:
            if layer is None:
                renderer.render(painter)
            else:
                painter.drawImage(0, 0, layer)
        return image
    except (ImportError, RuntimeError, ValueError, OverflowError, OSError, SyntaxError):
        return QImage()
