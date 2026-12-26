"""What leaves the window together with its project. Save As does not come here: it keeps the same project."""
import logging

logger = logging.getLogger(__name__)


def _run(window):
    window.su2_job.refresh()        # the new, empty job: its state in the status bar


def _ruler(window):
    view = window.renderingView()
    view._ui.ruler.setChecked(False)
    tools = getattr(view, '_viewportTools', None)
    if tools is not None:       # lines and ruler belong to the closed model
        tools.clearMeasurements()


def _clip(window):
    window._shell.viewportTools()._commandHost.setClip(False)       # its button too


def _mesh(window):
    """Mesh Information measures the model of the window."""
    from su2flow_ui.app import app
    app.updateMeshModel(None, {}, {})


def _charts(window):
    from . import desktop_residuals
    desktop_residuals.clear(window)


def _console(window):
    view = window.consoleView()
    view._cancelReads()
    view._fullLog = False
    view._clearAll()


def _notifications(window):
    window._statusWidgets.clear()


# The pages, the plot tabs and the Images list are removed by _resetForReload itself.
PARTS = (_run, _ruler, _clip, _mesh, _charts, _console, _notifications)


def clear(window):
    for part in PARTS:
        try:
            part(window)
        except Exception:
            logger.exception('Not cleared with the project: %s', part.__name__.strip('_'))
