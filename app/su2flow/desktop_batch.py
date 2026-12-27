"""SU2 batch runs behind the original batch page, dialogs and commands.

The case table, its design record and the statuses stay where FoamFlow keeps
them in the project. install() replaces the rules that wrote OpenFOAM
placeholders, made OpenFOAM case folders or started OpenFOAM.
"""
import asyncio
import functools
import json
from pathlib import Path

from su2flow.late_imports import pd
from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import QLabel, QLineEdit, QMessageBox, QTableWidgetItem

from su2flow_ui.app import app
from su2flow_ui.commands.run import batch as rules_batch
from su2flow_ui.commands.run import batch_ops, doe, ops, rules, user_parameters
from su2flow_ui.coredb.project import Project, SolverStatus
from .boundary_names import shown as plain_text
from . import batch_runs

PARAMETERS = 'SU2BatchParameters'       # name -> value, stored in the project file
MAX_FILE = 16 * 1024 * 1024
NAME_HINT = 'Key, such as AOA, CFL_ADAPT_PARAM[2] or zone:0/AOA.'


# ------------------------------------------------------------------ the open project
def session():
    """The settings as last applied. Never written to here."""
    return app.window.su2_document.session


def running(window):
    run = getattr(window, 'su2_batch', None)
    return run if run is not None and run.active else None


def idle(window):
    if running(window):
        raise ValueError('A batch is running. Stop it or wait for it to finish.')


def pages(window):
    from su2flow_ui.view.solution.run.process_information_page import ProcessInformationPage
    return window.findChildren(ProcessInformationPage)


def reload_pages(window):
    """Show the stored table again. The scheduled marks of kept cases stay."""
    for page in pages(window):
        page._load()


# ------------------------------------------------------------------ parameters
def declared():
    text = Project.instance().fileDB().getText(PARAMETERS)
    try:
        out = json.loads(text) if text else {}
    except ValueError:
        out = {}
    return {str(k): str(v) for k, v in out.items()} if isinstance(out, dict) else {}


def store_parameters(values):
    Project.instance().fileDB().putText(PARAMETERS, json.dumps(values))


def parameters():
    """{name: {value, usages}}: usages counts the stored cases that set it."""
    _, cases = rules_batch.stored_cases(Project.instance())
    return {name: dict(value=value, usages=sum(name in case for case in cases.values()))
            for name, value in declared().items()}


def numeric(name):
    try:
        return batch_runs.parameter(session(), name).numeric
    except ValueError:
        return False


def check(rows):
    """The dialog's rows in order, checked with the SU2 schema. The first refusal stops."""
    checker = batch_runs.Checker(session())
    out = {}
    for line, row in enumerate(rows, 1):
        name, value = (row['name'] or '').strip(), (row['value'] or '').strip()
        if row['added']:
            if not name:
                return out, dict(code='empty_name', line=line, name='')
            try:
                name = checker.parameter(name).name
            except ValueError as exc:
                return out, dict(code='su2', line=line, name=name, text=f'Line {line}: {exc}')
            if out.get(name) is not None:
                return out, dict(code='duplicate', line=line, name=name)
        elif row['removed']:
            out.setdefault(name, None)
            continue
        try:
            out[name] = checker.value(name, value)
        except ValueError as exc:
            return out, dict(code='su2', line=line, name=name, text=f'Line {line}: {exc}')
    return out, None


def apply_parameters(values, stored):
    store_parameters({name: value for name, value in values.items() if value is not None})
    return None


# ------------------------------------------------------------------ the table
def import_plan(existing_parameters, existing_cases, df, replace):
    """The original plan with SU2 values: every cell checked before anything changes."""
    Refused = rules_batch.BatchImportError
    if df is None:
        raise Refused('No cases to import')
    if len(df.index) > batch_runs.MAX_CASES:
        raise Refused(f'A batch table has at most {batch_runs.MAX_CASES} cases.')
    checker = batch_runs.Checker(session())
    try:
        specs = [checker.parameter(c) for c in df.columns]
        names = [batch_runs.case_name(n) for n in df.index]
    except ValueError as exc:
        raise Refused(str(exc)) from None
    columns = [spec.name for spec in specs]
    if len(set(columns)) != len(columns):
        raise Refused('Parameter names must be unique and not empty')
    repeated = sorted({n for n in names if names.count(n) > 1}) if len(set(names)) != len(names) else []
    if repeated:
        raise Refused('Duplicated case names - ' + ', '.join(f'"{n}"' for n in repeated))
    if not replace and existing_parameters is not None and len(existing_parameters):
        if set(columns) != {str(p) for p in existing_parameters}:
            raise Refused('Invalid parameters. Required: ["' + '", "'.join(map(str, existing_parameters)) + '"]')
        order = list(existing_parameters)
    else:
        order = columns
    if names and not columns:
        raise Refused('The table has no parameters.')
    plan = rules_batch.ImportPlan(parameters=order, cases={} if replace else dict(existing_cases), replace=replace)
    numbers = {spec.name: spec.numeric for spec in specs}
    for name, row in zip(names, df.values.tolist()):
        case = {}
        for column, value in zip(columns, row):
            try:
                case[column] = checker.value(column, value)
            except ValueError as exc:
                raise Refused(f'{exc} ({name}:{column})') from None
        old = existing_cases.get(name)
        if old is not None and old.keys() == case.keys() and all(
                batch_runs.same_value(numbers[c], old[c], case[c]) for c in case):
            plan.unchanged.append(name)
            plan.cases[name] = old
            continue
        (plan.added if old is None else plan.changed).append(name)
        plan.cases[name] = {c: case[c] for c in order}
    if replace:
        incoming = set(names)
        plan.dropped = [name for name in existing_cases if name not in incoming]
    return plan


def read_cases_file(file):
    """A CSV or Excel table: case names in the first column, SU2 keys in the first row."""
    Refused = rules_batch.BatchFileError
    path = Path(file)
    try:
        if path.stat().st_size > MAX_FILE:
            raise Refused('Import Error', 'The file is larger than 16 MB.')
        options = dict(header=None, dtype=str, na_filter=False)
        if path.suffix.lower() == '.xlsx':
            table = pd.read_excel(path, sheet_name=0, **options)
        else:
            table = pd.read_csv(path, encoding='utf-8-sig', skip_blank_lines=True, **options)
    except Refused:
        raise
    except pd.errors.EmptyDataError:
        raise Refused('Import Error', 'The file is empty.') from None
    except Exception as exc:  # noqa: BLE001 - every reader has its own errors
        raise Refused('Import Error', f'The table could not be read. {exc}') from exc
    rows = [[str(v).strip() for v in row] for row in table.values.tolist()]
    if not rows:
        raise Refused('Import Error', 'The file is empty.')
    head, body = rows[0][1:], [row for row in rows[1:] if any(row)]
    used = [i for i, name in enumerate(head) if name or any(row[i + 1] for row in body)]
    if any(not head[i] for i in used):
        raise Refused('Input Error', 'Parameter name is empty')
    if any(not row[0] for row in body):
        raise Refused('Input Error', 'Case name is empty')
    for title, names in (('parameters', [head[i] for i in used]), ('case names', [row[0] for row in body])):
        if len(set(names)) != len(names):
            repeated = sorted({n for n in names if names.count(n) > 1})
            raise Refused('Input Error', f'Duplicated {title} - ' + ', '.join(f'"{n}"' for n in repeated))
    try:
        checker = batch_runs.Checker(session())
        columns = [checker.parameter(head[i]).name for i in used]
        data = []
        for row in body:
            for i, column in zip(used, columns):
                try:
                    checker.value(column, row[i + 1])
                except ValueError as exc:
                    raise ValueError(f'{exc} ({row[0]}:{column})') from None
            data.append([row[i + 1] for i in used])
    except ValueError as exc:
        raise Refused('Import Error', str(exc)) from None
    return pd.DataFrame(data, index=[row[0] for row in body], columns=columns, dtype=str)


def loaded_statuses(project, names):
    """Stored statuses. A case left waiting or running by a closed program has no result to trust."""
    stored, run = project.loadBatchStatuses(), running(app.window)
    out = {}
    for name in names:
        status = SolverStatus.__members__.get(stored.get(name) or '')
        if not (run and name in run.results):
            status = {SolverStatus.RUNNING: SolverStatus.ERROR, SolverStatus.WAITING: None}.get(status, status)
        out[name] = status
    return out


def constant_columns(named):
    """Generate Samples varies the numeric parameters. The others keep their value in every case."""
    @functools.wraps(named)
    def table(df, clear, largest):
        out = named(df, clear, largest)
        for name, value in declared().items():
            if name not in out.columns:
                out[name] = value
        return out
    return table


def declare_imported(apply):
    @functools.wraps(apply)
    def store(project, facade, plan, had_cases, statuses):
        idle(app.window)
        result = apply(project, facade, plan, had_cases, statuses)
        known = declared()
        first = next(iter(plan.cases.values()), {})
        new = {name: first[name] for name in plan.parameters if name not in known and name in first}
        if new:
            store_parameters({**known, **new})
        return result
    return store


# ------------------------------------------------------------------ runs
def start(window, cases, ranks=None):
    """Start the batch. *cases* is [(name, {parameter: value})]. Without *ranks* the project decides."""
    from .desktop_api import switching
    job = window.su2_job
    idle(window)
    if job.active:
        raise ValueError('A run is already active.')
    if switching(window):
        raise ValueError('Wait for the project change to finish.')
    project = Project.instance()
    raw, path = getattr(window, 'su2_raw_mesh', None), project.path

    def guard():
        if window.su2_job is not job or not Project.loaded() or Project.instance() is not project \
                or project.path != path or switching(window):
            return 'The project changed.'
        if getattr(window, 'su2_raw_mesh', None) is not raw:
            return 'The mesh changed.'
        return ''

    def publish(name, status, reason):
        if Project.loaded() and Project.instance() is project:
            project.setBatchStatus(name, SolverStatus[status])
        for page in pages(window):
            page._batchCaseList.updateStatus(SolverStatus[status], name)
        if status in ('RUNNING', 'ENDED', 'ERROR') and reason != batch_runs.NOT_RUN:
            run = window.su2_batch
            place = list(run.results).index(name) + 1
            job.log(f'Batch · {name} · {place} of {len(run.cases)} · {status.capitalize()}'
                    + (f' · {reason}' if reason else ''))

    before = {name: status.name for name, status in
              loaded_statuses(project, [name for name, _ in cases]).items() if status}
    run = batch_runs.Batch(job, window.su2_document.current(), cases, publish, guard, ranks, before)
    window.su2_batch = run
    task = run.launch()

    def ended(done):
        if not done.cancelled() and done.exception():
            job.log(f'Batch failed · {done.exception()}')
        if window.su2_job is job:
            job.refresh()
            from .finish_notice import batch_ended
            batch_ended(window, run)
    task.add_done_callback(ended)
    job.refresh()
    return run


def stop(window, now=True):
    run = running(window)
    done = bool(run and run.stop(now))
    if done:
        window.su2_job.refresh()
    return done


def _shown(window):
    frames = getattr(window, 'su2_frames', None)
    return frames if frames is not None else getattr(window, 'su2_solution', None)


def loaded_case(window):
    """The batch case whose result is in Results, or None after any other import."""
    name, shown = getattr(window, 'su2_batch_loaded', None) or (None, None)
    return name if name and shown is not None and shown is _shown(window) else None


def mark_loaded(window, name):
    window.su2_batch_loaded = (name, _shown(window)) if name else None
    for page in pages(window):
        page._batchCaseList.setCurrentCase(name)


def result_view(window, folder, data):
    """A job object that knows only this run, so that the live run keeps its own result."""
    from .desktop_run import Job, digest_of, fixed_frames, is_mesh_of, result_file, steady_volume, volume_only, zone_results
    raw = getattr(window, 'su2_raw_mesh', None)
    if raw is None:
        raise ValueError('Load the matching mesh first.')
    view = Job(window)
    if data.get('zone_restarts') or data.get('zone_multiblock'):
        paths = zone_results(folder, data, raw)
        if not paths:
            raise ValueError('The zone results of this case are missing or changed, or the mesh differs.')
        view.zone_last = folder, data, paths
        return view
    if not is_mesh_of(data, digest_of(raw)):
        raise ValueError('The loaded mesh differs from the mesh of this case.')
    frames = fixed_frames(folder, data)
    if frames:
        view.series_last = folder, data, frames
    elif volume_only(data):
        path = steady_volume(folder, data)
        if path:
            view.volume_last = folder, data, path
    elif 'motion_series' not in data:
        view.last = result_file(folder, data)
        view.restart_folder, view.last_mesh_hash = folder, digest_of(raw)
    if not (view.series_last or view.volume_last or view.last):
        raise ValueError(f'The run folder {folder.name} has no result to load. Review OUTPUT_FILES.')
    return view


async def load_case(facade, case, initialize=False):
    """Load: the finished result of a case. Initialize Case: forget its status, keep its run folders."""
    window, project = app.window, Project.instance()
    name, values = case._name, case._parameters
    idle(window)
    if window.su2_job.active:
        raise ValueError('Finish the active run first.')
    batch_runs.case_session(session(), values)
    if initialize:
        project.removeBatchStatus(name)
        if loaded_case(window) == name:
            mark_loaded(window, None)
        for page in pages(window):
            page._batchCaseList.updateStatus(None, name)
        return
    if loaded_statuses(project, [name])[name] != SolverStatus.ENDED:
        raise ValueError(f'Case {name} has no finished run. Run it first.')
    base = Path(project.path).resolve() / 'SU2Runs'
    found = await asyncio.to_thread(batch_runs.finished_run, base, name, dict(values))
    if found is None:
        raise ValueError(f'No finished run folder of case {name} with these values is in SU2Runs.')
    if await result_view(window, *found).import_result() is None:
        raise ValueError('The import was cancelled. The current result is unchanged.')
    mark_loaded(window, name)
    window.su2_job.log(f'Results show batch case {name} from {found[0].name}. The settings are unchanged.')


async def load_live(facade):
    """The open settings are always the live case. Only the case mark is cleared."""
    if loaded_case(app.window):
        app.window.su2_job.log('Results still show a batch case. Use File, Load latest run result, for the live run.')
    mark_loaded(app.window, None)


# ------------------------------------------------------------------ the Run page
def status_rows(window):
    run, job = getattr(window, 'su2_batch', None), window.su2_job
    if run is None:
        return [('Batch', 'Idle', 'Schedule cases in the list, then start'),
                ('Configuration', 'SU2 8.6.0', 'A copy of the open settings for each case')]
    state = run.status()
    counts, failed = state['counts'], [row for row in state['cases'] if row['status'] == 'ERROR']
    return [('Batch', ('Stopping' if state['stopping'] else 'Running') if run.active else 'Idle', state['message']),
            ('Current case', state['current'] or '—', job.phase if run.active else '—'),
            ('Finished', f"{counts.get('ENDED', 0)} of {state['total']}", f"{counts.get('WAITING', 0)} waiting"),
            ('Failed', str(len(failed)), f"{failed[-1]['name']}: {failed[-1]['reason']}" if failed else '—'),
            ('MPI ranks', str(run.ranks), 'Serial' if run.ranks == 1 else 'MPI'),
            ('Run folder', job.folder.name if job.folder else '—', str(job.folder or ''))]


def _install_page():
    from su2flow_ui.view.solution.run import doe_dialog, user_parameters_dialog
    from su2flow_ui.view.solution.run.process_information_page import ProcessInformationPage as Page, RunningMode

    def in_batch(page):
        return page._runningMode == RunningMode.BATCH_RUNNING_MODE

    original_start = Page._startCalculationClicked

    def begin(owner, cases):
        try:
            start(app.window, cases)
        except Exception as exc:  # noqa: BLE001 - the user's answer
            QMessageBox.warning(owner, 'Batch', plain_text(exc))

    def start_clicked(self, *args):
        if not in_batch(self):
            return original_start(self, *args)
        try:
            cases = self._batchCaseList.batchSchedule()
            if not self._batchCaseList._cases:
                raise ValueError('Press Generate or Import to add cases.')
            if not cases:
                raise ValueError('No case is scheduled. Right-click a case and choose Schedule Calculation.')
            from .desktop_run import after_save
            after_save(self, lambda owner: begin(owner, cases))
        except Exception as exc:  # noqa: BLE001 - the user's answer
            QMessageBox.warning(self, 'Batch', plain_text(exc))
    Page._startCalculationClicked = start_clicked

    def stopping(original):
        def clicked(self, *args):
            if not running(app.window):
                return original(self, *args)
            if stop(app.window):
                from .desktop_force_stop import watch
                watch(self, app.window)
        return clicked
    Page._cancelCalculationClicked = stopping(Page._cancelCalculationClicked)
    Page._saveAndStopCalculationClicked = stopping(Page._saveAndStopCalculationClicked)

    update = Page._updateStatus

    def update_status(self, value):
        window = app.window
        run = running(window) if window is not None else None
        update(self, SolverStatus.RUNNING if run else value)
        if window is None or getattr(window, 'su2_job', None) is None or not in_batch(self):
            return
        if run:
            place = list(run.results).index(run.current) + 1 if run.current else 0
            self._ui.status.setText(f'Batch {place} of {len(run.cases)} · {window.su2_job.phase}')
            for button in (self._ui.cancelCalculation, self._ui.saveAndStopCalculation):
                button.setEnabled(window.su2_job.can_stop if window.su2_job.active else not run.stopping)
        elif not window.su2_job.active:
            self._ui.startBatchCalculation.setEnabled(True)
            self._ui.startBatchCalculation.setToolTip('Run the scheduled cases one after another with the solver. '
                                                      'Each case gets its own SU2Runs folder.')
    Page._updateStatus = update_status

    table = Page._updateStatusTable

    def update_table(self):
        window = app.window
        if window is None or getattr(window, 'su2_job', None) is None or not in_batch(self):
            return table(self)
        rows = status_rows(window)
        self.statusTable.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.statusTable.setItem(i, j, item)
    Page._updateStatusTable = update_table

    mode = Page._setRunningMode

    def set_mode(self, value):
        before = getattr(self, '_runningMode', None)
        mode(self, value)
        window = app.window
        # The page also calls this while it is built, always for Live mode.
        if RunningMode.BATCH_RUNNING_MODE in (before, value) and getattr(window, 'su2_job', None) is not None:
            self._updateStatus(SolverStatus.RUNNING if window.su2_job.active else SolverStatus.NONE)
    Page._setRunningMode = set_mode

    edit = Page._editUserParameters

    def edit_parameters(self):
        self._updateUserParameters()        # the case counts may have changed since the last edit
        return edit(self)
    Page._editUserParameters = edit_parameters

    # Generate Samples opens on the numeric parameters.
    Samples = doe_dialog.DoEDialog
    samples = Samples.__init__

    @functools.wraps(samples)
    def samples_init(self, parent, userParams, maxDoeIndex):
        samples(self, parent, {k: v for k, v in userParams.items() if numeric(k)}, maxDoeIndex)
    Samples.__init__ = samples_init

    Dialog = user_parameters_dialog.UserParametersDialog
    add, text, init = Dialog._addItem, Dialog._refusalText, Dialog.__init__

    @functools.wraps(init)
    def dialog_init(self, parent, values):
        init(self, parent, values)
        label = self.findChild(QLabel, 'label_2')
        if label is not None:
            label.setText('Use SU2 names, such as AOA, or CFL_ADAPT_PARAM[2] for the second value of a list.')
            label.setWordWrap(True)

    def add_item(self, name=None, value='0', removable=True):
        add(self, name, value, removable)
        if name is None:
            tree = self._ui.parameters
            box = tree.itemWidget(tree.topLevelItem(tree.topLevelItemCount() - 1), 0)
            if isinstance(box, QLineEdit):
                box.setValidator(QRegularExpressionValidator(QRegularExpression(r'[A-Za-z0-9_:/\[\]]*'), box))
                box.setPlaceholderText('Key')
                box.setToolTip(NAME_HINT)

    def refusal(self, row):
        return row['text'] if row['code'] == 'su2' else text(self, row)
    Dialog.__init__, Dialog._addItem, Dialog._refusalText = dialog_init, add_item, refusal


def _install_rules():
    from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade as Facade
    rules.user_parameters = parameters
    rules.batch_mode_permission = lambda: (True, '')
    user_parameters.check = check
    user_parameters.apply = apply_parameters
    refusal = user_parameters.refusal_text
    user_parameters.refusal_text = lambda row: row['text'] if row['code'] == 'su2' else refusal(row)
    ops._USER_PARAMETER_CODES['su2'] = 'schema_refused'
    rules_batch.build_import_plan = import_plan
    rules_batch.read_cases_file = read_cases_file
    rules_batch.loaded_statuses = loaded_statuses
    rules_batch.load_case = load_case
    rules_batch.apply_import_store = declare_imported(rules_batch.apply_import_store)
    delete = rules_batch.delete_cases

    async def delete_cases(project, facade, cases, names, current):
        idle(app.window)
        return await delete(project, facade, cases, names, current)
    rules_batch.delete_cases = delete_cases
    doe.named_table = constant_columns(doe.named_table)
    rows = doe.default_rows
    doe.default_rows = lambda values: rows({k: v for k, v in values.items() if numeric(k)})
    # SU2 batch cases have no case folders. Their runs stay in SU2Runs.
    Facade.remove_case = lambda self, name: ''
    Facade.remove_invalid_cases = lambda self, valid_cases: ''
    Facade.load_live_case = load_live
    Facade.get_current_case_name = lambda self: loaded_case(app.window)


def _install_job():
    from .desktop_run import Job
    launch = Job.start

    @functools.wraps(launch)
    def job_start(self, *args, **params):
        run = running(self.window)
        if run and not run.starting:
            raise ValueError('A batch is running. Stop it or wait for it to finish.')
        return launch(self, *args, **params)
    Job.start = job_start


def install(cls):
    if getattr(cls, '_su2_batch_installed', False):
        return
    cls._su2_batch_installed = True
    _install_rules()
    _install_page()
    _install_job()
