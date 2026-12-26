"""Surface quantities from SU2 marker vertices and their inward dual normals."""
from urllib.parse import quote, unquote

import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy

from . import pressure_level, quantity_point as fields, quantity_times, run_units
from .operating import energy
from .quantity_volume import _dimension

FLOW = {'massFlowRate', 'volumeFlowRate', 'flowSplit'}
WEIGHTED = {'massWeightedAverage', 'weightedAverage', 'weightedSum', 'absMassWeightedAverage',
            'weightedAreaIntegrate', 'weightedAreaAverage'}
ADDITIVE = {'heatTransferRate', 'sum', 'orientedSum', 'sumMag', 'Integral', 'weightedSum', 'weightedAreaIntegrate',
            'massFlowRate', 'volumeFlowRate'}
SPLIT_LABELS = ['Net flow', 'Forward flow', 'Reverse flow (magnitude)', 'Absolute flow']
# averages with a common value over several surfaces: their area or mass integrals over the whole area or mass
AVERAGED = {'areaWeightedAverage', 'areaNormalAverage', 'massWeightedAverage', 'weightedAverage',
            'absMassWeightedAverage', 'weightedAreaAverage'}
EXTREMES = {'minimum', 'maximum', 'minimumMagnitude', 'maximumMagnitude'}
NO_COMMON = 'These surfaces have no common value. Each surface has its own row.'


def field_choices(dataset):
    options = fields.field_choices(dataset)
    for key, label in list(options):
        if key.endswith(':MAGNITUDE'):
            options.append((key.removesuffix('MAGNITUDE'), label.removesuffix(' magnitude') + ' (full vector)'))
    return options


def scaffold_choices(dataset):
    from .quantity_sampled import choices
    return choices(dataset)


def _sources(qc, options):
    from .quantity_sampled import resolve
    seen = set()
    result = []
    for token in qc.surfaceTokens(options):
        kind, _, value = token.partition(':')
        if kind == 'boundary':
            record = None
            name = unquote(value, errors='strict')
            key = kind, name
        elif kind == 'scaffold':
            record = resolve(qc, token)
            name = record.name
            key = kind, record.uuid
        else:
            raise ValueError('Choose a boundary or a saved sampled surface.')
        if not name or key in seen:
            raise ValueError('Choose distinct, nonempty surfaces.')
        seen.add(key)
        result.append((name, record))
    if not result:
        raise ValueError('Select at least one surface.')
    return result


def _sample(grid, token, geo, op):
    if not isinstance(token, str) or not token:
        raise ValueError('Select a point field on the boundary.')
    if token.startswith(('SU2Cell:', 'su2:cell:')):
        raise ValueError('A volume cell field has no verified boundary trace. Choose a point field.')
    if op == 'areaNormalAverage':
        if token.startswith('SU2:') and not token.endswith(':'):
            raise ValueError('Select the full vector for an area-normal average.')
        key = token + 'MAGNITUDE' if token.startswith('SU2:') else f'SU2:{quote(token, safe="")}:MAGNITUDE'
        array, _, label = fields.resolve_field(grid, key)
        samples = vtk_to_numpy(array)[geo.vertex_ids].astype(float)
        normal = np.asarray(geo.vertex_normal)
        if normal.shape != (len(samples), 3) or not np.allclose(
                np.linalg.norm(normal, axis=1), 1.0, rtol=1e-10, atol=1e-12):
            raise ValueError('Expected one unit inward normal per boundary vertex.')
        if normal.shape != samples.shape:
            if samples.shape[1] != 2 or normal.shape[1] != 3 or np.any(normal[:, 2]):
                raise ValueError('The vector and inward normal have incompatible dimensions.')
            normal = normal[:, :2]
        values = np.einsum('ij,ij->i', samples, normal)
        label = label.removesuffix(' magnitude') + ' inward normal'
    else:
        array, component, label = fields.resolve_field(grid, token)
        values = vtk_to_numpy(array)[geo.vertex_ids].astype(float)
        if component == 'MAGNITUDE':
            values = np.linalg.norm(values, axis=1)
        elif component is not None:
            values = values[:, component]
    if not np.isfinite(values).all() and not pressure_level.blank(label):
        raise ValueError(f'{label} contains non-finite samples.')
    return values, label


def _heat_unit(window, marker, geo, notes=None):
    """Only direct SI finite-volume fluid walls with an unambiguous output sign.

    SU2 v8.6.0 CFVMFlowSolverBase.inl 2546–2658 negates prescribed wall
    flux and uses k*(Tfluid-Twall) for isothermal walls. CHeatSolver.cpp
    649–680 uses the opposite convention. The former sums flux times Area
    for history at 2720, without the axisymmetric multiplier.
    The settings are those of the run that wrote the result, not the open case.
    """
    from .run_units import Unknown, run_of
    try:
        case = run_of(window).case
    except Unknown as exc:
        raise ValueError(f'The unit and sign of the wall heat flux are not known. {exc}') from exc
    zones = window.su2_geometry[1].zones
    if len(zones) != 1 or len(case.scopes()) != 1:
        raise ValueError('Heat-transfer rate requires one fluid zone with a verified wall sign.')
    def get(key):
        return case.get(key).value
    solver = get('SOLVER')
    if (solver not in ('NAVIER_STOKES', 'RANS', 'INC_NAVIER_STOKES', 'INC_RANS')
            or get('MATH_PROBLEM') != 'DIRECT' or get('WEAKLY_COUPLED_HEAT_EQUATION')):
        raise ValueError('Use a direct viscous fluid solution without a separate heat solver.')
    if get('SYSTEM_MEASUREMENTS') != 'SI' or get('REF_DIMENSIONALIZATION') != 'DIMENSIONAL':
        raise ValueError('Use dimensional SI data for a heat-transfer rate.')
    if solver.startswith('INC_') and (not energy(case)[0] or get('INC_NONDIM') != 'DIMENSIONAL'):
        raise ValueError('Enable a dimensional incompressible energy equation for the heat-transfer rate.')
    if get('AXISYMMETRIC') or get('MARKER_CHT_INTERFACE') or get('MARKER_PYTHON_CUSTOM'):
        raise ValueError('Axisymmetric, coupled and externally set heat rates require separate verification.')
    def tags(key):
        return {item.marker for item in get(key) or ()}
    walls = tags('MARKER_ISOTHERMAL') | tags('MARKER_HEATFLUX')
    convection = [item for item in get('MARKER_HEATTRANSFER') or () if item.marker == marker]
    if convection:
        from .quantity_flow_units import verified_case
        if len(convection) != 1 or marker in walls:
            raise ValueError('A convection wall requires one unique thermal condition.')
        values = [float(x) for x in convection[0].values]
        if len(values) != 2 or not all(np.isfinite(x) and x > 0 for x in values):
            raise ValueError('Use a positive convection coefficient and reservoir temperature in K.')
        if get('MARKER_WALL_FUNCTIONS') or (solver.endswith('RANS') and get('KIND_TURB_MODEL') not in ('SA', 'SST')):
            raise ValueError('Convection heat rates require resolved laminar, SA or SST walls without wall functions.')
        if verified_case(window) is None:
            raise ValueError('Load the matching steady, stationary SU2Flow job for convection walls.')
        note = ('Convection walls use the reported temperature-gradient heat flux. '
                'The imposed coefficient and reservoir temperature define a separate wall condition.')
        if notes is not None and note not in notes:
            notes.append(note)
    elif marker not in walls:
        raise ValueError('Choose a prescribed heat-flux, isothermal or convection wall.')
    # LoadSurfaceData stores one value per point. Shared wall corners can be overwritten.
    others = (walls | tags('MARKER_HEATTRANSFER')) - {marker}
    ids = set(geo.vertex_ids)
    for patch in zones[0].markers:
        if patch.name in others and any(ids.intersection(face[1:]) for face in patch.cells):
            raise ValueError('Shared wall vertices have no unique Heat_Flux in this point snapshot.')
    return 'W/m' if zones[0].ndime == 2 else 'W'


def _reduce(grid, token, geo, op, weight=None):
    """``weight``: a list that takes (denominator, sum of its magnitudes) of an average."""
    area = np.asarray(geo.vertex_area, dtype=float)
    if not area.size or not np.isfinite(area).all() or np.any(area < 0) or area.sum() <= 0:
        raise ValueError('The boundary has no valid dual area.')
    if op in FLOW or op in WEIGHTED:
        mass = op != 'volumeFlowRate'
        flux = geo.vertex_mass if mass else geo.vertex_volume
        name = 'Mass flow' if mass else 'Volume flow'
        if flux is None:
            raise ValueError(f'{name} requires compatible result arrays.')
        flux = np.asarray(flux, dtype=float)
        if flux.shape != area.shape or not np.isfinite(flux).all():
            raise ValueError('Missing or non-finite fluxes.')
        if op == 'flowSplit':
            return np.array([flux.sum(), np.maximum(flux, 0).sum(),
                             np.maximum(-flux, 0).sum(), np.abs(flux).sum()]), name
        if op in FLOW:
            return float(flux.sum()), name
    if op == 'heatTransferRate':
        v, _ = _sample(grid, 'SU2:Heat_Flux:', geo, op)
        return -float(area @ v), 'Heat-transfer rate'
    v, label = _sample(grid, token, geo, op)
    filled = ~np.isnan(v)       # only the pressure level has empty values
    if not filled.all():
        v, area = v[filled], area[filled]
        if op in WEIGHTED:
            flux = flux[filled]
        if not v.size:
            raise ValueError(pressure_level.NOT_HERE)
    if op in WEIGHTED:
        w = np.abs(flux) if op == 'absMassWeightedAverage' else flux
        if op in ('weightedAreaAverage', 'weightedAreaIntegrate'):
            w = w * area
        if op in ('weightedSum', 'weightedAreaIntegrate'):
            value = w @ v
        else:
            if abs(w.sum()) <= 1e-6 * np.abs(w).sum():
                raise ValueError('Undefined weighted average because the net flux is zero or cancels.')
            value = (w @ v) / w.sum()
            if weight is not None:
                weight.append((float(w.sum()), float(np.abs(w).sum())))
            tol = 1e-6 * max(np.abs(v).max(), 1e-300)
            if not v.min() - tol <= value <= v.max() + tol:
                raise ValueError('Inflow and outflow cancel. The signed average lies outside the field range.')
    elif op in ('sum', 'orientedSum'):
        value = v.sum()
    elif op == 'sumMag':
        value = np.abs(v).sum()
    elif op == 'average':
        value = v.mean()
    elif op == 'Integral':
        value = area @ v
    elif op in ('minimum', 'maximum', 'minimumMagnitude', 'maximumMagnitude'):
        data = np.abs(v) if op.endswith('Magnitude') else v
        value = data.min() if op.startswith('minimum') else data.max()
    elif op in ('areaWeightedAverage', 'areaNormalAverage', 'stdDev', 'cov', 'uniformity'):
        value = mean = np.average(v, weights=area)
        if weight is not None:
            weight.append((float(area.sum()), float(area.sum())))
        if op in ('cov', 'uniformity') and not mean:
            raise ValueError('The area-weighted mean is zero.')
        if op in ('stdDev', 'cov'):
            value = np.sqrt(np.average((v - mean)**2, weights=area))
            if op == 'cov':
                value /= abs(mean)
        if op == 'uniformity':
            value = 1 - np.average(np.abs(v - mean), weights=area) / (2*abs(mean))
    else:
        raise ValueError(f'Unknown surface report type {op!r}.')
    return float(value), label


def _common(values, weights):
    """The average over all surfaces together, or None when their mass flows cancel."""
    if len(weights) != len(values):
        return None
    whole = sum(w for w, _ in weights)
    if abs(whole) <= 1e-6 * sum(m for _, m in weights):
        return None
    total = sum(v * w for v, (w, _) in zip(values, weights)) / whole
    tol = 1e-6 * max(max(abs(v) for v in values), 1e-300)
    return float(total) if min(values) - tol <= total <= max(values) + tol else None


def _table(qc, markers, values, op, difference, per, label, weights=()):
    if op == 'flowSplit':
        totals = np.sum(values, axis=0).tolist()
        columns = markers if per or len(markers) == 1 else []
        headers = ['Flow', *columns] + (['Total'] if len(markers) > 1 else [])
        rows = [[text] + [float(v[i]) for v in values[:len(columns)]] +
                ([totals[i]] if len(markers) > 1 else []) for i, text in enumerate(SPLIT_LABELS)]
        summary = ' · '.join(f'{k} {qc.fmt(v)}' for k, v in zip(SPLIT_LABELS, totals))
        return headers, rows, summary, SPLIT_LABELS, totals
    rows = [[name, v] for name, v in zip(markers, values)] if per or difference else []
    keys, series = list(markers), list(values)
    total_label = 'Total'
    if difference:
        total_label = f'Drop ({markers[0]} − {markers[1]})'
        total = values[0] - values[1]
        keys.append('Drop')
        series.append(total)
    elif len(values) == 1 or op in ADDITIVE:
        total = sum(values)
    elif op in EXTREMES:
        total = min(values) if op.startswith('minimum') else max(values)
    else:
        total = _common(values, weights) if op in AVERAGED else None
    if total is None:
        rows = rows or [[name, v] for name, v in zip(markers, values)]
        return ['Surface', 'Value'], rows, f'{len(markers)} values', keys, series
    rows.append([total_label, total])
    return ['Surface', 'Value'], rows, f'{label} = {qc.fmt(total)}', keys, series


def compute(window, options, *, overTime=False):
    from su2flow_ui.services.results_api import _quantity as qc
    from .quantity_flux import geometry
    context = 'Surface'
    try:
        sources = _sources(qc, options)
        markers = qc.uniqueLabels(name for name, _ in sources)
        has_cut = any(record is not None for _, record in sources)
        op = options.get('reportType') or 'areaWeightedAverage'
        if has_cut and op == 'heatTransferRate':
            raise ValueError('Wall heat transfer requires a verified boundary.')
        if has_cut and len(window.su2_blocks) > 1 and not options.get('region'):
            raise ValueError('Select the zone to sample.')
        combine = options.get('combine') or 'total'
        difference = combine == 'difference'
        if combine not in ('difference', 'total') or difference and (len(markers) != 2 or op == 'flowSplit'):
            raise ValueError('Choose Total, or choose Drop with two single-value boundaries.')
        if str(options.get('displayUnit') or '').strip() or options.get('weightField'):
            raise ValueError('Use native values and the boundary mass flux for weighting.')
        per = qc.flag(options.get('perSurface'), True)
        if not per and len(markers) > 1 and not difference and op not in ADDITIVE | AVERAGED | EXTREMES | {'flowSplit'}:
            raise ValueError('Enable Per surface for a non-additive multi-boundary quantity.')
        region = quantity_times.region(window, options)
        token = fields.field_token(options)
        unit = '-' if op in ('cov', 'uniformity') else ''
        series = []
        notes = []
        skipped = {}
        if has_cut:
            notes.append('Native point values on sampled cuts. Integrals use piecewise linear vertex weights.')
        if any(record is None for _, record in sources):
            notes.append('Native values at boundary vertices. Positive boundary flux points into the domain.')
        if op == 'heatTransferRate':
            notes.append('Positive heat enters the fluid. Fluid Heat_Flux is integrated with reversed sign.')
        for stamp, blocks in quantity_times.frames(window, options, overTime=overTime):
            values, weights = [], []
            if region not in blocks:
                context = 'Surface'
                raise ValueError(f'Zone {region} is unavailable at {stamp} s.')
            for marker, record in sources:
                if marker in skipped:
                    continue
                context = marker if stamp is None else f'{marker} at {stamp} s'
                if record is not None and len(window.su2_blocks) > 1:
                    context += f' in {region}'
                with np.errstate(over='raise', invalid='raise', divide='raise'):
                    grid = blocks[region]['internalMesh'].dataSet
                    if record is None:
                        if marker not in blocks[region]['boundary']:
                            raise ValueError('No such boundary in the selected zone.')
                        geo = geometry(window, region, blocks, marker)
                        if op == 'heatTransferRate':
                            unit = _heat_unit(window, marker, geo, notes)
                        value, label = _reduce(grid, token, geo, op, weights)
                    else:
                        from .quantity_sampled import sample
                        try:
                            grid, geo = sample(window, grid, record, token, op, region)
                            value, label = _reduce(grid, token, geo, op, weights)
                        except ValueError as exc:
                            # A cut surface that gives nothing leaves the others standing. A drop needs
                            # both, and a later time must have the surfaces of the first one.
                            if difference or len(sources) == 1 or series:
                                raise
                            skipped[marker] = str(exc)
                            continue
                        if op == 'areaNormalAverage':
                            label = label.removesuffix(' inward normal') + ' sampled normal'
                if not np.isfinite(value).all() or np.any(np.abs(value) >= 1e300):
                    raise ValueError('Non-finite surface result.')
                values.append(value)
                if geo.basis and geo.basis not in notes:
                    notes.append(geo.basis)
            if not values:
                context = next(iter(skipped))
                raise ValueError(skipped[context])
            kept = [marker for marker in markers if marker not in skipped]
            headers, rows, last, keys, data = _table(qc, kept, values, op, difference, per, label, weights)
            if any(isinstance(v, float) and not np.isfinite(v) for row in rows for v in row):
                raise ValueError('Surface totals must be finite.')
            time = None if stamp is None else float(stamp)
            if time is not None:
                series.append([time, *data])
        if pressure_level.blank(label):
            notes.append(pressure_level.NOTE)
        notes += run_units.axis_note(window, region, _dimension(blocks[region]['internalMesh'].dataSet))
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, ArithmeticError) as exc:
        raise qc.QuantityRefusal(f'{context} · {exc}') from exc
    notes += [f'{name} is left out: {why}' for name, why in skipped.items()]
    if unit and unit != '-':
        last += ' ' + unit
    result = qc.QuantityResult('surface', headers, [''] + [unit]*(len(headers)-1), rows, time=time,
                               notes=notes, lastValue=last)
    if op in FLOW:
        from . import quantity_flow_units
        kind='volume' if op=='volumeFlowRate' else 'mass'
        unit=quantity_flow_units.unit(window,kind)
        if unit:
            result.units=['']+[unit]*(len(headers)-1)
            quantity_flow_units.annotate(qc,result,op if op=='flowSplit' else label+' =')
        else:
            unit=quantity_flow_units.from_run(qc,window,result,kind,region)
    if difference:
        result.deltaRows = {len(rows) - 1}
    if op not in FLOW and op != 'heatTransferRate':
        from . import quantity_field_units
        quantity_field_units.surface(qc, window, result, grid, token, op, label, region,
                                     totalled=last != f'{len(kept)} values')
        unit = result.units[1]
    if last == f'{len(kept)} values' and op != 'flowSplit':
        notes.append(NO_COMMON)
    result.computedOverTime = len(series) > 1
    if series and (overTime or result.computedOverTime):
        result.seriesHeaders = ['Time', *keys]
        result.seriesUnits = ['s'] + [unit]*len(keys)
        from .quantity_field_units import scaled
        result.series = scaled(result, series, uniform=True)
    return result
