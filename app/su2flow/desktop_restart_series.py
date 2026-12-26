"""Join the files of restarted unsteady runs for the SU2 solution times dialog."""
from pathlib import Path

from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QGridLayout, QGroupBox, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .boundary_names import shown
from .restart_series import iteration, join

FILTER = 'Result files (*.dat *.csv *.vtk *.vtu *.pvtu *.szplt *.vtm *.cgns)'


class Segment(QGroupBox):
    """One run: its files, its time step and the iteration it restarted from."""
    def __init__(self, parent, paths, first_run):
        super().__init__(parent)
        self.paths, self.first_run = list(paths), first_run
        grid = QGridLayout(self)
        self.files = QLabel(wordWrap=True)
        choose = QPushButton('Choose files…')
        choose.clicked.connect(self.browse)
        self.step, self.restart = QLineEdit(), QLineEdit()
        for row, (label, box, name) in enumerate((('Time step (s)', self.step, 'time step'),
                                                  ('Restart iteration', self.restart, 'restart iteration')), 1):
            text = QLabel(label)
            text.setBuddy(box)
            box.setAccessibleName(name)
            grid.addWidget(text, row, 0)
            grid.addWidget(box, row, 1)
            if box is self.restart:
                self.restart_label = text
        self.restart.setToolTip('RESTART_ITER of this run. Leave empty to start at its first file.')
        self.restart.setVisible(not first_run)
        self.restart_label.setVisible(not first_run)
        self.error = QLabel(wordWrap=True)
        self.error.setObjectName('segmentError')
        self.remove = QPushButton('Remove run')
        self.remove.setVisible(not first_run)
        grid.addWidget(self.files, 0, 0)
        grid.addWidget(choose, 0, 1)
        grid.addWidget(self.error, 3, 0)
        grid.addWidget(self.remove, 3, 1)
        grid.setColumnStretch(1, 1)
        self.show_files()

    def show_files(self):
        names = [Path(p).name for p in self.paths]
        self.files.setText('No files' if not names else names[0] if len(names) == 1 else
                           f'{len(names)} files, {names[0]} to {names[-1]}')
        self.files.setToolTip('\n'.join(self.paths))

    def browse(self):
        paths, _ = QFileDialog.getOpenFileNames(self, 'Files of this run', '', FILTER)
        if paths:
            self.paths = paths
            self.show_files()

    def value(self):
        """The segment for restart_series.join. The entry stays as typed when it is refused."""
        from .series import time_key
        self.error.clear()
        try:
            if not self.paths:
                raise ValueError('Choose the solution files of this run.')
            for path in self.paths:
                iteration(path)
            try:
                step = time_key(self.step.text())
            except (ValueError, ArithmeticError):
                raise ValueError('Enter one time step in seconds.') from None
            text = self.restart.text().strip()
            if text and not (text.isascii() and text.isdigit()):
                raise ValueError('Enter one whole number as the restart iteration.')
            return dict(step=step, files=self.paths, first=int(text) if text else None)
        except ValueError as exc:
            self.error.setText(shown(exc))
            raise


class RestartedRuns(QDialog):
    def __init__(self, parent, paths, step='', join=join):
        super().__init__(parent)
        self.setWindowTitle('Join restarted runs')
        self.joined, self.join = None, join
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('List the runs in the order they were made. A restarted run replaces the older '
                                'frames from its first file onward.', wordWrap=True))
        area = QScrollArea(widgetResizable=True)
        body = QWidget()
        self.rows = QVBoxLayout(body)
        self.rows.addStretch()
        area.setWidget(body)
        layout.addWidget(area)
        self.segments = []
        self.add(paths).step.setText(step)
        add = QPushButton('Add restarted run')
        add.clicked.connect(lambda: self.add(()))
        layout.addWidget(add)
        self.message = QLabel(wordWrap=True)
        layout.addWidget(self.message)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.add(())
        self.resize(560, 520)

    def add(self, paths):
        segment = Segment(self, paths, not self.segments)
        segment.remove.clicked.connect(lambda: self.drop(segment))
        # A restarted run normally keeps the time step.
        if self.segments:
            segment.step.setText(self.segments[-1].step.text())
        self.segments.append(segment)
        self.rows.insertWidget(self.rows.count() - 1, segment)
        self.number()
        return segment

    def drop(self, segment):
        self.segments.remove(segment)
        self.rows.removeWidget(segment)
        segment.hide()
        segment.deleteLater()
        self.number()

    def number(self):
        for i, segment in enumerate(self.segments, 1):
            segment.setTitle('Run 1' if i == 1 else f'Run {i} (restarted)')

    def accept(self):
        self.message.clear()
        values = []
        for segment in self.segments:       # every run shows its own error
            try:
                values.append(segment.value())
            except ValueError:
                pass
        if len(values) != len(self.segments):
            return
        try:
            self.joined = self.join(values)
        except ValueError as exc:
            self.message.setText(shown(exc))
            return
        super().accept()
