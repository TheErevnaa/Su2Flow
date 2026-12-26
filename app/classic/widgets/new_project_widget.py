#!/usr/bin/env python
# -*- coding: utf-8 -*-
import os
from pathlib import Path

from PySide6.QtCore import QRegularExpression, Signal
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import QFileDialog, QWidget

from .new_project_widget_ui import Ui_NewProjectWidget


class NewProjectWidget(QWidget):
    pathChanged = Signal(Path)

    def __init__(self, parent, path: Path = None, suffix=None):
        super().__init__(parent)

        self._ui = Ui_NewProjectWidget()
        self._ui.setupUi(self)

        self._suffix = ''

        self._validatedPath = None
        self._taken = ''            # message of a folder that exists already

        self._dialog = None

        validator = QRegularExpressionValidator(QRegularExpression(r'[^\s\\/:*?"<>|][^\\/:*?"<>|]*'))
        self._ui.projectName.setValidator(validator)
        self._ui.projectName.inputRejected.connect(self._nameRejected)
        self._ui.projectLocation.setToolTip(self.tr('Type or paste the folder, or use Browse...'))

        location = str(path.resolve() if path and path.exists() else Path.home())
        self._ui.projectLocation.setText(location)

        self._ui.locationDescription.setText(self._ui.locationDescription.text() + os.sep)

        self._connectSignalsSlots()

        if suffix is None:
            self._ui.formLayout.removeRow(self._ui.suffixField)
        else:
            self._ui.suffix.addItem(suffix, suffix)
            self._ui.suffix.addItem(self.tr('<no suffix>'), '')

    def projectPath(self):
        return self._validatedPath

    def validationMessage(self):
        return self._ui.validationMessage.text()

    def setFixedProjectPath(self, path):
        self._ui.projectName.setText(path.name)
        self._ui.projectLocation.setText(str(path.parent.resolve()))
        self._ui.validationMessage.hide()
        self.setEnabled(False)
        _gw6DescribeLocation(self)      # nothing to choose here

    def _nameRejected(self):
        """The box refuses these characters. Say so instead of dropping them without a word."""
        known = self._taken         # the box still holds the refused character here, so no path is read from it
        self._ui.validationMessage.setWordWrap(True)
        self._ui.validationMessage.setText((known + '\n' if known else '') +
            self.tr('A project name cannot start with a space or contain any of these characters: {0}').format('\\ / : * ? " < > |'))

    def hideValidationMessage(self):
        self._ui.validationMessage.hide()

    def _connectSignalsSlots(self):
        self._ui.projectName.textChanged.connect(self._updateProjectPath)
        self._ui.projectLocation.textChanged.connect(self._updateProjectPath)
        self._ui.suffix.currentIndexChanged.connect(self._suffixChanged)
        self._ui.select.clicked.connect(self._selectLocation)

    def _suffixChanged(self):
        self._suffix = self._ui.suffix.currentData()
        self._updateProjectPath()

    def _selectLocation(self):
        from su2flow.file_places import FOLDER, start
        self._dialog = QFileDialog(self, self.tr('Select Location'), start(self, self._ui.projectLocation.text(), FOLDER))
        self._dialog.setFileMode(QFileDialog.FileMode.Directory)
        self._dialog.fileSelected.connect(self._locationSelected)
        self._dialog.open()

    def _updateProjectPath(self):
        folderName = f'{self._ui.projectName.text()}{self._suffix}' if self._ui.projectName.text() else ''
        path = Path(self._ui.projectLocation.text()) / folderName
        self._ui.folderName.setText(folderName)

        self._validatedPath = None
        self._taken = ''

        problem = self._locationProblem()
        if problem or not self._ui.projectName.text():
            self._ui.validationMessage.setWordWrap(True)
            self._ui.validationMessage.setText(problem)
        elif path.exists():
            # A1 P3: name the folder that exists, not its location.
            self._taken = self.tr('{0} already exists.').format(path)
            self._ui.validationMessage.setText(self._taken)
        else:
            self._ui.validationMessage.clear()
            self._validatedPath = path

        self.pathChanged.emit(self._validatedPath)

    def _locationProblem(self) -> str:
        """Why no project can be made in the folder of the box, or nothing."""
        location = self._ui.projectLocation.text()
        if not location.strip():
            return self.tr('Type the folder of the project, or use Browse...')
        if not Path(location).is_absolute():
            return self.tr('Give the full path of the folder.')
        if not os.path.isdir(location):
            return self.tr('The folder {0} does not exist.').format(location)
        return ''

    def _locationSelected(self, dir):
        self._ui.projectLocation.setText(str(Path(dir).resolve()))
        self._updateProjectPath()


# ---- GW.6 lane A (common/01_new_project, owner-approved widget decision 2026-12-07) ------------------------------
# 'Project will be created in ...' names the resolved folder (it showed the literal '<Project Location>'), and
# follows the location, name and suffix as they change (the folderName part is folded into it); the row spans the full width (.ui). Same widgets, signals and path rules.
_gw6_new_project_init_before = NewProjectWidget.__init__


def _gw6DescribeLocation(self, *_):
    location = self._ui.projectLocation.text()
    resolved = str(Path(location)) if location else ''
    folder = self._ui.folderName.text()
    self._ui.locationDescription.setText(
        self.tr('Project will be created in {0}').format((resolved + os.sep if resolved else '') + folder)
        + ('\n' + self.tr('Use Browse... to choose another location.') if self.isEnabled() else ''))


def _gw6NewProjectInit(self, *args, **kwargs):
    _gw6_new_project_init_before(self, *args, **kwargs)
    self._ui.projectLocation.textChanged.connect(lambda _t: _gw6DescribeLocation(self))
    self._ui.folderName.hide()          # the description names the whole folder; folderName still holds its part
    self._ui.projectName.textChanged.connect(lambda _t: _gw6DescribeLocation(self))
    import shiboken6
    if shiboken6.isValid(self._ui.suffix):  # no suffix: __init__ removed the suffix row (and its combo)
        self._ui.suffix.currentIndexChanged.connect(lambda _i: _gw6DescribeLocation(self))
    _gw6DescribeLocation(self)


_gw6NewProjectInit.__wrapped__ = _gw6_new_project_init_before
NewProjectWidget.__init__ = _gw6NewProjectInit
