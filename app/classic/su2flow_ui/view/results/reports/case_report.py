#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP-29 / D-5: writers for the case report document.

Three outputs from one ``ReportDocument`` (see services/case_report_data.py):

* PDF  -- QTextDocument printed through QPrinter (Qt's own printer);
* DOCX -- python-docx (requirements line: ``python-docx``);
* Markdown -- ONE ``.md`` file, every image embedded as a ``data:image/png``
  URI.  No HTML output and no separate image folder are offered (D-5).

Images are always re-encoded to PNG bytes in memory, so a JPEG source still
embeds as a valid PNG and a missing/corrupt image is a loud ``ValueError``
rather than a silently empty figure.
"""
from __future__ import annotations

import base64
import html
import io
import os

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMarginsF, QRectF, Qt, QUrl
from PySide6.QtGui import (QAbstractTextDocumentLayout, QFont, QFontDatabase, QFontMetricsF, QImage, QPageLayout, QPageSize, QPainter,
                           QPalette, QTextDocument, QTextTable)
from PySide6.QtPrintSupport import QPrinter

FORMATS = ('pdf', 'docx', 'md')
PAPERS = {'A4': QPageSize.PageSizeId.A4, 'Letter': QPageSize.PageSizeId.Letter}


def pngBytes(path):
    """Load an image file and return it as PNG bytes (ValueError if unreadable)."""
    image = QImage(str(path))
    if image.isNull():
        raise ValueError(f'cannot read image: {path}')
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, 'PNG')
    buf.close()
    return bytes(ba)


def _numbered(doc):
    for i, sec in enumerate(doc.sections, 1):
        yield i, sec


# ------------------------------------------------------------------- Markdown

def _md_cell(text):
    return str(text).replace('|', '\\|').replace('\n', ' ')


def writeMarkdown(doc, path):
    out = [f'# {doc.title}', '', doc.subtitle, '']
    if doc.notes:
        out += [doc.notes, '']
    for n, sec in _numbered(doc):
        out += [f'## {n}. {sec.title}', '']
        for b in sec.blocks:
            if b.kind == 'p':
                out += [b.text, '']
            elif b.kind == 'pre':
                out += ['```', b.text, '```', '']
            elif b.kind == 'table':
                t = b.table
                out.append('| ' + ' | '.join(_md_cell(h) for h in t.headers) + ' |')
                out.append('|' + '---|' * len(t.headers))
                for r in t.rows:
                    out.append('| ' + ' | '.join(_md_cell(c) for c in r) + ' |')
                out.append('')
            elif b.kind == 'image':
                data = base64.b64encode(_pngOf(b.image)).decode('ascii')
                out += [f'![{_md_cell(b.image.caption)}](data:image/png;base64,{data})', '',
                        f'*{b.image.caption}*', '']
    from su2flow_ui.core_utils.atomic_io import atomic_path
    with atomic_path(path) as _tmp, open(_tmp, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('\n'.join(out))
    return path


# ----------------------------------------------------------------------- DOCX

def writeDocx(doc, path):
    import docx
    from docx.oxml import OxmlElement
    from docx.shared import Inches

    d = docx.Document()
    d.add_heading(doc.title, 0)
    d.add_paragraph(doc.subtitle)
    if doc.notes:
        d.add_paragraph(doc.notes)
    for n, sec in _numbered(doc):
        d.add_heading(f'{n}. {sec.title}', 1)
        for b in sec.blocks:
            if b.kind == 'p':
                d.add_paragraph(b.text)
            elif b.kind == 'pre':
                p = d.add_paragraph()
                run = p.add_run(b.text)
                run.font.name = 'Courier New'
            elif b.kind == 'table':
                t = b.table
                ncol = max(1, len(t.headers))
                table = d.add_table(rows=1, cols=ncol)
                table.style = 'Table Grid'
                for i, h in enumerate(t.headers):
                    table.rows[0].cells[i].text = str(h)
                    table.rows[0].cells[i].paragraphs[0].paragraph_format.keep_with_next = True
                for r in t.rows:
                    cells = table.add_row().cells
                    for i in range(ncol):
                        cells[i].text = str(r[i]) if i < len(r) else ''
                for row in table.rows:      # Word moves a row that does not fit to the next page
                    row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
            elif b.kind == 'image':
                d.add_picture(io.BytesIO(_pngOf(b.image)), width=Inches(5.5))
                d.paragraphs[-1].paragraph_format.keep_with_next = True
                d.add_paragraph(b.image.caption)
    d.save(str(path))
    return path


# ------------------------------------------------------------------------ PDF

def _html(doc, qdoc):
    e = html.escape
    h = ['<html><body style="font-family:Arial;font-size:10pt">',
         f'<h1>{e(doc.title)}</h1><p>{e(doc.subtitle)}</p>']
    if doc.notes:
        h.append(f'<p>{e(doc.notes)}</p>')
    nimg = 0
    for n, sec in _numbered(doc):
        h.append(f'<h2>{n}. {e(sec.title)}</h2>')
        for b in sec.blocks:
            if b.kind == 'p':
                h.append(f'<p>{e(b.text)}</p>')
            elif b.kind == 'pre':
                h.append(f'<pre style="white-space:pre-wrap">{e(b.text)}</pre>')    # long lines go on in the next line
            elif b.kind == 'table':
                t = b.table
                # One line between cells. The SU2 name of a setting is small beside its plain name.
                small = [x == 'Option' for x in t.headers]
                h.append('<table border="1" cellspacing="0" cellpadding="3" width="100%" '
                         'style="border-collapse: collapse"><tr>'
                         + ''.join(f'<th align="left">{e(str(x))}</th>' for x in t.headers) + '</tr>')
                for r in t.rows:
                    h.append('<tr>' + ''.join(f'<td><small>{e(str(x))}</small></td>' if i < len(small) and small[i]
                                              else f'<td>{e(str(x))}</td>' for i, x in enumerate(r)) + '</tr>')
                h.append('</table>')
            elif b.kind == 'image':
                nimg += 1
                image = QImage()
                image.loadFromData(_pngOf(b.image), 'PNG')
                name = f'su2flow-report-image-{nimg}'
                qdoc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), image)
                width = min(450, image.width())
                h.append(f'<p><img src="{name}" width="{width}"><br><i>{e(b.image.caption)}</i></p>')
    h.append('</body></html>')
    return ''.join(h)


_FALLBACK_FONTS = (
    'C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/segoeui.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/Library/Fonts/Arial.ttf')


def _ensureFonts():
    """The Qt 'offscreen' platform on Windows has no fonts, and a PDF made
    without any font has no text at all.  Register a system font file then."""
    if QFontDatabase.families():
        return
    for f in _FALLBACK_FONTS:
        if os.path.isfile(f) and QFontDatabase.addApplicationFont(f) >= 0:
            return


def _bands(qdoc):
    """What stays whole on a page, from top to bottom: (top, bottom, stays with the next one, lines inside, short text).
    A table row, a picture with its caption, a short paragraph or one line of a long text."""
    layout, out = qdoc.documentLayout(), []

    def lines(block):
        at, text = layout.blockBoundingRect(block).topLeft(), block.layout()
        rects = [text.lineAt(i).rect().translated(at) for i in range(text.lineCount())]
        return [(r.top(), r.bottom()) for r in rects]

    def frame(parent):
        it = parent.begin()
        while not it.atEnd():
            child = it.currentFrame()
            if isinstance(child, QTextTable):
                if out and out[-1][4]:      # the short text above a table introduces it
                    out[-1] = (*out[-1][:2], True, *out[-1][3:])
                for row in range(child.rows()):
                    found = []
                    for column in range(child.columns()):
                        cell = child.cellAt(row, column).begin()
                        while not cell.atEnd():
                            found += lines(cell.currentBlock())
                            cell += 1
                    if found:
                        out.append((min(t for t, _ in found), max(b for _, b in found), row == 0 and child.rows() > 1, found, False))
            elif child is not None:
                frame(child)
            else:
                block = it.currentBlock()
                found = lines(block)
                heading = block.blockFormat().headingLevel() > 0
                if heading or 0 < len(found) <= 3:
                    out.append((found[0][0], found[-1][1], heading, found, True))
                else:
                    out.extend((t, b, False, [(t, b)], False) for t, b in found)
            it += 1
    frame(qdoc.rootFrame())
    return out


def _cuts(bands, height):
    """The y positions where a new page starts. Only what is taller than a page is cut, between two of its lines."""
    groups = []
    for band in bands:
        if groups and groups[-1][-1][2] and band[1]-groups[-1][0][0] <= height:
            groups[-1].append(band)
        else:
            groups.append([band])
    cuts, start, last = [], 0.0, 0.0
    for group in groups:
        top, bottom = group[0][0], max(b[1] for b in group)
        between = max((last+top)/2, start)
        if bottom-start > height and start < between and bottom-between <= height:
            start = between
            cuts.append(start)
        while bottom-start > height:            # taller than a page
            spans = [line for b in group for line in b[3]]
            ends = [e for _, e in spans if start < e <= start+height and not any(t < e < b for t, b in spans)]
            start = max(ends, default=between if start < between <= start+height else start+height)
            cuts.append(start)
        last = bottom
    return cuts


def _paint(qdoc, printer):
    """QTextDocument.print_ with its 20 mm margins and page numbers, but the pages end between rows and paragraphs.

    print_ cuts a row with several lines and leaves a heading alone at the end of a page."""
    layout = qdoc.documentLayout()
    layout.setPaintDevice(printer)
    page = QRectF(printer.pageRect(QPrinter.Unit.DevicePixel))
    dpi = printer.logicalDpiY()
    margin = 2/2.54*dpi
    qdoc.setDocumentMargin(0)
    qdoc.setTextWidth(page.width()-2*margin)
    height = page.height()-2*margin
    starts = [0.0, *_cuts(_bands(qdoc), height)]
    ends = [*starts[1:], max(layout.documentSize().height(), starts[-1]+1)]
    painter = QPainter()
    if not painter.begin(printer):
        raise OSError(f'The PDF could not be written: {printer.outputFileName()}')
    try:
        for number, (top, bottom) in enumerate(zip(starts, ends), 1):
            if number > 1:
                printer.newPage()
            view = QRectF(0, top, page.width()-2*margin, min(bottom-top, height))
            context = QAbstractTextDocumentLayout.PaintContext()
            context.palette.setColor(QPalette.ColorRole.Text, Qt.GlobalColor.black)
            context.clip = view
            painter.save()
            painter.translate(margin, margin-top)
            painter.setClipRect(view)
            layout.draw(painter, context)
            painter.restore()
            font = QFont(qdoc.defaultFont())
            painter.setFont(font)
            metrics, text = QFontMetricsF(font, printer), str(number)
            painter.drawText(round(page.width()-margin-metrics.horizontalAdvance(text)),
                             round(page.height()-margin+metrics.ascent()+5*dpi/72), text)
    finally:
        painter.end()


def writePdf(doc, path, paper='A4'):
    """Written beside ``path`` and then swapped onto it: Qt does not tell that a locked file was not written."""
    from su2flow_ui.core_utils.atomic_io import atomic_path
    _ensureFonts()
    with atomic_path(path) as part:
        _printPdf(doc, part, paper)
        if not os.path.getsize(part):
            raise OSError(f'The PDF could not be written: {path}')
    return path


def _printPdf(doc, path, paper):
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(path))
    printer.setPageLayout(QPageLayout(QPageSize(PAPERS.get(paper, PAPERS['A4'])),
                                      QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0),    # _paint keeps 20 mm
                                      QPageLayout.Unit.Millimeter))
    qdoc = QTextDocument()
    qdoc.setHtml(_html(doc, qdoc))
    _paint(qdoc, printer)


def writeReport(doc, fmt, path, paper='A4'):
    """Write ``doc`` as ``fmt`` ('pdf' | 'docx' | 'md') to ``path``."""
    fmt = fmt.lower()
    if fmt == 'pdf':
        return writePdf(doc, path, paper)
    if fmt == 'docx':
        return writeDocx(doc, path)
    if fmt in ('md', 'markdown'):
        return writeMarkdown(doc, path)
    raise ValueError(f'unsupported report format: {fmt}')


def previewHtml(doc, qdoc):
    """The same rich text the PDF prints, for the Preview dialog.  Images are
    registered as resources of ``qdoc`` (a QTextDocument, e.g. a QTextBrowser's)."""
    return _html(doc, qdoc)


def _pngOf(image):
    """The picture's PNG bytes: drawn for the report (``data``) or read from its file."""
    return image.data or pngBytes(image.path)
