"""Read-only SU2 8.6.0 calculations for the original Function object report."""
import math
import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy

from .pressure_level import blank
from . import quantity_collateral as collateral, quantity_field_units, quantity_heat_transfer as heat, quantity_layer, quantity_point, quantity_streamline, quantity_times


NAMES = {
    'CourantNo': 'Courant Number', 'heatTransferCoeff': 'Heat Transfer Coefficient',
    'MachNo': 'Mach Number', 'Q': 'Q Criterion', 'pressure_total': 'Total Pressure',
    'turbulenceFields': 'Turbulence Fields', 'vorticity': 'Vorticity',
    'wallHeatFlux': 'Wall Heat Flux', 'wallShearStress': 'Wall Shear Stress',
    'yPlus': 'yPlus', 'exprField_celsius': 'Celsius Temperature',
    'fieldMinMax': 'Field Min/Max', 'power': 'Power', 'streamLine': 'Streamline',
    'cutLayerAverage': 'Cut Layer Average',
}
COLLATERAL = {
    'MachNo': 'machNumber', 'Q': 'Q', 'pressure_total': 'totalPressure',
    'vorticity': 'vorticity', 'wallHeatFlux': 'wallHeatFlux',
    'wallShearStress': 'wallShearStress', 'yPlus': 'wallYPlus',
}
UNAVAILABLE = {
    'power': 'The solver has no verified equivalent for the full pressure and stress work fields.',
}
PROFILES = {'cutLayerAverage': quantity_layer, 'streamLine': quantity_streamline}
TURBULENCE = frozenset(('Nu_Tilde', 'Turb_Kin_Energy', 'Omega', 'Eddy_Viscosity'))
SELECTABLE = ('fieldMinMax', 'turbulenceFields')
_ERRORS = (ValueError, ArithmeticError, OSError, TypeError, AttributeError, KeyError)


def field_choices(dataset, key='fieldMinMax'):
    if key in PROFILES:
        return PROFILES[key].field_choices(dataset)
    if key not in SELECTABLE:
        return []
    choices = quantity_point.field_choices(dataset)
    if key == 'turbulenceFields':
        return [(token, label) for token, label in choices if label in TURBULENCE]
    return choices


def _settings(qc, options):
    if not isinstance(options, dict):
        raise ValueError('Supply function report options.')
    key = options.get('key')
    if key not in NAMES:
        raise ValueError('Select a report function.')
    if key in UNAVAILABLE:
        raise ValueError(UNAVAILABLE[key])
    if qc.words(options.get('patches')) or qc.words(options.get('expressionRefs')):
        raise ValueError('Clear unsupported boundaries and expression references before computing.')
    if options.get('displayUnit'):
        raise ValueError('Use native units for this function report.')
    if options.get('timeMode') not in (None, '', 'latest') or any(
            options.get(k) not in (None, '') for k in ('timeValue','timeFrom','timeTo')):
        raise ValueError('Function reports use the latest frame or all recorded times.')
    if options.get('direction') or any(isinstance(options.get(k), bool) or
            float(options.get(k, default)) != default
            for k, default in [('layerCount',1),('dirX',1),('dirY',0),('dirZ',0)]):
        raise ValueError('Direction and layer settings do not apply to this function.')
    tokens = qc.words(options.get('fields'))
    if key in SELECTABLE:
        if not tokens or len(set(tokens)) != len(tokens):
            raise ValueError('Select distinct fields.')
    elif tokens and tokens != ['p']:  # Default in the original hidden Fields row.
        raise ValueError('Clear selected fields. This function has a fixed input.')
    if key == 'heatTransferCoeff':
        heat.reference(options)
    return key, tokens


def _plan(key, tokens, region, over_time, reference=None):
    if key in COLLATERAL:
        source = collateral.NAMES[COLLATERAL[key]]
        if key == 'pressure_total':
            source += ' from Pressure and Mach with the verified ideal-gas model'
        if key == 'wallShearStress':
            source += ' from Skin_Friction_Coefficient × RefForce / REF_AREA'
        if key in ('wallHeatFlux','wallShearStress','yPlus'):
            source += ' on viscous walls only'
    elif key == 'heatTransferCoeff':
        source = f'Heat_Flux / ({reference:.9g} K − wall temperature) on viscous walls only'
    elif key == 'CourantNo':
        source = 'CFL from TIMESTEP (local solver CFL, including pseudo-time stepping)'
    elif key == 'exprField_celsius':
        source = 'Temperature in kelvin − 273.15 on a verified dimensional SI run'
    else:
        source = ', '.join(tokens)
    mode = 'all recorded times' if over_time else 'latest frame'
    return f'SU2 8.6.0 · {region} · {mode}\n{NAMES[key]} · {source}\nRead-only point extrema.'


def _reference(key, options):
    return heat.reference(options) if key == 'heatTransferCoeff' else None


def preview(window, options):
    from su2flow_ui.services.results_api import _quantity as qc
    if isinstance(options, dict) and options.get('key') in PROFILES:
        return PROFILES[options['key']].preview(window, options)
    try:
        key, tokens = _settings(qc, options)
        return _plan(key, tokens, quantity_times.region(window, options), qc.flag(options.get('overTime')),
                     _reference(key, options))
    except _ERRORS as exc:
        return str(exc)


def _selected(frame, token, turbulence):
    array, component, label = quantity_point.resolve_field(frame.grid, token)
    name = array.GetName()
    if turbulence and (name not in TURBULENCE or component is not None):
        raise ValueError(f'Choose a native turbulence scalar instead of {name}.')
    if name in ('Heat_Flux','Y_Plus') and component is None:
        return frame.field('wallHeatFlux' if name == 'Heat_Flux' else 'wallYPlus')
    values = vtk_to_numpy(array).astype(float, copy=False)
    if component == 'MAGNITUDE':
        values = np.linalg.norm(values, axis=1)
    elif component is not None:
        values = values[:, component]
    # Native SU2 volume wall arrays contain interior zero padding.
    ids = None
    if name.startswith(('Skin_Friction_Coefficient','MeanSkinFriction')):
        ids = frame.wall_ids
        values = values[ids]
    return collateral.Field(label, ids, values, name)


def _fields(frame, key, tokens, reference=None):
    if key in COLLATERAL:
        yield frame.field(COLLATERAL[key])
    elif key == 'heatTransferCoeff':
        yield heat.coefficient(frame, reference)
    elif key == 'CourantNo':
        if not frame.data.HasArray('CFL'):
            raise ValueError('Request TIMESTEP in VOLUME_OUTPUT to load the local flow CFL.')
        cfl = frame.array('CFL')
        if np.any(cfl < 0):
            raise ValueError('Local flow CFL cannot be negative.')
        yield collateral.Field('CFL', None, cfl, 'Local solver CFL from TIMESTEP, including pseudo-time stepping.')
    elif key == 'exprField_celsius':
        # Only matching steady, dimensional SI compressible volumes have verified kelvin units here.
        if frame.reference.case.get('SYSTEM_MEASUREMENTS').value != 'SI':
            raise ValueError('Verify that the active volume uses kelvin.')
        kelvin = frame.array('Temperature')
        if np.any(kelvin <= 0):
            raise ValueError('Check the absolute temperature field before conversion.')
        yield collateral.Field('Temperature [°C]', None, kelvin-273.15, 'Temperature in kelvin − 273.15')
    else:
        for token in tokens:
            yield _selected(frame, token, key == 'turbulenceFields')


def _rows(frame, key, tokens, notes, reference=None):
    rows = []
    for field in _fields(frame, key, tokens, reference):
        values = field.values
        name = field.name
        if values.ndim == 2:
            values = np.linalg.norm(values, axis=1)
            name += ' magnitude'
        empty = blank(field.source)
        if not values.size or not (np.isfinite(values).any() if empty else np.isfinite(values).all()):
            raise ValueError(f'Missing or non-finite samples for {name}.')
        if key not in SELECTABLE and field.name != field.source:
            notes.add(field.source)
        if field.ids is not None:
            notes.add('Wall fields exclude interior padding.')
        extrema = [('min', int(np.nanargmin(values))), ('max', int(np.nanargmax(values)))]
        rows.extend([[f'{name} {end}', float(values[i])] for end,i in extrema])
        if key == 'fieldMinMax':
            for end, i in extrema:
                point = i if field.ids is None else int(field.ids[i])
                xyz = frame.grid.GetPoint(point)
                if not all(math.isfinite(x) for x in xyz):
                    raise ValueError('Invalid point coordinates.')
                rows.append([f'{name} {end} point ID', point])
                rows.extend([[f'{name} {end} {axis}', float(x)] for axis,x in zip('XYZ',xyz)])
    if len({label for label, _ in rows}) != len(rows):
        raise ValueError('Choose distinct fields and components.')
    return rows


def availability(window):
    reasons = dict(UNAVAILABLE)
    try:
        region = quantity_times.region(window, {})
        stamp, blocks = quantity_times.frames(window, {'timeMode':'latest'})[0]
        frame = collateral._Frame(window, region, stamp, blocks)
    except _ERRORS as exc:
        return {key: reasons.get(key,str(exc)) for key in NAMES}
    for provider in PROFILES.values():
        reasons.update(provider.availability(window))
    for key in NAMES.keys() - UNAVAILABLE.keys() - PROFILES.keys():
        try:
            if key in SELECTABLE:
                if not field_choices(frame.grid, key):
                    raise ValueError(f'Load point arrays for {NAMES[key]}.')
            elif key == 'heatTransferCoeff':
                heat.walls(frame)  # The reference temperature is an input, not an availability.
            else:
                with np.errstate(over='raise', invalid='raise', divide='raise'):
                    _rows(frame, key, [], set())
        except _ERRORS as exc:
            reasons[key] = str(exc)
    return reasons


def compute(window, options, *, overTime=False):
    from su2flow_ui.services.results_api import _quantity as qc
    if isinstance(options, dict) and options.get('key') in PROFILES:
        return PROFILES[options['key']].compute(window, options, overTime=overTime)
    try:
        key, tokens = _settings(qc, options)
        if type(overTime) is not bool:
            raise ValueError('Choose a boolean over-time setting.')
        reference = _reference(key, options)
        region = quantity_times.region(window, options)
        selected = quantity_times.frames(window, {'timeMode':'latest'}, overTime=overTime)
        notes = {'Read-only point extrema. Native units unless indicated.'}
        if key == 'fieldMinMax':
            notes.add('Zero-based point IDs in the loaded volume. Ties use the first point in mesh order.')
        series, labels = [], None
        with np.errstate(over='raise', invalid='raise', divide='raise'):
            for stamp, blocks in selected:
                frame = collateral._Frame(window, region, stamp, blocks)
                rows = _rows(frame, key, tokens, notes, reference)
                fields = [label for label,_ in rows]
                if labels is not None and fields != labels:
                    raise ValueError('Function fields changed across frames.')
                labels = fields
                time = None if stamp is None else float(stamp)
                if overTime:
                    series.append([time, *(v for _,v in rows)])
        result = qc.QuantityResult('functionObject', ['Quantity','Last value'], ['', ''], rows,
            time=time, summary=f'{region} · {NAMES[key]}', notes=sorted(notes),
            lastValue=' · '.join(f'{label} {qc.fmt(v)}' for label,v in rows[:2]),
            preview=_plan(key,tokens,region,overTime,reference))
        result.computedOverTime = overTime
        quantity_field_units.function(qc, window, result, frame.grid, key, tokens, region)
        if overTime:
            result.seriesHeaders = ['Time', *labels]
            result.seriesUnits = ['s'] + quantity_field_units.row_units(result)
            result.series = quantity_field_units.scaled(result, series)
        return result
    except _ERRORS as exc:
        raise qc.QuantityRefusal(str(exc)) from exc
