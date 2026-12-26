"""Case Tools dialog for the surface files of the current SU2 run."""
import csv
import logging
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .boundary_names import shown as plain_text
from . import surface_solution

logger = logging.getLogger(__name__)
COLUMNS = ('Boundary', 'Points in file', 'Coverage', 'Minimum', 'Maximum', 'Mean')
COMPARED = ('Field', 'Largest difference', 'Relative', 'Mesh point', 'File', 'Displayed solution')


def text(value):
    return '' if value is None else format(value, '.7g') if isinstance(value, float) else str(value)


def marker_rows(report, field):
    for row in report['markers']:
        values = row['fields'].get(field, {})
        yield (row['marker'], f"{row['in_file']} of {row['points']}", row['coverage'],
               *(values.get(k) for k in ('minimum', 'maximum', 'mean')))


def compare_rows(report):
    for name, row in sorted(report['fields'].items()):
        yield (name, row['maximum_difference'], row['relative'], row['point'], row['file'], row['solution'])


class SurfaceFiles(QDialog):
    read = Signal(int, object, object)      # request number, report, error

    def __init__(self, window):
        super().__init__(window)
        self.window_, self.report = window, None
        self.request, self.waiting = 0, False
        self.job = self.shown = None    # the running work and the slot for its report
        self.read.connect(self.arrived)
        self.finished.connect(self.halt)
        self.compared = None            # the solution of a shown comparison
        self.watch = QTimer(self)       # runs only while a comparison is shown
        self.watch.setInterval(300)
        self.watch.timeout.connect(self.outdated)
        self.api = surface_solution.commands(window)
        self.setWindowTitle('Surface files')
        self.resize(820, 480)
        self.files, self.zones, self.fields = QComboBox(), QComboBox(), QComboBox()
        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        form = QGridLayout()
        form.setColumnStretch(1, 1)
        self.zone_label = QLabel('Zone')
        for i, (label, box) in enumerate(((QLabel('File'), self.files), (self.zone_label, self.zones),
                                          (QLabel('Field'), self.fields))):
            form.addWidget(label, i, 0)
            form.addWidget(box, i, 1)
        self.check = QPushButton('Compare with displayed solution')
        self.save = QPushButton('Export table…')
        refresh, close = QPushButton('Refresh'), QPushButton('Close')
        row = QHBoxLayout()
        for button in (refresh, self.check, self.save):
            row.addWidget(button)
        row.addStretch()
        row.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.table)
        layout.addWidget(self.note)
        layout.addLayout(row)
        refresh.clicked.connect(self.refresh)
        close.clicked.connect(self.close)
        self.check.clicked.connect(self.compare)
        self.save.clicked.connect(self.export)
        self.files.activated.connect(self.load)
        self.zones.activated.connect(self.load)
        self.fields.currentIndexChanged.connect(self.show_field)
        self.refresh()

    def refresh(self):
        kept = self.files.currentText()
        self.files.clear()
        self.zones.clear()
        self.zones.addItems(list(getattr(self.window_, 'su2_blocks', None) or {}))
        several = self.zones.count() > 1
        self.zones.setVisible(several)
        self.zone_label.setVisible(several)
        try:
            self.files.addItems(self.api['results.surface_files.list']()['files'])
        except Exception as exc:
            return self.fail(exc)
        self.files.setCurrentIndex(max(0, self.files.findText(kept)))
        self.load()

    def fail(self, exc):
        logger.debug('surface file', exc_info=exc)
        self.halt()
        self.report = None
        self.fill((), ())
        self.note.setText(plain_text(exc))
        self.check.setEnabled(False)

    def load(self, *_):
        name = self.files.currentText()
        if not name:
            return self.fail(ValueError('This run has no surface files. Add SURFACE_CSV or '
                                        'SURFACE_PARAVIEW to the output files.'))
        self.report = None
        self.fill((), ())
        self.check.setEnabled(False)
        self.start(surface_solution.marker_report, self.inspected, f'Reading {name}…')

    def halt(self, *_):
        """Drop the running work. Its report no longer counts."""
        self.request += 1
        self.waiting = False
        if self.job is not None:
            self.job.stop.set()
        self.job = self.shown = None

    def start(self, report, shown, note):
        """Make ``report`` on a thread and give it, or the error, to ``shown``. A later request replaces it."""
        self.halt()
        try:
            job = surface_solution.take(self.window_, self.files.currentText(), self.zones.currentText() or None)
        except Exception as exc:
            return shown(None, exc)
        self.job, self.shown, self.waiting = job, shown, True
        self.note.setText(note)
        number, send = self.request, self.read.emit

        def work():             # sees the taken references only, no widget and no window
            result = error = None
            try:
                result = report(job)
            except surface_solution.Stopped:
                return
            except Exception as exc:
                error = exc
            try:
                send(number, result, error)
            except RuntimeError:
                pass            # the dialog was closed
        threading.Thread(target=work, name='su2-surface-file', daemon=True).start()

    def arrived(self, number, report, error):
        if number != self.request:
            return
        job, shown = self.job, self.shown
        self.job, self.shown, self.waiting = None, None, False
        if error is None:
            try:
                surface_solution.unchanged(self.window_, job)
            except ValueError as exc:
                report, error = None, exc
        shown(report, error)

    def inspected(self, report, error):
        if error is not None:
            return self.fail(error)
        self.report = report
        kept = self.fields.currentText()
        self.fields.blockSignals(True)
        self.fields.clear()
        self.fields.addItems(report['fields'])
        self.fields.setCurrentIndex(max(0, self.fields.findText(kept)))
        self.fields.blockSignals(False)
        self.show_field()

    def show_field(self, *_):
        if self.report is None:
            return
        if self.waiting:                # choosing a field cancels a comparison
            self.halt()
        self.check.setEnabled(True)
        self.fill(COLUMNS, marker_rows(self.report, self.fields.currentText()))
        self.note.setText('Means are weighted by boundary length in 2D and area in 3D, in mesh units. The solver writes '
                          'only the boundaries selected for surface files. Values are shown for complete boundaries.')

    def compare(self):
        self.check.setEnabled(False)
        self.start(surface_solution.difference_report, self.differences,
                   f'Comparing {self.files.currentText()}… Choose another field to cancel.')

    def differences(self, report, error):
        self.check.setEnabled(True)
        if error is not None:
            logger.debug('surface file', exc_info=error)
            self.note.setText(plain_text(error))
            return
        self.fill(COMPARED, compare_rows(report))
        self.compared = getattr(self.window_, 'su2_solution', None)
        self.watch.start()
        self.note.setText(f'{self.source()} Differences include the rounding of the file format. '
                          'Select a field to return to the boundary table.')

    def source(self):
        """What the shown comparison was made with."""
        from .desktop_series import times
        time = times(self.window_)['selected']
        zone = f', {self.zones.currentText()},' if self.zones.count() > 1 else ''
        return (f'Compared {self.files.currentText()}{zone} with the solution '
                + ('without a recorded time.' if time is None else f'at {time} s.'))

    def outdated(self):
        """Close a comparison once another solution, time or zone is displayed. True when it was closed."""
        if not self.watch.isActive() or getattr(self.window_, 'su2_solution', None) is self.compared:
            return False
        self.show_field()
        self.note.setText('The displayed solution changed, so the comparison was closed. Compare again for the '
                          f'new one. {self.note.text()}')
        return True

    def fill(self, columns, rows):
        self.watch.stop()               # compare() starts it again
        self.compared = None
        rows = list(rows)
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                item = QTableWidgetItem(text(value))
                item.setToolTip(item.text())
                self.table.setItem(i, j, item)
        from .button_state import state
        state(self.save,'' if rows else 'There is no table to export yet.')

    def export(self):
        if self.outdated():
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Export table', 'surface_table.csv', 'CSV (*.csv)')
        if not path:
            return
        try:
            root = Path(self.window_.su2_job.folder).resolve()
            if Path(path).resolve().is_relative_to(root):
                raise ValueError('Choose a folder outside the run output.')
            with open(path, 'w', encoding='utf-8', newline='') as stream:
                out = csv.writer(stream)
                out.writerow([self.table.horizontalHeaderItem(j).text() for j in range(self.table.columnCount())])
                for i in range(self.table.rowCount()):
                    out.writerow([self.table.item(i, j).text() for j in range(self.table.columnCount())])
        except (OSError, ValueError) as exc:
            self.note.setText(plain_text(exc))


def browse(window):
    dialog = SurfaceFiles(window)
    dialog.setAttribute(Qt.WA_DeleteOnClose)
    dialog.show()
    return dialog


def install(cls):
    init = cls.__init__

    def setup(window):
        init(window)
        window._ui.menuCaseTools.addAction('Surface files…', lambda: browse(window))
    cls.__init__ = setup
