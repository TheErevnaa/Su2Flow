"""The kind of an actuator disk and its file, at the top of the window Boundary Condition."""
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

from .field_errors import mark
from .plain_names import of
from .setting_combo import SettingCombo
from .staging import portable

# CConfig.cpp 4011-4031 and CEulerSolver.cpp 4175-4245: the kinds that read a file.
FILES = {'VARIABLE_LOAD': ('ACTDISK_FILENAME', 'Load distribution file'), 'BLADE_ELEMENT': ('BEM_PROP_FILENAME', 'Blade table file')}


def relative(folder, path):
    """The name that SU2 gets for a chosen file. It reads its files below the folder of the case."""
    path = Path(path).resolve()
    if folder is not None and not path.is_relative_to(folder):
        raise ValueError(f'The solver reads its files from the folder of the case. Copy {path.name} into {folder} first.')
    return portable(path.relative_to(folder or path.parent).as_posix())


class DiskKind(QObject):
    """Rows of the form. Every file name stays as typed while the kind changes."""
    changed = Signal()

    def __init__(self, session, scope, rows, draft=None):
        super().__init__(rows.parentWidget())
        self.session, self.scope, self.rows = session, scope, rows
        case = session.case
        kinds = list(session.options('ACTDISK_TYPE', scope))
        now, names = draft or (str(case.get('ACTDISK_TYPE', scope).value), {})
        self.combo = SettingCombo('', of('ACTDISK_TYPE'))
        self.combo.setObjectName('su2_disk_kind')
        self.combo.addItems(kinds if now in kinds else [*kinds, now])
        self.combo.setCurrentIndex(self.combo.findText(now))
        self.combo.currentIndexChanged.connect(self.show_file)
        rows.addRow('Kind', self.combo)
        rows.addRow(QLabel('The kind and its file hold for all actuator disks of this zone.', wordWrap=True))
        self.boxes, self.lines = {}, {}
        for kind, (key, title) in FILES.items():
            box = QLineEdit(names.get(key, str(case.get(key, scope).value or '')))
            box.setObjectName('su2_' + key)
            box.setAccessibleName(title)
            button = QPushButton('Browse…')
            button.clicked.connect(lambda _=False, key=key: self.browse(key))
            line = QWidget()
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(box, 1)
            row.addWidget(button)
            rows.addRow(title, line)
            self.boxes[key], self.lines[kind] = box, line
        self.show_file()

    def kind(self):
        return self.combo.currentText()

    def texts(self):
        return self.kind(), {key: box.text() for key, box in self.boxes.items()}

    def show_file(self, *_):
        for kind, line in self.lines.items():
            self.rows.setRowVisible(line, kind == self.kind())
        self.changed.emit()

    def problem(self, box):
        name = box.text().strip()
        if not name:
            return box.accessibleName() + ' needs a name.'
        try:
            portable(name)
        except ValueError:
            return 'Give the name of a file in the folder of the case, without a drive or a full path.'
        return ''

    def wrong(self):
        """The file box of this kind when its name cannot be used. It is marked."""
        if self.kind() not in FILES:
            return []
        box = self.boxes[FILES[self.kind()][0]]
        return [box] if mark([box], [self.problem(box)], self.problem) else []

    def settings(self):
        """(key, value) of what the user changed."""
        case = self.session.case
        wanted = [('ACTDISK_TYPE', self.kind())]
        if self.kind() in FILES:
            key = FILES[self.kind()][0]
            wanted.append((key, self.boxes[key].text().strip()))
        return [(k, v) for k, v in wanted if str(case.get(k, self.scope).value) != v or k in FILES_KEYS and not case.is_set(k, self.scope)]

    def browse(self, key):
        from su2flow_ui.app import app
        from . import input_folder
        box, window = self.boxes[key], app.window
        folder = input_folder.folder(window)
        path, _ = QFileDialog.getOpenFileName(box.window(), box.accessibleName(), str(folder or ''), 'All files (*)')
        if not path:
            return
        try:
            name = relative(folder, path)
        except ValueError as exc:
            mark([box], [str(exc)], self.problem)
            return
        if folder is None:
            input_folder.remember(self.session.case, Path(path).parent)
        box.setText(name)


FILES_KEYS = {key for key, _ in FILES.values()}
