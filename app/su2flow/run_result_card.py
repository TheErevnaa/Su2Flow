"""The result of a finished run loads by itself. The view names the run it shows, and offers a newer one.

The Results card "No results found" offers the result of a run that is not loaded yet. The files of a
run that was stopped are only offered, and Continue does not start from them. A steady run that wrote its
files when it was stopped is no such run, nor is a run in time with whole restart files: their results
count like that of a finished one.
"""
import asyncio
from datetime import datetime
import json
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QWidget

from su2flow_ui.app import app
from su2flow_ui.coredb.project import Project
from core.source_store import digest_of

from . import run_discovery
from .boundary_names import shown as plain_text
from . import run_results

LABEL = 'Load Run Result'


def stopped(job):
    """(folder, manifest, files) of a stopped run that is newer than every finished one, or None."""
    raw = getattr(job.window, 'su2_raw_mesh', None)
    base = Project.instance().path
    if job.active or raw is None or not base:
        return None
    base = Path(base).resolve()/'SU2Runs'
    if not base.is_dir() or base.resolve() != base:
        return None
    expected = digest_of(raw)
    for folder, info, _ in run_discovery.attempts(base):
        if info['state'] == 'Finished' or info.get('saved'):
            return None         # its result is loaded like that of any run
        if info['state'] != 'Cancelled' or not run_discovery.matching_console(folder, raw, expected):
            continue
        try:
            report = json.loads((folder/'manifest.json').read_text(encoding='utf8'))
            if report.get('batch'):
                continue
            path = run_results.files_of(folder, report, raw)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
        if path:
            return folder, report, path
    return None


def offer(window):
    """(text, coroutine function) for the card, or None."""
    job = getattr(window, 'su2_job', None)
    if job is None or job.active:
        return None
    found = stopped(job)
    other = getattr(job, 'other_last', None)
    if found and not (other and run_results.when(other[0]) > run_results.when(found[0])):
        return (f'Run {found[0].name} was stopped. Its last saved result is {_named(found[2])}.',
                lambda **more: job.import_stopped(*found, **more))
    shown = job.shown()
    if shown:
        name = shown['files'][0] if shown['count'] == 1 else f"{shown['count']} files"
        if shown.get('design'):
            name = f"design {int(shown['design'].split('_')[1])}"
        return f"Run {shown['folder']} has a result: {name}.", job.import_result
    return None


def latest(job):
    """Name of the run folder with the newest result, also of a stopped run."""
    found = offer(job.window)
    return found[0].split(' ', 2)[1] if found else None


def _named(files):
    if isinstance(files, dict):
        frames = getattr(files, 'frames', None)
        return f'{len(frames)} times of {len(files)} zones' if frames else f'one file for each of {len(files)} zones'
    if isinstance(files, list):
        return f'{len(files)} times, up to {files[-1][0]} s' if len(files) > 1 else f'the time {files[0][0]} s'
    return files.name


# ---- the run on the screen ----------------------------------------------------

def _token(window):
    """What stays the same while a person goes through the times and zones of one result."""
    solution = getattr(window, 'su2_solution', None)
    if solution is None:
        return None
    if isinstance(solution, tuple) and not hasattr(solution, '_fields'):
        return solution[1]
    return solution.frames or getattr(solution, 'sources', None)


def mark(window, folder):
    window.su2_shown = folder, _token(window)


def on_screen(window):
    """Name of the run folder whose result is shown. '' for other files, None without a result."""
    token = _token(window)
    if token is None:
        return None
    known = getattr(window, 'su2_shown', None)
    if known is None or known[1] is not token:      # after opening a project, or loaded by hand
        from .run_units import Unknown, run_of
        try:
            name = run_of(window).folder.name
        except (Unknown, AttributeError, KeyError, OSError, TypeError, ValueError):
            name = ''
        known = window.su2_shown = name, token
    return known[0]


def run_label(name):
    """The name of a run with its date and time, which start the name of its folder."""
    try:
        moment = datetime.strptime(name[:15], '%Y%m%d-%H%M%S')
    except ValueError:
        return name
    return f'{name} ({moment:%Y-%m-%d %H:%M})'


def newer(window):
    """(run folder, text, action) of a result that is newer than the one on the screen, or None."""
    job = getattr(window, 'su2_job', None)
    shown = on_screen(window)
    if job is None or job.active or shown is None:
        return None
    key = shown, job.folder, job.phase, job.shown()
    if getattr(job, 'offered', (None,))[0] != key:
        job.offered = key, _newer(job, shown)
    return job.offered[1]


def _newer(job, shown):
    found = offer(job.window)
    if not found:
        return None
    name = found[0].split(' ', 2)[1]
    base = Path(Project.instance().path)/'SU2Runs'
    if name == shown or not shown and name != (job.folder and job.folder.name):
        return None         # files from elsewhere stay without a line until a run ends
    if shown and run_results.when(base/name) <= run_results.when(base/shown):
        return None
    return name, *found


async def load(window, action):
    """action(), after a question when it takes the place of a time series from other files."""
    from .desktop_run import OTHER_FILES
    try:
        return await action()
    except ValueError as exc:
        if str(exc) != OTHER_FILES:
            raise
    from widgets.async_message_box import AsyncMessageBox
    yes = QMessageBox.StandardButton.Yes
    if await AsyncMessageBox().question(window, 'Result', OTHER_FILES+'\n\nLoad the result of the run now?',
                                        yes | QMessageBox.StandardButton.Cancel) != yes:
        return None
    return await action(replace=True)


async def _load(window, action):
    try:
        await load(window, action)
    except Exception as exc:  # noqa: BLE001 - shown to the user
        text = str(exc)
        # After this task has ended, so the message box can run its own event loop.
        QTimer.singleShot(0, lambda: QMessageBox.warning(window, 'Result', plain_text(text)))


def ended(job):
    """After every run: load its result, or say why the older one stays."""
    window = job.window
    report = job.files.report if job.files is not None else {}
    refresh(window)
    if report.get('mode') == 'check' or report.get('batch') or job.folder is None:
        return
    before = on_screen(window)
    older = f'The result on the screen is older, from run {before}.' if before else 'The result on the screen came from other files.'
    from su2flow_ui.view.results.graphics import results_notice
    if job.phase in ('Failed', 'Interrupted'):
        if before is not None:
            results_notice.tell(f'Run {job.folder.name} did not finish. {older}')
        return
    shown = job.shown()
    saved = getattr(job, 'saved_stop', False)
    word = 'was stopped' if saved else 'has finished'
    if not (job.phase == 'Finished' or saved) or not shown or shown['folder'] != job.folder.name:
        return
    if before == '' and getattr(window, 'su2_frames', None):       # Job.allow asks before it replaces such a series
        results_notice.tell(f'Run {job.folder.name} {word}. {older} Results offers the new one.')
        return
    try:
        job.auto = asyncio.get_running_loop().create_task(_first(job))
    except RuntimeError:
        return              # no event loop, for example in a test


async def _first(job):
    """Load the result of the run that has just ended. A first contour is drawn when there is no graphic yet."""
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    window, name = job.window, job.folder.name
    window.su2_first_contour = False    # the offer of an earlier run must not draw while this one loads
    try:
        if await job.import_result() is None:
            return
        window.su2_first_contour = not GraphicsDB().getVisualReports()
        refresh(window)
    except Exception as exc:  # noqa: BLE001 - a background task has nobody else to tell
        if window.su2_job is job:
            from su2flow_ui.view.results.graphics import results_notice
            results_notice.tell(f'The result of run {name} was not loaded. {plain_text(exc)}')


def refresh(window):
    """After a run: an open Results page shows the offer without Refresh."""
    page = getattr(window, '_visualResultsPage', None)
    if (page and page.isCreated() and page.widget.isVisibleTo(window)
            and getattr(page.widget._viewport, '_cardState', None) in ('no-results', 'no-graphics', 'empty')):
        page.widget._populate()


def _line(page):
    """The line above the status of the page: a newer result, with its button."""
    row = getattr(page, '_su2NewerRow', None)
    if row is None:
        row = page._su2NewerRow = QWidget(page)
        row.setObjectName('newerResult')
        layout = QHBoxLayout(row)
        layout.setContentsMargins(8, 2, 8, 2)
        text, button = QLabel(row), QPushButton(LABEL, row)
        text.setObjectName('newerResultText')
        text.setWordWrap(True)
        button.setObjectName('newerResultLoad')
        layout.addWidget(text, 1)
        layout.addWidget(button)
        button.clicked.connect(lambda: page._startTask(_load(app.window, newer(app.window)[2])) if newer(app.window) else row.hide())
        outer = page._statusStrip.parentWidget().layout()
        outer.insertWidget(outer.indexOf(page._statusStrip), row)
        row.hide()
    return row


def update_line(page):
    window = app.window
    found = newer(window)
    row = _line(page)
    if found:
        row.findChild(QLabel, 'newerResultText').setText(f'{found[1]} It is newer than the result shown.')
    row.setVisible(bool(found))


def contour(page):
    """The first contour after a run, on the first surface or on a plane through the middle."""
    from su2flow_ui.view.results.workspace import quick_graphic
    app.window.su2_first_contour = False
    first = quick_graphic.firstUserSurface(page) is not None
    token = quick_graphic.AUTOMATIC.set(True)     # the task started here keeps it
    try:
        page._startTask(quick_graphic.createOnFirstSurface(page, 'contour') if first else
                        quick_graphic.createOnMidPlane(page, 'contour'))
    finally:
        quick_graphic.AUTOMATIC.reset(token)


def install():
    from su2flow_ui.view.results.workspace.results_workspace_page import ResultsWorkspacePage
    original = ResultsWorkspacePage._updateViewportState

    def update(page, surfaceCount, graphicCount):
        original(page, surfaceCount, graphicCount)
        view = page._viewport
        if (getattr(app.window, 'su2_first_contour', False) and graphicCount == 0 and view.currentGraphicUid is None
                and getattr(view, '_cardState', None) in ('no-graphics', 'empty')):
            contour(page)
            return
        if view.currentGraphicUid is not None or getattr(view, '_cardState', None) != 'no-results':
            return
        window = app.window
        found = offer(window)
        if not found:
            return
        text, action = found
        # Same buttons as before, with the new one in front.
        view.setState('no-results', text, actions=[
            (LABEL, lambda: page._startTask(_load(window, action))),
            (page.tr('Refresh'), page._populate),
            (page.tr('Mesh Display'), lambda: page._queueNewGraphic('mesh')),
            (page.tr('Run'), lambda: page._navigateToMenu('MENU_SOLUTION_RUN'))])
    ResultsWorkspacePage._updateViewportState = update
