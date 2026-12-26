"""Validate VTK GL2PS opacity in freshly generated SU2 viewport PDFs."""

from functools import wraps
from io import BytesIO
from pathlib import Path
import re


def _dependency():
    try:
        import pypdf
    except ImportError as exc:
        raise ValueError(
            "Viewport PDF export needs pypdf. Install SU2Flow's desktop dependencies or choose PNG."
        ) from exc
    return pypdf


def _repair_labels(page):
    """GL2PS 1.4.2 emits '/GS20 gs q ... rg 1 ca' for label paths.

    A missing graphics state and the following nonstroking alpha belong to
    the same label. Apply the alpha inside its saved graphics context.
    """
    from pypdf.generic import DictionaryObject, FloatObject, NameObject

    stream = page.get_contents()
    if stream is None:
        return False
    states = page["/Resources"].get("/ExtGState", {})
    if hasattr(states, "get_object"):
        states = states.get_object()
    operations = stream.operations
    fixed = []
    changed = False
    index = 0
    error = (
        "Unsupported GL2PS label opacity in viewport PDF. Export as PNG instead."
    )
    while index < len(operations):
        args, op = operations[index]
        if op == b"ca":
            raise ValueError(error)
        if op != b"gs" or args[0] in states:
            fixed.append((args, op))
            index += 1
            continue

        if not re.fullmatch(r"/GS[0-9]+", str(args[0])):
            raise ValueError(error)
        block = operations[index + 1 : index + 4]
        if [entry[1] for entry in block] != [b"q", b"rg", b"ca"]:
            raise ValueError(error)
        amount = block[2][0]
        if len(amount) != 1 or not 0 <= float(amount[0]) <= 1:
            raise ValueError(error)
        name = NameObject(f"/SU2Label{index}")
        if name in states:
            raise ValueError(error)
        states[name] = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/ExtGState"),
                NameObject("/ca"): FloatObject(amount[0]),
            }
        )
        fixed.extend(block[:2])
        fixed.append(([name], b"gs"))
        changed = True
        index += 4

    if changed:
        page["/Resources"][NameObject("/ExtGState")] = states
        stream.operations = fixed
        page.replace_contents(stream)
    return changed


def repair(path):
    """Called only on a new file inside the original atomic export context."""
    pypdf = _dependency()
    path = Path(path)
    writer = pypdf.PdfWriter(clone_from=BytesIO(path.read_bytes()))
    metadata = writer.metadata
    if (
        not metadata
        or metadata.producer != "VTK"
        or not str(metadata.creator).startswith("GL2PS ")
        or len(writer.pages) != 1
    ):
        return False
    if not _repair_labels(writer.pages[0]):
        return False
    writer.write(str(path))
    return True


def install():
    import su2_results
    from su2flow_ui.app import app
    from su2flow_ui.base.render import image_export

    original = image_export._writeVector
    if getattr(original, "_su2_print_pdf", False):
        return

    @wraps(original)
    def write(src, spec, path, fmt, framing, result, imgFn, *rest, **named):
        viewport = (
            fmt == "pdf"
            and image_export._isWindow(src)
            and su2_results.active(app.window)
            and src is app.window.renderingView()._view.renderer().GetRenderWindow()
        )
        if viewport and image_export.gl2psAvailable():
            _dependency()
        original(src, spec, path, fmt, framing, result, imgFn, *rest, **named)
        if viewport and result.backend == "gl2ps":
            repair(path)

    write._su2_print_pdf = True
    image_export._writeVector = write
