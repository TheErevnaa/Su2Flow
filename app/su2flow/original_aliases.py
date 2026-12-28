"""Second names for operations SU2Flow offers under another name, and the old ids that still run.

An alias keeps the name and the arguments of the original command and hands the work to the
SU2 operation through Commands.execute, so the checks, the pending-edit rule and the confirm
of that operation still apply. An alias never supplies confirm or an etag by itself.
Commands whose meaning, required arguments or values differ have no alias:
verification/migration-22/round4/signatures.md lists them.
"""
from dataclasses import dataclass
from hashlib import sha256
from inspect import Parameter, Signature, iscoroutine, signature
import json

from .desktop_classic_api import Route, _call, _parameter, _plots, _route, _part, contract
from .operation_descriptions import argument
from .result_contracts import result_contract


@dataclass(frozen=True)
class Alias:
    call: object                  # call(ctx, values) returns the result or a coroutine
    fixed: tuple = ()             # original arguments that only take their original default
    confirm: bool = False         # the SU2 operation asks for confirm, the original did not
    notes: tuple = ()             # (argument, description)
    result: object = None         # result schema when it is not the original one


class Context:
    def __init__(self, window, execute):
        self.window, self.execute = window, execute

    @property
    def job(self):
        return self.window.su2_job


def _then(value, change):
    """Apply change to a result now, or when the operation has finished."""
    if not iscoroutine(value):
        return change(value)

    async def later():
        return change(await value)
    return later()


def to(target, change=None, **names):
    """Call one SU2 operation. names maps original argument names to SU2 names."""
    def call(ctx, values):
        value = ctx.execute(target, **{names.get(k, k): v for k, v in values.items()})
        return value if change is None else _then(value, change)
    call.target = target
    return call


# ------------------------------------------------------------------ reads of the window
def _active(ctx, values):
    return bool(ctx.job.active)


def _ended(ctx, values):
    return not ctx.job.active and ctx.job.phase == 'Finished'


def _busy(ctx, values):
    return bool(ctx.job.active or getattr(ctx.window, 'su2_transform_busy', False))


PHASES = {'Idle': 'IDLE', 'Finished': 'RUN_COMPLETED', 'Failed': 'RUN_FAILED', 'Interrupted': 'RUN_FAILED', 'Cancelled': 'STOPPED',
          'Stopping': 'STOPPING'}


def _run_state(ctx, values):
    job = ctx.job
    if not job.active:
        return PHASES.get(job.phase, 'IDLE')
    if job.phase == 'Stopping':
        return 'STOPPING'
    ranks = job.files.report.get('ranks', 1) if job.files else 1
    return 'PARALLEL_RUNNING' if ranks > 1 else 'SERIAL_RUNNING'


def _case_status(ctx, values):
    """The SolverStatus number the run page shows (desktop_run.Job.refresh)."""
    return 2 if ctx.job.active else {'Failed': 4, 'Interrupted': 4, 'Finished': 3}.get(ctx.job.phase, 0)


def _loaded(window):
    import su2_results
    return su2_results.active(window)


def _times(ctx, values=None):
    return [str(t) for t in ctx.execute('results.times')['seconds']]


def _result_times(ctx, values):
    return [t for t in _times(ctx) if float(t) != 0]


def _latest(ctx, values):
    return (_times(ctx) or ['0'])[-1]


def _has_results(ctx, values):
    if _loaded(ctx.window) and getattr(ctx.window, 'su2_solution', None) is not None:
        return True
    status = ctx.job.status()
    return any(status[name] for name in ('output', 'zone_outputs', 'heat_outputs', 'inlet_outputs', 'flow_outputs'))


def _regions(ctx, values=None):
    return list(ctx.window.su2_blocks) if _loaded(ctx.window) else []


def _project_open(ctx, values):
    from su2flow_ui.coredb import coredb
    return bool(coredb.loaded())


async def _app_state(ctx, values):
    # The base shell does not count SU2 runs. Add the SU2 job.
    state = await _call('app.state', {})
    running = bool(ctx.job.active)
    return dict(state, solver_running=bool(state['solver_running'] or running), busy=bool(state['busy'] or running))


def _field(ctx, values):
    fields = ctx.execute('catalogue.get')['fields']
    if values['field'] not in fields:
        raise ValueError(f"{values['field']} is not an SU2 8.6.0 option. Read catalogue.get for the names.")
    return fields[values['field']]


def _catalogue_hash(ctx, values):
    text = json.dumps(ctx.execute('catalogue.get'), sort_keys=True, separators=(',', ':'), default=str)
    return sha256(text.encode('utf8')).hexdigest()


def _validate(issues):
    return dict(valid=not any(i['severity'] == 'error' for i in issues), issues=[i['message'] for i in issues])


# ------------------------------------------------------------------ edits
def _stop(ctx, values):
    if values.pop('write_now', False) is not False:
        raise ValueError('SU2Flow cannot make a running SU2 8.6.0 solver write at once. Set write_now to false: '
                         'the files already written are kept.')
    return ctx.execute('run.cancel', **values)


def _report_list(ctx, values):
    rows = ctx.execute('reports.quantity.list')
    return rows if values['kind'] is None else [r for r in rows if r['kind'] == values['kind']]


def _report_removed(row):
    return dict(op_id='REP-10', committed=True, removed=row['removed'])


def _confirmed(values):
    if values.pop('confirm', False) is not True:
        raise ValueError('Set confirm to true to proceed.')


def _report_remove(ctx, values):
    _confirmed(values)
    values['id'] = values.pop('report_id')
    return _then(ctx.execute('reports.quantity.remove', confirm=True, **values), _report_removed)


def _report_delete(ctx, values):
    _confirmed(values)
    record = ctx.execute('reports.quantity.get', id=values['report'])
    ctx.execute('reports.quantity.remove', id=record['id'], confirm=True)
    return dict(report=record['id'], name=record['name'], store=record['store'], kind=record['kind'], removed=True)


def _definition(record):
    return dict(uuid=record['id'], name=record['name'], kind=record['kind'])


async def _plot_delete(ctx, values):
    state = await _later(ctx.execute('workspace.plot_editor.state'))
    name = next((p['name'] for p in state['plots'] if p['plot'] == values['plot']), None)
    done = await _later(ctx.execute('workspace.plot_editor.delete', **values))
    return dict(removed=done['removed'], name=name)


async def _later(value):
    return await value if iscoroutine(value) else value


def _references(rows):
    out = []
    for r in rows:
        row = dict(kind=r['kind'], id=r['id'], name=r['name'])
        if row not in out:
            out.append(row)       # one line per user, although it may use the surface in two places
    return out


# ------------------------------------------------------------------ the Plots editor
def _experiment(ctx, values):
    """Off, on with the data already attached, or on with a two-column table of the current run."""
    on, path = values['on'], values['path']
    if not isinstance(on, bool):
        raise ValueError('on must be true or false.')
    if getattr(ctx.window, 'su2_transform_busy', False):
        from .desktop_api import project_busy
        raise ValueError(project_busy(ctx.window) or 'Wait for the mesh transform to finish.')
    _plots(ctx.window, values)
    host = _part('plot_editor')
    editor = host.editor
    if path is None:
        from .plot_experiment import _ref
        if on and _ref(editor._experimentFile or '') is None:
            raise ValueError('No comparison data is attached to this plot. Name a table of the current SU2 run as '
                             'path, or use results.experiment.import with its columns.')
        return host.experimentSet(on)
    if not on:
        raise ValueError('Omit path when on is false.')
    from .plot_experiment import _run_table
    columns = list(_run_table(ctx.window, path))
    if len(columns) != 2:
        raise ValueError(f'{path} has {len(columns)} columns. Choose X and Y with results.experiment.import.')
    return _then(ctx.execute('results.experiment.import', name=path, x=columns[0], y=columns[1]),
                 lambda row: dict(on=True, file=row['file']))


# ------------------------------------------------------------------ the table
_TEXT = dict(type='string')
_CANCELLED = dict(type='object', required=['requested', 'status'], description=(
    'requested is true when the stop was requested. Else reason says why not. status is the answer of run.status.'),
    properties=dict(requested=dict(type='boolean'), reason=dict(type=['string', 'null']),
                    status=dict(type='object')))
_CONFIRM_STOP = ('confirm', 'Set true to stop the active SU2 job. Files already written are kept.')
_ID = ('report_id', 'Report UUID from results.reports.list.')
_PLOT_TABLE = ('path', 'Name of a two-column CSV listed by run.tables for the current SU2 run. '
                       'Null uses the data already attached to the plot.')


def _bool(text):
    return dict(type='boolean', description=text)


def _names(text):
    return dict(type='array', items=_TEXT, description=text)


ALIASES = {
    # state of the project and the run
    'app.state': Alias(_app_state),
    'project.is_open': Alias(_project_open, result=_bool('True when a project is open.')),
    'run.solver_active': Alias(_active, result=_bool('True while an SU2 job is prepared, runs or stops.')),
    'run.solver_running': Alias(_active, result=_bool('True while an SU2 job is prepared, runs or stops.')),
    'run.solver_ended': Alias(_ended, result=_bool('True when the last SU2 job of this session finished.')),
    'workflow.busy': Alias(_busy, result=_bool('True while an SU2 job or a mesh transform is active.')),
    'workflow.run_state': Alias(_run_state, result=dict(type='string', enum=[
        'IDLE', 'SERIAL_RUNNING', 'PARALLEL_RUNNING', 'RUN_COMPLETED', 'RUN_FAILED', 'STOPPED', 'STOPPING'],
        description='State of the SU2 job, such as IDLE, SERIAL_RUNNING or STOPPING.')),
    'case.status': Alias(_case_status, result=dict(type='integer', enum=[0, 2, 3, 4], description=(
        '0 none, 2 running, 3 ended, 4 error. State 1, waiting, belongs to batch cases.'))),
    'run.stop': Alias(_stop, confirm=True, result=_CANCELLED, notes=(
        _CONFIRM_STOP, ('write_now', 'Only false. SU2Flow cannot make a running SU2 8.6.0 solver write at once.'))),
    'workflow.cancel': Alias(_stop, confirm=True, result=_CANCELLED, notes=(_CONFIRM_STOP,)),
    # results on the desktop
    'case.times': Alias(_times, result=_names('Times of the loaded result in seconds. Empty for a steady result.')),
    'case.result_times': Alias(_result_times, result=_names('Times of the loaded result in seconds, without zero.')),
    'case.latest_time': Alias(_latest, result=dict(type='string', description=(
        'Last time of the loaded result in seconds. 0 when it holds no times.'))),
    'case.has_results': Alias(_has_results, result=_bool(
        'True when an SU2 result is loaded or the last job left a result file.')),
    'case.regions': Alias(_regions, result=_names('Names of the loaded SU2 mesh zones.')),
    'mesh.quality.regions': Alias(lambda ctx, values: dict(regions=_regions(ctx)), result=dict(
        type='object', required=['regions'], properties=dict(regions=_names('Zone names that mesh.quality accepts.')))),
    # options
    'catalogue.hash': Alias(_catalogue_hash, result=dict(
        type='string', description='SHA-256 of the answer of catalogue.get. It changes when options or commands change.')),
    'fields.describe': Alias(_field, notes=(('field', 'SU2 option name from catalogue.get.'),)),
    'case_tools.validate': Alias(to('config.validate', _validate), result=dict(
        type='object', required=['valid', 'issues'], properties=dict(
            valid=_bool('True when no issue is an error.'), issues=_names('Text of every error, warning and note.')))),
    # quantity reports
    'results.reports.list': Alias(_report_list, notes=(('kind', 'List this report kind only. Null lists all.'),)),
    'results.reports.get': Alias(to('reports.quantity.get', report_id='id'), notes=(_ID,)),
    'results.reports.create': Alias(to('reports.quantity.create')),
    'results.reports.set': Alias(to('reports.quantity.update', report_id='id', options_patch='options'),
                                 notes=(_ID,)),
    'results.reports.rename': Alias(to('reports.quantity.rename', report_id='id'), notes=(_ID,)),
    'results.reports.duplicate': Alias(to('reports.quantity.duplicate', report_id='id'), notes=(_ID,)),
    'results.reports.remove': Alias(_report_remove, notes=(_ID,), result=dict(
        type='object', required=['op_id', 'committed', 'removed'],
        properties=dict(op_id=_TEXT, committed=dict(type='boolean'), removed=_TEXT),
        description='removed is the UUID of the removed report.')),
    'results.reports.case_report_document': Alias(to('reports.case.preview'), fixed=('case_dir', 'reader')),
    'workspace.quantities.definition.add': Alias(to('reports.quantity.create', _definition)),
    'workspace.report.delete': Alias(_report_delete),
    # surfaces and cell selections
    'results.surfaces.references': Alias(to('results.scaffolds.references', _references)),
    'results.cell_selections.evaluate_job': Alias(to('results.cell_selections.evaluate')),
    'results.cell_selections.report_job': Alias(to('results.cell_selections.report')),
    # plots
    'workspace.plot.delete': Alias(_plot_delete),
    'workspace.plot_editor.experiment.set': Alias(_experiment, notes=(_PLOT_TABLE,)),
}

TEMPLATE_KEYS = ('title', 'author', 'org', 'notes', 'sections', 'format', 'paper', 'name', 'media', 'open')


def new_template(window, values):
    """The case report page saves templates for every project. The API adds one and replaces none."""
    from su2flow_ui.commands.results_reports.templates import TemplateStore
    name, choices = values['name'], values['choices']
    if not isinstance(name, str) or not name.strip():
        raise ValueError('Supply a template name.')
    if not isinstance(choices, dict) or not choices:
        raise ValueError('Supply the report choices as an object.')
    unknown = sorted(set(choices) - set(TEMPLATE_KEYS))
    if unknown:
        raise ValueError(f'{unknown[0]} is not accepted. Use {", ".join(TEMPLATE_KEYS)}.')
    if name.strip() in TemplateStore().names():
        raise ValueError('A template with that name exists. Choose another name.')


# Base commands that work on SU2 projects unchanged, called through the same guards as desktop_classic_api.
# The image is a new file in the project media folder.
ROUTES = {
    'workspace.plot_editor.export_image': Route('plots', suffixes=('.png', '.svg', '.pdf')),
    'results.reports.case_report_templates': Route('window', omit=('store_path',)),
    'results.reports.case_report_template_get': Route('window', omit=('store_path',), notes=dict(
        name='Template name from results.reports.case_report_templates.')),
    'results.reports.case_report_template_rename': Route('window', omit=('store_path',), confirm=True, notes=dict(
        name='Template name from results.reports.case_report_templates.', new_name='A name not in use.',
        confirm='Set true to rename the template in your settings.')),
    'results.reports.case_report_template_delete': Route('window', omit=('store_path',), confirm=True, notes=dict(
        name='Template name from results.reports.case_report_templates.',
        confirm='Set true to delete the template from your settings.')),
    'results.reports.case_report_template_save': Route(
        'window', omit=('store_path',), check=new_template, confirm=True, notes=dict(
            name='New template name. An existing template is kept.',
            choices='Report choices: ' + ', '.join(TEMPLATE_KEYS) + '.',
            confirm='Set true to store the template in your settings, where every project offers it.')),
}


# ------------------------------------------------------------------ building the callables
def _alias(op, alias, ctx):
    confirm = op.destructive or alias.confirm
    route = Route('store', omit=('confirm',), confirm=confirm, notes=dict(alias.notes))
    params = [_parameter(p) for p in op.params if p.name != 'confirm']
    if confirm:
        params.append(Parameter('confirm', Parameter.KEYWORD_ONLY, default=False))
    shape = Signature(params)
    defaults = {p.name: p.default for p in op.params}

    def invoke(**values):
        bound = shape.bind(**values)
        bound.apply_defaults()
        values = dict(bound.arguments)
        for name in alias.fixed:
            if values.pop(name) != defaults[name]:
                raise ValueError(f'{name} is not used with SU2. Omit it: the open project is used.')
        return alias.call(ctx, values)

    invoke.__name__ = op.id.replace('.', '_')
    invoke.__signature__ = shape
    invoke._su2_contract = contract(op, route)
    for name, spec in invoke._su2_contract.items():
        if name in alias.fixed:
            spec['description'] = 'Not used with SU2. Omit it.'
        elif not spec.get('description'):
            spec['description'] = argument(op.id, name) or ''
    invoke._su2_result = alias.result or result_contract(op)
    invoke._su2_alias = True
    return invoke


def commands(window, execute=None):
    """{original name: callable}. execute is Commands.execute of this API session."""
    from su2flow_ui.commands import default_registry
    operations = default_registry().operations
    if execute is None:
        def execute(op, **params):
            raise ValueError('The API session is not ready.')
    ctx = Context(window, execute)
    out = {name: _alias(operations[name], alias, ctx) for name, alias in ALIASES.items() if name in operations}
    for name, route in ROUTES.items():
        if name in operations:
            out[name] = _route(window, operations[name], route)
    return out


# ------------------------------------------------------------------ renamed commands
# An old id of a saved script runs the command of today. It is not listed in the catalogue.
OLD_IDS = {
    'case.foam_file_path': 'case.config_file_path',
    'initialization.map_fields.get': 'initialization.restart_interpolation.get',
    'mesh.has_poly_mesh': 'mesh.has_mesh',
    'results.context.patches': 'results.context.markers',
    'setup.radiation.participating_patches': 'setup.radiation.participating_markers',
}


# ------------------------------------------------------------------ original arguments of same-name commands
RENAMED = {'fields.get': {'field': 'key'}, 'results.wall': {'patch': 'marker'}}
RETURNED = 'SU2Flow returns the file contents in the answer. Omit path and read the data blocks.'
REASONS = {
    ('docks.charts.export', 'path'): RETURNED,
    ('docks.viewer.export', 'path'): RETURNED,
    ('results.cell_selections.export_cells', 'path'): RETURNED,
    ('results.cell_selections.export_quantities', 'path'): RETURNED,
    ('viewport.snapshot', 'path'): 'SU2Flow names the file itself and returns its path. Omit path; copy_to '
                                   'copies the picture inside the project.',
    ('fields.set', 'values'): 'Set one option with key and value, or several with fields.apply.',
    ('workspace.plot_editor.new', 'kind'): 'Create the plot, then set its type with workspace.plot_editor.control.trigger.',
    ('workspace.plot_editor.duplicate_current', 'kind'):
        'Duplicate the plot, then set its type with workspace.plot_editor.control.trigger.',
}


def arguments(op, fn, params):
    """The parameters of a same-name command, accepting original names where the meaning is the same.

    An original argument SU2Flow does not have is dropped only when it carries the original default.
    Any other value is refused with a reason. confirm is never touched.
    """
    taken = signature(fn).parameters
    if all(name in taken for name in params) or any(p.kind is Parameter.VAR_KEYWORD for p in taken.values()):
        return params
    from su2flow_ui.commands import default_registry
    original = default_registry().operations.get(op)
    if original is None:
        out = {}
        for name, value in params.items():
            new = name if name in taken else RENAMED.get(op, {}).get(name, name)
            if new != name and new in params:
                raise ValueError(f'Supply {new} or {name}, not both.')
            out[new] = value
        return out
    declared = {p.name: p for p in original.params}
    out = {}
    for name, value in params.items():
        if name in taken or name not in declared or name == 'confirm':
            out[name] = value
            continue
        new = RENAMED.get(op, {}).get(name)
        if new in taken:
            if new in params:
                raise ValueError(f'Supply {new} or {name}, not both.')
            out[new] = value
            continue
        p = declared[name]
        if not p.required and type(value) is type(p.default) and value == p.default:
            continue
        raise ValueError(f'{name}: ' + REASONS.get((op, name), f'SU2Flow does not offer this argument of {op}. Omit it.'))
    return out
