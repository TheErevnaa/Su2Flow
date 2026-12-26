"""The list of input files on the Run page, and the question when a run misses one."""
from pathlib import Path

from PySide6.QtWidgets import (QFileDialog, QGridLayout, QGroupBox, QInputDialog, QLabel, QMessageBox, QPushButton,
                               QSizePolicy)

from . import input_folder
from .boundary_names import shown as plain_text

OTHER = 'Another file…'
STATE = dict(missing='Not found', unclear='Different files have this name. Choose one.', optional='Not found. The solver can run without it.')


def size_text(size):
    for unit in ('B', 'KB', 'MB'):
        if size < 1024:
            return f'{size:.0f} {unit}' if unit == 'B' or size >= 10 else f'{size:.1f} {unit}'
        size /= 1024
    return f'{size:.1f} GB'


def facts(path):
    from datetime import datetime
    state = Path(path).stat()
    return f'{size_text(state.st_size)} · {datetime.fromtimestamp(state.st_mtime):%Y-%m-%d %H:%M}'


def choose(owner, case, name, choices=()):
    """Ask for the file that is used under this name. True when one was chosen."""
    start = str(input_folder.memory(case).folder or '')
    if choices:
        texts = [f'{path}   {facts(path)}' for path in choices]
        text, ok = QInputDialog.getItem(owner, 'Input File', f'Which file is {name}?', [*texts, OTHER], 0, False)
        if not ok:
            return False
        if text != OTHER:
            input_folder.choose_file(case, name, choices[texts.index(text)])
            return True
        start = str(Path(choices[0]).parent)
    ending = Path(name).suffix
    path, _ = QFileDialog.getOpenFileName(owner, f'Choose {name}', start,
                                          f'{ending[1:].upper()} (*{ending});;All files (*)' if ending else 'All files (*)')
    if not path:
        return False
    input_folder.choose_file(case, name, path)
    return True


def choose_missing(owner, case, exc):
    """After a refused start: name each file and open its choice. False when the person stops."""
    for name in exc.names:
        box = QMessageBox(QMessageBox.Icon.Warning, 'Run', plain_text(f'The input file {name} was not found.'),
                          QMessageBox.StandardButton.Cancel, owner)
        box.setInformativeText(plain_text('Looked in\n'+'\n'.join(map(str, exc.places))) if exc.places else '')
        browse = box.addButton('Browse…', QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(browse)
        box.exec()
        if box.clickedButton() is not browse or not choose(owner, case, name):
            return False
    return all(choose(owner, case, name, paths) for name, paths in exc.choices.items())


class InputFiles(QGroupBox):
    def __init__(self, parent):
        super().__init__('Input Files', parent)
        self.setObjectName('inputFiles')
        self.grid = QGridLayout(self)
        self.grid.setColumnStretch(0, 1)
        self.shown = None

    def refresh(self):
        from su2flow_ui.app import app
        window = app.window
        try:
            rows = input_folder.overview(window)
        except Exception as exc:  # noqa: BLE001 - a damaged setting is reported by the check of the case
            self.shown = None
            self.setVisible(False)
            self.setToolTip(str(exc))
            return
        self.setEnabled(not window.su2_job.active)
        if rows == self.shown:
            return
        self.shown = rows
        while self.grid.count():
            self.grid.takeAt(0).widget().deleteLater()
        self.setVisible(any(row['state'] != 'project' for row in rows))
        for index, row in enumerate(rows):
            self._add(index*3, row)

    def _add(self, line, row):
        from su2flow_ui.view.results.workspace.path_field import ElidedPathEdit
        name = QLabel(row['name'], self)
        name.setWordWrap(True)
        name.setMinimumWidth(0)
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        name.setToolTip(row['name'])
        if row['state'] == 'project':
            self.grid.addWidget(name, line, 0)
            self.grid.addWidget(QLabel('Kept in the project', self), line+1, 0, 1, 2)
            return
        browse = QPushButton('Browse…', self)
        browse.setObjectName('browse_'+row['name'])
        browse.setAccessibleName('Browse for '+row['name'])
        browse.clicked.connect(lambda: self._browse(row))
        self.grid.addWidget(name, line, 0)
        self.grid.addWidget(browse, line, 1)
        if row['path']:
            path = ElidedPathEdit(self)
            path.setReadOnly(True)
            path.setText(row['path'])
            path.setAccessibleName('File of '+row['name'])
            self.grid.addWidget(path, line+1, 0, 1, 2)
            text = f"{size_text(row['size'])} · {row['modified'][:16]}"
        else:
            text = STATE[row['state']]
        state = QLabel(text, self)
        state.setObjectName('state_'+row['name'])
        state.setWordWrap(True)
        self.grid.addWidget(state, line+2, 0, 1, 2)

    def _browse(self, row):
        from su2flow_ui.app import app
        if choose(self, app.window.su2_document.session.case, row['name'], row['choices']):
            self.refresh()


def install(page):
    """The list stands above the start buttons of the Run page and is read again whenever the page is shown."""
    init, status = page.__init__, page._updateStatus

    def made(self, *args, **kwargs):
        init(self, *args, **kwargs)
        self.inputFiles = InputFiles(self)
        self.inputFiles.setVisible(False)
        column = self._ui.verticalLayout_9
        column.insertWidget(column.indexOf(self._startGroup), self.inputFiles)

    def update(self, value):
        status(self, value)
        if hasattr(self, 'inputFiles') and self.isVisible():
            self.inputFiles.refresh()
    page.__init__, page._updateStatus = made, update
