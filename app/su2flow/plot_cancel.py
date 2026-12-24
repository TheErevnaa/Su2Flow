"""A plot is cancellable up to the handoff from preview to the dock chart."""
import asyncio
from contextvars import ContextVar
from threading import Lock

CURRENT = ContextVar('su2flow_plot_request', default=None)
PLOT = 'results.plots.plot'


class PlotRequest:
    """One job owner. HTTP callers never touch Qt objects or cancel the bridge task."""
    def __init__(self):
        self.lock = Lock()
        self.cancelled = False
        self.closed = False
        self.task = None

    def attach(self, task):
        with self.lock:
            self.task = task
            if self.cancelled:
                task.cancel()

    def cancel(self):
        with self.lock:
            if self.cancelled or self.closed:
                return self.cancelled
            self.cancelled = True
            if self.task is not None:
                self.task.get_loop().call_soon_threadsafe(self._interrupt)
            return True

    def _interrupt(self):
        with self.lock:
            if self.task is not None and not self.task.done():
                self.task.cancel()

    def close(self):
        with self.lock:
            self.closed = True
            self.task = None
            return self.cancelled


def install(pp, builder):
    from PySide6.QtWidgets import QPushButton
    from shiboken6 import isValid
    from su2flow_ui.app import app
    cls = pp.PlotEditor
    original = cls.plotNow
    clicked = cls.plot
    auto_preview = cls.renderPreview
    bind = cls._bindAutosave
    store = cls._storeFrame
    failed = cls._plotFailed
    render = builder.plot_runtime.renderPreview

    def same_view(ed, request):
        return (isValid(ed) and ed._uuid == request.uid and ed.kind() == request.kind
                and (not request.visible or ed.isVisibleTo(app.window))
                and getattr(app.window, 'su2_solution', None) is request.solution
                and getattr(app.window, 'su2_document', None) is request.document)

    def setup(ed):
        bind(ed)
        button = ed.findChild(QPushButton, PLOT)
        # The standard slot schedules plotNow. A direct button signal is
        # distinct from the automatic History refresh that also calls plot().
        def stop_active():
            request = getattr(ed, '_su2_plot_request', None)
            if request is not None:
                request.cancel()
        button.clicked.connect(stop_active)

    def click(ed):
        if getattr(ed, '_su2_plot_request', None) is None:
            return clicked(ed)

    def refresh(ed):
        if getattr(ed, '_su2_plot_request', None) is None:
            return auto_preview(ed)
        return False

    def options(ed):
        try:
            return ed.collectOptions()
        except (TypeError, ValueError):
            return None

    def check_failure(ed):
        request = getattr(ed, '_su2_plot_request', None)
        if request is None or request.task is not asyncio.current_task():
            return
        if (not same_view(ed, request) or options(ed) != request.options
                or request.close()):
            request.cancel()
            raise asyncio.CancelledError

    def report_failure(ed, text):
        check_failure(ed)
        return failed(ed, text)

    def stage(ed, kind, frame):
        request = getattr(ed, '_su2_plot_request', None)
        if request is None or request.task is not asyncio.current_task():
            return store(ed, kind, frame)
        if (not same_view(ed, request) or request.cancelled
                or options(ed) != request.options):
            request.cancel()
            raise asyncio.CancelledError
        # The classic renderer needs _lastFrame. Keep tab data and comparison
        # cache untouched until the preview finishes and this request owns it.
        request.frame = frame
        ed._lastKind, ed._lastFrame = kind, frame

    async def preview(ed):
        request = getattr(ed, '_su2_plot_request', None)
        if request is None or request.task is not asyncio.current_task():
            return await render(ed)
        result = await render(ed)
        if (not same_view(ed, request) or ed._lastFrame is not request.frame
                or options(ed) != request.options or request.close()):
            request.cancel()
            raise asyncio.CancelledError
        store(ed, request.kind, request.frame)
        return result

    async def plot_now(ed):
        if getattr(ed, '_su2_plot_request', None) is not None:
            raise ValueError('Wait for the current plot or cancel it first.')
        owner = CURRENT.get()
        request = owner or PlotRequest()
        request.uid, request.kind = ed._uuid, ed.kind()
        request.solution = getattr(app.window, 'su2_solution', None)
        request.document = getattr(app.window, 'su2_document', None)
        request.visible = ed.isVisibleTo(app.window)
        request.frame = None
        request.options = options(ed)
        button = ed.findChild(QPushButton, PLOT)
        label, tip = button.text(), button.toolTip()
        pixmap, text = ed._preview.pixmap(), ed._preview.text()
        previous, previous_kind = ed._lastFrame, getattr(ed, '_lastKind', None)
        ed._su2_plot_request = request
        button.setText(ed.tr('Cancel'))
        button.setToolTip(ed.tr('Cancel this plot before the chart opens.'))
        try:
            task = asyncio.create_task(original(ed))
            request.attach(task)
            return await task
        except asyncio.CancelledError:
            if isValid(ed):
                if request.frame is not None and ed._lastFrame is request.frame:
                    if same_view(ed, request):
                        ed._lastFrame, ed._lastKind = previous, previous_kind
                        if previous is not None and pixmap is not None and not pixmap.isNull():
                            ed._preview.setPixmap(pixmap)
                        else:
                            ed._preview.setText(text)
                    else:
                        ed._lastFrame = None
                        builder._layout().hideLarge(ed)
                    builder._p4().updateStats(ed, ed._lastFrame)
                if same_view(ed, request):
                    ed._status.setText(ed.tr('Plot cancelled.'))
            if owner is not None or not request.cancelled:
                raise
            return None
        finally:
            request.close()
            # Finished jobs remain pollable. Do not retain mesh bytes, frames
            # or document references for the lifetime of the HTTP job history.
            request.options = request.frame = request.solution = request.document = None
            ed._su2_plot_request = None
            if isValid(button):
                button.setText(label)
                button.setToolTip(tip)

    cls._bindAutosave = setup
    cls.renderPreview = refresh
    cls.plot = click
    cls.plotNow = plot_now
    cls._storeFrame = stage
    cls._plotFailed = report_failure
    cls._su2_check_plot_failure = check_failure
    builder.plot_runtime.renderPreview = preview
