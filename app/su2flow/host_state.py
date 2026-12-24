"""What this window holds, for a host program: <tab folder>/state.json.

The window describes itself once a second and at each step of a run. A thread writes the file, so a slow disk never
holds up the window or the run. The time in it is the time of the description, so a window that hangs shows as one.
"""
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import threading
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from .host_tab import write

logger = logging.getLogger(__name__)

LOOK = 1000                 # ms
DURING = 2.                 # s between two writes during a run
ALIVE = 8.                  # s until a run without news is confirmed
RESULTS = {'.dat', '.csv', '.vtk', '.vtu', '.vtm', '.szplt', '.plt', '.cgns', '.su2', '.stl'}
KINDS = dict(check='other', deformation='mesh')
WORDS = dict(check='Configuration check', direct='SU2 run', adjoint='Adjoint run', optimization='Optimization',
             deformation='Mesh deformation')


def utc(moment=None):
    """UTC text of an epoch time, or of now."""
    return datetime.fromtimestamp(time.time() if moment is None else moment, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def work(state='idle', kind='other', label='', cores=None, started=None):
    # SU2 may stop at a convergence limit long before its last iteration, so a share of the work is never known.
    return dict(state=state, kind=kind, label=label, percent=None, cores=cores, started=started)


# ---- the run -----------------------------------------------------------------------------------------------------
def begun(job):
    try:
        return utc(datetime.fromisoformat(job.started).timestamp())
    except (ValueError, TypeError, OSError, OverflowError):
        return None


def has_result(folder, report):
    """A file that the run itself wrote, other than its inputs and its history."""
    inputs = set(report.get('sha256') or ())
    history = Path(str(report.get('history_output') or 'history')).stem
    places = [folder, *(p for p in folder.iterdir() if p.is_dir() and not p.is_symlink())]
    return any(p.is_file() and p.suffix.lower() in RESULTS and p.relative_to(folder).as_posix() not in inputs
               and not p.stem.startswith((history, 'history')) for place in places for p in place.iterdir())


def not_a_number(lines):
    """The last row of the iteration table in the console holds nan or inf."""
    rows = [line for line in lines if re.match(r'\s*\|\s*\d+\s*\|', line)]
    cells = [c.strip().lower() for c in rows[-1].strip().strip('|').split('|')] if rows else []
    return any(re.fullmatch(r'[-+]?(nan|inf)(\(.*\))?', c) for c in cells)


def outcome(job, report):
    """('finished' or 'failed', label) of a run that ended with 'Finished'."""
    name = WORDS.get(report.get('mode'), 'SU2 run')
    if report.get('mode') != 'check':
        if not_a_number(job.tail):
            return 'failed', name+' diverged'
        try:
            if job.folder is None or not has_result(Path(job.folder), report):
                return 'failed', name+' ended without a result'
        except OSError:
            return 'failed', name+' ended, but its folder cannot be read'
    if job.limits:
        return 'finished', name+' ended at its iteration limit'
    return 'finished', name+' finished'


class Run:
    """The work of the job object of a window. The end of a run is judged once."""
    def __init__(self):
        self.judged = None
        self.latest = None      # the batch that ran last, when no other run came after it

    def __call__(self, window):
        job, batch = getattr(window, 'su2_job', None), getattr(window, 'su2_batch', None)
        if job is None:
            return work()
        report = getattr(job.files, 'report', None) or {}
        name = WORDS.get(report.get('mode'), 'SU2 run')
        about = dict(kind=KINDS.get(report.get('mode'), 'solve'), cores=report.get('ranks'), started=begun(job))
        if batch is not None and batch.active:
            self.latest = batch
        elif job.active or self.latest is not None and self.latest.job is not job:
            self.latest = None      # another run, or another project
        if self.latest is not None:
            return self.batch(self.latest, job, about)
        if job.active:
            position = job.progress.row()[2].replace(' · ', ', ')
            step = dict(Preparing='is being prepared', Stopping='is stopping', Finalizing='is ending').get(job.phase)
            return work('running', label=f'{name} {step}' if step else name+('' if position == '—' else ' · '+position), **about)
        if job.phase == 'Finished':
            if self.judged is None or self.judged[0] != (id(job), job.folder, job.started):
                self.judged = (id(job), job.folder, job.started), outcome(job, report)
            state, label = self.judged[1]
            return work(state, label=label, **about)
        if job.phase in ('Failed', 'Interrupted'):
            return work('failed', label=name+(' failed' if job.phase == 'Failed' else ' was interrupted'), **about)
        return work(label=name+' was stopped') if job.phase == 'Cancelled' else work()

    @staticmethod
    def batch(batch, job, about):
        status = batch.status()
        counts, total = status['counts'], status['total']
        ended, bad = counts.get('ENDED', 0), counts.get('ERROR', 0)
        if status['active']:
            place = next((i for i, row in enumerate(status['cases'], 1) if row['name'] == status['current']), ended+bad)
            position = job.progress.row()[2].replace(' · ', ', ')
            return work('running', label=f'Case {place} of {total}'+('' if position == '—' else ' · '+position),
                        **dict(about, kind='solve', cores=batch.ranks))
        about = dict(kind='solve', cores=batch.ranks)
        if bad:
            return work('failed', label=f'{bad} of {total} cases failed', **about)
        if ended == total:
            return work('finished', label=f'{total} cases finished', **about)
        return work(label=f'Batch ended after {ended} of {total} cases')


# ---- the window --------------------------------------------------------------------------------------------------
def question():
    """The text of a question on the screen, or None."""
    box = QApplication.activeModalWidget()
    if isinstance(box, QMessageBox):
        return (box.text().strip().splitlines() or [''])[0][:200]
    from .desktop_handoff import RevisionReview
    return box.windowTitle()[:200] if isinstance(box, RevisionReview) else None


def describe(window, run):
    """(file, title, unsaved, work) of this window now."""
    from .open_here import project
    path = project() if window is not None else None
    if path is None:
        file, title, unsaved = None, '', False
    else:
        temp = window._project.isTempProject
        mesh = (getattr(window, 'su2_handoff', None) or {}).get('filename')
        file = None if temp else str(path)
        title = (Path(mesh).stem if mesh else 'Unsaved project') if temp else path.stem
        unsaved = bool(window._unsavedForCommands())
    doing = run(window) if path is not None else work()
    if doing['state'] != 'running':
        if (text := question()) is not None:
            doing = work('waiting', label=text)
        elif getattr(window, 'su2_transform_busy', False):
            doing = work('running', kind='mesh', label='Reading or changing the mesh', cores=1)
    return file, title, unsaved, doing


class Writer(threading.Thread):
    """Writes the newest description: a change at once, during a run at most every 2 s, and at least every 8 s."""
    def __init__(self, path):
        super().__init__(name='su2flow-host-state', daemon=True)
        self.path, self.news = Path(path), threading.Condition()
        self.offered, self.written, self.at, self.ended, self.told = None, None, float('-inf'), False, False

    def offer(self, state):
        with self.news:
            self.offered = state
            self.news.notify()

    def wait_for(self, state, now):
        """Seconds until this state may be written, or None when there is no need."""
        old = self.written
        if old is None:
            return 0
        same = all(state[k] == old[k] for k in state if k != 'updated')
        running = state['work']['state'] == 'running'
        since = now-self.at
        if same:
            return 0 if running and since >= ALIVE and state['updated'] != old['updated'] else None
        if running and old['work']['state'] == 'running' and state['work']['started'] == old['work']['started']:
            return max(0, DURING-since)
        return 0

    def run(self):
        while True:
            with self.news:
                delay = self.wait_for(self.offered, time.monotonic()) if self.offered is not None else None
                if delay != 0 and not (self.ended and delay is not None):
                    if self.ended:
                        return
                    self.news.wait(delay)
                    continue
                state = self.offered
            try:
                write(self.path, json.dumps(state, ensure_ascii=False, indent=1).encode('utf8'))
                self.told = False
            except OSError:
                if not self.told:
                    logger.warning('%s could not be written', self.path, exc_info=True)
                self.told = True
                with self.news:
                    if self.ended:
                        return
                    self.news.wait(DURING)
                continue
            self.written, self.at = state, time.monotonic()

    def end(self):
        """Write the last news and stop. The file stays."""
        with self.news:
            self.ended = True
            self.news.notify()
        self.join(2)


class Reporter(QObject):
    def __init__(self, folder, tab):
        super().__init__()
        self.tab, self.judge, self.told = tab, Run(), False
        self.writer = Writer(folder/'state.json')
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.look)

    def look(self):
        from su2flow_ui.app import app
        from .open_here import project
        if app.window is not None and project() is None:
            return                  # between two projects
        try:
            file, title, unsaved, doing = describe(app.window, self.judge)
            self.told = False
        except Exception:           # a window that is just opening or closing
            if not self.told:
                logger.debug('This window could not be described', exc_info=True)
            self.told = True
            return
        self.writer.offer(dict(version=1, app='su2flow', pid=os.getpid(), tab=self.tab, file=file, title=title,
                               unsaved=unsaved, work=doing, updated=utc()))

    def begin(self):
        from .desktop_run import Job
        refresh = Job.refresh

        def told(job):
            refresh(job)
            self.look()             # the cores of a run are known before SU2 starts
        Job.refresh = told
        self.writer.start()
        self.look()
        self.timer.start(LOOK)

    def end(self):
        self.timer.stop()
        self.writer.end()


_reporter = None


def begin(folder, tab):
    global _reporter
    from PySide6.QtCore import QCoreApplication
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        logger.warning('The folder of this tab cannot be made', exc_info=True)
    _reporter = Reporter(folder, tab)
    QCoreApplication.instance().aboutToQuit.connect(_reporter.end)
    _reporter.begin()
