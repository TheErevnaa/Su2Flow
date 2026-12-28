"""Name the argument that has the wrong type, in place of a Python error."""
from inspect import signature
import re

NAMES = dict(string='text', integer='a whole number', number='a number', boolean='true or false', array='a list',
             object='an object')
# These took any type and answered as if the value was right.
STRICT = frozenset('''design.variables.schema expressions.check inlet.preview results.context.fields
results.graphics.kinds results.reports.list results.scaffolds.snap_point run.sensitivity setup.fields.fields
mesh.orientation mesh.quality inlet.apply setup.rules.positive_absolute_temperature setup.rules.refuse_free_stream_type wrapper.preview'''.split())


def _is(kind, value):
    if kind in ('integer', 'number'):
        return isinstance(value, int if kind == 'integer' else (int, float)) and not isinstance(value, bool)
    return isinstance(value, dict(string=str, boolean=bool, array=(list, tuple), object=dict, null=type(None)).get(kind, object))


def _shape(name, value, schema):
    """The first part of a value that its schema does not take, as a sentence, or None."""
    kinds = schema.get('type') or ()
    kinds = [kinds] if isinstance(kinds, str) else list(kinds)
    if kinds and not any(_is(kind, value) for kind in kinds):
        return f"{name} needs {' or '.join(NAMES[kind] for kind in kinds if kind in NAMES) or 'no value'}."
    options = schema.get('oneOf') or schema.get('anyOf')
    if options:
        reasons = [_shape(name, value, option) for option in options]
        if None in reasons:
            return None
        # The alternative of the right type says what is wrong inside it.
        start = f'{name} needs '
        inner = next((r for r in reasons if not r.startswith(start)), None)
        return inner or start + ' or '.join(r[len(start):-1] for r in reasons if not r.endswith(' no value.')) + '.'
    if isinstance(value, (list, tuple)) and isinstance(schema.get('items'), dict):
        return next(filter(None, (_shape(f'Entry {i} of {name}', v, schema['items']) for i, v in enumerate(value, 1))), None)
    if isinstance(value, dict):
        missing = [key for key in schema.get('required', ()) if key not in value]
        if missing:
            return f"{name} leaves out {', '.join(missing)}."
        return next(filter(None, (_shape(f'{key} in {name}', value[key], part)
                                  for key, part in (schema.get('properties') or {}).items() if key in value)), None)
    return None


STEPS = dict(zone=dict(file='string'), set=dict(key='string', value='any'), add=dict(type='string', fields='object'),
             edit=dict(type='string', id='any', fields='object'), order=dict(type='string', list='string', order='array'))


def check_steps(steps, first=1):
    """The steps of plan.apply, before anything is changed."""
    if not isinstance(steps, (list, tuple)):
        raise ValueError('steps needs a list of steps.')
    for i, step in enumerate(steps, first):
        if not isinstance(step, dict):
            raise ValueError(f'Step {i} needs an object with do and its values.')
        parts = STEPS.get(step['do']) if isinstance(step.get('do'), str) else None
        if parts is None:
            raise ValueError(f"Step {i} needs do as one of {', '.join(STEPS)}.")
        reason = _shape(f'Step {i} ({step["do"]})', step, dict(required=list(parts), properties={
            **{key: {} if kind == 'any' else dict(type=kind) for key, kind in parts.items()},
            'scope': dict(type=['string', 'null'])}))
        if reason:
            raise ValueError(reason)


def fault(commands, op, params):
    """The first argument that breaks its contract, as a sentence, or None."""
    from .parameter_contracts import catalogue
    fn = commands.ops.get(op)
    if fn is None:
        return None
    given = {k: dict(required=p.default is p.empty, default=None if p.default is p.empty else p.default)
             for k, p in signature(fn).parameters.items()}
    for name, spec in catalogue({op: fn}, {op: given}).get(op, {}).items():
        if name not in params:
            continue
        value, schema = params[name], spec.get('schema') or {}
        kinds = spec.get('type', 'any')
        kinds = list(kinds) if isinstance(kinds, (list, tuple)) else [kinds]
        if value is None and spec.get('nullable') is not False:
            continue
        if 'any' in kinds or 'oneOf' in schema or 'anyOf' in schema:
            reason = _shape(name, value, schema)
            if reason:
                return reason
            continue
        if not any(_is(kind, value) for kind in kinds):
            return f"{name} needs {' or '.join(NAMES[kind] for kind in kinds if kind in NAMES)}."
        choices = spec.get('choices') or schema.get('enum')
        if choices and isinstance(value, str) and value not in choices:
            return f"{name} is one of {', '.join(str(c) for c in choices if c is not None)}."
        if _is('number', value) and not schema.get('minimum', value) <= value <= schema.get('maximum', value):
            low, high = schema.get('minimum'), schema.get('maximum')
            return f"{name} is outside its range{'' if low is None else f' from {low}'}{'' if high is None else f' up to {high}'}."
        reason = _shape(name, value, schema)
        if reason:
            return reason
    return None


def refuse_types(commands, op, params):
    reason = fault(commands, op, params)
    if reason:
        raise ValueError(reason)


def clearer(commands, op, params, exc):
    """A Python type error becomes the name of the argument. Every other failure stays as it is."""
    # The original commands answer such an error as text.
    if not isinstance(exc, (TypeError, AttributeError)) and not re.match('(Type|Attribute)Error: ', str(exc)):
        return exc
    try:
        reason = fault(commands, op, params)
    except Exception:
        return exc
    if not reason:
        return exc
    new = ValueError(reason)
    new.__cause__ = exc
    return new
