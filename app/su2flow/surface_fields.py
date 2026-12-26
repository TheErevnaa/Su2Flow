"""Resolve SU2 point arrays in the original surface editor and persisted iso records."""
import sys

from su2flow_ui.base.constants import FieldCategory, FieldType
from su2flow_ui.base.field import BasicField, COORDINATE

PREFIX = 'su2flow_point_'


class PointField(BasicField):
    def __init__(self, name, kind):
        super().__init__(PREFIX + kind.value + '_' + name.encode('utf8').hex(), kind)
        self.name = name

    @property
    def text(self):
        from .field_names import shown
        return shown(self.name)


def _decode(category, code):
    if FieldCategory(category) == FieldCategory.BASIC and str(code).startswith(PREFIX):
        kind, _, raw = code[len(PREFIX):].partition('_')
        return PointField(bytes.fromhex(raw).decode('utf8'), FieldType(kind))
    return None


def planar(array):
    # SU2 DAT/CSV assembles vectors from paired X/Y solution columns.
    return array.GetNumberOfComponents() == 2 and (
        array.GetName() in ('Velocity', 'Momentum') or
        (array.GetComponentName(0),array.GetComponentName(1)) == ('X','Y'))


def for_display(mesh):
    """VTK vector filters expect XYZ. Keep original solution arrays untouched."""
    from vtkmodules.util.numpy_support import vtk_to_numpy, numpy_to_vtk
    import numpy as np
    data = mesh.GetPointData()
    result = mesh
    for i in range(data.GetNumberOfArrays()):
        array = data.GetArray(i)
        if array is None or not planar(array):
            continue
        if result is mesh:
            result = mesh.NewInstance()
            result.ShallowCopy(mesh)
        xy = vtk_to_numpy(array)
        vec = numpy_to_vtk(np.column_stack((xy,np.zeros(len(xy),dtype=xy.dtype))),deep=True)
        vec.SetName(array.GetName())
        for index,label in enumerate('XYZ'):
            vec.SetComponentName(index,label)
        result.GetPointData().AddArray(vec)
    return result


def available():
    import su2_results
    from su2flow_ui.app import app
    window = app.window
    if not su2_results.active(window):
        return None
    block = window.su2_blocks.get(su2_results.region(window))
    if block is None:
        # A mesh-only multizone project does not yet have a selected frame.
        return []
    mesh = block['internalMesh'].dataSet
    data = mesh.GetPointData()
    fields = []
    for i in range(data.GetNumberOfArrays()):
        array = data.GetArray(i)
        if array is None or not array.GetName() or (array.GetNumberOfComponents() not in (1, 3) and not planar(array)):
            continue
        kind = FieldType.VECTOR if array.GetNumberOfComponents() > 1 else FieldType.SCALAR
        fields.append(PointField(array.GetName(), kind))
    return fields


def _display(load):
    """Return the single-zone display mesh while retaining raw vectors for analysis."""
    async def load_display(window, path):
        if await load(window, path) is None:
            return None    # cancelled, the current result is unchanged
        return window.su2_snapshot.GetOutput().GetBlock(0)
    return load_display


def _patch_components(prepare):
    """Restore component names lost when subsetting volume arrays via NumPy."""
    from functools import wraps

    @wraps(prepare)
    def with_components(*args, **kwargs):
        blocks, raw = prepare(*args, **kwargs)
        for region in blocks.values():
            volume = region['internalMesh'].dataSet.GetPointData()
            for actor in region['boundary'].values():
                patch = actor.dataSet.GetPointData()
                for i in range(volume.GetNumberOfArrays()):
                    source = volume.GetArray(i)
                    if source is None or not source.GetName() or not planar(source):
                        continue
                    target = patch.GetArray(source.GetName())
                    if target is None or target.GetNumberOfComponents() != 2:
                        continue
                    labels = tuple(source.GetComponentName(j) for j in (0, 1))
                    if labels == ('X', 'Y') and not any(target.GetComponentName(j) for j in (0, 1)):
                        for j, label in enumerate(labels):
                            target.SetComponentName(j, label)
        return blocks, raw

    return with_components


def _patch_magnitude():
    """1.1.7 writes the array name into the magnitude expression. SU2 names may hold
    characters the calculator reads as operators, so bind them to a fixed name."""
    from su2flow_ui.volume_ops import scaffold_ops
    original = scaffold_ops._scalarInput

    def scalar_input(grid, field, vector, component, resultName, replaceInvalid):
        if not vector or component not in (None, 'magnitude') or field.isidentifier():
            return original(grid, field, vector, component, resultName, replaceInvalid)
        from vtkmodules.vtkFiltersCore import vtkArrayCalculator
        calc = vtkArrayCalculator()
        if replaceInvalid:
            calc.ReplaceInvalidValuesOn()
            calc.SetReplacementValue(0.0)
        calc.SetInputData(grid)
        calc.SetAttributeTypeToPointData()
        calc.AddVectorVariable('su2flowVector', field, 0, 1, 2)
        calc.SetFunction('mag(su2flowVector)')
        calc.SetResultArrayName(resultName)
        calc.Update()
        return calc.GetOutput(), resultName

    scaffold_ops._scalarInput = scalar_input


def install():
    import su2_results
    from su2flow_ui.app import app
    from su2flow_ui.base.scaffold import iso_surface, iso_clip
    from su2flow_ui.case_io import solver_field
    from su2flow_ui.view.results.workspace.surface_editor import SurfaceEditor
    from su2flow_ui.view.results.scaffolds import iso_surface_dialog, iso_clip_dialog
    from su2flow_ui.services.results_api import scaffolds

    original = solver_field.getSolverFieldName
    if getattr(original, '_su2_surface', False):
        return

    su2_results.load = _display(su2_results.load)
    su2_results.prepare_region = _patch_components(su2_results.prepare_region)

    def solver_name(field):
        if isinstance(field, PointField):
            return field.name
        name = original(field)
        if name == 'p_rgh' and su2_results.active(app.window):
            return 'p'  # SU2 has no hydrostatic pressure split, with or without gravity
        return name

    solver_name._su2_surface = True
    solver_field.getSolverFieldName = solver_name
    restore = iso_surface.getFieldInstance
    _patch_magnitude()

    def from_record(category, code):
        return _decode(category, code) or restore(category, code)

    for module in (iso_surface, iso_clip):
        module.getFieldInstance = from_record
    # Modules that bound the name at import. The ones imported later get it from solver_field.
    for name, module in list(sys.modules.items()):
        if name.startswith('su2flow_ui.') and vars(module).get('getSolverFieldName') is original:
            module.getSolverFieldName = solver_name

    original_fields = iso_surface_dialog.getAvailableFields

    def fields(includeCoordinate=False):
        current = available()
        if current is None:
            return original_fields(includeCoordinate)
        return current + ([COORDINATE] if includeCoordinate else [])

    iso_surface_dialog.getAvailableFields = fields
    scaffolds._available_fields = lambda: fields(True)
    original_load = iso_clip_dialog.loadFieldsComboBox

    def load(combo):
        current = available()
        if current is None:
            return original_load(combo)
        for field in current:
            combo.addItem(field.text, field)

    iso_clip_dialog.loadFieldsComboBox = load
    make = SurfaceEditor._makeInput

    def make_input(editor, key, wkind, extra):
        if wkind == 'field' and available() is not None:
            from PySide6.QtWidgets import QComboBox
            combo = QComboBox()
            load(combo)
            return combo, combo
        return make(editor, key, wkind, extra)

    SurfaceEditor._makeInput = make_input
