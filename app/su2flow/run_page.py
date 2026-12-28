"""The Run page of SU2: state, last iteration and run folder, the folded Details, and what Stop does."""
from pathlib import Path
import re
import signal

from PySide6.QtCore import QEvent, QObject, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget)

from .boundary_names import shown

ADJOINT = ('This case is set to an adjoint run. Start it under Optimization > Run Optimization, or set the problem '
           'to Direct under Optimization.')
OPEN_RUN = 'Open Run Optimization'
SAVES = 'Stops now. The solver ends its iteration and writes its files. This can take minutes.'
KINDS = {'ELASTICITY': 'Structure', 'HEAT_EQUATION': 'Heat', 'MULTIPHYSICS': 'Coupled zones'}


def kind(case):
    """What the one solver works on in this case."""
    return KINDS.get(case.get('SOLVER').value, 'Flow')


def _report(job):
    return job.files.report if job.files else {}


# ---------------------------------------------------------------- Stop
def kept(job):
    """What stays of a run that does not write its files when it is stopped."""
    from .desktop_force_stop import last_restart
    report = _report(job)
    if report.get('mode') in ('check', 'deformation'):
        return 'Files that the solver has written stay.'
    saved = last_restart(job.folder, report) if job.folder else None
    if saved is None:
        if report.get('mode') == 'optimization':
            return 'The files of the finished design steps stay.'
        return 'Nothing is kept: the solver has not written a restart file yet.'
    number = (job.progress.restart or (None, None))[1]
    if number is None:
        return f'Files that the solver has written stay. The last restart file is {saved[0]}.'
    step = 'time step' if report.get('time_domain') or report.get('zone_steps') else 'iteration'
    return f'Files that the solver has written stay. The last is from {step} {number}.'


def stop_hint(job):
    """What a press on Stop now does for this run. A steady run is asked to save first (run_su2.stop_signal)."""
    from .run_su2 import stop_signal
    mode = _report(job).get('mode')
    if not job.folder:
        return 'Stops the run.'
    if mode in ('direct', 'adjoint', 'optimization') and stop_signal(Path(job.folder), mode) == signal.SIGTERM:
        return SAVES
    return 'Stops now. ' + kept(job)


def stop_said(job):
    return 'Stop requested. ' + stop_hint(job).removeprefix('Stops now. ')


def stopped_by_you(job, steps=None):
    """The line after a wanted stop. ``steps``: the time steps that a run in time keeps for Continue."""
    if steps is not None:
        refused = _report(job).get('zone_steps', {}).get('refused')
        if refused:
            return f'Stopped by you. SU2 has written its files up to time step {steps - 1}. The result can be shown. {refused}'
        return (f'Stopped by you. SU2 has written its files up to time step {steps - 1}. The result can be shown, '
                f'and Continue goes on with time step {steps}.')
    if _report(job).get('mode') != 'optimization':
        if not getattr(job, 'saved_stop', False):
            return 'Stopped by you.'
        number = next(reversed(list(job.progress.iterations.values())), None)
        return ('Stopped by you. SU2 saved its files at the last iteration'
                + ('' if number is None else f' ({number})') + ('. The result can be shown.' if _report(job).get('time_domain')
                   else '. The result can be shown and continued.'))
    try:
        lines = (Path(job.folder)/'history_project.csv').read_text(encoding='utf8', errors='replace').splitlines()
    except (OSError, TypeError):
        lines = []
    done = len([line for line in lines[1:] if line.strip()])
    return f'Stopped by you, design {done} was finished.' if done else 'Stopped by you, no design was finished.'


def still_running(job):
    """What has not ended yet, for the box that waits."""
    if job.process is None:
        return 'The solver has not started yet. The run is still being prepared.'
    design = job.progress.design
    if _report(job).get('mode') == 'optimization':
        return 'Still running: the optimization script and the solver' + (f' of design {design}.' if design else '.')
    return 'Still running: the solver of this run.'


# ---------------------------------------------------------------- the three lines
def first_error(lines):
    """(first error line of SU2, the whole error block) of a failed run, or None."""
    lines = [line.rstrip() for line in lines]
    for at, line in enumerate(lines):
        if line.startswith('Error in '):
            block = [line]
            for more in lines[at+1:at+30]:
                block.append(more)
                if 'Error Exit' in more:
                    break
            return next((x.strip() for x in block[1:] if x.strip() and not x.startswith('---')), line), block
    for line in lines:
        if line.startswith(('Run failed', 'SU2 job failed')) or line.split(':', 1)[0].endswith(('Error', 'Exception')):
            return line, [line]
    return None


def last_iteration(progress):
    """'Inner 200 · rms[Rho] = -5.3', or '' before SU2 reports an iteration."""
    parts = [progress.design] if progress.design else []
    parts += [f"{key.replace('_Iter', '')} {value}" for key, value in progress.iterations.items()]
    if parts and progress.residual:
        parts.append(' = '.join(progress.residual))
    return ' · '.join(parts)


def _line(name, height=1):
    label = QLabel()
    label.setObjectName(name)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    label.setMinimumWidth(0)
    label.setFixedHeight(height*label.fontMetrics().lineSpacing() + 4)     # the buttons below never move
    return label


class StatusLines(QObject):
    """The state on the first line and the error below it, shortened to the width, so the state is never cut off."""

    def __init__(self, label):
        super().__init__(label)
        self.label, self.state, self.error = label, '', ''
        label.installEventFilter(self)

    def say(self, state, error):
        self.state, self.error = state, ' '.join(error.split())
        self.write()

    def write(self):
        label = self.label
        label.setAlignment(Qt.AlignmentFlag.AlignLeft |
                           (Qt.AlignmentFlag.AlignTop if self.error else Qt.AlignmentFlag.AlignVCenter))
        if not self.error:
            label.setText(self.state)
            return
        room = max(0, label.contentsRect().width() - 2*label.margin() - 4)
        label.setText(self.state + '\n' + label.fontMetrics().elidedText(self.error, Qt.TextElideMode.ElideRight, room))

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and self.error:
            self.write()
        return False


def arrange(page):
    """State, last iteration and run folder in the Process group. The rest is in the folded Details."""
    from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
    ui = page._ui
    form = ui.timeConditionLayout
    group = ui.groupBox_2

    details = CollapsibleGroup('Details', 'su2RunDetails', group)
    body = QWidget(details)
    box = QVBoxLayout(body)
    box.setContentsMargins(0, 0, 0, 0)
    start = QFormLayout()
    box.addLayout(start)
    form.takeRow(0)                             # process number and start time
    form.takeRow(0)
    start.addRow(ui.label_2, ui.id)
    start.addRow(ui.label_3, ui.createTime)
    for at in range(ui.verticalLayout_5.count()):
        row = ui.verticalLayout_5.itemAt(at).layout()
        if row is not None:
            row.removeWidget(page.expandStatusTable)
    ui.verticalLayout_5.removeWidget(page.statusTable)
    expand = QHBoxLayout()
    expand.addStretch(1)
    expand.addWidget(page.expandStatusTable)
    box.addLayout(expand)
    box.addWidget(page.statusTable)
    details.setBodyWidget(body)

    ui.status.setWordWrap(True)
    ui.status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    ui.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    ui.status.setFixedHeight(2*ui.status.fontMetrics().lineSpacing() + 4)
    page.su2_status = StatusLines(ui.status)
    iteration, folder = _line('su2LastIteration'), _line('su2RunFolder')
    folder.setTextFormat(Qt.TextFormat.RichText)
    folder.linkActivated.connect(lambda path: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
    rows = (QLabel('Last iteration'), iteration, QLabel('Run folder'), folder)
    form.addRow(rows[0], iteration)
    form.addRow(rows[2], folder)
    ui.verticalLayout_5.addWidget(details)

    adjoint = QWidget(ui.groupBox_3)
    adjoint.setObjectName('su2AdjointCase')
    column = QVBoxLayout(adjoint)
    column.setContentsMargins(0, 0, 0, 0)
    note = QLabel(ADJOINT, wordWrap=True)
    note.setMinimumWidth(0)
    button = QPushButton(OPEN_RUN)
    button.clicked.connect(lambda _=False: open_run())
    column.addWidget(note)
    column.addWidget(button)
    adjoint.hide()
    ui.verticalLayout_6.insertWidget(0, adjoint)
    page.su2_details, page.su2_rows, page.su2_adjoint, page.su2_batch_shown = details, rows, adjoint, False


def open_run():
    from su2flow_ui.app import app
    app.window.navigateToMenu('MENU_OPTIMIZATION_RUN')


def show(page):
    """Renew the three lines, the adjoint note and the hint of Stop."""
    from su2flow_ui.app import app
    from su2flow_ui.view.solution.run.process_information_page import RunningMode
    job = getattr(app.window, 'su2_job', None)
    if job is None or not hasattr(page, 'su2_details'):
        return
    batch = page._runningMode == RunningMode.BATCH_RUNNING_MODE
    if batch != page.su2_batch_shown:           # the list of the batch cases is the table
        page.su2_batch_shown = batch
        page.su2_details.setCollapsed(not batch)
    for widget in page.su2_rows:
        widget.setVisible(not batch)
    document = getattr(app.window, 'su2_document', None)
    problem = document.session.case.get('MATH_PROBLEM').value if document else None
    page.su2_adjoint.setVisible(not batch and str(problem).endswith('ADJOINT'))
    if job.active:
        page._ui.cancelCalculation.setToolTip(stop_hint(job))
    if batch:
        page.su2_status.error = ''                 # the batch writes the status line itself
        return
    iteration, folder = page.su2_rows[1], page.su2_rows[3]
    text = shown(last_iteration(job.progress)) or '—'
    iteration.setText(text)
    iteration.setToolTip(text)
    path = str(job.folder or '')
    folder.setText(f'<a href="{Path(path).as_posix()}">{Path(path).name}</a>' if path else '—')
    folder.setToolTip(path)
    error, tip = '', ''
    found = first_error(job.tail) if job.phase in ('Failed', 'Interrupted') else None
    if found:
        # The line of the state already says that the run failed.
        error = re.sub(r'^(?:Run failed|SU2 job failed)\s*(?:·|:)?\s*', '', shown(found[0]))
        tip = shown('\n'.join(found[1]))
    page.su2_status.say(job.phase, error)
    page._ui.status.setToolTip(tip)


def buttons(page, job):
    """One button ends a run: Stop now. It says Stopping at once."""
    ui = page._ui
    stopping = job.active and job.phase == 'Stopping'
    ui.cancelCalculation.setText('Stopping…' if stopping else 'Stop now')
    ui.saveAndStopCalculation.setVisible(False)


def warn(owner, exc):
    """A refused start. The adjoint case leads to the page that runs it."""
    text = str(exc)
    if ADJOINT not in text:
        QMessageBox.warning(owner, 'Run', shown(exc))
        return
    box = QMessageBox(QMessageBox.Icon.Warning, 'Run', shown(text), parent=owner)
    button = box.addButton(OPEN_RUN, QMessageBox.ButtonRole.ActionRole)
    box.addButton(QMessageBox.StandardButton.Close)
    box.exec()
    if box.clickedButton() is button:
        open_run()


def install(page):
    init = page.__init__

    def setup(self, *args, **kwargs):
        init(self, *args, **kwargs)
        if hasattr(self, 'statusTable'):
            arrange(self)
    page.__init__ = setup
