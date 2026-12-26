#!/usr/bin/env python
# -*- coding: utf-8 -*-

import qasync
from PySide6.QtCore import Qt, QCoreApplication, QEvent, QMargins
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QWidget, QScrollArea, QVBoxLayout
from PySide6QtAds import CDockWidget

from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
from su2flow_ui.coredb.project import Project, SolverStatus
from su2flow_ui.view.widgets.flow_layout import FlowLayout
from su2flow_ui.view.theming import themeManager
from su2flow_ui.view.widgets.chart_wigdet import ChartWidget


def applyChartPalette(chart):
    """The chart's own margin follows the theme: the chart background token
    (white in the light theme, dark in the dark one), re-read on a theme switch
    by MonitorView."""
    tokens = themeManager.tokens()
    bg = tokens.color('chart.bg') if tokens else 'white'
    fg = tokens.color('chart.fg') if tokens else '#5f5f5f'
    pal = chart.palette()
    pal.setColor(QPalette.ColorRole.Window, QColor(bg))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(fg))
    chart.setAutoFillBackground(True)
    chart.setPalette(pal)


class MonitorView(QWidget):
    """The charts of the SU2 history (su2flow.desktop_monitor_charts adds and updates them)."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self._setupUi()

        self._project = Project.instance()
        self._monitors = {}
        self._charts = []

        self._connectSignalsSlots()

    def _setupUi(self):
        self._layout = QVBoxLayout(self)
        self._scrollArea = QScrollArea(self)
        self._scrollArea.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scrollArea.setWidgetResizable(True)

        self._chartsWidget = QWidget()
        self._chartsLayout = FlowLayout(self._chartsWidget)

        self._scrollArea.setWidget(self._chartsWidget)
        self._layout.addWidget(self._scrollArea)

    def _connectSignalsSlots(self):
        self._project.projectClosed.connect(self._projectClosed)
        self._project.solverStatusChanged.connect(self._solverStatusChanged)
        themeManager.themeChanged.connect(self._onThemeChanged)
        WorkflowAPIFacade.instance().case_loaded.connect(self._caseLoaded)
        WorkflowAPIFacade.instance().case_cleared.connect(self._clear)
        WorkflowAPIFacade.instance().result_cleared.connect(self._clear)

    def _onThemeChanged(self, *_):
        for chart in list(self._charts):
            try:
                applyChartPalette(chart)
            except RuntimeError:        # the chart's widget is already deleted
                self._charts.remove(chart)

    def _disconnectSignalsSlots(self):
        themeManager.themeChanged.disconnect(self._onThemeChanged)
        self._project.projectClosed.disconnect(self._projectClosed)
        self._project.solverStatusChanged.disconnect(self._solverStatusChanged)
        WorkflowAPIFacade.instance().case_loaded.disconnect(self._caseLoaded)
        WorkflowAPIFacade.instance().case_cleared.disconnect(self._clear)
        WorkflowAPIFacade.instance().result_cleared.disconnect(self._clear)

    @qasync.asyncSlot()
    async def _caseLoaded(self):
        self._clear()

    def _projectClosed(self):
        self._clear()

    @qasync.asyncSlot()
    async def _solverStatusChanged(self, status, name, liveStatusChanged):
        if status == SolverStatus.NONE:     # a start clears the charts itself, see su2flow.desktop_residuals
            self._clear()

    def _clear(self):
        for monitor in self._monitors.values():
            monitor.deleteChart()

        self._monitors = {}
        self._charts = []

    def _createChart(self, maxX):
        chart = ChartWidget(maxX)
        chart.setFixedSize(500, 300)
        chart.layout().setContentsMargins(QMargins(15, 10, 15, 15))

        applyChartPalette(chart)
        self._charts.append(chart)

        self._chartsLayout.addWidget(chart)

        return chart

    def closeEvent(self, event):
        self._disconnectSignalsSlots()

        super().closeEvent(event)

class MonitorDock(CDockWidget):
    def __init__(self, dockManager=None):
        super().__init__(*(() if dockManager is None else (dockManager,)), self._title())
        self.setObjectName('regionC.monitor')

        self._widget = MonitorView()
        self.setWidget(self._widget)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.LanguageChange:
            self.setWindowTitle(self._title())

        super().changeEvent(event)

    def _title(self):
        return QCoreApplication.translate('MonitorDock', 'Monitor')
