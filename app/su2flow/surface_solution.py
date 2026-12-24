"""Surface files written by SU2 8.6.0, matched to the markers of the loaded mesh.

SU2 merges every marker of MARKER_PLOTTING into one surface file without marker
names (CSurfaceFVMDataSorter.cpp 1075) and numbers its points again, so points are
found by position. Nothing is interpolated and the loaded result is not changed.
"""
import asyncio
import csv
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import threading

import numpy as np

from . import mesh_scale

# Largest relative position error of each writer: 15 digits, 32-bit floats, 6 digits.
PRECISION = {'.csv': 1e-12, '.cgns': 1e-12, '.vtu': 2e-7, '.vtk': 2e-7, '.dat': 1e-6}
AXES = ('x', 'y', 'z')
LIMIT = 512 * 2**20
OTHER = {'.szplt': 'Binary Tecplot surfaces need a TecIO library.',
         '.stl': 'STL surfaces hold geometry without solution fields.'}


def _named(fields, table):
    if len(set(fields)) != len(fields) or not all(fields):
        raise ValueError('Missing or repeated column names in the surface file.')
    if not np.isfinite(table).all():
        raise ValueError('The surface file holds nonfinite values.')
    names = [k for k in AXES if k in fields]
    if names not in (['x', 'y'], ['x', 'y', 'z']):
        raise ValueError('The surface file needs x, y and, in 3D, z coordinates.')
    xyz = np.column_stack([table[:, fields.index(k)] for k in names])
    return xyz, {k: table[:, i].copy() for i, k in enumerate(fields) if k not in (*AXES, 'PointID')}


def _csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = csv.reader(stream, skipinitialspace=True)
        fields = [f.strip() for f in next(rows, [])]
        table = []
        for row in rows:
            if row:
                if len(row) != len(fields):
                    raise ValueError(f'Incomplete surface file at row {rows.line_num}.')
                table.append([float(v) for v in row])
    if not fields or fields[0] != 'PointID' or not table:
        raise ValueError('Expected an SU2 surface CSV with a PointID column.')
    return _named(fields, np.asarray(table))


def _tecplot(path):
    with path.open(encoding='utf-8-sig') as stream:
        head = [stream.readline() for _ in range(3)]
        found = re.search(r'NODES=\s*(\d+), ELEMENTS=\s*(\d+), DATAPACKING=POINT, '
                          r'ZONETYPE=(FELINESEG|FEQUADRILATERAL)\s*$', head[2])
        if not head[1].startswith('VARIABLES = ') or found is None:
            raise ValueError('Expected an SU2 ASCII Tecplot surface.')
        fields = re.findall(r'"([^"]*)"', head[1])
        count = int(found[1])
        table = np.asarray([[float(v) for v in stream.readline().split()] for _ in range(count)] or [[]])
    if table.shape != (count, len(fields)):
        raise ValueError('Incomplete Tecplot surface points.')
    return _named(fields, table)


def _vtk(path):
    from vtk.util.numpy_support import vtk_to_numpy
    from core.result_data import dataset
    data = dataset(path)
    if not data.IsA('vtkUnstructuredGrid') or any(
            data.GetCellType(i) not in (3, 5, 9) for i in range(data.GetNumberOfCells())):
        raise ValueError('Expected an SU2 surface made of lines, triangles or quadrilaterals.')
    xyz = vtk_to_numpy(data.GetPoints().GetData()).astype(float)
    fields = {}
    arrays = data.GetPointData()
    for i in range(arrays.GetNumberOfArrays()):
        array = arrays.GetArray(i)
        if array is None or not array.GetName():
            raise ValueError('Unnamed field in the surface file.')
        values = vtk_to_numpy(array).astype(float)
        if values.ndim == 1:
            fields[array.GetName()] = values
        else:
            fields.update({f'{array.GetName()}_{a}': v for a, v in zip(AXES, values.T)})
    if not np.isfinite(xyz).all() or not all(np.isfinite(v).all() for v in fields.values()):
        raise ValueError('The surface file holds nonfinite values.')
    return xyz, fields


def _cgns(path):
    from .surface_cgns import read as merged
    return merged(path)


READERS = {'.csv': _csv, '.vtu': _vtk, '.vtk': _vtk, '.dat': _tecplot, '.cgns': _cgns}


def read(path):
    """(coordinates, {field: point values}) of one SU2 surface file."""
    path = Path(path)
    kind = path.suffix.lower()
    if kind in OTHER:
        raise ValueError(OTHER[kind])
    if kind not in READERS:
        raise ValueError('Choose an SU2 surface file.')
    if path.stat().st_size > LIMIT:
        raise ValueError('The surface file is larger than 512 MiB.')
    xyz, fields = READERS[kind](path)
    if not fields:
        raise ValueError('The surface file holds no solution fields.')
    return xyz, fields


def _stems(base):
    """'surface', plus the SURFACE_FILENAME and SURFACE_ADJ_FILENAME of the run configurations."""
    stems = {'surface'}
    for path in base.glob('*.cfg'):
        if path.is_file() and not path.is_symlink() and path.stat().st_size < 2**22:
            for found in re.finditer(r'^[ \t]*SURFACE_(?:ADJ_)?FILENAME[ \t]*=[ \t]*([^\s%]+)',
                                     path.read_text(encoding='utf-8', errors='replace'), re.M):
                stem = Path(found[1]).name.lower()
                stems.add(stem.rsplit('.', 1)[0] if Path(stem).suffix in READERS else stem)
    return tuple(stems)


def files(root):
    """Relative names of the readable surface files of a run."""
    if root is None:
        return []
    from .run_tables import _regular_entry
    base = Path(root).resolve(strict=True)
    stems = _stems(base)
    found, folders = [], [base]
    while folders:
        with os.scandir(folders.pop()) as entries:
            for entry in entries:
                if not _regular_entry(entry):
                    continue
                path = Path(entry.path)
                if entry.is_dir(follow_symlinks=False):
                    folders.append(path)
                elif entry.is_file(follow_symlinks=False) and path.name.lower().startswith(stems) and _surface(path):
                    found.append(path.relative_to(base).as_posix())
    return sorted(found)


def _surface(path):
    """Test the header, because other tables can share the name."""
    kind = path.suffix.lower()
    if kind not in READERS:
        return False
    with path.open('rb') as stream:
        head = stream.read(4096)
    return {'.csv': b'"PointID"', '.dat': b'Visualization of the solution', '.vtk': b'UNSTRUCTURED_GRID',
            '.vtu': b'UnstructuredGrid', '.cgns': b'\x89HDF'}[kind] in head


def locate(root, name):
    if name not in files(root):
        raise ValueError('Choose a surface file from this run.')
    return Path(root).resolve(strict=True) / name


def match(points, markers, xyz, precision):
    """Mesh point ID of every file point. ``markers`` are arrays of marker point IDs."""
    from scipy.spatial import cKDTree
    points = np.asarray(points, dtype=float)
    dim = points.shape[1]
    if xyz.shape[1] < dim or (xyz.shape[1] > dim and np.any(xyz[:, dim:] != 0)):
        raise ValueError('The surface file and the mesh have different dimensions.')
    xyz = xyz[:, :dim]
    used = np.unique(np.concatenate(markers)) if markers else np.empty(0, dtype=np.int64)
    if not len(used):
        raise ValueError('The mesh has no boundaries.')
    far = max(np.abs(points[used]).max(), np.finfo(float).tiny)     # a distant boundary must not widen the search
    tol = 4 * np.maximum(precision * np.abs(xyz).max(axis=1), 1e-15 * far)
    tree = cKDTree(points[used])
    dist, near = tree.query(xyz, k=min(2, len(used)))
    dist, near = dist.reshape(len(xyz), -1), near.reshape(len(xyz), -1)
    missed = int(np.count_nonzero(dist[:, 0] > tol))
    if missed:
        raise ValueError(f'{missed} of {len(xyz)} surface points are not on a boundary of the loaded mesh. '
                         'Load the mesh and time this file was written for.')
    if dist.shape[1] > 1 and np.any(dist[:, 1] <= tol):
        raise ValueError('Boundary points are closer together than the precision of this file. Use SURFACE_CSV.')
    ids = used[near[:, 0]]
    if len(np.unique(ids)) != len(ids):
        raise ValueError('Two surface points fall on the same mesh point.')
    return ids


def _weights(points, cells):
    """Share of the marker length or area that belongs to each point of linear faces."""
    xyz = np.zeros((len(points), 3))
    xyz[:, :points.shape[1]] = points
    out = np.zeros(len(points))
    for _, *ids in cells:
        if len(ids) == 2:
            np.add.at(out, ids, np.linalg.norm(xyz[ids[1]] - xyz[ids[0]]) / 2)
        else:
            # Both diagonals of a quadrilateral, so the result does not depend on its first corner.
            sets = [ids] if len(ids) == 3 else [[ids[i], ids[(i + 1) % 4], ids[(i + 2) % 4]] for i in range(4)]
            for tri in sets:
                a, b, c = xyz[tri]
                np.add.at(out, tri, np.linalg.norm(np.cross(b - a, c - a)) / 6 / (1 if len(ids) == 3 else 2))
    return out


def summary(zone, points, ids, fields):
    """Coverage and field ranges per marker. Means only for complete markers."""
    where = np.full(len(points), -1, dtype=np.int64)
    where[ids] = np.arange(len(ids))
    rows = []
    for marker in zone.markers:
        own = np.unique(np.fromiter((i for c in marker.cells for i in c[1:]), dtype=np.int64))
        at = where[own]
        held = at >= 0
        row = dict(marker=marker.name, points=len(own), in_file=int(held.sum()),
                   coverage='complete' if held.all() and len(own) else 'none' if not held.any() else 'partial',
                   fields={})
        if row['coverage'] == 'complete':
            weight = _weights(np.asarray(points), marker.cells)[own]
            total = float(weight.sum())
            row['measure'] = total
            for name, values in fields.items():
                v = values[at]
                row['fields'][name] = dict(minimum=float(v.min()), maximum=float(v.max()),
                                           mean=float(v @ weight / total) if total > 0 else None)
        rows.append(row)
    return rows


def compare(ids, fields, volume):
    """Largest difference per common point field between the file and a loaded volume."""
    rows = {}
    for name, values in fields.items():
        other = volume.get(name)
        if other is None:
            continue
        other = np.asarray(other, dtype=float)[ids]
        gap = np.abs(values - other)
        i = int(gap.argmax())
        size = float(np.abs(other).max())
        rows[name] = dict(maximum_difference=float(gap[i]), point=int(ids[i]), file=float(values[i]),
                          solution=float(other[i]), largest_value=size,
                          relative=float(gap[i] / size) if size > 0 else None)
    if not rows:
        raise ValueError('The loaded solution and the surface file have no field in common.')
    return rows


def grid_fields(grid):
    """Scalar point arrays by SU2 name, with vector components as SU2 names them."""
    from vtk.util.numpy_support import vtk_to_numpy
    out = {}
    arrays = grid.GetPointData()
    for i in range(arrays.GetNumberOfArrays()):
        array = arrays.GetArray(i)
        if array is None or not array.GetName():
            continue
        values = vtk_to_numpy(array)
        if values.ndim == 1:
            out[array.GetName()] = values
        else:
            for axis, column in zip(AXES, values.T):
                out.setdefault(f'{array.GetName()}_{axis}', column)
    return out


def select(window, zone):
    """(name, zone, displayed grid). Moving meshes are matched at the displayed time."""
    if getattr(window, 'su2_geometry', None) is None or not getattr(window, 'su2_blocks', None):
        raise ValueError('Load an SU2 mesh first.')
    zones = dict(zip(window.su2_blocks, window.su2_geometry[1].zones))
    if zone is None and len(zones) > 1:
        raise ValueError('Choose the zone of this surface file: ' + ', '.join(zones))
    name = next(iter(zones)) if zone is None else zone
    if name not in zones:
        raise ValueError('Unknown zone. Available: ' + ', '.join(zones))
    if getattr(zones[name], 'su2_fem', None):
        raise ValueError('DG surface files repeat points per element and cannot be matched by position.')
    from .held_volume import complete_block
    return name, zones[name], complete_block(window.su2_blocks[name])['internalMesh'].dataSet


_last = (None, None)    # the file read last, so that a worker thread can read it before the window needs it


def held(path):
    """read(path), kept for the last file while it is unchanged. Callable from any thread."""
    global _last
    path = Path(path)
    state = path.stat()
    key = (str(path), state.st_mtime_ns, state.st_size)
    known, data = _last
    if known != key:
        data = read(path)
        _last = (key, data)
    return data


class Stopped(Exception):
    """The request was cancelled or replaced. Not an error to show."""


@dataclass
class Job:
    """What a worker needs, taken in the window thread. The arrays are views and are only read."""
    root: object
    name: str
    region: str
    mesh: object
    grid: object            # kept for the comparison in unchanged(), never used by a worker
    points: np.ndarray
    fields: dict
    state: tuple
    us: bool = False        # SU2_CFD writes feet, SU2_DEF, SU2_DOT and the mesh file hold inches
    stop: threading.Event = field(default_factory=threading.Event)

    def check(self):
        if self.stop.is_set():
            raise Stopped()


def _state(window, grid):
    """The displayed solution, mesh and point positions. Moving meshes change the points."""
    points = grid.GetPoints()
    return (getattr(window, 'su2_solution', None), window.su2_geometry, points, points.GetMTime(), window.su2_job.folder)


def take(window, name, zone=None):
    """References for one request. Refuses here, before a long read. Call in the window thread."""
    from vtk.util.numpy_support import vtk_to_numpy
    region, mesh, grid = select(window, zone)
    document = getattr(window, 'su2_document', None)
    return Job(window.su2_job.folder, name, region, mesh, grid, vtk_to_numpy(grid.GetPoints().GetData()),
               grid_fields(grid), _state(window, grid),
               document is not None and mesh_scale.zone_us(document.session.case, mesh))


def unchanged(window, job):
    """Refuse a result whose solution is no longer displayed. Call in the window thread."""
    try:
        grid = select(window, job.region)[2]
        now = _state(window, grid)
        same = grid is job.grid and all(a is b for a, b in zip(now[:3], job.state)) and now[3:] == job.state[3:]
    except (ValueError, KeyError, AttributeError):
        same = False
    if not same:
        raise ValueError('The displayed solution changed while the surface file was compared with it. Try again.')


def _matched(job):
    """(points, mesh point IDs, file fields). Callable from any thread, like the three reports below."""
    job.check()
    path = locate(job.root, job.name)
    xyz, fields = held(path)
    job.check()
    # Displayed coordinates can be 32-bit.
    single = job.points.dtype == np.float32
    points = job.points.astype(float)[:, :job.mesh.ndime]
    markers = [np.fromiter((i for c in m.cells for i in c[1:]), dtype=np.int64) for m in job.mesh.markers]
    precision = max(PRECISION[path.suffix.lower()], PRECISION['.vtu'] if single else 0.)
    try:
        ids = match(points, markers, xyz, precision)
    except ValueError:
        if not job.us:
            raise
        # The other length unit has to match completely, as the displayed one has to.
        for scale in (mesh_scale.INCHES, 1/mesh_scale.INCHES):
            try:
                ids = match(points, markers, xyz*scale, max(precision, 1e-12))
                break
            except ValueError:
                pass
        else:
            raise
    job.check()
    return points, ids, fields


def marker_report(job):
    points, ids, fields = _matched(job)
    return dict(file=job.name, zone=job.region, points=len(ids), fields=sorted(fields),
                markers=summary(job.mesh, points, ids, fields))


def difference_report(job):
    _, ids, fields = _matched(job)
    return dict(file=job.name, zone=job.region, points=len(ids), fields=compare(ids, fields, job.fields))


def value_page(job, marker, offset, limit):
    own = next((m for m in job.mesh.markers if m.name == marker), None)
    if own is None:
        raise ValueError('Choose a boundary of this zone.')
    points, ids, fields = _matched(job)
    at = {int(p): i for i, p in enumerate(ids)}
    chosen = [p for p in dict.fromkeys(i for c in own.cells for i in c[1:]) if p in at]
    names = sorted(fields)
    page = chosen[offset:offset + limit]
    return dict(file=job.name, zone=job.region, marker=marker, total=len(chosen), offset=offset,
                columns=['point', *AXES[:points.shape[1]], *names],
                rows=[[p, *points[p].tolist(), *(float(fields[k][at[p]]) for k in names)] for p in page])


def _direct(window, work, job, *args):
    return work(job, *args)


def commands(window, run=_direct):
    """The four commands. ``run`` decides where the work after take() is done."""
    def listed():
        return dict(files=files(window.su2_job.folder))

    def inspect(name, zone=None):
        return run(window, marker_report, take(window, name, zone))

    def check(name, zone=None):
        return run(window, difference_report, take(window, name, zone))

    def values(name, marker, zone=None, offset=0, limit=500):
        if type(offset) is not int or type(limit) is not int or offset < 0 or not 1 <= limit <= 5000:
            raise ValueError('Use a nonnegative offset and a limit from 1 to 5000.')
        return run(window, value_page, take(window, name, zone), marker, offset, limit)

    text = dict(name=dict(type='string', description='Surface file from results.surface_files.list.'),
                zone=dict(type='string', nullable=True,
                          description='Loaded zone name. Required when the mesh has several zones.'),
                marker=dict(type='string', description='Boundary name of that zone.'),
                offset=dict(type='integer', description='First point to return, from zero.'),
                limit=dict(type='integer', description='Number of points to return, 1 to 5000.'))
    out = {}
    for op, fn, keys, note in (
            ('results.surface_files.list', listed, (), 'SU2 surface files of the current run.'),
            ('results.surface_files.inspect', inspect, ('name', 'zone'),
             'Coverage of each boundary, and minimum, maximum and length or area mean of each field.'),
            ('results.surface_files.compare', check, ('name', 'zone'),
             'Largest difference of each common field between the file and the displayed solution.'),
            ('results.surface_files.values', values, ('name', 'marker', 'zone', 'offset', 'limit'),
             'Point ID, coordinates and fields of one boundary, in mesh order.')):
        fn._su2_contract = {k: text[k] for k in keys}
        fn._su2_result = dict(type='object', description=note)
        out[op] = fn
    return out


async def _in_worker(window, work, job, *args):
    try:
        report = await asyncio.to_thread(work, job, *args)
    except asyncio.CancelledError:
        job.stop.set()          # the thread ends at its next step
        raise
    unchanged(window, job)
    return report


def background(window):
    """The commands for the API. Reading, matching and comparing run on a worker thread, so the window stays free."""
    return commands(window, _in_worker)
