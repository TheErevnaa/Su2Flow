"""Import one SU2 grid per linked configuration using the native mesh loader."""
import asyncio
from pathlib import Path

import qasync
from PySide6.QtWidgets import QFileDialog,QMessageBox
from su2flow_ui.coredb.coredb import CoreDB
from su2flow_ui.coredb.project import Project
import su2_mesh
from .boundary_names import shown
from .zone_meshes import build,describe,layout


async def load(window,folder,expected=None):
    if CoreDB().hasMesh():
        raise ValueError('Open an empty project before importing separate SU2 zone meshes.')
    if window.su2_job.active or getattr(window,'su2_transform_busy',False):
        raise ValueError('Finish the active mesh operation or solver run first.')
    doc=window.su2_document
    if doc.pending:
        raise ValueError('Apply or revert pending settings before importing zone meshes.')
    case=doc.session.case
    pairs=layout(case)
    project=Project.instance()
    window.su2_transform_busy=True
    try:
        raw,mesh,reports=await asyncio.to_thread(build,folder,pairs)
        files=describe(raw)
        if expected is not None and any(expected.get(f['filename'])!=f['sha256'] for f in files):
            raise ValueError('A zone mesh differs from the input verified for this run.')
        if (Project.instance() is not project or window.su2_document is not doc
                or doc.session.case is not case or doc.pending or window.su2_job.active):
            raise ValueError('Project or settings changed during import. Review the linked configurations.')
        await su2_mesh.install_mesh(window,'SU2Flow_zones.su2',mesh,raw,reports)
        for item in files:
            window.appendConsole(f"{item['zone']} · {item['filename']} · {item['bytes']} bytes\n")
        return files
    finally:
        window.su2_transform_busy=False


async def load_run(window):
    job=window.su2_job
    if job.active or not job.folder or not job.files:
        raise ValueError('Choose a finished SU2Flow run with staged meshes.')
    report=job.files.report
    checks=report.get('sha256',{})
    for _,name in layout(window.su2_document.session.case):
        if name not in checks or not any(s.endswith(' mesh') for s in report['inputs'].get(name,[])):
            raise ValueError('The chosen zone files do not match the staged run.')
    return await load(window,job.folder,checks)


@qasync.asyncSlot()
async def browse(window):
    try:
        case=window.su2_document.current().case
        pairs=layout(case)
        from .input_folder import initial as remembered
        initial=remembered(window,Path(case.path).parent if case.path else Path.cwd())
        folder=QFileDialog.getExistingDirectory(window,'Folder containing SU2 zone meshes',str(initial))
        if not folder:
            return
        summary='\n'.join(f'zone{i} · {cfg} → {name}' for i,(cfg,name) in enumerate(pairs))
        if QMessageBox.question(window,'SU2 zone meshes','Load these meshes in configuration order?\n\n'+summary,
                                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            if case is not window.su2_document.session.case:
                raise ValueError('Configuration changed. Review the zone list again.')
            await load(window,folder)
    except Exception as exc:
        QMessageBox.warning(window,'SU2 zone meshes',shown(exc))


def project_folder(window,value):
    """A folder of the open project, named by a relative path. '.' is the project folder itself."""
    root=Path(window._project.path).resolve(strict=True)
    if not isinstance(value,str) or not value or ':' in value or '\0' in value or value.startswith(('/','\\')):
        raise ValueError('Supply a folder path relative to the project folder.')
    path=(root/value).resolve()
    if not path.is_dir() or not path.is_relative_to(root):
        raise ValueError('That folder is not in the project folder.')
    return path


def commands(window):
    """The File menu's separate zone meshes, for a caller that names the folder."""
    from .original_commands_more import mesh_info,ready_for_mesh
    from .setup_ops import CONFIRM,confirmed,contract,result
    rows=dict(type='array',items=dict(type='object'))

    async def run(folder='.',confirm=False):
        confirmed(confirm)
        place=project_folder(window,folder)
        ready_for_mesh(window)
        files=await load(window,place)
        # As one loaded mesh: the open project now differs from its file.
        Project.fileDB()._modifiedAfterSaved=True
        return dict(mesh_info(window),files=files)

    return {'mesh.import.zones':contract(run,result(
        'The meshes now in the project, one for each linked configuration, in configuration order.',
        has_mesh=dict(type='boolean'),name=dict(type='string',nullable=True),
        regions={**rows,'description':'One row for each zone: region, dimension, points, cells, boundaries and boundary_faces.'},
        files={**rows,'description':'One row for each file: zone, filename, bytes and sha256.'}),
        folder=dict(type='string',nullable=False,description=(
            'Folder with the mesh files that MESH_FILENAME names in each zone, relative to the project folder.')),
        confirm={**CONFIRM,'description':'Set true to load the meshes into the open project, which must have none.'})}


def preflight(window,mode='check',ranks=1,gradient='DISCRETE_ADJOINT',optimizer='SLSQP',extras=None):
    import su2_results
    from .zone_meshes import combined
    from .desktop_transform import solver_mesh
    session=window.su2_document.session
    report=session.preflight(mode,ranks,gradient,optimizer,extras)
    if su2_results.active(window) and combined(window.su2_raw_mesh):
        try:
            raw=solver_mesh(window,session.case)
            report['zone_files']=describe(raw)
        except ValueError as exc:
            report['errors'].append(str(exc))
    return report

