# -*- coding: utf-8 -*-
"""Which operation each real control of the output area reaches
(planning/app_api/control_coverage.json ids). Work package S6-8: the
Residuals chart (chart_dock.py), the output strip and its pane pickers
(output_strip.py, output_panes.py), the chart cards (chart_card.py) and the
chart viewer (chart_viewer.py). monitor_dock.py, plot_dock.py and
output_host.py have no control of their own.

Generic ids:

* ``ChartView:widget:QToolButton:b`` -- the span buttons Whole run / Last 50;
  ``...:b#2`` -- the field chips.
* ``OutputStrip:widget:QToolButton:btn`` -- the overflow button; its items
  (``action:act``, ``widget:QLineEdit:box``) mirror the console controls the
  narrow strip squeezed out (Fold, Follow, Wrap, Find).
* ``ChartCard:widget:QToolButton:b`` -- Open as tab, Export data, Hide.
* ``ChartViewer:widget:QPushButton:b`` -- + Compare, Clear, Overlay;
  ``...:QToolButton:b`` -- previous, next, Pop out, Export Data, close.
"""
from __future__ import annotations

_V = 's:su2flow_ui/view/'
_RES = _V + 'dock_widgets/chart_dock.py:ChartView:widget:'
_STRIP = _V + 'shell/output_strip.py:OutputStrip:'
_CARD = _V + 'shell/chart_card.py:ChartCard:'
_VIEW = _V + 'shell/chart_viewer.py:ChartViewer:widget:'
PANE_BOX = _V + 'shell/output_panes.py:PaneHeaders:widget:QComboBox:box'
CARD_BUTTON = _CARD + 'widget:QToolButton:b'
CARD_CLICK = _CARD + 'mouse:ChartCard.mousePressEvent'
VIEW_PUSH = _VIEW + 'QPushButton:b'
VIEW_TOOL = _VIEW + 'QToolButton:b'
OVERFLOW = [_STRIP + 'widget:QToolButton:btn', _STRIP + 'action:act', _STRIP + 'widget:QLineEdit:box']

COVERS = {
    # Residuals
    'docks.residuals.log_axis.set': [_RES + 'QToolButton:_logButton'],
    'docks.residuals.window.set': [_RES + 'QComboBox:_windowCombo', _RES + 'QSpinBox:_windowSpin',
                                   _RES + 'QToolButton:b'],
    'docks.residuals.field.set': [_RES + 'QToolButton:b#2'],
    'docks.residuals.converge.set': [_RES + 'QToolButton:_convButton'],
    # Output area
    'docks.output.state': [_STRIP + 'widget:QToolButton:arrange'],
    'docks.output.minimise': [_STRIP + 'widget:QToolButton:minimise'],
    'docks.output.pane.set': [PANE_BOX],
    'docks.output.arrange': [_STRIP + 'widget:QToolButton:arrange'],
    # Chart cards
    'docks.charts.card.set': [CARD_BUTTON],
    'docks.charts.activate': [CARD_CLICK],
    'docks.charts.pop_out': [CARD_BUTTON],
    # the Export Chart Data file picker (output_strip.askChartCsvPath) gives the
    # card's and the viewer's export its path parameter
    'docks.charts.export': [CARD_BUTTON, 's:su2flow_ui/view/shell/output_strip.py:<module>:file_picker:Export Chart Data'],
    # Chart viewer
    'docks.viewer.open': [_STRIP + 'widget:QToolButton:viewer', _RES + 'QToolButton:_viewerButton'],
    'docks.viewer.close': [VIEW_TOOL],
    'docks.viewer.step': [VIEW_TOOL],
    'docks.viewer.select': [CARD_CLICK],
    'docks.viewer.compare.toggle': [VIEW_PUSH, CARD_CLICK],
    'docks.viewer.compare.clear': [VIEW_PUSH],
    'docks.viewer.overlay.toggle': [VIEW_PUSH],
    'docks.viewer.pop_out': [VIEW_TOOL],
    'docks.viewer.export': [VIEW_TOOL],
    # the overflow menu: the console controls it mirrors
    'console.fold.set': OVERFLOW[:2],
    'console.follow.set': OVERFLOW[:2],
    'console.wrap.set': OVERFLOW[:2],
    'console.search.set': [OVERFLOW[0], OVERFLOW[2]],
    'console.find': [OVERFLOW[0], OVERFLOW[2]],
}

#: real controls of the S6-8 output files without a route (none)
NOT_COVERED: dict = {}

FILES = ('su2flow_ui/view/dock_widgets/chart_dock.py', 'su2flow_ui/view/shell/output_strip.py',
         'su2flow_ui/view/shell/output_panes.py', 'su2flow_ui/view/shell/chart_card.py',
         'su2flow_ui/view/shell/chart_viewer.py', 'su2flow_ui/view/dock_widgets/monitor_dock.py',
         'su2flow_ui/view/dock_widgets/plot_dock.py', 'su2flow_ui/view/shell/output_host.py')
