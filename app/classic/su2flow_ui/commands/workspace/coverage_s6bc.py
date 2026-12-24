# -*- coding: utf-8 -*-
"""S6Bc: the controls of results_workspace_page.py still without a route
after S6B, each claimed by the operation that does what it does.

* the Section shortcut ``S`` (the action bar's Section action):
  ``workspace.section.set``;
* the "Saved <file>" toast's Show in Folder and x: ``workspace.toast.action``
  (the page's slots already run it);
* Import ParaView Colour Map (.json)... (the canvas menu): its slot
  (graphic_view.py ``_importColormap``) reads the picked file and stores the
  preset on the graphic through ``results.graphic_edit.save``; the operation
  ``results.graphic_edit.colormap_import`` does the same by value (the file
  as a value). Claimed by the operation the slot calls.

The tree menu's Duplicate stays in NOT_COVERED (D-S6B-4: it never works).
"""
from __future__ import annotations

_RWP = 's:su2flow_ui/view/results/workspace/results_workspace_page.py:'
COLORMAP = _RWP + 'ResultsWorkspacePage:action:Import ParaView Colour Map (.json)...'

COVERS = {
    'workspace.section.set': [_RWP + '<module>:shortcut:S'],
    'workspace.toast.action': ['w:page:ResultsWorkspacePage:dismiss', 'w:page:ResultsWorkspacePage:show'],
    'results.graphic_edit.save': [COLORMAP],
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
