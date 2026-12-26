"""Pop out: the dock of a chart in a window of its own; closing the window puts it back."""
from __future__ import annotations

import logging

from PySide6.QtCore import QEvent, QObject, QRect, QSize
from PySide6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

SIZE = QSize(900, 600)


def startRect(screen: QRect) -> QRect:
    """900 x 600 in the middle of the screen, never larger than it."""
    size = SIZE.boundedTo(screen.size())
    rect = QRect(screen.topLeft(), size)
    rect.moveCenter(screen.center())
    return rect


def popOut(dock) -> None:
    if hasattr(dock, 'toggleView'):
        dock.toggleView(True)
    manager = dock.dockManager() if hasattr(dock, 'dockManager') else None
    if manager is None or dock.isFloating():
        if hasattr(dock, 'setAsCurrentTab'):
            dock.setAsCurrentTab()
        if manager is not None:
            dock.window().raise_()
            dock.window().activateWindow()
        return
    from PySide6QtAds import CDockWidget
    area, features = dock.dockAreaWidget(), dock.features()
    screen = (dock.screen() or QApplication.primaryScreen()).availableGeometry()
    dock.setFeatures(CDockWidget.DockWidgetFeature.DockWidgetClosable
                     | CDockWidget.DockWidgetFeature.DockWidgetMovable
                     | CDockWidget.DockWidgetFeature.DockWidgetFloatable
                     | CDockWidget.DockWidgetFeature.DockWidgetFocusable)
    window = manager.addDockWidgetFloating(dock)
    window.setGeometry(startRect(screen))
    window.show()
    window.raise_()
    _Back(window, manager, dock, area, features)


class _Back(QObject):
    """A close of the floated chart window becomes "back to its tab"."""

    def __init__(self, window, manager, dock, area, features):
        super().__init__(window)
        self._args = manager, dock, area, features
        window.installEventFilter(self)

    def eventFilter(self, window, event):
        if event.type() != QEvent.Type.Close:
            return False
        manager, dock, area, features = self._args
        window.removeEventFilter(self)
        try:
            if dock.dockContainer() is not window.dockContainer():
                return False            # the user has docked it elsewhere
            try:
                manager.addDockWidgetTabToArea(dock, area)
            except RuntimeError:        # its area is gone
                from PySide6QtAds import DockWidgetArea
                manager.addDockWidget(DockWidgetArea.CenterDockWidgetArea, dock)
            dock.setFeatures(features)
            dock.toggleView(True)
        except Exception:       # noqa: BLE001 - the window then closes as before
            logger.exception('chart window: the chart was not put back')
            return False
        event.ignore()
        window.hide()
        return True
