"""The results of adjoint and optimization runs, and what a run that was stopped has saved.

An adjoint run writes its fields on the mesh of the case. An optimization keeps every design in
DESIGNS/DSN_nnn, with the flow in DIRECT and, from the second design on, its own deformed mesh.
A design is shown on displaced points, so the mesh of the project stays as it is.
"""
import json
from pathlib import Path
import re

from core.source_store import digest_of

from . import run_discovery
from .job_files import fixed_frames, is_mesh_of, is_output, result_file, zone_results
from .motion_frames import steady_volume

DESIGN = re.compile(r'DSN_(\d+)')


def files_of(folder, report, raw):
    """One file, [(time, file)] or the files of each zone that a direct run has saved, else None."""
    if report.get('zone_restarts') or report.get('zone_multiblock') or report.get('boundary_check', {}).get('zones'):
        return zone_results(folder, report, raw)
    if not is_mesh_of(report, digest_of(raw)):
        return None
    return fixed_frames(folder, report) or steady_volume(folder, report) or result_file(folder, report)


def _case(folder, report):
    from .run_volumes import run_case
    return run_case(folder, report)


def _adjoint(folder, report):
    """The adjoint volume of a steady run, else its adjoint restart."""
    from .run_times import complete
    from .staging import portable
    case = _case(folder, report)
    if case.get('TIME_DOMAIN').value:
        return None             # one file per time step, counted backwards
    volume = folder/(portable(case.get('VOLUME_ADJ_FILENAME').value or 'adj_vol_solution')+'.vtu')
    if is_output(folder, report, volume) and complete(volume):
        return volume
    stem = portable(case.get('RESTART_ADJ_FILENAME').value or 'restart_adj').removesuffix('.dat').removesuffix('.csv')
    base = folder/stem
    if not base.parent.is_dir():
        return None
    found = [p for p in base.parent.iterdir() if p.suffix in ('.dat', '.csv') and
             (p.stem == base.name or p.stem.startswith(base.name+'_')) and is_output(folder, report, p)]
    return max(found, key=lambda p: p.stat().st_mtime_ns, default=None)


def _designs(folder):
    """The design folders, the last one first."""
    base = folder/'DESIGNS'
    if not base.is_dir() or base.resolve() != folder.resolve()/'DESIGNS':
        return []
    found = [(int(m[1]), p) for p in base.iterdir() if (m := DESIGN.fullmatch(p.name)) and p.is_dir() and not p.is_symlink()]
    return [p for _, p in sorted(found, reverse=True)]


def _ordinary(path):
    try:
        return not path.is_symlink() and path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def design_flow(folder, report):
    """(volume or restart file) of the last design whose flow is finished, or None."""
    from .run_times import complete
    from .staging import portable
    case = _case(folder, report)
    if case.zone_scopes() or case.get('TIME_DOMAIN').value:
        return None
    volume = portable(case.get('VOLUME_FILENAME').value or 'vol_solution')+'.vtu'
    solution = portable(case.get('SOLUTION_FILENAME').value or 'solution').removesuffix('.dat').removesuffix('.csv')
    for design in _designs(folder):
        # SU2 moves the solution into the design folder only after the flow has ended.
        done = [design/(solution+ext) for ext in ('.dat', '.csv') if _ordinary(design/(solution+ext))]
        if not done:
            continue
        path = design/'DIRECT'/volume
        return path if _ordinary(path) and complete(path) else done[0]
    return None


def design_mesh(folder):
    """The deformed mesh of the last design whose flow is finished, or None."""
    for design in _designs(folder):
        if not any(_ordinary(p) for p in design.glob('solution*')) and not _ordinary(design/'DIRECT'/'history_direct.csv'):
            continue
        meshes = [p for p in design.glob('*_deform.su2') if _ordinary(p)]
        if len(meshes) == 1:
            return meshes[0]
    return None


def when(folder):
    """The time order of run_discovery.attempts."""
    for name in ('run-status.json', 'manifest.json', 'case.cfg'):
        if (folder/name).is_file():
            return (folder/name).stat().st_mtime_ns
    return 0


def other(base, raw, direct=None):
    """(folder, manifest, file, name) of the newest adjoint or optimization result, or None.

    Only a run that is newer than the folder ``direct``. The result of a stopped optimization counts too."""
    if raw is None or not base.is_dir() or base.resolve() != base:
        return None
    limit = when(direct) if direct else 0
    expected = digest_of(raw)
    runs = []
    for folder in base.iterdir():
        try:
            if folder.is_dir() and not folder.is_symlink() and folder.resolve() == folder and (moment := when(folder)) > limit:
                runs.append((moment, folder))
        except OSError:
            continue
    for _, folder in sorted(runs, reverse=True):
        try:
            report = json.loads(run_discovery._inside(folder, 'manifest.json').read_text(encoding='utf8'))
            if report.get('mode') not in ('adjoint', 'optimization') or report.get('batch') or not is_mesh_of(report, expected):
                continue
            status = json.loads(run_discovery._inside(folder, 'run-status.json').read_text(encoding='utf8'))
            if report['mode'] == 'optimization':
                path = design_flow(folder, report)
                name = path and next(p.name for p in path.parents if DESIGN.fullmatch(p.name))
            elif run_discovery.successful_status(folder, status):
                path, name = _adjoint(folder, report), 'adjoint'
            else:
                continue
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
        if path:
            return folder, report, path, name
    return None


def on_moved_points(path, base, dimension, folder):
    """A design restart as a volume on its own points. Volumes are returned as they are."""
    if path.suffix not in ('.dat', '.csv'):
        return path
    import numpy as np
    from core import result_data
    from vtk.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkIOXML import vtkXMLUnstructuredGridWriter
    from .external_volume import _content, _sign
    content = _content(path)
    columns = result_data.restart_columns(path) if path.suffix == '.dat' else result_data.columns(path)
    points = vtk_to_numpy(base.GetPoints().GetData()).astype(float)
    order = np.argsort(columns['PointID']) if 'PointID' in columns else slice(None)
    for axis, name in enumerate('xyz'[:dimension]):
        values = np.asarray(columns[name], dtype=float)
        if len(values) != len(points):
            raise ValueError('The design has another number of points than the mesh of the project.')
        points[:, axis] = values[order]
    data = base.NewInstance()
    data.CopyStructure(base)
    moved = vtkPoints()
    moved.SetData(numpy_to_vtk(np.ascontiguousarray(points), deep=True))
    data.SetPoints(moved)
    data = result_data.attach_fields(data, columns, dimension)
    target = Path(folder)/(path.stem+'.vtu')
    writer = vtkXMLUnstructuredGridWriter()
    writer.SetFileName(str(target))
    writer.SetInputData(data)
    writer.SetHeaderTypeToUInt64()
    if not writer.Write() or writer.GetErrorCode():
        raise ValueError('The design cannot be prepared for the view. Check the free disk space.')
    _sign(target, path, content)
    return target
