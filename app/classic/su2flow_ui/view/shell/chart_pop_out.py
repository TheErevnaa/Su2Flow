"""Pop out: the dock of a chart in a window of its own; closing the window puts it back."""
from __future__ import annotations

import logging
import weakref

from PySide6.QtCore import QEvent, QObject, QRect, QSize
from PySide6.QtWidgets import QApplication
from su2flow_ui.view.widgets.screen_of import screenOf

logger = logging.getLogger(__name__)

SIZE = QSize(900, 600)
#: set on a chart's own window: it is not the floated Output, so its close does not minimise Output (F218)
PROPERTY = 'chartWindow'
#: the Output strips. Their pane headers hold the tools of a docked chart, and ADS deletes a header with its
#: last dock, so they are asked to let go before a chart leaves and to arrange again when it is back.
OUTPUT = weakref.WeakSet()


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
    screen = (screenOf(dock) or QApplication.primaryScreen()).availableGeometry()
    dock.setFeatures(CDockWidget.DockWidgetFeature.DockWidgetClosable
                     | CDockWidget.DockWidgetFeature.DockWidgetMovable
                     | CDockWidget.DockWidgetFeature.DockWidgetFloatable
                     | CDockWidget.DockWidgetFeature.DockWidgetFocusable)
    for strip in list(OUTPUT):
        strip.chartLeaves()
    window = manager.addDockWidgetFloating(dock)
    window.setProperty(PROPERTY, True)
    window.setWindowTitle(dock.windowTitle())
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
            for strip in list(OUTPUT):
                strip.chartReturns()
        except Exception:       # noqa: BLE001 - the window then closes as before
            logger.exception('chart window: the chart was not put back')
            return False
        event.ignore()
        window.hide()
        return True
