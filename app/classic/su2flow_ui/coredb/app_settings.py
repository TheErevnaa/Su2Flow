#!/usr/bin/env python
# -*- coding: utf-8 -*-

import copy
import logging
import os
import shutil
import stat
import time
from enum import Enum
from pathlib import Path
from typing import Optional

import yaml
from filelock import FileLock
from PySide6.QtCore import QLocale, QRect

from su2flow_ui.base.material.database import materialsBase
from su2flow_ui.core_utils.settings_merge import file_turn, merge

logger = logging.getLogger(__name__)
from su2flow_core.mpi import ParallelEnvironment, ParallelType
from resources import resource

FORMAT_VERSION = 1
RECENT_PROJECTS_NUMBER = 100

MATERIALS_FILE_NAME = 'materials.yaml'
THERMOS_FILE_NAME = 'thermos.csv'

# Bump whenever the bundled resources/materials.yaml changes in a way existing
# installs must pick up (e.g. the real JANAF coefficients added 2026-07). The
# user materials copy is re-merged from the bundle when its recorded version is
# older — built-in materials are refreshed while user-added materials survive.
# 2 -> 3 (FF-0070, 2026-09-18): every species in the bundle gained its real
# standard-state enthalpy of formation, plus a line saying where the number
# came from. Without this bump a corrected bundle reaches nobody who already
# has a materials copy, which is every existing install.
# 3 -> 4 (NEW-G3-1, 2026-12-07): aluminum, copper and steel gained a cited room-temperature
# Young's modulus and Poisson's ratio (the invented E = 2e11 default was removed).
MATERIALS_DB_VERSION = 4
MATERIALS_VERSION_FILE_NAME = 'materials.version'

class SettingKey(Enum):
    FORMAT_VERSION = 'format_version'
    THEME = 'theme'
    RECENT_DIRECTORY = 'recent_directory'
    RECENT_CASES = 'recent_cases'
    RECENT_MESH_DIRECTORY = 'recent_mesh_directory'
    RECENT_PROJECT_PATHS = 'recent_project_paths_v1'
    RECENT_FILE_FOLDERS = 'recent_file_folders_v1'      # the last folder for each kind of file
    LAST_START_WINDOW_GEOMETRY = 'last_start_window_position'
    LAST_MAIN_WINDOW_GEOMETRY = 'last_main_window_position'
    LAST_MAIN_WINDOW_MAXIMIZED = 'last_main_window_maximized'
    SHELL_SPLITTER_SIZES = 'shell_splitter_sizes_v1'
    VIEWPORT_LAYOUT = 'viewport_layout_v1'
    VIEWPORT_LAYOUT_PRESET = 'viewport_layout_preset_v1'
    REGION_C_DOCK_STATE = 'region_c_dock_state_v2'
    EDITOR_GEOMETRIES = 'editor_geometries_v1'
    # Compatibility readers only.  New code never writes these legacy keys.
    WORKSPACE_DOCK_STATE = 'workspace_dock_state_v1'
    WORKSPACE_TOOL_GEOMETRIES = 'workspace_tool_geometries_v1'
    PARALLEL_NP = 'parallel_np'
    PARALLEL_TYPE = 'parallel_type'
    PARALLEL_HOSTFILE = 'parallel_hostfile'
    VIEWPORT_ANTI_ALIASING = 'viewport_anti_aliasing'
    VIEWPORT_BETTER_TRANSPARENCY = 'viewport_better_transparency'
    AUTOSAVE_INTERVAL_MINUTES = 'autosave_interval_minutes'
    FOAMMESH_SRC = 'foammesh_src'          # FA-A56-19: FoamMesh source folder (the Gmsh remesh backend's publisher)
    FOAMMESH_VENDOR = 'foammesh_vendor'    # FA-A56-19: FoamMesh vendor folder
    LOCAL_API_ENABLED = 'local_api_enabled'      # the local API for programs on this PC (off by default)
    SOLVER_ENVIRONMENT = 'solver_environment'    # the WSL distribution and the SU2 program folder

# STB-04: minutes between recovery copies of a changed project; 0 turns it off.
DEFAULT_AUTOSAVE_INTERVAL_MINUTES = 5

# FA-A56-19: the FoamMesh folders the Gmsh remesh backend publishes through, when the app settings name none.
# HO3 G10: no fixed drive. Empty means "not set": the person names the folders in the app settings
# (setFoamMeshPaths) or the run sets SU2FLOW_FOAMMESH_SRC / SU2FLOW_FOAMMESH_VENDOR.
DEFAULT_FOAMMESH_SRC = ''
DEFAULT_FOAMMESH_VENDOR = ''


# Several windows add rows to these lists.
SHARED_LISTS = (SettingKey.RECENT_CASES.value, SettingKey.RECENT_PROJECT_PATHS.value)


class _Settings(dict):
    """The settings as read, with the state of the file at that moment. _save writes the difference."""
    base = None


class AppSettings:
    _settingsPath = None
    _casesPath = None
    _settingsFile = None
    _applicationLockFile = None
    _settings = None
    # F2-3: the last parsed settings file, as ((path, ino, mtime_ns, size), dict).
    # Reads happen on the GUI thread (the environment warm-up ping, theme,
    # geometry getters) and re-parsing the YAML each time stalled it.
    _loadCache = None

    @classmethod
    def setup(cls, name):
        cls._settingsPath = Path.home() / f'.{name}'
        cls._casesPath = cls._settingsPath / 'cases'
        cls._settingsFile = cls._settingsPath / 'foam.cfg.yaml'
        cls._applicationLockFile = cls._settingsPath / 'su2flow.lock'
        cls._materialsDBFile = cls._settingsPath / MATERIALS_FILE_NAME
        cls._materialsVersionFile = cls._settingsPath / MATERIALS_VERSION_FILE_NAME

        cls._settingsPath.mkdir(exist_ok=True)
        cls._casesPath.mkdir(exist_ok=True)

        # Two windows may start at the same moment: only one at a time seeds or renames these files.
        with file_turn(cls._settingsPath / 'setup', 10):
            cls._setupFiles()

        materialsBase.loadThermos(resource.file(THERMOS_FILE_NAME))

    @classmethod
    def _setupFiles(cls):
        # Also migrate old config file names if they exist
        for old_name in ['foamsolve.cfg.yaml', 'baram.cfg.yaml']:
            _old_cfg = cls._settingsPath / old_name
            if _old_cfg.exists() and not cls._settingsFile.exists():
                _old_cfg.rename(cls._settingsFile)
                break
        for old_name in ['foamsolve.lock', 'baram.lock']:
            _old_lock = cls._settingsPath / old_name
            if _old_lock.exists() and not cls._applicationLockFile.exists():
                _old_lock.rename(cls._applicationLockFile)
                break

        cls._syncMaterialsDB()
        materialsBase.load(cls._materialsDBFile)

    @classmethod
    def _syncMaterialsDB(cls):
        """Seed or refresh the user-writable materials copy from the bundle.

        New installs get a straight copy. Existing installs are re-merged when
        the bundled MATERIALS_DB_VERSION is newer than the recorded one: the
        bundle refreshes built-in materials (so shipped fixes like the real JANAF
        coefficients reach existing users) while materials the user added — keys
        absent from the bundle — are preserved. User edits to built-in materials
        are intentionally overwritten (built-ins track the bundle). A corrupt or
        unreadable user copy is left untouched so startup never breaks.
        """
        import logging
        from su2flow_ui.base.material.database import loadDatabase, saveDatabase

        bundle_path = resource.file(MATERIALS_FILE_NAME)
        log = logging.getLogger(__name__)

        if not cls._materialsDBFile.exists():
            fresh = cls._materialsDBFile.with_name(f'{MATERIALS_FILE_NAME}.{os.getpid()}.tmp')
            shutil.copy(bundle_path, fresh)     # a window that starts now must not read half a file
            os.replace(fresh, cls._materialsDBFile)
            cls._writeMaterialsVersion()
            return

        if cls._readMaterialsVersion() >= MATERIALS_DB_VERSION:
            return

        try:
            bundle = loadDatabase(bundle_path)
            user = loadDatabase(cls._materialsDBFile)
        except (OSError, ValueError, yaml.YAMLError) as e:
            log.warning('Could not refresh materials DB (%s); leaving the '
                        'existing copy as-is', e)
            return

        merged = dict(bundle)
        preserved = 0
        for name, values in user.items():
            if name not in bundle:  # a material the user added — keep it
                merged[name] = values
                preserved += 1

        saveDatabase(cls._materialsDBFile, merged)
        cls._writeMaterialsVersion()
        log.info('Refreshed materials DB to v%d (%d user-added material(s) '
                 'preserved)', MATERIALS_DB_VERSION, preserved)

    @classmethod
    def _readMaterialsVersion(cls) -> int:
        try:
            return int(cls._materialsVersionFile.read_text(encoding='utf-8').strip())
        except (OSError, ValueError):
            return 0

    @classmethod
    def _writeMaterialsVersion(cls):
        try:
            cls._materialsVersionFile.write_text(str(MATERIALS_DB_VERSION), encoding='utf-8')
        except OSError as e:
            import logging
            logging.getLogger(__name__).warning('Could not record materials DB version: %s', e)

    @classmethod
    def settingsPath(cls) -> Path:
        assert cls._settingsPath is not None, 'AppSettings.setup() must be called first'
        return cls._settingsPath

    @classmethod
    def casesPath(cls):
        return cls._casesPath

    @classmethod
    def acquireLock(cls, timeout):
        lock = FileLock(cls._applicationLockFile)
        lock.acquire(timeout=timeout)
        return lock

    @classmethod
    def getRecentLocation(cls):
        from su2flow_ui.coredb import project_folder      # --project-folder: dialogs start in the host's project
        if project_folder.get() is not None:
            return str(project_folder.get())
        recent = cls._get(SettingKey.RECENT_DIRECTORY, None)
        # An earlier version stored the temp folder.
        if not recent or cls._inTempFolder(recent) or not os.path.isdir(recent):
            return str(Path.home())
        # A project made inside another one left that project here. Start beside it.
        from su2flow_ui.core_utils.project_path_check import enclosingProject
        project = enclosingProject(Path(recent)/'new')
        return str(project.parent) if project is not None else recent

    @staticmethod
    def _inTempFolder(folder):
        import tempfile
        return os.path.realpath(folder) == os.path.realpath(tempfile.gettempdir())

    @classmethod
    def getRecentProjects(cls, count):
        projects = cls._get(SettingKey.RECENT_CASES, [])
        return projects[:count]

    @classmethod
    def updateRecents(cls, project, new):
        settings = cls._load()
        # The program starts with a new project in the temp folder. New Project must not propose that place.
        if new and not cls._inTempFolder(project.path.parent):
            settings[SettingKey.RECENT_DIRECTORY.value] = str(project.path.parent)

        recentCases\
            = settings[SettingKey.RECENT_CASES.value] if SettingKey.RECENT_CASES.value in settings else []
        if project.uuid in recentCases:
            recentCases.remove(project.uuid)
        recentCases.insert(0, project.uuid)
        settings[SettingKey.RECENT_CASES.value] = recentCases[:RECENT_PROJECTS_NUMBER]
        cls._save(settings)

    @classmethod
    def getRecentProjectPaths(cls) -> list[str]:
        """LOOK-16: project folders for File > Open Recent, newest first."""
        value = cls._get(SettingKey.RECENT_PROJECT_PATHS, [])
        if not isinstance(value, list):
            return []
        return [str(item) for item in value if isinstance(item, str) and item]

    @classmethod
    def setRecentProjectPaths(cls, paths) -> None:
        settings = cls._load()
        settings[SettingKey.RECENT_PROJECT_PATHS.value] = [str(p) for p in (paths or [])]
        cls._save(settings)

    @classmethod
    def getRecentMeshDirectory(cls):
        return cls._get(SettingKey.RECENT_MESH_DIRECTORY, os.path.expanduser('~'))

    @classmethod
    def updateRecentMeshDirectory(cls, path):
        settings = cls._load()
        settings[SettingKey.RECENT_MESH_DIRECTORY.value] = path
        cls._save(settings)

    @classmethod
    def updateRecentFileFolder(cls, kind, path):
        settings = cls._load()
        settings[SettingKey.RECENT_FILE_FOLDERS.value] = {
            **(settings.get(SettingKey.RECENT_FILE_FOLDERS.value) or {}), kind: path}
        cls._save(settings)

    @classmethod
    def getLastStartWindowGeometry(cls) -> QRect:
        x, y, width, height = cls._get(SettingKey.LAST_START_WINDOW_GEOMETRY, [200, 100, 400, 300])
        return QRect(x, y, width, height)

    @classmethod
    def updateLastStartWindowGeometry(cls, geometry: QRect):
        settings = cls._load()
        settings[SettingKey.LAST_START_WINDOW_GEOMETRY.value] = [geometry.x(), geometry.y(), geometry.width(), geometry.height()]
        cls._save(settings)

    @classmethod
    def getLastMainWindowGeometry(cls) -> QRect:
        x, y, width, height = cls._get(SettingKey.LAST_MAIN_WINDOW_GEOMETRY, [200, 100, 1280, 770])
        return QRect(x, y, width, height)

    @classmethod
    def updateLastMainWindowGeometry(cls, geometry: QRect):
        settings = cls._load()
        settings[SettingKey.LAST_MAIN_WINDOW_GEOMETRY.value] = [geometry.x(), geometry.y(), geometry.width(), geometry.height()]
        cls._save(settings)

    @classmethod
    def getLastMainWindowMaximized(cls) -> bool:
        """V-04: whether the main window was maximised when it was last closed."""
        return cls._get(SettingKey.LAST_MAIN_WINDOW_MAXIMIZED, False) is True

    @classmethod
    def setLastMainWindowMaximized(cls, maximized: bool):
        settings = cls._load()
        settings[SettingKey.LAST_MAIN_WINDOW_MAXIMIZED.value] = bool(maximized)
        cls._save(settings)

    @classmethod
    def getShellSplitterSizes(cls) -> list[int]:
        value = cls._get(SettingKey.SHELL_SPLITTER_SIZES, [])
        if not isinstance(value, list) or len(value) != 3:
            return []
        return value if all(isinstance(item, int) and item > 0
                            for item in value) else []

    @classmethod
    def setShellSplitterSizes(cls, sizes) -> None:
        values = list(sizes or ())
        if len(values) != 3 or not all(
                isinstance(item, int) and item > 0 for item in values):
            return
        settings = cls._load()
        settings[SettingKey.SHELL_SPLITTER_SIZES.value] = values
        cls._save(settings)

    @classmethod
    def getViewportLayout(cls):
        """The saved viewport layout (WP-10): a dict, or None when none was ever
        saved. A stored value that is not a JSON object (a hand edit, a
        truncated write) is returned as-is so the caller can treat it as
        corrupt and fall back to Classic."""
        value = cls._get(SettingKey.VIEWPORT_LAYOUT, None)
        if value is None or value == '':
            return None
        if isinstance(value, dict):
            return dict(value)
        if isinstance(value, str):
            try:
                import json
                return json.loads(value)
            except ValueError:
                return value
        return value

    @classmethod
    def setViewportLayout(cls, layout: dict) -> None:
        import json
        settings = cls._load()
        settings[SettingKey.VIEWPORT_LAYOUT.value] = json.dumps(
            dict(layout or {}), sort_keys=True)
        cls._save(settings)

    @classmethod
    def getViewportLayoutPreset(cls) -> str:
        return str(cls._get(SettingKey.VIEWPORT_LAYOUT_PRESET, '') or '')

    @classmethod
    def setViewportLayoutPreset(cls, preset: str) -> None:
        settings = cls._load()
        settings[SettingKey.VIEWPORT_LAYOUT_PRESET.value] = str(preset or '')
        cls._save(settings)

    @classmethod
    def getViewportQuality(cls) -> tuple:
        """(anti-aliasing mode, better transparency) for the 3D view; None = default."""
        return (cls._get(SettingKey.VIEWPORT_ANTI_ALIASING, None),
                cls._get(SettingKey.VIEWPORT_BETTER_TRANSPARENCY, None))

    @classmethod
    def setViewportQuality(cls, antiAliasing: str, betterTransparency: bool) -> None:
        settings = cls._load()
        settings[SettingKey.VIEWPORT_ANTI_ALIASING.value] = str(antiAliasing)
        settings[SettingKey.VIEWPORT_BETTER_TRANSPARENCY.value] = bool(betterTransparency)
        cls._save(settings)

    @classmethod
    def getRegionCDockState(cls) -> str:
        # The legacy state contained a centre Workspace dock and bottom/side
        # areas.  There is no safe structural subset to migrate from that
        # opaque QtAds blob, so only the explicit Region-C format is accepted.
        return str(cls._get(SettingKey.REGION_C_DOCK_STATE, '') or '')

    @classmethod
    def setRegionCDockState(cls, state: str) -> None:
        settings = cls._load()
        settings[SettingKey.REGION_C_DOCK_STATE.value] = str(state or '')
        cls._save(settings)

    @classmethod
    def getEditorGeometries(cls) -> dict:
        value = cls._get(SettingKey.EDITOR_GEOMETRIES, {})
        if isinstance(value, dict):
            return dict(value)
        # Preserve safe floating-editor positions from the old host.
        legacy = cls._get(SettingKey.WORKSPACE_TOOL_GEOMETRIES, {})
        return dict(legacy) if isinstance(legacy, dict) else {}

    @classmethod
    def setEditorGeometries(cls, geometries: dict) -> None:
        settings = cls._load()
        settings[SettingKey.EDITOR_GEOMETRIES.value] = dict(geometries or {})
        cls._save(settings)

    @classmethod
    def getWorkspaceDockState(cls) -> str:
        return str(cls._get(SettingKey.WORKSPACE_DOCK_STATE, '') or '')

    @classmethod
    def setWorkspaceDockState(cls, state: str) -> None:
        settings = cls._load()
        settings[SettingKey.WORKSPACE_DOCK_STATE.value] = str(state or '')
        cls._save(settings)

    @classmethod
    def getWorkspaceToolGeometries(cls) -> dict:
        value = cls._get(SettingKey.WORKSPACE_TOOL_GEOMETRIES, {})
        return dict(value) if isinstance(value, dict) else {}

    @classmethod
    def setWorkspaceToolGeometries(cls, geometries: dict) -> None:
        settings = cls._load()
        settings[SettingKey.WORKSPACE_TOOL_GEOMETRIES.value] = dict(
            geometries or {})
        cls._save(settings)

    @classmethod
    def getTheme(cls) -> str:
        """Configured theme: 'system' (default), 'light', or 'dark'."""
        return cls._get(SettingKey.THEME, 'system')

    @classmethod
    def setTheme(cls, theme: str):
        settings = cls._load()
        settings[SettingKey.THEME.value] = theme
        cls._save(settings)

    @classmethod
    def getAutosaveIntervalMinutes(cls) -> float:
        """STB-04: minutes between recovery copies; 0 (or less) means off."""
        value = cls._get(SettingKey.AUTOSAVE_INTERVAL_MINUTES, DEFAULT_AUTOSAVE_INTERVAL_MINUTES)
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return float(DEFAULT_AUTOSAVE_INTERVAL_MINUTES)

    @classmethod
    def setAutosaveIntervalMinutes(cls, minutes: float):
        settings = cls._load()
        settings[SettingKey.AUTOSAVE_INTERVAL_MINUTES.value] = max(0, minutes)
        cls._save(settings)

    @classmethod
    def getFoamMeshSrc(cls) -> str:
        """FA-A56-19: the FoamMesh source folder; '' (not set) when unset or unreadable (HO3 G10)."""
        return cls._getPath(SettingKey.FOAMMESH_SRC, DEFAULT_FOAMMESH_SRC)

    @classmethod
    def getFoamMeshVendor(cls) -> str:
        """FA-A56-19: the FoamMesh vendor folder; '' (not set) when unset or unreadable (HO3 G10)."""
        return cls._getPath(SettingKey.FOAMMESH_VENDOR, DEFAULT_FOAMMESH_VENDOR)

    @classmethod
    def setFoamMeshPaths(cls, src: str, vendor: str):
        settings = cls._load()
        settings[SettingKey.FOAMMESH_SRC.value] = str(src)
        settings[SettingKey.FOAMMESH_VENDOR.value] = str(vendor)
        cls._save(settings)

    @classmethod
    def getLocalApiEnabled(cls) -> bool:
        """The local API starts with the window (su2flow_ui/local_api); off unless switched on."""
        try:
            return cls._get(SettingKey.LOCAL_API_ENABLED, False) is True
        except Exception:                      # settings not set up or unreadable: stay off
            return False

    @classmethod
    def setLocalApiEnabled(cls, enabled: bool):
        settings = cls._load()
        settings[SettingKey.LOCAL_API_ENABLED.value] = bool(enabled)
        cls._save(settings)

    @classmethod
    def getSolverEnvironment(cls) -> dict:
        """distribution and bin_dir where the person set them."""
        try:
            value = cls._get(SettingKey.SOLVER_ENVIRONMENT, {})
        except Exception:                      # settings not set up (a worker process) or unreadable
            return {}
        if not isinstance(value, dict):
            return {}
        return {k: v for k, v in value.items() if k in ('distribution', 'bin_dir') and isinstance(v, str) and v}

    @classmethod
    def setSolverEnvironment(cls, values: dict):
        settings = cls._load()
        settings[SettingKey.SOLVER_ENVIRONMENT.value] = dict(values)
        cls._save(settings)

    @classmethod
    def _getPath(cls, key, default: str) -> str:
        try:
            value = cls._get(key, default)
        except Exception:                      # settings not set up (a worker process) or unreadable
            return default
        return str(value).strip() if isinstance(value, str) and value.strip() else default

    # Territory is not considered for now
    @classmethod
    def getLocale(cls) -> QLocale:
        return QLocale(QLocale.Language.English)


    @classmethod
    def getParallenEnvironment(cls):
        settings = cls._load()
        return ParallelEnvironment(
            settings.get(SettingKey.PARALLEL_NP.value, 1),
            ParallelType.LOCAL_MACHINE,
            '')

    @classmethod
    def setParallelEnvironment(cls, environment):
        settings = cls._load()
        settings[SettingKey.PARALLEL_NP.value] = environment.np()
        settings[SettingKey.PARALLEL_TYPE.value] = ParallelType.LOCAL_MACHINE.name
        settings[SettingKey.PARALLEL_HOSTFILE.value] = ''
        cls._save(settings)

    @classmethod
    def _load(cls):
        # Callers mutate the returned dict and pass it to _save, so a cached
        # parse is handed out as a deep copy. The cache is keyed by the file's
        # (path, inode, mtime_ns, size): a write by this or another process replaces
        # the file and changes the key.
        try:
            st = os.stat(cls._settingsFile)
        except OSError:
            st = None
        if st is not None and stat.S_ISREG(st.st_mode):
            key = (str(cls._settingsFile), st.st_ino, st.st_mtime_ns, st.st_size)
            cached = cls._loadCache
            if cached is not None and cached[0] == key:
                return cls._handedOut(cached[1])
            try:
                with cls._openForReading() as file:
                    # yaml.load returns None for an empty document. _save used to
                    # truncate the file before dumping, so a process killed
                    # mid-save left a zero-byte config that would otherwise
                    # poison every later run (AttributeError: 'NoneType' has no
                    # attribute 'get').
                    settings = yaml.load(file, Loader=yaml.FullLoader) or {}
                cls._loadCache = (key, settings)
                return cls._handedOut(settings)
            except yaml.YAMLError:
                # A settings file that will not parse must not stop the
                # application from opening a project. It holds remembered window
                # geometries and a recent-files list, so starting from defaults
                # costs the user nothing, whereas raising here aborts
                # Project.open() outright. This is not hypothetical: two
                # processes writing it concurrently produced
                #     format_version: 1
                #     utlet:            <- the tail of "boundary.pressureOutlet:"
                # and every subsequent run died in the same place.
                logger.warning('%s is not valid YAML; starting from defaults '
                             '(a backup is kept alongside it)',
                             cls._settingsFile, exc_info=True)
                try:
                    cls._settingsFile.replace(
                        cls._settingsFile.with_suffix('.yaml.corrupt'))
                except OSError:
                    logger.debug('could not preserve the unreadable settings file',
                                 exc_info=True)
                return cls._handedOut({})
        else:
            cls._loadCache = None
            return cls._handedOut({})

    @staticmethod
    def _handedOut(read):
        settings = _Settings(copy.deepcopy(read))
        settings.base = read
        return settings

    @classmethod
    def _openForReading(cls):
        # Another window may be replacing the file at this moment.
        for attempt in range(5):
            try:
                return open(cls._settingsFile)
            except (PermissionError, FileNotFoundError):
                if attempt == 4:
                    raise
                time.sleep(0.02 * (attempt + 1))

    @classmethod
    def _save(cls, settings):
        settings[SettingKey.FORMAT_VERSION.value] = FORMAT_VERSION
        base = getattr(settings, 'base', None)
        if base is None:
            return cls._write(settings)
        with file_turn(cls._settingsFile, 5):
            now = cls._load().base
            if now != base:         # another window saved in between
                settings = merge(base, settings, now, depth=2, lists=SHARED_LISTS)
                recent = settings.get(SettingKey.RECENT_CASES.value)
                if isinstance(recent, list):
                    settings[SettingKey.RECENT_CASES.value] = recent[:RECENT_PROJECTS_NUMBER]
            cls._write(dict(settings))

    @classmethod
    def _write(cls, settings):

        # Write a temporary file and rename it over the target. `open(path,'w')`
        # truncates first and dumps second, so any reader arriving in between
        # sees a partial document, and two writers interleave into one. A rename
        # within the same directory is atomic on both Windows and POSIX, so a
        # reader sees either the whole old file or the whole new one.
        tmp = cls._settingsFile.with_suffix(f'.yaml.{os.getpid()}.tmp')
        cls._loadCache = None
        try:
            with open(tmp, 'w') as file:
                yaml.dump(settings, file)
            # Windows refuses to rename over a file another process holds open
            # ("[WinError 5] Access is denied"), which is a transient collision
            # rather than a real failure — retry briefly before giving up.
            for attempt in range(5):
                try:
                    os.replace(tmp, cls._settingsFile)
                    break
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.05 * (attempt + 1))
        except OSError:
            # Losing a settings write costs remembered window geometry, nothing
            # more. It must never abort whatever the caller was doing.
            logger.warning('could not write %s', cls._settingsFile, exc_info=True)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    @classmethod
    def _get(cls, key, default=None):
        settings = cls._load()
        return settings[key.value] if key.value in settings else default

    @classmethod
    def removeProject(cls, num):
        project = AppSettings.getRecentProjects(RECENT_PROJECTS_NUMBER)

        settings = cls._load()
        recentCases \
            = settings[SettingKey.RECENT_CASES.value] if SettingKey.RECENT_CASES.value in settings else []
        if project[num] in recentCases:
            recentCases.remove(project[num])
        cls._save(settings)


# The largest number of cores a run may use (a setting, None = no limit).
MAX_CORES_KEY = 'max_cores'


def _getMaxCores(cls):
    """The largest number of cores a parallel run may use, or None (no limit)."""
    try:
        stored = cls._load().get(MAX_CORES_KEY)
    except TypeError:
        if cls._settingsFile is None:   # before setup, in a script
            return None
        raise
    return stored if type(stored) is int and 1 <= stored <= 4096 else None


AppSettings.getMaxCores = classmethod(_getMaxCores)


def coreLimitLabel() -> str:
    """What the dialogs show beside the number of processes, or ''."""
    limit = AppSettings.getMaxCores()
    return '' if limit is None else f'Set in the application settings: {limit}'


def coreLimitRefusal(processes: int) -> str:
    """Why ``processes`` is more than a parallel run may use, with what is accepted, or ''."""
    limit = AppSettings.getMaxCores()
    if limit is None or processes <= limit:
        return ''
    return (f'{processes} processes are more than the largest number of cores a run may use '
            f'({coreLimitLabel()}). Use 1 to {limit}.')


# The CPU and RAM meters in the title bar (2026-12-19; module tail, FF-H712): View > Show resource usage,
# on unless the person turned it off.
RESOURCE_METERS_KEY = 'resource_meters_shown_v1'


def _getResourceMeters(cls) -> bool:
    return cls._load().get(RESOURCE_METERS_KEY, True) is not False


def _setResourceMeters(cls, shown: bool) -> None:
    settings = cls._load()
    settings[RESOURCE_METERS_KEY] = bool(shown)
    cls._save(settings)


_getResourceMeters.__name__ = _getResourceMeters.__qualname__ = 'getResourceMeters'
_setResourceMeters.__name__ = _setResourceMeters.__qualname__ = 'setResourceMeters'
AppSettings.getResourceMeters = classmethod(_getResourceMeters)
AppSettings.setResourceMeters = classmethod(_setResourceMeters)


# Show the steps a connected program makes (2026-12-20, planning/SHOW_STEPS_PLAN_2026-12-20.md section 3.1;
# module tail, FF-H712): the seconds each step made over the local API is held on screen. 0 = off; 0.25-10 in
# steps of 0.25; 1 unless the person or a program chose otherwise. Read live by the show-steps controller.
SHOW_STEPS_KEY = 'show_steps_seconds_v1'
SHOW_STEPS_DEFAULT = 1.0
SHOW_STEPS_MIN = 0.25
SHOW_STEPS_MAX = 10.0
SHOW_STEPS_STEP = 0.25


def showStepsSecondsValid(value) -> bool:
    """0, or 0.25-10 in steps of 0.25 (a bool is not a number here)."""
    if isinstance(value, bool):
        return False
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return False
    if seconds != seconds:              # NaN
        return False
    if seconds == 0:
        return True
    return (SHOW_STEPS_MIN <= seconds <= SHOW_STEPS_MAX
            and abs(seconds / SHOW_STEPS_STEP - round(seconds / SHOW_STEPS_STEP)) < 1e-9)


def _getShowSteps(cls) -> float:
    value = cls._load().get(SHOW_STEPS_KEY, SHOW_STEPS_DEFAULT)
    return float(value) if showStepsSecondsValid(value) else SHOW_STEPS_DEFAULT


def _setShowSteps(cls, seconds) -> None:
    if not showStepsSecondsValid(seconds):
        raise ValueError(f'{seconds!r} is not 0 or 0.25-10 s in steps of 0.25 s')
    settings = cls._load()
    settings[SHOW_STEPS_KEY] = float(seconds)
    cls._save(settings)


_getShowSteps.__name__ = _getShowSteps.__qualname__ = 'getShowSteps'
_setShowSteps.__name__ = _setShowSteps.__qualname__ = 'setShowSteps'
AppSettings.getShowSteps = classmethod(_getShowSteps)
AppSettings.setShowSteps = classmethod(_setShowSteps)
