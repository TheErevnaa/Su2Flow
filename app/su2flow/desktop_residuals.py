"""Carry the current job's SU2 residuals into the original chart and viewer."""
import asyncio
import logging
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QLabel
from su2flow.late_imports import pd
from . import residual_history, desktop_monitor_charts
from .desktop_console import run_log


def install():
    from su2flow_ui.view.shell.chart_card import ChartWidgetSource
    from su2flow_ui.view.dock_widgets.chart_dock import ChartView, ResidualsCommandHost
    if getattr(ChartView, '_su2_axes', False):
        return
    ChartView._su2_axes = True
    label = ChartWidgetSource.xLabel
    legend = ChartView._showPlotLegend
    state = ResidualsCommandHost.state

    def axis(source):
        data = getattr(source._chart, '_data', None)
        return str(data.index.name) if data is not None and data.index.name else label(source)

    def show(view):
        legend(view)
        data = view._chart._data
        if view._shellLayout and data is not None and data.index.name:
            view._chart._chart.getPlotItem().getAxis('bottom').setLabel(str(data.index.name))

    def describe(provider):
        result = state(provider)
        data = provider._view._chart._data
        if result['points'] and data is not None and data.index.name:
            result['x_label'] = str(data.index.name)
        return result

    ChartWidgetSource.xLabel = axis
    ChartView._showPlotLegend = show
    ResidualsCommandHost.state = describe


NAMES = {'Time_Iter': 'Time iteration', 'Inner_Iter': 'Iteration', 'Outer_Iter': 'Outer iteration',
         'Row': 'Row of the history', 'Solver_Iter': 'Iterations of all solver runs'}


class Reason(QLabel):
    """Why there is no curve, over the empty chart."""
    def __init__(self, chart):
        super().__init__(chart)
        self.setObjectName('su2_residual_reason')
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignCenter)
        self.setTextFormat(Qt.PlainText)
        self.setMargin(16)
        self.setAutoFillBackground(True)
        chart.installEventFilter(self)

    def eventFilter(self, chart, event):
        if event.type() == QEvent.Resize:
            self.setGeometry(chart.rect())
        return False

    def tell(self, text):
        self.setText(text)
        self.setGeometry(self.parentWidget().rect())
        self.setVisible(bool(text))
        self.raise_()


def reason(view, text):
    label = getattr(view, '_su2_reason', None)
    if label is None:
        if not text:
            return
        label = view._su2_reason = Reason(view._chart)
    label.tell(text)


def clear(window):
    desktop_monitor_charts.clear(window)
    view = window._chartDock._widget
    view._transient = False
    view._clear()
    view._showPlotLegend()
    view._legend.refresh(None)
    reason(view, '')


def say(window, text):
    """The reason for an empty chart: in the chart, below its value column and in its tooltip."""
    view = window._chartDock._widget
    if text and not view._closed:
        view._legend._foot.setWordWrap(True)
        view._legend._foot.setText(text)
        view._chart.setToolTip(text)
        if getattr(view._chart, '_data', None) is None:
            reason(view, text)


async def refresh(job, restore=False):
    window = job.window
    from .words import residual
    try:
        path = run_log(window)
        if not path or window.su2_job is not job:
            return
        from .monitor_display import wanted
        document = getattr(window, 'su2_document', None)
        extra = wanted(document.session) if document is not None else ()
        result = await asyncio.to_thread(residual_history.read, path.parent, monitors=True, extra=extra)
        if (window.su2_job is not job or path != run_log(window)
                or (restore and job.active)):
            return
        if not result or not result[2]:
            why = await asyncio.to_thread(residual_history.missing, path.parent)
            if window.su2_job is not job or path != run_log(window):
                return
            say(window, why)
        if not result:
            return
        axis, steps, series, groups = result
        name = NAMES[axis]
        desktop_monitor_charts.update(window, pd.Index(steps, name=name), groups)
        if not series:
            return
        view = window._chartDock._widget
        if view._closed:
            return
        view._transient = axis == 'Time_Iter'
        view._convButton.setToolTip('Show the 1e-5 reference line. The solver uses the configured stopping criteria.')
        reason(view, '')
        view._chart.setToolTip('RMS magnitudes from log10 history. Latest 5,000 points within 8 MiB.'
                               + (' Last reported sample per time iteration.' if view._transient else ''))
        view._updated(pd.DataFrame({residual(k): v for k, v in series.items()}, index=pd.Index(steps, name=name)))
        view._showPlotLegend()
    except Exception:
        logging.getLogger(__name__).exception('Could not update the residual chart')

