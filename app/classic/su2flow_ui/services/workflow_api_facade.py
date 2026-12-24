"""What the window and the commands ask about the open case: its state, its folder and its results.

One instance is shared (:meth:`WorkflowAPIFacade.instance`). The case itself is kept by
``su2flow_ui.case_manager.CaseManager``. SU2 runs are started and followed in ``su2flow``.
"""

import asyncio
import logging
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal

logger = logging.getLogger(__name__)


class WorkflowAPIFacade(QObject):

    # --- Signals (GUI subscribes to these) ---
    mesh_state_changed = Signal(str)
    config_state_changed = Signal(str)
    run_state_changed = Signal(str)
    progress = Signal(str)
    case_loaded = Signal(str)      # str = case name (None for live)
    case_cleared = Signal()
    result_cleared = Signal()
    batch_cleared = Signal()

    _instance = None

    @classmethod
    def instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        super().__init__()
        from su2flow_ui.case_manager import CaseManager
        # FF-0252: no Project is needed to build the facade (see _project)
        self._case_manager = CaseManager()
        self._project_set = None   # FF-0252: a project handed in (tests); otherwise read live

        self._case_manager.caseLoaded.connect(self.case_loaded)
        self._case_manager.caseCleared.connect(self.case_cleared)
        self._case_manager.resultCleared.connect(self.result_cleared)
        self._case_manager.batchCleared.connect(self.batch_cleared)

    @property
    def _project(self):
        """The project handed in, or the open one. NoCaseError when none is open (FF-0252)."""
        if self._project_set is not None:
            return self._project_set
        from su2flow_ui.coredb.project import Project
        if Project._instance is None:
            from su2flow_ui.services.results_api.errors import NoCaseError
            raise NoCaseError('no project is open')
        return Project._instance

    @_project.setter
    def _project(self, project):
        self._project_set = project

    @property
    def project_path(self) -> Optional[Path]:
        try:
            return self._project.path
        except Exception:
            return None

    # ------------------------------------------------------------------ run state
    def is_solver_running(self) -> bool:
        try:
            return self._case_manager.isRunning()
        except Exception:
            return False

    def is_solver_ended(self) -> bool:
        try:
            return self._case_manager.isEnded()
        except Exception:
            return False

    def is_solver_active(self) -> bool:
        try:
            return self._case_manager.isActive()
        except Exception:
            return False

    def get_case_status(self):
        """Current SolverStatus of the active case."""
        try:
            return self._case_manager.status()
        except Exception:
            return None

    # ------------------------------------------------------------------ the case folder
    @classmethod
    def caseRoot(cls) -> Optional[Path]:
        from su2flow_ui.case_io.file_system import FileSystem
        return FileSystem.caseRoot()

    def has_poly_mesh(self) -> bool:
        """Check if a mesh exists in the current case."""
        try:
            from su2flow_ui.case_io.file_system import FileSystem
            return FileSystem.hasPolyMesh()
        except Exception:
            return False

    def has_calculation_results(self) -> bool:
        """Check if calculation results exist in the current case."""
        try:
            from su2flow_ui.services.results.results_service import ResultsService
            return ResultsService.instance().context().has_solved_result()   # E-25
        except Exception:
            return False

    def get_times(self) -> list:
        """The result times of the current case (W1-B: the ResultsContext list)."""
        try:
            from su2flow_ui.services.results.results_service import ResultsService
            return ResultsService.instance().times(include_generated=False)
        except Exception:
            return []

    def get_latest_time(self) -> str:
        """The latest result time ('0' when there is none)."""
        times = self.get_times()
        return times[-1] if times else "0"

    def get_post_processing_path(self, rname: str) -> Optional[Path]:
        """Return the postProcessing path for a given region."""
        try:
            from su2flow_ui.case_io.file_system import FileSystem
            return FileSystem.postProcessingPath(rname)
        except Exception:
            return None

    def delete_mesh(self):
        """Delete the mesh from the current case."""
        from su2flow_ui.case_io.file_system import FileSystem
        FileSystem.deleteMesh()

    async def save_as(self, src: Path, dst: Path, regions: list):
        """Save the current case to a new location (async wrapper)."""
        from su2flow_ui.case_io.file_system import FileSystem
        await asyncio.to_thread(FileSystem.saveAs, src, dst, regions)

    # ------------------------------------------------------------------ cases
    def get_current_case_name(self) -> Optional[str]:
        """Name of the currently loaded case (None for the live case)."""
        try:
            return self._case_manager.currentCaseName()
        except Exception:
            return None

    async def load_live_case(self):
        """The open settings are the live case (``su2flow.desktop_batch`` clears the batch mark)."""

    def clear_cases(self):
        self._case_manager.clearCases()

    def remove_case(self, name) -> str:
        """Batch cases have no case folder: nothing to remove. The failure text ('' for none)."""
        return ''

    def remove_invalid_cases(self, valid_cases) -> str:
        """Batch cases have no case folder: nothing to remove. The failure text ('' for none)."""
        return ''

    # ------------------------------------------------------------------ results
    def results(self):
        """The Results options API bound to the case open now.

        ``results().context/.reports/.scaffolds/.graphics/.media/.monitors/
        .expressions/.plots``; each sub-API is registered by its owner package
        (su2flow_ui/services/results_api/_base.py).  Qt-widget-free."""
        from su2flow_ui.services.results_api import ResultsOptionsAPI
        return ResultsOptionsAPI.bind()

    @property
    def case_manager(self):
        return self._case_manager
