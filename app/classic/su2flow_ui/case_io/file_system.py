#!/usr/bin/env python
# -*- coding: utf-8 -*-

import shutil
from typing import Optional
from pathlib import Path
import re


from su2flow_core import utils
from su2flow_core.case_files import Directory, CASE_DIRECTORY_NAME
from su2flow_core.mesh_blocks import isPolyMesh


class FileLoadingError(Exception):
    pass


def clearDirectory(directory, filesToKeep, fileToKeep=None):
    for file in directory.glob('*'):
        if file.name not in filesToKeep and file.name != fileToKeep:
            remove(file)


def remove(file):
    if file.is_dir():
        utils.rmtree(file)
    else:
        file.unlink()


class FileSystem:
    CASE_DIRECTORY_NAME = CASE_DIRECTORY_NAME
    CONSTANT_DIRECTORY_NAME = Directory.CONSTANT_DIRECTORY_NAME
    SYSTEM_DIRECTORY_NAME = Directory.SYSTEM_DIRECTORY_NAME
    BOUNDARY_CONDITIONS_DIRECTORY_NAME = Directory.BOUNDARY_CONDITIONS_DIRECTORY_NAME
    _casePath = _NO_CASE = Path('.')  # sentinel: see hasCase() (FF-H650)
    _constantPath = Path('.') / Directory.CONSTANT_DIRECTORY_NAME
    _boundaryConditionsPath = Path('.') / Directory.BOUNDARY_CONDITIONS_DIRECTORY_NAME
    _systemPath = Path('.') / Directory.SYSTEM_DIRECTORY_NAME
    _postProcessingPath = Path('.') / Directory.POST_PROCESSING_DIRECTORY_NAME

    _caseFilesToKeep = [
        Directory.CONSTANT_DIRECTORY_NAME,
        Directory.SYSTEM_DIRECTORY_NAME,
        # Directory.BOUNDARY_CONDITIONS_DIRECTORY_NAME
    ]
    _constantFilesToKeep = [Directory.POLY_MESH_DIRECTORY_NAME, Directory.REGION_PROPERTIES_FILE_NAME]

    @classmethod
    def createCase(cls, path):
        """An empty case folder."""
        if path.exists():
            utils.rmtree(path)

        path.mkdir(parents=True)

    @classmethod
    def caseRoot(cls):
        return cls._casePath

    @classmethod
    def setCaseRoot(cls, path):
        cls._casePath = path
        cls._constantPath = cls._casePath / Directory.CONSTANT_DIRECTORY_NAME
        cls._boundaryConditionsPath = cls._casePath / Directory.BOUNDARY_CONDITIONS_DIRECTORY_NAME
        cls._systemPath = cls._casePath / Directory.SYSTEM_DIRECTORY_NAME
        cls._postProcessingPath = cls._casePath / Directory.POST_PROCESSING_DIRECTORY_NAME
        _invalidateOnRootSwitch(cls._casePath)   # W1-B: case switch -> LAYOUT

    @classmethod
    def constantPath(cls, rname=''):
        return cls._constantPath / rname

    @classmethod
    def systemPath(cls, rname=''):
        return cls._systemPath / rname

    @classmethod
    def latestTime(cls, parent: Optional[Path] = None) -> str:
        times = cls.times(parent)
        if len(times) == 0:
            return '0'
        return times[-1]

    @classmethod
    def times(cls, parent: Optional[Path] = None) -> list[str]:
        if parent is None and cls.hasCase():   # W1-B: a results lister -> the one ResultsContext
            return _contextTimes(cls)
        if parent is None:
            parent = cls.processorPath(0)
            if parent is None:
                parent = cls._casePath
        times = []
        for f in parent.iterdir():
            if not f.is_dir():
                continue
            if re.fullmatch(r'^[-+]?[0-9]*\.?[0-9]+([eE][-+]?[0-9]+)?$', f.name):
                times.append(f.name)

        return sorted(times, key=lambda x: float(x))

    @classmethod
    def polyMeshPath(cls, rname=''):
        return cls.constantPath(rname) / Directory.POLY_MESH_DIRECTORY_NAME

    @classmethod
    def boundaryFilePath(cls, rname):
        return cls.polyMeshPath(rname) / 'boundary'

    @classmethod
    def postProcessingPath(cls, rname=''):
        return cls._postProcessingPath / rname

    @classmethod
    def processorPath(cls, no):
        path = (cls._casePath / f'processor{no}')

        return path if path.is_dir() else None

    @classmethod
    def makeDir(cls, parent: Path, directory) -> Path:
        path = parent / directory
        path.mkdir(parents=True, exist_ok=True)
        return path

    @classmethod
    def hasPolyMesh(cls):
        return (isPolyMesh(cls.polyMeshPath())
                or cls.constantPath().joinpath(Directory.REGION_PROPERTIES_FILE_NAME).is_file())

    @classmethod
    def processorFolders(cls, parent: Optional[Path] = None):
        base = parent if parent is not None else cls._casePath
        return list(base.glob('processor[0-9]*'))

    @classmethod
    def numberOfProcessorFolders(cls):
        return len(cls.processorFolders())

    @classmethod
    def hasCalculationResults(cls):
        return cls._postProcessingPath.exists()

    # T3-09: case-root files that hold settings the configuration does not:
    # the custom boundary-condition sidecar (CustomBCModel.STORE_FILENAME).
    _SAVE_AS_CASE_FILES = ('custom_boundary_conditions.json',)

    @classmethod
    def saveAs(cls, sourcePath, projectPath, regions):
        """Copy the case of *sourcePath* (mesh and settings folders of an earlier
        version, settings sidecars; no results) into *projectPath*.

        T3-01: a target inside or equal to the source is refused. A1-07: a
        failed copy removes what it created, so the same name can be used again.
        """
        sourcePath, projectPath = Path(sourcePath), Path(projectPath)
        if projectPath.resolve() == sourcePath.resolve() or sourcePath.resolve() in projectPath.resolve().parents:
            raise ValueError(f'{projectPath} is inside the project being saved ({sourcePath}).')
        targetExisted = projectPath.exists()
        targetCaseRoot = projectPath / CASE_DIRECTORY_NAME
        try:
            cls._copyCaseForSaveAs(sourcePath, projectPath, regions)
        except Exception:
            # Only what this call created: the case folder, and the project
            # folder when it did not exist before and is empty now.
            if targetCaseRoot.is_dir() and not targetCaseRoot.is_symlink():
                shutil.rmtree(targetCaseRoot, ignore_errors=True)
            if not targetExisted and projectPath.is_dir() and not any(projectPath.iterdir()):
                projectPath.rmdir()
            raise

    @classmethod
    def _copyCaseForSaveAs(cls, sourcePath, projectPath, regions):
        sourceCaseRoot = sourcePath / CASE_DIRECTORY_NAME
        targetCaseRoot = projectPath / CASE_DIRECTORY_NAME

        cls.createCase(targetCaseRoot)
        for name in (Directory.CONSTANT_DIRECTORY_NAME, Directory.SYSTEM_DIRECTORY_NAME):
            if (sourceCaseRoot / name).is_dir():
                shutil.copytree(sourceCaseRoot / name, targetCaseRoot / name, copy_function=shutil.copyfile,
                                dirs_exist_ok=True)

        for name in cls._SAVE_AS_CASE_FILES:   # T3-09
            if (sourceCaseRoot / name).is_file():
                shutil.copyfile(sourceCaseRoot / name, targetCaseRoot / name)

    @classmethod
    def deleteMesh(cls):
        utils.rmtree(cls.polyMeshPath())
        _invalidateResults('mesh deleted', 'MESH')

    @classmethod
    def addConstantFileToKeep(cls, fileName):
        cls._constantFilesToKeep.append(fileName)

    @classmethod
    def hasCase(cls) -> bool:
        """True once a case root has been set (FF-H650).

        caseRoot() is Path('.') until then, so comparing it to None never
        says "no case": the process working directory stands in for one.
        """
        return cls._casePath is not cls._NO_CASE


# --------------------------------------------------------------------------- #
# W1-B hooks (module level so FileSystem keeps its line numbers)
# --------------------------------------------------------------------------- #
_boundRoot: Optional[Path] = None


def _invalidateResults(reason: str, scope: str = 'ALL', onlyIfStarted: bool = False):
    """Results on disk changed under the reader (lazy import: the results
    service imports FileSystem).  ``onlyIfStarted``: skip when no
    ResultsService exists yet (nothing can be bound to the old root)."""
    try:
        from su2flow_ui.services.results.results_service import ResultsService, notify_invalidate
    except ImportError:
        return
    if onlyIfStarted and ResultsService._instance is None:
        return
    notify_invalidate(reason, scope)


def _invalidateOnRootSwitch(root) -> None:
    """setCaseRoot to a DIFFERENT root (Case.load, case switch): LAYOUT.  The
    first root set in a process switches nothing."""
    global _boundRoot
    previous, _boundRoot = _boundRoot, Path(root)
    if previous is not None and previous != _boundRoot:
        _invalidateResults('case root switched', 'LAYOUT', onlyIfStarted=True)


def _contextTimes(fs) -> list[str]:
    """The parentless FileSystem.times(): the ResultsContext list (serial +
    processor0 merged).  An explicit parent stays the raw directory listing."""
    try:
        from su2flow_ui.services.results.results_service import ResultsService
    except ImportError:
        return fs.times(fs.processorPath(0) or fs.caseRoot())
    return ResultsService.instance().context(fs.caseRoot()).times()

