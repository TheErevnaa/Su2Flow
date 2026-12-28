"""Threshold cuts on the selected parent surface's actual SU2 point arrays."""
import asyncio
import math

from . import surface_units

COMPONENTS = {'magnitude': 1, 'x': 2, 'y': 4, 'z': 8}
KIND = 'surfaceThreshold'


def bounds(params):
    lo, hi = params.get('lo'), params.get('hi')
    if not all(type(v) in (float, int) and math.isfinite(v) for v in (lo, hi)):
        raise ValueError('Enter finite lower and upper limits.')
    if lo > hi:
        raise ValueError('The lower limit must not exceed the upper limit.')
    return lo, hi


def decode(ref):
    from .surface_fields import _decode
    if isinstance(ref, dict):
        try:
            field = _decode(ref['category'], ref['codeName'])
            if field is not None:
                return field
        except (KeyError, ValueError, TypeError, AttributeError):
            pass
    raise ValueError('Choose an available point field.')


def public(params):
    result = dict(params)
    field = params.get('field')
    if field:
        try:
            result['field'] = decode(field).name
        except ValueError:
            # Keep legacy records inspectable so a user can repair their field.
            result['field'] = field.get('codeName') if isinstance(field, dict) else None
    result['component'] = next((k for k,v in COMPONENTS.items() if v == params.get('component',1)), None)
    return result


def stored(values):
    from .surface_fields import available
    from su2flow_ui.base.constants import FieldType
    bounds(values)
    name = values.get('field')
    fields = available()
    if not fields:
        raise ValueError('Load a result and select its region before choosing a point field.')
    field = next((f for f in fields if f.name == name), None)
    if field is None:
        raise ValueError('Choose an exact point field in the selected region.')
    comp = values.get('component')
    if not isinstance(comp, str) or comp not in COMPONENTS:
        raise ValueError('Choose magnitude, x, y or z.')
    if field.type != FieldType.VECTOR and comp != 'magnitude':
        raise ValueError('A scalar field has no vector components.')
    return dict(values, field=dict(category=field.category.value, codeName=field.codeName),
                component=COMPONENTS[comp])


def values(parent, field, component):
    import numpy as np
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from su2flow_ui.base.constants import FieldType
    if parent is None or not parent.GetNumberOfPoints():
        raise ValueError('The parent surface is empty at this time.')
    array = parent.GetPointData().GetArray(field.name)
    if array is None or array.GetNumberOfTuples() != parent.GetNumberOfPoints():
        raise ValueError(f'{field.name} is unavailable on this parent surface.')
    data = vtk_to_numpy(array).astype(float, copy=False)
    n = array.GetNumberOfComponents()
    if n == 1 and field.type == FieldType.SCALAR and component == 1:
        return data
    if n not in (2,3) or field.type != FieldType.VECTOR:
        raise ValueError('The parent field does not match the selected scalar or vector.')
    if component == 1:
        return np.linalg.norm(data, axis=1)
    if component not in (2,4,8):
        raise ValueError('Select a vector component or magnitude.')
    if n == 2 and component == 8:
        return np.zeros(len(data))
    return data[:, {2:0,4:1,8:2}[component]]


def valid_values(parent, field, component, *, for_cut=False):
    import numpy as np
    from vtkmodules.util.numpy_support import vtk_to_numpy
    raw = values(parent, field, component)
    mask = parent.GetPointData().GetArray('vtkValidPointMask')
    if mask is not None:
        if mask.GetNumberOfComponents() != 1 or mask.GetNumberOfTuples() != len(raw):
            raise ValueError('The parent validity mask does not match its points.')
        flags = vtk_to_numpy(mask).reshape(-1)
        if not np.all((flags == 0) | (flags == 1)):
            raise ValueError('The parent validity mask must contain only zero or one.')
        valid = flags.astype(bool)
        if not np.isfinite(raw[valid]).all():
            raise ValueError('The parent contains nonfinite values.')
        if for_cut:
            # A finite inclusive interval can never accept an invalid vertex.
            return np.where(valid, raw, np.inf)
        raw = raw[valid]
    if not len(raw):
        raise ValueError('No valid points on the parent at this time.')
    if not np.isfinite(raw).all():
        raise ValueError('The parent contains nonfinite values.')
    return raw


def cut(parent, params):
    from su2flow_ui.base.render import surface_ops
    from vtkmodules.util.numpy_support import numpy_to_vtk
    lo, hi = bounds(params)
    field = decode(params['field'])
    scalars = valid_values(parent, field, params['component'], for_cut=True)
    # The original threshold retains whole cells. Compute the component explicitly
    # to keep 2D Z and magnitude distinct and leave exported vector arrays intact.
    mesh = parent.NewInstance()
    mesh.ShallowCopy(parent)
    name = '_su2flow_filter'
    while mesh.GetPointData().HasArray(name) or mesh.GetCellData().HasArray(name):
        name += '_'
    array = numpy_to_vtk(scalars, deep=True)
    array.SetName(name)
    mesh.GetPointData().AddArray(array)
    result = surface_ops.thresholdSurface(mesh, name, None, lo, hi)
    result.GetPointData().RemoveArray(name)
    return result


def selection(editor):
    from su2flow_ui.base.constants import FieldType
    from .surface_fields import PointField
    field = editor.edit('field').currentData()
    if not isinstance(field, PointField):
        raise ValueError('Load a result and choose an available point field.')
    comp = editor.edit('comp').currentData()
    if field.type == FieldType.VECTOR and comp is None:
        raise ValueError('Select a vector component or magnitude.')
    return field, int(comp.value) if field.type == FieldType.VECTOR else 1


def reset(editor):
    editor._threshold_generation = getattr(editor, '_threshold_generation', 0) + 1
    editor.edit('drange').setText(editor.tr('not computed'))


def fill(editor, record):
    from su2flow_ui.base.constants import VectorComponent
    # The classic 12-digit format can change which vertices are included.
    for key in ('lo', 'hi'):
        box = editor.edit(key)
        box.setText(str(record.param(key)))
        box.setCursorPosition(0)
        box.setToolTip(box.text())
        if not getattr(box, '_su2_tooltip', False):
            box.textChanged.connect(box.setToolTip)
            box._su2_tooltip = True
    editor.edit('drange').setWordWrap(True)
    combo = editor.edit('field')
    ref = record.param('field')
    combo._su2_missing = None
    if ref:
        try:
            saved = decode(ref)
        except ValueError:
            saved = None
        index = next((i for i in range(combo.count()) if saved and combo.itemData(i)
                      and combo.itemData(i).codeName == saved.codeName), -1)
        if index < 0:
            combo._su2_missing = saved
            combo.addItem((saved.name if saved else 'Saved field') + ' (unavailable)', None)
            index = combo.count()-1
        combo.setCurrentIndex(index)
    comp = editor.edit('comp')
    comp.setCurrentIndex(comp.findData(VectorComponent(record.param('component'))))
    for key in ('src','field','comp'):
        widget = editor.edit(key)
        if not getattr(widget, '_su2_range_connected', False):
            widget.currentIndexChanged.connect(lambda *_: reset(editor))
            widget._su2_range_connected = True
    reset(editor)


def compute_range(editor, window):
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    from .desktop_surface_actions import _mesh
    from shiboken6 import isValid
    import su2_results
    reset(editor)
    label = editor.edit('drange')
    generation = editor._threshold_generation
    label.setText('Computing…')

    async def measure():
        try:
            field, component = selection(editor)
            parent = ScaffoldsDB().findScaffold(editor.edit('src').currentData())
            if parent is None:
                raise ValueError('Choose the parent surface.')
            mesh = _mesh(window.su2_blocks, su2_results.region(window), KIND, None)
            data = await parent.getDataSet(mesh)
            raw = valid_values(data, field, component)
            factor, unit = surface_units.of(field.name)
            limits = float(raw.min()) * factor, float(raw.max()) * factor
            if not all(map(math.isfinite, limits)):
                raise ValueError('The parent contains nonfinite values.')
            text = f"{' … '.join(map(str, limits))} {unit}".rstrip()
        except Exception as exc:
            text, limits = str(exc), None
        if isValid(label) and generation == editor._threshold_generation and editor._kind == KIND:
            label.setText(text)
            return limits

    editor._threshold_task = asyncio.ensure_future(measure())
    return editor._threshold_task
