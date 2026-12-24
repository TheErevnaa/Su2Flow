"""SU2 wall geometry and API bindings for the original derived Surface Editor tools."""
from dataclasses import replace
from functools import wraps
import json
import math
from . import desktop_threshold as threshold, desktop_flow_grid as flow

WALLS = ('wallOffset', 'wallLayer')


CUTS = ('slices', 'implicit')
LINKED = ('merge', 'surfaceSlice', threshold.KIND, flow.STREAM)
DERIVED = WALLS + CUTS + LINKED + (flow.GRID,)
LINK_PARAMS = {
    threshold.KIND: (('sources','strings',None), ('field','text',None),
                     ('component','enum',None), ('lo','float',None), ('hi','float',None)),
    'merge': (('sources','strings',None),),
    'surfaceSlice': (('sources','strings',None), ('origin','vec3',None),
                     ('normal','vec3',None), ('count','int',1), ('spacing','float',None)),
}

CUT_PARAMS = {
    'slices': (('origin','vec3',None), ('normal','vec3',None), ('count','int',1),
               ('mode','enum',None), ('start','float',None), ('end','float',None),
               ('spacing','float',None)),
    'implicit': (('shape','enum',None), ('centre','vec3',None), ('axis','vec3',None),
                 ('radius','float',None), ('angle','float',None)),
}
CHOICES = {(flow.STREAM,'direction'): flow.DIRECTIONS,
           (threshold.KIND,'component'): tuple(threshold.COMPONENTS),
           ('slices','mode'): ('auto','range','spacing'),
           ('implicit','shape'): ('cylinder','cone')}


def check_cut(kind, params):
    def finite(v):
        return type(v) in (int,float) and math.isfinite(v)

    for key, typ, _ in CUT_PARAMS[kind]:
        if key not in params:
            raise ValueError(f'Missing {key} for {kind}.')
        value = params[key]
        if typ == 'vec3':
            if not isinstance(value, (tuple,list)) or len(value) != 3 or not all(map(finite,value)):
                raise ValueError(f'{key} needs three finite numbers.')
            if key in ('normal','axis') and max(map(abs,value)) < 1e-30:
                raise ValueError(f'{key} must not be zero.')
        elif typ == 'enum' and value not in CHOICES[kind,key]:
            raise ValueError(f'Choose {key} from {CHOICES[kind,key]}.')
        elif typ == 'int' and (type(value) is not int or not 1 <= value <= 1000000):
            raise ValueError('Enter a whole plane count from 1 to 1000000.')
        elif typ == 'float' and not finite(value):
            raise ValueError(f'{key} must be a finite number.')
    if kind == 'slices':
        if params['count'] > 1:
            if params['mode'] == 'spacing' and params['spacing'] == 0:
                raise ValueError('Enter nonzero spacing for multiple planes.')
            if params['mode'] == 'range' and params['start'] == params['end']:
                raise ValueError('Choose distinct endpoints for multiple planes.')
    elif params['shape'] == 'cone':
        if not 0 < params['angle'] < 90:
            raise ValueError('Enter a half-angle between 0 and 90 degrees.')
    elif params['radius'] <= 0:
        raise ValueError('Enter a positive radius.')


def empty_planes(record, mesh):
    from su2flow_ui.base.render.surface_ops import boundsAlong, parallelOffsets
    p = record.param
    if mesh.GetNumberOfCells() and p('mode') in ('range', 'spacing'):
        lo, hi = boundsAlong(mesh.GetBounds(), p('origin'), p('normal'))
        offsets = parallelOffsets(p('count'), p('mode'), p('start'), p('end'), p('spacing'))
        if all(v < lo or v > hi for v in offsets):
            return 'outside_domain'
    return 'unexplained_empty'


def check_links(kind, current, sources, params, lookup):
    if (not isinstance(sources, list)
            or any(not isinstance(key,str) or not key for key in sources)):
        raise ValueError('Choose saved surface IDs as an ordered list.')
    if len(set(sources)) != len(sources):
        raise ValueError('Choose each parent only once.')
    if kind == 'merge':
        if len(sources) < 2:
            raise ValueError('Choose at least two surfaces to merge.')
    else:
        if len(sources) != 1:
            raise ValueError('Choose one parent surface.')
        if kind == threshold.KIND:
            threshold.bounds(params)
        elif kind == flow.STREAM:
            flow.check_stream(params)
        else:
            check_cut('slices', dict(params, mode='spacing', start=0, end=1))

    # Traverse each branch once. A shared ancestor is legal across branches.
    active, done = {str(current)}, set()
    stack = [(key, False) for key in sources]
    while stack:
        key, leave = stack.pop()
        if leave:
            active.remove(key)
            done.add(key)
        elif key in active:
            raise ValueError('A surface cannot depend on itself through its parents.')
        elif key not in done:
            parent = lookup(key)
            if parent is None or str(parent.uuid) != key:
                raise ValueError('Choose an existing surface by its exact ID.')
            active.add(key)
            stack.append((key, True))
            if hasattr(parent, 'sourceUuids'):
                stack.extend((child, False) for child in parent.sourceUuids())


def check_inputs(kind, params, regions):
    patches = params.get('patches')
    if (not isinstance(patches, list) or not patches
            or any(not isinstance(m, str) or not m.strip() for m in patches)):
        raise ValueError('Choose at least one named wall.')
    if len(set(patches)) != len(patches):
        raise ValueError('Choose each wall only once.')
    if not any(set(patches).issubset(names) for names in regions):
        raise ValueError('Choose exact walls available together in one SU2 zone.')
    if kind == 'wallLayer':
        layers = params.get('layers')
        if type(layers) is not int or not 1 <= layers <= 1000000:
            raise ValueError('Enter a whole layer count from 1 to 1000000.')
    else:
        distance = params.get('distance')
        if type(distance) not in (int, float) or not math.isfinite(distance) or distance <= 0:
            raise ValueError('Enter a positive finite distance in metres.')


def _strip(edges, depth):
    """The classic distance filter needs triangles. At z=0 a vertical strip
    has exactly the same nearest distance as its original SU2 line segment.
    """
    import numpy as np
    from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray, vtk_to_numpy
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData

    # vtkLinearExtrusionFilter rounds the input marker coordinates to float32.
    # Preserve the source ordinates for both geometry and interpolated fields.
    xyz = vtk_to_numpy(edges.GetPoints().GetData()).astype(np.float64)
    lines = edges.GetLines()
    if not (np.diff(vtk_to_numpy(lines.GetOffsetsArray())) == 2).all():
        raise ValueError('Expected boundary segments with two endpoints.')
    a, b = vtk_to_numpy(lines.GetConnectivityArray()).astype(np.int64).reshape(-1, 2).T
    n = len(xyz)
    strips = np.column_stack((a, b, b + n, a + n))
    points = vtkPoints()
    points.SetData(numpy_to_vtk(np.vstack((xyz - [0,0,depth], xyz + [0,0,depth])), deep=True))
    cells = vtkCellArray()
    cells.SetData(4, numpy_to_vtkIdTypeArray(strips.ravel(), deep=True))
    poly = vtkPolyData()
    poly.SetPoints(points)
    poly.SetPolys(cells)
    return poly


def region_for(blocks, selected, kind, names):
    """A mesh-only multizone project has no selected solution region yet."""
    if selected in blocks or kind not in WALLS + ('curve',) or not names:
        return selected
    candidates = [r for r, b in blocks.items() if set(names).issubset(b['boundary'])]
    if len(candidates) != 1:
        raise ValueError('Choose one SU2 zone containing all selected boundaries.')
    return candidates[0]


def markers(record, kind):
    if kind in WALLS:
        return record.param('patches')
    if kind == 'curve' and record.method == 'edge':
        return [record.patch.strip()]
    return []


def layer_mask(mesh, zones, names, walls, layers):
    """Seed with SU2 indices. Even very thin, distinct layers stay separate."""
    import numpy as np
    from vtkmodules.util.numpy_support import vtk_to_numpy

    xyz = vtk_to_numpy(mesh.GetPoints().GetData())
    matches = set()
    for zone in zones:
        if len(xyz) != zone.npoints or mesh.GetNumberOfCells() != zone.nelements:
            continue
        patches = {m.name:m for m in zone.markers}
        if not all(n in patches for n in names):
            continue
        seed = set()
        for key, wall in zip(names, walls, strict=True):
            indices = sorted({i for cell in patches[key].cells for i in cell[1:]})
            if wall.GetNumberOfPoints() != len(indices):
                break
            points = vtk_to_numpy(wall.GetPoints().GetData())
            if not np.array_equal(xyz[indices], points):
                break
            seed.update(indices)
        else:
            matches.add(tuple(sorted(seed)))
    if len(matches) != 1:
        raise ValueError('The SU2 wall point IDs do not match this mesh. Reload the matching zone.')
    marked = np.zeros(len(xyz), dtype=bool)
    marked[list(matches.pop())] = True
    cells = mesh.GetCells()
    offsets = vtk_to_numpy(cells.GetOffsetsArray())
    vertices = vtk_to_numpy(cells.GetConnectivityArray())
    counts = np.diff(offsets)
    if not len(counts) or np.any(counts <= 0):
        raise ValueError('The SU2 wall layer requires nonempty mesh cells.')
    selected = np.zeros(len(counts), dtype=bool)
    for _ in range(layers):
        reached = np.logical_or.reduceat(marked[vertices], offsets[:-1])
        new = reached & ~selected
        if not new.any():
            break
        selected |= new
        marked[vertices[np.repeat(new, counts)]] = True
    return selected


def _compute(record, block, zones):
    from su2flow_ui.base.render import surface_ops as ops
    from .desktop_mesh_graphic import _children
    root = _children(block)
    regions = [root] if 'internalMesh' in root else [_children(b) for b in root.values()]
    names = record.param('patches')
    candidates = []
    for zone in regions:
        patches = _children(zone.get('boundary'))
        if all(n in patches for n in names):
            candidates.append((zone['internalMesh'], [patches[n] for n in names]))
    if len(candidates) != 1:
        raise ValueError('Select one SU2 zone containing every chosen wall.')
    mesh, walls = candidates[0]
    if any(w is None or not w.GetNumberOfCells() for w in walls):
        raise ValueError('One of the selected walls is empty.')
    if record.operation == 'wallOffset':
        walls = [_strip(w, mesh.GetLength()) if w.GetNumberOfLines() == w.GetNumberOfCells()
                 else w for w in walls]
        return ops.offsetFromWalls(mesh, walls, record.param('distance'))
    from su2flow_ui.base.scaffold.region_scaffold import RegionScaffold
    mask = layer_mask(mesh, zones, names, walls, record.param('layers'))
    return RegionScaffold._surfaceOfCells(mesh, mask)


def refresh(editor, mapping=None):
    from PySide6.QtCore import QSignalBlocker, Qt
    from su2flow_ui.view.results.workspace import surface_editor_derived as derived
    from su2flow_ui.app import app
    import su2_results

    listing = editor.edit('walls')
    selected = [mapping.get(n, n) if mapping else n for n in derived._checkedNames(listing)]
    blocks = app.window.su2_blocks
    active = blocks.get(su2_results.region(app.window))
    zones = [active] if active is not None else blocks.values()
    names = list(dict.fromkeys(k for zone in zones for k in zone['boundary']))
    with QSignalBlocker(listing):
        listing.clear()
        for n in selected:
            if n not in names:
                item = derived._addCheckItem(listing, n)
                item.setText(f'{n} (unavailable)')
                item.setCheckState(Qt.CheckState.Checked)
        for n in names:
            item = derived._addCheckItem(listing, n)
            if n in selected:
                item.setCheckState(Qt.CheckState.Checked)


def install():
    from su2flow_ui.app import app
    from su2flow_ui.base.scaffold.derived_scaffold import DerivedScaffold, newDerivedScaffold, OPERATIONS, DEFAULTS
    from su2flow_ui.services.results_api import scaffolds as sc
    from su2flow_core.vtk_threads import vtk_run_in_thread
    from .desktop_volume import volume_block
    import su2_results
    previous = DerivedScaffold.getDataSet
    if getattr(previous, 'su2_walls', False):
        return

    flow.install_grid(DerivedScaffold)

    @wraps(previous)
    async def data(record, block):
        if record.operation == flow.GRID and su2_results.active(app.window):
            from su2flow_ui.base.render.surface_ops import gridSurface
            grid = await record.getExportDataSet(block)
            return await vtk_run_in_thread(gridSurface,grid)
        if record.operation == flow.STREAM and su2_results.active(app.window):
            from .volume_service import on_block
            errors = record.errors()
            if errors:
                raise ValueError(errors[0])
            seeds, = await record._sourceDataSets(block)
            params = flow.stream_params(seeds, record.paramDict())
            return (await on_block(app.window, block, 'su2.stream', params)).value
        if record.operation == threshold.KIND and su2_results.active(app.window):
            errors = record.errors()
            if errors:
                raise ValueError(errors[0])
            parents = await record._sourceDataSets(block)
            return await vtk_run_in_thread(threshold.cut, parents[0], record.paramDict())
        if record.operation not in WALLS or not su2_results.active(app.window):
            return await previous(record, block)
        check_inputs(record.operation, record.paramDict(),
                     [v['boundary'] for v in app.window.su2_blocks.values()])
        return await vtk_run_in_thread(_compute, record, volume_block(app.window, block), app.window.su2_geometry[1].zones)

    data.su2_walls = True
    DerivedScaffold.getDataSet = data

    # Reuse the original transactions, revision checks, references and notifications.
    api = sc.ScaffoldsAPI
    original_kind, original_new, original_params = sc._kind_of, sc.newScaffold, sc._from_store
    draft, listing, kinds = api._draft, api.list, api.kinds

    def derived(record):
        return isinstance(record, DerivedScaffold) and record.operation in DERIVED

    sc.KINDS = (*sc.KINDS, *DERIVED)
    sc.SURFACE_NEW_MENU = (*sc.SURFACE_NEW_MENU, ('Walls', tuple((OPERATIONS[k][0], k) for k in WALLS)),
                           ('Cuts', tuple((OPERATIONS[k][0], k) for k in CUTS)),
                           ('Derived', tuple((OPERATIONS[k][0], k) for k in LINKED + (flow.GRID,))))
    choices = sc._enum_choices

    def enums(kind, name):
        if (kind, name) in CHOICES:
            return CHOICES[kind, name]
        return choices(kind, name)

    sc._enum_choices = enums
    sc.KIND_PARAMS = {**sc.KIND_PARAMS, **CUT_PARAMS, **LINK_PARAMS, **flow.PARAMS,
        'wallLayer': (('patches','strings',None), ('layers','int',1)),
        'wallOffset': (('patches','strings',None), ('distance','float',None))}
    sc._kind_of = lambda record: record.operation if derived(record) else original_kind(record)

    def new_record(kind):
        if kind not in DERIVED:
            return original_new(kind)
        record = newDerivedScaffold(kind)
        if kind == flow.GRID:
            mesh = flow.active_grid()
            if flow.planar(mesh):
                z = mesh.GetBounds()[4]
                values = dict(record.paramDict(), dims=[20,20,1], bmin=[0,0,z], bmax=[1,1,z])
                record = replace(record, params=json.dumps(values))
        return record

    sc.newScaffold = new_record

    # Duplicate in the surface editor uses its own names for the two functions.
    from su2flow_ui.commands.results_pages import surfaces
    from su2flow_ui.services.results_api import scaffold_kinds
    editor_kind = surfaces.kind_of
    surfaces.kind_of = lambda record: record.operation if derived(record) else editor_kind(record)
    scaffold_kinds.newScaffold = new_record

    def parameters(record):
        if not derived(record):
            return original_params(record)
        values = record.paramDict()
        if record.operation == threshold.KIND:
            values = threshold.public(values)
        elif record.operation == flow.STREAM:
            values = flow.public(values)
        if record.operation in LINKED:
            values['sources'] = record.sourceUuids()
        return values

    sc._from_store = parameters

    @wraps(kinds)
    def describe(self):
        return tuple(replace(spec, gui_owners=('surface_editor',)) if spec.kind in DERIVED else spec
                     for spec in kinds(self))

    @wraps(listing)
    def records(self, kind=None):
        ordinary = listing(self, kind)
        if kind is not None and kind not in DERIVED:
            return ordinary
        return ordinary + tuple(sc._record(s) for s in sc._store().getScaffolds().values()
                                if derived(s) and kind in (None, s.operation))

    @wraps(draft)
    def build(self, kind, base, params, name):
        if kind not in DERIVED:
            return draft(self, kind, base, params, name)
        try:
            if not isinstance(params, dict) or set(params) - {v[0] for v in sc.KIND_PARAMS[kind]}:
                raise ValueError(f'Use only the documented parameters for {kind}.')
            if name is not None and not isinstance(name, str):
                raise ValueError('Enter a surface name.')
            values = {**DEFAULTS[kind], **base.paramDict(), **params}
            if kind == threshold.KIND:
                values = {**threshold.public({**DEFAULTS[kind], **base.paramDict()}), **params}
                values = threshold.stored(values)
            elif kind == flow.STREAM:
                values = flow.stored({**flow.public(base.paramDict()), **params})
            if kind in LINKED:
                ids = values.pop('sources', base.sourceUuids())
                check_links(kind, base.uuid, ids, values, sc._store().findScaffold)
                base = replace(base, sources=' '.join(ids))
            elif kind == flow.GRID:
                flow.check_grid(values,flow.active_grid())
            elif kind in CUTS:
                check_cut(kind, values)
            else:
                check_inputs(kind, values, [v['boundary'] for v in getattr(app.window,'su2_blocks',{}).values()])
            result = replace(base, name=base.name if name is None else name,
                             params=json.dumps(values, allow_nan=False))
        except (ValueError, OverflowError) as exc:
            return None, [sc._err('', 'invalid', str(exc))]
        return result, sc._draft_errors(kind, result, sc._store())

    api.kinds = describe
    api.list = records
    api._draft = build
