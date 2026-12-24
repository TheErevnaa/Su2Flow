# -*- coding: utf-8 -*-
"""Which route covers each real control of work package S6-7 (the shell's
layout hosts: customise_dialog, layout_actions, outline_host, sheet_host,
status_widgets; layout_state and setup_display hold no control).

Ids are the ``id`` column of planning/app_api/control_coverage.json.
``COVERS = {route_id: [control ids]}``; ``NOT_COVERED = {control_id: reason}``.
"""
from __future__ import annotations

_S = 's:su2flow_ui/view/shell/'
_CUST = _S + 'customise_dialog.py:CustomiseDialog:widget:'
_ACTS = _S + 'layout_actions.py:LayoutActions:'
_OL = _S + 'outline_host.py:'
_SH = _S + 'sheet_host.py:'
_ST = _S + 'status_widgets.py:StatusWidgets:'

_MOUSE = ('mouseDoubleClickEvent', 'mouseMoveEvent', 'mousePressEvent', 'mouseReleaseEvent')

COVERS = {
    # the View menu: every layout action and its shortcut run the shell family's operation
    'shell.layout.action.trigger': [_ACTS + 'action:act', _ACTS + 'shortcut:QKeySequence(spec.shortcut)'],
    # the Customise-layout dialog: its cards, segments, ticks and quick buttons, then OK
    'layout.customise.apply': [_CUST + 'QCheckBox:cb', _CUST + 'QPushButton:b', _CUST + 'QPushButton:b#2',
                               _CUST + 'QToolButton:card'],
    # the outline: collapse / expand, the grip (drag, double-click), the page buttons
    'layout.outline.toggle': [_OL + 'OutlineHost:widget:QToolButton:_collapse',
                              _OL + 'OutlineHost:widget:QToolButton:_expand'],
    'layout.outline.width.set': [_OL + '_Grip:mouse:_Grip.' + m for m in _MOUSE],
    'shell.page.select': [_OL + 'OutlineHost:widget:QToolButton:b'],
    # the settings sheet: header buttons and the minimised tab, the grip, the floating edges
    'layout.sheet.button': [_SH + 'SheetHost:widget:QToolButton:button', _SH + '_Chip:mouse:_Chip.mouseReleaseEvent'],
    'layout.sheet.width.set': [_SH + '_Grip:mouse:_Grip.' + m for m in _MOUSE],
    'layout.sheet.float_size.set': [_SH + '_EdgeHandle:mouse:_EdgeHandle.' + m for m in _MOUSE],
    # the notifications button (its menu lists them) and Clear all
    'layout.state': [_ST + 'widget:QToolButton:_notif'],
    'layout.notifications.clear': [_ST + 'action:Clear all'],
}

NOT_COVERED = {
    _ST + 'action:No notifications': 'a disabled placeholder entry of the notifications menu: does nothing',
    _ST + 'action:a': 'a notification shown as a disabled menu entry: does nothing (layout.state lists them)',
}

__all__ = ['COVERS', 'NOT_COVERED']
