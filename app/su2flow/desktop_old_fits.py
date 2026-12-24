"""Tell the user about fits of an earlier version that used wrong library points, and offer to fit them again."""
import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from .boundary_names import shown
from . import old_fits


def refit(document, row):
    """The import window of the Materials page with the old fluid and interval filled in. The user applies it."""
    window = document.window
    if row['kind'] == 'mixture':
        from .desktop_fluid_materials import MixtureImport
        return MixtureImport(window, document, row['scope'])
    (material, phase, pressure), = row['species']
    if row['kind'] == 'fluid':
        from .desktop_fluid_materials import FluidImport, select
        dialog = FluidImport(window, document, row['scope'], row['model'])
        select(dialog.fluid, (material, phase, pressure))
        gone = tuple(dialog.fluid.currentData()) != (material, phase, pressure)
    else:
        from .desktop_materials import TransportImport
        dialog = TransportImport(window, document, row['scope'], row['model'])
        dialog.fluid.setCurrentText(material)
        gone = dialog.fluid.findText(material, Qt.MatchExactly) < 0
        for i in range(dialog.bars.count()):
            bar = dialog.bars.itemData(i)
            if (bar['phase'], bar['pressure']) == (phase, pressure):
                dialog.bars.setCurrentIndex(i)
                if bar['interval'][0] < row['maximum'] and bar['interval'][1] > row['minimum']:
                    break
    if gone:
        dialog.deleteLater()
        raise ValueError(f'It has no usable values for {material} any more. Enter measured values.')
    dialog.low.setValue(row['minimum'])
    dialog.high.setValue(row['maximum'])
    dialog.tolerance.setValue(100*row['tolerance'])
    return dialog


def _next(document, rows, session):
    """One window after the other, as long as the same configuration is open."""
    if not rows or document.session is not session:
        return
    if document.pending:
        document.window.appendConsole('Apply or revert pending edits, then fit again on the Materials page.\n')
        return
    try:
        dialog = refit(document, rows[0])
    except ValueError as exc:
        document.window.appendConsole(shown(f'Cannot open the material library for {old_fits.describe(rows[0])}. {exc}\n'))
        return _next(document, rows[1:], session)
    document.su2_refit = dialog
    dialog.finished.connect(lambda _: _next(document, rows[1:], session))
    dialog.open()


def tell(document, box=True):
    """Write to the console, and ask in a warning that does not block. Returns the findings."""
    try:
        rows = old_fits.find(document.session.case) if document.loaded else []
    except Exception:  # noqa: BLE001 - a note must never stop an opening
        logging.getLogger(__name__).exception('Could not look for old material fits')
        return []
    if rows:
        text = old_fits.message(rows)
        document.window.appendConsole(text+'\n')
        if box:
            session = document.su2_asked = document.session
            ask = document.su2_old_fits = QMessageBox(QMessageBox.Warning, 'Material values', text+'\n\nFit again now?',
                                                      QMessageBox.Yes | QMessageBox.No, document.window)
            ask.setDefaultButton(QMessageBox.No)
            ask.finished.connect(lambda answer: answer == QMessageBox.Yes and _next(document, rows, session))
            ask.open()
    return rows
