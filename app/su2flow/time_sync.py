"""One current time for the Results view, the SU2 times menu, plots and reports.

The time bar moves the view. The SU2 times menu and the local API select a frame. Each side
follows the other here, so no value is read at another time than the one shown.
"""
from decimal import Decimal
from time import perf_counter
import weakref

from PySide6.QtCore import QTimer
import shiboken6

from su2flow_ui.app import app
from .boundary_names import shown
from .series import time_key

SHARE = .25     # of one playback step. A slower frame change waits until playback stops.


def key_of(window, value):
    """The loaded time equal to ``value``, or None for an untimed result or another case."""
    from .desktop_series import times
    try:
        wanted = Decimal(time_key(value))
    except (ValueError, TypeError, ArithmeticError):
        return None
    return next((key for key in times(window)['seconds'] if Decimal(key) == wanted), None)


def _clock(view):
    controller = getattr(view, '_timeController', None)
    if controller is None or not shiboken6.isValid(controller) or controller.isDisposed():
        return None
    return controller


def follow(view):
    """Select the frame that ``view`` shows."""
    from . import desktop_series
    window, graphic, clock = app.window, getattr(view, '_graphic', None), _clock(view)
    if window is None or graphic is None or getattr(window, '_su2_time_moving', False):
        return
    if clock is not None and clock._pendingTime is not None:
        return                  # a later time is on its way
    key = key_of(window, graphic.time)
    if key is None or key == desktop_series.times(window)['selected']:
        return
    cost = getattr(window, '_su2_time_cost', 0.)
    if clock is not None and clock.isPlaying() and cost * clock.fps() > SHARE:
        return                  # watch() selects the frame when playback stops
    window._su2_time_moving = True
    start = perf_counter()
    try:
        desktop_series.select(window, key)
    except Exception as exc:
        window.appendConsole(shown(f'SU2 values stay at {desktop_series.times(window)["selected"]} s · {exc}\n'))
    finally:
        window._su2_time_cost = perf_counter() - start
        window._su2_time_moving = False


def watch(view, clock):
    """Follow a new time controller: once for the time it opens at, then each time it stops."""
    if clock is None or getattr(clock, '_su2_watched', False):
        return clock
    clock._su2_watched = True
    seen, own = weakref.ref(view), weakref.ref(clock)     # a strong clock here would keep it for good

    def stopped():
        view, clock = seen(), own()
        if (view is not None and clock is not None and shiboken6.isValid(view) and _clock(view) is clock
                and not clock.isPlaying() and not clock.isBusy()):
            follow(view)
    clock.stateChanged.connect(stopped)
    QTimer.singleShot(0, stopped)
    return clock


def selected(window):
    """Show the selected frame in the open views and name its time in the open plot editors."""
    from .desktop_series import times
    if not hasattr(window, 'findChildren'):
        return
    from su2flow_ui.view.results.plots.plots_page import PlotEditor
    for editor in window.findChildren(PlotEditor):
        if editor.isVisibleTo(window):
            editor.refreshTime()        # a hidden editor does this when it opens
    key = times(window)['selected']
    if key is None or getattr(window, '_su2_time_moving', False) or _exporting(window):
        return
    from su2flow_ui.view.results.workspace.graphics_viewport_host import GraphicsViewportHost
    for host in window.findChildren(GraphicsViewportHost):
        view = host.currentView()
        clock = _clock(view)
        if clock is None or key_of(window, getattr(view, '_graphic', None).time) == key and clock.currentTime() == float(key):
            continue
        clock.refreshAvailableTimes()       # a new series can have other times
        clock.clock().setNearestTime(float(key))


def _exporting(window):
    """An image export moves the frames itself and restores them."""
    from su2flow_ui.view.results.workspace.images_page import ImagesPage
    return any(hasattr(page._provider, name) for page in window.findChildren(ImagesPage)
               for name in ('_su2_before', '_su2_batch'))
