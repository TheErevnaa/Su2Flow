"""Verified plot documents in the original Images gallery."""
from collections import OrderedDict
from contextvars import ContextVar
from dataclasses import dataclass
from dataclasses import replace
from functools import wraps
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from . import desktop_scene_media as media


@dataclass(frozen=True)
class Document:
    path: Path
    page: int | None = None
    digest: bytes | None = None

    def read(self):
        from su2flow_ui.services.results.media_service import MediaService
        folder=MediaService.mediaRoot()
        if not folder or self.path.parent!=folder or folder.is_symlink():
            raise ValueError('The active project changed. Refresh Images.')
        payload, digest = media.document_bytes(self.path)
        if self.digest is not None and self.digest != digest:
            raise ValueError('The PDF changed. Refresh Images and select the page again.')
        return payload, digest


def _source(item):
    return getattr(item, '_su2_document', None) or Document(item.path)


_paint_snapshot = ContextVar('su2_gallery_paint', default=None)
_paint_pictures = ContextVar('su2_gallery_pictures', default=None)


def postponed():
    """One new field picture for each painting of the gallery. The others follow in the next paintings, so the window answers."""
    state = _paint_pictures.get()
    if state is None:                       # not a gallery painting
        return False
    if state['drawn']:
        state['waiting'] = True
        return True
    state['drawn'] = True
    return False


def _preview_bytes(src):
    snapshot = _paint_snapshot.get()
    if snapshot is None or src.page is None:
        return src.read()
    key = (src.path, src.digest)
    if key not in snapshot:
        snapshot.clear()
        snapshot[key] = src.read()
    return snapshot[key]


def _install_paint(view):
    original = view.paintEvent

    @wraps(original)
    def paint(widget, event):
        # Qt clips drawing, but the classic loop still requests every thumbnail.
        cards = widget._cards
        region = event.region()
        visible = [(key, rect) for key, rect in cards
                   if region.intersects(rect.adjusted(-2, -2, 2, 2))]
        token = _paint_snapshot.set({})
        state = dict(drawn=False, waiting=False)
        pictures = _paint_pictures.set(state)
        try:
            widget._cards = visible
            return original(widget, event)
        finally:
            if widget._cards is visible:  # Never undo a relayout during painting.
                widget._cards = cards
            _paint_snapshot.reset(token)
            _paint_pictures.reset(pictures)
            if state['waiting']:
                from PySide6.QtCore import QTimer
                QTimer.singleShot(10, widget, widget.update)

    view.paintEvent = paint


def _page_count(payload):
    """Only called on the bounded, digest-verified bytes of a local export."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtPdf import QPdfDocument
    stream = QBuffer()
    stream.setData(payload)
    if not stream.open(QIODevice.ReadOnly):
        return 0
    doc = QPdfDocument()
    try:
        doc.load(stream)
        return doc.pageCount() if doc.status() == QPdfDocument.Status.Ready else 0
    finally:
        doc.close()
        stream.close()


def _extract_page(payload, page):
    from io import BytesIO
    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import PyPdfError
    try:
        reader = PdfReader(BytesIO(payload))
        if type(page) is not int or not 0 <= page < len(reader.pages):
            raise ValueError('Choose an available PDF page.')
        writer = PdfWriter()
        try:
            writer.add_page(reader.pages[page])
            stream = BytesIO()
            writer.write(stream)
            return stream.getvalue()
        finally:
            writer.close()
    except PyPdfError as exc:
        raise ValueError('Could not extract the selected PDF page.') from exc


def contains_document(source):
    return (any(isinstance(s,Document) for s in source) if isinstance(source,(list,tuple))
            else isinstance(source,Document))


def _pil(image):
    from PIL import Image
    from PySide6.QtGui import QImage
    rgba=image.convertToFormat(QImage.Format_RGBA8888)
    return Image.frombytes('RGBA',(rgba.width(),rgba.height()),bytes(rgba.constBits()))


def _check_outputs(out, sources, spec):
    # The classic ZIP writer deletes its intermediate page files. Check those
    # names too, including the extension and numbering the writer applies.
    paths = [out]
    if len(sources) > 1 and not spec.multiPagePdf:
        paths = [out.with_name(f'{out.stem}_{i+1}{out.suffix}') for i in range(len(sources))]
    if spec.zip:
        paths.append(out.with_suffix('.zip'))
    for source in sources:
        if isinstance(source, Document):
            path = source.path
        elif isinstance(source, (str, Path)):
            path = Path(source)
        else:
            continue
        for target in paths:
            if target.resolve() == path.resolve() or (target.exists() and target.samefile(path)):
                raise ValueError('Choose a different name to preserve the original plot.')


def export(original,spec,src,*,combined_page=False):
    from su2flow_ui.base.render import image_export
    from .vector_preview import render
    multiple=isinstance(src,(list,tuple))
    sources=src if multiple else [src]
    fmt=spec.fmt.lower().lstrip('.')
    out=image_export._suffixed(Path(spec.path),fmt)
    _check_outputs(out,sources,spec)
    target=out.with_suffix('.zip') if spec.zip else out
    if (not multiple and (not combined_page or src.page is not None) and not spec.multiPagePdf and src.path.suffix.lower()=='.'+fmt
            and spec.crop=='none' and spec.colouring=='colour' and not spec.title
            and not spec.removeWhite and not spec.ruler and not spec.background and not spec.transparent):
        payload,_=src.read()
        if src.page is not None:
            payload = _extract_page(payload, src.page)
        target.parent.mkdir(parents=True,exist_ok=True)
        with image_export.atomic_path(target) as temp:
            if spec.zip:
                with ZipFile(temp,'w',ZIP_DEFLATED) as bundle:
                    bundle.writestr(out.name,payload)
            else:
                Path(temp).write_bytes(payload)
        label = 'the original vector document' if src.page is None else f'PDF page {src.page+1}'
        warnings = [f'Copied {label} at its saved page size. Pixel sizing applies to raster output.']
        if src.page is not None and not spec.zip and not combined_page and not media._fingerprint(target,remember=True):
            warnings.append('The extracted page was saved but could not be indexed in Images.')
        return image_export.ExportResult(paths=[str(target)],backend='vector-copy',
            warnings=warnings,
            zipPath=str(target) if spec.zip else '',afterAction=spec.afterExport,
            afterTarget=str(target.parent if spec.afterExport=='folder' else target))
    width,height=image_export.targetSize(spec)
    converted=[]
    for doc in sources:
        if not isinstance(doc,Document):
            converted.append(doc)
            continue
        payload,_=doc.read()
        image=render(payload,doc.path.suffix.lower(),width,height,page=0 if doc.page is None else doc.page)
        if image.isNull():
            raise ValueError('Cannot render this saved plot. Duplicate it to keep the original document.')
        converted.append(_pil(image))
    result=original(spec,converted if multiple else converted[0])
    result.warnings.append('Rendered the saved vector page as pixels with a maximum source size of 2048 px per side.')
    if (fmt in ('svg','pdf') and not combined_page and not spec.multiPagePdf and not result.zipPath
            and result.backend=='raster-fallback' and len(result.paths)==1):
        path=Path(result.paths[0])
        if not media._fingerprint(path,remember=True):
            result.warnings.append('The converted document was saved but could not be indexed in Images.')
    return result


def _install_crop(images):
    from su2flow_ui.base.render import image_export
    build, process = images.buildSpec, image_export.processImage

    @wraps(build)
    def spec_for_page(s, *args, **kwargs):
        spec = build(s, *args, **kwargs)
        if s.crop == 'custom':
            spec.extra['su2flowCropFraction'] = tuple(images.cropFraction(s))
        return spec

    @wraps(process)
    def process_page(img, spec, mag=1, warnings=None):
        fractions = spec.extra.get('su2flowCropFraction')
        if spec.crop == 'region' and fractions is not None:
            # Multi-page batches share a spec, but pages can differ in both
            # dimensions. The actual image already includes magnification.
            region = tuple(round(f * n) for f, n in zip(fractions, img.size * 2))
            if region[0] >= region[2] or region[1] >= region[3]:
                raise ValueError('The selected crop is smaller than one pixel on this page.')
            spec = replace(spec, cropRegion=region)
            mag = 1
        return process(img, spec, mag, warnings)

    images.buildSpec = spec_for_page
    image_export.processImage = process_page

    frame = images.ExportPreview._frame

    def page_frame(panel):
        item = panel._item
        if item is None or item.kind != images.KIND_FILE:
            return frame(panel)
        image = images.thumbnailFor(item)
        if image is None or image.isNull():
            return frame(panel)
        view = panel._view
        try:
            panel._view = (image.width(), image.height())
            return frame(panel)
        finally:
            panel._view = view

    images.ExportPreview._frame = page_frame


def install(images):
    from su2flow_ui.services.results.media_service import MediaService
    _install_crop(images)
    _install_paint(images.GalleryView)
    provider=images.WorkspaceImageProvider
    entries=MediaService.entries
    listing,source=provider.items,provider.source
    thumb,content=images.thumbnailFor,images.contentFractionFor
    duplicate=images.ImagesPage._duplicateLocal
    collecting=ContextVar('gallery_documents',default=None)
    cache=OrderedDict()
    page_counts=OrderedDict()
    finish=images.ImagesPage._finish

    @wraps(finish)
    def index_pdf(page,summary,folder,settings):
        # Include the stepped scene path which writes its own PDF outside image_export.
        if getattr(summary.get('spec'),'multiPagePdf',False):
            for path in map(Path,summary['paths']):
                if path.suffix.lower()=='.pdf' and not media._fingerprint(path,remember=True):
                    summary['warnings'].append('PDF saved but unavailable for gallery preview (32 MiB limit).')
        return finish(page,summary,folder,settings)

    def inventory(service,*args,**kwargs):
        # Reuse the classic provider's directory scan without changing the
        # media API or passing document paths to its image-only reader.
        result=entries(service,*args,**kwargs)
        found=collecting.get()
        if found is not None:
            for entry in result:
                if entry.valid and media._DOCUMENTS.get(entry.path.suffix.lower())==entry.kind:
                    found[entry.uid]=entry
        return result

    def items(self):
        found={}
        token=collecting.set(found)
        try:
            cards=listing(self)
        finally:
            collecting.reset(token)
        for entry in found.values():
            if entry.path.suffix.lower()=='.pdf':
                try:
                    payload,digest=Document(entry.path).read()
                    if digest not in page_counts:
                        page_counts[digest]=_page_count(payload)
                        if len(page_counts)>256:
                            page_counts.popitem(last=False)
                    count=page_counts[digest]
                except (OSError,ValueError,RuntimeError,ImportError):
                    continue
                if count>1:
                    for index in range(count):
                        card=images.ImageItem(f'file:{entry.uid}:pdf:{digest.hex()}:{index+1}',
                            f'Page {index+1} of {count} · {entry.name}',
                            f'PDF · {entry.size//1024} kB · Duplicate copies all pages',
                            'Saved files',images.KIND_FILE,path=entry.path,ref=entry)
                        card._su2_document=Document(entry.path,index,digest)
                        cards.append(card)
                    continue
                if not count:
                    continue
            cards.append(images.ImageItem('file:'+str(entry.uid),entry.name,
                f'{entry.path.suffix[1:].upper()} · {entry.size//1024} kB',
                'Saved files',images.KIND_FILE,path=entry.path,ref=entry))
        return cards

    def document(item):
        return (item is not None and item.kind==images.KIND_FILE and item.path is not None
                and getattr(item.ref,'kind',None) in media._DOCUMENT_FORMATS)

    def picture(item):
        from .vector_preview import render
        try:
            src=_source(item)
            payload,digest=_preview_bytes(src)
        except (ValueError,OSError):
            return None
        key=(item.path.suffix.lower(),digest,src.page)
        if key not in cache:
            cache[key]=render(payload,key[0],480,320,page=0 if src.page is None else src.page)
            if len(cache)>32:
                cache.popitem(last=False)
        cache.move_to_end(key)
        return None if cache[key].isNull() else cache[key]

    def thumbnail(item):
        if not document(item):
            return thumb(item)
        image=picture(item)
        return images._placeholder(item) if image is None else image

    def fraction(item):
        if not document(item):
            return content(item)
        from su2flow_ui.base.render import image_post
        image=picture(item)
        if image is None:
            return images.CONTENT_FRACTION
        box=image_post.content_bbox(_pil(image),None,8)
        return tuple(v/n for v,n in zip(box,(image.width(),image.height())*2)) if box else (0,0,1,1)

    def copy(page,itemId):
        item=page.model.item(itemId)
        if not document(item):
            return duplicate(page,itemId)
        try:
            src=_source(item)
            payload,_=src.read()
            target=images.resolveCollision(item.path.with_name(item.path.stem+'-copy'+item.path.suffix),'number')
            with target.open('xb') as stream:
                stream.write(payload)
            page.duplicateRequested.emit(itemId)
            MediaService().announce(target)
            page._status(f'Saved {target.name} as a copy.' if src.page is None else
                         f'Saved all pages as {target.name}.')
        except (OSError,ValueError) as exc:
            page._status(f'Could not copy {item.name}: {exc}')

    MediaService.entries=inventory
    provider.items=items
    provider.source=lambda self,item: _source(item) if document(item) else source(self,item)
    images.ImagesPage._finish=index_pdf
    images.thumbnailFor=thumbnail
    images.contentFractionFor=fraction
    images.ImagesPage._duplicateLocal=copy
    from . import gallery_batch
    gallery_batch.install(images)
