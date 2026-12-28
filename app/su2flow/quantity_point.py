"""Point quantity reports from SU2 nodal arrays with VTK interpolation."""
import math
from urllib.parse import quote, unquote

from . import quantity_times


def field_choices(dataset, *, cell=False):
    """Use the original category:code:component format with space-safe field names."""
    data = dataset.GetCellData() if cell else dataset.GetPointData()
    category = 'SU2Cell' if cell else 'SU2'
    choices = []
    for i in range(data.GetNumberOfArrays()):
        array = data.GetArray(i)
        if array is None or not array.GetName():
            continue
        name = array.GetName()
        base = f'{category}:{quote(name, safe="")}:'
        n = array.GetNumberOfComponents()
        if n == 1:
            choices.append((base, name))
        elif n in (2, 3):
            choices.append((base+'MAGNITUDE', name+' magnitude'))
            choices.extend((base+axis, f'{name} {axis}') for axis in 'XYZ'[:n])
    return choices


def as_choice(choices, field, component=''):
    """A plain field name, as a command may give it, as the choice the report form lists."""
    keys = [row[0] for row in choices]
    if field not in keys:
        for category in ('SU2', 'SU2Cell'):
            key = f'{category}:{quote(field, safe="")}:{component}'
            if key in keys:
                return key
    return field


def field_token(options):
    if options.get('field'):
        field, component = options['field'], options.get('fieldComponent') or ''
        if component and ':' not in field:  # a plain name takes its component from the second option
            return f'mag({field})' if component == 'MAGNITUDE' else f'{field}_{component.lower()}'
        return field
    category = options.get('fieldCategory') or 'SU2'
    code = options.get('fieldCodeName')
    if not code:
        return ''
    component = options.get('fieldComponent') or ''
    return f'{category}:{code}:{component}'


def _field_parts(dataset, token, *, cell):
    """Decode display tokens and aliases before applying component selection."""
    if not isinstance(token, str) or not token:
        raise ValueError('Select a field.')
    data = dataset.GetCellData() if cell else dataset.GetPointData()
    category = 'SU2Cell' if cell else 'SU2'
    association = 'cell' if cell else 'point'
    name, component = token, ''
    if token.startswith(category+':'):
        parts = token.split(':')
        if len(parts) != 3:
            raise ValueError('Select a field and component.')
        name, component = unquote(parts[1]), parts[2]
    elif token.startswith('su2:'+association+':'):
        name = unquote(token.split(':', 2)[-1])
    elif data.GetArray(name) is None:
        if token.startswith('mag(') and token.endswith(')'):
            name, component = token[4:-1], 'MAGNITUDE'
        elif token[-2:] in ('_x', '_y', '_z'):
            name, component = token[:-2], token[-1].upper()
    return name, component


def resolve_field(dataset, token, *, cell=False):
    """Return the VTK array, scalar/axis/magnitude selector and visible label."""
    name, component = _field_parts(dataset, token, cell=cell)
    data = dataset.GetCellData() if cell else dataset.GetPointData()
    association = 'cell' if cell else 'point'
    array = data.GetArray(name)
    if array is None:
        if not cell and name.startswith('DG element '):
            raise ValueError('Choose a DG vertex summary or use an element-specific probe.')
        raise ValueError(f'No {association} field named {name}.')
    count = dataset.GetNumberOfCells() if cell else dataset.GetNumberOfPoints()
    if array.GetNumberOfTuples() != count:
        raise ValueError(f'Incomplete {association} field {name}.')
    n = array.GetNumberOfComponents()
    if n == 1 and not component:
        return array, None, name
    if n in (2, 3):
        if component == 'MAGNITUDE':
            return array, component, name+' magnitude'
        if component in tuple('XYZ'[:n]):
            return array, 'XYZ'.index(component), f'{name} {component}'
    raise ValueError(f'Choose a valid component for {name}.')


def _locate(data, target, *, snap=False):
    from vtkmodules.vtkCommonCore import reference
    from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator

    if data is None or not data.GetNumberOfCells():
        raise ValueError('No cells available for this point report.')
    locator = vtkStaticCellLocator()
    locator.SetDataSet(data)
    locator.BuildLocator()
    pos = list(target)
    sub, distance = reference(0), reference(0.)
    if snap:
        closest = reference(-1)
        locator.FindClosestPoint(target, pos, closest, sub, distance)
        index = int(closest)
    else:
        index = locator.FindCell(pos)
    if index < 0:
        raise ValueError('The requested point is outside the selected mesh.')
    cell = data.GetCell(index)
    weights = [0.] * cell.GetNumberOfPoints()
    inside = cell.EvaluatePosition(pos, [0.]*3, sub, [0.]*3, distance, weights)
    # For flat cells VTK may accept the projection of an off-plane point.
    # Require a true on-cell location as well as valid interpolation weights.
    tol = 64 * math.ulp(max(math.sqrt(cell.GetLength2()), *map(abs, pos)))
    if (inside != 1 or not 0 <= float(distance) <= tol**2
            or not all(math.isfinite(v) and -1e-12 <= v <= 1+1e-12 for v in weights)
            or not math.isclose(sum(weights), 1., rel_tol=1e-10)):
        raise ValueError('Cannot interpolate this location inside the selected mesh.')
    return index, pos, [(cell.GetPointId(i), weight) for i, weight in enumerate(weights) if weight]


def _weights(data, target, *, snap=False):
    _, pos, weights = _locate(data, target, snap=snap)
    return pos, weights


def graphics_probe(window, point, field, *, time='latest', region='', rctx=None):
    """Sample an SU2 coordinate without moving the active frame or opening a dialog."""
    if rctx is not None:
        raise ValueError('Render contexts are unavailable over HTTP. Choose a loaded frame.')
    if (not isinstance(point, (list, tuple)) or len(point) != 3
            or any(type(x) not in (float, int) for x in point)):
        raise ValueError('Supply three finite XYZ coordinates in mesh units.')
    try:
        xyz = [float(x) for x in point]
    except OverflowError as exc:
        raise ValueError('Coordinate is out of range.') from exc
    if not all(math.isfinite(x) for x in xyz):
        raise ValueError('Supply finite XYZ coordinates.')
    if not isinstance(region, str):
        raise ValueError('Expected a loaded zone name.')
    component = None
    if isinstance(field, dict):
        if field.keys() - {'name', 'component', 'region'}:
            raise ValueError('Use a field name, optional component and zone.')
        if 'region' in field:
            if not isinstance(field['region'], str) or (region and region != field['region']):
                raise ValueError('Choose one matching zone.')
            region = field['region']
        component = field.get('component')
        field = field.get('name')
    if not isinstance(field, str) or not field.strip():
        raise ValueError('Choose a field.')
    name = quantity_times.region(window, {'region':region})
    if time in ('latest', 'current'):
        options = {'timeMode':time}
    else:
        if type(time) not in (float, int, str):
            raise ValueError('Choose latest, current or a numeric time.')
        options = {'timeMode':'time', 'timeValue':time}
    stamp, blocks = quantity_times.frames(window, options)[0]
    if name not in blocks:
        raise ValueError('Zone unavailable at the requested time.')
    data = blocks[name]['internalMesh'].dataSet
    cell = field.startswith(('SU2Cell:', 'su2:cell:'))
    if not cell and not field.startswith(('SU2:', 'su2:point:')):
        cell = data.GetCellData().GetArray(field) is not None
    arrays = data.GetCellData() if cell else data.GetPointData()
    array_name, embedded = _field_parts(data, field, cell=cell)
    raw = arrays.GetArray(array_name)
    token = field
    if raw is not None and raw.GetNumberOfComponents() in (2, 3):
        if component is not None and component not in ('magnitude', 'x', 'y', 'z'):
            raise ValueError('Choose a valid vector component.')
        if embedded and component is not None and embedded != component.upper():
            raise ValueError('Conflicting vector components in field and component.')
        selector = embedded or (component or 'magnitude').upper()
        token = ('SU2Cell:' if cell else 'SU2:') + quote(array_name, safe='') + ':' + selector
    elif component is not None:
        raise ValueError('Choose a vector field before selecting a component.')
    array, axis, _ = resolve_field(data, token, cell=cell)
    index, pos, weights = _locate(data, xyz)
    values = (list(array.GetTuple(index)) if cell else
              [math.fsum(array.GetComponent(node, k)*w for node,w in weights)
               for k in range(array.GetNumberOfComponents())])
    value = math.hypot(*values) if axis == 'MAGNITUDE' else values[axis or 0]
    if not all(math.isfinite(v) for v in [*values, value]):
        from .pressure_level import NOT_HERE, blank
        raise ValueError(NOT_HERE if blank(array.GetName()) else 'Non-finite field at the requested point.')
    key = array.GetName()
    unit = ''
    if not cell:
        from .quantity_flow_units import matched_case
        from .quantity_field_units import _primitive, _settings
        case = (stamp is None and matched_case(window, dimensional=True)
                or _settings(window, name))
        if case:
            unit = _primitive(case, data, token)
    from .scaled_results import is_scaled, shown
    if is_scaled(window, name):     # in the unit of the legend, or the stored number with what it stands for
        found = shown(window, key, name)
        unit, value = found.unit, value * found.factor
        values = [v * found.factor for v in values]
    component = 'magnitude' if axis == 'MAGNITUDE' else None if axis is None else 'xyz'[axis]
    return dict(point=pos, field=dict(name=key, component=component), time=stamp,
                region=name, cell_id=index, association='cell' if cell else 'point',
                value=values, component_value=value, source='reader', unit=unit, dimensions=None)


def _sample(data, tokens, weights):
    values = []
    for token in tokens:
        arr, selector, label = resolve_field(data, token)

        def interpolate(component):
            return math.fsum(weight * arr.GetComponent(point, component) for point, weight in weights)

        if selector == 'MAGNITUDE':
            value = math.hypot(*(interpolate(c) for c in range(arr.GetNumberOfComponents())))
        else:
            value = interpolate(selector or 0)
        if not math.isfinite(value):
            from .pressure_level import NOT_HERE, blank
            raise ValueError(NOT_HERE if blank(arr.GetName()) else f'Non-finite sample for {label}.')
        values.append([label, value])
    if len({key for key, _ in values}) != len(values):
        raise ValueError('Choose distinct fields and components.')
    return values


def _coordinates(options):
    try:
        xyz = [float(options[key]) for key in 'xyz' if not isinstance(options.get(key), bool)]
        if len(xyz) == 3 and all(math.isfinite(x) for x in xyz):
            return xyz
    except (KeyError, ValueError, TypeError, OverflowError):
        pass
    raise ValueError('Enter finite X, Y and Z in mesh coordinates.')


def _compute(qc, window, options, over_time):
    xyz = _coordinates(options)
    tokens = qc.words(options.get('fields')) or [field_token(options)]
    if not all(tokens):
        raise ValueError('Select at least one point field.')
    if str(options.get('displayUnit') or '').strip():
        raise ValueError('Clear the display unit. Arrays do not specify a verified unit conversion.')
    name = quantity_times.region(window, options)
    boundary = str(options.get('snapBoundary') or '')
    if boundary not in window.su2_blocks[name].get('boundary', {}):
        boundary = boundary.removeprefix('boundary:')
    snap = qc.flag(options.get('snap'), bool(boundary))
    if snap and not boundary:
        raise ValueError('Pick a boundary to snap onto.')
    selected = quantity_times.frames(window, options, overTime=over_time)
    notes = ['Values use the units of the loaded arrays. Vector magnitudes follow interpolation.']
    series = []
    labels = None
    for stamp, blocks in selected:
        frame = f'{name} at {stamp} s' if stamp is not None else name
        if name not in blocks:
            raise ValueError(f'No data for {frame}.')
        parts = blocks[name]
        grid = parts['internalMesh'].dataSet
        try:
            actual, weights = _weights(grid, xyz)
            if snap:
                marker = parts.get('boundary', {}).get(boundary)
                if marker is None:
                    raise ValueError(f'No boundary named {boundary}.')
                grid = marker.dataSet
                actual, weights = _weights(grid, xyz, snap=True)
                notes.append(f'{frame} · {boundary} at {tuple(actual)}, distance {math.dist(actual, xyz):.9g}.')
            rows = _sample(grid, tokens, weights)
        except (ValueError, OverflowError) as exc:
            raise ValueError(f'{frame} · {exc}') from exc
        fields = [key for key, _ in rows]
        if labels is not None and fields != labels:
            raise ValueError(f'Point fields changed in {frame}.')
        labels = fields
        time = None if stamp is None else float(stamp)
        if time is not None:
            series.append([time, *(v for _, v in rows)])
    method = f'closest point on {boundary}' if snap else 'nodal interpolation'
    result = qc.QuantityResult('point', ['Field', 'Value'], ['', ''], rows, time=time,
                               summary=f'{name} · {tuple(xyz)} · {method}', notes=notes)
    result.lastValue = ' · '.join(f'{key} = {qc.fmt(value)}' for key, value in rows[:2])
    from .quantity_field_units import point, row_units
    point(qc,window,result,grid,tokens,name)
    result.computedOverTime = len(series) > 1
    if series and (over_time or result.computedOverTime):
        result.seriesHeaders = ['Time', *labels]
        result.seriesUnits = ['s'] + row_units(result)
        from .quantity_field_units import scaled
        result.series = scaled(result, series)
    return result


def compute(window, options, *, overTime=None):
    """Compute a classic QuantityResult without moving the viewport or calling a solver."""
    from su2flow_ui.services.results_api import _quantity as qc
    try:
        if not isinstance(options, dict):
            raise ValueError('Provide point report options.')
        if overTime is None:
            overTime = qc.flag(options.get('overTime'))
        if type(overTime) is not bool:
            raise ValueError('Choose a boolean over-time setting.')
        return _compute(qc, window, options, overTime)
    except ValueError as exc:
        raise qc.QuantityRefusal(str(exc)) from exc
