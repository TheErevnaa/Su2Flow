"""The project switch for the stored numbers of a scaled run: its tick box, its API and the redraw after a change."""
import asyncio

from . import scaled_results


def redraw(window):
    """Everything on screen that shows a value: contours, the loaded field and the reports."""
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from su2flow_ui.view.results.graphics.graphic_view import VisualReportView
    from .quantity_state import refresh
    import su2_results
    database = GraphicsDB()
    database.convertSavedRanges()
    for view in window.findChildren(VisualReportView):
        view._lastPipelineSignature = None      # the data is the same, the legend is not
    for graphic in list(database.getVisualReports().values()):
        asyncio.ensure_future(graphic.instanceUpdated.emit(graphic.uuid))
    if su2_results.active(window):
        if getattr(window, "su2_field", None):
            su2_results.show_field(window, window.su2_field)
        refresh(window)


def change(window, value):
    if value != scaled_results.raw():
        from su2flow_ui.coredb import coredb
        with coredb.CoreDB():
            scaled_results.set_raw(value)
        redraw(window)
    return get()


def get():
    return dict(show_scaled=scaled_results.raw())


def commands(window):
    async def update(show_scaled):
        if type(show_scaled) is not bool:
            raise ValueError("show_scaled requires a boolean.")
        return change(window, show_scaled)
    return {"results.units.get": get, "results.units.set": update}


def box(page):
    """The tick box of the Reference Values page. It is read again whenever the page is shown."""
    from PySide6.QtCore import QEvent, QObject, QSignalBlocker
    from su2flow_ui.app import app
    from su2flow_ui.view.widgets.narrow_widgets import WrapCheckBox
    tick = WrapCheckBox(scaled_results.TEXT, page)
    tick.setObjectName("showScaledResults")
    tick.setToolTip(scaled_results.TIP)

    class Shown(QObject):
        def eventFilter(self, _, event):
            if event.type() == QEvent.Type.Show:
                with QSignalBlocker(tick):
                    tick.setChecked(scaled_results.raw())
            return False
    tick.installEventFilter(Shown(tick))
    tick.toggled.connect(lambda on: change(app.window, on))
    return tick
