"""The waiting dialog after Stop, with Force Stop for a solver that does not end.

It never blocks the window. It opens with the press, shows while the stopped run has not ended and it
closes by itself. A steady run may take as long as it needs to write its files.
Force Stop calls run_control.force_stop, as run.kill of the API does: only the
processes of this run are ended.
"""
import asyncio
import time
from datetime import datetime
from itertools import product

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMessageBox

from shiboken6 import isValid

from widgets.progress_dialog import ProgressDialog

from . import run_control
from .output_names import restart_stem
from .run_su2 import restart_names

TITLE = 'Calculation Canceling'
WAITING = ('Waiting for the solver to end its iteration or time step and write its files.\nThis can take minutes on a large mesh.\n'
           '"Force Stop" does not wait and can damage the restart file.')
ENDING = 'Ending the solver of this run…'
POLL_MS = 250
SLOW = 10.          # s after which the box says what is still running


def last_restart(folder, report):
    """(name, time) of the newest restart file this run has written, or None."""
    inputs, found = set(report.get('sha256', {})), []
    # An optimization runs every design step in folders of its own.
    places = [folder, *folder.glob('DESIGNS/DSN_*/*/')]
    for name, place in product(restart_names(report, folder), places):
        try:
            stem = restart_stem(name)
        except (TypeError, ValueError):
            continue
        parent, _, base = stem.rpartition('/')
        try:
            paths = list((place/parent).iterdir())
        except OSError:
            continue
        for path in paths:
            where = path.relative_to(folder).as_posix()
            if path.name.startswith(base) and path.suffix in ('.dat', '.csv') and where not in inputs:
                try:
                    found.append((path.stat().st_mtime, where if place != folder else path.name))
                except OSError:
                    continue
    if not found:
        return None
    when, name = max(found)
    return name, datetime.fromtimestamp(when)


def question(job):
    report = job.files.report if job.files else {}
    saved = last_restart(job.folder, report) if job.folder else None
    lost = (f'The last restart file, {saved[0]}, was written at {saved[1]:%H:%M:%S on %d %b %Y}. '
            'All iterations after it are lost.' if saved else
            # The SU2 scripts rename the restart files of a finished design step.
            'No restart file of the design step that runs now was found. The iterations of this step are lost. '
            'The files of the finished design steps are kept.' if report.get('mode') == 'optimization' else
            'This run has not written a restart file yet. All its iterations are lost.')
    return (f'End the solver now?\n\n{lost}\nIf the solver is writing its restart file now, that file '
            'is damaged and cannot be used to continue.')


class ForceStopDialog(ProgressDialog):
    def __init__(self, parent, window):
        super().__init__(parent, TITLE, autoCloseOnCancel=False)
        self.setObjectName('su2ForceStop')
        self.setWindowModality(Qt.WindowModality.NonModal)
        self._window, self._job, self._task = window, window.su2_job, window.su2_job.task
        self._box = self._ending = None
        self._since = time.monotonic()
        self.setLabelText(WAITING)
        self.showCancelButton('Force Stop')
        self.cancelClicked.connect(self._ask)
        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self.follow)
        self._poll.start()

    def reject(self):
        """Escape keeps the dialog: it is the only place with Force Stop."""

    def pending(self):
        """The stopped run is still the run of the window and has not ended."""
        job = self._job
        return self._window.su2_job is job and job.task is self._task and job.active and not job._solver_ended()

    def follow(self):
        if not self.pending():
            self._poll.stop()
            if self._box is not None:
                self._box.close()
            self.done(0)                # close() would ask reject(), which keeps the dialog
            self.deleteLater()
            return
        if not self.isVisible():
            self.show()                 # not open(): the window stays usable
        if self._since is not None and time.monotonic()-self._since >= SLOW and self._ui.label.text() == WAITING:
            from .run_page import still_running
            self._since = None
            self.setLabelText(WAITING+'\n'+still_running(self._job))

    def _ask(self):
        self._box = box = QMessageBox(QMessageBox.Icon.Warning, 'Force Stop', question(self._job),
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setWindowModality(Qt.WindowModality.NonModal)
        box.finished.connect(self._answered)
        box.show()

    def _answered(self, answer):
        box, self._box = self._box, None
        if box is not None:
            box.deleteLater()
        if answer == QMessageBox.StandardButton.Yes and self.pending():
            self.setLabelText(ENDING)
            self._ending = asyncio.ensure_future(self._force())
        else:
            self._ui.button.setEnabled(True)

    async def _force(self):
        try:
            result = await run_control.force_stop(self._window, run_control.KILL_WAIT)
        except Exception as exc:  # noqa: BLE001 - shown to the user
            result = dict(ended=False, reason=str(exc), remaining=0)
        if result['remaining']:
            self._job.log(f"{result['remaining']} MPI processes of this run were still seen after the forced stop.")
        if result['ended'] or not self.pending():
            return self.follow()
        self.setLabelText(result['reason'] or 'The solver was ended. Waiting for the run to close.')
        self._ui.button.setEnabled(True)


def watch(parent, window):
    """After an accepted Stop: one dialog for each run."""
    old = getattr(window, 'su2_force_stop', None)
    if old is not None and isValid(old) and old.pending():
        return old
    dialog = window.su2_force_stop = ForceStopDialog(parent, window)
    dialog.follow()
    return dialog
