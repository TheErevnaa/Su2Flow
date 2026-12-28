#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import inspect
from enum import Enum, auto
from logging.handlers import RotatingFileHandler
from pathlib import Path
from uuid import UUID

from PySide6.QtGui import QAction, QActionGroup, QDesktopServices
import qasync
import asyncio

from PySide6.QtWidgets import (QDialog, QMainWindow, QFileDialog, QMessageBox,
                               QInputDialog, QLineEdit, QVBoxLayout,
                               QWidget)
from PySide6.QtCore import QCoreApplication, Qt, QEvent, QTimer, QUrl

from app_properties import flowAppProperties
from su2flow_core.utils import getFit
from widgets.async_message_box import AsyncMessageBox
from widgets.new_project_dialog import NewProjectDialog
from widgets.progress_dialog import ProgressDialog
from widgets.parallel.parallel_environment_dialog import ParallelEnvironmentDialog
from su2flow_ui.view.widgets.dialog_helper import DialogManagerMixin
from su2flow_ui.view.widgets.loading_overlay import LoadingOverlay
from su2flow_ui.view.main_window.title_row import TitleRowMixin
from su2flow_ui.app import app
from su2flow_ui.base.cache_manager import CacheManager
from su2flow_ui.core_utils import tasks
from su2flow_ui.core_utils.project_path_check import projectPathError
from su2flow_ui.base.graphic.graphics_db import GraphicsDB
from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
from su2flow_ui.case_manager import LiveCase
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.app_settings import AppSettings
from su2flow_ui.coredb.project import Project, removeTempProjectFolder, saveAsTargetError
from su2flow_core.mpi import ParallelEnvironment, ParallelType
from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
from su2flow_ui.case_io.case_reader import CaseReader
from su2flow_ui.mesh.polymesh_loader import PolyMeshLoader
from su2flow_ui.services.autosave import AutosaveService
from su2flow_ui.solver_status import SolverStatus
from su2flow_ui.view.dock_widgets.chart_dock import ChartDock
from su2flow_ui.view.dock_widgets.console_dock import ConsoleDock
from su2flow_ui.view.dock_widgets.monitor_dock import MonitorDock
from su2flow_ui.view.dock_widgets.plot_dock import PlotDock
from su2flow_ui.view.dock_widgets.rendering_dock import RenderingDock
from su2flow_ui.view.main_window.menu.settings.viewport_quality_dialog import ViewportQualityDialog
from su2flow_ui.view.widgets import notice
from su2flow_ui.view.setup.general.general_page import GeneralPage
from su2flow_ui.view.setup.materials.material_page import MaterialPage
from su2flow_ui.view.setup.models.models_page import ModelsPage
from su2flow_ui.view.setup.cell_zone_conditions.cell_zone_conditions_page import CellZoneConditionsPage
from su2flow_ui.view.setup.boundary_conditions.boundary_conditions_page import BoundaryConditionsPage
from su2flow_ui.view.setup.multi_region_coupling_page import MultiRegionCouplingPage
from su2flow_ui.view.setup.dynamic_mesh.dynamic_mesh_page import DynamicMeshPage
from su2flow_ui.view.setup.reference_values.reference_values_page import ReferenceValuesPage
from su2flow_ui.view.solution.numerical_conditions.numerical_conditions_page import NumericalConditionsPage
from su2flow_ui.view.solution.monitors.monitors_page import MonitorsPage
from su2flow_ui.view.solution.initialization.initialization_page import InitializationPage
from su2flow_ui.view.solution.run_conditions.run_conditions_page import RunConditionsPage
from su2flow_ui.view.solution.run.process_information_page import ProcessInformationPage
from su2flow_ui.view.solution.function_objects.function_objects_page import FunctionObjectsPage
from su2flow_ui.view.solution.expressions.expressions_page import ExpressionsPage
from su2flow_ui.view.results.workspace.results_object import ResultsCategory
from su2flow_ui.view.results.workspace.results_workspace_page import ResultsWorkspacePage
from su2flow import page_visits
from .content_view import ContentView
from .dock_view import DockView
from su2flow_ui.view.shell.controller import ShellController
from su2flow_ui.view.shell.status_widgets import StatusWidgets
from .project_recovery import noProjectText, offerRestore, resolveProjectDirectory, showNotice
from .recent_projects import installRecentMenu, recordOpenedProject
from .main_window_ui import Ui_MainWindow
from .menu.mesh.mesh_info_dialog import MeshInfoDialog
from .navigator_view import NavigatorView, MenuItem
from .menu.mesh.mesh_scale_dialog import MeshScaleDialog
from .menu.mesh.mesh_translate_dialog import MeshTranslateDialog
from .menu.mesh.mesh_rotate_dialog import MeshRotateDialog
from .menu.help.about_dialog import AboutDialog
from su2flow_ui.view.widgets.screen_of import screenOf

logger = logging.getLogger(__name__)

SU2_TUTORIALS_URL = 'https://su2code.github.io/tutorials/home/'

class CloseType(Enum):
    EXIT_APP = 0
    CLOSE_PROJECT = auto()


class CloseState(Enum):
    NONE   = auto()
    POSTED = auto()
    CLOSING   = auto()


from su2flow.optimization_pages import (AdjointPage, ConstraintsPage, DesignVariablesPage, FFDBoxesPage,
                                        ObjectivesPage, OptimizationSettingsPage)
from su2flow.optimization_run import DesignHistoryPage, RunOptimizationPage


def _forgetRecovery(project):
    """A43: Discard is final at once; a start after this offers nothing."""
    try:
        project.fileDB().discardRecovery()
    except Exception:  # noqa: BLE001 - the clean close removes it again
        logger.debug('recovery copy not removed yet', exc_info=True)


class MenuPage:
    def __init__(self, pageClass=None):
        self._pageClass = pageClass
        self._widget = None

    @property
    def widget(self):
        return self._widget

    def createPage(self, parent):
        self._widget = self._pageClass(parent)
        return self._widget

    def removePage(self):
        self._widget = None

    def isCreated(self):
        return self._widget or not self._pageClass


def _sheetStandardWidth() -> int:
    """The one 420 px settings-panel width (layout_state.SHEET_STANDARD_W)."""
    try:
        from su2flow_ui.view.shell.layout_state import SHEET_STANDARD_W
    except ImportError:   # branch cut before the constant landed
        return 420
    return SHEET_STANDARD_W


async def openTerminal(path):
    """Set by su2flow.desktop_project_commands.install."""
    raise RuntimeError('No terminal is available.')


class MainWindow(TitleRowMixin, QMainWindow, DialogManagerMixin):
    def __init__(self):
        super().__init__()
        self._ui = Ui_MainWindow()
        self._ui.setupUi(self)

        self.setWindowIcon(flowAppProperties.icon())

        self._project = Project.instance()
        self._caseManager = WorkflowAPIFacade.instance().case_manager
        # self._caseManager.load()

        # 10MB(=10,485,760=1024*1024*10)
        self._handler = _projectLogHandler(self._project.path)  # STB-08
        self._handler.setFormatter(logging.Formatter("[%(asctime)s][%(name)s] ==> %(message)s"))
        logging.getLogger().addHandler(self._handler)

        # FF-0093: a 0/ field the parser cannot read used to be announced only
        # by a logger.exception, which the RotatingFileHandler installed just
        # above routes into <project>/log.txt and never to the user. The
        # openfoam layer publishes such notices through a sink; install one
        # that puts them in front of the user.

        self._installNavigatorFilter()
        self._navigatorView = NavigatorView(self._ui.navigatorView)
        self._navigatorFilter.textChanged.connect(
            self._navigatorView.setFilterText)
        self._contentView = ContentView(self._ui.formView, self._ui)
        self._dockView = DockView(self._ui.menuView, self)
        self._ui.splitter.addWidget(self._dockView)
        # D-1: no fixed column minimums in any layout, Classic included; the
        # WP-11 solver owns the snap points and the viewport minimum.
        self._ui.splitter.widget(0).setMinimumWidth(0)
        self._ui.formView.setMinimumWidth(0)
        self._dockView.setMinimumWidth(0)

        self._consoleDock = ConsoleDock(self._dockView.manager)
        self._renderingDock = RenderingDock(self._dockView.manager)
        self._chartDock = ChartDock(self._dockView.manager)
        self._monitorDock = MonitorDock(self._dockView.manager)

        self._dockView.addCentralDockWidget(self._renderingDock)
        self._dockView.addDockWidget(self._consoleDock)
        self._dockView.addDockWidget(self._chartDock)
        self._dockView.addDockWidget(self._monitorDock)

        self._statusWidgets = StatusWidgets(self)
        self._shell = ShellController(
            self, self._ui, self._navigatorView, self._dockView,
            self._renderingDock, statusWidgets=self._statusWidgets,
            renderingViewGetter=self.renderingView)
        QTimer.singleShot(0, self._restoreShellLayout)

        visualResultsPage = MenuPage(ResultsWorkspacePage)
        self._visualResultsPage = visualResultsPage
        self._resultsMenuCategories = {
            MenuItem.MENU_RESULTS_SCAFFOLDS.value: ResultsCategory.SURFACES,
            MenuItem.MENU_RESULTS_GRAPHICS.value: ResultsCategory.GRAPHICS,
            MenuItem.MENU_RESULTS_SCENES.value: ResultsCategory.SCENES,
            MenuItem.MENU_RESULTS_IMAGES.value: ResultsCategory.IMAGES,
            MenuItem.MENU_RESULTS_REPORTS.value: ResultsCategory.REPORTS,
            MenuItem.MENU_RESULTS_PLOTS.value: ResultsCategory.PLOTS,
            MenuItem.MENU_RESULTS_DISPLAY_STATES.value: ResultsCategory.DISPLAY_STATES,
            MenuItem.MENU_RESULTS_VIEW_SETTINGS.value: ResultsCategory.VIEW_SETTINGS,
            MenuItem.MENU_RESULTS_ANIMATIONS.value: ResultsCategory.ANIMATIONS,
        }

        self._menuPages = {

            MenuItem.MENU_SETUP_GENERAL.value: MenuPage(GeneralPage),
            MenuItem.MENU_SETUP_MATERIALS.value: MenuPage(MaterialPage),
            MenuItem.MENU_SETUP_MODELS.value: MenuPage(ModelsPage),
            MenuItem.MENU_SETUP_CELL_ZONE_CONDITIONS.value: MenuPage(CellZoneConditionsPage),
            MenuItem.MENU_SETUP_BOUNDARY_CONDITIONS.value: MenuPage(BoundaryConditionsPage),
            MenuItem.MENU_SETUP_MULTI_REGION_COUPLING.value: MenuPage(MultiRegionCouplingPage),
            MenuItem.MENU_SETUP_DYNAMIC_MESH.value: MenuPage(DynamicMeshPage),
            MenuItem.MENU_SETUP_REFERENCE_VALUES.value: MenuPage(ReferenceValuesPage),

            MenuItem.MENU_SOLUTION_NUMERICAL_CONDITIONS.value: MenuPage(NumericalConditionsPage),
            MenuItem.MENU_SOLUTION_MONITORS.value: MenuPage(MonitorsPage),
            MenuItem.MENU_SOLUTION_INITIALIZATION.value: MenuPage(InitializationPage),
            MenuItem.MENU_SOLUTION_RUN_CONDITIONS.value: MenuPage(RunConditionsPage),
            MenuItem.MENU_SOLUTION_RUN.value: MenuPage(ProcessInformationPage),
            MenuItem.MENU_SOLUTION_FUNCTION_OBJECTS.value: MenuPage(FunctionObjectsPage),
            MenuItem.MENU_SOLUTION_EXPRESSIONS.value: MenuPage(ExpressionsPage),

            MenuItem.MENU_OPTIMIZATION_OBJECTIVES.value: MenuPage(ObjectivesPage),
            MenuItem.MENU_OPTIMIZATION_CONSTRAINTS.value: MenuPage(ConstraintsPage),
            MenuItem.MENU_OPTIMIZATION_DESIGN_VARIABLES.value: MenuPage(DesignVariablesPage),
            MenuItem.MENU_OPTIMIZATION_FFD_BOXES.value: MenuPage(FFDBoxesPage),
            MenuItem.MENU_OPTIMIZATION_ADJOINT.value: MenuPage(AdjointPage),
            MenuItem.MENU_OPTIMIZATION_SETTINGS.value: MenuPage(OptimizationSettingsPage),
            MenuItem.MENU_OPTIMIZATION_RUN.value: MenuPage(RunOptimizationPage),
            MenuItem.MENU_OPTIMIZATION_HISTORY.value: MenuPage(DesignHistoryPage),

            MenuItem.MENU_RESULTS_SCAFFOLDS.value: visualResultsPage,
            MenuItem.MENU_RESULTS_GRAPHICS.value: visualResultsPage,
            MenuItem.MENU_RESULTS_SCENES.value: visualResultsPage,
            MenuItem.MENU_RESULTS_IMAGES.value: visualResultsPage,
            MenuItem.MENU_RESULTS_REPORTS.value: visualResultsPage,
            MenuItem.MENU_RESULTS_PLOTS.value: visualResultsPage,
            MenuItem.MENU_RESULTS_DISPLAY_STATES.value: visualResultsPage,
            MenuItem.MENU_RESULTS_VIEW_SETTINGS.value: visualResultsPage,
            MenuItem.MENU_RESULTS_ANIMATIONS.value: visualResultsPage,
        }

        self._dialog = None
        self._closeState = CloseState.NONE

        self._backgroundTasks = set()

        # STB-04: timed recovery copy of unsaved changes.
        self._autosave = AutosaveService(self, isBlocked=self._autosaveBlocked,
                                         notify=self._autosaveNotice)
        coredb.setListenerFailureHandler(self._transactionListenerFailed)

        # Solver-environment readiness (kept warm from startup so Run is instant).

        self._setupShortcuts()

        self._connectSignalsSlots()

        # After the DockView toggles, so they stay under "Existing items".
        self._shell.installViewMenu(self._ui.menuView)

        geometry = AppSettings.getLastMainWindowGeometry()
        # Fit against the screen the saved geometry sits on, not the multi-monitor
        # union — see getFit(). Falls back to primary if the saved rect is off-screen.
        screen = app.qApplication.screenAt(geometry.center()) or app.qApplication.primaryScreen()
        display = screen.availableGeometry()
        fit = getFit(geometry, display)
        self.setGeometry(fit)
        if AppSettings.getLastMainWindowMaximized():
            # V-04: the first show() opens it maximised; the fitted rect is what
            # "restore down" goes back to
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

        # One-off chart docks spawned by Results > Plots (one per "Plot" press).
        self._plotDocks: list[PlotDock] = []

        # Overlay shown over the content area while a project is swapped in
        # place, so the window stays put instead of being torn down and rebuilt.

    def _installNavigatorFilter(self):
        """Wrap the Designer tree with the Results-capable Outline filter."""
        tree = self._ui.navigatorView
        splitter = self._ui.splitter
        index = splitter.indexOf(tree)
        container = QWidget(splitter)
        container.setObjectName('navigatorContainer')
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        self._navigatorFilter = QLineEdit(container)
        self._navigatorFilter.setObjectName('navigatorFilter')
        self._navigatorFilter.setPlaceholderText(self.tr('Filter outline…'))
        self._navigatorFilter.setClearButtonEnabled(True)
        layout.addWidget(self._navigatorFilter)
        tree.setParent(container)
        tree.setMinimumWidth(0)
        layout.addWidget(tree, 1)
        splitter.insertWidget(max(0, index), container)
        self._loadingOverlay = LoadingOverlay(self.centralWidget())

    def _restoreShellLayout(self):
        """Restore validated logical-pixel widths and Region C tab state."""
        width = max(self._ui.splitter.width(), self.width())
        preferred_b = 360 if width < 1600 else 420
        defaults = [220, preferred_b, max(420, width - 220 - preferred_b)]
        try:
            saved = AppSettings.getShellSplitterSizes()
        except Exception:
            saved = []
        if self._shell.isClassic():
            self._ui.splitter.setSizes(
                self._clampShellSizes(saved or defaults, width))
        self._dockView.restoreLayout()
        # Permanent Region-C outputs are shell chrome, not optional tool
        # windows.  Older/incomplete QtAds state must never leave one closed.
        for dock in (self._renderingDock,) + tuple(self.outputDocks()[:3]):
            dock.toggleView(True)
        if self._shell.isClassic():
            self._shell.frame().syncFromSplitter()
        else:
            # QtAds restored a Classic state; put the outputs where the
            # active layout wants them (I-11).
            QTimer.singleShot(30, self, lambda: _applyShellThenFocus(self))  # R11.24 S: own turn (module end)
        # Shell restoration also runs on the no-project launch screen.  Querying
        # CaseManager.isRunning() before a case exists dereferences None.
        if (self._caseManager.currentCaseName() is not None
                and self._caseManager.isRunning()):
            self.showResiduals()
        else:
            self.showRendering()

    @staticmethod
    def _clampShellSizes(values, available):
        """Classic splitter sizes from a saved row: three positive ints are
        kept (D-1: no column minimums; the WP-11 solver snaps a column under
        its snap point to minimised), only an overflow comes off the first two
        columns; anything else gives the standard sizes."""
        if len(values) != 3 or not all(
                isinstance(value, int) and value > 0 for value in values):
            sheet = _sheetStandardWidth()   # one fixed settings-panel width at every window size (PKG-01)
            values = [220, sheet, max(0, available - 220 - sheet)]
        sizes = [int(v) for v in values]
        overflow = sum(sizes) - available
        for index in (2, 1, 0):
            if overflow <= 0:
                break
            reduction = min(overflow, sizes[index])
            sizes[index] -= reduction
            overflow -= reduction
        surplus = available - sum(sizes)
        if surplus > 0:
            sizes[2] += surplus
        return sizes

    def showLoadingOverlay(self, text=None):
        self._loadingOverlay.start(text)
        self._setFileActionsEnabled(False)

    def hideLoadingOverlay(self):
        self._loadingOverlay.stop()
        self._setFileActionsEnabled(True)

    def _setFileActionsEnabled(self, enabled: bool):
        """A1-02 / A1-04: the overlay covers only the central widget, so the
        File menu and its shortcuts (Ctrl+S/O/N/Q...) are switched off while a
        project switch runs. Only the actions this turned off are turned back
        on, so an action disabled for its own reason stays disabled."""
        if not enabled:
            disabled = getattr(self, '_fileActionsDisabled', None) or []
            for action in self._ui.menuFile.actions():
                if action.isEnabled() and not action.isSeparator():
                    action.setEnabled(False)
                    disabled.append(action)
            self._fileActionsDisabled = disabled
            return
        disabled, self._fileActionsDisabled = getattr(self, '_fileActionsDisabled', None) or [], []
        for action in disabled:
            try:
                action.setEnabled(True)
            except RuntimeError:
                logger.debug('A File action was deleted during the switch', exc_info=True)

    def _swapLogHandler(self):
        """Point the rotating file log at the current project (its path may
        have changed after an in-place project switch)."""
        if self._handler is not None:
            logging.getLogger().removeHandler(self._handler)
            self._handler.close()
        self._handler = _projectLogHandler(  # STB-08: lazy, with a fallback
            self._project.path)
        self._handler.setFormatter(logging.Formatter("[%(asctime)s][%(name)s] ==> %(message)s"))
        logging.getLogger().addHandler(self._handler)

    def _resetForReload(self):
        """Drop per-project view state that the next project's load does not
        itself replace, so nothing keeps referencing the outgoing project's
        CoreDB/graphics while it is closed and the new project is opened.
        """
        try:
            self._caseManager.clear()
        except Exception:
            logger.debug('Failed to clear case manager during reload', exc_info=True)

        # Drop one-off plot docks too — they hold the old case's sampled data.
        for plotDock in list(self._plotDocks):
            self._shell.viewportTools().plotClosed(plotDock); self._dockView.removeDockWidget(plotDock)   # RG-81
            plotDock.close(); plotDock.deleteLater()     # its own signals hold it otherwise
        self._plotDocks.clear(); self._shell.viewportTools().closeChartViewer()

        # Remove the previous mesh from the rendering view.
        app.hideMesh()
        from su2flow_ui.services.mesh_dataset_provider import MeshDatasetProvider
        MeshDatasetProvider().clear()

        # Discard built page widgets so they are rebuilt against the new CoreDB.
        for page in self._menuPages.values():
            if page.isCreated():
                self._contentView.removePage(page)
                page.removePage()

    def consoleView(self):
        return self._consoleDock.widget()

    # -- plan 5.3.1 dock accessors and 5.5 facade (I-06) --------------------

    def shellFrame(self):
        return self._shell.frame()

    def shellController(self):
        return self._shell

    def setLayoutPreset(self, name):
        self._shell.setLayoutPreset(name)

    def outputHost(self):
        return self._shell.outputHost()

    def _showOutput(self, dock):
        if self._shell.revealOutput(dock.objectName()):
            return True
        return self._dockView.focusDock(dock)

    def showConsole(self):
        return self._showOutput(self._consoleDock)

    def showResiduals(self):
        return self._showOutput(self._chartDock)

    def showRendering(self):
        return self._dockView.focusDock(self._renderingDock)

    def appendConsole(self, text):
        self.consoleView().append(text)

    def outputDocks(self):
        """The standard output docks, then plot docks, in a stable order."""
        return (self._consoleDock, self._chartDock, self._monitorDock) + tuple(
            dock for dock in self._dockView.outputDocks()
            if dock not in (self._consoleDock, self._chartDock, self._monitorDock))

    def renderingView(self):
        return self._renderingDock.widget().ensureView()

    def resultsViewportHost(self):
        return self._renderingDock.widget()

    def focusMeshTab(self):
        return self.showRendering()

    def case(self):
        return self._caseManager

    def load(self):
        self._project.opened()

    _closeRunning = False       # A01: one close at a time. The second would act on an emptied window.

    def closeEvent(self, event):
        if self._closeRunning and self._closeState != CloseState.CLOSING:
            event.ignore()

        elif self._closeState == CloseState.NONE:
            self._closeState = CloseState.POSTED
            event.ignore()

            task = asyncio.create_task(self._asyncClose())
            self._backgroundTasks.add(task)
            task.add_done_callback(self._backgroundTasks.discard)

        elif self._closeState == CloseState.POSTED:
            event.ignore()

        elif self._closeState == CloseState.CLOSING:
            self._closeState = CloseState.NONE
            super().closeEvent(event)

        else:
            raise AssertionError

    def _ensureOnScreen(self):
        """Safety net: if the restored window's frame still overflows its screen
        (e.g. unusual frame metrics or a theme with a taller title bar), pull it
        fully back on-screen once, after show() — when real frame margins are known.
        Skipped while maximized/fullscreen so we never fight those states.
        """
        if self.isMaximized() or self.isFullScreen():
            return
        screen = screenOf(self) or app.qApplication.primaryScreen()
        avail = screen.availableGeometry()
        frame = self.frameGeometry()
        if avail.contains(frame):
            return
        g = self.geometry()
        mL, mT = g.left() - frame.left(), g.top() - frame.top()
        mR, mB = frame.right() - g.right(), frame.bottom() - g.bottom()
        w = min(g.width(), avail.width() - mL - mR)
        h = min(g.height(), avail.height() - mT - mB)
        x = min(max(g.left(), avail.left() + mL), avail.right() - mR - w + 1)
        y = min(max(g.top(), avail.top() + mT), avail.bottom() - mB - h + 1)
        self.setGeometry(x, y, w, h)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange:
            # Bug A: after restoring from maximized, pull the window back on-screen if
            # its remembered geometry overflows. Deferred so frame metrics have settled.
            QTimer.singleShot(0, self._ensureOnScreen)
        if event.type() == QEvent.Type.LanguageChange:
            self._ui.retranslateUi(self)
            self._navigatorView.translate()
            self._shell.refreshOutline()
            self._retranslateUi()

            for page in self._menuPages.values():
                if page.isCreated():
                    self._contentView.removePage(page)
                    page.removePage()

            self._loadForm(self._navigatorView.currentMenu())

        super().changeEvent(event)

    def _setupShortcuts(self):
        self._ui.actionNewProject = QAction(self.tr('New project…'), self)
        self._ui.actionOpenProject = QAction(self.tr('Open project…'), self)
        self._ui.actionNewProject.setShortcut('Ctrl+N')
        self._ui.actionOpenProject.setShortcut('Ctrl+O')
        self._ui.actionSave.setShortcut('Ctrl+S')
        self._ui.actionCloseProject.setShortcut('Ctrl+E')
        self._ui.actionExit.setShortcut('Ctrl+Q')
        self._ui.actionParallelEnvironment.setShortcut('Ctrl+P')

    def _connectSignalsSlots(self):
        self._ui.actionNewProject.triggered.connect(self._newProject)
        self._ui.actionOpenProject.triggered.connect(self._openProject)
        self._ui.menuFile.insertAction(self._ui.actionSave, self._ui.actionOpenProject)
        self._ui.menuFile.insertAction(self._ui.actionOpenProject, self._ui.actionNewProject)
        # LOOK-16: New, Open, Open Recent, separator, Save.
        self._recentMenu = installRecentMenu(self._ui.menuFile, self._ui.actionSave, self._openRecentProject)
        self._ui.menuFile.insertSeparator(self._ui.actionSave)

        self._ui.actionSave.triggered.connect(self._save)
        self._ui.actionSaveAs.triggered.connect(self._saveAs)
        self._ui.actionSaveProjectAs = QAction(self.tr('Copy project with results…'), self)
        self._ui.actionSaveProjectAs.setShortcut('Ctrl+Shift+S')
        self._ui.actionSaveProjectAs.triggered.connect(self._saveProjectAsAction)
        # Insert after Save As
        self._ui.menuFile.insertAction(self._ui.menuLoadMesh.menuAction(), self._ui.actionSaveProjectAs)
        self._ui.actionCloseProject.triggered.connect(self._closeProjectActionHandler)
        self._ui.actionExit.triggered.connect(self._exitActionHandler)

        self._ui.actionMeshInfo.triggered.connect(self._openMeshInfoDialog)
        self._ui.actionMeshScale.triggered.connect(self._openMeshScaleDialog)
        self._ui.actionMeshTranslate.triggered.connect(self._openMeshTranslateDialog)
        self._ui.actionMeshRotate.triggered.connect(self._openMeshRotateDialog)
        self._ui.menuMesh.aboutToShow.connect(self._updateMeshTransformActions)

        self._ui.actionParallelEnvironment.triggered.connect(self._openParallelEnvironmentDialog)

        self._setupThemeMenu()
        # LOOK-04: 3D view quality (anti-aliasing, transparency, graphics processor).
        self._ui.actionViewportQuality = QAction(self.tr('3D view quality…'), self)
        self._ui.actionViewportQuality.setObjectName('actionViewportQuality')
        self._ui.actionViewportQuality.triggered.connect(self._openViewportQualityDialog)
        self._ui.menuSetting.insertAction(self._ui.actionSolverEnvironment, self._ui.actionViewportQuality)
        self._ui.actionSolverEnvironment.triggered.connect(self._openSolverEnvironmentDialog)
        self._ui.actionTerminal.triggered.connect(self._actionTerminalTriggered)

        self._ui.actionAbout.triggered.connect(self._showAboutDialog)
        self._ui.actionTutorials.triggered.connect(self._openTutorials)

        # Case Tools
        self._ui.actionCheckMesh.triggered.connect(self._runCheckMesh)
        self._ui.actionCleanTimeDirs.triggered.connect(self._cleanTimeDirs)
        self._ui.actionCleanPostProcessing.triggered.connect(self._cleanPostProcessing)
        self._ui.actionOpenCaseFolder.triggered.connect(self._openCaseFolder)
        self._ui.actionValidateCase.triggered.connect(self._validateCase)
        self._ui.actionDictPreview.triggered.connect(self._openDictPreview)

        self._navigatorView.currentMenuChanged.connect(self._changeForm)
        self._navigatorView.resultObjectSelected.connect(
            self._resultObjectSelected)
        self._navigatorView.resultObjectActivated.connect(
            self._resultObjectActivated)
        self._navigatorView.resultVisibilityChanged.connect(
            self._resultVisibilityChanged)
        self._navigatorView.resultContextRequested.connect(
            self._resultContextRequested)

        self._project.projectOpened.connect(self._projectOpened)
        self._project.projectClosed.connect(self._projectClosed)
        self._project.solverStatusChanged.connect(self._solverStatusChanged)

        self._caseManager.caseLoaded.connect(self._caseLoaded)

        GraphicsDB().reportAdded.asyncConnect(self._reportAdded)
        GraphicsDB().reportUpdated.asyncConnect(self._reportUpdated)
        GraphicsDB().removingReport.asyncConnect(self._reportRemoving)


    def _disconnectSignalsSlots(self):
        self._project.projectOpened.disconnect(self._projectOpened)
        self._project.projectClosed.disconnect(self._projectClosed)
        self._project.solverStatusChanged.disconnect(self._solverStatusChanged)

        self._caseManager.caseLoaded.disconnect(self._caseLoaded)

        GraphicsDB().reportAdded.disconnect(self._reportAdded)
        GraphicsDB().reportUpdated.disconnect(self._reportUpdated)
        GraphicsDB().removingReport.disconnect(self._reportRemoving)

    @qasync.asyncSlot()
    async def _save(self):
        if getattr(self._project, 'isTempProject', False):
            # A1 P3: a temp project lives in the system temp folder; Save asks
            # where to keep it instead of writing there quietly.
            return await self._saveProjectAsAction()
        saved = await self._saveCurrentPage() and await self._saveProject()
        return saved  # STB-02: False when the page or the project write failed

    @qasync.asyncSlot()
    async def _saveAs(self):
        answer = await AsyncMessageBox().information(
            self, self.tr('Save as a new project'),
            self.tr('Only configuration and mesh are saved. (Calculation results are not copied)'),
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Ok)
        if answer == QMessageBox.StandardButton.Cancel:
            return

        self._dialog = NewProjectDialog(self, self.tr('Save as new project'),
                                        Path(AppSettings.getRecentLocation()).resolve(), flowAppProperties.projectSuffix)
        self._dialog.pathSelected.connect(self._saveAsDirectorySelected)
        self._dialog.open()

    async def _saveCurrentPage(self):
        currentPage = self._contentView.currentPage()
        if currentPage is not None:
            save = getattr(currentPage, 'save', None)
            if save is None:
                logger.warning(
                    'Ignoring save request for non-ContentPage widget %s',
                    type(currentPage).__name__)
                return True
            return await page_visits.leave(currentPage)

        return True

    def resultsDockVisible(self) -> bool:
        host = self.outputHost()
        if host is not None and not self._shell.isClassic():
            return not host.isMinimised()
        return self._dockView.outputVisible()

    def setResultsDockVisible(self, visible: bool) -> bool:
        """Show/hide the sibling output tabs in Region C; outside Classic
        this is the output area's minimise / restore (CON)."""
        host = self.outputHost()
        if host is not None and not self._shell.isClassic():
            host.restore() if visible else host.minimise()
            return not host.isMinimised()
        return self._dockView.setOutputVisible(bool(visible))

    def toggleResultsDock(self) -> bool:
        return self.setResultsDockVisible(not self.resultsDockVisible())

    @qasync.asyncSlot()
    async def _closeProjectActionHandler(self):
        await self._asyncClose(CloseType.CLOSE_PROJECT)

    @qasync.asyncSlot()
    async def _exitActionHandler(self):
        await self._asyncClose(CloseType.EXIT_APP)

    @qasync.asyncSlot()
    async def _newProject(self):
        if self._closeRunning:
            return
        if (request := await self._askNewProject()) is None:
            return   # LF: a cancelled wizard leaves the open project exactly as it was
        if self._closeRunning:
            if request is not True:
                request.forgetFolder()
            return
        app.pending_new_project, app.pending_project_path = request, None
        await self._closeForNewProject(request)

    @qasync.asyncSlot()
    async def _openProject(self):
        if self._closeRunning:
            return      # the running one keeps its target

        async def selectProjectDirectory():
            directory = await self._selectProjectDirectory()
            if not directory:
                return False

            projectPath = self._resolveProjectDirectory(Path(directory))
            if projectPath is None:
                QMessageBox.warning(
                    self,
                    self.tr('Project Open Error'),
                    self.tr('Select an SU2Flow project folder containing local.cfg and configuration.h5.'))
                return False

            if (problem := projectPathError(projectPath)) is not None:  # STB-20
                QMessageBox.warning(self, self.tr('Project Open Error'), problem)
                return False

            # STB-03: ask before the current project is closed, so Cancel
            # keeps it open.
            if not await offerRestore(self, projectPath):
                return False

            app.pending_project_path = projectPath
            app.pending_new_project = False
            return True

        if not await self._asyncClose(CloseType.CLOSE_PROJECT, selectProjectDirectory):
            app.clearPendingProjectAction()

    @qasync.asyncSlot()
    async def _openRecentProject(self, directory):
        """LOOK-16: File > Open Recent. Same checks as Open, without the folder dialog."""
        if self._closeRunning:
            return
        async def selectRecent():
            projectPath = self._resolveProjectDirectory(Path(directory))
            if projectPath is None:
                QMessageBox.warning(
                    self,
                    self.tr('Project Open Error'),
                    noProjectText(directory) if not Path(directory).exists() else
                    self.tr('Select an SU2Flow project folder containing local.cfg and configuration.h5.'))
                return False

            if (problem := projectPathError(projectPath)) is not None:  # STB-20
                QMessageBox.warning(self, self.tr('Project Open Error'), problem)
                return False

            if not await offerRestore(self, projectPath):
                return False

            app.pending_project_path = projectPath
            app.pending_new_project = False
            return True

        if not await self._asyncClose(CloseType.CLOSE_PROJECT, selectRecent):
            app.clearPendingProjectAction()

    async def _selectProjectDirectory(self):
        """Return a project directory without nesting a native Qt event loop.

        ``QFileDialog.getExistingDirectory`` is modal and runs its own event
        loop. Calling it from a qasync slot can re-enter asyncio callbacks on
        Windows, leaving background tasks pending or raising ``Cannot enter
        into task``. This non-blocking dialog keeps Qt and asyncio on the same
        event-loop turn.
        """
        dialog = QFileDialog(
            self,
            self.tr('Open SU2Flow Project'),
            AppSettings.getRecentLocation(),
        )
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptOpen)
        self._dialog = dialog

        loop = asyncio.get_running_loop()
        selected = loop.create_future()

        def finished(result):
            if selected.done():
                return
            files = dialog.selectedFiles() if result == QDialog.Accepted else []
            selected.set_result(files[0] if files else '')

        dialog.finished.connect(finished)
        dialog.open()
        try:
            return await selected
        finally:
            try:
                dialog.finished.disconnect(finished)
            except (RuntimeError, TypeError):
                pass

    def _resolveProjectDirectory(self, directory: Path):
        return resolveProjectDirectory(directory)

    def _tempProjectHasWorkToSave(self):
        try:
            if coredb.loaded() and coredb.CoreDB().hasMesh():
                return True
        except Exception:
            logger.debug('Unable to inspect temp project CoreDB mesh state', exc_info=True)

        facade = WorkflowAPIFacade.instance()
        return facade.has_poly_mesh() or facade.has_calculation_results()

    async def _asyncCloseSteps(self, closeType=CloseType.EXIT_APP, beforeClose=None):
        if not await self._saveCurrentPage():
            self._closeState = CloseState.NONE
            return False

        moved = False       # saved to another folder by this close, and not loaded there

        # Handle unsaved temp projects
        if self._project.isTempProject:
            # A1-03: settings edited without a mesh are work to save too.
            if not self._project.isModified and not self._tempProjectHasWorkToSave():
                self._cleanupTempOnClose = True
            else:
                reply = await _closeQuestion(self)(
                    self,
                    self.tr('Unsaved Project'),
                    self.tr('This project has not been saved. What would you like to do?'),
                    QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
                    QMessageBox.Cancel
                )

                if reply not in (QMessageBox.Save, QMessageBox.Discard):   # Cancel, and any other way out of the question
                    self._closeState = CloseState.NONE
                    return False  # Stay open

                if reply == QMessageBox.Save:
                    saved = await self._saveProjectAs(closing=True)   # A1-06
                    if not saved:
                        self._closeState = CloseState.NONE
                        return False  # Save cancelled - stay open
                    moved = True

                if reply == QMessageBox.Discard:
                    # Clean up temp directory after close
                    _forgetRecovery(self._project)
                    self._cleanupTempOnClose = True
                else:
                    self._cleanupTempOnClose = False

        elif self._project.isModified:
            confirm = await _closeQuestion(self)(self, self.tr('Save Changes'),
                                                       self.tr('Do you want to save your changes?'),
                                                       QMessageBox.StandardButton.Save
                                                       | QMessageBox.StandardButton.Cancel
                                                       | QMessageBox.StandardButton.Discard)
            if confirm in (QMessageBox.StandardButton.Save, QMessageBox.StandardButton.Ok):
                await self._saveOrKeepOpen()
            elif confirm != QMessageBox.StandardButton.Discard:            # Cancel, and any other way out of the question
                self._closeState = CloseState.NONE
                return False
            else:
                _forgetRecovery(self._project)

        if beforeClose is not None:
            goesOn = False
            try:
                beforeCloseResult = beforeClose()
                if inspect.isawaitable(beforeCloseResult):
                    beforeCloseResult = await beforeCloseResult
                goesOn = bool(beforeCloseResult)
            finally:
                if moved and not goesOn:     # the window stays: read the saved project, as Save As does
                    await self._project.announceSaved()
            if not goesOn:
                if hasattr(self, '_cleanupTempOnClose'):
                    self._cleanupTempOnClose = False
                self._closeState = CloseState.NONE
                return False

        for page in self._menuPages.values():       # the user has accepted: nothing films a closed project
            stopFilms = getattr(page.widget, 'stopFilms', None)
            if stopFilms is not None:
                stopFilms()

        # STB-04: a clean close (saved, or changes discarded); the recovery
        # copy goes, and no further copy is written before the project closes.
        autosave = getattr(self, '_autosave', None)
        if autosave is not None:
            autosave.discard(self._project)

        # Clean up temp directory if discarding
        temp_path = None
        if hasattr(self, '_cleanupTempOnClose') and self._cleanupTempOnClose:
            temp_path = self._project.path  # save before close
            self._cleanupTempOnClose = False

        if closeType == CloseType.CLOSE_PROJECT:
            # Switch projects in place: keep this window (and its connection to
            # the Project singleton) alive while the project is swapped, so the
            # GUI never disappears. The reopen itself happens in Baram._restart;
            # _projectOpened then reloads this window and hides the overlay.
            #
            # The old temp dir (if any) can only be removed after its lock is
            # released by the in-place close, which happens during the reopen,
            # so defer the removal to Baram.
            app.pending_cleanup_temp_path = temp_path
            await self._project.waitForBackgroundSaves()    # A01: each writes what the window still holds
            self.showLoadingOverlay()
            self._resetForReload()
            self._closeState = CloseState.NONE
            app.restart()
            return True

        # EXIT_APP: tear the window and project down for real.
        logging.getLogger().removeHandler(self._handler)
        self._handler.close()

        # V-04: a maximised window keeps its normal rect and remembers the state
        maximized = self.isMaximized()
        _windowLayoutSetFF0462({'geometry': _rectFF0462(self.normalGeometry() if maximized else self.geometry())})
        _windowLayoutSetFF0462({'maximized': maximized})  # FF-0462: app_settings.main_window_layout.set

        self._disconnectSignalsSlots()

        self._caseManager.clear()
        await Project.close()

        # Remove temp directory after project is closed; A1-01: only a folder
        # that provably is a temp project folder.
        if temp_path:
            try:
                removeTempProjectFolder(temp_path)
            except Exception:
                logger.exception('Failed to remove temp project directory: %s', temp_path)

        # 5.3.1: LayoutState first, then QtAds' own state as a Classic one so
        # region_c_dock_state_v2 stays readable by older builds.
        self._shell.close()
        if not self._shell.isClassic():
            self._dockView.placeOutput('classic', 'bottom', {})
        else:
            try:
                _windowLayoutSetFF0462({'shell_splitter_sizes': list(self._ui.splitter.sizes())}, quiet=True)
            except Exception:
                logger.debug('Could not persist shell splitter sizes', exc_info=True)
        self._dockView.close()

        self._closeState = CloseState.CLOSING

        app.quit()

        return True

    def _updateMeshTransformActions(self):
        """Scale, Translate and Rotate need a loaded mesh: they are offered only then."""
        loaded = bool(coredb.CoreDB().getRegions())
        for action in (self._ui.actionMeshScale, self._ui.actionMeshTranslate, self._ui.actionMeshRotate):
            action.setEnabled(loaded)

    def _openMeshInfoDialog(self):
        self._dialog = MeshInfoDialog(self)
        self._dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        self._dialog.show()  # Call "show()" for "ApplicationModal"

    # The SU2 mesh transform (su2flow/desktop_transform.py) wraps these three. They run without a mesh only.
    def _scaleMesh(self):
        QMessageBox.information(self, self.tr('Mesh Scaling'), self.tr('Load a mesh first.'))

    def _translateMesh(self):
        QMessageBox.information(self, self.tr('Mesh Translation'), self.tr('Load a mesh first.'))

    def _rotateMesh(self):
        QMessageBox.information(self, self.tr('Mesh Rotation'), self.tr('Load a mesh first.'))

    def _openMeshScaleDialog(self):
        self._dialog = MeshScaleDialog(self)
        self._dialog.accepted.connect(self._scaleMesh)
        self._dialog.open()

    def _openMeshTranslateDialog(self):
        self._dialog = MeshTranslateDialog(self)
        self._dialog.accepted.connect(self._translateMesh)
        self._dialog.open()

    def _openMeshRotateDialog(self):
        self._dialog = MeshRotateDialog(self)
        self._dialog.accepted.connect(self._rotateMesh)
        self._dialog.open()

    def _openParallelEnvironmentDialog(self):
        """Open V1 local execution settings from a menu QAction.

        This slot is intentionally synchronous: QAction.triggered is a regular
        Qt signal and the dialog construction itself performs no async work.
        The former async wrapper could consume the menu activation without
        ever presenting the non-blocking dialog on some qasync/Qt builds.
        """
        environment = ParallelEnvironment(int(Project.instance().np), ParallelType.LOCAL_MACHINE, '')
        self._dialog = ParallelEnvironmentDialog(self, environment)
        self._dialog.accepted.connect(self._updateParallelEnvironment)
        self._dialog.show()
        self._dialog.raise_()
        self._dialog.activateWindow()

    def _openSolverEnvironmentDialog(self):
        from su2flow import solver_environment
        solver_environment.show(self)

    def _openViewportQualityDialog(self):
        self._dialog = ViewportQualityDialog(self)
        self._dialog.open()

    @qasync.asyncSlot()
    async def _saveAsDirectorySelected(self, path):
        if await self._saveCurrentPage():
            progressDialog = ProgressDialog(self, self.tr('Save setup as new project'))
            progressDialog.open()

            progressDialog.setLabelText(self.tr('Saving project'))

            if not await self._writeProjectAs(path, progressDialog):  # STB-02
                return self._copySaved(False)
            recordOpenedProject(path)   # LOOK-16
            progressDialog.close()
            return self._copySaved(True)
        return self._copySaved(False)

    @qasync.asyncSlot()
    async def _changeForm(self, currentMenu, previousMenu=-1):
        if previousMenu > -1:
            previousPage = self._menuPages[previousMenu]
            if previousPage.widget and previousPage.widget == self._contentView.currentPage():
                if not await page_visits.leave(previousPage.widget, quitting=True):
                    QTimer.singleShot(0, lambda: self._navigatorView.setCurrentMenu(previousMenu))
                    return

        self._loadForm(currentMenu)

    def _loadForm(self, currentMenu):
        page = self._menuPages[currentMenu]
        if not page.isCreated():
            page.createPage(self._ui.formView)
            self._contentView.addPage(page)

        category = self._resultsMenuCategories.get(currentMenu)
        if category is not None and hasattr(page.widget, 'setActiveCategory'):
            page.widget.setActiveCategory(category)

        self._contentView.changePane(page)
        results = self._visualResultsPage
        if results.isCreated():
            results.widget._viewport.setStateCardShown(category is not None)
        try:
            self._shell.onPageChanged(MenuItem(currentMenu))
        except ValueError:
            pass

    def _resultsController(self, category=None):
        """Return the shared Results controller without routing an object row
        through the MenuItem/page-change signal path."""
        page = self._visualResultsPage
        if not page.isCreated():
            page.createPage(self._ui.formView)
            self._contentView.addPage(page)
        if category is not None:
            page.widget.setActiveCategory(category)
        self._contentView.changePane(page)
        page.widget._viewport.setStateCardShown(True)
        return page.widget

    def _resultObjectSelected(self, ref):
        controller = self._resultsController(ref.category)
        self._shell.onPageChanged(MenuItem(self._navigatorView.currentMenu()))    # the header names the page shown
        controller.selectOutlineRef(ref)

    def _resultObjectActivated(self, ref):
        controller = self._resultsController(ref.category)
        controller.activateOutlineRef(ref)

    def _resultVisibilityChanged(self, ref, visible):
        controller = self._resultsController(ref.category)
        controller.visibilityOutlineRef(ref, visible)

    def _resultContextRequested(self, ref, globalPos):
        if ref is None or isinstance(ref, str):
            return
        controller = self._resultsController(ref.category)
        controller.contextOutlineRef(ref, globalPos)

    def _showAboutDialog(self):
        self._dialog = AboutDialog(self)
        self._dialog.open()

    def _openTutorials(self):
        QDesktopServices.openUrl(QUrl(SU2_TUTORIALS_URL))

    def meshUpdated(self):
        # Opening/rebuilding an already-saved project must not rewrite its
        # original config; that auto-save is what silently mutated originals on
        # open. Persist only when not suppressed (i.e. explicit mesh import, or a
        # temp/new project where there is no original to protect).
        if not getattr(self, '_suppressOriginalWrite', False):
            self._project.saveInBackground()  # WB3: save worker writes; a failure shows a notice, project stays modified
        # self._ui.menuMesh.setEnabled(True)
        # self._ui.menuParallel.setEnabled(True)
        self._navigatorView.updateEnabled()
        self._shell.refreshOutline()

        targets = [
            MenuItem.MENU_SETUP_MODELS.value,
            MenuItem.MENU_SETUP_CELL_ZONE_CONDITIONS.value,
            MenuItem.MENU_SETUP_BOUNDARY_CONDITIONS.value,
            MenuItem.MENU_SETUP_MULTI_REGION_COUPLING.value,
            MenuItem.MENU_SETUP_DYNAMIC_MESH.value,
            MenuItem.MENU_SOLUTION_NUMERICAL_CONDITIONS.value,
            MenuItem.MENU_SOLUTION_MONITORS.value,
            MenuItem.MENU_SOLUTION_INITIALIZATION.value,
        ]

        for page in [self._menuPages[menu] for menu in targets]:
            if page.isCreated():
                self._contentView.removePage(page)
                page.removePage()

        currentMenu = self._navigatorView.currentMenu()
        if currentMenu in targets:
            self._loadForm(currentMenu)

    @qasync.asyncSlot()
    async def _solverStatusChanged(self, status, name, liveStatusChanged=False):
        # The menus stay on. Their commands say what an active run does not allow.
        self._navigatorView.updateEnabled()
        self._shell.refreshOutline()
        self._shell.onSolverStatus(status)

    @qasync.asyncSlot()
    async def _projectOpened(self):
        if not self._project.isTempProject:
            recordOpenedProject(self._project.path)   # LOOK-16
        self._setTerminalCaseAvailable(True)
        self._autosave.start(self._project)   # STB-04
        # The project may have changed location (in-place switch); re-point the
        # rotating file log at the now-current project before anything logs.
        self._swapLogHandler()

        self._caseManager.load(LiveCase())

        # An already-saved (non-temp) project must NOT have its original
        # configuration.h5 rewritten just by being opened. Loading, migrating and
        # any mesh rebuild stay in-memory; they are persisted only on an explicit
        # Save. (Temp/new/recovery projects still persist — there is no original
        # to protect, and recovery needs to write its fresh config.)
        self._suppressOriginalWrite = not self._project.isTempProject

        if self._caseManager.isRunning():
            targetMenu = MenuItem.MENU_SOLUTION_RUN.value
            self._navigatorView.setCurrentMenu(targetMenu)
            self.showResiduals()
        else:
            targetMenu = MenuItem.MENU_SETUP_GENERAL.value
            self._navigatorView.setCurrentMenu(targetMenu)
            self.focusMeshTab()

        # 5.3.1: docks re-created by the load land in the active arrangement.
        if not self._shell.isClassic():
            self._shell.apply(self._shell.state())

        # During an in-place project switch _resetForReload removes every
        # project-backed page. If the new project's target menu is the same as
        # the old selection, QTreeWidget does not emit currentItemChanged and
        # the content view would remain on its empty placeholder ("TextLabel").
        # Loading explicitly is safe when the signal did fire too: MenuPage
        # creation is idempotent and ContentView simply selects the same page.
        self._loadForm(targetMenu)

        # Bug A safety net: once the window is shown and real frame metrics exist,
        # guarantee it sits fully on its screen.
        QTimer.singleShot(0, self._ensureOnScreen)

        progressDialog = ProgressDialog(self, self.tr('Case Loading'), cancelable=True)
        progressDialog.showCancelButton()
        progressDialog.open()

        # Wrap the whole load so any failure closes the dialog and surfaces an
        # error, instead of stranding the "Case Loading" dialog (which looks like
        # a hang) when a step raises before the first progress update.
        try:
            CacheManager.load()

            db = coredb.CoreDB()
            ScaffoldsDB().load()
            if db.hasMesh():
                # Workaround to give some time for QT to set up timer or event loop.
                # This workaround is not necessary on Windows because BARAM for Windows
                #     uses custom-built VTK that is compiled with VTK_ALLOWTHREADS
                await asyncio.sleep(0.1)

                async with CaseReader() as reader:
                    await reader.setupReader()

                ScaffoldsDB().load()
                # FF-1114b: read once at open, boundary first (PolyMeshLoader.loadAtOpen).
                loader = PolyMeshLoader()
                loader.progress.connect(progressDialog.setLabelText)
                await loader.loadAtOpen(GraphicsDB().load,
                                        lambda coro: self._runCancelableLoad(progressDialog, coro))

            if not progressDialog.isCanceled():
                progressDialog.setLabelText(self.tr('Building Graphics Reports'))
        except Exception as ex:
            logger.exception('Case loading failed during project open')
            await AsyncMessageBox().warning(
                self, self.tr('Case Loading Error'),
                self._project.notReopenedNote() + self.tr('Failed to load the case:\n' + str(ex)))
        finally:
            self._suppressOriginalWrite = False
            self._navigatorView.updateEnabled()
            self._shell.refreshOutline()
            progressDialog.close()
            # The new project is loaded — reveal the window again.
            self.hideLoadingOverlay()

    # Last-resort watchdog: a typical mesh load is well under a second, so if a
    # load is still running after this long something is wedged. Abort it rather
    # than letting the GUI hang indefinitely. The user can also Cancel sooner.
    MESH_LOAD_TIMEOUT_SECONDS = 180

    async def _runCancelableLoad(self, progressDialog, coro, transactional=False) -> bool:
        """Await a mesh-load coroutine while letting the user cancel it.

        Runs the coroutine as a task so the Cancel button can request its
        cancellation. Returns True only if the load completed; False if the user
        cancelled, it timed out, or it raised. Never lets the load wedge the app.

        When ``transactional`` is set, the load runs inside a CoreDB transaction
        (required by loadMesh's DB writes); a cancel, timeout or failure rolls it
        back so the project is never left with a half-built mesh.
        """
        task = asyncio.ensure_future(coro)
        progressDialog.cancelClicked.connect(task.cancel)
        try:
            if transactional:
                with coredb.CoreDB():
                    await asyncio.wait_for(task, timeout := self._meshLoadTimeoutSeconds())
            else:
                await asyncio.wait_for(task, timeout := self._meshLoadTimeoutSeconds())
            return True
        except asyncio.TimeoutError:
            logger.error('Case loading timed out after %ss; aborting to avoid a hang',
                         timeout)
            progressDialog.finish(self.tr('Mesh loading took too long and was aborted.'))
            return False
        except asyncio.CancelledError:
            logger.info('Case loading cancelled by user')
            return False
        except Exception as ex:
            logger.exception('Case loading failed')
            progressDialog.finish(self.tr('Error occurred:\n' + str(ex)))
            return False
        finally:
            try:
                progressDialog.cancelClicked.disconnect(task.cancel)
            except (RuntimeError, TypeError):
                pass

    @qasync.asyncSlot()
    async def _caseLoaded(self, name=None):
        self._updateWindowTitle(name)
        self._refreshSolverEnvStatus()

    @staticmethod
    def _codeBuildStamp():
        """Newest source mtime under su2flow_ui/view \u2014 proves WHICH code tree is running.

        Shown in the window title so 'the GUI looks the same' can be checked
        against the actual files on disk in one glance.
        """
        import datetime
        from pathlib import Path
        try:
            view_dir = Path(__file__).resolve().parents[1]   # su2flow_ui/view
            newest = max(p.stat().st_mtime for p in view_dir.glob('**/*.py')
                         if '__pycache__' not in p.parts)
            return datetime.datetime.fromtimestamp(newest).strftime('build %Y-%m-%d %H:%M')
        except (ValueError, OSError):
            return 'build unknown'

    def _updateWindowTitle(self, name=None):
        """Update the window title based on project state."""
        app_name = f'{flowAppProperties.fullName} [{self._codeBuildStamp()}]'

        if self._project.isTempProject:
            self.setWindowTitle(f'{app_name} \u2014 Unsaved Project')
        else:
            if name:
                self.setWindowTitle(f'{app_name} \u2014 {name} ({self._project.path})')
            else:
                self.setWindowTitle(f'{app_name} \u2014 {self._project.path}')

    @qasync.asyncSlot()
    async def _saveProjectAsAction(self):
        """File > Save Project As (Ctrl+Shift+S). T3-08: the current page's
        pending edits are applied first, as File > Save does."""
        if not await self._saveCurrentPage():
            return False
        return await self._saveProjectAs()

    @property
    def _dialog(self):
        """The dialog that a menu entry opened last."""
        return self.__dict__.get('_menuDialog')

    @_dialog.setter
    def _dialog(self, dialog):
        # Each entry makes a new dialog. The closed one before it was kept as a child of the window for good.
        import shiboken6
        old = self.__dict__.get('_menuDialog')
        self.__dict__['_menuDialog'] = dialog
        if isinstance(old, QDialog) and old is not dialog and shiboken6.isValid(old) and not old.isVisible():
            old.deleteLater()

    async def _awaitDialog(self, dialog, resultOf):
        """A1-10: open *dialog* without a nested event loop and return
        resultOf(accepted) once it closes."""
        self._dialog = dialog
        future = asyncio.get_running_loop().create_future()

        def finished(result):
            if not future.done():
                future.set_result(resultOf(result == QDialog.DialogCode.Accepted))

        dialog.finished.connect(finished)
        dialog.open()
        try:
            return await future
        finally:
            try:
                dialog.finished.disconnect(finished)
            except (RuntimeError, TypeError):
                pass

    async def _askSaveProjectLocation(self) -> str:
        dialog = QFileDialog(self, self.tr('Choose Location for SU2Flow Project'),
                             AppSettings.getRecentLocation() or str(Path.home()))
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptOpen)
        files = await self._awaitDialog(dialog, lambda accepted: dialog.selectedFiles() if accepted else [])
        return files[0] if files else ''

    async def _askProjectName(self) -> str:
        dialog = QInputDialog(self)
        dialog.setWindowTitle(self.tr('Project Name'))
        dialog.setLabelText(self.tr('Enter project name:'))
        dialog.setTextValue('MyProject')
        return await self._awaitDialog(dialog, lambda accepted: dialog.textValue() if accepted else '')

    async def _saveProjectAs(self, closing=False):
        """
        Show Save Project dialog and promote temp/copy project.
        Returns True if save succeeded, False if cancelled or failed.
        *closing*: called from the close steps, which close the project next
        (A1-06: the saved copy is not loaded into the window).
        """
        _flushPendingPageEdits()   # P1-14
        directory = await self._askSaveProjectLocation()

        if not directory:
            return False  # User cancelled

        project_name = await self._askProjectName()

        if not project_name:
            return False  # User cancelled

        from su2flow.desktop_classic_api import folder_name
        project_name = project_name.strip()
        try:
            folder_name(project_name)
        except ValueError as e:
            await AsyncMessageBox().warning(self, self.tr('Cannot save here'), str(e))
            return False

        # Build project path with .su2flow suffix
        suffix = flowAppProperties.projectSuffix
        project_path = Path(directory) / f'{project_name}{suffix}'

        if (problem := projectPathError(project_path)) is not None:  # STB-20
            await AsyncMessageBox().warning(self, self.tr('Cannot save here'), problem)
            return False

        # T3-01: never inside (or onto) the project being saved.
        if (problem := saveAsTargetError(self._project.path, project_path)) is not None:
            await AsyncMessageBox().warning(self, self.tr('Cannot save here'), problem)
            return False
        # The new project that waits for this save has its empty folder already.
        if saveAsTargetError(getattr(app.pending_new_project, 'path', None), project_path) is not None:
            await AsyncMessageBox().warning(
                self, self.tr('Cannot save here'),
                self.tr('{0} is the folder of the new project. Choose another name or location for the open '
                        'project.').format(project_path))
            return False

        # Safety: block overwrite of non-empty existing directories
        if project_path.exists():
            contents = list(project_path.iterdir())
            if contents:
                await AsyncMessageBox().warning(
                    self,
                    self.tr('Directory Not Empty'),
                    self.tr(
                        'The directory "{0}" already exists '
                        'and is not empty.\n\n'
                        'Please choose a different name or location.'
                    ).format(project_path.name)
                )
                return False  # Block overwrite

        # Perform save
        success = await self._project.promoteToSaved(project_path, reload=not closing)

        if success:
            recordOpenedProject(project_path)   # LOOK-16
            self._updateWindowTitle()
            # LOOK-19: a success needs no decision, so no modal box.
            notice.showNotice(self, self.tr('Project saved'), self.tr('Project saved to {0}').format(project_path))
            return True
        else:
            reason = getattr(self._project, 'lastSaveError', None)
            if getattr(self._project, 'lastSaveNotReopened', False):     # the files are there
                await AsyncMessageBox().critical(self, self.tr('Saved, but Not Reopened'), reason)
                return False
            await AsyncMessageBox().critical(
                self,
                self.tr('Save Failed'),
                _saveFailedText(reason) if reason
                else self.tr('Failed to save the project. Check permissions and disk space.')
            )
            return False

    def _setupThemeMenu(self):
        from su2flow_ui.view.theming import Theme, themeManager

        menu = self._ui.menuSetting.addMenu(self.tr('&Theme'))
        self._ui.menuSetting.insertMenu(self._ui.actionSolverEnvironment, menu)
        group = QActionGroup(self)
        group.setExclusive(True)

        configured = themeManager.configured()
        for theme, label in ((Theme.SYSTEM, self.tr('Follow system')),
                             (Theme.LIGHT, self.tr('Light')),
                             (Theme.DARK, self.tr('Dark'))):
            action = QAction(label, self, checkable=True)
            action.setChecked(theme is configured)
            action.triggered.connect(lambda _checked=False, t=theme: themeManager.setTheme(t))
            group.addAction(action)
            menu.addAction(action)

        self._themeMenu = menu

    def _transactionListenerFailed(self, hook, error):
        self.statusBar().showMessage(
            self.tr('A save or update step failed after a change (%s): %s') % (hook, error), 10000)

    def openPlotDock(self, title, data, logY=False):
        """Spawn a new chart dock tab (one per Results > Plots "Plot" press)
        in the dock column, next to Console/Mesh/Residuals/Monitor, and bring
        it to the front. Returns the dock so callers can refresh it in place
        (e.g. History live mode)."""
        dock = PlotDock(title, self._dockView.manager)
        dock.setObjectName(f'regionC.plot.{len(self._plotDocks) + 1}')
        dock.setData(data, title, logY)
        self._dockView.addDockWidget(dock)
        self._shell.placeOutputDock(dock); dock.viewer = self._shell.viewportTools()   # RG-41: shows it large
        self._plotDocks.append(dock)
        dock.destroyed.connect(
            lambda _obj=None, item=dock: self._prunePlotDock(item))
        try:
            dock.setAsCurrentTab()
        except Exception:
            dock.raise_()
        return dock

    def _prunePlotDock(self, dock) -> None:
        try:
            self._plotDocks.remove(dock)
        except ValueError:
            pass

    async def _reportAdded(self, uuid: UUID):
        page = self._visualResultsPage.widget
        if page is not None:
            page._populate(selectUid=uuid)

    async def _reportUpdated(self, uuid: UUID):
        page = self._visualResultsPage.widget
        if page is not None:
            page._populate()   # RG-96: an update (each played time is one) leaves the selection alone

    async def _reportRemoving(self, uuid: UUID):
        page = self._visualResultsPage.widget
        if page is not None and page._viewport.currentGraphicUid == uuid:
            page._viewport.clear()

    def _projectClosed(self):
        from su2flow_ui.view.results.graphics.viewport_dialogs import FieldValuesDialog
        for window in self.findChildren(FieldValuesDialog):     # the values of the closed case
            window.hide()
        tasks.cancel_project()   # STB-14: nothing may run on against the closed project
        self._setTerminalCaseAvailable(False)
        autosave = getattr(self, '_autosave', None)   # STB-04
        if autosave is not None:
            autosave.stop()
        # A case switch reuses this window: the Results viewport must not keep the closed
        # case's graphics in its display list (Save Scene / Display State would store them).
        # The host lives in the Mesh/rendering dock (shared with the Results workspace page,
        # which _resetForReload has already discarded by the time the project closes).
        dock = getattr(self, '_renderingDock', None)
        host = dock.widget() if dock is not None else None
        if host is not None and hasattr(host, 'clear'):
            host.clear()
        view = host.currentView() if hasattr(host, 'currentView') else None
        if hasattr(view, 'resetForClosedProject'):
            view.resetForClosedProject()
        visualResults = getattr(self, '_visualResultsPage', None)
        shown = getattr(getattr(visualResults, 'widget', None), '_shownObjects', None)
        if shown is not None:
            shown.forgetCaseMesh()

    def _setTerminalCaseAvailable(self, available: bool):
        self._ui.actionTerminal.setEnabled(bool(available))
        self._ui.actionTerminal.setToolTip(
            "" if available else self.tr("Open a case to use the terminal."))

    @qasync.asyncSlot()
    async def _actionTerminalTriggered(self):
        path = WorkflowAPIFacade.caseRoot()
        if path is None or not path.is_dir():
            self._projectClosed()
            return
        try:
            await openTerminal(path)      # su2flow/desktop_project_commands.py
        except Exception as exc:
            logger.exception("Terminal launch failed")
            await AsyncMessageBox().critical(
                self, self.tr("Terminal Launch Failed"), str(exc))

    def _retranslateUi(self):
        self._ui.actionNewProject.setText(QCoreApplication.translate("MainWindow", u"New project…", None))
        self._ui.actionOpenProject.setText(QCoreApplication.translate("MainWindow", u"Open project…", None))
        self._ui.actionTerminal.setText(QCoreApplication.translate("MainWindow", u"&Terminal", None))

    # ── Case Tools ──

    def _runCheckMesh(self):
        # su2_mesh.py replaces this for a project with a mesh
        QMessageBox.information(self, self.tr('Check mesh'), self.tr('No mesh loaded.'))

    def _openCaseFolder(self):
        from su2flow_ui.commands.case_tools import rules
        from su2flow.original_commands import _project_folder
        try:
            rules.open_folder(_project_folder(self))
        except (OSError, ValueError) as error:
            QMessageBox.information(self, self.tr('Open Folder'), str(error))

    def navigateToMenu(self, menuName: str) -> bool:
        """W3-B (GFX-B-24): the public way for another view to switch the
        navigator to ``MenuItem.<menuName>``; results views no longer reach
        into ``_navigatorView``.  Returns False for an unknown name."""
        item = getattr(MenuItem, menuName, None)
        if item is None:
            return False
        self._navigatorView.setCurrentMenu(item.value)
        return True

    def publishResultsObjects(self, refs) -> None:
        """W3-B (GFX-B-24): the Results workspace publishes its object outline
        here instead of reaching into ``_navigatorView``."""
        navigator = getattr(self, '_navigatorView', None)
        if navigator is not None and hasattr(navigator, 'replaceResultsObjects'):
            navigator.replaceResultsObjects(refs)

    # ------------------------------------------------------------------
    # GH S3 (STB-01, STB-02, STB-18, FRZ-03). Kept at the class end so the
    # lines that register entries cite above do not move.

    async def _asyncClose(self, closeType=CloseType.EXIT_APP, beforeClose=None):
        """STB-01: run the close steps so that the close state always
        recovers. An unexpected error is logged, the state is reset and, on
        exit, the user may close anyway instead of being left with a window
        that ignores every later close request."""
        if getattr(self, '_closeRunning', False):
            return False
        self._closeRunning = True
        try:
            return await self._asyncCloseOnce(closeType, beforeClose)
        finally:
            self._closeRunning = False

    async def _asyncCloseOnce(self, closeType, beforeClose):
        # P1-14: before the steps ask whether the project has unsaved changes.
        _flushPendingPageEdits()
        try:
            return await self._asyncCloseSteps(closeType, beforeClose)
        except _CloseAborted:
            # The save failed and already told the user why; stay open.
            self._closeState = CloseState.NONE
            return False
        except asyncio.CancelledError:
            self._closeState = CloseState.NONE
            raise
        except Exception as e:
            logger.exception('Closing failed')
            self._closeState = CloseState.NONE
            self.hideLoadingOverlay()
            if closeType != CloseType.EXIT_APP:
                if getattr(self, '_commandQuit', None) is None:   # S5-6 B3: a command's close asks nothing
                    await AsyncMessageBox().critical(
                        self, self.tr('Close Failed'),
                        self.tr('Closing the project failed: {0}').format(_errorText(e)))
                return False
            if getattr(self, '_commandQuit', None) is not None:
                # app.quit asks nothing: as "Close anyway"
                await self._forceClose()
                return True
            choice = await self._askButtons(
                QMessageBox.Icon.Critical, self.tr('Close Failed'),
                self.tr('Closing failed: {0}. Close anyway?').format(_errorText(e)),
                [(QMessageBox.StandardButton.Yes, self.tr('Close anyway')),
                 (QMessageBox.StandardButton.Cancel, self.tr('Cancel'))],
                QMessageBox.StandardButton.Cancel)
            if choice != QMessageBox.StandardButton.Yes:
                return False
            await self._forceClose()
            return True

    async def _forceClose(self):
        """STB-01 "Close anyway": best-effort teardown. Every step is guarded
        on its own so one failure does not stop the rest; the app always
        quits."""
        async def step(name, fn):
            try:
                result = fn()
                if inspect.isawaitable(result):
                    await result
            except Exception:
                logger.warning('Close anyway: %s failed', name, exc_info=True)

        def removeHandler():
            logging.getLogger().removeHandler(self._handler)
            self._handler.close()

        await step('log handler', removeHandler)
        await step('window geometry', lambda: _windowLayoutSetFF0462({'geometry': _rectFF0462(self.geometry())}))
        await step('signals', self._disconnectSignalsSlots)
        await step('case manager', self._caseManager.clear)
        await step('project', Project.close)
        await step('shell', self._shell.close)
        await step('docks', self._dockView.close)
        self._closeState = CloseState.CLOSING
        app.quit()

    async def _askButtons(self, icon, title, text, buttons, defaultButton):
        """A non-blocking message box whose standard buttons carry custom
        labels. ``buttons`` is a list of (StandardButton, label). Returns the
        StandardButton chosen (Escape or the close box gives Cancel)."""
        box = QMessageBox(icon, title, text, parent=self)
        for standard, label in buttons:
            box.addButton(standard)
            box.button(standard).setText(label)
        box.setDefaultButton(defaultButton)
        box.setWindowModality(Qt.WindowModality.ApplicationModal)
        future = asyncio.get_running_loop().create_future()

        def finished(_result):
            if not future.done():
                clicked = box.clickedButton()
                future.set_result(box.standardButton(clicked) if clicked is not None
                                  else QMessageBox.StandardButton.Cancel)

        box.finished.connect(finished)
        box.open()
        return await future

    def _autosaveBlocked(self) -> bool:
        """STB-04: no recovery copy while the window closes (a save is checked by the service itself)."""
        return self._closeState != CloseState.NONE

    def _autosaveNotice(self, text):
        showNotice(self, self.tr('Autosave'), text)

    def _solverRunning(self) -> bool:
        # A3-03: the live case has no name (only batch cases do), so the name
        # is not part of the test; a running live or batch case both count.
        try:
            return bool(self._caseManager.isRunning())
        except Exception:
            logger.warning('Could not read the solver state on exit', exc_info=True)
            return True  # FA-A65-3: an unreadable state is treated as running, so the exit asks

    async def _saveProject(self) -> bool:
        """STB-02: a failed write (disk full, locked file) must not look like
        success. The modified flag stays set because FileDB clears it only
        after a completed write."""
        try:
            await self._saveProjectAtomically()   # LF: on the save worker; waits for the write
        except Exception as e:
            logger.exception('Project save failed')
            await AsyncMessageBox().critical(
                self, self.tr('Save Failed'),
                _saveFailedText(_errorText(e)))
            return False
        return True

    async def _saveOrKeepOpen(self):
        """STB-02 on close: a failed save keeps the window open."""
        if not await self._save():
            raise _CloseAborted()

    async def _writeProjectAs(self, path, progressDialog) -> bool:
        """STB-02 for Save as: show the error and close the progress dialog
        instead of leaving it up over a failure."""
        _flushPendingPageEdits()   # P1-14
        if (problem := saveAsTargetError(self._project.path, path)) is not None:   # T3-01
            progressDialog.close()
            await AsyncMessageBox().warning(self, self.tr('Cannot save here'), problem)
            return False
        from core.source_store import Cancelled
        from su2flow import save_as_files, save_notice
        try:
            await save_as_files.save(self, path, progressDialog)
        except Cancelled:
            progressDialog.close()
            save_notice.tell(self.tr('Save As was canceled. Nothing was saved.'), self)
            return False
        except Exception as e:
            logger.exception('Project save as failed')
            progressDialog.close()
            await AsyncMessageBox().critical(
                self, self.tr('Save Failed'),
                _saveFailedText(_errorText(e)))
            return False
        return True

    # FRZ-03: the mesh-load watchdog grows with the mesh. 60 s per million
    # cells is generous: a 1 M cell load takes a few seconds even over the
    # WSL share, so only a wedged load reaches it, while a 10-100 M cell case
    # gets 10-100 min instead of being rolled back at 3 min. The floor stays
    # MESH_LOAD_TIMEOUT_SECONDS, and Cancel is the user's way out any time.
    MESH_LOAD_SECONDS_PER_MILLION_CELLS = 60

    def _meshLoadTimeoutSeconds(self) -> float:
        """max(180 s, 60 s per million elements of the SU2 mesh)."""
        try:
            geometry = getattr(self, 'su2_geometry', None)
            cells = sum(len(zone.elements) for zone in geometry[1].zones) if geometry else 0
        except Exception:
            logger.warning('Could not size the mesh load watchdog', exc_info=True)
            return self.MESH_LOAD_TIMEOUT_SECONDS
        return max(self.MESH_LOAD_TIMEOUT_SECONDS,
                   self.MESH_LOAD_SECONDS_PER_MILLION_CELLS * cells / 1e6)

    async def _askNewProject(self):
        """LF: File > New Project runs the case wizard over the open project,
        which the wizard does not touch. Returns the switch request once it is
        accepted (the project folder made), None on Cancel or when the folder
        cannot be made, or True when no CoreDB is open (the wizard then runs
        after the close, as before)."""
        if not coredb.loaded():
            return True
        from su2flow_ui.view.case_wizard.case_wizard import CaseWizard
        wizard = CaseWizard(self)
        if not await self._awaitDialog(wizard, lambda accepted: accepted):
            return None
        request = wizard.newProjectRequest()
        try:
            request.createFolder()
        except OSError as e:
            logger.warning('Could not create the project folder %s', request.path, exc_info=True)
            await AsyncMessageBox().warning(
                self, self.tr('New project'),
                self.tr('The project folder could not be created.\n\n{0}').format(_errorText(e)))
            return None
        return request

    async def _closeForNewProject(self, request):
        """LF: the close flow of an accepted New Project. If it stops (Cancel
        at the save question, a failed save), nothing is switched: the request
        is dropped and the empty folder it made is removed."""
        if not await self._asyncClose(CloseType.CLOSE_PROJECT):
            app.clearPendingProjectAction()
            if request is not True:
                request.forgetFolder()

    # A save that a newer one replaced before it started is asked again, so the
    # caller waits for a write of its own; this many times, then for the newer.
    SAVE_SUPERSEDED_RETRIES = 3

    async def _saveProjectAtomically(self):
        """LF: write the project through the atomic save (Project.saveInBackground:
        .tmp, fsync, .bak, os.replace on the save worker) and return once the
        current settings are on disk. Raises the save's error, which the caller
        shows; the task does not also report it."""
        _flushPendingPageEdits()   # P1-14: File Save, save on close, the rebuilt-mesh save
        for _ in range(self.SAVE_SUPERSEDED_RETRIES):
            if await self._project.saveInBackground(report=False):
                return
        await self._project.waitForBackgroundSaves()


class _CloseAborted(Exception):
    """A close step already told the user why the window stays open."""


def _projectLogHandler(projectPath) -> RotatingFileHandler:
    """STB-08: the per-project rotating log (10 MB x 5). It opens lazily
    (delay=True), and a project folder that cannot be written (read-only,
    full, locked) falls back to a temp log folder instead of blocking the
    project open."""
    import tempfile
    target = Path(projectPath) / 'log.txt'
    try:
        with open(target, 'a'):
            pass
    except OSError as e:
        fallbackDir = Path(tempfile.gettempdir()) / 'SU2Flow' / 'logs'
        fallback = fallbackDir / f'{Path(projectPath).name or "project"}_log.txt'
        logger.warning('Cannot write the project log %s (%s); logging to %s instead',
                       target, e, fallback)
        try:
            fallbackDir.mkdir(parents=True, exist_ok=True)
        except OSError:
            logger.warning('Cannot create the fallback log folder %s', fallbackDir, exc_info=True)
        target = fallback
    return RotatingFileHandler(target, maxBytes=10485760, backupCount=5, delay=True)


def _errorText(e: BaseException) -> str:
    """A short user-facing reason: the OS error text where there is one."""
    if isinstance(e, OSError) and e.strerror:
        return f'{e.strerror}: {e.filename}' if e.filename else e.strerror
    return str(e) or type(e).__name__


def _saveFailedText(reason: str) -> str:
    """The text of the Save Failed box. A reason that already says so stands alone."""
    if reason.startswith(('The project could not be saved', 'The project was not saved')):
        return reason
    return QCoreApplication.translate('MainWindow', 'The project could not be saved.\n\n{0}').format(reason)


def _flushPendingPageEdits():
    """P1-14: write the edits that open pages hold on a debounce timer before
    a save takes its snapshot of the project. Results Animations saves its
    recipes 300 ms after an edit (saveRecipes) and Scenes coalesces tool
    edits (flushPending); a save inside that window missed them. A page whose
    recipe timer is idle is left alone, so a save does not mark an unchanged
    project modified."""
    from PySide6.QtWidgets import QApplication
    try:
        widgets = QApplication.allWidgets()
    except Exception:
        logger.debug('No widgets to flush before the save', exc_info=True)
        return
    for widget in widgets:
        try:
            flush = getattr(widget, 'flushPending', None)
            if callable(flush):
                flush()
            saveRecipes = getattr(widget, 'saveRecipes', None)
            if callable(saveRecipes):
                timer = getattr(widget, '_saveTimer', None)
                if timer is None or timer.isActive():
                    saveRecipes()
        except RuntimeError:
            pass   # a widget whose C++ side is already gone
        except Exception:
            logger.warning('A pending page edit could not be written before the save', exc_info=True)


def _attachCommandHosts(init):
    """Once the window exists, it lends its parts to the commands and shows the
    local API (planning/app_api/W2_WIRING_TODO.md):

    * S5-6 part B3: the File menu, the Outline, View > Terminal and Settings >
      Theme (window.*, the ``project_window`` part);
    * S5-6: the local API status light in the status bar, Settings > Local API...
      (the on/off switch; the API stays off by default) and app.quit / app.state
      (``set_app_host``)."""
    import functools

    @functools.wraps(init)
    def __init__(self, *args, **kwargs):
        init(self, *args, **kwargs)
        from su2flow_ui.view.main_window import window_host
        window_host.attach(self)        # S5-6 part B3: window.* (project, pages, outline, terminal, theme)
        _attachLocalApi(self)
    return __init__


MainWindow.__init__ = _attachCommandHosts(MainWindow.__init__)


def _attachLocalApi(window):
    from su2flow_ui.commands.core.app_ops import set_app_host
    from su2flow_ui.view.widgets_local_api.status_light import LocalApiLight

    # a QToolButton, not a QLabel: _refreshSolverEnvStatus removes the bar's labels
    window._localApiLight = LocalApiLight(window.statusBar())
    window.statusBar().addPermanentWidget(window._localApiLight)

    window._ui.actionLocalApi = QAction(window.tr('Local API, on at every start…'), window)
    window._ui.actionLocalApi.setObjectName('actionLocalApi')
    window._ui.actionLocalApi.triggered.connect(window._openLocalApiDialog)
    window._ui.menuSetting.insertAction(window._ui.actionSolverEnvironment, window._ui.actionLocalApi)

    set_app_host(quit=window.quitFromCommand, unsaved=window._unsavedForCommands)


def _openLocalApiDialog(self):
    from su2flow_ui.view.main_window.menu.settings.local_api_dialog import LocalApiDialog
    self._dialog = LocalApiDialog(self)
    self._dialog.open()


def _unsavedForCommands(self) -> bool:
    """app.state's unsaved_changes and app.quit's check: what the close path asks
    about (a changed project; an unsaved temp project with a mesh, results or
    changed settings)."""
    if self._project.isModified:
        return True
    return bool(self._project.isTempProject and self._tempProjectHasWorkToSave())


def _copySaved(self, saved: bool) -> None:
    """File > Save As's outcome for window.project.save_copy (the slot itself
    returns nothing, as before)."""
    self._lastCopySaved = bool(saved)


async def quitFromCommand(self, discard_unsaved: bool = False) -> bool:
    """app.quit: File > Exit with every question answered and no box shown.
    Unsaved changes are dropped when ``discard_unsaved`` (app.quit refused
    otherwise); a running solver keeps running (the exit box's default)."""
    if self._closeRunning:
        return False
    self._commandQuit = bool(discard_unsaved)
    closed = False
    try:
        closed = bool(await self._asyncClose(CloseType.EXIT_APP))
    finally:
        if not closed:
            self._commandQuit = None
    return closed


def _closeQuestion(window):
    """The close path's save question: the box, or during app.quit the given
    answer (Discard when discard_unsaved, else Cancel: the window stays open)."""
    given = getattr(window, '_commandQuit', None)
    if given is None:
        return AsyncMessageBox().question

    async def answer(*args, **kwargs):
        return QMessageBox.StandardButton.Discard if given else QMessageBox.StandardButton.Cancel
    return answer


def _stopLocalApiLightFirst(disconnect):
    import functools

    @functools.wraps(disconnect)
    def _disconnectSignalsSlots(self, *args, **kwargs):
        light = getattr(self, '_localApiLight', None)
        if light is not None:
            light.stop()         # before the window goes and the API stops
        return disconnect(self, *args, **kwargs)
    return _disconnectSignalsSlots


MainWindow._openLocalApiDialog = _openLocalApiDialog
MainWindow._unsavedForCommands = _unsavedForCommands
MainWindow._copySaved = _copySaved
MainWindow.quitFromCommand = quitFromCommand
MainWindow._disconnectSignalsSlots = _stopLocalApiLightFirst(MainWindow._disconnectSignalsSlots)


# S6Bc: Settings > Theme runs window.theme.set when a project is open and the
# window is the one whose project_window provider is attached; otherwise (and
# when the operation is refused) the theme manager is set directly, as before.
def _themeChosen(window, theme):
    from su2flow_ui.commands import execute, session
    from su2flow_ui.commands.shell import host
    from su2flow_ui.coredb import coredb
    from su2flow_ui.view.theming import themeManager
    provider = host.attached('project_window')
    try:
        routed = bool(coredb.loaded()) and not session().depth and provider is not None and provider.owns(window)
    except Exception:       # noqa: BLE001
        routed = False
    if routed:
        res = execute('window.theme.set', {'theme': theme.value})
        if res['ok']:
            return
        _tellRefused('window.theme.set', res['error'], logger)
    themeManager.setTheme(theme)


def _setupThemeMenuRouted(self):
    """``_setupThemeMenu`` with each action's click through ``_themeChosen``."""
    from su2flow_ui.view.theming import Theme, themeManager

    menu = self._ui.menuSetting.addMenu(self.tr('&Theme'))
    self._ui.menuSetting.insertMenu(self._ui.actionSolverEnvironment, menu)
    group = QActionGroup(self)
    group.setExclusive(True)

    configured = themeManager.configured()
    for theme, label in ((Theme.SYSTEM, self.tr('Follow system')),
                         (Theme.LIGHT, self.tr('Light')),
                         (Theme.DARK, self.tr('Dark'))):
        action = QAction(label, self, checkable=True)
        action.setChecked(theme is configured)
        action.triggered.connect(lambda _checked=False, t=theme: _themeChosen(self, t))
        group.addAction(action)
        menu.addAction(action)

    self._themeMenu = menu


MainWindow._setupThemeMenuLocal = MainWindow._setupThemeMenu
_setupThemeMenuRouted.__name__ = '_setupThemeMenu'
_setupThemeMenuRouted.__qualname__ = 'MainWindow._setupThemeMenu'
_setupThemeMenuRouted.__wrapped__ = MainWindow._setupThemeMenuLocal
MainWindow._setupThemeMenu = _setupThemeMenuRouted


# FF-0462: closing the window stores its rectangle, maximised state and Classic splitter sizes with
# app_settings.main_window_layout.set.
def _rectFF0462(rect) -> dict:
    return {'x': int(rect.x()), 'y': int(rect.y()), 'width': int(rect.width()), 'height': int(rect.height())}


def _windowLayoutSetFF0462(values, quiet=False):
    """app_settings.main_window_layout.set; a refusal is logged, never stops the close."""
    from su2flow_ui.commands import CommandError, session
    try:
        return session().call('app_settings.main_window_layout.set', {'values': dict(values)})
    except CommandError as err:
        (logger.debug if quiet else logger.warning)('Window layout not stored: %s', err.message)
        return None


# FF-0511 (2026-11-21; module tail): a refusal of the routed slots above that call ``execute`` (or
# ``call_async``) themselves is told through the main window's one refusal notice
# (commands.shell.host.refused, FF-0468), which also logs it; it reached only the debug log.
# Appended so no cited line moves (FF-H712).
def _tellRefused(op, error, log=None):
    from su2flow_ui.commands.shell import host as _refusalHost
    return _refusalHost.refused(op, error, log)


# HO3 G2/G8/G9 (2026-12-06; module tail, so no cited line moves, FF-H712): the FoamMesh file (.foammesh)
# import -- File > Load mesh > FoamMesh file (first entry), a drop on the window, the command line and
# Mesh > FoamMesh Import Summary.
from su2flow_ui.view.main_window import foammesh_import_window as _foammeshImportWindow  # noqa: E402

_foammeshImportWindow.install(MainWindow)


# ==== R11.8 FF-0984 (2026-12-13; module tail, FF-H712) ===================================================
# The loading overlay hides at the end of every in-place project switch (_projectOpened's finally):
# the window's command host learns there that the switch a command started has ended.
_hideLoadingOverlayWithoutHost = MainWindow.hideLoadingOverlay


def _hideLoadingOverlayEndsSwitch(self):
    _hideLoadingOverlayWithoutHost(self)
    hostObject = getattr(self, '_windowCommandHost', None)
    if hostObject is not None:
        try:
            hostObject.switchEnded()
        except Exception:  # noqa: BLE001 - the window is loaded; the status keeps 'switching'
            logger.warning('the project switch status could not be updated', exc_info=True)


_hideLoadingOverlayEndsSwitch.__wrapped__ = _hideLoadingOverlayWithoutHost
MainWindow.hideLoadingOverlay = _hideLoadingOverlayEndsSwitch
# ==== end of the R11.8 FF-0984 block ======================================================================


# R11.8 FF-0985 (2026-12-13; module tail, FF-H712): the warning and critical boxes of a project action a
# command started (Save Failed, Cannot save here, Directory Not Empty, a load's Save Failed) go to the
# status bar and window.project.status instead of a modal (window_host.commandErrorBox). A person's action
# and every question box are unchanged.
from su2flow_ui.view.main_window import window_host as _windowHostFF0985  # noqa: E402

AsyncMessageBox = _windowHostFF0985.commandErrorBox(AsyncMessageBox)


# The CPU and RAM meters (2026-12-19; module tail, FF-H712, so no cited line moves): FoamMesh's title-bar
# meters, ported. MainWindow builds them at the end of __init__ (view/main_window/resource_meters.py) with
# View > Show resource usage; the title row places them left of the minimise button, or under the native
# caption in the menu bar's right-hand corner. The local API reads them through window.resource_usage.
_initWithoutResourceMeters = MainWindow.__init__


def _initWithResourceMeters(self, *args, **kwargs):
    _initWithoutResourceMeters(self, *args, **kwargs)
    try:
        from su2flow_ui.view.main_window import resource_meters as _resourceMeters
        _resourceMeters.install(self)
    except Exception:  # noqa: BLE001 - the window works without its meters
        logger.exception('the CPU and RAM meters were not installed')


def _resourceMetersOf(self):
    """The CPU and RAM meters, or None."""
    return getattr(self, '_resourceMeters', None)


_initWithResourceMeters.__wrapped__ = _initWithoutResourceMeters
MainWindow.__init__ = _initWithResourceMeters
MainWindow.resourceMeters = _resourceMetersOf


# Inside an Erevnaa.AI tab (handover "one tab behaviour", 2026-12-19; module tail, no cited line moves):
# with EREVNAA_HOSTED set the window starts neither minimised nor maximised, on the tab's rectangle
# (EREVNAA_HOST_RECT) or at the default size on the primary screen, never at the saved standalone
# geometry; closing stores no rectangle and no maximised state (the standalone ones stay as they were),
# the splitter sizes still. Without the variable nothing changes.
#: The size a hosted window starts at when the tab's rectangle is not known (the settings' default).
HOSTED_DEFAULT_SIZE = (1280, 770)


def hostedStartGeometry(window) -> None:
    """Drop the saved maximised state and put the window on the tab (or centred on the primary screen)."""
    from PySide6.QtCore import QRect
    from su2flow_ui.core_utils import hosting
    window.setWindowState(window.windowState()
                          & ~(Qt.WindowState.WindowMaximized | Qt.WindowState.WindowMinimized))
    found = hosting.hostAreaLogical()
    if found is None:
        return
    area, screen = found
    if hosting.hostRect() is not None:
        window.setGeometry(area)
        return
    display = screen.availableGeometry() if screen is not None else area
    width = min(HOSTED_DEFAULT_SIZE[0], display.width())
    height = min(HOSTED_DEFAULT_SIZE[1], display.height())
    x, y = hosting.centredTopLeft((display.x(), display.y(), display.width(), display.height()),
                                  (width, height))
    window.setGeometry(QRect(x, y, width, height))


_initUnhosted = MainWindow.__init__


def _initHosted(self, *args, **kwargs):
    _initUnhosted(self, *args, **kwargs)
    from su2flow_ui.core_utils.hosting import isHosted
    if isHosted():
        try:
            hostedStartGeometry(self)
        except Exception:  # noqa: BLE001 - Erevnaa.AI sizes the window into its tab anyway
            logger.exception('the hosted start geometry was not set')


_windowLayoutSetUnhosted = _windowLayoutSetFF0462


def _windowLayoutSetFF0462(values, quiet=False):  # noqa: F811
    """As before; inside an Erevnaa.AI tab without the window's rectangle and maximised state."""
    from su2flow_ui.core_utils.hosting import isHosted
    if isHosted():
        values = {k: v for k, v in dict(values).items() if k not in ('geometry', 'maximized')}
        if not values:
            return None
    return _windowLayoutSetUnhosted(values, quiet=quiet)


_initHosted.__wrapped__ = _initUnhosted
_windowLayoutSetFF0462.__wrapped__ = _windowLayoutSetUnhosted
MainWindow.__init__ = _initHosted


# R11.24 S (start-up "Not Responding"), at the tail so no cited line moves (FF-H712): in a
# non-Classic layout _restoreShellLayout restored the QtAds state (1.5 s measured) and then
# re-placed the Region-C outputs with ShellController.apply (1.5-2.3 s) in the same timer
# callback, a 3-4 s stretch with no window message pumped. apply now runs in its own turn,
# 30 ms later, and the Region-C focus (residuals while a case runs, else the mesh view) is
# set again after it, as it was when both ran together.
def _applyShellThenFocus(window):
    window._shell.apply(window._shell.state())
    if (window._caseManager.currentCaseName() is not None
            and window._caseManager.isRunning()):
        window.showResiduals()
    else:
        window.showRendering()


# Show the steps a connected program makes (2026-12-20; module tail, FF-H712, so no cited line moves):
# planning/SHOW_STEPS_PLAN_2026-12-20.md. MainWindow installs the show-steps controller the local API's
# runner hands its calls to (view/main_window/show_steps/controller.py) and View > Show steps made by a connected
# program (show_steps/menu.py) at the end of __init__.
_initWithoutShowSteps = MainWindow.__init__


def _initWithShowSteps(self, *args, **kwargs):
    _initWithoutShowSteps(self, *args, **kwargs)
    try:
        from su2flow_ui.view.main_window.show_steps import controller as _showStepsController
        from su2flow_ui.view.main_window.show_steps import menu as _showStepsMenu
        _showStepsController.install(self)
        _showStepsMenu.install(self)
    except Exception:  # noqa: BLE001 - the window works without the show
        logger.exception('the show-steps controller was not installed')


_initWithShowSteps.__wrapped__ = _initWithoutShowSteps
MainWindow.__init__ = _initWithShowSteps


# R11.26 (live check 2026-12-20; module tail, FF-H712): the Results outline follows the stores. A surface made,
# changed or removed, or a graphic removed, by the local API stayed out of (or in) the outline until its next
# refresh: only GraphicsDB's added / updated were heard. Queued and coalesced, so a delete that is announced
# before the store drops the object, and a change of many surfaces, end in one refresh.
_RESULTS_REFRESH_MS = 50
_connectWithoutResultsStores = MainWindow._connectSignalsSlots
_disconnectWithoutResultsStores = MainWindow._disconnectSignalsSlots


def _resultsStoreSignals():
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    db = ScaffoldsDB()
    return db.scaffoldAdded, db.scaffoldUpdated, db.removingScaffold, GraphicsDB().removingReport


def _connectWithResultsStores(self):
    _connectWithoutResultsStores(self)
    for signal in _resultsStoreSignals():
        signal.asyncConnect(self._resultsStoreChanged)


def _disconnectWithResultsStores(self):
    _disconnectWithoutResultsStores(self)
    for signal in _resultsStoreSignals():
        signal.disconnect(self._resultsStoreChanged)


async def _resultsStoreChanged(self, _uuid):
    if getattr(self, '_resultsRefreshQueued', False):
        return
    self._resultsRefreshQueued = True
    QTimer.singleShot(_RESULTS_REFRESH_MS, self, self._refreshResultsOutline)


def _refreshResultsOutline(self):
    self._resultsRefreshQueued = False
    page = self._visualResultsPage.widget
    if page is not None and not getattr(page, '_disposed', False):
        page._populate()


_connectWithResultsStores.__wrapped__ = getattr(_connectWithoutResultsStores, '__wrapped__', _connectWithoutResultsStores)
_disconnectWithResultsStores.__wrapped__ = getattr(_disconnectWithoutResultsStores, '__wrapped__', _disconnectWithoutResultsStores)
MainWindow._connectSignalsSlots = _connectWithResultsStores
MainWindow._disconnectSignalsSlots = _disconnectWithResultsStores
MainWindow._resultsStoreChanged = _resultsStoreChanged
MainWindow._refreshResultsOutline = _refreshResultsOutline
