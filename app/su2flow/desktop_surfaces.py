"""Original surface records with evaluation on the active SU2 mesh or recorded frame."""
import asyncio
from inspect import Parameter, Signature
import math
import time
import numpy as np
from su2flow_ui.commands import default_registry, execute
from su2flow_ui.services.results_api import scaffolds as sc
from . import quantity_times
from .pressure_level import blank
from . import surface_units
from su2flow_ui.services.results_api.errors import ResultsApiError

PREFIX = 'results.scaffolds.'
OPERATIONS = ('kinds', 'list', 'get', 'validate', 'construct_plane_from', 'create',
              'set', 'rename', 'duplicate', 'references', 'remove')


def message_of(error):
    """The words of a refused command, without its code and details."""
    return str(error.get('message') or error) if isinstance(error, dict) else str(error)


def _active(window):
    import su2_results
    if not su2_results.active(window):
        raise ValueError('Open a mesh in the current project first.')


def _stored(op_id, kwargs):
    """A command takes field values in the units of the legend. The surface keeps the stored numbers."""
    key = {'create': 'params', 'validate': 'params', 'set': 'params_patch'}.get(op_id.removeprefix(PREFIX))
    if not key or not isinstance(kwargs.get(key), dict):
        return kwargs
    found = sc._store().findScaffold(kwargs['id']) if kwargs.get('id') else None
    kind = sc._kind_of(found) if found is not None else kwargs.get('kind')
    return dict(kwargs, **{key: surface_units.params(kind, kwargs[key], found, stored=True)})


def _route(window, op):
    def invoke(**kwargs):
        _active(window)
        if op.id in (PREFIX + 'remove','results.cell_selections.remove') and (kwargs.get('policy', 'refuse') != 'refuse'
                                           or not kwargs.get('if_match')):
            raise ValueError('Supply the current surface etag as if_match. Removal refuses references.')
        response = execute(op.id, _stored(op.id, kwargs))
        if not response['ok']:
            raise ValueError(message_of(response['error']))
        return surface_units.results(response['result'])

    params = [Parameter(p.name, Parameter.KEYWORD_ONLY,
        default=Parameter.empty if p.required else p.default) for p in op.params]
    if op.destructive:
        params.append(Parameter('confirm', Parameter.KEYWORD_ONLY, default=False))
    invoke._su2_provider_id = op.id
    invoke.__signature__ = Signature(params)
    return invoke


def _context(window, time, region):
    _active(window)
    if getattr(window, 'su2_solution', None) is None:
        if time not in ('current', 'latest'):
            raise ValueError('The mesh has no recorded solution times.')
        stamp, blocks = None, window.su2_blocks
    else:
        mode = time if time in ('current','latest') else 'time'
        stamp, blocks = quantity_times.frames(window, dict(timeMode=mode, timeValue=time))[0]
    name = quantity_times.region(window, dict(region=region))
    if name not in blocks:
        raise ValueError(f'Zone {name} is unavailable at {stamp} s.')
    return stamp, name, blocks


def _ref(field):
    if isinstance(field, str):
        return sc.FieldRef(field)
    if isinstance(field, dict) and set(field) <= {'name','component'} and 'name' in field:
        return sc.FieldRef(**field)
    raise ValueError('Specify each field by name, with an optional component.')


def _saved(id, region):
    if not isinstance(id, str) or not id or not isinstance(region, str):
        raise ValueError('Provide a saved surface ID and a valid zone name.')
    found = sc._store().findScaffold(id)
    if found is None:
        raise ValueError('Unknown surface.')
    surface = sc._typed_copy(found)
    from su2flow_ui.base.selection import derived_op
    if derived_op.isCellSelection(surface):
        zone = derived_op.definitionOf(surface).region
        if region and zone and zone != region:
            raise ValueError('Select the saved cell selection zone.')
        return surface, 'cellSelection', [zone] if zone else []
    try:
        kind = sc._kind_of(surface)
    except ResultsApiError as exc:
        raise ValueError(str(exc)) from exc
    owners = []
    if kind == 'boundary':
        from su2flow_ui.coredb.boundary_db import BoundaryDB
        owners = list(dict.fromkeys(BoundaryDB.getBoundaryRegion(b) for b in surface.boundaries))
        if region and owners != [region]:
            raise ValueError('Select a boundary group belonging to the requested zone.')
    return surface, kind, owners


def _selection(window, region, owners, kind, record):
    from .desktop_wall_surfaces import markers, region_for
    if region or owners or getattr(window, 'su2_solution', None) is not None:
        return region or (owners[0] if owners else '')
    return region_for(window.su2_blocks, '', kind, markers(record, kind))


async def export_surface(window, id, format='csv', region='', time='current'):
    """Use the Surface Editor writers without granting filesystem access."""
    import base64
    import hashlib
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from zipfile import ZipFile, ZIP_DEFLATED
    from su2flow_ui.base.render import surface_export as sx
    from .desktop_surface_actions import _export_data, _frames, _mesh
    from .selection_worker import to_file

    _active(window)
    if not isinstance(format, str) or format not in sx.FORMATS:
        raise ValueError('Choose csv, vtk, legacy, stl or ensight.')
    surface, kind, owners = _saved(id, region)
    selected = _selection(window, region, owners, kind, surface)
    if time == 'all':
        zone = quantity_times.region(window, dict(region=selected))
        frames = _frames(window, True, None)
    else:
        stamp, zone, blocks = _context(window, time, selected)
        frames = [(stamp, blocks)]
    build = getattr(surface, 'getExportDataSet', None) or surface.getDataSet
    members = []

    def put(data, stamp, root, archive):
        path = root / ('surface' + sx.defaultExtension(format, data))
        if time == 'all':
            path = sx.seriesPath(path, stamp)
        with ZipFile(archive, 'a', compression=ZIP_DEFLATED) as output:
            for file in sx.writeDataSet(surface_units.export_data(_export_data(data, format), format, zone), path, format, stamp):
                if file.parent != root or file.name in members or file == archive:
                    raise ValueError('Unexpected surface export member.')
                output.write(file, file.name)
                members.append(file.name)

    def encoded(archive):
        raw = archive.read_bytes()
        return dict(files=members, size=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                    data=base64.b64encode(raw).decode('ascii'))
    with TemporaryDirectory(prefix='su2flow-surface-') as folder:
        root = Path(folder)
        archive = root / 'export.zip'
        for stamp, frame in frames:
            data = await build(_mesh(frame, zone, kind, surface))
            await to_file(put, data, stamp, root, archive)
        if archive.stat().st_size > 64 * 1024**2:
            raise ValueError('Surface archive exceeds 64 MiB. Export one frame or use the desktop file chooser.')
        return await asyncio.to_thread(encoded, archive)


def _rows(values, step=20000):
    """``values`` as plain numbers, in parts: one call for a large surface holds the window. A row is a tuple,
    which Python's memory collector soon leaves alone. A million lists cost it 0.4 s each time."""
    from core.mesh_faces import job
    result = []
    for start in range(0, len(values), step):
        job().checkpoint()
        rows = values[start:start+step].tolist()
        result += map(tuple, rows) if values.ndim > 1 else rows
        if len(values) > step:
            time.sleep(.001)        # the window draws in between
    return result


def _numbers(ds, refs):
    """Everything ``sample`` reports about the geometry. Runs on the worker."""
    from core.mesh_faces import job
    mask = ds.GetPointData().GetArray('vtkValidPointMask')
    points, cells = ds.GetNumberOfPoints(), ds.GetNumberOfCells()
    if mask is not None and (mask.GetNumberOfComponents() != 1 or mask.GetNumberOfTuples() != points):
        raise ValueError('The point validity mask does not match the sampled geometry.')
    inside = sc._np(mask).reshape(-1) if mask is not None else None
    if inside is not None and not ((inside == 0) | (inside == 1)).all():
        raise ValueError('Invalid point validity mask values.')
    valid = int(np.count_nonzero(inside)) if inside is not None else None
    empty = not points or not cells or valid == 0
    area, length = sc._measure(ds)
    job().checkpoint()
    normals = sc._cell_normals(ds)
    values = []
    for ref in refs:
        try:
            association, data = ('none', np.zeros(0)) if empty else sc._field_values(ds, ref)
        except ResultsApiError as exc:
            raise ValueError(str(exc)) from exc
        if association == 'point' and len(data) != points:
            raise ValueError('The sampled point field does not match the geometry.')
        samples = _rows(data)
        if association == 'point' and mask is not None and valid < points:
            inside = inside.astype(bool, copy=False)
            for index in np.flatnonzero(~inside):
                samples[index] = None
            data = data[inside]
        if blank(ref.name):
            samples = [None if value is None or value != value else value for value in samples]
        elif not np.isfinite(data).all():
            raise ValueError(f'{ref.name} contains non-finite samples.')
        values.append(dict(field=ref.to_json(), association=association, values=samples, dimensions=None))
    return dict(empty=empty, valid=valid, area=area, length=length, values=values, points=_rows(sc._points_of(ds)),
                mask=_rows(sc._np(mask).astype(bool)) if mask is not None else None,
                normals=_rows(normals) if normals is not None else None)


async def sample(window, id, time='latest', region='', fields=()):
    import su2_results
    _active(window)
    if not isinstance(fields, (tuple, list)):
        raise ValueError('Provide a list of fields.')
    try:
        refs = [_ref(field) for field in fields]
    except ResultsApiError as exc:
        raise ValueError(str(exc)) from exc
    surface, kind, owners = _saved(id, region)
    stamp, name, blocks = _context(window, time, _selection(window, region, owners, kind, surface))
    if len(owners) > 1:
        name = None
    block = su2_results.Snapshot(blocks if kind == 'boundary' else {name:blocks[name]}).GetOutput()
    from .volume_service import work
    if kind in ('isoSurface','isoClip'):
        grid = block.GetBlock(0)
        bounds = await work(window, _iso_range, surface, grid, current=time == 'current')
        if bounds is None:
            raise ValueError('Load a solution with the selected iso field before sampling.')
    sc._ensure_vtk_controller()
    ds = await surface.getDataSet(block)
    if ds is None:
        raise ValueError('The surface produced no geometry.')
    found = await work(window, _numbers, ds, refs, current=time == 'current')
    for ref, row in zip(refs, found['values']):
        factor, row['unit'] = surface_units.of(ref.name, name)
        if factor != 1.0:
            row['values'] = [None if v is None else v * factor if isinstance(v, (int, float)) else [c * factor for c in v]
                             for v in row['values']]
    points, cells, empty, valid = ds.GetNumberOfPoints(), ds.GetNumberOfCells(), found['empty'], found['valid']
    reason = ''
    if empty:
        if kind in ('isoSurface','isoClip'):
            low, high = bounds
            if kind == 'isoClip':
                outside = float(surface.minValue)>high or float(surface.maxValue)<low
            else:
                outside = all(v<low or v>high for v in surface._getValues())
            reason = 'value_outside_range' if outside else 'no_cells_selected'
        else:
            if kind == 'surfaceThreshold':
                reason = 'no_cells_selected'
            elif kind == 'resample':
                box = tuple(x for pair in zip(surface.param('bmin'),surface.param('bmax')) for x in pair)
                domain = blocks[name]['internalMesh'].dataSet.GetBounds()
                reason = ('outside_domain' if surface.param('bounded') and sc._boxes_disjoint(box,domain)
                          else 'no_cells_selected')
            elif kind == 'slices':
                from .desktop_wall_surfaces import empty_planes
                reason = empty_planes(surface, blocks[name]['internalMesh'].dataSet)
            else:
                reason = await sc._empty_reason(surface,kind,block,valid)
    is_poly = ds.IsA('vtkPolyData')
    return dict(scaffold_id=str(surface.uuid), kind=kind, time=stamp,
                time_value=float(stamp) if stamp is not None else None, source='SU2', region=name,
                **(dict(regions=owners) if len(owners) > 1 else {}),
                n_points=points, n_cells=cells, n_polys=ds.GetNumberOfPolys() if is_poly else 0,
                n_lines=ds.GetNumberOfLines() if is_poly else 0, n_verts=ds.GetNumberOfVerts() if is_poly else 0,
                points=found['points'], valid_points=valid, valid_mask=found['mask'],
                bounds=ds.GetBounds() if points else None, normals=found['normals'],
                area=found['area'], length=found['length'], fields=found['values'], empty=empty, reason=reason)


def _iso_range(surface, grid):
    """Range of the loaded SU2 point field the iso surface reads, or None.

    FoamFlow 1.1.7 made its own helper an asynchronous request on a held volume. The
    SU2 snapshot is already in this window, so its array is read directly.
    """
    array = grid.GetPointData().GetArray(sc._solver_name(surface.field))
    if array is None:
        return None
    values = np.asarray(sc._np(array), dtype=float)
    if values.ndim == 2:
        component = surface.fieldComponent.name
        values = (np.linalg.norm(values[:, :3], axis=1) if component == 'MAGNITUDE'
                  else values[:, 'XYZ'.index(component)])
    if not values.size:
        return None
    return float(values.min()), float(values.max())


def _face_values(poly, field, ids):
    """Average components to the face before taking a vector magnitude."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    array = poly.GetCellData().GetArray(field)
    if array is not None and array.GetNumberOfTuples() == poly.GetNumberOfCells():
        values = vtk_to_numpy(array)[ids].astype(float)
    else:
        array = poly.GetPointData().GetArray(field)
        if array is None or array.GetNumberOfTuples() != poly.GetNumberOfPoints():
            raise ValueError(f'No complete field {field} on this boundary.')
        raw = vtk_to_numpy(array).astype(float)
        values = []
        for index in ids:
            cell = poly.GetCell(int(index))
            values.append(raw[[cell.GetPointId(i) for i in range(cell.GetNumberOfPoints())]].mean(axis=0))
        values = np.asarray(values)
    if values.ndim == 2:
        if values.shape[1] not in (2,3):
            raise ValueError('Choose a scalar or vector boundary field.')
        values = np.linalg.norm(values, axis=1)
    if not np.isfinite(values).all():
        raise ValueError('Non-finite boundary data cannot identify a face.')
    return values


def _nearest(grid, point):
    """Index of the one nearest point, or None when others are equally near. Building a locator holds the window."""
    xyz, best = sc._np(grid.GetPoints().GetData()), []
    for start in range(0, len(xyz), 200000):
        part = ((xyz[start:start+200000].astype(float)-point)**2).sum(axis=1)
        first = np.argpartition(part, min(1, len(part)-1))[:2]
        best += [(float(part[i]), start+int(i)) for i in first]
    best.sort()
    if not np.isfinite([d for d, _ in best]).all() or len(best) > 1 and best[1][0] <= best[0][0]*(1+1e-9)+1e-300:
        return None
    return best[0][1]


def snap(window, point, target='cell_centre', region='', time='latest',
         patch='', which='nearest', field=''):
    from vtkmodules.vtkFiltersCore import vtkCellCenters
    from vtkmodules.vtkCommonDataModel import vtkPointLocator
    stamp, name, blocks = _context(window, time, region)
    if not isinstance(point, (list,tuple)) or any(type(v) not in (float,int) for v in point):
        raise ValueError('Enter three numeric coordinates.')
    try:
        p = sc.vec3(point)
    except ResultsApiError as exc:
        raise ValueError(str(exc)) from exc
    data = blocks[name]
    if (not isinstance(patch,str) or not isinstance(field,str)
            or which not in ('nearest','min','max')):
        raise ValueError('Specify a boundary name, nearest, min or max and a field name where needed.')
    if target != 'patch_face' and (patch or field or which != 'nearest'):
        raise ValueError('Boundary and field options require patch_face.')
    if target == 'patch_face':
        if patch and patch not in data['boundary']:
            raise ValueError(f'No boundary {patch} in the selected zone.')
        if which != 'nearest' and (not field or not patch):
            raise ValueError('Select a boundary and field for a face minimum or maximum.')
        if which == 'nearest' and field:
            raise ValueError('A field is only used with min or max.')
        best = None
        markers = data['boundary']
        if patch:
            markers = {patch: markers[patch]}
        for patch, actor in markers.items():
            poly = actor.dataSet
            if poly.GetNumberOfLines() and not poly.GetNumberOfPolys():
                centres, ids = [], []
                for i in range(poly.GetNumberOfCells()):
                    cell = poly.GetCell(i)
                    if cell.GetNumberOfPoints() == 2:
                        a, b = (np.asarray(poly.GetPoint(cell.GetPointId(j))) for j in (0,1))
                        if np.any(a != b):
                            ids.append(i)
                            centres.append((a+b)/2)
                centres = np.asarray(centres)
            else:
                centres, ids = sc._face_centres(poly)
            if len(centres):
                distances = np.linalg.norm(centres - np.asarray(p), axis=1)
                if which == 'nearest':
                    k = int(np.argmin(distances))
                else:
                    values = _face_values(poly, field, ids)
                    k = int(np.argmin(values) if which == 'min' else np.argmax(values))
                if best is None or distances[k] < best.distance:
                    best = sc.SnapResult(tuple(centres[k]), target, int(ids[k]), float(distances[k]), patch, stamp)
        if best is None:
            raise ValueError('No boundary faces available.')
        return best.to_json()
    grid = data['internalMesh'].dataSet
    if target == 'cell_centre':
        centres = vtkCellCenters()
        centres.SetInputData(grid)
        centres.Update()
        grid = centres.GetOutput()
    elif target != 'node':
        raise ValueError('Choose node, cell_centre or patch_face.')
    if not grid.GetNumberOfPoints():
        raise ValueError('No mesh points available.')
    index = _nearest(grid, p)
    if index is None:       # equally near points: the locator decides, as before
        locator = vtkPointLocator()
        locator.SetDataSet(grid)
        locator.BuildLocator()
        index = locator.FindClosestPoint(p)
    if index < 0:
        raise ValueError('No mesh point found.')
    q = grid.GetPoint(index)
    return sc.SnapResult(q, target, index, math.dist(p,q), '', stamp).to_json()


def commands(window):
    registry = default_registry()
    routes = {PREFIX+k: _route(window, registry.operation(PREFIX+k)) for k in OPERATIONS}
    from functools import partial
    routes[PREFIX+'export'] = partial(export_surface, window)
    routes[PREFIX+'sample'] = lambda id, time='latest', region='', fields=(): sample(window,id,time,region,fields)
    from .volume_service import work
    routes[PREFIX+'snap_point'] = lambda point, target='cell_centre', region='', time='latest', patch='', which='nearest', field='': work(
        window, snap, window, point, target, region, time, patch, which, field, current=time == 'current')
    return routes
