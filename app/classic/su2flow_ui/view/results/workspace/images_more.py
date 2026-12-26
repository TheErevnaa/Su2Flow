"""Images page: the kind of a card for Select, and pictures for graphics that were never shown."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

logger = logging.getLogger(__name__)

DRAWING: set = set()        # item ids whose picture is being drawn now


def kindOf(item) -> str:
    """'su2point' / 'su2cell' for the SU2 fields, else the item's own kind."""
    if item.id.startswith('su2:point:'):
        return 'su2point'
    if item.id.startswith('su2:cell:'):
        return 'su2cell'
    return item.kind


def undrawn(page) -> list:
    """The graphics a person made that have no picture yet, where the page can draw them."""
    from su2flow_ui.view.results.workspace import images_page as images, saved_thumbs
    if not hasattr(getattr(page, '_provider', None), 'prepare'):
        return []
    return [i for i in page.model.items()
            if kindOf(i) == images.KIND_GFX and saved_thumbs.loadThumb(i.id) is None
            and (i.id not in images._THUMBS or i.id in images._EMPTY)]


def drawButton(page) -> QPushButton:
    button = QPushButton(page.tr('Draw pictures'))
    button.setObjectName('results.images.draw')
    button.setToolTip(page.tr('Draw the graphics that were never shown, one after another'))
    button.clicked.connect(lambda _c=False: draw(page))
    button.hide()
    return button


def syncDrawButton(page) -> None:
    button = getattr(page, 'drawButton', None)
    if button is not None:
        button.setVisible(bool(undrawn(page)))
        button.setEnabled(not DRAWING)


def _shown(page, itemId) -> None:
    from su2flow_ui.view.results.workspace import images_page as images
    images.dropThumbnails(itemId)
    page.gallery.update()


def drawCount(page) -> int:
    """Start drawing; the number of pictures that are being drawn."""
    count = len(undrawn(page))
    draw(page)
    return count


def draw(page):
    """Show each graphic without a picture, keep its picture, and put the view back."""
    from su2flow_ui.view.results.workspace import image_recipes as IR
    from su2flow_ui.view.results.workspace import images_page as images, saved_thumbs
    items = undrawn(page)
    if not items or DRAWING or page._exporting:
        return None
    DRAWING.update(i.id for i in items)
    for item in items:
        _shown(page, item.id)
    provider, failed = page._provider, []

    async def run():
        page._setBusy(True, page.tr('Drawing {0} pictures...').format(len(items)))
        try:
            for item in items:
                try:
                    provider.prepare(item)
                    if hasattr(provider, 'settle'):
                        await provider.settle()
                    picture = saved_thumbs.grabRenderWindow(provider._renderWindow())
                    if picture is None:
                        raise RuntimeError('the view could not be read')
                    saved_thumbs.storeThumb(item.id, picture, state=images._graphicState(item))
                    DRAWING.discard(item.id)
                    _shown(page, item.id)
                    if saved_thumbs.loadThumb(item.id) is None:     # no project folder: kept in memory
                        images._THUMBS[item.id] = picture.scaled(
                            saved_thumbs.PICTURE_SIZE, Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
                        images._EMPTY.discard(item.id)
                except Exception:       # noqa: BLE001 - the others are still drawn
                    logger.exception('images: no picture of %s', item.name)
                    failed.append(item.name)
                    DRAWING.discard(item.id)
                    _shown(page, item.id)
        finally:
            DRAWING.difference_update(i.id for i in items)
            try:
                if hasattr(provider, 'finishExport'):
                    provider.finishExport()
            finally:
                page._setBusy(False)
                syncDrawButton(page)
                page._status(page.tr('No picture could be drawn of: {0}').format(', '.join(failed)) if failed
                             else page.tr('Pictures drawn.'))

    return IR.runAsync(run(), lambda _v: None, lambda exc: page._status(page.tr('Drawing stopped: {0}').format(exc)))
