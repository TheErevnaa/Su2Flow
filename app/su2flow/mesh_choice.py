"""The mesh that the configuration names and the mesh in the window are one and the same, or a person decides.

A run takes the mesh in the window. Without this check SU2 read another file that lay beside the configuration."""
import asyncio
from pathlib import Path
import re

from core.su2model.package import mesh_file_name


class MeshDiffers(ValueError):
    def __init__(self, wanted, shown):
        super().__init__(f'This configuration uses {wanted}. The window shows {shown}. Load {wanted}, or enter {shown} '
                         'as the mesh file of the configuration.')
        self.wanted, self.shown = wanted, shown


def wanted(case):
    """The mesh file that SU2 opens for this case. None where it opens none or one for each zone."""
    if (not case.is_set('MESH_FILENAME', 'master') or case.get('MESH_FORMAT').value in ('BOX', 'RECTANGLE')
            or any('MESH_FILENAME' in case.keys(zone) for zone in case.zone_scopes())):
        return None
    return str(mesh_file_name(case.get('MESH_FILENAME').value, case.get('MESH_FORMAT').value))


def _shown(window):
    import su2_results
    return window.su2_geometry[2].name if su2_results.active(window) else None


def _same(case, name):
    found = {re.split(r'[\\/]', str(text))[-1].casefold() for text in (case.get('MESH_FILENAME').value, wanted(case))}
    return name.casefold() in found


def _own(window):
    """An edited, replaced or joined mesh has a name of its own. ``solver_mesh`` checks it."""
    from .zone_meshes import combined
    return (combined(window.su2_raw_mesh) or getattr(window, 'su2_transform', None)
            or getattr(window, 'su2_replacement', None) or getattr(window.su2_geometry[1].zones[0], 'su2_fem', None))


def for_run(window, case, source, resume=False):
    """The mesh in the window as the input of a run. None: the run reads the files that the configuration names."""
    path = window.su2_geometry[2]
    if _own(window):
        from .desktop_transform import solver_mesh
        return solver_mesh(window, case, source, resume=resume)
    if not case.is_set('MESH_FILENAME', 'master'):
        return window.su2_raw_mesh
    name = wanted(case)
    if name is None:            # a mesh that SU2 makes itself, or one file for each zone
        name = case.get('MESH_FILENAME').value
        if path.name == name:
            return window.su2_raw_mesh
        if source is not None and (source/name).is_file():
            return None
        raise MeshDiffers(name, path.name)
    if not _same(case, path.name):
        raise MeshDiffers(name, path.name)
    return window.su2_raw_mesh


# ------------------------------------------------------------------ window
def _box(window, text, *buttons):
    """The text of the pressed button, or '' for Cancel."""
    from PySide6.QtWidgets import QMessageBox
    from .boundary_names import shown
    box = QMessageBox(QMessageBox.Icon.Question, 'Mesh', shown(text), parent=window)
    box.setObjectName('su2MeshChoice')
    made = {box.addButton(label, QMessageBox.ButtonRole.AcceptRole): label for label in buttons}
    box.setEscapeButton(box.addButton(QMessageBox.StandardButton.Cancel))
    box.exec()
    return made.get(box.clickedButton(), '')


LOAD, KEEP, PICK = 'Load', 'Keep the shown mesh', 'Load Mesh…'


def _file(case):
    path = Path(case.path).resolve().parent/wanted(case) if case.path else None
    return path if path is not None and path.is_file() else None


def keep(window):
    """Write the name of the shown mesh into the configuration. Undo takes it back."""
    from .mesh_replace import filename
    document = window.su2_document
    document.session.apply_fields([dict(key='MESH_FILENAME', value=filename(_shown(window)), raw=True),
                                   dict(key='MESH_FORMAT', value='SU2', raw=True)])
    document.refresh()
    window.appendConsole(f'The configuration now uses the shown mesh {_shown(window)}.\n')


def _pick(window):
    from PySide6.QtWidgets import QFileDialog
    path, _ = QFileDialog.getOpenFileName(window, 'Load Mesh', '', 'SU2 mesh (*.su2);;CGNS (*.cgns)')
    return Path(path) if path else None


async def _load(window, path, then):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox
    try:
        if path.suffix.lower() == '.cgns':
            from .desktop_cgns import browse
            await browse(window, path)
        else:
            import su2_mesh
            reports = await su2_mesh.load(window, path)
            QTimer.singleShot(0, lambda: su2_mesh.warn_no_boundaries(window, reports))
        case = window.su2_document.session.case
        if then and _shown(window) and (wanted(case) is None or _same(case, _shown(window))):
            then()
    except Exception as exc:
        text = str(exc)
        QTimer.singleShot(0, lambda: QMessageBox.warning(window, 'Mesh', text))    # after this task has ended


def ask(window, then=None):
    """Both names and what to do. ``then`` runs when they agree afterwards. Returns the task of a load, or None."""
    case, have = window.su2_document.session.case, _shown(window)
    name, path = wanted(case) or case.get('MESH_FILENAME').value, _file(case) if wanted(case) else None
    lost = '' if path else f' {name} is not beside the configuration.'
    if have:
        answer = _box(window, f'This configuration uses {name}. The window shows {have}.{lost}'
                      + (' Load the mesh of the configuration?' if path else ''), LOAD if path else PICK, KEEP)
    else:
        answer = _box(window, f'This configuration uses {name}.{lost}', PICK)
    if answer == KEEP:
        try:
            keep(window)
        except ValueError as exc:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(window, 'Mesh', str(exc))
            return None
        if then:
            then()
        return None
    if answer == PICK:
        path = _pick(window)
    return asyncio.ensure_future(_load(window, path, then)) if answer and path else None


def opened(window):
    """After a configuration was opened in the window: bring its mesh too."""
    case = window.su2_document.session.case
    name, have = wanted(case), _shown(window)
    if name is None or have and (_own(window) or _same(case, have)):
        return None
    if not have and (path := _file(case)):
        return asyncio.ensure_future(_load(window, path, None))
    return ask(window)
