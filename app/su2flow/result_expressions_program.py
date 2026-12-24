"""A checked expression as plain data, and its evaluation with NumPy.

A program holds tuples, strings and numbers only. It needs no project database and no Qt,
so the frame loader can evaluate it in a worker thread. User text is never executed.

Nodes: ('num', value) ('field', name) ('expression', name) ('argument', name)
       ('component', node, axis) ('minus', node) ('binary', op, left, right)
       ('call', name, nodes) ('function', name, nodes)
"""
import math


def _plain(node, table, known, found):
    from su2flow_ui.base.expressions.ast_model import BinOp, Call, Component, FieldRef, Num, UnaryOp
    from su2flow_ui.base.expressions.dimensions import UNIT_CONSTANTS

    def walk(n):
        return _plain(n, table, known, found)
    if isinstance(node, Num):
        return 'num', float(node.value)
    if isinstance(node, FieldRef):
        name = node.name
        if name in known:
            return 'argument', name
        if name == 'pi':
            return 'num', math.pi
        if name in UNIT_CONSTANTS:
            return 'num', float(UNIT_CONSTANTS[name][1])
        if table.lookup(name).kind == 'expression':
            _expression(name, table, found)
            return 'expression', name
        if name not in found['fields']:
            found['fields'].append(name)
        return 'field', name
    if isinstance(node, Component):
        return 'component', walk(node.field), 'xyz'.index(node.axis)
    if isinstance(node, UnaryOp):
        return 'minus', walk(node.operand)
    if isinstance(node, BinOp):
        return 'binary', node.op, walk(node.left), walk(node.right)
    if not isinstance(node, Call):
        raise ValueError('Unsupported expression syntax.')
    args = tuple(walk(a) for a in node.args)
    if node.fn in table.functions:
        _function(node.fn, table, found)
        return 'function', node.fn, args
    return 'call', node.fn, args


def _expression(name, table, found):
    from su2flow_ui.base.expressions.parser import parse
    if name not in found['expressions']:        # validation has already refused cycles
        found['expressions'][name] = None
        found['expressions'][name] = _plain(parse(table.expression_texts[name], table), table, (), found)


def _function(name, table, found):
    from su2flow_ui.base.expressions.parser import parse
    if name not in found['functions']:
        found['functions'][name] = None
        function = table.functions[name]
        params = tuple(p.name for p in function.params)
        found['functions'][name] = params, _plain(parse(function.body, functions=table.functions), table, params, found)


def build(tree, table):
    """The program of a validated tree. ``fields`` lists the SU2 fields it reads, in order."""
    found = dict(fields=[], expressions={}, functions={})
    root = _plain(tree, table, (), found)
    return dict(found, fields=tuple(found['fields']), root=root)


def _calls(np):
    one = {'sqrt': np.sqrt, 'exp': np.exp, 'log': np.log, 'log10': np.log10, 'sin': np.sin, 'cos': np.cos,
           'tan': np.tan, 'asin': np.arcsin, 'acos': np.arccos, 'atan': np.arctan, 'sinh': np.sinh,
           'cosh': np.cosh, 'tanh': np.tanh,
           # As in the original engine: pos(0) is 0, neg(0) is 0 and sign(0) is 1. NaN stays NaN.
           'pos': lambda a: np.where(np.isnan(a), a, a > 0), 'neg': lambda a: np.where(np.isnan(a), a, a < 0),
           'sign': lambda a: np.where(np.isnan(a), a, np.where(np.asarray(a) >= 0, 1., -1.))}
    two = {'pow': np.power, 'min': np.minimum, 'max': np.maximum, 'atan2': np.arctan2}
    return {**one, **two}


def run(program, read, count, limit=None):
    """Values of ``count`` rows, one or more columns. ``read(name)`` returns a VTK array.

    ``limit`` computes only the first rows."""
    import numpy as np
    from vtkmodules.util.numpy_support import vtk_to_numpy
    pair = {'+': np.add, '-': np.subtract, '*': np.multiply, '/': np.divide}
    calls, cache = _calls(np), {}

    def kept(kind, name, make):
        if (kind, name) not in cache:
            cache[kind, name] = make()
        return cache[kind, name]

    def binary(function, a, b):
        if np.ndim(a) == 2 and np.ndim(b) == 2 and a.shape != b.shape:
            raise ValueError('The vectors have different numbers of components.')
        if np.ndim(a) == 2 and np.ndim(b) == 1:
            b = b[:, None]
        elif np.ndim(b) == 2 and np.ndim(a) == 1:
            a = a[:, None]
        return function(a, b)

    def walk(node, env):
        kind = node[0]
        if kind == 'num':
            return np.float64(node[1])
        if kind == 'argument':
            return env[node[1]]
        if kind == 'field':
            return kept(kind, node[1], lambda: vtk_to_numpy(read(node[1]))[:limit].astype(np.float64))
        if kind == 'expression':
            return kept(kind, node[1], lambda: walk(program['expressions'][node[1]], {}))
        if kind == 'component':
            value, axis = walk(node[1], env), node[2]
            if axis >= value.shape[1]:
                raise ValueError(f"This 2D vector has no {'xyz'[axis]} component.")
            return value[:, axis]
        if kind == 'minus':
            return -walk(node[1], env)
        if kind == 'binary':
            return binary(pair[node[1]], walk(node[2], env), walk(node[3], env))
        args = [walk(a, env) for a in node[2]]
        if kind == 'function':
            params, body = program['functions'][node[1]]
            return walk(body, dict(zip(params, args)))
        if node[1] in ('mag', 'magSqr'):
            vector = np.ndim(args[0]) == 2
            square = np.sum(args[0]*args[0], axis=1) if vector else args[0]*args[0]
            if node[1] == 'magSqr':
                return square
            return np.sqrt(square) if vector else np.abs(args[0])
        return calls[node[1]](*args)

    with np.errstate(all='ignore'):         # a value outside a function's domain is reported, not hidden
        values = np.asarray(walk(program['root'], {}), dtype=np.float64)
    if values.ndim == 0:                    # a user function may ignore its arguments
        values = np.full(count if limit is None else min(count, limit), float(values))
    return values
