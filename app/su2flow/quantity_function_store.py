"""Persist portable Function object settings in the existing CoreDB report XML.

The reports branch permits extension children (su2flow.cfg.xsd, lines 8746–8750).
Never import local file paths, automatic export switches or calculation inputs
from display properties. Original report fields remain authoritative.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

_TAG = 'su2flowOptions'
_FLAGS = frozenset(('includeInCaseReport', 'preview', 'overTime', 'exportHeader', 'exportUnits'))
KEYS = _FLAGS | {'title', 'exportPrecision', 'exportFormat', 'displayUnit', 'lastTime', 'su2Source',
                 'referenceTemperature'}


def _portable(options):
    # The form uses strings. Keep even empty values, which explicitly clear a title
    # or unit. None means the property was deleted by a patch.
    return {k: str(v) for k,v in options.items() if k in KEYS and v is not None}


def extras(cfg):
    """Return an independent string map for ReportManager and the case exporter."""
    return _portable(getattr(cfg, '_su2flow_options', {}))


def _install_duplicate(Config, reports):
    """Supply only the metadata missed by the three original copy constructors."""
    from su2flow_ui.commands.workspace import page_rules
    from su2flow_ui.view.results.workspace import results_workspace_page as workspace

    source = ContextVar('su2flow_function_copy_source', default=None)
    original_new = Config.new.__func__
    api_copy = reports.ReportsAPI.duplicate
    command_copy = page_rules.duplicate_function_object_report
    local_copy = workspace._duplicateFunctionObjectReportLocal

    @contextmanager
    def copying(report):
        token = source.set(report)
        try:
            yield
        finally:
            source.reset(token)

    @wraps(original_new)
    def new(cls, functionObjectKey):
        report = source.get()
        if report is None:
            return original_new(cls, functionObjectKey)
        # Consume the scope before callbacks can create unrelated definitions.
        # Resolve a UUID only after the original mutation and name guards ran.
        source.set(None)
        if not isinstance(report, Config):
            report = reports._find(report)
        cfg = original_new(cls, functionObjectKey)
        if isinstance(report, Config) and report.functionObjectKey == functionObjectKey:
            cfg._su2flow_options = extras(report)
            cfg._su2flow_options.pop('lastTime', None)
            cfg._su2flow_options.pop('su2Source', None)
        return cfg

    @wraps(api_copy)
    def duplicate(api, report_id, *, name=None):
        with copying(report_id):
            return api_copy(api, report_id, name=name)

    @wraps(command_copy)
    def command(values):
        with copying(values.get('report')):
            return command_copy(values)

    @wraps(local_copy)
    def local(page, report):
        with copying(report):
            return local_copy(page, report)

    Config.new = classmethod(new)
    reports.ReportsAPI.duplicate = duplicate
    page_rules.duplicate_function_object_report = command
    workspace._duplicateFunctionObjectReportLocal = local


def install():
    from su2flow_ui.base.graphic.props_xml import propsFromElement, propsToElement
    from su2flow_ui.base.report.report import FunctionObjectReportConfiguration as Config, ReportManager
    from su2flow_ui.commands.results_reports import ops
    from su2flow_ui.commands.workspace import quantity_ops
    from su2flow_ui.services.results_api import reports
    from su2flow_ui.view.results.workspace import quantities_page as page

    if getattr(Config.toElement, '_su2flow_options', False):
        return

    read, write = Config.fromElement, Config.toElement
    ui_read, api_read = page._foOptions, reports._fo_options
    typed = reports._typed
    dialog_config = ops._fo_config
    entries = page.ProjectStore.entries

    @wraps(read)
    def from_element(element):
        cfg = read(element)
        cfg._su2flow_options = _portable(propsFromElement(element, _TAG))
        return cfg

    @wraps(write)
    def to_element(cfg):
        element = write(cfg)
        options = extras(cfg)
        if options:
            element.append(propsToElement(_TAG, options))
        return element

    def capture(original):
        @wraps(original)
        def writer(cfg, o):
            result = original(cfg, o)
            cfg._su2flow_options = _portable(o)
            return result
        return writer

    @wraps(dialog_config)
    def classic_dialog(report):
        # The separate dialog constructs a fresh config and sends only legacy
        # fields. Carry its own stored settings through that replacement.
        cfg = dialog_config(report)
        if report.get('uuid'):
            old = next((r for r in ReportManager.getFunctionObjectReports() if r.uuid == cfg.uuid), None)
            if old is not None:
                cfg._su2flow_options = extras(old)
                if api_read(old) != api_read(cfg):
                    cfg._su2flow_options.pop('lastTime', None)
                    cfg._su2flow_options.pop('su2Source', None)
                    cfg.lastValue = ''
        return cfg

    @wraps(ui_read)
    def ui_options(cfg):
        return {**ui_read(cfg), **extras(cfg)}

    @wraps(api_read)
    def api_options(cfg):
        return {**api_read(cfg), **extras(cfg)}

    @wraps(typed)
    def typed_options(kind, options):
        values = typed(kind, options)
        # Preview belongs to the original form but is absent from COMMON_OPTIONS.
        if kind == 'functionObject' and str(values.get('preview')).lower() in reports.BOOL_TEXT:
            values['preview'] = reports.qc.flag(values['preview'])
        return values

    @wraps(entries)
    def stored_entries(store):
        # ProjectStore.save also caches the old summary in memory. Don't let
        # that shadow the current XML after API edits or undo/redo.
        for values in store._foExtras.values():
            for key in KEYS | {'lastValue'}:
                values.pop(key, None)
        return entries(store)

    _install_duplicate(Config, reports)
    to_element._su2flow_options = True
    Config.fromElement = staticmethod(from_element)
    Config.toElement = to_element
    quantity_ops.write_fo = capture(quantity_ops.write_fo)
    page.ProjectStore._writeFo = staticmethod(capture(page.ProjectStore._writeFo))
    reports._write_fo = capture(reports._write_fo)
    ops._fo_config = classic_dialog
    page._foOptions = ui_options
    reports._fo_options = api_options
    reports._typed = typed_options
    page.ProjectStore.entries = stored_entries
