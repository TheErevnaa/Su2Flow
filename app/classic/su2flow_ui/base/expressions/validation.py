# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field as dc_field
from typing import Callable, List, Optional
from .ast_model import ASTNode, FieldRef, BinOp, UnaryOp, Component, Call, FType
from .parser import parse
from .type_checker import check_type
from . import ExpressionSyntaxError, ExpressionTypeError

@dataclass
class ValidationResult:
    ok: bool
    errors: List[str] = dc_field(default_factory=list)
    warnings: List[str] = dc_field(default_factory=list)
    result_type: Optional[FType] = None
    referenced_fields: List[str] = dc_field(default_factory=list)
    inferred_dimensions: object = None
    ast: object = None
    symbol_table: object = None
    error_objects: list = dc_field(default_factory=list)

def validate_dimensions(dim_str: str) -> bool:
    match = re.match(r'^\s*\[\s*(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s*\]\s*$', dim_str)
    return match is not None

_STANDARD_FIELDS_DATACLASS = {
    'p': 'volScalarField',
    'T': 'volScalarField',
    'U': 'volVectorField',
    'k': 'volScalarField',
    'omega': 'volScalarField',
    'nut': 'volScalarField',
    'nuTilda': 'volScalarField',
    'rho': 'volScalarField',
}
_FIELD_TYPES = {'volScalarField': FType.SCALAR, 'volVectorField': FType.VECTOR}


class FieldResolver:
    """The names a formula may use before a solution is loaded.

    With an SU2 solution, su2flow.result_expressions answers from its fields instead.
    """
    time = 'latest'
    active_known = False    # which fields the run writes is only known from the solution

    def __init__(self, region: str) -> None:
        self.region = region
        from su2flow_ui.coredb.coredb import CoreDB
        from su2flow_ui.coredb.material_db import MaterialDB
        from su2flow_ui.coredb.region_db import RegionDB

        self.active_names = set()
        self.active_bases = set()

        # Gather active species in this region
        try:
            primary_material = RegionDB.getMaterial(region)
            species_dict = MaterialDB.getSpecies(primary_material) if primary_material else {}
            self.active_species = set(species_dict.values())
        except Exception:
            self.active_species = set()

        # Gather user defined scalars in this region
        try:
            user_scalars = CoreDB().getUserDefinedScalarsInRegion(region)
            self.user_scalars = {s[1] for s in user_scalars}
        except Exception:
            self.user_scalars = set()

    def __call__(self, name: str) -> FType | None:
        if name in _STANDARD_FIELDS_DATACLASS:
            return _FIELD_TYPES.get(_STANDARD_FIELDS_DATACLASS[name])
        if name in self.active_species or name in self.user_scalars:
            return FType.SCALAR
        return None

    def is_active(self, name: str) -> bool:
        return name in self.active_names or name in self.active_species or name in self.user_scalars

    def active_state(self, name: str):
        """True/False when the solution answers; None when there is none."""
        if not getattr(self, 'active_known', True):
            return None
        return self.is_active(name)

    def header_dims(self, name: str):
        return None

    def dims_of(self, name: str):
        """Dimensions of field ``name``, or None when they are not known."""
        from .dimensions import Dimensions
        if name in self.user_scalars or name in self.active_species:
            return Dimensions()
        text = _STANDARD_DIMS.get(name)
        return Dimensions.parse(text) if text else None


_STANDARD_DIMS = {
    'p': '[1 -1 -2 0 0 0 0]',
    'U': '[0 1 -1 0 0 0 0]',
    'T': '[0 0 0 1 0 0 0]',
    'k': '[0 2 -2 0 0 0 0]',
    'omega': '[0 0 -1 0 0 0 0]',
    'nut': '[0 2 -1 0 0 0 0]',
    'nuTilda': '[0 2 -1 0 0 0 0]',
    'rho': '[1 -3 0 0 0 0 0]',
}


def make_field_resolver(region: str) -> FieldResolver:
    return FieldResolver(region)


def validate(text: str, field_resolver: Callable[[str], FType | None], dimensions_str: str, *,
             expr_id=None, name: str | None = None, region: str | None = None,
             allow_constant: bool = False) -> ValidationResult:
    """Validate an expression for every caller (dialog, config check, codegen).

    Beyond syntax and types this resolves saved expressions and user functions
    through the region symbol table (E2), checks dependencies and cycles (E3,
    E4), infers dimensions against the declaration (E7) when a dims source
    exists, and refuses inactive fields, also when reached through a saved
    expression (E8).  ``expr_id``/``name`` identify the expression being
    edited so it cannot reference itself.
    """
    from .dimensions import Dimensions, infer_dims
    from .symbols import (SymbolTable, build_symbol_table, referenced_names, called_functions,
                          build_dependency_graph, inline_calls)
    from .errors import DimensionError, CycleError, InactiveFieldError, DependencyError
    from . import ExpressionError
    result = ValidationResult(ok=True)

    def fail(err):
        result.errors.append(str(err))
        result.error_objects.append(err)
        result.ok = False

    # 1. Validate dimensions
    if not validate_dimensions(dimensions_str):
        fail("Dimension string must be 7 integers enclosed in square brackets.")

    # 2. Symbol table: the product resolver sees saved expressions + functions;
    #    a bare resolver (tests, other callers) sees only what it resolves.
    product = isinstance(field_resolver, FieldResolver)
    if isinstance(field_resolver, SymbolTable):
        table = field_resolver
    else:
        rname = region if region is not None else getattr(field_resolver, 'region', '')
        try:
            table = build_symbol_table(rname or '', field_resolver=field_resolver,
                                       exclude_ids=[expr_id] if expr_id else (),
                                       load_saved=product,
                                       expressions=None if product else [],
                                       functions=None if product else [])
        except Exception:  # noqa: BLE001 -- table construction must not hide syntax errors
            table = SymbolTable(region=rname or '', field_resolver=field_resolver,
                                dims_resolver=getattr(field_resolver, 'dims_of', None))
    result.symbol_table = table

    # 3. Parse expression
    try:
        node = parse(text, table)
    except ExpressionSyntaxError as e:
        fail(e)
        return result
    result.ast = node

    # 4. Referenced names (direct) and dependencies
    referenced_fields = referenced_names(node)
    result.referenced_fields = referenced_fields
    if name and (name in referenced_fields or name in called_functions(node)):
        fail(CycleError([name, name]))
        return result
    for n in referenced_fields:
        sym = table.lookup(n)
        if sym is None and n in table.expression_regions:
            fail(DependencyError(f"expression '{n}' belongs to region "
                                 f"'{table.expression_regions[n]}', not '{table.region}'"))
            return result
        if sym is not None and sym.kind == 'expression' and n in table.errors:
            fail(DependencyError(f"expression '{n}' is invalid: {table.errors[n]}"))
            return result
    if expr_id is not None:
        deps = {str(table.lookup(n).id) for n in referenced_fields
                if table.lookup(n) is not None and table.lookup(n).kind == 'expression'}
        saved = []
        if deps and product:
            try:
                from su2flow_ui.base.expression.expression import ExpressionManager
                saved = ExpressionManager.getExpressions()
            except Exception:  # noqa: BLE001
                saved = []
        if saved:
            graph = build_dependency_graph(saved, list(table.functions.values()))
            if str(expr_id) in graph.closure(deps):
                path = [graph.nodes.get(i, ('', i))[1] for i in sorted(deps)]
                fail(CycleError([name or str(expr_id)] + path + [name or str(expr_id)]))
                return result

    # 5. Type check (user functions are checked at their call sites)
    try:
        res_type = check_type(node, table, allow_constant=allow_constant)
        result.result_type = res_type
        inline_calls(node, table.functions)
    except ExpressionError as e:
        fail(e)
        return result

    # 6. Dimensions (only where a dims source exists)
    declared = Dimensions.try_parse(dimensions_str)
    if table.dims_known:
        try:
            inferred = infer_dims(node, table)
        except ExpressionError as e:
            fail(e)
            return result
        result.inferred_dimensions = inferred
        if inferred is None:
            result.warnings.append('Dimensions could not be verified: a referenced field has unknown dimensions.')
        elif declared is not None and inferred != declared:
            fail(DimensionError(f'expression has dimensions {inferred}, declared {declared}',
                                (node.col_offset, node.end_col_offset), expected=declared, got=inferred))
            return result

    # 7. Inactive fields refuse (E8), also through saved expressions
    for fld, via in transitive_fields(node, table):
        if table.is_active(fld) is False:
            fail(InactiveFieldError(fld, 'the current models do not write it',
                                    via=via))
    return result


def transitive_fields(node, table, _via=None, _seen=None):
    """(field name, via expression) for every case field reached from ``node``."""
    from .symbols import referenced_names, inline_calls
    seen = _seen if _seen is not None else set()
    try:
        node = inline_calls(node, table.functions)
    except Exception:  # noqa: BLE001 -- an un-inlinable call: walk the node as written
        logging.getLogger(__name__).debug('inline_calls failed in transitive_fields', exc_info=True)
    out = []
    for n in referenced_names(node):
        sym = table.lookup(n)
        if sym is None or n in seen:
            continue
        seen.add(n)
        if sym.kind == 'expression':
            try:
                sub = parse(table.expression_texts.get(n, ''), table)
            except Exception:  # noqa: BLE001
                continue
            out.extend(transitive_fields(sub, table, _via or n, seen))
        elif sym.kind == 'field':
            out.append((n, _via))
    return out
