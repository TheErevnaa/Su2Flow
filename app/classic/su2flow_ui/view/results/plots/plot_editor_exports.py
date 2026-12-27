# -*- coding: utf-8 -*-
"""The Plots editor's file exports, one code path for the window and the API
(D-PLOT, 2026-11-18).

* FF-0448 -- the plotted data as CSV or tab-separated text (.txt): the Export
  CSV button's save dialog offers both file types; the writer is the API's
  (``_plot_frames.write_frame``, the old Export Plot dialog's csv / txt branch).
* FF-0449 -- the plot image to a path the user picks (``Export image...``), in
  the format, size and style of the "8 · Image export" block
  (``PlotEditor.exportImage``, the writer Add to Images page uses).
* FF-0474 -- every write catches OSError and says the reason on the status line.

The window's slots run the ``workspace.plot_editor.export_data`` /
``.export_image`` operations when the editor is the
attached one (``plots_page._editorCommands``); every operation and every slot
ends in ``exportData`` / ``exportImageTo`` below.
"""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QPushButton

from su2flow_ui.core_utils.file_names import KNOWN, withEnding

logger = logging.getLogger(__name__)

#: data format -> the file suffixes it takes ('' = any)
DATA_SUFFIXES = {'csv': ('.csv',), 'txt': ('.txt',)}
#: save-dialog filter -> data format (Export CSV)
DATA_FILTERS = (('CSV (*.csv)', 'csv'), ('Text, tab-separated (*.txt)', 'txt'))
IMAGE_FILTERS = {'png': 'PNG image (*.png)', 'svg': 'SVG image (*.svg)', 'pdf': 'PDF document (*.pdf)'}
EXPORT_IMAGE_BUTTON = 'results.plots.exportImage'


class NothingPlotted(ValueError):
    """The editor holds no plotted data (the status line says "Plot first.")."""


def _frame(editor):
    frame = editor.currentData()
    if frame is None or frame.empty:
        editor._status.setText(editor.tr('Plot first.'))
        raise NothingPlotted(editor.tr('Plot first.'))
    return frame


def _notWritten(editor, path, exc) -> None:
    editor._status.setText(editor.tr('Not written: {0} ({1})').format(
        str(path), getattr(exc, 'strerror', None) or str(exc)))


def _withUnits(frame):
    """A copy of the plotted data whose column heads carry the units, as the chart axes do."""
    import re

    from su2flow_ui.base.plot.plot_labels import xTitle
    from su2flow_ui.view.results.plots.plot_p4_panels import _head
    shown = frame.attrs.get('shownUnits') or {}
    name = str(frame.index.name or '')
    unit = re.search(r' (\[[^\]]*\])$', xTitle(name))
    out = frame.copy(deep=False)
    out.attrs = dict(frame.attrs)
    out.columns = [_head(str(c), shown.get(str(c))) for c in frame.columns]
    if name:
        out.index = frame.index.rename(name if '[' in name else f'{name} {unit[1]}' if unit else _head(name))
    return out


def exportData(editor, path, fmt: str = 'csv') -> str:
    """Write the plotted data to ``path``: ``csv`` or ``txt``
    (tab-separated). Sets the status line.
    Raises NothingPlotted, ValueError (unknown format) or OSError (not written;
    the status line says why)."""
    from su2flow_ui.services.results_api import _plot_frames
    if fmt not in DATA_SUFFIXES:
        raise ValueError(f'unknown data format {fmt!r}')
    frame = _withUnits(_frame(editor))
    path = str(path)
    try:
        _plot_frames.write_frame(frame, path, fmt)
    except OSError as exc:
        logger.warning('plot data not written to %s: %s', path, exc)
        _notWritten(editor, path, exc)
        raise
    editor._status.setText(editor.tr('Wrote {0}').format(path))
    return path


def exportImageTo(editor, path) -> str:
    """Write the plot image to ``path`` in the export block's format (the
    writer of Add to Images page). Sets the status line; returns the path
    written. Raises NothingPlotted or OSError (status line says why)."""
    _frame(editor)
    try:
        result = editor.exportImage(path)
    except OSError as exc:
        logger.warning('plot image not written to %s: %s', path, exc)
        _notWritten(editor, path, exc)
        raise
    written = str(result.paths[0]) if result.paths else str(path)
    editor._status.setText(editor.tr('Wrote {0}').format(written)
                           + ''.join(' ' + w for w in (result.warnings or [])))
    return written


# ----------------------------------------------------------------------------- the window
def _routed(editor) -> bool:
    from su2flow_ui.view.results.plots import plots_page
    return plots_page._editorCommands(editor)


def _run(opId, params):
    from su2flow_ui.view.results.plots import plots_page
    return plots_page._runPlotEditor(opId, params)


def _local(editor, fn, *args):
    try:
        return fn(editor, *args)
    except (NothingPlotted, OSError):
        return None            # the status line says why
    except Exception as exc:   # noqa: BLE001 - a refusal reaches the status line, not the event loop
        logger.warning('plot export failed', exc_info=True)
        editor._status.setText(str(exc))
        return None


def _baseName(editor) -> str:
    from su2flow_ui.base.plot import plot_builder
    return plot_builder.foName(editor._plotTitle())


def exportCsvClicked(editor) -> None:
    """Export CSV: the save dialog offers CSV and tab-separated text."""
    try:
        _frame(editor)
    except NothingPlotted:
        return
    filters = ';;'.join(f for f, _ in DATA_FILTERS)
    path, chosen = QFileDialog.getSaveFileName(editor, editor.tr('Export data'),
                                               _startAt(editor, '.csv'), filters)
    if not path:
        return
    suffix = Path(path).suffix.lower()
    fmt = next((v for f, v in DATA_FILTERS if f == chosen), 'csv')
    if suffix in ('.csv', '.txt'):
        fmt = suffix[1:]
    else:
        if suffix in KNOWN:
            editor._status.setText(editor.tr('Name the file .csv or .txt.'))
            return
        path = str(withEnding(path, '.' + fmt))
    if _routed(editor):
        _run('workspace.plot_editor.export_data', {'path': str(Path(path).resolve()), 'fmt': fmt})
    else:
        _local(editor, exportData, path, fmt)


def exportImageClicked(editor) -> None:
    """Export image...: the plot image to a path the user picks (FF-0449)."""
    try:
        _frame(editor)
    except NothingPlotted:
        return
    fmt = editor._format.currentData() or 'png'
    path, _ = QFileDialog.getSaveFileName(editor, editor.tr('Export image'), _startAt(editor, f'.{fmt}'),
                                          IMAGE_FILTERS.get(fmt, f'(*.{fmt})'))
    if not path:
        return
    path = str(withEnding(path, '.' + fmt))
    if _routed(editor):
        _run('workspace.plot_editor.export_image', {'path': str(Path(path).resolve())})
    else:
        _local(editor, exportImageTo, path)


def installExportImageButton(editor) -> QPushButton:
    """Add "Export image..." beside "Add to Images page" (FF-0449)."""
    from PySide6.QtWidgets import QWidget
    button = QPushButton(editor.tr('Export image…'))
    button.setObjectName(EXPORT_IMAGE_BUTTON)
    button.setToolTip(editor.tr('Write the plot image to a file you choose, in the format, size and '
                                'style of 8 · Image export'))
    button.clicked.connect(lambda *_: exportImageClicked(editor))
    actions = editor.findChild(QWidget, 'results.plots.actions')
    save = editor.findChild(QPushButton, 'results.plots.saveImage')
    layout = actions.layout() if actions is not None else None
    if layout is None:
        return button
    index = layout.indexOf(save) if save is not None else -1
    layout.addWidget(button)
    items = getattr(layout, '_items', None)          # WrapRowLayout: put it right after Save image
    if index >= 0 and isinstance(items, list) and items:
        items.insert(index + 1, items.pop())
        layout.invalidate()
    return button


def _startAt(editor, suffix: str = '') -> str:
    """RG-79: the save window opens in the case folder with the plot's name."""
    from su2flow_ui.view.results.plots.plot_editor_layout import caseFolder
    folder, name = caseFolder(), _baseName(editor) + suffix
    return str(Path(folder) / name) if folder else name
