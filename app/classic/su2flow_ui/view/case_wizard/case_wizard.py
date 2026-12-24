#!/usr/bin/env python
# -*- coding: utf-8 -*-

from pathlib import Path

from PySide6.QtWidgets import QWizard

from su2flow_ui.coredb import coredb
from .case_wizard_ui import Ui_CaseWizard
from .last_page import LastPage
from .workspace_page import WorkspacePage

LAST = -1
WORKSPACE = 0
LAST_PAGE = 1


class CaseWizard(QWizard):
    def __init__(self, parent, path: Path=None):
        super(CaseWizard, self).__init__(parent)
        # LF: over an open project the CoreDB is made at the switch.
        self._meshProject = path is not None
        self._db = None if coredb.loaded() else coredb.createDB()

        self._ui = Ui_CaseWizard()
        self._ui.setupUi(self)

        self.setPage(WORKSPACE, WorkspacePage(self, path))
        self.setPage(LAST_PAGE, LastPage(self))
        self.setStartId(WORKSPACE)

        self.setSizeGripEnabled(True)
        self.setMaximumSize(800, 600)
        self.resize(620, 300)

    def isMeshProject(self):
        return self._meshProject

    def nextId(self):
        curId = self.currentId()
        if curId == WORKSPACE:
            return LAST_PAGE
        elif curId == LAST_PAGE:
            return LAST
        else:
            raise AssertionError('Unknown Case Wizard Page')

    def reject(self):
        if self._db is not None:   # LF: never the open project's CoreDB
            coredb.destroy()
        super().reject()

    def buildCoreDB(self):
        """LF: the new project's CoreDB. Called as Project.openInPlace's
        prepareCoreDB, after the current project has closed, so the open
        project is untouched until the switch begins."""
        return coredb.createDB() if self._db is None else self._db

    def newProjectRequest(self):
        """LF: what the switch needs once this wizard is accepted."""
        from su2flow_ui.coredb.project import ProjectOpenType
        return NewProjectRequest(
            Path(self.field('projectPath')),
            ProjectOpenType.MESH if self.isMeshProject() else ProjectOpenType.NEW,
            self.buildCoreDB)


class NewProjectRequest:
    """LF: an accepted New Project wizard waiting for the current project to
    close. createFolder records whether it made the project folder, so a
    switch that does not happen can remove it again while it is still empty."""
    def __init__(self, path: Path, openType, buildCoreDB):
        self.path = path
        self.openType = openType
        self.buildCoreDB = buildCoreDB
        self.folderCreated = False

    def createFolder(self):
        if not self.path.exists():
            self.path.mkdir()
            self.folderCreated = True

    def forgetFolder(self):
        """Remove the folder createFolder made, only while it is still empty."""
        if self.folderCreated:
            self.folderCreated = False
            try:
                self.path.rmdir()      # refuses, and keeps it, when anything is inside
            except OSError:
                pass
