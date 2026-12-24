#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The fields a graphic can show (Wave 4 GFX, Phase E).

* ``graphicFields`` -- the graphics field list shared by the Classic graphic
  dialog, the legend popup and the results API: ``reportFields`` plus the
  output field of every saved expression (B1, ``ExpressionField``).
* ``expressionFieldProblem`` -- an expression output is drawn only from the file
  ``expressions.materialize`` (EXP-19) wrote at the graphic's time; otherwise a
  typed refusal (GUI and API say the same thing).
* ``pinExpressionOutputs`` -- D-4: the first graphic link pins the expression's
  output field name (``fieldName``) to its current effective name, in the same
  CoreDB transaction as the graphic save, so a later label rename cannot move
  the field under the graphic.
* ``expressionConsumers`` -- the 'graphic' reference slot (EXP-10/11): a graphic
  whose field or vector field is an expression output references it, so the
  expression cannot be deleted while it is in use (GUI and API consult the same
  registry).

Qt-free apart from QtCore (field texts).
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from su2flow_ui.base.field import ExpressionField, findExpression

SLOT_KIND = 'graphic'


def expressionFields() -> list:
    """One ExpressionField per saved expression (in the store's order)."""
    try:
        from su2flow_ui.base.expression.expression import ExpressionManager
        return [ExpressionField(x.uuid) for x in ExpressionManager.getExpressions()]
    except Exception:   # no case loaded
        return []


def graphicFields(includeCoordinate: bool = True, includeExpressions: bool = True,
                  available=None) -> list:
    """``available`` (default ``solver_field.getAvailableFields``, looked up at call
    time) is the base list; expression outputs are added to it."""
    if available is None:
        from su2flow_ui.case_io import solver_field
        available = solver_field.getAvailableFields
    fields = list(available(includeCoordinate))
    try:  # FF-1117p: Results also read what is on disk (a Qdot file of an earlier run)
        from su2flow_ui.case_io.solver_field import writtenOnlyFields
        fields += [f for f in writtenOnlyFields() if f not in fields]
    except Exception:  # noqa: BLE001 - no case: nothing extra
        import logging; logging.getLogger(__name__).debug('writtenOnlyFields unreadable', exc_info=True)
    if includeExpressions:
        fields += expressionFields()
    return fields


def _timeDirs(caseRoot: Path, timeName: str, region: str) -> list:
    roots = [Path(caseRoot)]
    proc = Path(caseRoot) / 'processor0'
    if proc.is_dir():
        roots.append(proc)
    return [(r / timeName / region) if region else (r / timeName) for r in roots]


def expressionFieldFile(field, caseRoot, timeName: str) -> Optional[Path]:
    """The written output file of ``field``'s expression at ``timeName``, or None."""
    if not isinstance(field, ExpressionField) or caseRoot is None or not timeName:
        return None
    x = findExpression(field.expressionUuid)
    if x is None:
        return None
    from su2flow_ui.case_io.expression_resolver import expression_field_name
    name = expression_field_name(x)
    for d in _timeDirs(Path(caseRoot), str(timeName), x.region or ''):
        if (d / name).is_file():
            return d / name
    return None


def fieldNotWritten(field, caseRoot, timeName: str, region: str = '') -> bool:
    """FA-A55-6: True when ``field`` is a case field written at some time of
    the case but not at ``timeName`` (a function-object field such as Q,
    vorticity or yPlus exists only at its own write times; the first time of a
    run never has it).  A field never written as a file (computed on the
    mesh) and an expression output (expressionFieldProblem) give False."""
    if field is None or isinstance(field, ExpressionField) or caseRoot is None or not timeName:
        return False
    try:
        from su2flow_ui.case_io.solver_field import getSolverFieldName
        name = getSolverFieldName(field)
    except Exception:
        return False
    if not name:
        return False

    def written(dirs):
        from su2flow_ui.base.field_files import hasField   # FF-0809: the shared reader
        return any(hasField(d, name) for d in dirs)
    here = _timeDirs(Path(caseRoot), str(timeName), region or '')
    if not any(d.is_dir() for d in here) or written(here):
        return False
    for root in (Path(caseRoot), Path(caseRoot) / 'processor0'):
        try:
            others = [p.name for p in root.iterdir() if p.is_dir() and _isTimeName(p.name)]
        except OSError:
            continue
        for t in others:
            if t != str(timeName) and written(_timeDirs(Path(caseRoot), t, region or '')):
                return True
    return False


def _isTimeName(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def expressionFieldProblem(field, caseRoot, timeName: str) -> Optional[str]:
    """Why ``field`` cannot be drawn at ``timeName`` (None when it can, or when it is
    not an expression output)."""
    if not isinstance(field, ExpressionField):
        return None
    x = findExpression(field.expressionUuid)
    if x is None:
        return f'expression {field.expressionUuid} does not exist'
    if expressionFieldFile(field, caseRoot, timeName) is None:
        from su2flow_ui.case_io.expression_resolver import expression_field_name
        return (f"the output field '{expression_field_name(x)}' of expression '{x.name}' is not written at "
                f"time {timeName}; add it first (Expressions > Add as a field, results API EXP-19)")
    return None


def graphicExpressionFields(graphic) -> list:
    out = []
    for attr in ('field', 'vectorField'):
        f = getattr(graphic, attr, None)
        if isinstance(f, ExpressionField):
            out.append(f)
    return out


def pinExpressionOutputs(graphic) -> list:
    """D-4: pin ``fieldName`` of every expression ``graphic`` links whose output name
    still derives from its label.  Call inside the CoreDB transaction of the save."""
    from su2flow_ui.base.expression.expression import ExpressionManager
    from su2flow_ui.case_io.expression_resolver import expression_field_name
    pinned = []
    for f in graphicExpressionFields(graphic):
        x = findExpression(f.expressionUuid)
        if x is None or x.fieldName.strip():
            continue
        x.fieldName = expression_field_name(x)
        ExpressionManager.updateExpression(x)
        pinned.append(str(x.uuid))
    return pinned


def expressionConsumers(target) -> list:
    """Reference slot: (kind, id, name, slot) of the graphics that show ``target``'s output."""
    if getattr(target, 'reference_kind', None) == 'function':
        return []        # graphics reference expressions, never user functions
    uid = str(getattr(target, 'uuid', ''))
    try:
        from su2flow_ui.base.graphic.graphics_db import GraphicsDB
        graphics = list(GraphicsDB().getVisualReports().values())
    except Exception:
        return []
    out = []
    for g in graphics:
        for attr in ('field', 'vectorField'):
            f = getattr(g, attr, None)
            if isinstance(f, ExpressionField) and f.expressionUuid == uid:
                out.append((SLOT_KIND, str(g.uuid), g.name, f'graphic.{attr}'))
    return out


def registerExpressionSlot() -> None:
    from su2flow_ui.base.expression.expression import register_reference_slot
    register_reference_slot(SLOT_KIND, expressionConsumers)
