"""Stored user expressions and functions on the loaded SU2 fields.

The original expression engine keeps its parser, type and dimension checks, dependency
graph and project records (/expressions). Only two parts differ for SU2: names resolve
to the arrays of a loaded SU2 frame, and evaluation walks the checked expression tree
with NumPy. User text is never executed and no result file is written.
"""
import ast
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import math
import re

from . import desktop_classic_api as classic, quantity_times, result_expressions_program as programs

TEXT_LIMIT = 8192
VALUE_LIMIT = 100_000
NO_FIELDS = 'Load a result first. Its fields are the names an expression may use.'
NO_FUNCTION_OBJECT = 'None. SU2Flow evaluates the expression.'
_FRAME = ContextVar('su2flow_expression_frame', default=None)
UNCHECKED = 'Checked when a result is loaded.'

# OpenFOAM name -> SU2 8.6.0 volume field, SU2_CFD/src/output/CFlowOutput.cpp 1361-1371 and
# CFlowIncOutput.cpp 328-359. Shown as a hint only: SU2 pressure is not a kinematic pressure,
# so stored text is not rewritten.
SU2_NAMES = {'p': 'Pressure', 'U': 'Velocity', 'T': 'Temperature', 'rho': 'Density', 'k': 'Turb_Kin_Energy',
             'omega': 'Omega', 'nuTilda': 'Nu_Tilde'}
UNITS = {'Pa': '[1 -1 -2 0 0 0 0]', 'kg/m³': '[1 -3 0 0 0 0 0]', 'm/s': '[0 1 -1 0 0 0 0]', 'K': '[0 0 0 1 0 0 0]'}


# ------------------------------------------------------------------ names of one loaded frame
@lru_cache(maxsize=None)
def _mark():
    from vtkmodules.vtkCommonCore import vtkInformationIntegerKey
    key = vtkInformationIntegerKey.MakeKey('EXPRESSION', 'su2flow')
    # VTK deletes every key when the program ends. Without a second reference Python frees this one
    # before that, and the program ends with an access violation. Register() does nothing for a key.
    key.SetReferenceCount(2)
    return key


def is_expression(array):
    """True for an array that SU2Flow computed from a stored expression."""
    return array.HasInformation() and bool(array.GetInformation().Has(_mark()))


def set_expression(array):
    array.GetInformation().Set(_mark(), 1)


class Frame:
    """The regions of one loaded SU2 frame and their fields."""

    def __init__(self, window, options=None, blocks=None):
        self.window = window
        self.stamp, self.blocks = ((None, blocks) if blocks is not None else
                                   quantity_times.frames(window, options or {'timeMode': 'current'})[0])
        self._fields, self._case = {}, None

    def region(self, name):
        if name and name in self.blocks:
            return name
        name = quantity_times.region(self.window, {'region': name})
        if name not in self.blocks:
            raise ValueError('Region unavailable at the requested time.')
        return name

    def grid(self, name):
        return self.blocks[self.region(name)]['internalMesh'].dataSet

    def fields(self, region):
        """{field name: (VTK array, 'point' or 'cell')}. A point array wins over a cell array."""
        region = self.region(region)
        if region not in self._fields:
            grid, found = self.grid(region), {}
            for kind, data, count in (('cell', grid.GetCellData(), grid.GetNumberOfCells()),
                                      ('point', grid.GetPointData(), grid.GetNumberOfPoints())):
                for i in range(data.GetNumberOfArrays()):
                    array = data.GetArray(i)
                    # A shown expression is not an SU2 field. Formulas name the expression itself.
                    if (array is not None and array.GetName() and not is_expression(array) and array.GetNumberOfComponents() in (1, 2, 3)
                            and array.GetNumberOfTuples() == count):
                        found[array.GetName()] = (array, kind)
            self._fields[region] = found
        return self._fields[region]

    def dimensions(self, region, name):
        """Dimensions of a field of a verified dimensional SI run, or None when they are not known."""
        from urllib.parse import quote
        from .quantity_field_units import _primitive
        from .quantity_flow_units import matched_case
        array, kind = self.fields(region)[name]
        if kind != 'point' or self.stamp is not None:
            return None
        if self._case is None:
            self._case = (matched_case(self.window, dimensional=True),)
        if self._case[0] is None:
            return None
        component = '' if array.GetNumberOfComponents() == 1 else 'MAGNITUDE'
        return UNITS.get(_primitive(self._case[0], self.grid(region), f'SU2:{quote(name, safe="")}:{component}'))


class _Unloaded:
    """No solution is loaded: stored records stay readable and no field name resolves."""

    def fields(self, region):
        return {}

    def dimensions(self, region, name):
        return None


class _Expected(_Unloaded):
    """No solution yet: the names this case will write, and any other name a stored formula uses.
    A name SU2Flow does not know is noted, not refused: it is checked when a result is loaded."""

    def __init__(self, window, text):
        from su2flow_ui.base.expression.expression import ExpressionManager, FunctionManager
        from .result_expression_names import referenced, written
        document = getattr(window, 'su2_document', None)
        self.blocks, found = {}, written(document)
        stored = ExpressionManager.getExpressions()
        ours = {x.name for x in stored} | {f.name for f in FunctionManager.getFunctions()}
        self.unknown = sorted(referenced(text)-set(found)-ours)
        for record in stored:
            for name in referenced(record.expressionText)-ours-set(found):
                found[name] = 1
        for name in self.unknown:
            found[name] = 1
        self.found = {name: (_Array(size), 'point') for name, size in found.items()}

    def fields(self, region):
        return self.found

    def note(self):
        if not self.unknown:
            return UNCHECKED
        hints = [f'{n} (the solver writes {SU2_NAMES[n]})' if n in SU2_NAMES else n for n in self.unknown]
        return f'{UNCHECKED} Not a field this case is known to write: {", ".join(hints)}.'


class _Array:
    def __init__(self, components):
        self.components = components

    def GetNumberOfComponents(self):
        return self.components


@lru_cache(maxsize=None)
def _resolver_class():
    from su2flow_ui.base.expressions import FType
    from su2flow_ui.base.expressions.dimensions import Dimensions
    from su2flow_ui.base.expressions.validation import FieldResolver

    class SU2Fields(FieldResolver):
        """The original resolver interface, answered from an SU2 frame."""

        def __init__(self, frame, region):
            self.frame, self.region = frame, region or ''
            self.spec = self.adapter = None
            self.active_known = True
            self.active_species, self.user_scalars = set(), set()
            try:
                self.fields = frame.fields(self.region)
            except ValueError:          # the region is not loaded, so none of its names resolve
                self.fields = {}
            self.active_names = self.active_bases = set(self.fields)

        def __call__(self, name):
            if name not in self.fields:
                return None
            return FType.SCALAR if self.fields[name][0].GetNumberOfComponents() == 1 else FType.VECTOR

        def is_active(self, name):
            return name in self.fields

        def dims_of(self, name):
            return Dimensions.try_parse(self.frame.dimensions(self.region, name))

        def header_dims(self, name):
            return None

    return SU2Fields


def su2_window():
    """The desktop window when it holds an SU2 document, else None."""
    from su2flow_ui.app import app
    window = getattr(app, 'window', None)
    return window if getattr(window, 'su2_document', None) is not None else None


def current_frame():
    """The frame of the running command, else the solution the SU2 window shows, else None."""
    frame = _FRAME.get()
    if frame is None and (window := su2_window()) is not None:
        frame = _frame(window, False)
    return frame


def install():
    """Field names come from the SU2 frame. Without an SU2 document nothing changes."""
    from su2flow_ui.base import expressions
    from su2flow_ui.base.expressions import symbols, validation
    original = validation.make_field_resolver
    if getattr(original, '_su2flow_expressions', False):
        return

    def make_field_resolver(region):
        frame = current_frame()
        return original(region) if frame is None else _resolver_class()(frame, region)

    make_field_resolver._su2flow_expressions = True
    validation.make_field_resolver = expressions.make_field_resolver = make_field_resolver
    rename = symbols.rename_identifier

    def rename_identifier(text, old, new, *, symbols=None, functions=None):
        # The original rename (base/expression/expression.py 296) does not pass the user functions, so
        # it refuses to rename an expression that is used inside a formula with a user function.
        if functions is None and current_frame() is not None:
            from su2flow_ui.base.expression.expression import FunctionManager
            functions = {f.name: f for f in FunctionManager.getFunctions()}
        return rename(text, old, new, symbols=symbols, functions=functions)

    symbols.rename_identifier = rename_identifier
    from su2flow_ui.commands.expressions import page_rules
    page_rules.check = _checking(page_rules.check)


def _checking(original):
    """The live check of the Expression dialog, with refusals in SU2 terms."""
    def check(cfg):
        frame = current_frame()
        if frame is None:
            return original(cfg)
        loaded = not isinstance(frame, _Unloaded)
        if not loaded:
            frame = _Expected(su2_window(), cfg.expressionText or '')

        def refused(text):
            return dict(state='invalid', message=text, type_name=None, warning=None, preview=None)
        with using(frame):
            if cfg.name and cfg.expressionText:
                if loaded and cfg.region and cfg.region not in frame.blocks:
                    return refused('Choose a zone in the loaded result.')
                try:
                    _formula(cfg.expressionText, 'The expression')
                except ValueError as exc:
                    return refused(str(exc))
            try:
                state = original(cfg)
            except (ArithmeticError, RecursionError):
                return refused('The expression is nested too deeply or holds a number out of range.')
        if not loaded and state['state'] == 'valid':
            state['warning'] = frame.note()
        if state['message']:
            state['message'] = explain(state['message'], loaded)
        if state['preview']:
            state['preview'] = dict(state['preview'], function_object=NO_FUNCTION_OBJECT)
        return state
    return check


@contextmanager
def using(frame):
    token = _FRAME.set(frame)
    try:
        yield frame
    finally:
        _FRAME.reset(token)


def _frame(window, required):
    try:
        return Frame(window)
    except ValueError as exc:
        if required:
            raise ValueError(NO_FIELDS) from exc
        return _Unloaded()


# ------------------------------------------------------------------ messages
def explain(text, loaded=True):
    """An engine message in SU2 terms."""
    text = str(text).replace('\u2717 ', '')
    match = re.search(r'unknown identifier: ([\w.]+)', text)
    if match and not loaded:
        return UNCHECKED
    if match:
        name = match.group(1)
        if name in SU2_NAMES:
            hint = f'. The solver writes {SU2_NAMES[name]}.'
        elif re.fullmatch(r'\w+_[xyz]', name):
            hint = f'. Write a vector component as {name[:-2]}.{name[-1]}.'
        else:
            hint = '. Use a field of the loaded solution.'
        if hint not in text:
            text += hint
    return text


def _told(value, loaded):
    """Explain the stored-expression errors inside a result."""
    if isinstance(value, dict):
        return {k: explain(v, loaded) if k in ('error', 'message', 'status') and v and isinstance(v, str) else _told(v, loaded)
                for k, v in value.items()}
    return [_told(v, loaded) for v in value] if isinstance(value, (list, tuple)) else value


# ------------------------------------------------------------------ input checks
def _source(value, name):
    if value is None:
        return
    if not isinstance(value, str):
        raise ValueError(f'{name} must be text.')
    if len(value) > TEXT_LIMIT:
        raise ValueError(f'{name} is longer than {TEXT_LIMIT} characters. Split it into several expressions.')


def _formula(value, name):
    """Refuse the names that only a boundary context defines."""
    _source(value, name)
    from su2flow_ui.base.expressions.symbols import RESERVED_PATCH_SYMBOLS
    try:
        tree = ast.parse(value or '0', mode='eval')
    except SyntaxError:
        return                                   # the original parser reports the position
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in RESERVED_PATCH_SYMBOLS \
                and not (node.id == 'pos' and id(node) in called):
            raise ValueError(f'{node.id} is a boundary value. Expressions on results use volume fields.')


def _region(window, value):
    if value and value not in (getattr(window, 'su2_blocks', None) or {}):
        raise ValueError('Choose a zone in the loaded result.')


def _expression(window, values):
    spec = values
    for key in ('spec', 'patch'):
        if key in values:
            spec = values[key]
            if not isinstance(spec, dict):
                raise ValueError(f'{key} must be an object.')
    for key in ('name', 'field_name', 'region'):
        _source(spec.get(key), key)
    for key in ('text', 'expression'):
        _formula(spec.get(key), key)
    dims = spec.get('dimensions')
    if isinstance(dims, (list, tuple)):
        if len(dims) != 7 or any(type(v) is not int for v in dims):
            raise ValueError('dimensions needs seven whole numbers: kg, m, s, K, mol, A, cd.')
    else:
        _source(dims, 'dimensions')
    _region(window, spec.get('region'))


def _volume(values):
    if values.get('context', 'volume') != 'volume':
        raise ValueError('Expressions on results use the volume context only.')


def _names_of(window, values):
    _volume(values)
    _region(window, values.get('region'))
    if values.get('time', 'latest') != 'latest':
        raise ValueError('Every loaded time has the same fields. Use latest.')


def _dry(window, values):
    _volume(values)
    _expression(window, dict(name=values.get('name'), region=values.get('region'),
                             dimensions=values.get('declared_dimensions')))
    _source(values.get('text'), 'text')


def _function(window, values):
    spec = values.get('spec', values.get('patch', values))
    if not isinstance(spec, dict):
        raise ValueError('Describe the function as an object.')
    for key in ('definition', 'name', 'body', 'result_type', 'result_dims', 'description'):
        _source(spec.get(key), key)
    params = spec.get('params')
    if params is not None and not (isinstance(params, list) and all(isinstance(p, dict) for p in params)):
        raise ValueError('params must be a list of objects with name, type and optional dims.')
    for item in params or ():
        if item.keys() - {'name', 'type', 'dims'}:
            raise ValueError('A parameter has name, type and optional dims only.')
        for key, value in item.items():
            _source(value, f'params.{key}')
    if values.get('id') and _FRAME.get().__class__ is _Unloaded:
        from su2flow_ui.base.expression.expression import ExpressionManager, FunctionManager
        from su2flow_ui.base.expressions.symbols import build_dependency_graph
        stored = ExpressionManager.getExpressions()
        users = build_dependency_graph(stored, FunctionManager.getFunctions()).dependants(values['id'])
        if users & {str(x.uuid) for x in stored}:
            raise ValueError('Stored expressions use this function and must be checked again. ' + NO_FIELDS)


# ------------------------------------------------------------------ evaluation
def association(program, fields):
    """'point' or 'cell', the place of every field a program reads."""
    used = {}
    if not program['fields']:
        raise ValueError('Use at least one field in the expression.')
    for name in program['fields']:
        used.setdefault(fields[name][1], name)
    if len(used) > 1:
        raise ValueError(f'{used["point"]} is stored at mesh points and {used["cell"]} in cells. '
                         'Use fields of one kind.')
    return next(iter(used))


def _checked(expression, region):
    from su2flow_ui.base.expressions.validation import make_field_resolver, validate
    _source(expression.expressionText, 'The stored expression')
    resolver = make_field_resolver(region)
    result = validate(expression.expressionText, resolver, expression.dimensions,
                      expr_id=expression.uuid, name=expression.name, region=region)
    if not result.ok:
        raise ValueError(explain(result.errors[0]))
    return result, resolver


def _rows(values, name, count):
    if not isinstance(values, (list, tuple)) or not values or any(type(v) is not int for v in values):
        raise ValueError(f'{name} must be a list of zero-based whole numbers.')
    if min(values) < 0 or max(values) >= count:
        raise ValueError(f'{name} must lie between 0 and {count-1}.')
    return list(values)


def _plain(row):
    return [_plain(v) for v in row] if isinstance(row, list) else row if math.isfinite(row) else None


def calculate(expression, frame, region='', cells=None, points=None):
    """Evaluate one stored expression. The frame must be the active one (see using)."""
    import numpy as np
    from su2flow_ui.case_io.expression_resolver import expression_field_name
    if cells is not None and points is not None:
        raise ValueError('Supply cells or points, not both.')
    # The record belongs to its own region. An unassigned one follows the request.
    if expression.region and region and region != expression.region:
        raise ValueError(f'This expression belongs to region {expression.region}.')
    region = frame.region(expression.region or region)
    checked, resolver = _checked(expression, region)
    program = programs.build(checked.ast, checked.symbol_table)
    place, grid = association(program, resolver.fields), frame.grid(region)
    count = grid.GetNumberOfPoints() if place == 'point' else grid.GetNumberOfCells()
    values = programs.run(program, lambda name: resolver.fields[name][0], count)
    finite = np.isfinite(values) if values.ndim == 1 else np.isfinite(values).all(axis=1)
    scale = values if values.ndim == 1 else np.sqrt(np.sum(values*values, axis=1))
    good = scale[finite & np.isfinite(scale)]
    statistics = dict(count=int(count), finite=int(finite.sum()),
                      minimum=float(good.min()) if good.size else None,
                      maximum=float(good.max()) if good.size else None,
                      quantity='value' if values.ndim == 1 else 'magnitude')
    ids, other, wrong = (points, cells, 'cells') if place == 'point' else (cells, points, 'points')
    if other is not None:
        raise ValueError(f'These values belong to mesh {place}s. Select {place}s, not {wrong}.')
    notes = []
    bad = int(count - finite.sum())
    if bad:
        notes.append(f'{bad} value(s) are not finite and are given as null.')
    if ids is not None:
        ids = _rows(ids, place+'s', count)
        if len(ids)*(values.size//count) > VALUE_LIMIT:
            raise ValueError(f'Select fewer {place}s. One call returns up to {VALUE_LIMIT} numbers.')
        values, finite = values[ids], finite[ids]
    shape, listed = list(values.shape), values.size <= VALUE_LIMIT
    if not listed:
        notes.append(f'More than {VALUE_LIMIT} numbers: values are left out. Select {place}s to read them.')
    inferred = checked.inferred_dimensions
    if inferred is None:
        notes.append('The solver states no units for this combination of fields, so the declared dimensions are unverified.')
    return dict(expression_id=str(expression.uuid), name=expression.name,
                field_name=expression_field_name(expression), time=frame.stamp, region=region,
                association=place, result_type=checked.result_type.name.lower(), shape=shape, ids=ids,
                values=_plain(values.tolist()) if listed else None,
                finite_mask=finite.tolist() if listed else None, statistics=statistics,
                dimensions=None if inferred is None else list(inferred),
                declared_dimensions=expression.dimensions, source='loaded fields', note=' '.join(notes))


def _time(value):
    if value in ('latest', 'current') and isinstance(value, str):
        return {'timeMode': value}
    if type(value) not in (int, float, str):
        raise ValueError('Choose latest, current or a numeric time.')
    return {'timeMode': 'time', 'timeValue': value}


def evaluate(window, id, time='latest', region='', cells=None, points=None):
    classic.GUARDS['store'](window, {})
    if not isinstance(region, str):
        raise ValueError('Expected a loaded region name.')
    from su2flow_ui.base.expression.expression import ExpressionManager
    expression = next((x for x in ExpressionManager.getExpressions() if str(x.uuid) == str(id)), None)
    if expression is None:
        raise ValueError('No stored expression has this ID.')
    from su2flow_ui.base.expressions import ExpressionError
    with using(Frame(window, _time(time))) as frame:
        try:
            return calculate(expression, frame, region, cells, points)
        except ExpressionError as exc:
            raise ValueError(explain(exc)) from exc
        except (ArithmeticError, RecursionError) as exc:
            raise ValueError('The expression is nested too deeply or holds a number out of range.') from exc


# ------------------------------------------------------------------ the commands
_ID = 'Expression ID from results.expressions.list.'
_FID = 'Function ID from results.expressions.functions.'
_ETAG = 'Etag read with the record. A changed record is refused.'
_FIELDS = ('Fields: text (the formula on field names), dimensions (seven whole numbers for kg, m, s, K, mol, A, cd), '
           'name, field_name and region.')
_CALL = ('Fields: name, params (a list of {name, type, dims}), body, result_type (scalar or vector), result_dims '
         'and description. The body uses only its parameters.')
_REMOVE = {'policy': 'Clear all references before removal.', 'if_match': 'Supply the current etag.'}
_TEXTS = dict(name='Expression name. Other expressions refer to it by this name.',
              expression='Formula on field names, for example mag(Velocity)*2.',
              dimensions='Seven whole numbers in brackets for kg, m, s, K, mol, A, cd.',
              field_name='Name of the evaluated field. Empty uses the expression name.',
              region='Loaded region. Empty uses the selected region.')
R = classic.Route
# name: (route, needs loaded SU2 fields)
ROUTES = {
    'expressions.expressions.list': (R('store'), False),
    'expressions.expression.add': (R('store', check=_expression, notes=dict(
        _TEXTS, id='UUID for the new expression. Empty draws a new one.')), True),
    'expressions.expression.edit': (R('store', check=_expression, notes=dict(_TEXTS, id=_ID)), True),
    'expressions.expression.usage': (R('store', notes=dict(id=_ID)), False),
    'expressions.expression.remove': (R('store', notes=dict(id=_ID)), False),
    'expressions.functions.list': (R('store'), False),
    'expressions.function.save': (R('store', check=_function), False),
    'expressions.function.remove': (R('store', notes=dict(id=_FID)), False),
    'results.expressions.list': (R('store'), False),
    'results.expressions.get': (R('store', notes=dict(id=_ID)), False),
    'results.expressions.create': (R('store', check=_expression, notes=dict(
        spec='name and text are required. ' + _FIELDS)), True),
    'results.expressions.set': (R('store', check=_expression, notes=dict(
        id=_ID, patch='Changes. ' + _FIELDS, if_match=_ETAG)), True),
    'results.expressions.rename': (R('store', check=_expression, notes=dict(
        id=_ID, name='New name. Expressions that use the old name follow.', if_match=_ETAG)), True),
    'results.expressions.rename_output': (R('store', check=_expression, notes=dict(
        id=_ID, field_name='New name of the evaluated field.', if_match=_ETAG)), True),
    'results.expressions.remove': (R('store', omit=('purge_outputs',), check=classic._refuse_policy, etag=True,
                                     notes=dict(_REMOVE, id=_ID)), False),
    'results.expressions.references': (R('store', notes=dict(id=_ID)), False),
    'results.expressions.dependency_graph': (R('store', notes=dict(
        ids='Expression or function IDs. Null returns the whole graph.')), False),
    'results.expressions.functions': (R('store'), False),
    'results.expressions.function': (R('store', notes=dict(id=_FID)), False),
    'results.expressions.define_function': (R('store', check=_function, notes=dict(
        spec='name, params and body are required. ' + _CALL)), False),
    'results.expressions.set_function': (R('store', check=_function, notes=dict(
        id=_FID, patch='Changes. ' + _CALL, if_match=_ETAG)), False),
    'expressions.expression.check': (R('store', check=lambda window, v: _source(v.get('expression'), 'expression'),
                                       notes=_TEXTS), False),
    'expressions.function.parse': (R('store', check=lambda window, v: _source(v.get('definition'), 'definition')),
                                   False),
    'results.expressions.grammar': (R('store'), False),
    'results.expressions.symbols': (R('store', omit=('patch',), check=lambda window, v: _names_of(window, v), notes=dict(
        region=_TEXTS['region'], time='latest only. The names of the shown frame are listed.',
        context='volume only.')), True),
    'results.expressions.validate': (R('store', check=lambda window, v: _dry(window, v), notes=dict(
        text=_TEXTS['expression'], region=_TEXTS['region'], declared_dimensions=_TEXTS['dimensions'],
        context='volume only.', name='Name the expression would get. It may not refer to itself.',
        id='Stored expression this text would replace.')), False),
    'results.expressions.remove_function': (R('store', check=classic._refuse_policy, etag=True,
                                              notes=dict(_REMOVE, id=_FID)), False),
}
NAMES = (*ROUTES, 'results.expressions.evaluate', 'results.expressions.fields',
         'results.expressions.show_field', 'results.expressions.hide_field')

_NUMBERS = {'type': ['array', 'null'], 'items': {'type': ['number', 'null', 'array']}}
_EVALUATE = {
    'id': dict(type='string', nullable=False, description=_ID),
    'time': dict(type='any', nullable=False, schema={'oneOf': [{'type': 'number'}, {'type': 'string'}]},
                 description='latest, current or an imported time in seconds.'),
    'region': dict(type='string', nullable=False, description=_TEXTS['region']),
    'cells': dict(type='array', nullable=True, schema={'items': {'type': 'integer', 'minimum': 0}, 'minItems': 1},
                  description='Zero-based cell IDs, for an expression on cell fields. Null reads every cell.'),
    'points': dict(type='array', nullable=True, schema={'items': {'type': 'integer', 'minimum': 0}, 'minItems': 1},
                   description='Zero-based mesh point IDs, for an expression on point fields. Null reads every point.'),
}
_EVALUATED = dict(
    type='object', required=['expression_id', 'association', 'values', 'statistics'],
    description='Values in mesh order. Nothing is written to a file. Non-finite values are null.',
    properties=dict(
        expression_id={'type': 'string'}, name={'type': 'string'}, field_name={'type': 'string'},
        time={'type': ['string', 'number', 'null']}, region={'type': 'string'},
        association={'enum': ['point', 'cell']}, result_type={'enum': ['scalar', 'vector']},
        shape={'type': 'array', 'items': {'type': 'integer'}},
        ids={'type': ['array', 'null'], 'items': {'type': 'integer'}}, values=_NUMBERS,
        finite_mask={'type': ['array', 'null'], 'items': {'type': 'boolean'}},
        statistics={'type': 'object', 'description': 'Finite minimum and maximum over the whole zone.'},
        dimensions={'type': ['array', 'null'], 'description': 'Verified kg, m, s, K, mol, A, cd, or null when unknown.'},
        declared_dimensions={'type': 'string'}, source={'type': 'string'}, note={'type': 'string'}))


def _stored(window, op, route, needs_fields):
    routed = classic._route(window, op, route)

    async def invoke(**values):
        classic.GUARDS['store'](window, values)
        frame = _frame(window, False)
        if needs_fields and isinstance(frame, _Unloaded):    # prepared before a run: known names, no values
            spec = values.get('spec') or values.get('patch') or values
            text = spec.get('text') or spec.get('expression') or '' if isinstance(spec, dict) else ''
            frame = _Expected(window, text if isinstance(text, str) else '')
        with using(frame):
            loaded = not isinstance(frame, _Unloaded)
            try:
                result = _told(await routed(**values), loaded)
            except ValueError as exc:
                raise ValueError(explain(exc, loaded)) from exc
            except (ArithmeticError, RecursionError) as exc:
                raise ValueError('The expression is nested too deeply or holds a number out of range.') from exc
        from .result_expressions_field import follow
        follow(window)
        return result

    for name in ('__name__', '__signature__', '_su2_contract', '_su2_result'):
        setattr(invoke, name, getattr(routed, name))
    return invoke


def commands(window):
    from su2flow_ui.commands import default_registry
    install()
    operations = default_registry().operations
    found = {name: _stored(window, operations[name], *spec) for name, spec in ROUTES.items()}
    for call in found.values():
        if 'context' in call._su2_contract:
            call._su2_contract['context'].update(choices=['volume'], schema={'type': 'string'})

    def run(id, time='latest', region='', cells=None, points=None):
        return evaluate(window, id, time, region, cells, points)
    run._su2_contract, run._su2_result = _EVALUATE, _EVALUATED
    from . import result_expressions_field
    return {**found, 'results.expressions.evaluate': run, **result_expressions_field.commands(window)}
