"""Publish computed steady SU2 fields only after an explicit desktop action."""
from types import SimpleNamespace
import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy

from . import quantity_collateral as collateral
from .quantity_times import region

PRESSURE = collateral.NAMES['totalPressure']
SHEAR = collateral.NAMES['wallShearStress']
MAGNITUDE = SHEAR + '_Magnitude'


def _published(window):
    blocks = getattr(window, 'su2_blocks', None)
    if not blocks or len(blocks) != 1 or not isinstance(getattr(window, 'su2_solution', None), tuple):
        return {}
    grid = next(iter(blocks.values()))['internalMesh'].dataSet
    return getattr(grid, '_su2_collateral', {})


def persistent_display(window):
    """A saved project embeds the raw volume only. Never request a missing array on reload."""
    key = getattr(window, 'su2_field', None)
    return None if key in _published(window) else key


def _wall_surface(window):
    from vtkmodules.vtkFiltersCore import vtkAppendPolyData
    patches = next(iter(window.su2_blocks.values()))['boundary']
    append = vtkAppendPolyData()
    for name in _published(window)[MAGNITUDE]:
        append.AddInputData(patches[name].dataSet)
    append.Update()
    return append.GetOutput()


def install():
    """Keep FoamFlow's field mapper, lookup table, camera and gallery rendering."""
    import su2_results
    from . import desktop_images
    original_actor = su2_results.scalar_actor
    if getattr(original_actor, 'su2_collateral', False):
        return
    original_items = desktop_images.scalars

    def actor(window, key, cell):
        if not cell and key == MAGNITUDE and key in _published(window):
            mesh = SimpleNamespace(dataSet=_wall_surface(window))
            view = SimpleNamespace(su2_blocks={su2_results.region(window): {'internalMesh': mesh}})
            prop, lut = original_actor(view, key, False)
            prop.GetProperty().SetLineWidth(3)
            return prop, lut
        return original_actor(window, key, cell)

    def items(window):
        out = original_items(window)
        if MAGNITUDE in _published(window) and su2_results.active(window):
            key = 'su2:point:' + MAGNITUDE
            out[key] = desktop_images.images.ImageItem(
                key, MAGNITUDE, 'SU2 wall scalar', 'SU2 viscous walls', field=MAGNITUDE)
        return out

    actor.su2_collateral = True
    su2_results.scalar_actor = actor
    desktop_images.scalars = items


def attach(window, options):
    """Validate all associations and name collisions before changing the live VTK datasets."""
    keys = [k for k in collateral._keys(options) if k in ('totalPressure','wallShearStress')]
    if not keys:
        return []
    fields = collateral.fields(window, dict(options, fields=' '.join(keys)))
    block = window.su2_blocks[region(window, options)]
    grid = block['internalMesh'].dataSet
    points = vtk_to_numpy(grid.GetPoints().GetData())
    published = dict(_published(window))
    changes = []
    new = []
    pressure = fields.get('totalPressure')
    shear = fields.get('wallShearStress')
    if PRESSURE in published:
        pressure = None
    if MAGNITUDE in published:
        shear = None
    if pressure is None and shear is None:
        return []

    def stage(data, name, values):
        if data.GetPointData().HasArray(name):
            raise ValueError(f'Existing {name} field preserved. Cannot replace it with a derived array.')
        array = numpy_to_vtk(np.ascontiguousarray(values), deep=True)
        array.SetName(name)
        changes.append((data, array))

    if pressure is not None:
        stage(grid, PRESSURE, pressure.values)
        published[PRESSURE] = ()
        new.append(PRESSURE)
    if shear is not None:
        if any(grid.GetPointData().HasArray(k) for k in (SHEAR, MAGNITUDE)):
            raise ValueError('An existing wall stress field would conflict with this overlay.')
        indices = np.full(len(points), -1, dtype=np.int64)
        indices[shear.ids] = np.arange(len(shear.ids))
        walls = collateral.wall_markers(window.su2_document.session.case)
        wall_names = []
        wall_count = 0
    for marker in window.su2_geometry[1].zones[0].markers:
        ids = np.array(sorted({i for face in marker.cells for i in face[1:]}), dtype=np.int64)
        patch = block['boundary'].get(marker.name)
        if (not len(ids) or patch is None or patch.dataSet.GetNumberOfPoints() != len(ids)
                or not np.array_equal(vtk_to_numpy(patch.dataSet.GetPoints().GetData()), points[ids])):
            raise ValueError(f'Cannot map {marker.name} to the SU2 point IDs.')
        if pressure is not None:
            stage(patch.dataSet, PRESSURE, pressure.values[ids])
        if shear is not None and marker.name in walls:
            if np.any(indices[ids] < 0):
                raise ValueError(f'Cannot identify shear values on {marker.name}.')
            values = shear.values[indices[ids]]
            stage(patch.dataSet, SHEAR, values)
            stage(patch.dataSet, MAGNITUDE, np.linalg.norm(values, axis=1))
            wall_names.append(marker.name)
            wall_count += len(ids)
    if shear is not None:
        if wall_count != len(shear.ids):
            raise ValueError('Cannot identify the exact viscous walls for publication.')
        published[MAGNITUDE] = tuple(wall_names)
        new.append(MAGNITUDE)
    for data, array in changes:
        data.GetPointData().AddArray(array)
        data.Modified()
    grid._su2_collateral = published
    grid.Modified()
    return new


def publish(window, options):
    """Only the desktop Compute callback invokes this. API and validation stay read-only."""
    import su2_results
    from su2flow_ui.services.results.results_service import ResultsService
    install()
    names = attach(window, options)
    if names:
        for name in names:
            window.su2_fields.addAction(name, lambda checked=False, key=name: su2_results.show_field(window,key))
        ResultsService.instance().invalidate('SU2 collateral fields')
        window.appendConsole('SU2 temporary fields · ' + ', '.join(names) +
                             ' · recompute after reloading the solution.\n')
    return names
