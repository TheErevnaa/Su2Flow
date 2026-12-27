"""The previous saved version of a project whose SU2 data cannot be read.

configuration.h5 can be opened, but its mesh, settings or result fail their checksum. When configuration.h5.bak
beside it is whole, the user may put it in its place. The damaged file is kept.
"""
import asyncio
from datetime import datetime
import logging
from pathlib import Path

from . import project_store as store

NAME = 'configuration.h5.bak'


def whole(project):
    """The path of a configuration.h5.bak whose every dataset is right, or None. Blocking."""
    from su2flow_ui.coredb.filedb import FileDB
    path = Path(project)/NAME
    try:
        if FileDB.isReadable(path) and store.read(path, with_cgns=True, staged=True) is not None:
            return path
    except Exception:  # noqa: BLE001 - a damaged backup is not offered
        logging.getLogger(__name__).info('%s cannot be used', path, exc_info=True)
    return None


async def offer(window, db, project, reason, saved, otherwise, ask=None):
    """Ask, restore and open the project again. ``otherwise`` is the note when the user does not want it."""
    from su2flow_ui.coredb.filedb import FileDB
    from su2flow_ui.coredb.project import Project
    from su2flow_ui.view.main_window import project_recovery
    from . import desktop_project
    when = datetime.fromtimestamp(saved.stat().st_mtime).strftime('%Y-%m-%d %H:%M')
    window.hideLoadingOverlay()
    wanted = await (ask or project_recovery._ask)(
        window, 'Project', f'{reason}\n\n{NAME} (saved {when}) in the project folder is whole. Restore the project '
        'from it? Changes saved after that are missing. The damaged file is kept.')

    def same():
        return Project.loaded() and Project.fileDB() is db
    if not same():
        return False
    if not wanted:
        desktop_project.not_restored(window, db, f'{otherwise} {NAME} in the project folder is whole.', box=False)
        return False
    try:
        kept = await asyncio.to_thread(FileDB.restoreBackup, project)
    except OSError as exc:
        desktop_project.not_restored(window, db, f'The project could not be restored from {NAME}. {exc}')
        return False
    window.appendConsole(f'Restored from {NAME}. The damaged file is kept as {kept.name}.\n')
    if same():
        window._openRecentProject(Path(project))
    return True
