"""Settings › Solver environment. Shows which SU2 the runs use, and checks it on request."""
import qasync
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QVBoxLayout)

from . import original_commands
from .local_runtime import usual


class SolverEnvironmentDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle('Solver environment')
        self.resize(560, 360)
        found = original_commands._environment()
        wsl = found['backend'] == 'wsl'
        form = QFormLayout()
        form.addRow('Solver', QLabel('SU2 ' + found['required_version']))
        form.addRow('Runs on', QLabel('Windows Subsystem for Linux (WSL)' if wsl else 'This Linux computer'))
        self.distribution = QLineEdit(found['distribution'] or '')
        if wsl:
            form.addRow('WSL distribution', self.distribution)
        self.folder = QLineEdit(found['bin_dir'] or '')
        self.folder.setPlaceholderText('PATH, then ~/su2_v8.6.0/install/bin')
        form.addRow('SU2 program folder', self.folder)
        note = QLabel('Every run uses the saved values. An empty box uses the environment variable '
                      + ' or '.join(found['variables']) + ', then the default.')
        note.setWordWrap(True)
        note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.check = QPushButton('Check SU2')
        self.check.setToolTip('Start SU2_CFD --help' + (' in the WSL distribution.' if wsl else '.'))
        self.check.clicked.connect(self._check)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setPlaceholderText('Not checked')
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Close)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        for widget in (note, self.check, self.result, buttons):
            layout.addWidget(widget)
        if not wsl:
            self.distribution.hide()
        self.wsl = wsl

    def values(self):
        out = {}
        if self.wsl and self.distribution.text().strip():
            out['distribution'] = self.distribution.text().strip()
        if self.folder.text().strip():
            out['bin_dir'] = self.folder.text().strip()
        return out

    def _save(self):
        try:
            # A box that shows what applies anyway is not saved, so the environment variable still counts later.
            plain = usual()
            original_commands._save_environment({k: v for k, v in self.values().items() if v != plain[k]})
        except Exception as exc:
            self.result.setPlainText(str(exc))
            return
        self.accept()

    @qasync.asyncSlot()
    async def _check(self):
        self.check.setEnabled(False)
        self.result.setPlainText('Checking…')
        try:
            # the boxes as they are shown: an empty one is the variable, then the default, not what was saved before
            text = report(await original_commands._validate_environment(self.values(), True, usual()))
        except Exception as exc:
            text = str(exc)
        try:
            self.result.setPlainText(text)
            self.check.setEnabled(True)
        except RuntimeError:
            pass                    # closed while the check ran


def report(found):
    lines = ['SU2 is ready.' if found['ok'] else 'SU2 is not ready.']
    if found.get('version'):
        lines.append(f"Version {found['version']}")
    if found.get('bin_dir'):
        lines.append(f"SU2 program folder  {found['bin_dir']}")
    tools = found.get('tools') or {}
    rows = tools.items() if isinstance(tools, dict) else ((t, '') for t in tools)
    lines += [f'{name}  {path or "not found"}' if isinstance(tools, dict) else str(name) for name, path in rows]
    builds = found.get('builds')
    if builds is not None:
        lines.append('This SU2 build has MPI.' if 'MPI' in builds else
                     'This SU2 build has no MPI.' if 'mpi' in builds else 'This SU2 build has no MPI. Use one process.')
        if 'mpi' in builds and 'MPI' not in builds:
            lines.append('Also found: a build with MPI. Runs with several processes use it while no program folder is chosen.')
        for key, name in (('mlp', 'a build for MLP interpolation'), ('wall', 'a build for the equilibrium wall model')):
            if key in builds:
                lines.append(f'Also found: {name}. A run uses it only while no program folder is chosen.')
    if 'mpirun' in found:
        lines.append('mpirun was found.' if found['mpirun'] else
                     'mpirun was not found. Runs with more than one rank need mpirun or mpiexec.')
    return '\n'.join(lines + [str(p) for p in [*found['problems'], *found.get('limits', ())]])


def show(window):
    window._dialog = SolverEnvironmentDialog(window)
    window._dialog.open()
