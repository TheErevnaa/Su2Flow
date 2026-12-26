#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP-39: the "Split" dropdown of TB-TOP (N-13).

A shortcut to the existing ViewportsDialog: every entry builds the dialog's own
controls (layout combo, linked-cameras check box), lets the dialog produce its
state() and commits it exactly as GraphicView._openViewportsDialog does
(renderOptions -> save_graphic -> _applyViewportOptions -> refresh).
The menu keeps no layout state of its own: it reads the graphic's
renderOptions every time it is about to be shown.
"""

import json

from PySide6.QtCore import QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QActionGroup, QGuiApplication, QIcon, QPalette, QPen
from PySide6.QtWidgets import QMenu, QToolButton, QWidget

from su2flow_ui.base.graphic import props_xml as P
from su2flow_ui.view.results.graphics import scene_tools
from widgets.themed_icon import PaintedIconEngine

LAYOUTS = scene_tools.VIEWPORT_LAYOUTS


def layoutIcon(key: str) -> QIcon:
    """The arrangement of the views, drawn in the colour of the button text."""
    def draw(p, rect, _mode, _state):
        side = min(rect.width(), rect.height()) * 0.8
        box = QRectF(0, 0, side, side)
        box.moveCenter(rect.center())
        p.setPen(QPen(QGuiApplication.palette().color(QPalette.ColorRole.ButtonText), max(1.0, side / 12)))
        p.drawRoundedRect(box, side / 8, side / 8)
        c = box.center()
        if key in ('2h', '4'):
            p.drawLine(QPointF(box.left(), c.y()), QPointF(box.right(), c.y()))
        if key in ('2v', '4'):
            p.drawLine(QPointF(c.x(), box.top()), QPointF(c.x(), box.bottom()))
    return QIcon(PaintedIconEngine(draw))


class SplitMenu(QToolButton):
    """SplitMenu(parent, viewportsProvider).

    viewportsProvider() returns the current GraphicView (or None when no
    graphic is open); the host must offer ``_graphic``, ``_controls``,
    ``_view.refresh`` and ``_applyViewportOptions`` (or the public
    ``applyViewportState(layout, linked, matrix)`` once the owner adds it).
    """

    def __init__(self, parent, viewportsProvider):
        super().__init__(parent)
        self._provider = viewportsProvider
        self.setObjectName('results.split.button')
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setToolTip(self.tr('One, two or four views'))

        self._menu = QMenu(self)
        self._menu.setObjectName('results.split.menu')
        self.setMenu(self._menu)

        self._group = QActionGroup(self._menu)
        self._group.setExclusive(True)
        self._actions = {}
        for key, label in LAYOUTS:
            action = self._menu.addAction(layoutIcon(key), self.tr(label))
            action.setObjectName('results.split.layout.' + key)
            action.setCheckable(True)
            self._group.addAction(action)
            action.triggered.connect(lambda _checked=False, k=key: self.applyLayout(k))
            self._actions[key] = action
        self._menu.addSeparator()
        self._linkedAction = self._menu.addAction(self.tr('Linked cameras'))
        self._linkedAction.setObjectName('results.split.linked')
        self._linkedAction.setCheckable(True)
        self._linkedAction.triggered.connect(
            lambda _checked=False: self.applyLinked(self._linkedAction.isChecked()))

        self._menu.aboutToShow.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------------------ #
    def _host(self):
        try:
            return self._provider()
        except Exception:
            return None

    def currentState(self):
        """(layout, linked) as stored on the graphic; defaults like the dialog."""
        host = self._host()
        graphic = getattr(host, '_graphic', None)
        if graphic is None:
            return '1', True
        options = graphic.renderOptions
        layout = options.get('viewports.layout', '1')
        if layout not in self._actions:
            layout = '1'
        return layout, P.getBool(options, 'viewports.linked', True)

    def refresh(self):
        """Re-read the graphic: checked entry, linked flag, button glyph."""
        layout, linked = self.currentState()
        self._actions[layout].setChecked(True)
        self._linkedAction.setChecked(linked)
        self.setIcon(layoutIcon(layout))
        self.setText('▾')
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        from su2flow.button_state import action_state
        from su2flow.view_entries import NO_GRAPHIC
        enabled = getattr(self._host(), '_graphic', None) is not None
        for action in list(self._actions.values()) + [self._linkedAction]:
            action_state(action, '' if enabled else NO_GRAPHIC)

    # ------------------------------------------------------------------ #
    def applyLayout(self, layout):
        return self._commit(layout=layout)

    def applyLinked(self, linked):
        return self._commit(linked=bool(linked))

    def _commit(self, layout=None, linked=None):
        host = self._host()
        if getattr(host, '_graphic', None) is None:
            self.refresh()
            return False
        parent = host if isinstance(host, QWidget) else None
        # the dialog's own controls decide the state (I-03); nothing is shown
        dialog = scene_tools.ViewportsDialog(parent, host._graphic,
                                             host._controls.values())
        if layout is not None:
            dialog._layout.setCurrentIndex(dialog._layout.findData(layout))
        if linked is not None:
            dialog._linked.setChecked(linked)
        newLayout, newLinked, matrix = dialog.state()
        dialog.deleteLater()

        public = getattr(host, 'applyViewportState', None)
        if callable(public):
            public(newLayout, newLinked, matrix)
        else:
            # same sequence as GraphicView._openViewportsDialog
            # S6A S6-3: the save is results.graphic_edit.save (below)
            options = host._graphic.renderOptions
            options['viewports.layout'] = newLayout
            options['viewports.linked'] = 'true' if newLinked else 'false'
            options['viewports.matrix'] = json.dumps(matrix)
            _gfx.save(host._graphic)
            host._applyViewportOptions()
            host._view.refresh()
        self.refresh()
        return True


# S6A (S6-3): the graphic's persists go through the command layer
# (results.graphic_edit.*).
from su2flow_ui.commands.results_graphics import client as _gfx  # noqa: E402
