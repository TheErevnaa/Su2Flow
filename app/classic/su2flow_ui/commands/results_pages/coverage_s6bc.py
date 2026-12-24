# -*- coding: utf-8 -*-
"""S6Bc: the surface editor's eye and Export... of every kind, routed by
``results.surfaces.editor.eye.set`` / ``results.surfaces.editor.export``
(surface_editor_ops.py). They were kept in NOT_COVERED (EYE, EXPORT_GAP)
while no operation could reach the editor's results mesh or the workspace's
visibility model; the editor is now the provider of both."""
from __future__ import annotations

_E = 'w:results:SurfaceEditor'
_S = 's:su2flow_ui/view/results/workspace/'
KINDS = ('boundary', 'curve', 'disk', 'isoClip', 'isoSurface', 'line', 'parallelogram', 'plane', 'point', 'rake',
         'region', 'sphere')

COVERS = {
    'results.surfaces.editor.eye.set': [f'{_E}[{k}]:results.surfaceEditor.eye' for k in KINDS],
    'results.surfaces.editor.export': [
        *(f'{_E}[{k}]:results.surfaceEditor.export' for k in KINDS),
        _S + 'surface_editor_derived.py:<module>:file_picker:Export surface',
        _S + 'surface_editor_derived.py:<module>:widget:QPushButton:_exportButton',
        # T6-B: the Save dialog of the routed Export (surface_editor.py _exportAsyncCommand): its path is the
        # operation's value
        _S + 'surface_editor.py:<module>:file_picker:Export surface'],
}


def join(covers, not_covered):
    """Merge into the family's ``COVERS``; a control claimed here leaves
    ``NOT_COVERED``."""
    for op, ids in COVERS.items():
        have = covers.setdefault(op, [])
        have.extend(i for i in ids if i not in have)
        for i in ids:
            not_covered.pop(i, None)


__all__ = ['COVERS', 'join']
