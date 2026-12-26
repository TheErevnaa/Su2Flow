"""SU2 bindings for the original Quantities page and authenticated desktop commands."""
from dataclasses import asdict
from . import quantity_state, quantity_contract
from su2flow_ui.services.results_api import _quantity as qc

KINDS = ('point', 'volume', 'surface', 'flux', 'force', 'collateral', 'functionObject')


def backend(kind):
    if kind == 'functionObject':
        from . import quantity_function
        return quantity_function
    if kind == 'collateral':
        from . import quantity_collateral
        return quantity_collateral
    if kind == 'point':
        from . import quantity_point
        return quantity_point
    if kind == 'volume':
        from . import quantity_volume
        return quantity_volume
    if kind == 'surface':
        from . import quantity_surface
        return quantity_surface
    if kind == 'flux':
        from . import quantity_flux
        return quantity_flux
    if kind == 'force':
        from . import quantity_force
        return quantity_force
    raise qc.QuantityRefusal('Choose a point, volume, surface, flux, force, collateral or function quantity.')


def context(window):
    import su2_results
    if not su2_results.active(window):
        raise qc.QuantityRefusal('Load a mesh and solution first.')
    region = su2_results.region(window)
    return region, window.su2_blocks[region]


def report_context(window, kind, options):
    region, blocks = context(window)
    if kind == 'surface' and isinstance(options, dict) and options.get('region'):
        from .quantity_times import region as resolve
        region = resolve(window, options)
        blocks = window.su2_blocks[region]
    return region, blocks


def report_types(window, kind, options=None):
    from su2flow_ui.view.results.workspace import quantity_forms as forms
    if kind not in ('volume', 'surface'):
        return []
    types = list(forms._volumeTypes() if kind == 'volume' else forms._surfaceTypes())
    types.append(('stdDev', 'Standard deviation'))
    if kind == 'surface':
        _, blocks = report_context(window, kind, options)
        grid = blocks['internalMesh'].dataSet
        if grid.GetPointData().HasArray('Heat_Flux'):
            types.append(('heatTransferRate', 'Heat transfer (W/m in 2D, W in 3D)'))
    return types


def options_for(window, kind, key, options=None):
    from .quantity_times import seconds
    region, blocks = report_context(window, kind, options)
    if kind == 'force':
        if key == 'field':
            return []
        if key in ('boundaries', 'snap'):
            return backend(kind).boundary_choices(window)
        return [(t, t) for t in backend(kind).seconds(window)]
    if key == 'reportType':
        return report_types(window, kind, options)
    if key in ('field', 'fields'):
        return backend(kind).field_choices(blocks['internalMesh'].dataSet)
    if key in ('patches', 'surfaces'):
        from urllib.parse import quote
        items = [('boundary:' + quote(name, safe=''), name) for name in blocks['boundary']]
        if key == 'surfaces':
            items.extend(backend(kind).scaffold_choices(blocks['internalMesh'].dataSet))
        return items
    if key == 'region':
        return [(region, region)] + ([(r, r) for r in window.su2_blocks if r != region] if kind == 'surface' else [])
    if key == 'snap':
        return [(name, name) for name in blocks['boundary']]
    if key == 'over':
        from .cgns_sections import items
        return items(window)
    return [(t, t) for t in seconds(window)]


def evaluate(window, kind, options, over_time):
    context(window)
    if not isinstance(options, dict) or type(over_time) is not bool:
        raise qc.QuantityRefusal('Supply a quantity options object and a boolean over_time.')
    try:
        settings = dict(options) if kind in ('collateral', 'functionObject') else {'timeMode': 'latest', **options}
        over_time = over_time or settings.get('timeMode') == 'range'
        result = quantity_state.compute(backend(kind), window, settings, over_time)
    except ValueError as exc:
        raise qc.QuantityRefusal(str(exc)) from exc
    result.computedOverTime = over_time
    return result


def install():
    from su2flow_ui.app import app
    from su2flow_ui.view.results.workspace import quantity_forms as forms
    if getattr(qc.compute, 'su2flow', False):
        return
    from . import quantity_readability, quantity_surface_choices
    quantity_surface_choices.install()
    quantity_readability.install()
    quantity_state.install()
    from . import quantity_scaffold_state
    quantity_scaffold_state.install()
    from . import quantity_function_form
    quantity_function_form.install()
    from . import quantity_function_store, quantity_case_export
    quantity_function_store.install()
    quantity_case_export.install()
    from . import quantity_boundaries
    quantity_boundaries.install(qc, app)
    original = qc.compute
    inherited = qc.collateralAvailability

    def available():
        if getattr(app.window, 'su2_document', None) is not None:
            return backend('collateral').availability(app.window)
        return inherited()

    qc.collateralAvailability = available
    from su2flow_ui.services.results_api import _quantity_p4
    from .desktop_rotating import zones, zones_note
    _quantity_p4.mrfZones = lambda: zones(app.window)
    _quantity_p4.mrfZonesNote = lambda: zones_note(app.window)

    async def compute(kind, options, *, overTime=False):
        if getattr(app.window, 'su2_document', None) is not None:
            backend(kind)  # Never route an SU2 report through an inherited solver planner.
            from .volume_service import report
            result = await report(app.window, kind, options, overTime)
            if kind == 'collateral':
                from .collateral_publication import publish
                try:
                    names = publish(app.window, options)
                except ValueError as exc:
                    result.notes.append(f'Viewport fields unavailable · {exc}')
                else:
                    if names:
                        result.notes.append('Temporary viewport fields · ' + ', '.join(names))
            if result.lastValue:
                from .quantity_provenance import stamp
                stamp(app.window, kind, options)
            return result
        return await original(kind, options, overTime=overTime)

    def bind(kind, factory):
        def spec():
            rows = factory()
            if getattr(app.window, 'su2_document', None) is not None:
                for row in rows:
                    if kind == 'collateral' and row.key == 'fields':
                        reasons = available()
                        row.disabled = lambda key: reasons.get(key, '')
                    if kind == 'force' and row.key == 'reference':
                        row.info = lambda _: backend('force').reference_text(app.window)
                    if kind == 'force' and row.key == 'pitchAxisUsed':
                        row.info = lambda data: qc.pitchAxisStatement(
                            backend('force').turns(data, backend('force').dimension(app.window)))
                    if row.key in ('boundaries', 'field', 'fields', 'snap', 'over', 'timeValue', 'timeRange',
                                   'surfaces', 'patches', 'region', 'reportType'):
                        row.options = lambda key=row.key: choices(key)
                        if kind == 'surface' and row.key == 'region':
                            row.disabled = lambda _: len(getattr(app.window, 'su2_blocks', {}) or {}) < 2
            return rows

        def choices(key):
            try:
                return options_for(app.window, kind, key)
            except ValueError:
                return []
        return spec

    original_over = forms.QuantityForm._over

    def over(form, row):
        if form._kind == 'volume' and getattr(app.window, 'su2_document', None) is not None:
            available = row.options

            def sections():
                choices = available()
                token = form.data.get('volumeId')
                if token and token not in {key for key, _, _ in choices}:
                    # The original combo selects its first item when a stored ID disappears.
                    # Keep the stale choice visible and let Compute explain the mismatch.
                    return [(token, 'Missing mesh section', False), *choices]
                return choices
            row.options = sections
        original_over(form, row)

    forms.QuantityForm._over = over
    plain = forms.newDefaults
    forms.newDefaults = lambda kind: {**plain(kind), **(backend(kind).defaults(app.window) if kind == 'force' else {})}
    for kind in KINDS:
        if kind != 'functionObject':
            forms.SPECS[kind] = bind(kind, forms.SPECS[kind])
    compute.su2flow = True
    qc.compute = compute


def commands(window):
    def catalogue():
        from su2flow_ui.view.results.workspace.quantities_page import QUANTITY_TYPES
        return [dict(kind=k, label=label, supported=k in KINDS, reason='') for k, label in QUANTITY_TYPES]

    def schema(kind, options=None):
        from su2flow_ui.view.results.workspace import quantity_forms as forms
        provider = backend(kind)
        region, blocks = report_context(window, kind, options)
        settings = {}
        restrictions = {}
        if options is not None:
            from .quantity_surface_choices import _reasons
            types = report_types(window, kind, options)
            settings = quantity_contract.validate(kind, options, report_types=types)
            if kind == 'surface':
                reasons = _reasons(window, settings, types)
                restrictions = {key: reasons[key] for key, _ in types if key in reasons}
        function = kind == 'functionObject'
        fixed = function or kind == 'collateral'
        defaults, inputs = forms.newDefaults(kind), quantity_contract.schema(kind, report_types(window, kind, options))
        if kind == 'force':
            # A request without directions gets the same ones as a new report, see run().
            for table in inputs.values():
                for key in table.keys() & defaults.keys():
                    table[key]['default'] = defaults[key]
        if function:
            defaults = dict(defaults, fields='')
        if not fixed:
            defaults = dict(defaults, timeMode='latest')
        choices = (provider.field_choices(blocks['internalMesh'].dataSet, key=settings.get('key', 'fieldMinMax'))
                   if function else options_for(window, kind, 'field', options))
        return dict(kind=kind, supported=True, defaults=defaults, region=region,
                    **({'regions':list(window.su2_blocks)} if kind=='surface' else {}),
                    preview=provider.preview(window,settings) if function and settings.get('key') else '',
                    functions=list(provider.NAMES.items()) if function else [],
                    inputs=inputs,
                    unavailable_report_types=restrictions,
                    unavailable=backend(kind).availability(window) if fixed else {},
                    surfaces=options_for(window,kind,'surfaces',options) if kind == 'surface' else [],
                    reference=backend(kind).reference_text(window) if kind=='force' else '',
                    cell_sections=[dict(id=k,name=n) for k,n,whole in options_for(window,kind,'over')
                                   if not whole] if kind=='volume' else [],
                    selections=qc.cellSelectionItems() if kind=='volume' else [],
                    report_types=report_types(window, kind, options), time_modes=[] if fixed else ['latest','time','range'],
                    compute_time_modes=[] if fixed else ['latest','current','time','range'],
                    fields=choices,
                    markers=[] if fixed else options_for(window, kind, 'patches' if kind in ('surface', 'flux') else 'snap',options),
                    times=[] if kind=='collateral' else [t for t, _ in options_for(window, kind, 'timeValue')])

    def run(kind, options, over_time=None):
        backend(kind)
        options = quantity_contract.validate(kind, options, report_types=report_types(window, kind, options))
        if kind == 'force':
            options = {**backend(kind).defaults(window, options), **options}
        if over_time is None and isinstance(options, dict):
            over_time = qc.flag(options.get('overTime'), False)
        return evaluate(window, kind, options, over_time)

    def compute(kind, options, over_time=None):
        result = run(kind, options, over_time)
        data = dict(asdict(result), computedOverTime=result.computedOverTime)
        for key in ('cellSelection', 'cellSelectionSeries', 'cellSection'):
            if hasattr(result, key):
                data[key] = getattr(result, key)
        return data

    def export(kind, options, over_time=None, format=None):
        result = run(kind, options, over_time)
        fmt = format if format is not None else options.get('exportFormat', 'csv')
        if fmt not in ('csv', 'txt', 'md'):
            raise ValueError('Choose csv, txt or md.')
        raw = str(options.get('exportPrecision', 6))
        if not raw.isdecimal() or not 1 <= int(raw) <= 17:
            raise ValueError('Choose an export precision between 1 and 17.')
        table = result.exportTable(result.computedOverTime)
        header = qc.flag(options.get('exportHeader'), True)
        text = qc.exportText(*table, fmt_=fmt, precision=int(raw), header=header,
                             unitsRow=qc.flag(options.get('exportUnits'), True))
        if header:
            from .report_export import headed, heading
            text = headed(text, fmt, heading(window, kind, options, result))
        return dict(format=fmt, text=text)

    return {'reports.quantity.catalogue': catalogue, 'reports.quantity.schema': schema, 'reports.quantity.compute': compute,
            'reports.quantity.export': export}
