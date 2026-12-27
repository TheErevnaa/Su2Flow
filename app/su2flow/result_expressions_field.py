"""Stored expressions as extra fields of the loaded SU2 solution.

A shown expression is computed for every decoded frame and added to the volume and patch data,
so the existing contours, plots, reports and field menus find it by name. The arrays carry a mark,
nothing is written to a file and the solver data is not changed. The project keeps the list of
shown expressions. Units stay blank, because SU2 states none for a computed field.
"""
from contextlib import nullcontext
from functools import wraps
from types import SimpleNamespace
from typing import NamedTuple

from . import result_expressions as rx, result_expressions_program as programs

SLOT = 'surface or graphic'
NOT_SHOWN = ("The expression '{0}' is not a field of the loaded solution yet. "
             'Select it on the Expressions page and choose Add as a field.')


class Plan(NamedTuple):
    """Everything a worker needs to compute one shown expression."""
    id: str
    name: str
    field: str
    programs: tuple     # (region, 'point' or 'cell', program), ...
    vector: bool


def _state(window):
    """ids: what the project shows. plans: what fits the loaded solution. problems: why the rest does not."""
    state = getattr(window, 'su2_expression_fields', None)
    if state is None:
        state = window.su2_expression_fields = SimpleNamespace(ids=(), plans=(), problems={})
    return state


def reserved():
    """Names that SU2Flow reads as a physical quantity. A computed field must not pass as one."""
    from .quantity_collateral import NAMES
    from .run_units import names
    return {*names(), *NAMES.values(), 'Grid_Velocity', 'Relative velocity'}


# ------------------------------------------------------------------ arrays of one frame
def _data(dataset, place):
    return ((dataset.GetPointData(), dataset.GetNumberOfPoints()) if place == 'point' else
            (dataset.GetCellData(), dataset.GetNumberOfCells()))


def _datasets(block):
    return [block['internalMesh'].dataSet, *(actor.dataSet for actor in block.get('boundary', {}).values())]


def _foreign(dataset, name):
    """True when the solution itself has a field of this name."""
    return any(data.HasArray(name) and not rx.is_expression(data.GetAbstractArray(name))
               for data in (dataset.GetPointData(), dataset.GetCellData()))


def _put(dataset, plan, place, program):
    from vtkmodules.util.numpy_support import numpy_to_vtk
    data, count = _data(dataset, place)
    if _foreign(dataset, plan.field) or not all(
            data.HasArray(name) and data.GetArray(name).GetNumberOfTuples() == count for name in program['fields']):
        return False        # for example a patch without the cell field
    array = numpy_to_vtk(programs.run(program, data.GetArray, count), deep=True)
    array.SetName(plan.field)
    if array.GetNumberOfComponents() > 1:
        for i, axis in enumerate('XYZ'[:array.GetNumberOfComponents()]):
            array.SetComponentName(i, axis)
    rx.set_expression(array)
    data.AddArray(array)
    return True


def attach(blocks, plans):
    """Compute the planned fields of one frame. Used by the frame loader too, so it never raises."""
    for plan in plans:
        for region, place, program in plan.programs:
            for dataset in _datasets(blocks[region]) if region in blocks else ():
                try:
                    _put(dataset, plan, place, program)
                except (ValueError, ArithmeticError, MemoryError):
                    continue    # this frame has no such field; asking for it says so
                dataset.Modified()


def detach(blocks):
    """Remove every computed expression. Solver arrays stay."""
    for block in blocks.values():
        for dataset in _datasets(block):
            for data in (dataset.GetPointData(), dataset.GetCellData()):
                names = [data.GetArrayName(i) for i in range(data.GetNumberOfArrays())
                         if data.GetAbstractArray(i) is not None and rx.is_expression(data.GetAbstractArray(i))]
                for name in names:
                    data.RemoveArray(name)
                if names:
                    dataset.Modified()


def _count(made, blocks):
    """(values that are not finite numbers, all values) of a planned field in the volume of the loaded frame."""
    import numpy as np
    bad = total = 0
    for region, place, program in made.programs:
        dataset = blocks[region]['internalMesh'].dataSet
        data, count = _data(dataset, place)
        if not all(data.HasArray(name) and data.GetArray(name).GetNumberOfTuples() == count
                   for name in program['fields']):
            continue
        values = np.asarray(programs.run(program, data.GetArray, count))
        finite = np.isfinite(values)
        if finite.ndim > 1:
            finite = finite.all(axis=1)      # a vector counts once per place
        bad += int(finite.size - finite.sum())
        total += int(finite.size)
    return bad, total


def not_finite(window, id):
    """(bad, all) of a shown expression in the loaded frame."""
    made = next((p for p in _state(window).plans if p.id == str(id)), None)
    if made is None:
        return 0, 0
    return _count(made, next(iter(_loaded(_content(window))), None) or window.su2_blocks)


# ------------------------------------------------------------------ plans
class _Frame(rx.Frame):
    """Names of explicit blocks. Units play no part in the numbers, so they are not looked up."""

    def dimensions(self, region, name):
        return None


def _record(id):
    from su2flow_ui.base.expression.expression import ExpressionManager
    return next((x for x in ExpressionManager.getExpressions() if str(x.uuid) == str(id)), None)


def plan(window, record, blocks):
    """The Plan of a stored expression for these blocks. ValueError says why there is none."""
    from su2flow_ui.base.expressions import ExpressionError
    from su2flow_ui.case_io.expression_resolver import expression_field_name
    field = expression_field_name(record)
    if field in reserved():
        raise ValueError(f'{field} is the name of a quantity. Give the expression another field name.')
    if record.region and record.region not in blocks:
        raise ValueError(f'Region {record.region} is not in the loaded solution.')
    frame, found, problem, vector = _Frame(window, blocks=blocks), [], None, False
    for region in [record.region] if record.region else list(blocks):
        if any(_foreign(dataset, field) for dataset in _datasets(blocks[region])):
            raise ValueError(f'The loaded solution already has a field named {field}.')
        try:
            with rx.using(frame):
                checked, resolver = rx._checked(record, region)
                program = programs.build(checked.ast, checked.symbol_table)
                place = rx.association(program, resolver.fields)
                grid = frame.grid(region)
                # One row finds what only the numbers show, such as the z component of a 2D vector.
                programs.run(program, lambda name: resolver.fields[name][0], _data(grid, place)[1], 1)
        except (ArithmeticError, RecursionError, ExpressionError, ValueError) as exc:
            problem = problem or rx.explain(exc)
            continue
        found.append((region, place, program))
        vector = checked.result_type.name == 'VECTOR'
    if not found:
        raise ValueError(problem or 'Load a result first.')
    return Plan(str(record.uuid), record.name, field, tuple(found), vector)


def _plans(window, ids, blocks):
    """(kept ids, plans, problems). A deleted expression leaves the list."""
    kept, plans, problems, fields = [], [], {}, set()
    for id in ids:
        record = _record(id)
        if record is None:
            continue
        kept.append(id)
        try:
            made = plan(window, record, blocks)
            if made.field in fields:
                raise ValueError(f'Another shown expression is named {made.field}.')
        except ValueError as exc:
            problems[id] = f'{record.name}: {exc}'
            continue
        fields.add(made.field)
        plans.append(made)
    return tuple(kept), tuple(plans), problems


# ------------------------------------------------------------------ the loaded solution
def _locked(frames):
    """No frame may finish loading between a change of the plans and the update of the loaded ones."""
    return getattr(frames, '_lock', None) or nullcontext()


def _loaded(content):
    """Decoded frames of a store, a plain series or one set of blocks."""
    if hasattr(content, 'resident'):
        return list(content.resident().values())
    first = next(iter(content.values()), None)
    # A plain series maps times to {region: block}. One solution maps regions to blocks.
    return list(content.values()) if first is not None and 'internalMesh' not in first else [content]


def _fill(content, state, names=()):
    """Compute the current plans for every decoded frame and drop what was derived from the old ones."""
    names = {*names, *(p.field for p in state.plans)}
    for blocks in _loaded(content):
        detach(blocks)
        attach(blocks, state.plans)
        if hasattr(blocks, 'derived'):
            blocks.derived.clear()
    if hasattr(content, '_ranges'):
        for token in [t for t in content._ranges if t[3] in names]:
            del content._ranges[token]
        for key, (blocks, _) in list(content._resident.items()):
            content._resident[key] = blocks, content._cost(blocks)
        content.changed()


def _set(window, ids, content):
    """Make ``ids`` the shown expressions of ``content``. Returns the previous state."""
    old = _state(window)
    with _locked(content):
        blocks = next(iter(_loaded(content)), None)
        if blocks is None:                          # nothing decoded yet
            blocks = dict(next(iter(content.values())))
        kept, plans, problems = _plans(window, ids, blocks)
        window.su2_expression_fields = state = SimpleNamespace(ids=kept, plans=plans, problems=problems)
        _fill(content, state, [p.field for p in old.plans])
    return old


def _content(window):
    return getattr(window, 'su2_frames', None) or window.su2_blocks


def _redraw(window):
    """Let menus, graphics and reports read the changed fields."""
    import su2_results
    from su2flow_ui.case_io.case_reader import CaseReader
    from su2flow_ui.services.results.results_service import ResultsService
    if not getattr(window, 'su2_frames', None):
        window.su2_snapshot = su2_results.Snapshot(window.su2_blocks)
    CaseReader()._needsSetup = True
    data = window.su2_blocks[su2_results.region(window)]['internalMesh'].dataSet
    if window.__dict__.get('su2_cell_field') and not data.GetCellData().HasArray(window.su2_cell_field):
        window.su2_cell_field = None
    su2_results.fields(window, data)
    ResultsService.instance().invalidate('Expression fields')


def _ready(window):
    import su2_results
    if not su2_results.active(window) or getattr(window, 'su2_solution', None) is None:
        raise ValueError('Load a result first.')


def _change(window, ids):
    """Apply a new list. An error puts the previous fields back."""
    old = _set(window, ids, _content(window))
    try:
        _redraw(window)
    except BaseException:
        window.su2_expression_fields = old
        with _locked(_content(window)):
            _fill(_content(window), old)
        raise


def shown(window):
    """Rows of the shown expressions, including those the loaded solution cannot supply."""
    state = _state(window)
    plans, rows = {p.id: p for p in state.plans}, []
    for id in state.ids:
        made, record = plans.get(id), _record(id)
        rows.append(dict(expression_id=id, name=made.name if made else getattr(record, 'name', ''),
                         field=made.field if made else None, regions=[r for r, _, _ in made.programs] if made else [],
                         association=made.programs[0][1] if made else None,
                         result_type=('vector' if made.vector else 'scalar') if made else None,
                         units=None, problem=state.problems.get(id)))
    return rows


def show(window, id):
    """Add a stored expression to the loaded solution as a field, for every loaded time."""
    _ready(window)
    record = _record(id)
    if record is None:
        raise ValueError('No stored expression has this ID.')
    id, state = str(record.uuid), _state(window)
    blocks = next(iter(_loaded(_content(window))), None) or window.su2_blocks
    made = plan(window, record, blocks)             # refuse before anything changes
    if any(p.field == made.field and p.id != id for p in state.plans):
        raise ValueError(f'Another shown expression is named {made.field}.')
    bad, total = _count(made, blocks)
    if total and bad == total:
        raise ValueError('This expression gives no finite number at any point, so no field was added. '
                         'Check for a division by zero or a root of a negative number.')
    _change(window, (*(i for i in state.ids if i != id), id))
    return next(row for row in shown(window) if row['expression_id'] == id)


def hide(window, id):
    """Take the field out again. Refused while a graphic, surface or report uses it."""
    state = _state(window)
    if str(id) not in state.ids:
        raise ValueError('This expression is not shown as a field.')
    from su2flow_ui.commands.expressions import page_rules
    users = [u for u in page_rules.consumers(id) if u[0] != 'expression']
    if users:
        raise ValueError(f'{page_rules.consumers_text(users)} uses this field. Change that first.')
    left = tuple(i for i in state.ids if i != str(id))
    if getattr(window, 'su2_solution', None) is None:
        window.su2_expression_fields = SimpleNamespace(ids=left, plans=(), problems={})
    else:
        _change(window, left)
    return shown(window)


def refresh(window):
    """Follow edits and removals of stored expressions. Cheap when nothing changed."""
    import su2_results
    state = _state(window)
    if not state.ids or not su2_results.active(window) or getattr(window, 'su2_solution', None) is None:
        return False
    blocks = next(iter(_loaded(_content(window))), None) or window.su2_blocks
    kept, plans, problems = _plans(window, state.ids, blocks)
    if (kept, plans, problems) == (state.ids, state.plans, state.problems):
        return False
    _change(window, state.ids)
    _tell(window, [text for id, text in problems.items() if state.problems.get(id) != text])
    return True


def follow(window):
    """refresh() after a stored record changed. The record is saved, so a failure is only reported."""
    if not getattr(getattr(window, 'su2_expression_fields', None), 'ids', ()):
        return
    try:
        refresh(window)
    except Exception as exc:    # noqa: BLE001
        _tell(window, [f'{type(exc).__name__}: {exc}'])


def _tell(window, problems):
    for text in problems:
        window.appendConsole(f'Expression field not available · {text}\n')


# ------------------------------------------------------------------ who uses a field
def consumers(target):
    """Reference slot: surfaces and graphics that name the field instead of the expression."""
    if getattr(target, 'reference_kind', None) == 'function':
        return []
    from su2flow_ui.case_io.expression_resolver import expression_field_name
    from .surface_fields import PointField
    try:
        from su2flow_ui.base.graphic.graphics_db import GraphicsDB
        from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
        records = [*(('graphic', g) for g in GraphicsDB().getVisualReports().values()),
                   *(('surface', s) for s in ScaffoldsDB().getScaffolds().values())]
    except Exception:   # noqa: BLE001 - no project
        return []
    name = expression_field_name(target)
    return [(kind, str(r.uuid), r.name, f'{kind}.{key}') for kind, r in records for key in ('field', 'vectorField')
            if isinstance(getattr(r, key, None), PointField) and getattr(r, key).name == name]


# ------------------------------------------------------------------ hooks
def _owner(window):
    """The desktop window behind a detached import host."""
    behind = getattr(window, '_window', None)
    return behind() if callable(behind) else window


def _finishing(original):
    """Frames decoded later get the shown expressions too, in the thread that decodes them."""
    @wraps(original)
    def quality(window):
        import weakref
        finish, held = original(window), weakref.ref(window)

        def both(blocks):
            finish(blocks)
            state = getattr(_owner(held()), 'su2_expression_fields', None) if held() is not None else None
            if state is not None:
                attach(blocks, state.plans)
        return both
    return quality


def _publishing(original, series=False):
    """Compute the fields of a new solution before its first display is built."""
    @wraps(original)
    def publish(window, content, *args, **kwargs):
        old = _state(window)
        if not old.ids:
            return original(window, content, *args, **kwargs)
        # A mesh without a solution has no fields. The list waits for the next solution.
        if getattr(window, 'su2_solution', None) is None and not series:
            window.su2_expression_fields = SimpleNamespace(ids=old.ids, plans=(), problems={})
            return original(window, content, *args, **kwargs)
        try:
            _set(window, old.ids, content)
            result = original(window, content, *args, **kwargs)
        except BaseException:
            window.su2_expression_fields = old
            raise
        _tell(window, _state(window).problems.values())
        return result
    return publish


def _saving(original):
    """Keep the list with the display settings of the project."""
    @wraps(original)
    def state(window):
        data = original(window)
        ids = _state(window).ids
        if data is None or not ids:
            return data
        display = data[3]
        display = dict(display) if isinstance(display, dict) else dict(point=display)
        display['expressions'] = list(ids)
        return (*data[:3], display, *data[4:])
    return state


def _restoring(original):
    @wraps(original)
    def commit(window, found):
        key = found.key if isinstance(found.key, dict) else {}
        ids = key.get('expressions') or []
        if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids):
            raise ValueError('The saved list of expression fields is invalid.')
        before = window.__dict__.get('su2_expression_fields')
        window.su2_expression_fields = SimpleNamespace(ids=tuple(ids), plans=(), problems={})
        try:
            original(window, found)
            state = _state(window)
            if state.problems or len(state.ids) != len(ids):
                _forget_missing(window, found)
        except BaseException:
            window.su2_expression_fields = before
            raise
    return commit


def _forget_missing(window, found):
    """A field that could not be computed must not be asked for when the view opens."""
    import su2_results
    data = window.su2_blocks[su2_results.region(window)]['internalMesh'].dataSet
    name, cell = found.key.get('point'), window.su2_cell_field
    from .dg_results import names
    if name and not data.GetPointData().HasArray(name) and name not in names(data):
        found.key['point'] = None       # in place: commit already holds this dict
    if cell and not data.GetCellData().HasArray(cell):
        window.su2_cell_field = None


def _problem(original):
    """An expression is drawn from the loaded solution, not from a time folder file."""
    @wraps(original)
    def problem(field, caseRoot, timeName):
        from su2flow_ui.base.field import ExpressionField
        window = rx.su2_window()
        if window is None or not isinstance(field, ExpressionField):
            return original(field, caseRoot, timeName)
        record = _record(field.expressionUuid)
        if record is None:
            return 'The stored expression no longer exists.'
        refresh(window)
        state, id = _state(window), str(record.uuid)
        if any(p.id == id for p in state.plans):
            return None
        return state.problems.get(id) or NOT_SHOWN.format(record.name)
    return problem


def install(cls):
    """After su2_results, desktop_series and desktop_project are installed."""
    import su2_results
    from su2flow_ui.base.expression.expression import register_reference_slot
    from su2flow_ui.base.graphic import graphic_fields
    from . import desktop_project, desktop_restore, desktop_series, frame_series
    if getattr(su2_results.publish, '_su2_expressions', False):
        return
    rx.install()
    su2_results.publish = _publishing(su2_results.publish)
    su2_results.publish._su2_expressions = True
    desktop_series.publish_series = _publishing(desktop_series.publish_series, True)
    frame_series._quality = _finishing(frame_series._quality)
    desktop_project.state = _saving(desktop_project.state)
    desktop_restore._commit_mesh = _restoring(desktop_restore._commit_mesh)
    graphic_fields.expressionFieldProblem = _problem(graphic_fields.expressionFieldProblem)
    register_reference_slot(SLOT, consumers)
    reset = cls._resetForReload

    @wraps(reset)
    def clear(window, *args, **kwargs):
        window.__dict__.pop('su2_expression_fields', None)
        return reset(window, *args, **kwargs)
    cls._resetForReload = clear


# ------------------------------------------------------------------ the commands
_ROW = dict(type='object', properties=dict(
    expression_id={'type': 'string'}, name={'type': 'string'}, field={'type': ['string', 'null']},
    regions={'type': 'array', 'items': {'type': 'string'}}, association={'enum': ['point', 'cell', None]},
    result_type={'enum': ['scalar', 'vector', None]},
    units={'type': 'null', 'description': 'Always null. The solver states no unit for a computed field.'},
    problem={'type': ['string', 'null'], 'description': 'Why the loaded solution cannot supply the field.'}))
_ROWS = dict(type='array', items=_ROW, description='Expressions shown as fields. Nothing is written to a file.')
NAMES = ('results.expressions.fields', 'results.expressions.show_field', 'results.expressions.hide_field')


def commands(window):
    from . import desktop_classic_api as classic

    def fields():
        return shown(window)

    def show_field(id):
        classic.GUARDS['store'](window, {})
        return show(window, id)

    def hide_field(id):
        classic.GUARDS['store'](window, {})
        return hide(window, id)
    text = dict(type='string', nullable=False, description='Expression ID from results.expressions.list.')
    fields._su2_contract, fields._su2_result = {}, _ROWS
    show_field._su2_contract, show_field._su2_result = {'id': text}, _ROW
    hide_field._su2_contract, hide_field._su2_result = {'id': text}, _ROWS
    return dict(zip(NAMES, (fields, show_field, hide_field)))
