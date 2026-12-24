"""Carry the current job's SU2 residuals into the original chart and viewer."""
import asyncio
import logging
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
        if view._shellLayout and view._transient and view._chart._data is not None:
            view._chart._chart.getPlotItem().getAxis('bottom').setLabel('Time iteration')

    def describe(provider):
        result = state(provider)
        if result['transient'] and result['points']:
            result['x_label'] = 'Time iteration'
        return result

    ChartWidgetSource.xLabel = axis
    ChartView._showPlotLegend = show
    ResidualsCommandHost.state = describe


def clear(window):
    desktop_monitor_charts.clear(window)
    view = window._chartDock._widget
    view._transient = False
    view._clear()
    view._showPlotLegend()
    view._legend.refresh(None)


def say(window, text):
    """The reason for an empty chart, below its value column and in its tooltip."""
    view = window._chartDock._widget
    if text and not view._closed:
        view._legend._foot.setWordWrap(True)
        view._legend._foot.setText(text)
        view._chart.setToolTip(text)


async def refresh(job, restore=False):
    window = job.window
    try:
        path = run_log(window)
        if not path or window.su2_job is not job:
            return
        result = await asyncio.to_thread(residual_history.read, path.parent, monitors=True)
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
        name = 'Time iteration' if axis == 'Time_Iter' else 'Iteration'
        desktop_monitor_charts.update(window, pd.Index(steps, name=name), groups)
        if not series:
            return
        view = window._chartDock._widget
        if view._closed:
            return
        view._transient = axis == 'Time_Iter'
        view._convButton.setToolTip('Show the 1e-5 reference line. SU2 uses the configured stopping criteria.')
        view._chart.setToolTip('SU2 RMS magnitudes from log10 history. Latest 5,000 points within 8 MiB.'
                               + (' Last reported sample per time iteration.' if view._transient else ''))
        view._updated(pd.DataFrame(series, index=pd.Index(steps, name=name)))
        view._showPlotLegend()
    except Exception:
        logging.getLogger(__name__).exception('Could not update the SU2 residual chart')

