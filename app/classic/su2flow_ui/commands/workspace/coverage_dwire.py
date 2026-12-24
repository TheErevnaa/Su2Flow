# -*- coding: utf-8 -*-
"""D-WIRE (defect stage): Results workspace controls wired by FF-0398.

* the graphic's Duplicate, in the tree menu and in the graphic context menu:
  ``ResultsWorkspacePage._queueDuplicateGraphic`` -> ``_duplicateGraphic``
  runs ``results.graphics.duplicate`` (SH-030, owner 2026-11-19; the copy:
  new uuid, next free name). It raised before (D-S6B-4: the copy's uuid and
  name were looked up without the store namespace), so both rows were
  NOT_COVERED; FF-0398 first committed the window's own copy through
  ``workspace.graphic.add``.
"""
from __future__ import annotations

_TREE = 's:su2flow_ui/view/results/workspace/results_tree.py:ResultsTree:'

COVERS = {
    'results.graphics.duplicate': [_TREE + 'action:Duplicate', 'r:ctx.results.graphic//Duplicate#0'],
}
NOT_COVERED: dict = {}


def join(covers, not_covered):
    """Merge these claims into the family's ``COVERS`` / ``NOT_COVERED``; a
    control claimed here leaves ``NOT_COVERED``."""
    for op, ids in COVERS.items():
        have = covers.setdefault(op, [])
        have.extend(i for i in ids if i not in have)
        for i in ids:
            not_covered.pop(i, None)
    not_covered.update(NOT_COVERED)


__all__ = ['COVERS', 'NOT_COVERED', 'join']
