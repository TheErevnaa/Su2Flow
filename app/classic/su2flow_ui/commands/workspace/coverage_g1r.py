# -*- coding: utf-8 -*-
"""G1R (gate 1 burn-down): Results workspace controls built at module level
(appended slots and menus), each claimed by the operation its slot already runs.

* the Plot editor's export pickers and the Export image button
  (plot_editor_exports.py): ``exportCsvClicked`` runs
  ``workspace.plot_editor.export_data``, ``exportImageClicked`` and
  ``installExportImageButton`` run ``workspace.plot_editor.export_image``;
* the plot list bar's Duplicate (plot_sections.py, appended button):
  ``_duplicateCurrentClicked`` runs ``workspace.plot_editor.duplicate_current``;
* the Quantities page's "Export this table" picker (quantities_page.py):
  ``workspace.quantities.export``, the operation that already claims the
  page's Export button;
* the canvas tool menu appended to results_workspace_page.py: Fit runs
  ``viewport.camera.fit``; Save View... / Restore View... are the canvas's
  ``_saveNamedView`` / ``_restoreNamedView`` (scene_tools, patched in
  viewport_tools.py to run ``viewport.named_view.save`` / ``restore``);
  Log-scale Colour Map runs ``viewport.colormap.log.set``; Import ParaView
  Colormap (.json)... is the canvas's ``_importColormap``, which stores the
  preset through ``results.graphic_edit.save`` (the same claim as the
  class-level action, coverage_s6bc.py).
"""
from __future__ import annotations

_PX = 's:su2flow_ui/view/results/plots/plot_editor_exports.py:<module>:'
_PS = 's:su2flow_ui/view/results/plots/plot_sections.py:<module>:'
_QP = 's:su2flow_ui/view/results/workspace/quantities_page.py:<module>:'
_RW = 's:su2flow_ui/view/results/workspace/results_workspace_page.py:<module>:'

COVERS = {
    'workspace.plot_editor.export_data': [_PX + 'file_picker:Export data'],
    'workspace.plot_editor.export_image': [_PX + 'file_picker:Export image', _PX + 'widget:QPushButton:button'],
    'workspace.plot_editor.duplicate_current': [_PS + 'widget:QToolButton:duplicateCurrent'],
    'workspace.quantities.export': [_QP + 'file_picker:Export this table'],
    'viewport.camera.fit': [_RW + 'action:Fit'],
    'viewport.named_view.save': [_RW + 'action:Save View...'],
    'viewport.named_view.restore': [_RW + 'action:Restore View...'],
    'viewport.colormap.log.set': [_RW + 'action:Log-scale Colour Map'],
    'results.graphic_edit.save': [_RW + 'action:Import ParaView Colour Map (.json)...'],
}
NOT_COVERED: dict = {}


def join(covers, not_covered):
    """Merge these claims into the family's ``COVERS`` / ``NOT_COVERED``; a
    control claimed here leaves ``NOT_COVERED``."""
    for op, ids in COVERS.items():
        have = list(covers.get(op, []))   # a new list: the family's lists may be another module's
        covers[op] = have + [i for i in ids if i not in have]
        for i in ids:
            not_covered.pop(i, None)
    not_covered.update(NOT_COVERED)


__all__ = ['COVERS', 'NOT_COVERED', 'join']
