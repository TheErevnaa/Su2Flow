"""Keep authenticated SU2 quantity definitions in the original report store."""
from dataclasses import asdict
from functools import wraps

from su2flow_ui.services.results_api import results, reports
from su2flow_ui.services.results_api.errors import ResultsApiError
from su2flow_ui.view.results.workspace import quantity_forms as forms
from su2flow_ui.view.results.workspace.quantities_page import QuantitiesPage
from .desktop_quantities import KINDS, backend, evaluate, qc, report_types


def commands(window):
    class Store(reports.ReportsAPI):
        def validate(self, kind, options, *, region=''):
            # The inherited planner would require OpenFOAM patches and dictionaries.
            stored = reports._store_options(options)
            errors, warnings = reports._schema_errors(kind, stored)
            if stored.get('reportType') in dict(report_types(window, kind, stored)):
                errors = [e for e in errors if e['path'] != 'options.reportType']
            if kind == 'functionObject':
                from .quantity_function import NAMES
                if stored.get('key') in NAMES:
                    errors = [e for e in errors if e['path'] != 'options.key']
                else:
                    raise ValueError('Choose a function before saving.')
            if not errors:
                evaluate(window, kind, stored, qc.flag(stored.get('overTime')))
            return reports.ValidationReport(not errors, tuple(errors), tuple(warnings))

        def set(self, report_id, options_patch, *, if_match=None):
            if self.get(report_id).kind != 'functionObject':
                return super().set(report_id, options_patch, if_match=if_match)
            # The classic function object stores its summary separately. Clear it
            # in the same transaction as the change to the calculation inputs.
            from copy import deepcopy
            self._guard_mutation('REP-07')
            obj = reports._find(report_id)
            reports.check_etag(reports._record_of(obj).etag, if_match)
            merged = {**reports._fo_options(obj), **options_patch}
            stored = reports._store_options({k: v for k, v in merged.items() if v is not None})
            validation = self.validate('functionObject', stored)
            if not validation.ok:
                raise reports.ValidationError(errors=validation.errors)
            changed = deepcopy(obj)
            reports._write_fo(changed, stored)
            if 'lastValue' in options_patch:
                changed.lastValue = ''
            with reports.transaction():
                reports._manager().updateFunctionObjectReport(changed)
            return self.get(report_id)

    def operation(fn):
        @wraps(fn)
        def guarded(*args, **kwargs):
            for page in window.findChildren(QuantitiesPage):
                page.flushPending()
            try:
                return fn(*args, **kwargs)
            except ResultsApiError as exc:
                raise ValueError(str(exc)) from exc
        return guarded

    def refresh(*names, invalidate=True):
        for page in window.findChildren(QuantitiesPage):
            current = page.currentEntry()
            for name in names if invalidate else ():
                page._results_by_name.pop(name, None)
                page._lastValues.pop(name, None)
            if current and current.name in names:
                page._select(None)
            page.refresh()

    def get(store, id):
        record = store.get(id)
        backend(record.kind)
        return record

    def answer(record):
        # The saved value alone does not tell whether it belongs to the loaded data.
        from .quantity_provenance import record_options, state
        kind, options = record_options(reports._find(record.id))
        return dict(asdict(record), last_value_state=state(window, kind, options, cached=True))

    def check(kind, options, patch=False):
        from .quantity_contract import validate
        backend(kind)
        validate(kind, options, saved=True, patch=patch, report_types=report_types(window, kind, options))

    @operation
    def list_definitions():
        return [answer(r) for r in Store(results()).list() if r.kind in KINDS]

    def saved(id, if_match):
        record = get(Store(results()), id)
        reports.check_etag(record.etag, if_match)
        return record

    @operation
    def get_definition(id, if_match=None):
        return answer(saved(id, if_match))

    # Use the same validation, active solution and output formatting as ad hoc
    # requests. Never replay stored autosave paths or trust a cached lastValue.
    from .desktop_quantities import commands as calculations
    calculate = calculations(window)

    def options_of(record):
        # A saved force report keeps the directions it was saved with, not those of a new one.
        lift = dict(liftX='0', liftY='1', liftZ='0') if record.kind == 'force' else {}
        return {**lift, **record.options}

    def keep(record, options, data):
        """Store the value as Compute in the window does, so that the list and the scene text show it."""
        if not isinstance(data, dict) or not data.get('lastValue'):
            return
        from su2flow_ui.view.results.graphics import report_annotation
        from su2flow_ui.view.results.reports.report_runner import formatValue
        from .quantity_provenance import stamp
        values = dict(options)
        stamp(window, record.kind, values)
        values = {k: v for k, v in values.items() if k in ('su2Source', 'su2Run')}
        values['lastValue'] = str(data['lastValue'])
        if data.get('time') is not None:
            values['lastTime'] = formatValue(data['time'])
        obj = reports._find(record.id)
        with reports.transaction():
            if record.store == 'functionObject':
                from .quantity_function_store import extras
                obj.lastValue = values.pop('lastValue')
                obj._su2flow_options = {**extras(obj), **values}
                reports._manager().updateFunctionObjectReport(obj)
            else:
                obj.options = {**obj.options, **values}
                reports._manager().updateReportDefinition(obj)
        refresh(record.name, invalidate=False)
        report_annotation.notify(record.name, str(data['lastValue']))

    @operation
    def compute_saved(id, if_match=None, over_time=None):
        record = saved(id, if_match)
        options = options_of(record)
        data = calculate['reports.quantity.compute'](record.kind, options, over_time)
        keep(record, options, data)
        return data

    @operation
    def export_saved(id, if_match=None, over_time=None, format=None):
        record = saved(id, if_match)
        return calculate['reports.quantity.export'](record.kind, options_of(record), over_time, format)

    def listed(kind, options):
        """Store field names the way the form lists them, so that it shows them."""
        if kind == 'functionObject' or not (options.get('field') or options.get('fields')):
            return options
        from .desktop_quantities import options_for
        from .quantity_point import as_choice
        try:
            choices = options_for(window, kind, 'field', options)
        except ValueError:
            return options
        out = dict(options)
        if out.get('field'):
            out['field'] = as_choice(choices, out['field'], out.get('fieldComponent') or '')
        if isinstance(out.get('fields'), str):
            out['fields'] = ' '.join(as_choice(choices, word) for word in qc.words(out['fields']))
        return out

    @operation
    def create(kind, options, name=None):
        check(kind, options)
        options = listed(kind, options)
        defaults = {'fields': ''} if kind == 'functionObject' else forms.defaults(kind)
        if kind == 'force':
            defaults.update(backend(kind).defaults(window, options))
        record = Store(results()).create(kind, {**defaults, **options}, name=name)
        refresh(record.name)
        return answer(record)

    @operation
    def update(id, options, if_match=None):
        store = Store(results())
        previous = get(store, id)
        check(previous.kind, options, patch=True)
        options = listed(previous.kind, options)
        presentation = {'title', 'includeInCaseReport', 'preview', 'exportPrecision',
                        'exportHeader', 'exportUnits', 'exportFormat'}
        invalidate = not set(options).issubset(presentation)
        patch = dict(options, lastValue=None, lastTime=None, su2Source=None, su2Run=None) if invalidate else options
        record = store.set(id, patch, if_match=if_match)
        refresh(previous.name, invalidate=invalidate)
        from . import quantity_annotations
        quantity_annotations.refresh()
        return answer(record)

    @operation
    def rename(id, name, if_match=None):
        store = Store(results())
        previous = get(store, id)
        record = store.rename(id, name, if_match=if_match)
        refresh(previous.name, record.name)
        return answer(record)

    @operation
    def duplicate(id, name=None, if_match=None):
        store = Store(results())
        previous = get(store, id)
        reports.check_etag(previous.etag, if_match)
        copy = store.duplicate(id, name=name)
        refresh(copy.name)
        return answer(copy)

    @operation
    def show_in_scene(id, corner='top-left', size=16):
        from su2flow_ui.view.results.graphics import report_annotation, scene_tools
        from su2flow_ui.view.results.workspace.graphics_viewport_host import GraphicsViewportHost
        record = get(Store(results()), id)
        if corner not in scene_tools.CORNER_KEYS or type(size) is not int or not 1 <= size <= 256:
            raise ValueError('Choose a scene corner and a whole font size from 1 to 256.')
        views = [host.currentView() for host in window.findChildren(GraphicsViewportHost)]
        available = [v for v in views if getattr(v,'_graphic',None) is not None]
        if len(available) != 1:
            raise ValueError('Open a graphic on the active Results canvas first.')
        view = available[0]
        reason = report_annotation.addReportLine(view,record.name,corner,size)
        if reason:
            raise ValueError(reason)
        return dict(id=record.id,graphic=str(view._graphic.uuid),name=record.name,
                    value=report_annotation.valueOf(record.name))

    @operation
    def remove(id, if_match=None, policy='refuse', confirm=False):
        if confirm is not True:
            raise ValueError('This removes the saved report and cannot be undone. Set confirm to true to proceed.')
        store = Store(results())
        previous = get(store, id)
        store.remove(id, if_match=if_match, policy=policy)
        refresh(previous.name)
        return dict(removed=previous.id)

    return {'reports.quantity.list': list_definitions, 'reports.quantity.get': get_definition,
            'reports.quantity.compute_saved': compute_saved, 'reports.quantity.export_saved': export_saved,
            'reports.quantity.create': create,
            'reports.quantity.update': update, 'reports.quantity.rename': rename,
            'reports.quantity.show_in_scene': show_in_scene,
            'reports.quantity.duplicate': duplicate, 'reports.quantity.remove': remove}
