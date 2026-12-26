#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Zone Surfaces dialog: the zones of a multizone SU2 mesh. Checked zones
become scene items with distinct categorical colors.
Persisted in Graphic.renderOptions['zones.visible'] (comma list).
"""
import logging
import zlib

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QLabel, QListWidget,
                               QListWidgetItem, QVBoxLayout)

from su2flow_ui.base.render.zones_core import meshZones

logger = logging.getLogger(__name__)

ZONE_PALETTE = [(0.84, 0.37, 0.37), (0.37, 0.62, 0.84), (0.45, 0.77, 0.45),
                (0.85, 0.71, 0.34), (0.66, 0.49, 0.78), (0.50, 0.78, 0.78),
                (0.80, 0.55, 0.35), (0.55, 0.55, 0.80)]


class ZonesPanel(QDialog):
    def __init__(self, parent, graphic, sceneManager):
        super().__init__(parent)
        self.setWindowTitle(self.tr('Zone Surfaces'))
        self._graphic = graphic
        self._scene = sceneManager

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.tr('Check zones to display as coloured shells:')))
        self._list = QListWidget()
        self._list.setObjectName('list')
        layout.addWidget(self._list)

        visible = set((graphic.renderOptions.get('zones.visible') or '').split(','))
        for key in meshZones():
            item = QListWidgetItem(key)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if key in visible
                               else Qt.CheckState.Unchecked)
            self._list.addItem(item)

        if self._list.count() == 0:
            layout.addWidget(QLabel(self.tr('Zone surfaces need a multizone mesh.')))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply
                                   | QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self._apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def checkedZones(self) -> list:
        items = [self._list.item(i) for i in range(self._list.count())]
        return [item.data(Qt.ItemDataRole.UserRole) for item in items
                if item.checkState() == Qt.CheckState.Checked]

    def _apply(self):
        self._graphic.renderOptions['zones.visible'] = ','.join(self.checkedZones())
        _gfx.save(self._graphic)
        allKeys = [self._list.item(i).data(Qt.ItemDataRole.UserRole)
                   for i in range(self._list.count())]
        applyZoneOptions(self._graphic, self._scene, allKeys)


KEY_ITEM = 'zone:\x00key'      # the scene item of the key; no zone has this name


def zoneColor(zoneKey, allKeys=None):
    """B-23: a zone's colour follows its identity, never its position among the
    visible zones, so hiding or removing one zone does not recolour the others.
    Zones of the case take palette slots in the case's own order; a key the case
    does not list falls back to a stable hash of the key."""
    if allKeys and zoneKey in allKeys:
        slot = list(allKeys).index(zoneKey)
    else:
        slot = zlib.crc32(zoneKey.encode('utf-8'))
    return ZONE_PALETTE[slot % len(ZONE_PALETTE)]


def applyZoneOptions(graphic, sceneManager, allKeys=None):
    """(Re)build zone items from renderOptions (also called on restore).
    ``allKeys`` orders the colours (B-23); when absent it is read from the case."""
    from su2flow_ui.base.render.zone_source import ZoneSource

    wanted = [z for z in (graphic.renderOptions.get('zones.visible') or '').split(',') if z]

    # remove stale zone items
    for key in list(sceneManager.items()):
        if key.startswith('zone:') and (key[5:] not in wanted or key == KEY_ITEM):
            sceneManager.removeItem(key)

    root = None
    if wanted:
        import su2_results
        from su2flow_ui.app import app
        from su2flow.desktop_volume import _raw_at
        allKeys = meshZones() if allKeys is None else allKeys
        if su2_results.active(app.window):
            try:
                root = _raw_at(app.window, graphic.time)
            except ValueError:
                logger.warning('zone surfaces: no data for time %s', graphic.time)

    for zoneKey in wanted:
        key = f'zone:{zoneKey}'
        if sceneManager.item(key) is not None or root is None:
            continue
        try:
            item = ZoneSource(root, zoneKey, name=key)
            sceneManager.addItem(key, item)
            item.setSolidColor(*zoneColor(zoneKey, allKeys))
            item.setOpacity(0.8)
        except Exception:
            logger.exception('zone item %s failed', zoneKey)
    shown = [z for z in wanted if sceneManager.item(f'zone:{z}') is not None]
    if shown:
        from .zone_key import ZoneKey
        sceneManager.addItem(KEY_ITEM, ZoneKey([(z, zoneColor(z, allKeys)) for z in shown]))
    from su2flow_ui.view.results.graphics import graphic_eye
    graphic_eye.syncScene(graphic, sceneManager)


# S6A (S6-3): the graphic's persists go through the command layer
# (results.graphic_edit.*).
from su2flow_ui.commands.results_graphics import client as _gfx  # noqa: E402


# ==== GW.6 lane E tail block (results/28, widget decision 2026-12-07) ================================
# Appended so no register-cited line above moves.  Apply comes first and is the default button
# (Enter applies; it used to close the dialog without applying): "Apply, Close".
def _gw6ApplyFirst(self):
    from PySide6.QtWidgets import QDialogButtonBox as _Box
    from su2flow_ui.view.results.graphics.panel_layout import applyFirst
    buttons = self.findChild(_Box)
    if buttons is not None:
        applyFirst(buttons)


from su2flow_ui.view.results.graphics.panel_layout import wrapInit as _gw6WrapInit  # noqa: E402
_gw6WrapInit(ZonesPanel, _gw6ApplyFirst)
# ==== end of the GW.6 lane E tail block ==============================================================
