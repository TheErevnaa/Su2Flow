"""One message in the main window when a run has ended: finished, stopped or failed, how far and how long.

It lies over the view of every page and goes with a click in the view, with Close, or when the next run starts.
The result of a finished calculation loads by itself (run_result_card), so the message has no button for it. The chart viewer
takes the view with its own header: the message leaves for it and stays under Notifications.
The end of Job._ended calls it, where the Project signal of the end of a run is sent too.
"""
from datetime import datetime

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .boundary_names import shown

NAMES = dict(direct='Calculation', check='Case check', deformation='Mesh deformation', adjoint='Adjoint calculation',
             optimization='Optimization')
OWN_PAGE = ('deformation', 'adjoint', 'optimization')       # these run on the page Run Optimization
TOP, WIDTH = 52, 520                                        # below the bar with the view buttons


def duration(seconds):
    seconds = int(seconds)
    if seconds < 1:
        return 'less than 1 s'
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f'{hours} h {minutes} min'
    return f'{minutes} min {seconds} s' if minutes else f'{seconds} s'


def position(progress):
    """'time step 10, iteration 537', or '' before SU2 reports one."""
    names = {'Time_Iter': 'time step', 'Outer_Iter': 'outer iteration', 'Inner_Iter': 'iteration'}
    parts = [progress.design.replace('DSN_', 'design ')] if progress.design else []
    parts += [f'{names[key]} {value}' for key, value in progress.iterations.items() if key in names]
    return ', '.join(parts)


def message(job, now=None):
    """(state, title, text) of the run that has ended, or None when there is nothing to say."""
    report = job.files.report if job.files is not None else {}
    state = {'Finished': 'finished', 'Cancelled': 'stopped', 'Failed': 'failed', 'Interrupted': 'failed'}.get(job.phase)
    if state is None or report.get('batch'):        # a batch has one message at its end
        return None
    title = f"{NAMES.get(report.get('mode'), 'Calculation')} {state}"
    at = position(job.progress)
    try:
        spent = duration(max(0, ((now or datetime.now())-datetime.fromisoformat(job.started)).total_seconds()))
    except (TypeError, ValueError):
        spent = ''
    parts = [f'Last {at}' if at else '', f'Time taken {spent}' if spent else '']
    text = '. '.join(filter(None, parts))
    text += '.' if text else ''
    if state == 'failed':
        from .run_page import first_error
        found = first_error(job.tail)
        text = ' '.join(filter(None, (found[0].rstrip('.')+'.' if found else 'The console shows the reason.', text)))
    elif state == 'finished' and job.limits:
        state = 'limit'
        text += ' The iteration limit was reached. Check the residuals.'
    return state, title, shown(text.strip())


class Notice(QFrame):
    """The message. Its place is over the view, so no page moves."""

    def __init__(self, window):
        super().__init__(window.centralWidget())
        self.window_ = window
        self.menu = ''
        self.view = None
        self.watched = set()
        self.setObjectName('runFinished')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 10, 10)
        row.setSpacing(12)
        words = QVBoxLayout()
        self.title, self.text = QLabel(objectName='runFinishedTitle'), QLabel(objectName='runFinishedText', wordWrap=True)
        for label in (self.title, self.text):
            label.setTextFormat(Qt.TextFormat.PlainText)
            words.addWidget(label)
        row.addLayout(words, 1)
        self.show_button = QPushButton(objectName='runFinishedShow')
        self.close_button = QPushButton('Close', objectName='runFinishedClose')
        for button in (self.show_button, self.close_button):
            button.setAutoDefault(False)
            row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.show_button.clicked.connect(self._open)
        self.close_button.clicked.connect(self.hide)
        self.parentWidget().installEventFilter(self)
        from su2flow_ui.view.results.graphics import viewport_framing
        viewport_framing.addClearListener(self._moved)      # an options panel opened, moved or closed
        self.destroyed.connect(lambda _=None, moved=self._moved: viewport_framing.removeClearListener(moved))
        self.hide()

    def tell(self, state, title, text, menu):
        from su2flow_ui.view.theming import status_colors as colors
        edge = {'finished': colors.success, 'failed': colors.danger}.get(state, colors.warning)()
        self.setStyleSheet(f"#runFinished {{ background: {colors.token('bg.input')}; border: 1px solid {colors.token('border')}; "
                           f'border-left: 5px solid {edge}; }} #runFinishedTitle {{ font-weight: bold; }}')
        self.title.setText(title)
        self.text.setText(text)
        self.text.setVisible(bool(text))
        self.menu = menu
        self.show_button.setText('Show Run')
        self.show_button.setVisible(bool(menu))
        viewer = self.window_.findChild(QFrame, 'shell.chartViewer')
        if viewer is not None and viewer.isVisible():
            return
        self.show()
        self.place()

    def _area(self):
        """The view, so that the message does not cover the page beside it. The whole window without a wide view."""
        host = self.parentWidget()
        try:
            view = self.window_.renderingView()
            if view.isVisible() and view.width() >= WIDTH//2:
                if view is not self.view:
                    view.installEventFilter(self)
                    self.view = view
                corner = view.mapTo(host, QPoint(0, 0))
                from su2flow_ui.view.results.graphics import viewport_framing
                free = viewport_framing.clearInViewport()   # between the panels that lie on the view
                if free is not None and WIDTH//2 <= free.w < view.width() and free.x >= 0:
                    return corner.x()+int(free.x), max(0, corner.y()), int(free.w)
                return corner.x(), max(0, corner.y()), view.width()
        except (AttributeError, RuntimeError):
            pass
        return 0, 0, host.width()

    def _watch(self):
        """Follow clicks in the view that is shown now. The parts of the view get them, not the view itself."""
        try:
            view = self.window_.renderingView()
            parts = [view, *view.findChildren(QWidget)]
        except (AttributeError, RuntimeError):
            return
        for part in parts:
            if part not in self.watched:
                self.watched.add(part)
                part.installEventFilter(self)

    def _moved(self):
        if self.isVisible():
            QTimer.singleShot(0, self, self.place)

    def place(self):
        self._watch()
        host = self.parentWidget()
        left, top, room = self._area()
        width = min(WIDTH, room-20)
        self.layout().activate()
        height = max(self.layout().totalHeightForWidth(width), self.layout().totalMinimumSize().height())
        x = max(0, min(left+(room-width)//2, host.width()-width))
        self.setGeometry(x, max(0, min(top+TOP, host.height()-height)), width, height)
        self.raise_()

    def eventFilter(self, part, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            self._moved()                                   # the other parts of the window have their place by then
        elif event.type() == QEvent.Type.MouseButtonPress and part in self.watched:
            self.hide()                                     # the click still does its work in the view
        return False

    def _open(self):
        self.hide()
        self.window_.navigateToMenu(self.menu)


def say(window, state, title, text, menu):
    """The message, the entry under Notifications and the mark in the task bar."""
    notice = getattr(window, 'su2_finish', None)
    if notice is None:
        notice = window.su2_finish = Notice(window)
    notice.tell(state, title, text, menu)
    widgets = getattr(window, '_statusWidgets', None)
    if widgets is not None:
        widgets.notify(f'{title}. {text}'.strip())
    QApplication.alert(window)


def ended(job):
    window = job.window
    found = message(job) if getattr(window, 'su2_job', None) is job else None
    if found is None:
        return
    mode = job.files.report.get('mode') if job.files is not None else None
    results = found[0] in ('finished', 'limit') and mode in (None, 'direct')
    say(window, *found, '' if results else 'MENU_OPTIMIZATION_RUN' if mode in OWN_PAGE else
        'MENU_SOLUTION_RUN')


def batch_ended(window, run):
    """One message for all cases of a batch."""
    counts = run.status()['counts']
    done, failed, total = counts.get('ENDED', 0), counts.get('ERROR', 0), len(run.cases)
    state = 'failed' if failed else 'stopped' if run.stopping or done < total else 'finished'
    text = f'{done} of {total} cases finished' + (f', {failed} failed' if failed else '') + '.'
    if done < total and run.message not in ('', 'Finished.', 'Stopped.'):
        text += ' ' + run.message
    title = 'Batch finished with failed cases' if failed and not run.stopping else 'Batch ' + ('stopped' if state == 'failed' else state)
    say(window, state, title, shown(text), 'MENU_SOLUTION_RUN')


def close(window):
    notice = getattr(window, 'su2_finish', None)
    if notice is not None:
        notice.hide()


def install(job_class):
    end, start, reset = job_class._ended, job_class.start, job_class._reset

    def after(job, task):
        end(job, task)
        ended(job)

    def begin(job, *args, **kwargs):
        task = start(job, *args, **kwargs)          # a refused start leaves the message where it is
        close(job.window)
        return task

    def empty(job):
        reset(job)
        close(job.window)                           # another mesh or project
    job_class._ended, job_class.start, job_class._reset = after, begin, empty
