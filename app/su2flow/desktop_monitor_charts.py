"""Attach SU2 history to the Monitor layout and Output grid."""
import numpy as np

from su2flow.late_imports import pd
from .residual_history import POINTS
from su2flow_ui.view.shell.chart_card import ChartWidgetSource


def _refresh_viewer(shell):
    tools = shell.viewportTools() if shell else None
    viewer = tools.chartViewer() if tools else None
    if viewer and (viewer.isOpen() or viewer.sources()):
        viewer.reload()


class Monitor:
    def __init__(self, window, view, title):
        self.window = window
        self.view = view
        self.name = title
        self._chart = view._createChart(POINTS)
        self._chart.setMinimumWidth(200)
        self._chart.setMaximumWidth(500)
        self._chart.setTitle(title)
        self._chart.setToolTip('History values in solver units. Latest sample per iteration.')
        self._source = None
        self._empty()
        if hasattr(self._chart, 'setChartKey'):         # the same chart has the same id in every run
            from su2flow_ui.base.plot import chart_ids
            self._chart.setChartKey(chart_ids.monitor_key(title))

    def update(self, frame):
        self._chart.dataUpdated(frame)
        self._chart.fitChart()
        self._chart._chart.getPlotItem().getAxis('bottom').setLabel(frame.index.name)
        if np.isfinite(frame.to_numpy(dtype=float)).any():
            self._reason.tell('')
        self.register()

    def _empty(self):
        """Say why nothing is drawn: the axes alone looked like a result (F217)."""
        from .desktop_residuals import Reason
        self._reason = Reason(self._chart)
        self._reason.tell(f'{self.name}\nNo values yet. Forces need a monitored boundary.'
                          if self.name.startswith('Forces') else f'{self.name}\nNo values yet.')

    def register(self):
        shell = getattr(self.window, '_shell', None)
        host = shell.outputHost() if shell else None
        if host and host.cardGrid() is not None and self._source is None:
            dock = self.window._monitorDock
            for parent, source in host._sources:
                if parent is dock and getattr(source, '_chart', None) is self._chart:
                    self._source = source
                    break
            else:
                self._source = ChartWidgetSource(self._chart, self.name, dock)
                host.registerSource(dock, self._source)
                _refresh_viewer(shell)

    def deleteChart(self):
        shell = getattr(self.window, '_shell', None)
        host = shell.outputHost() if shell else None
        if host and self._source:
            if host.cardGrid() is not None:
                host.cardGrid().removeSource(self._source)
            host._sources[:] = [(d, s) for d, s in host._sources if s is not self._source]
            self._source.close()
            host._refreshChipText()
            _refresh_viewer(shell)
        self.view._chartsLayout.removeWidget(self._chart)
        if self._chart in self.view._charts:
            self.view._charts.remove(self._chart)
        self._chart.hide()
        self._chart.deleteLater()


def clear(window):
    view = window._monitorDock._widget
    for name, monitor in list(view._monitors.items()):
        if isinstance(monitor, Monitor):
            del view._monitors[name]
            monitor.deleteChart()


def update(window, index, groups):
    view = window._monitorDock._widget
    for name, data in groups.items():
        if name not in view._monitors:
            view._monitors[name] = Monitor(window, view, name)
        monitor = view._monitors[name]
        if isinstance(monitor, Monitor):
            monitor.update(pd.DataFrame(data, index=index))
