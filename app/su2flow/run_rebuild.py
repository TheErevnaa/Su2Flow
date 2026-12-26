"""Take the mesh and the settings of a project from its newest run.

For a project file that lost its SU2 data, and for one that was saved before its mesh was loaded.
Every run folder holds the mesh and the configuration it was started with.
"""
import asyncio
from datetime import datetime
import json
import logging
from pathlib import Path

from PySide6.QtWidgets import QMessageBox

from core import source_store
from . import project_store as store
from .transient_restart import _inside


def newest(project):
    """(folder, configuration, mesh) of the newest direct run that still has both, or None."""
    base = Path(project).resolve()/'SU2Runs'
    if not base.is_dir() or base.resolve() != base:
        return None
    found = []
    for folder in base.iterdir():
        try:
            if not folder.is_dir() or folder.is_symlink() or folder.resolve() != folder:
                continue
            report = json.loads(_inside(folder, 'manifest.json').read_text(encoding='utf8'))
            if report.get('mode') != 'direct' or report.get('batch') or not report['mesh']:
                continue
            case, mesh = _inside(folder, 'case.cfg'), _inside(folder, report['mesh'])
            if mesh.stat().st_size:
                found.append((case.stat().st_mtime_ns, folder, case, mesh))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return max(found)[1:] if found else None


def session_of(case):
    from .model import Session
    session = Session()
    session.open(str(case))
    return session


def _fill(target, case, mesh):
    store.append(target, store.configs(session_of(case).case), source_store.hold(mesh), None, None)


def _when(case):
    return datetime.fromtimestamp(case.stat().st_mtime).strftime('%Y-%m-%d %H:%M')


async def _ask(window, text):
    from widgets.async_message_box import AsyncMessageBox
    return await AsyncMessageBox().confirm(window, 'Project', text, QMessageBox.StandardButton.Yes)


def opened_without(window, db, opened, restore):
    """The opening of a project file without SU2 data. ``restore`` reads the data from the working copy."""
    from su2flow_ui.coredb import coredb
    from su2flow_ui.coredb.project import Project
    from . import desktop_project as project
    if coredb.CoreDB().hasMesh():           # the file knows a mesh that it does not hold
        found = None if Project.instance().isTempProject else newest(Project.instance().path)
        db.su2_error = project.LOST
        return asyncio.ensure_future(_replace(window, db, found, restore))
    task = opened(window)
    asyncio.ensure_future(offer(window, db, task, project.command_running(window)))
    return task


async def _replace(window, db, found, restore):
    """The regions of the lost mesh are still in the file, so its boundaries keep their settings."""
    from su2flow_ui.coredb.project import Project
    from . import desktop_project as project
    if not found or project.command_running(window):
        note = f' Run {found[0].name} still has a mesh and settings. Open the project by hand to use them.' if found else ''
        await asyncio.sleep(0)
        project.not_restored(window, db, project.LOST+note)
        return
    folder, case, mesh = found
    if not await _ask(window, f'The project file has no mesh and no case settings any more.\n\nRun {folder.name} from '
                              f'{_when(case)} still has them. Take the mesh and the settings from this run?'):
        project.not_restored(window, db, project.LOST, box=False)
        return
    try:
        await asyncio.to_thread(_fill, db.workingCopyPath, case, mesh)
    except Exception as exc:  # noqa: BLE001 - shown to the user
        logging.getLogger(__name__).exception('Could not rebuild the project')
        project.not_restored(window, db, f'{project.LOST} Run {folder.name} could not be read. {exc}')
        return
    if not Project.loaded() or Project.fileDB() is not db:
        return
    await restore(window, db)
    if not hasattr(db, 'su2_error'):
        db._modifiedAfterSaved = True
        window.appendConsole(f'Mesh and settings taken from run {folder.name}. Save the project to keep them.\n')


async def offer(window, db, task=None, quiet=False):
    """After the opening of a project without a mesh: take that of its newest run, when the user wants it."""
    from su2flow_ui.coredb import coredb
    from su2flow_ui.coredb.project import Project
    from .desktop_project import rediscover
    import su2_mesh
    if task is not None:
        await asyncio.wait([task])

    def same():
        return (Project.loaded() and Project.fileDB() is db and not hasattr(db, 'su2_error')
                and not coredb.CoreDB().hasMesh())
    if not same() or Project.instance().isTempProject:
        return
    path = Path(Project.instance().path)
    found = await asyncio.to_thread(newest, path)
    if not found or not same():
        return
    folder, case, mesh = found
    # Settings that were saved after the run stay.
    both = not window.su2_document.loaded or case.stat().st_mtime_ns > (path/db.FILE_NAME).stat().st_mtime_ns
    what = 'mesh and the settings' if both else 'mesh'
    if quiet:                           # opened by a command, which nobody may be looking at
        window.appendConsole(f'This project was saved without a mesh. Run {folder.name} has one. Open the project by hand to '
                             'use it.\n')
        return
    if not await _ask(window, f'This project was saved without a mesh, but run {folder.name} from {_when(case)} '
                              f'belongs to it.\n\nTake the {what} from this run?') or not same():
        return
    try:
        session_of(case)                # nothing changes when the settings cannot be read
        if await su2_mesh.load(window, str(mesh)) is None:
            return
        if both:
            window.su2_document.open(str(case))
        rediscover(window)
        window.appendConsole(f'The {what} were taken from run {folder.name}. Save the project to keep them.\n'.replace(
            'mesh were', 'mesh was'))
    except Exception as exc:  # noqa: BLE001 - shown to the user
        QMessageBox.warning(window, 'Project', f'Run {folder.name} could not be used. {exc}')
