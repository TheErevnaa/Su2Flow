"""Selection and output accounting for the native Images exporter."""
from pathlib import Path
from math import isfinite

ARCHIVE_LIMIT = 16 * 1024 * 1024


def combine_pdf(staging, files, target):
    """Bind native page outputs in request order, including asynchronous plots."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import PyPdfError

    if not files or len(set(files)) != len(files):
        raise ValueError("Expected distinct PDF page files.")
    writer = PdfWriter()
    try:
        for name in files:
            path = staging / name
            if (path.is_symlink() or path.resolve().parent != staging.resolve() or
                    path.suffix.lower() != ".pdf" or path.name != name):
                raise ValueError("Invalid PDF page path.")
            reader = PdfReader(path)
            if len(reader.pages) != 1:
                raise ValueError("Each exported image must produce one PDF page.")
            page = reader.pages[0]
            resources = page.get("/Resources")
            if resources is not None:
                objects = resources.get_object().get("/XObject")
                if objects is not None:
                    objects = objects.get_object()
                    for key in list(objects):
                        image = objects[key]
                        if image.get("/Subtype") == "/Image" and "/Filter" not in image:
                            objects[key] = image.flate_encode()
            writer.add_page(page)
        target.parent.mkdir(exist_ok=True, parents=True)
        out = target.open("xb")
        try:
            with out:
                writer.write(out)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    except (OSError, PyPdfError) as exc:
        raise ValueError("Could not combine the image pages into a PDF.") from exc
    finally:
        writer.close()


def archive_bytes(folder, files):
    """Pack a completed API batch, retaining its ordered basenames only."""
    import base64
    from hashlib import sha256
    import io
    import zipfile

    root = folder.resolve(strict=True)
    if not files or len(files) != len(set(files)):
        raise ValueError("The archive needs distinct exported files.")
    total = 0
    with io.BytesIO() as buffer:
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name in files:
                path = root / name
                if (not name or "/" in name or "\\" in name or ":" in name or
                        path.is_symlink() or not path.is_file() or path.resolve().parent != root):
                    raise ValueError("An exported image is unavailable in project media.")
                total += path.stat().st_size
                if total > ARCHIVE_LIMIT:
                    raise ValueError("Images were saved. For ZIP over the API, select up to 16 MiB per batch.")
                archive.write(path, arcname=name)
        raw = buffer.getvalue()
    return dict(name=Path(files[0]).with_suffix(".zip").name, total=len(raw),
                sha256=sha256(raw).hexdigest(), data=base64.b64encode(raw).decode("ascii"))


def validate_range(settings):
    if settings.times != 'range':
        return
    values = (settings.tFrom, settings.tTo, settings.tEvery)
    if not all(type(v) in (int, float) and 0 <= v <= 1e9 and isfinite(v) for v in values):
        raise ValueError("Use finite times from 0 to 1 billion seconds.")
    if settings.tFrom > settings.tTo:
        raise ValueError("From must not be later than To.")
    if settings.tEvery <= 0:
        raise ValueError("Every must be a positive interval in seconds.")


def frame_count(page):
    settings = page.form.settings
    if settings.times == 'current':
        return 1
    validate_range(settings)
    # Use the same native selection for accounting and rendering. The UI
    # otherwise treats an empty selection as a current-frame request.
    stamps = page._timeList()
    if not stamps:
        raise ValueError("No recorded frames match these image export times.")
    return len(stamps)


def formats(images):
    return {fmt: kind for kind, choices in images.FORMATS.items() for fmt, _ in choices}


def selection(images, provider, ids, folder, fmt):
    if (not isinstance(ids, list) or not ids or not all(isinstance(key, str) for key in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Select distinct image IDs from the gallery.")
    available = {item.id: item for item in provider.items()}
    items = []
    plots = set()
    for index, key in enumerate(ids):
        item = available.get(key)
        if item is None:
            raise ValueError("Unknown gallery item.")
        if item.kind == images.KIND_FILE:
            path = item.path
            if not path or path.is_symlink() or path.resolve().parent != folder.resolve() or not path.is_file():
                raise ValueError("Select an image saved in the project's media folder.")
        if provider.source(item) is None:
            if images._savedPlotId(item) is None:
                raise ValueError(f"No picture source for {item.name}.")
            if fmt not in images.SAVED_PLOT_FORMATS:
                raise ValueError("Saved plots require PNG, SVG or PDF.")
            plots.add(index)
        items.append(item)
    return items, plots


def ordered_files(images, items, plots, written, generated, steps, folder):
    counts = [steps if item.kind in (images.KIND_GFX, images.KIND_SCENE) else 1 for item in items]
    if len(generated) != len(plots) or len(written) + len(generated) != sum(counts):
        raise ValueError("The image batch did not finish.")
    normal, charts = iter(written), iter(generated)
    files = []
    for index, count in enumerate(counts):
        queue = charts if index in plots else normal
        for _ in range(count):
            path = Path(next(queue))
            if not path.is_file() or path.resolve().parent != folder.resolve():
                raise ValueError("An export is missing from the current project's media folder.")
            files.append(path.name)
    return files
