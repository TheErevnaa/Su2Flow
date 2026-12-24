# -*- coding: utf-8 -*-
"""``results().expressions`` -- user expressions and functions (owner MON-EXPR,
API_CONTRACTS §10, EXPRESSION_CONTRACTS E1-E9).

19 ops plus the two declared extras ``register_reference_slot`` and
``detach_slot``.  Every refusal of the base layer
(``su2flow_ui.base.expressions``) is mapped onto the frozen taxonomy by
:func:`api_error_of`.
"""
from __future__ import annotations

import hashlib
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ._base import SubAPI
from ._tx import transaction, write_json_atomic
from .errors import (CycleError, DependencyError, DimensionError, ExpressionSyntaxErr, ExpressionTypeErr,
                     InactiveFieldError, NameCollisionError, NotFoundError, ReferencedError, RegionUnavailableError,
                     ResultsApiError, UnsupportedError, ValidationError)
from .types import (ObjectRef, OpReceipt, Reference, ValidationReport, _ApiValue, check_etag,
                    etag_of_element, parse_dimensions)

# ------------------------------------------------------------------ grammar tables (EXP-01)
# The typed overloads of type_checker.check_type; A1 asserts the keys equal
# parser.WHITELIST_FUNCTIONS, so the table cannot drift from the parser.
BUILTIN_SIGNATURES = {
    'mag': (('S',), 'S', ('V',), 'S'),
    'magSqr': (('S',), 'S', ('V',), 'S'),
    'sqrt': (('S',), 'S'), 'exp': (('S',), 'S'), 'log': (('S',), 'S'), 'log10': (('S',), 'S'),
    'sin': (('S',), 'S'), 'cos': (('S',), 'S'), 'tan': (('S',), 'S'), 'asin': (('S',), 'S'),
    'acos': (('S',), 'S'), 'atan': (('S',), 'S'), 'sinh': (('S',), 'S'), 'cosh': (('S',), 'S'),
    'tanh': (('S',), 'S'), 'pos': (('S',), 'S'), 'neg': (('S',), 'S'), 'sign': (('S',), 'S'),
    'pow': (('S', 'S'), 'S'), 'min': (('S', 'S'), 'S'), 'max': (('S', 'S'), 'S'),
    'atan2': (('S', 'S'), 'S'),
}
OPERATOR_SIGNATURES = {
    '+': ((('S', 'S'), 'S'), (('V', 'V'), 'V')),
    '-': ((('S', 'S'), 'S'), (('V', 'V'), 'V')),
    '*': ((('S', 'S'), 'S'), (('S', 'V'), 'V'), (('V', 'S'), 'V')),
    '/': ((('S', 'S'), 'S'), (('V', 'S'), 'V')),
    'unary -': ((('S',), 'S'), (('V',), 'V')),
    'unary +': ((('S',), 'S'), (('V',), 'V')),
}
COMPONENT_RULE = ('.x/.y/.z on a resolved vector symbol gives a scalar; a dotted name that is a symbol '
                  '(for example flow.p) is one name (E2)')
SPEC_KEYS = ('name', 'text', 'dimensions', 'field_name', 'region')
FUNCTION_KEYS = ('name', 'params', 'body', 'result_type', 'result_dims', 'description')
OUTPUTS_RECORD = ('results', '.expression_outputs.json')


# ------------------------------------------------------------------ values
@dataclass(frozen=True)
class ExpressionRecord(_ApiValue):
    id: str
    name: str
    text: str
    declared_dims: str
    inferred_dims: Optional[str]
    field_name: str
    region: str
    result_type: Optional[str]
    depends_on: tuple
    valid: bool
    error: str
    etag: str


@dataclass(frozen=True)
class FunctionRecord(_ApiValue):
    id: str
    name: str
    signature: str
    params: tuple
    body: str
    result_type: str
    result_dims: Optional[str]
    description: str
    callers: tuple
    etag: str


@dataclass(frozen=True)
class FieldArray(_ApiValue):
    expression_id: str
    field_name: str
    time: str
    region: str
    association: str
    values: tuple
    shape: tuple
    finite_mask: tuple
    dimensions: Optional[tuple]
    source_file: str
    sha256: str
    note: str = ''


@dataclass(frozen=True)
class MaterializationReceipt(_ApiValue):
    ids: tuple
    times: tuple
    files: tuple            # ({'path', 'sha256', 'expression_id', 'time'}, ...)
    generation: int
    record: str


# ------------------------------------------------------------------ error mapping
def _span(exc):
    span = getattr(exc, 'span', None)
    if span:
        return list(span)
    col = getattr(exc, 'col_offset', None)
    return None if col is None else [col, col + 1]


def api_error_of(exc, path: str = 'text') -> Exception:
    """The frozen-taxonomy error for a base-layer refusal (returned, not raised)."""
    from su2flow_ui.base.expressions import ExpressionSyntaxError, ExpressionTypeError
    from su2flow_ui.base.expressions import errors as B
    if isinstance(exc, ResultsApiError):
        return exc
    msg = str(getattr(exc, 'msg', '') or exc)
    one = {'path': path, 'message': msg}
    if _span(exc) is not None:
        one['span'] = _span(exc)
    if isinstance(exc, str):
        code = 'dimensions_syntax' if 'Dimension string' in exc else 'invalid'
        return ValidationError(errors=[{'path': 'dimensions' if code == 'dimensions_syntax' else path,
                                        'code': code, 'message': exc}])
    if isinstance(exc, ExpressionSyntaxError):
        return ExpressionSyntaxErr(errors=[one])
    if isinstance(exc, B.DimensionError):
        return DimensionError(errors=[dict(one, expected=str(exc.expected), got=str(exc.got))])
    if isinstance(exc, ExpressionTypeError):
        return ExpressionTypeErr(errors=[one])
    if isinstance(exc, B.InactiveFieldError):
        return InactiveFieldError(errors=[dict(one, field=exc.field, via=exc.via or '')])
    if isinstance(exc, B.NameCollisionError):
        return NameCollisionError(errors=[dict(one, path='name', name=exc.name)])
    if isinstance(exc, B.CycleError):
        return CycleError(msg, cycle=[str(c) for c in exc.cycle])
    if isinstance(exc, B.DependencyError):
        return DependencyError(msg, missing=list(exc.dependants))
    if isinstance(exc, B.InlineSizeError):
        return ValidationError(errors=[dict(one, code='inline_size')])
    if isinstance(exc, B.FunctionDefinitionError):
        return ValidationError(errors=[dict(one, path='function', code='function_definition')])
    if isinstance(exc, LookupError):
        return NotFoundError(msg)
    if isinstance(exc, ValueError):
        return ValidationError(errors=[dict(one, code='invalid')])
    return exc


@contextmanager
def _tx_mapped(path='text'):
    """A transaction whose base-layer refusals leave as taxonomy errors, not PersistenceError."""
    with transaction():
        try:
            yield
        except ResultsApiError:
            raise
        except Exception as exc:  # noqa: BLE001 -- mapped onto the taxonomy, rolled back
            _raise_mapped(exc, path)


def _raise_mapped(exc, path='text'):
    mapped = api_error_of(exc, path)
    if mapped is exc:
        raise exc
    raise mapped from (exc if isinstance(exc, BaseException) else None)


# ------------------------------------------------------------------ model access
def _mgr():
    from su2flow_ui.base.expression import expression
    return expression


def _expressions():
    return _mgr().ExpressionManager.getExpressions()


def _find(eid):
    x = next((e for e in _expressions() if str(e.uuid) == str(eid)), None)
    if x is None:
        raise NotFoundError(f'expression {eid} not found', id=str(eid))
    return x


def _find_function(fid):
    f = _mgr().FunctionManager.getFunction(str(fid))
    if f is None:
        raise NotFoundError(f'function {fid} not found', id=str(fid))
    return f


def _etag_at(xpath) -> str:
    from su2flow_ui.coredb import coredb
    return etag_of_element(coredb.CoreDB().getElement(xpath))


def _expr_etag(eid) -> str:
    return _etag_at(f'{_mgr().EXPRESSION_XPATH}[uuid="{eid}"]')


def _func_etag(fid) -> str:
    return _etag_at(f'{_mgr().FUNCTION_XPATH}[uuid="{fid}"]')


def _field_name(x) -> str:
    from su2flow_ui.case_io.expression_resolver import expression_field_name
    return expression_field_name(x)


def _graph():
    from su2flow_ui.base.expressions.symbols import build_dependency_graph
    return build_dependency_graph(_expressions(), _mgr().FunctionManager.getFunctions())


def _record(x, graph=None) -> ExpressionRecord:
    from su2flow_ui.base.expressions.validation import make_field_resolver, validate
    graph = graph or _graph()
    try:
        res = validate(x.expressionText, make_field_resolver(x.region or ''), x.dimensions,
                       expr_id=x.uuid, name=x.name, region=x.region or '')
        ok, err = res.ok, (res.errors[0] if res.errors else '')
        rtype = None if res.result_type is None else res.result_type.name.lower()
        inferred = None if res.inferred_dimensions is None else str(res.inferred_dimensions)
    except Exception as exc:  # noqa: BLE001 -- a broken saved expression is reported, not raised
        ok, err, rtype, inferred = False, str(exc), None, None
    deps = tuple(graph.nodes.get(i, ('', i))[1] for i in graph.direct_deps(str(x.uuid)))
    return ExpressionRecord(id=str(x.uuid), name=x.name, text=x.expressionText, declared_dims=x.dimensions,
                            inferred_dims=inferred, field_name=_field_name(x), region=x.region or '',
                            result_type=rtype, depends_on=deps, valid=ok, error=err, etag=_expr_etag(x.uuid))


def _function_record(f) -> FunctionRecord:
    callers = tuple(f'{k}:{n}' for k, n in _mgr().FunctionManager.callers(f.uuid))
    return FunctionRecord(id=str(f.uuid), name=f.name, signature=f.signature(),
                          params=tuple({'name': p.name, 'type': p.type, 'dims': p.dims} for p in f.params),
                          body=f.body, result_type=f.result_type, result_dims=f.result_dims,
                          description=f.description or '', callers=callers, etag=_func_etag(f.uuid))


def _check_keys(spec, allowed, errs):
    if not isinstance(spec, dict):
        errs.append({'path': '', 'code': 'shape', 'message': 'spec must be a dict'})
        return
    for k in spec:
        if k not in allowed:
            errs.append({'path': k, 'code': 'unknown_key', 'message': f'{k!r} is not an option'})


def _config_from(spec, existing=None):
    """ExpressionConfiguration for ``spec`` (validation of shape only)."""
    import copy
    E = _mgr()
    errs = []
    _check_keys(spec, SPEC_KEYS, errs)
    if errs:
        raise ValidationError(errors=errs)
    if existing is None:
        from uuid import uuid4
        cfg = E.ExpressionConfiguration(uuid4(), '', '')
    else:
        cfg = copy.deepcopy(existing)
    if 'name' in spec:
        cfg.name = str(spec['name'] or '').strip()
    if 'text' in spec:
        cfg.expressionText = str(spec['text'] or '').strip()
    if 'dimensions' in spec:
        d = spec['dimensions']
        cfg.dimensions = ('[' + ' '.join(str(int(v)) for v in d) + ']') if isinstance(d, (tuple, list)) \
            else str(d or '').strip()
    if 'field_name' in spec:
        cfg.fieldName = str(spec['field_name'] or '').strip()
    if 'region' in spec:
        cfg.region = str(spec['region'] or '').strip()
    if not cfg.name:
        errs.append({'path': 'name', 'code': 'required', 'message': 'name is required'})
    elif not re.match(r'^[A-Za-z_][A-Za-z0-9_.]*$', cfg.name) or '"' in cfg.name:
        errs.append({'path': 'name', 'code': 'name_syntax',
                     'message': f"name {cfg.name!r} is not an identifier (letters, digits, '_', '.')"})
    if not cfg.expressionText:
        errs.append({'path': 'text', 'code': 'expression_syntax', 'message': 'Empty expression'})
    if cfg.fieldName and not re.match(r'^[A-Za-z_][A-Za-z0-9_]*$', cfg.fieldName):
        errs.append({'path': 'field_name', 'code': 'name_syntax',
                     'message': f'field name {cfg.fieldName!r} is not a valid field name'})
    if cfg.dimensions or 'dimensions' in spec:
        try:
            dims = parse_dimensions(cfg.dimensions)
        except Exception:  # noqa: BLE001 -- any parse refusal is the one dimensions_syntax error
            dims = ()
        if dims is None:
            errs.append({'path': 'dimensions', 'code': 'required', 'message': 'dimensions are required'})
        elif len(dims) != 7 or not all(isinstance(v, int) for v in dims):
            errs.append({'path': 'dimensions', 'code': 'dimensions_syntax',
                         'message': 'Dimension string must be 7 integers enclosed in square brackets.'})
    if cfg.region:
        from su2flow_ui.coredb import coredb
        if cfg.region not in coredb.CoreDB().getRegions():
            raise RegionUnavailableError(f'no region {cfg.region!r}', region=cfg.region)
    if errs:
        if all(e['code'] == 'expression_syntax' for e in errs):
            raise ExpressionSyntaxErr(errors=errs)
        raise ValidationError(errors=errs)
    return cfg


def _function_from(spec, existing=None):
    import copy
    from uuid import uuid4
    from su2flow_ui.base.expressions.symbols import FunctionDef, Param
    errs = []
    _check_keys(spec, FUNCTION_KEYS, errs)
    if errs:
        raise ValidationError(errors=errs)
    f = copy.deepcopy(existing) if existing is not None else FunctionDef(uuid4(), '', (), '')
    if 'name' in spec:
        f.name = str(spec['name'] or '').strip()
    if 'body' in spec:
        f.body = str(spec['body'] or '').strip()
    if 'result_type' in spec:
        f.result_type = str(spec['result_type'] or 'scalar').lower()
    if 'result_dims' in spec:
        f.result_dims = (str(spec['result_dims']).strip() or None) if spec['result_dims'] is not None else None
    if 'description' in spec:
        f.description = str(spec['description'] or '')
    if 'params' in spec:
        params = []
        for i, p in enumerate(spec['params'] or ()):
            if isinstance(p, dict):
                params.append(Param(str(p.get('name', '')), str(p.get('type', 'scalar')).lower(),
                                    p.get('dims') or None))
            elif isinstance(p, (tuple, list)) and p:
                params.append(Param(*[str(v) if v is not None else None for v in p]))
            else:
                errs.append({'path': f'params[{i}]', 'code': 'shape', 'message': 'a param is {name, type, dims?}'})
        f.params = tuple(params)
    if f.result_type not in ('scalar', 'vector'):
        errs.append({'path': 'result_type', 'code': 'choice', 'message': "result_type is 'scalar' or 'vector'"})
    for i, p in enumerate(f.params):
        if p.type not in ('scalar', 'vector'):
            errs.append({'path': f'params[{i}].type', 'code': 'choice', 'message': "type is 'scalar' or 'vector'"})
        if p.dims:
            try:
                parse_dimensions(p.dims)
            except ValidationError as e:
                errs.extend(dict(x, path=f'params[{i}].dims') for x in e.errors)
    if f.result_dims:
        try:
            parse_dimensions(f.result_dims)
        except ValidationError as e:
            errs.extend(dict(x, path='result_dims') for x in e.errors)
    if errs:
        raise ValidationError(errors=errs)
    return f


# ------------------------------------------------------------------ consumers of an output field
def _output_field_consumers(x) -> list:
    """(kind, id, name, slot) of objects that name the expression's OUTPUT FIELD."""
    out = []
    old = _field_name(x)
    from su2flow_ui.base.monitor.monitor import MonitorManager
    for m in MonitorManager.getFunctionObjectMonitors():
        if old in m.fields:
            out.append(('monitor', str(m.monitorBase.uuid), m.monitorBase.name, 'monitor.fields'))
    try:
        from su2flow_ui.base.plot.plot_definition import PlotDefinitionManager
        plots = PlotDefinitionManager.plots()
    except Exception:  # noqa: BLE001 -- no plot store
        plots = []

    def mentions(v):
        if isinstance(v, dict):
            return any(mentions(i) for i in v.values())
        if isinstance(v, (list, tuple)):
            return any(mentions(i) for i in v)
        return isinstance(v, str) and re.search(rf'(^|[^A-Za-z0-9_.]){re.escape(old)}($|[^A-Za-z0-9_])', v)

    for p in plots:
        if mentions(p.options):
            out.append(('plot', str(p.uuid), p.name, 'plot.options'))
    return out


def _slot_name(kind, slot) -> str:
    return {'expressionText': 'expression.dependsOn', 'expressionRefs': f'{kind}.expressionRefs'}.get(slot, slot)


# ------------------------------------------------------------------ runtime helpers (A ops)
def _sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _case_field_names(table) -> list:
    """Case-field names a region's table resolves: active fields, species, scalars, standard fields."""
    from su2flow_ui.base.expressions.validation import _STANDARD_FIELDS_DATACLASS
    r = getattr(table, '_field_resolver', None)
    if r is None:
        return []
    names = set(getattr(r, 'active_names', ())) | set(getattr(r, 'active_species', ())) \
        | set(getattr(r, 'user_scalars', ())) | set(_STANDARD_FIELDS_DATACLASS)
    out = []
    for n in sorted(names):
        try:
            if r(n) is not None:
                out.append(n)
        except Exception:  # noqa: BLE001 -- an unresolvable name is not a field symbol
            continue
    return out


# ------------------------------------------------------------------ the sub-API
class ExpressionsAPI(SubAPI):
    NAME = 'expressions'

    # EXP-01 D
    def grammar(self) -> dict:
        from su2flow_ui.base.expressions.dimensions import UNIT_CONSTANTS
        from su2flow_ui.base.expressions.parser import WHITELIST_FUNCTIONS
        functions = {}
        for fn in sorted(WHITELIST_FUNCTIONS):
            sig = BUILTIN_SIGNATURES[fn]
            functions[fn] = [{'args': list(sig[i]), 'result': sig[i + 1]} for i in range(0, len(sig), 2)]
        users = []
        if self.ctx is not None:
            users = [f.signature() for f in _mgr().FunctionManager.getFunctions()]
        return {'functions': functions,
                'operators': {op: [{'args': list(a), 'result': r} for a, r in sigs]
                              for op, sigs in OPERATOR_SIGNATURES.items()},
                'constants': ['pi'] + sorted(UNIT_CONSTANTS),
                'component_rule': COMPONENT_RULE,
                'user_functions': users}

    # EXP-02 D
    def symbols(self, *, region='', time='latest', context='volume', patch=None) -> dict:
        self._require_case()
        from su2flow_ui.base.expressions.symbols import build_symbol_table
        patch_symbols = None
        if context == 'patch':
            import importlib.util
            if importlib.util.find_spec('su2flow_ui.base.expressions.patch_context') is None:
                raise UnsupportedError('the patch context is provided by the BC package (E10)',
                                       reason='not_registered')
            from su2flow_ui.base.expressions import patch_context
            patch_symbols = (patch_context.patch_symbols(region, patch) if hasattr(patch_context, 'patch_symbols') else patch_context.patch_symbol_entries(region))  # noqa: E501 -- BC exports patch_symbol_entries
        elif context != 'volume':
            raise ValidationError(errors=[{'path': 'context', 'code': 'choice',
                                           'message': "context is 'volume' or 'patch'"}])
        if region:
            from su2flow_ui.coredb import coredb
            if region not in coredb.CoreDB().getRegions():
                raise RegionUnavailableError(f'no region {region!r}', region=region)
        table = build_symbol_table(region or '', context=context, time=time, patch_symbols=patch_symbols)
        # E2 step 2: the table resolves case fields lazily; list them (active ones and the
        # inactive standard fields, each with its `active` flag).
        for name in _case_field_names(table):
            table.lookup(name)
        entries = []
        for name in table.names():
            s = table.lookup(name)
            if s is None:
                continue
            entries.append({'name': s.name, 'kind': s.kind,
                            'type': None if s.ftype is None else s.ftype.name.lower(),
                            'dims': None if s.dims is None else str(s.dims), 'region': s.region,
                            'active': s.active, 'source': s.source,
                            'id': None if s.id is None else str(s.id), 'field_name': s.field_name})
        return {'region': region or '', 'context': context, 'time': time, 'entries': entries,
                'functions': [f.signature() for f in table.functions.values()],
                'errors': {k: str(v) for k, v in table.errors.items()},
                'collisions': [list(c) for c in table.collisions]}

    # EXP-03 G
    def list(self) -> tuple:
        self._require_case()
        graph = _graph()
        return tuple(_record(x, graph) for x in _expressions())

    # EXP-04 G
    def get(self, id) -> ExpressionRecord:
        self._require_case()
        return _record(_find(id))

    # EXP-05 P
    def validate(self, text, *, region='', declared_dimensions='[0 0 0 0 0 0 0]', context='volume',
                 name=None, id=None) -> ValidationReport:
        from su2flow_ui.base.expressions.symbols import build_dependency_graph
        from su2flow_ui.base.expressions.validation import make_field_resolver, validate
        self._require_case()
        if context != 'volume':
            raise UnsupportedError('patch-context validation is BC-04 (setup_options().boundary_expressions)',
                                   reason='not_offered')
        if isinstance(declared_dimensions, (tuple, list)):
            from .expression_output_guards import dimensions_text    # P3-01: no rounding, one rule
            declared_dimensions = dimensions_text(declared_dimensions)
        res = validate(str(text), make_field_resolver(region or ''), str(declared_dimensions),
                       expr_id=id, name=name, region=region or '')
        errors = []
        for obj in res.error_objects:
            mapped = api_error_of(obj)
            if isinstance(mapped, ValidationError):
                errors.extend(mapped.errors)
            elif isinstance(mapped, ResultsApiError):
                errors.append({'path': 'text', 'code': mapped.code, 'message': mapped.message,
                               **{k: v for k, v in mapped.details.items() if k in ('cycle', 'missing')}})
            else:
                errors.append({'path': 'text', 'code': 'invalid', 'message': str(obj)})
        extra = {'result_type': None if res.result_type is None else res.result_type.name.lower(),
                 'inferred_dims': None if res.inferred_dimensions is None else str(res.inferred_dimensions),
                 'referenced': list(res.referenced_fields), 'depends_on': [], 'transitive': [],
                 'topo_order': []}
        table = res.symbol_table
        if res.ok and table is not None:
            dep_ids = [str(table.lookup(n).id) for n in res.referenced_fields
                       if table.lookup(n) is not None and table.lookup(n).kind == 'expression']
            fn_ids = [str(f.uuid) for n, f in table.functions.items() if re.search(rf'\b{re.escape(n)}\s*\(', text)]
            graph = build_dependency_graph(_expressions(), _mgr().FunctionManager.getFunctions())
            names = {i: graph.nodes.get(i, ('', i))[1] for i in graph.nodes}
            extra['depends_on'] = sorted(names.get(i, i) for i in dep_ids + fn_ids)
            closure = graph.closure(dep_ids + fn_ids)
            extra['transitive'] = sorted(names.get(i, i) for i in closure)
            extra['topo_order'] = [names.get(i, i) for i in graph.topo_order(closure)] if closure else []
        return ValidationReport(res.ok, tuple(errors), tuple(res.warnings), extra)

    # EXP-06 T
    def create(self, spec) -> OpReceipt:
        self._guard_mutation('EXP-06')
        cfg = _config_from(spec)
        try:
            with _tx_mapped('text'):
                _mgr().createExpressionChecked(cfg)
        except Exception as exc:  # noqa: BLE001 -- mapped onto the taxonomy
            _raise_mapped(exc)
        return OpReceipt('EXP-06', ObjectRef('expression', str(cfg.uuid)), None, _expr_etag(cfg.uuid),
                         self.ctx.current_generation(), True)

    # EXP-07 T
    def set(self, id, patch, *, if_match=None) -> OpReceipt:
        self._guard_mutation('EXP-07')
        x = _find(id)
        before = _expr_etag(id)
        check_etag(before, if_match)
        patch = dict(patch or {})
        new = _config_from(patch, existing=x)
        renamed = new.name != x.name
        output_moved = _field_name(new) != _field_name(x) and (not renamed or 'field_name' in patch)
        try:
            with _tx_mapped('text'):
                if renamed:
                    _mgr().renameExpression(x.uuid, new.name)
                    cur = _find(id)
                    new.fieldName = new.fieldName if 'field_name' in patch else cur.fieldName
                if output_moved:
                    self._move_output_consumers(x, _field_name(new))
                _mgr().updateExpressionChecked(new)
        except Exception as exc:  # noqa: BLE001
            _raise_mapped(exc)
        return OpReceipt('EXP-07', ObjectRef('expression', str(id)), before, _expr_etag(id),
                         self.ctx.current_generation(), True)

    # EXP-08 T
    def rename(self, id, name, *, if_match=None) -> OpReceipt:
        self._guard_mutation('EXP-08')
        x = _find(id)
        before = _expr_etag(id)
        check_etag(before, if_match)
        renamed = _config_from({'name': name}, existing=x)
        _ensure_consumer_slots()   # AH RF P2-01: every report consumer pins a label-derived field
        try:
            with _tx_mapped('name'):
                # FF-0815 (1): a label-derived output field that a monitor or plot names (by field name, not
                # by id, so renameExpression's D-4 pin does not see them) is pinned first, so the rename
                # cannot move the field from under them
                if _field_name(renamed) != _field_name(x) and _output_field_consumers(x):
                    import copy
                    pinned = copy.deepcopy(x)
                    pinned.fieldName = _field_name(x)
                    _mgr().updateExpressionChecked(pinned)
                _mgr().renameExpression(x.uuid, str(name).strip())
        except Exception as exc:  # noqa: BLE001
            _raise_mapped(exc, 'name')
        return OpReceipt('EXP-08', ObjectRef('expression', str(id)), before, _expr_etag(id),
                         self.ctx.current_generation(), True)

    def _move_output_consumers(self, x, new_field):
        """Update every consumer slot naming the old output field, or refuse (EXP-09)."""
        from su2flow_ui.base.monitor.monitor import MonitorManager
        old = _field_name(x)
        consumers = _output_field_consumers(x)
        blocked = [c for c in consumers if c[0] != 'monitor']
        if blocked:
            raise ReferencedError(f"output field '{old}' is used by slots this API cannot rewrite",
                                  references=[Reference(k, i, n, s) for k, i, n, s in blocked])
        for _k, mid, _n, _s in consumers:
            m = MonitorManager.getFunctionObjectMonitor(mid)
            m.fields = [new_field if f == old else f for f in m.fields]
            MonitorManager.updateFunctionObjectMonitor(m)
        from su2flow_ui.services.results_api._expression_refs import retarget_report_fields
        retarget_report_fields(x.uuid, old, new_field)   # AH RF P2-01: both report stores, by id

    # EXP-09 T
    def rename_output(self, id, field_name, *, if_match=None) -> OpReceipt:
        self._guard_mutation('EXP-09')
        x = _find(id)
        before = _expr_etag(id)
        check_etag(before, if_match)
        new = _config_from({'field_name': field_name}, existing=x)
        if not new.fieldName:
            raise ValidationError(errors=[{'path': 'field_name', 'code': 'required',
                                           'message': 'an output field name is required'}])
        try:
            with _tx_mapped('field_name'):
                self._move_output_consumers(x, _field_name(new))
                _mgr().updateExpressionChecked(new)
        except Exception as exc:  # noqa: BLE001
            _raise_mapped(exc, 'field_name')
        return OpReceipt('EXP-09', ObjectRef('expression', str(id)), before, _expr_etag(id),
                         self.ctx.current_generation(), True)

    # EXP-10 T
    def remove(self, id, *, policy='refuse', purge_outputs=False, if_match=None) -> OpReceipt:
        self._guard_mutation('EXP-10', post_process=bool(purge_outputs))
        x = _find(id)
        before = _expr_etag(id)
        check_etag(before, if_match)
        if policy not in ('refuse', 'detach'):
            raise ValidationError(errors=[{'path': 'policy', 'code': 'choice',
                                           'message': "policy is 'refuse' or 'detach'"}])
        refs = self.references(id)
        if refs and policy == 'refuse':
            raise ReferencedError(f"expression '{x.name}' is referenced", references=refs)
        detachers = _mgr().reference_detachers()
        undetachable = [r for r in refs if r.kind not in detachers]
        if undetachable:
            raise UnsupportedError('no detacher for: ' + ', '.join(f'{r.kind} {r.name} ({r.slot})'
                                                                  for r in undetachable),
                                   reason='not_offered', references=undetachable)
        try:
            with _tx_mapped('text'):
                for r in refs:
                    detachers[r.kind](r.id, str(x.uuid))
                _mgr().removeExpressionChecked(x.uuid)
                if purge_outputs:
                    purged = self._purge_outputs([str(x.uuid)])   # AK FU2: kept files go in the receipt
        except Exception as exc:  # noqa: BLE001
            _raise_mapped(exc)
        return OpReceipt('EXP-10', ObjectRef('expression', str(id)), before, None,
                         self.ctx.current_generation(), True, tuple(f'kept (modified after materialize): {p}' for p in ((purged or {}).get('kept_modified', ()) if purge_outputs else ())))

    def _outputs_path(self) -> Path:
        return Path(self.ctx.case_root).joinpath(*OUTPUTS_RECORD)

    def _read_outputs(self) -> dict:
        import json
        p = self._outputs_path()
        if not p.exists():
            return {'outputs': []}
        try:
            return json.loads(p.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {'outputs': []}

    def _purge_outputs(self, ids):
        """Delete the materialized field files of ``ids`` recorded in the outputs record (E9).

        P1-02: a file whose bytes no longer match the recorded ownership hash was
        replaced after Materialize; it is kept, released from the record and listed
        under ``kept_modified`` (returned, and logged)."""
        from .expression_output_guards import owned_output_path, purge_verdict
        record = self._read_outputs()
        keep, times, deleted, kept_modified = [], set(), [], []
        for o in record.get('outputs', []):
            if o.get('expression_id') in ids:
                owned = owned_output_path(self.ctx.case_root, o.get('path', ''))   # FA-A57-4
                if owned is None:                  # outside this case (a copied project): never touched
                    continue
                verdict = purge_verdict(dict(o, path=str(owned)), _sha256)
                if verdict == 'modified':
                    kept_modified.append(dict(o, path=str(owned), reason='modified after materialize; kept'))
                    continue
                owned.unlink(missing_ok=True)
                deleted.append(str(owned))
                times.add(o.get('time'))
            else:
                keep.append(o)
        record['outputs'] = keep
        if kept_modified:
            import logging
            record['kept_modified'] = record.get('kept_modified', []) + kept_modified
            logging.getLogger(__name__).warning('purge kept %d modified file(s): %s', len(kept_modified),
                                                ', '.join(k['path'] for k in kept_modified))
        p = self._outputs_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(p, record)
        if times:
            from su2flow_ui.services.results.results_service import ResultsService
            ResultsService.instance().fields_written(sorted(t for t in times if t))
        return {'deleted': deleted, 'kept_modified': [k['path'] for k in kept_modified]}

    # EXP-11 G
    def references(self, id) -> tuple:
        self._require_case()
        x = _find(id)
        refs = [Reference(k, str(i), n, _slot_name(k, s)) for k, i, n, s in _mgr().expressionReferences(x.uuid)]
        refs += [Reference(k, i, n, s) for k, i, n, s in _output_field_consumers(x)
                 if not any(r.kind == k and r.id == i for r in refs)]
        return tuple(refs)

    # EXP-12 P
    def dependency_graph(self, ids=None) -> dict:
        self._require_case()
        graph = _graph()
        wanted = None if ids is None else graph.closure([str(i) for i in ids])
        nodes = {i: {'kind': k, 'name': n} for i, (k, n) in graph.nodes.items()
                 if wanted is None or i in wanted}
        edges = [(c, p) for c, ps in graph.edges.items() for p in sorted(ps) if c in nodes and p in nodes]
        cycles = graph.cycles()
        cyclic = {n for c in cycles for n in c}
        order = graph.topo_order([i for i in nodes if i not in cyclic]) if nodes else []
        return {'nodes': nodes, 'edges': edges, 'topo_order': order, 'cycles': cycles,
                'missing': {k: list(v) for k, v in graph.missing.items() if k in nodes}}

    # EXP-14 T
    def define_function(self, spec) -> OpReceipt:
        self._guard_mutation('EXP-14')
        f = _function_from(spec)
        try:
            with _tx_mapped('function'):
                _mgr().FunctionManager.defineFunction(f)
        except Exception as exc:  # noqa: BLE001
            _raise_mapped(exc, 'function')
        return OpReceipt('EXP-14', ObjectRef('function', str(f.uuid)), None, _func_etag(f.uuid),
                         self.ctx.current_generation(), True)

    # EXP-15 T
    def set_function(self, id, patch, *, if_match=None) -> OpReceipt:
        self._guard_mutation('EXP-15')
        old = _find_function(id)
        before = _func_etag(id)
        check_etag(before, if_match)
        f = _function_from(dict(patch or {}), existing=old)
        if f.name != old.name and _mgr().FunctionManager.callers(old.uuid):
            raise ReferencedError(f"function '{old.name}' is called by name; rename refused",
                                  references=[Reference(k, '', n, f'{k}.calls')
                                              for k, n in _mgr().FunctionManager.callers(old.uuid)])
        try:
            with _tx_mapped('function'):
                _mgr().FunctionManager.updateFunction(f)
        except Exception as exc:  # noqa: BLE001
            _raise_mapped(exc, 'function')
        return OpReceipt('EXP-15', ObjectRef('function', str(id)), before, _func_etag(id),
                         self.ctx.current_generation(), True)

    # EXP-16 T
    def remove_function(self, id, *, policy='refuse', if_match=None) -> OpReceipt:
        self._guard_mutation('EXP-16')
        f = _find_function(id)
        before = _func_etag(id)
        check_etag(before, if_match)
        if policy != 'refuse':
            raise UnsupportedError('a caller cannot stay valid without its function', reason='not_offered')
        callers = _mgr().FunctionManager.callers(f.uuid) + _mgr().functionSlotConsumers(f.uuid)
        if callers:
            raise ReferencedError(f"function '{f.name}' is called", references=[
                Reference(k, '', n, f'{k}.calls') for k, n in callers])
        try:
            with _tx_mapped('function'):
                _mgr().FunctionManager.removeFunction(f.uuid)
        except Exception as exc:  # noqa: BLE001
            _raise_mapped(exc, 'function')
        return OpReceipt('EXP-16', ObjectRef('function', str(id)), before, None,
                         self.ctx.current_generation(), True)

    # EXP-17 G
    def functions(self) -> tuple:
        self._require_case()
        return tuple(_function_record(f) for f in _mgr().FunctionManager.getFunctions())

    def function(self, id) -> FunctionRecord:
        self._require_case()
        return _function_record(_find_function(id))

    # declared extras
    def register_reference_slot(self, owner_kind, fn, *, detacher=None) -> None:
        """Register a consumer slot ``fn(expression) -> [(kind, id, name, slot)]`` (PLOT/GFX/BC)."""
        if not callable(fn) or (detacher is not None and not callable(detacher)):
            raise ValidationError(errors=[{'path': 'fn', 'code': 'type', 'message': 'fn must be callable'}])
        _mgr().register_reference_slot(str(owner_kind), fn)
        if detacher is not None:
            _mgr().register_reference_detacher(str(owner_kind), detacher)

    def detach_slot(self, owner_kind, owner_id, expression_id) -> OpReceipt:
        """Remove one consumer's reference to an expression through its registered detacher."""
        self._guard_mutation('EXP-10')
        detachers = _mgr().reference_detachers()
        if owner_kind not in detachers:
            raise UnsupportedError(f'no detacher registered for {owner_kind!r}', reason='not_offered')
        x = _find(expression_id)
        if not any(r.kind == owner_kind and r.id == str(owner_id) for r in self.references(x.uuid)):
            raise NotFoundError(f'{owner_kind} {owner_id} does not reference expression {expression_id}')
        with transaction():
            detachers[owner_kind](str(owner_id), str(x.uuid))
        return OpReceipt('EXP-10', ObjectRef(owner_kind, str(owner_id)), None, None,
                         self.ctx.current_generation(), True)


SUBAPI = ExpressionsAPI


# ------------------------------------------------------------------ W4 BC hook (P-BC-3)
# A slot may also register a notifier, called by EXP-07 update and EXP-08 rename
# with the slot's consumers inside the transaction (an exception refuses the
# edit), so a boundary binding re-plans when the expression it reads changes.
_register_reference_slot_base = ExpressionsAPI.register_reference_slot


def _register_reference_slot(self, owner_kind, fn, *, detacher=None, notifier=None) -> None:
    """Register a consumer slot ``fn(expression) -> [(kind, id, name, slot)]`` (PLOT/GFX/BC).

    ``notifier(event, expression, consumers, **info)`` is called on 'updated'
    (EXP-07) and 'renamed' (EXP-08, ``old_name``) while the slot has consumers.
    """
    if notifier is not None and not callable(notifier):
        raise ValidationError(errors=[{'path': 'notifier', 'code': 'type', 'message': 'notifier must be callable'}])
    _register_reference_slot_base(self, owner_kind, fn, detacher=detacher)
    if notifier is not None:
        _mgr().register_reference_notifier(str(owner_kind), notifier)


ExpressionsAPI.register_reference_slot = _register_reference_slot


# A host module-level ``register_reference_slot`` for the sub-APIs that keep
# their consumer slots by expression id (REP's reports.register_reference_slots
# calls ``register('report', refs, detach=detach)`` at import): ``fn(expression_id)
# -> [Reference]`` is adapted into the store's ``fn(expression) -> [(kind, id,
# name, slot)]`` slot, so EXP-10 remove/references and the GUI delete consult it.
# REP's ``detach`` removes the ref from EVERY report; the store's detacher is per
# owner, so the 'report' detacher edits only the one report named.
CONSUMER_SLOT_MODULES = ('su2flow_ui.services.results_api.reports',)


def _ensure_consumer_slots() -> None:
    """Import the sub-APIs that register consumer slots at import (REP)."""
    import importlib
    for module in CONSUMER_SLOT_MODULES:
        try:
            importlib.import_module(module)
        except ImportError:
            continue


def _detach_report_ref(owner_id, expression_id) -> None:
    # AH RF P2-01: either report store; the output field goes with the id.
    from su2flow_ui.services.results_api._expression_refs import detach_report
    detach_report(owner_id, expression_id)


def register_reference_slot(owner_kind, fn, *, detach=None) -> None:
    """Register ``fn(expression_id) -> [Reference]`` as the ``owner_kind`` consumer slot."""
    if not callable(fn) or (detach is not None and not callable(detach)):
        raise ValidationError(errors=[{'path': 'fn', 'code': 'type', 'message': 'fn must be callable'}])

    def slot(expression):
        return [(r.kind, str(r.id), r.name, r.slot) for r in fn(str(expression.uuid))]

    slot.__wrapped__ = fn
    _mgr().register_reference_slot(str(owner_kind), slot)
    if str(owner_kind) == 'report':
        _mgr().register_reference_detacher('report', _detach_report_ref)
    elif detach is not None:
        _mgr().register_reference_detacher(str(owner_kind), lambda _owner, eid: detach(eid))


_references_of_registered_slots = ExpressionsAPI.references


def _references(self, id) -> tuple:
    _ensure_consumer_slots()
    return _references_of_registered_slots(self, id)


_references.__doc__ = _references_of_registered_slots.__doc__
ExpressionsAPI.references = _references
