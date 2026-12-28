"""Original batch and design of experiments commands on the desktop, under their original names.

Lists, plans, imports and parameters run the original commands on the SU2 rules
of desktop_batch. Commands that started OpenFOAM or removed OpenFOAM case
folders are replaced here. Run folders in SU2Runs are never deleted.
"""
from inspect import Parameter, signature, Signature
import os
from pathlib import Path, PureWindowsPath
import re
from tempfile import TemporaryDirectory

from . import desktop_batch
from .desktop_classic_api import GUARDS, RESERVED, Route, _call, _route

SUFFIXES = ('.csv', '.xlsx')
CONFIRM = dict(type='boolean', nullable=False, required_for_action=True, description='Set true to proceed.')
PATH = ('Table file as a path relative to the project folder, .csv or .xlsx. The first column holds the case names '
        'and the first row the SU2 names.')
KEPT = 'Set true to proceed. Run folders in SU2Runs are kept.'
VARIABLES = 'One row per numeric batch parameter: name, min, max, levels and scale. Other parameters keep their value.'
STATUS = dict(type='object', required=['active', 'total', 'cases'], description='Progress of the last batch.', properties=dict(
    active=dict(type='boolean'), stopping=dict(type='boolean'), current=dict(type=['string', 'null']),
    total=dict(type='integer'), counts=dict(type='object'), message=dict(type='string'),
    cases=dict(type='array', items=dict(type='object', properties=dict(
        name=dict(type='string'), status=dict(type='string'), reason=dict(type='string'),
        folder=dict(type=['string', 'null']))))))
IDLE = dict(active=False, stopping=False, current=None, total=0, counts={}, message='No batch was started.', cases=[])


def project_root():
    from su2flow_ui.coredb.project import Project
    if not Project.loaded():
        raise ValueError('Open a project first.')
    return Path(Project.instance().path).resolve(strict=True)


def project_file(root, value, new=False):
    """A table file inside the project folder, without links, drives or parent folders."""
    if not isinstance(value, str) or not value or len(value) > 400 or not value.isprintable():
        raise ValueError('Supply a file path relative to the project folder.')
    parts = value.replace('\\', '/').split('/')
    if (PureWindowsPath(value).drive or value[0] in '/\\' or ':' in value
            or any(p in ('', '.', '..') or p != p.strip() or p.endswith('.') or RESERVED.fullmatch(p)
                   or re.search(r'[<>"|?*]', p) for p in parts)):
        raise ValueError('Supply a file path relative to the project folder, without "..", a drive or a reserved name.')
    if Path(parts[-1]).suffix.lower() not in SUFFIXES:
        raise ValueError(f'Use one of these file types: {", ".join(SUFFIXES)}.')
    path = root
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise ValueError('Links are not followed.')
    # A junction resolves to another folder.
    if os.path.normcase(path.resolve()) != os.path.normcase(path):
        raise ValueError('The file is outside the project folder.')
    if new:
        if parts[0].casefold() == 'su2runs':
            raise ValueError('Run folders are not changed. Choose another folder.')
        if not path.parent.is_dir():
            raise ValueError('That folder does not exist in the project.')
        if path.exists():
            raise ValueError('That file exists. Choose another name.')
    elif not path.is_file():
        raise ValueError('No such file in the project folder.')
    return path


def _ready(window, values):
    from .desktop_api import switching
    if switching(window):
        raise ValueError('Wait for the project change to finish.')
    project_root()


def _table_path(window, values):
    values['path'] = str(project_file(project_root(), values.get('path')))


def _free(window, values):
    desktop_batch.idle(window)


def _free_path(window, values):
    _free(window, values)
    _table_path(window, values)


# name: (Route, whether the pages show the table again afterwards)
ROUTES = {
    'run.batch.cases.list': (Route('batch'), False),
    'run.batch.list.open': (Route('batch', notes=dict(confirm=KEPT)), True),
    'run.batch.cases.delete': (Route('batch', check=_free, notes=dict(confirm=KEPT)), True),
    'run.batch.case.load': (Route('batch', check=_free), False),
    'run.batch.case.initialize': (Route('batch', check=_free, notes=dict(confirm=KEPT)), False),
    'run.batch.file.read': (Route('batch', check=_table_path, notes=dict(path=PATH)), False),
    'run.batch.file.import.plan': (Route('batch', check=_table_path, notes=dict(path=PATH)), False),
    'run.batch.file.import': (Route('batch', check=_free_path, notes=dict(path=PATH, confirm=KEPT)), True),
    'run.batch_mode.check': (Route('batch'), False),
    'run.doe.variables': (Route('batch'), False),
    'run.doe.preview': (Route('batch', notes=dict(variables=VARIABLES)), False),
    'run.doe.import.plan': (Route('batch', notes=dict(variables=VARIABLES)), False),
    'run.doe.import': (Route('batch', check=_free, notes=dict(variables=VARIABLES, confirm=KEPT)), True),
    'run.user_parameters.get': (Route('batch'), False),
    'run.user_parameters.set': (Route('batch', check=_free, notes=dict(
        values='Key to value, such as AOA, CFL_ADAPT_PARAM[2] or zone:0/AOA. One value for each name.',
        remove='Parameter names to remove. A name that a stored case uses is refused.')), True),
}


def _reloading(window, inner):
    async def invoke(**values):
        result = await inner(**values)
        desktop_batch.reload_pages(window)
        return result
    invoke.__name__ = inner.__name__
    invoke.__signature__ = inner.__signature__
    invoke._su2_contract, invoke._su2_result = inner._su2_contract, inner._su2_result
    return invoke


def _confirmed(confirm):
    if confirm is not True:
        raise ValueError('Set confirm to true to proceed.')


def _names(value, stored, argument):
    if not isinstance(value, list) or not all(isinstance(n, str) for n in value):
        raise ValueError(f'{argument} is a list of case names.')
    unknown = [n for n in value if n not in stored]
    if unknown:
        raise ValueError(f'No batch case "{unknown[0]}".')
    return list(dict.fromkeys(value))


class Commands:
    def __init__(self, window):
        self.w = window

    def _stored(self):
        from su2flow_ui.commands.run import batch
        from su2flow_ui.coredb.project import Project
        _ready(self.w, {})
        return batch.stored_cases(Project.instance())[1]

    def _remove(self, names):
        return _call('run.batch.cases.delete', dict(names=names, confirm=True))

    def status(self):
        run = getattr(self.w, 'su2_batch', None)
        return run.status() if run else dict(IDLE)

    def running(self):
        return desktop_batch.running(self.w) is not None

    def start(self, cases, ranks=None, confirm=False):
        _confirmed(confirm)
        stored = self._stored()
        if not isinstance(cases, list) or not cases:
            raise ValueError('Name at least one case.')
        chosen = []
        for item in cases:
            item = dict(name=item) if isinstance(item, str) else item
            if not isinstance(item, dict) or not isinstance(item.get('name'), str) or set(item) - {'name', 'parameters'}:
                raise ValueError('A case is a name, or an object with name and optional parameters.')
            name, given = item['name'], item.get('parameters')
            if name not in stored:
                raise ValueError(f'No batch case "{name}".')
            values = {str(k): str(v) for k, v in stored[name].items()}
            if given is not None and given != values:
                raise ValueError(f'The parameters differ from the stored case "{name}". Import the case again to change it.')
            chosen.append((name, values))
        if self.w.su2_document.pending:
            raise ValueError('Apply or revert pending desktop edits first.')
        desktop_batch.start(self.w, chosen, ranks)
        return self.status()

    def start_named(self, cases, confirm=False):
        return self.start(cases, confirm=confirm)

    def stop(self, now=False, confirm=False):
        _confirmed(confirm)
        if type(now) is not bool:
            raise ValueError('now is true or false.')
        return dict(requested=desktop_batch.stop(self.w, now), status=self.status())

    async def clear(self, confirm=False):
        _confirmed(confirm)
        stored = self._stored()
        desktop_batch.idle(self.w)
        if not stored:
            return dict(deleted=[])
        result = await self._remove(list(stored))
        desktop_batch.reload_pages(self.w)
        return dict(deleted=result['deleted'])

    async def load(self, case):
        _names([case], self._stored(), 'case')
        desktop_batch.idle(self.w)
        await _call('run.batch.case.load', dict(name=case))
        return dict(name=case, live=False, status='ENDED')

    async def remove(self, name, confirm=False):
        _confirmed(confirm)
        names = _names([name], self._stored(), 'name')
        desktop_batch.idle(self.w)
        result = await self._remove(names)
        desktop_batch.reload_pages(self.w)
        return dict(deleted=result['deleted'])

    def invalid_plan(self, valid_cases):
        stored = self._stored()
        keep = _names(valid_cases, stored, 'valid_cases')
        return dict(keep=keep, remove=[n for n in stored if n not in keep] if keep else [], refused=not keep)

    async def remove_invalid(self, valid_cases, confirm=False):
        _confirmed(confirm)
        plan = self.invalid_plan(valid_cases)
        if plan['refused']:
            raise ValueError('valid_cases names no case. Use batch.clear_cases to empty the list.')
        desktop_batch.idle(self.w)
        if not plan['remove']:
            return dict(deleted=[])
        result = await self._remove(plan['remove'])
        desktop_batch.reload_pages(self.w)
        return dict(deleted=result['deleted'])

    async def export(self, dest):
        from .desktop_scene_export import _publish
        _ready(self.w, {})
        root = project_root()
        target = project_file(root, dest, new=True)
        with TemporaryDirectory(prefix='su2-export-') as temp:
            source = Path(temp).resolve() / target.name
            result = await _call('run.batch.export', dict(dest=str(source)))
            if project_root() != root or project_file(root, dest, new=True) != target:
                raise ValueError('The project changed during the export.')
            try:
                _publish(source, target.parent, target.name)
            except FileExistsError as exc:
                raise ValueError('That file exists. Choose another name.') from exc
        return dict(dest=target.relative_to(root).as_posix(), path=str(target), cases=result['cases'],
                    size=target.stat().st_size)


def _described(fn, result, **contract):
    """Attach the contract. A bound method cannot carry attributes, so wrap it."""
    from inspect import iscoroutinefunction
    if iscoroutinefunction(fn):
        async def call(**values):
            return await fn(**values)
    else:
        def call(**values):
            return fn(**values)
    call.__name__, call.__doc__ = fn.__name__, fn.__doc__
    call.__signature__ = Signature([p.replace(kind=Parameter.KEYWORD_ONLY) for p in signature(fn).parameters.values()])
    call._su2_contract, call._su2_result = contract, result
    return call


def commands(window):
    from su2flow_ui.commands import default_registry
    GUARDS.setdefault('batch', _ready)
    operations = default_registry().operations
    out = {}
    for name, (route, reload) in ROUTES.items():
        call = _route(window, operations[name], route)
        out[name] = _reloading(window, call) if reload else call
    own = Commands(window)
    case = dict(type='string', nullable=False, description='A case name from run.batch.cases.list.')
    listed = dict(type='array', nullable=False, schema=dict(type='array', items=dict(type='string')))
    cases = dict(type='array', nullable=False, schema=dict(type='array', minItems=1, items=dict(oneOf=[
        dict(type='string'), dict(type='object', required=['name'], properties=dict(
            name=dict(type='string'), parameters=dict(type='object', additionalProperties=dict(type='string'))))])),
        description='Stored cases in run order. Each is a name, or name and parameters as listed.')
    starts = {**CONFIRM, 'description': 'Set true to start the solver on this computer.'}
    kept = {**CONFIRM, 'description': KEPT}
    deleted = dict(type='object', properties=dict(deleted=dict(type='array', items=dict(type='string'))),
                   description='Case names taken off the list. Their run folders are kept.')
    out.update({
        'run.batch.start': _described(own.start, STATUS, cases=cases, confirm=starts, ranks=dict(
            type='integer', nullable=True, schema=dict(minimum=1),
            description='MPI ranks of each case. Omit to use the process count stored in the project.')),
        'run.batch': _described(own.start_named, STATUS, cases=cases, confirm=starts),
        'run.batch.status': _described(own.status, STATUS),
        'run.batch_running': _described(own.running, dict(type='boolean', description='A batch is running.')),
        'batch.stop': _described(own.stop, dict(
            type='object', properties=dict(requested=dict(type='boolean'), status=STATUS),
            description='Whether a running batch took the request, and its progress.'),
            now=dict(type='boolean', nullable=False,
                     description='False ends the batch after the running case. True also stops that case.'),
            confirm={**CONFIRM, 'description': 'Set true to end the batch.'}),
        'batch.clear_cases': _described(own.clear, deleted, confirm=kept),
        'batch.load_case': _described(own.load, dict(
            type='object', properties=dict(name=dict(type='string'), live=dict(type='boolean'), status=dict(type='string')),
            description='The case whose result is in Results.'), case=case),
        'batch.remove_case': _described(own.remove, deleted, name=case, confirm=kept),
        'batch.remove_invalid_cases': _described(own.remove_invalid, deleted, confirm=kept, valid_cases={
            **listed, 'description': 'Case names to keep. An empty list is refused.'}),
        'batch.remove_invalid_cases.plan': _described(own.invalid_plan, dict(
            type='object', properties=dict(keep=dict(type='array', items=dict(type='string')),
                                           remove=dict(type='array', items=dict(type='string')),
                                           refused=dict(type='boolean')),
            description='Case names kept and taken off the list.'),
            valid_cases={**listed, 'description': 'Case names to keep.'}),
        'run.batch.export': _described(own.export, dict(
            type='object', properties=dict(dest=dict(type='string'), cases=dict(type='integer'),
                                           size=dict(type='integer')), description='The new table file.'),
            dest=dict(type='string', nullable=False, description=(
                'New file as a path relative to the project folder, .csv or .xlsx. Existing files are kept.'))),
    })
    return out
