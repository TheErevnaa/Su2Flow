"""Surface Editor vector tracing and structured resampling for imported SU2 frames."""
from functools import wraps
import math

STREAM = 'streamline'
GRID = 'resample'
DIRECTIONS = ('both','forward','backward')
PARAMS = {
    STREAM: (('sources','strings',None), ('field','text',None), ('direction','enum',None),
             ('maxLength','float',0), ('maxSeeds','int',1)),
    GRID: (('dims','int3',None), ('bounded','bool',None),
           ('bmin','vec3',None), ('bmax','vec3',None)),
}


def finite(v):
    return type(v) in (int,float) and math.isfinite(v)


def vectors():
    from .surface_fields import available
    from su2flow_ui.base.constants import FieldType
    return [f for f in available() or () if f.type == FieldType.VECTOR]


def check_stream(params):
    if params.get('direction') not in DIRECTIONS:
        raise ValueError('Choose forward, backward or both.')
    length = params.get('maxLength')
    if not finite(length) or length < 0:
        raise ValueError('Enter a nonnegative length in metres, or zero for automatic.')
    count = params.get('maxSeeds')
    if type(count) is not int or not 1 <= count <= 1000000:
        raise ValueError('Enter a whole seed limit from 1 to 1000000.')


def public(params):
    from .desktop_threshold import public as convert
    return dict(params, field=convert(params)['field'])


def stored(params):
    check_stream(params)
    chosen = next((f for f in vectors() if f.name == params.get('field')), None)
    if chosen is None:
        raise ValueError('Choose an available SU2 vector field in the selected region.')
    return dict(params, field=dict(category=chosen.category.value, codeName=chosen.codeName))


def refresh(editor, record=None):
    from PySide6.QtCore import QSignalBlocker
    combo = editor.edit('vfield')
    if record is not None:
        name = public(record.paramDict()).get('field')
    else:
        field = combo.currentData()
        name = field.name if field else getattr(combo, '_su2_missing', None)
    with QSignalBlocker(combo):
        combo.clear()
        for field in vectors():
            combo.addItem(field.name,field)
        index = combo.findText(name or 'Velocity')
        combo._su2_missing = None
        if name and index < 0:
            combo._su2_missing = name
            combo.addItem(name+' (unavailable)',None)
            index = combo.count()-1
        combo.setCurrentIndex(index)


def stream_params(seeds, params):
    """Plain parameters of the ``su2.stream`` operation for a seed surface."""
    from .desktop_threshold import decode
    from .volume_service_ops import seed_points
    check_stream(params)
    return dict(field=decode(params.get('field')).name, seeds=seed_points(seeds), direction=params['direction'],
                maxLength=params['maxLength'], maxSeeds=params['maxSeeds'])


def trace(mesh, seeds, params):
    from .volume_service_ops import stream
    p = stream_params(seeds, params)
    return stream(mesh, p['seeds'], p['field'], p['direction'], p['maxLength'], p['maxSeeds'])


def limit_paths(lines, maximum):
    from .volume_service_paths import limit_paths as limit
    return limit(lines, maximum)


def active_grid():
    from su2flow_ui.app import app
    import su2_results
    window = app.window
    if not su2_results.active(window):
        return None
    return dimension_reference(window.su2_blocks, su2_results.region(window))


def dimension_reference(blocks, selected):
    """Read only the Z constraint. Sampling always requires an actual region."""
    if selected in blocks:
        return blocks[selected]['internalMesh'].dataSet
    grids = [block['internalMesh'].dataSet for block in blocks.values()]
    if grids and all(planar(grid) for grid in grids):
        if len({grid.GetBounds()[4] for grid in grids}) == 1:
            return grids[0]
    return None


def planar(mesh):
    return mesh is not None and mesh.GetBounds()[4] == mesh.GetBounds()[5]


def check_grid(params, mesh):
    dims = params.get('dims')
    flat = planar(mesh)
    if (not isinstance(dims, (list,tuple)) or len(dims)!=3 or any(type(d) is not int for d in dims)
            or min(dims[:2]) < 2 or (dims[2]!=1 if flat else dims[2]<2)):
        raise ValueError('Use at least 2 points for X and Y and exactly 1 for planar Z.'
                         if flat else 'Enter three whole grid dimensions of at least 2.')
    if math.prod(dims) > 50000000:
        raise ValueError('The grid exceeds 50 million points.')
    if type(params.get('bounded')) is not bool:
        raise ValueError('Bounded must be true or false.')
    lo,hi = params.get('bmin'),params.get('bmax')
    for end in (lo,hi):
        if not isinstance(end,(list,tuple)) or len(end)!=3 or not all(map(finite,end)):
            raise ValueError('Enter three finite numbers for each box corner.')
    if params['bounded']:
        if any(lo[i]>=hi[i] for i in range(2 if flat else 3)):
            raise ValueError('Box min must be below Box max on each sampled axis.')
        if flat and not lo[2] == hi[2] == mesh.GetBounds()[4]:
            raise ValueError('Set both Z limits to the mesh plane.')


def sample_grid(mesh, params):
    from su2flow_ui.base.render import surface_ops
    check_grid(params,mesh)
    bounds = mesh.GetBounds()
    if params['bounded']:
        bounds = tuple(v for pair in zip(params['bmin'],params['bmax']) for v in pair)
    if not planar(mesh):
        return surface_ops.resampleToGrid(mesh,params['dims'],bounds if params['bounded'] else None)
    from vtkmodules.vtkCommonDataModel import vtkImageData
    from vtkmodules.vtkFiltersCore import vtkResampleWithDataSet
    image = vtkImageData()
    nx,ny,nz = params['dims']
    image.SetDimensions(nx,ny,nz)
    image.SetOrigin(*bounds[::2])
    image.SetSpacing((bounds[1]-bounds[0])/(nx-1),(bounds[3]-bounds[2])/(ny-1),1.)
    probe = vtkResampleWithDataSet()
    probe.SetInputData(image)
    probe.SetSourceData(mesh)
    probe.Update()
    return probe.GetOutput()


def install_grid(cls):
    from su2flow_ui.app import app
    from .desktop_volume import volume_block
    from su2flow_core.mesh_blocks import collectInternalMesh
    from su2flow_core.vtk_threads import vtk_run_in_thread
    import su2_results
    original = cls.getExportDataSet
    errors = cls.errors

    @wraps(original)
    async def export(record, block):
        if record.operation != GRID or not su2_results.active(app.window):
            return await original(record,block)
        mesh = await collectInternalMesh(volume_block(app.window, block))
        return await vtk_run_in_thread(sample_grid,mesh,record.paramDict())

    @wraps(errors)
    def validate(record):
        if record.operation != GRID or not planar(active_grid()):
            return errors(record)
        try:
            check_grid(record.paramDict(),active_grid())
        except (ValueError,OverflowError) as exc:
            return [str(exc)]
        if record.sourceUuids():
            return ['A voxel grid cannot have parent surfaces.']
        return []

    cls.errors = validate
    cls.getExportDataSet = export
