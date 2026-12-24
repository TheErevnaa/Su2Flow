# -*- coding: utf-8 -*-
"""Names and lookups of the saved expressions."""
from __future__ import annotations

import re
from uuid import UUID

from su2flow_ui.base.expression.expression import ExpressionConfiguration, ExpressionManager
from su2flow_core.natural_name_uuid import uuidToNnstr


def expression_function_name(expression: ExpressionConfiguration) -> str:
    return f'expr_{uuidToNnstr(expression.uuid)}'


def expression_field_name(expression: ExpressionConfiguration) -> str:
    name = expression.fieldName.strip() or expression.name.strip()
    name = re.sub(r'[^A-Za-z0-9_]', '_', name)
    name = re.sub(r'_+', '_', name).strip('_')
    return name or f'exprField_{uuidToNnstr(expression.uuid)}'


class ResolvedExpressions(list):
    """The stored expressions a ref list names; ``unknown`` holds the refs that name none."""

    def __init__(self, found=(), unknown=()):
        super().__init__(found)
        self.unknown = tuple(unknown)


def expressions_by_uuid(expression_refs: list[str]) -> ResolvedExpressions:
    """The stored expressions of ``expression_refs``, in storage order."""
    wanted, unknown = [], []
    for ref in expression_refs or ():
        text = str(ref).strip()
        if not text:
            continue
        try:
            wanted.append((str(UUID(text)), text))
        except ValueError:
            unknown.append(text)
    keys = {key for key, _text in wanted}
    found = [e for e in ExpressionManager.getExpressions() if str(e.uuid) in keys]
    known = {str(e.uuid) for e in found}
    order = [str(r).strip() for r in expression_refs or ()]
    missing = unknown + [text for key, text in wanted if key not in known]
    return ResolvedExpressions(found, sorted(missing, key=order.index))
