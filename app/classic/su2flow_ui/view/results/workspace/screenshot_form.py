"""The one screenshot form (Scenes > Screenshot): file name, stated size, preview, and the way in from Capture."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import QLabel, QLineEdit

from su2flow_ui.base.render import capture_area

logger = logging.getLogger(__name__)


def windowSize(view) -> tuple:
    return tuple(view._view.renderer().GetRenderWindow().GetSize())


def pictureSize(window, scale=1) -> tuple:
    """The pixels of the picture of a window of ``window`` pixels: its part beside the panels, times ``scale``."""
    part = capture_area.shownPart(window)
    big = (window[0] * scale, window[1] * scale)
    if part is None:
        return big
    return tuple(round(part[i + 2] * n) - round(part[i] * n) for i, n in enumerate(big))


def namedPath(folder, name, suffix):
    """The file the user named, with the ending of the format; None when the box is empty."""
    name = str(name).strip()
    if not name:
        return None
    from su2flow_ui.view.results.graphics.scene_tools import withEnding
    path = Path(withEnding(name, suffix))
    if path.is_absolute():
        return path
    return Path(folder) / path if folder else None


def writeLine(page, path) -> None:
    window = page._baseSize()
    scale, dpi = page._shotScale.value(), page._shotDpi.value()
    if window[0] and window[1]:
        width, height = pictureSize(window, scale)
        text = page.tr('{0} · {1} × {2} px').format(path.as_posix(), width, height)
        if dpi:
            text += page.tr(' · {0:.1f} cm wide at {1} DPI').format(width / dpi * 2.54, dpi)
    else:
        text = page.tr('{0} · the view’s size ×{1}').format(path.as_posix(), scale)
    if page._shotName.text().strip() and path.exists():
        text += page.tr(' · replaces the file of that name')
    page._shotFile.setText(text)


def writeSaved(page, saved) -> None:
    """After saving: the size read from the file."""
    size = QImageReader(str(saved)).size()
    text = page.tr('Saved {0}').format(Path(saved).as_posix())
    if size.isValid():
        text += page.tr(' · {0} × {1} px').format(size.width(), size.height())
    page._shotFile.setText(text)


def addName(page, form) -> None:
    page._shotName = QLineEdit()
    page._shotName.setObjectName('results.shot.name')
    page._shotName.setPlaceholderText(page.tr('next numbered file'))
    page._shotName.textChanged.connect(page._updateShotFile)
    form.addRow(page.tr('File name'), page._shotName)


def addPreview(page, form) -> None:
    page._shotPreview = QLabel('')
    page._shotPreview.setObjectName('results.shot.preview')
    page._shotPreview.setAlignment(Qt.AlignmentFlag.AlignCenter)
    page._shotPreview.hide()
    form.addRow(page._shotPreview)
    for box in (page._shotWhite, page._shotLegend, page._shotAnnotations):
        box.toggled.connect(lambda _on=False: refreshPreview(page))
    _followPanels(page)


def refreshPreview(page) -> None:
    """What the ticks will save, small; nothing when the page is not on screen."""
    if not page.isVisible():
        return
    try:
        view = page._view()
        if view is None:
            return
        from su2flow_ui.view.results.graphics import scene_tools
        pixmap = scene_tools._previewWith(view._view.renderer().GetRenderWindow(), view._sceneManager,
                                          view._view.refresh, page.shotOptions())
    except Exception:       # noqa: BLE001 - a preview never stops the page
        logger.debug('screenshot preview not drawn', exc_info=True)
        return
    if pixmap is not None:
        page._shotPreview.setPixmap(pixmap)
        page._shotPreview.show()


def _followPanels(page) -> None:
    """Write the line again when a panel opens or closes."""
    from su2flow_ui.view.results.graphics import viewport_framing

    def again():
        page._updateShotFile()

    viewport_framing.addClearListener(again)
    page.destroyed.connect(lambda *_a: viewport_framing.removeClearListener(again))


def openShotForm(widget) -> bool:
    """Show Scenes > Screenshot in the main window of ``widget``; False where there is no such page."""
    window = widget.window()
    navigate = getattr(window, 'navigateToMenu', None)
    if navigate is None or not navigate('MENU_RESULTS_SCENES'):
        return False
    from .scenes_page import ScenesPage
    pages = window.findChildren(ScenesPage)
    return bool(pages) and pages[0].showTab('shot')
