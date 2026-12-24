"""File > Save As: what the new project takes along beside the settings, the mesh and the plot data.

The project files of the surfaces, macros and pictures, the kept mesh sources and the case input folder. Runs and
results stay in the old project. An input folder that is not copied is still used where it is.
"""
import asyncio
from pathlib import Path
import shutil
import threading
import time

from core import source_store
from . import input_folder

SIDE_FILES = ('SU2FlowSurfaceOutputs.json', 'surface_editor.json', 'case/results/media/.scene_macros.json',
              'case/results/media/.images_page.json')
SOURCES = 'SU2Inputs'           # the FoamMesh revisions and edited meshes that a project needs to open
LEFT = ('su2runs', 'su2reports', 'local.cfg', 'log.txt')
PIECE = 4*1024*1024
QUIET = 1.                      # seconds before the dialog says how much is copied


def _stays(parts):
    """True for runs, results and the files that belong to one project folder only."""
    from su2flow_ui.coredb.temp_project import TEMP_ONLY_NAMES
    from .desktop_project_commands import DATABASE
    first, *rest = (p.lower() for p in parts)
    return (first in LEFT or first == 'case' and rest[:1] == ['results'] or first.startswith('log.txt.')
            or parts[0] in TEMP_ONLY_NAMES or DATABASE.fullmatch(parts[0]) is not None)


def _walk(folder, top, root, found, links):
    for path in sorted(folder.iterdir()):
        relative = path.relative_to(root)
        if _stays(relative.parts):
            continue
        real = path.resolve()
        if real != path and not (path.is_file() and real.is_relative_to(top)):
            links.append(relative.as_posix())       # a run does not read it either
        elif path.is_dir():
            _walk(path, top, root, found, links)
        elif path.is_file():
            found[relative.as_posix()] = path


def place(window):
    """The input folder of the open case and whether it stays: outside the project, or in its runs and results."""
    if not hasattr(window, 'su2_document'):
        return None, False
    folder = input_folder.folder(window)
    if folder is None:
        return None, False
    folder, root = Path(folder).resolve(), Path(window._project.path).resolve()
    if not folder.is_relative_to(root):
        return folder, True
    parts = folder.relative_to(root).parts
    return folder, bool(parts) and _stays(parts)


def plan(root, inputs=None):
    """({relative name: file}, [links that are left out])."""
    root = Path(root).resolve()
    found, links = {name: root/name for name in SIDE_FILES if (root/name).is_file()}, []
    for folder in dict.fromkeys(Path(f).resolve() for f in (root/SOURCES, inputs) if f):
        if folder.is_dir() and folder.is_relative_to(root):
            _walk(folder, folder, root, found, links)
    return found, sorted(set(links))


class Progress:
    done = total = 0
    left = 0                    # files that are still to be copied


def copy(found, target, cancelled, progress):
    """Copy the planned files. The caller removes the target after a failure."""
    from su2flow_ui.core_utils.atomic_io import ensure_free_space
    progress.total = sum(p.stat().st_size for p in found.values())
    ensure_free_space(target, progress.total, 'copy the case input files')
    for name, source in found.items():
        source_store.check_cancel(cancelled)
        path = Path(target)/name
        if path.exists():
            continue            # the copy of the case has brought it
        path.parent.mkdir(parents=True, exist_ok=True)
        with source.open('rb') as old, path.open('xb') as new:
            while piece := old.read(PIECE):
                source_store.check_cancel(cancelled)
                new.write(piece)
                progress.done += len(piece)
        shutil.copystat(source, path)


async def _copied(root, inputs, target, dialog):
    stop, progress = threading.Event(), Progress()

    def work():
        found, links = plan(root, inputs)
        copy(found, target, stop.is_set, progress)
        return links
    task = asyncio.ensure_future(asyncio.to_thread(work))
    dialog.cancelClicked.connect(stop.set)
    since, label = time.monotonic(), False
    try:
        while not (await asyncio.wait({task}, timeout=.2))[0]:
            if progress.total and not stop.is_set() and time.monotonic()-since > QUIET:
                if not label:
                    dialog.showCancelButton()
                label = True
                dialog.setLabelText(f'Copying the case input files: {progress.done/1e6:.0f} of '
                                    f'{progress.total/1e6:.0f} MB')
    finally:
        dialog.cancelClicked.disconnect(stop.set)
        if label:
            dialog.hideCancelButton()
            dialog.setLabelText('Saving project')
    links = task.result()
    source_store.check_cancel(stop.is_set)
    return links


async def save(window, path, dialog):
    """Write the open project to ``path`` and move the window there. Raises when nothing was saved."""
    from su2flow_ui.coredb import coredb
    from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
    project = window._project
    inputs, stays = place(window)
    old, links = Path(project.path), []

    async def files():
        await WorkflowAPIFacade.instance().save_as(old, path, coredb.CoreDB().getRegions())
        links.extend(await _copied(old, None if stays else inputs, path, dialog))
    with input_folder.by_path(window, stays):
        await project.saveAs(path, files)
    tell(window, old, inputs, stays, links)


def tell(window, old, inputs, stays, links=()):
    """Say in the console what the new project does not hold itself."""
    if stays and inputs.is_relative_to(old.resolve()):
        window.appendConsole(f'The case input folder {inputs} was not copied, because runs and results stay in '
                             f'{old.name}. The new project reads it there.\n')
    if links:
        window.appendConsole('Links were not copied · '+', '.join(links)+'\n')


def without_batch_state(target):
    """A copy without runs has no finished batch case."""
    from su2flow_ui.core_utils.atomic_io import dump_yaml_settings, load_yaml_settings
    from su2flow_ui.coredb.project import SettingKey
    path = Path(target)/'local.cfg'
    settings = load_yaml_settings(path) if path.is_file() else None
    if settings and settings.pop(SettingKey.BATCH_STATUS.value, None):
        dump_yaml_settings(path, settings)
