# -*- coding: utf-8 -*-
"""Which route covers each real control of work package S6-2 (the Surfaces
editor, its derived kinds, the classic scaffold dialogs, the point picker).

Ids are the ``id`` column of planning/app_api/control_coverage.json.
``COVERS = {route_id: [control ids]}``; ``NOT_COVERED = {control_id: reason}``.

A surface's inputs (the form rows, their Pick / from-view buttons, Advanced,
Import points, the classic dialogs' fields and OK) are the draft the editor
stores: ``results.surfaces.save``.  The "While editing" toggles and the
export choices are kept inputs (``results.surfaces.prefs_update``), the
interpolation is kept with the rest (``results.surfaces.prefs_set``).
"""
from __future__ import annotations

_E = "w:results:SurfaceEditor"
_S = "s:su2flow_ui/view/results/"

# the editor's rows per kind (suffix after "<kind>]:")
EDITOR_ROWS = {
    'boundary': ['qt_spinbox_lineedit', 'results.surfaceEditor.advanced', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.eye', 'results.surfaceEditor.interp', 'results.surfaceEditor.live', 'results.surfaceEditor.name', 'results.surfaceEditor.patches', 'results.surfaceEditor.save', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.useIt', 'results.surfaceEditor.widget'],
    'curve': ['qt_spinbox_lineedit', 'results.surfaceEditor.N', 'results.surfaceEditor.advanced', 'results.surfaceEditor.also.csv', 'results.surfaceEditor.also.pick', 'results.surfaceEditor.also.pickSink', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.eye', 'results.surfaceEditor.fa', 'results.surfaceEditor.interp', 'results.surfaceEditor.live', 'results.surfaceEditor.method', 'results.surfaceEditor.name', 'results.surfaceEditor.patch', 'results.surfaceEditor.pts', 'results.surfaceEditor.pts_remove', 'results.surfaceEditor.save', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.useIt', 'results.surfaceEditor.widget'],
    'disk': ['qt_spinbox_lineedit', 'results.surfaceEditor.advanced', 'results.surfaceEditor.c', 'results.surfaceEditor.c.pick', 'results.surfaceEditor.c_x', 'results.surfaceEditor.c_y', 'results.surfaceEditor.c_z', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.eye', 'results.surfaceEditor.interp', 'results.surfaceEditor.live', 'results.surfaceEditor.name', 'results.surfaceEditor.nc', 'results.surfaceEditor.nm', 'results.surfaceEditor.nm.pick', 'results.surfaceEditor.nm.px', 'results.surfaceEditor.nm.py', 'results.surfaceEditor.nm.pz', 'results.surfaceEditor.nm.view', 'results.surfaceEditor.nm_x', 'results.surfaceEditor.nm_y', 'results.surfaceEditor.nm_z', 'results.surfaceEditor.nr', 'results.surfaceEditor.ri', 'results.surfaceEditor.ro', 'results.surfaceEditor.save', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.useIt', 'results.surfaceEditor.widget'],
    'isoClip': ['qt_spinbox_lineedit', 'results.surfaceEditor.advanced', 'results.surfaceEditor.comp', 'results.surfaceEditor.drange.compute', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.eye', 'results.surfaceEditor.field', 'results.surfaceEditor.hi', 'results.surfaceEditor.interp', 'results.surfaceEditor.live', 'results.surfaceEditor.lo', 'results.surfaceEditor.name', 'results.surfaceEditor.save', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.useIt', 'results.surfaceEditor.widget'],
    'isoSurface': ['qt_spinbox_lineedit', 'results.surfaceEditor.advanced', 'results.surfaceEditor.comp', 'results.surfaceEditor.count', 'results.surfaceEditor.drange.compute', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.eye', 'results.surfaceEditor.field', 'results.surfaceEditor.from', 'results.surfaceEditor.interp', 'results.surfaceEditor.list', 'results.surfaceEditor.live', 'results.surfaceEditor.method', 'results.surfaceEditor.name', 'results.surfaceEditor.per', 'results.surfaceEditor.save', 'results.surfaceEditor.scale', 'results.surfaceEditor.spacing', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.to', 'results.surfaceEditor.useIt', 'results.surfaceEditor.val', 'results.surfaceEditor.widget'],
    'line': ['qt_spinbox_lineedit', 'results.surfaceEditor.N', 'results.surfaceEditor.advanced', 'results.surfaceEditor.axis', 'results.surfaceEditor.dir', 'results.surfaceEditor.dir.pick', 'results.surfaceEditor.dir.px', 'results.surfaceEditor.dir.py', 'results.surfaceEditor.dir.pz', 'results.surfaceEditor.dir.view', 'results.surfaceEditor.dir_x', 'results.surfaceEditor.dir_y', 'results.surfaceEditor.dir_z', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.eye', 'results.surfaceEditor.interp', 'results.surfaceEditor.len', 'results.surfaceEditor.live', 'results.surfaceEditor.method', 'results.surfaceEditor.name', 'results.surfaceEditor.p1', 'results.surfaceEditor.p1.pick', 'results.surfaceEditor.p1_x', 'results.surfaceEditor.p1_y', 'results.surfaceEditor.p1_z', 'results.surfaceEditor.p2', 'results.surfaceEditor.p2.pick', 'results.surfaceEditor.p2_x', 'results.surfaceEditor.p2_y', 'results.surfaceEditor.p2_z', 'results.surfaceEditor.save', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.useIt', 'results.surfaceEditor.widget'],
    'parallelogram': ['qt_spinbox_lineedit', 'results.surfaceEditor.a', 'results.surfaceEditor.a.pick', 'results.surfaceEditor.a_x', 'results.surfaceEditor.a_y', 'results.surfaceEditor.a_z', 'results.surfaceEditor.advanced', 'results.surfaceEditor.b', 'results.surfaceEditor.b.pick', 'results.surfaceEditor.b_x', 'results.surfaceEditor.b_y', 'results.surfaceEditor.b_z', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.eye', 'results.surfaceEditor.interp', 'results.surfaceEditor.live', 'results.surfaceEditor.na', 'results.surfaceEditor.name', 'results.surfaceEditor.nb', 'results.surfaceEditor.o', 'results.surfaceEditor.o.pick', 'results.surfaceEditor.o_x', 'results.surfaceEditor.o_y', 'results.surfaceEditor.o_z', 'results.surfaceEditor.save', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.useIt', 'results.surfaceEditor.widget'],
    'plane': ['qt_spinbox_lineedit', 'results.surfaceEditor.advanced', 'results.surfaceEditor.base', 'results.surfaceEditor.bmax', 'results.surfaceEditor.bmax.pick', 'results.surfaceEditor.bmax_x', 'results.surfaceEditor.bmax_y', 'results.surfaceEditor.bmax_z', 'results.surfaceEditor.bmin', 'results.surfaceEditor.bmin.pick', 'results.surfaceEditor.bmin_x', 'results.surfaceEditor.bmin_y', 'results.surfaceEditor.bmin_z', 'results.surfaceEditor.bound', 'results.surfaceEditor.dist', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.eye', 'results.surfaceEditor.flip', 'results.surfaceEditor.interp', 'results.surfaceEditor.live', 'results.surfaceEditor.method', 'results.surfaceEditor.name', 'results.surfaceEditor.nm', 'results.surfaceEditor.nm.pick', 'results.surfaceEditor.nm.px', 'results.surfaceEditor.nm.py', 'results.surfaceEditor.nm.pz', 'results.surfaceEditor.nm.view', 'results.surfaceEditor.nm_x', 'results.surfaceEditor.nm_y', 'results.surfaceEditor.nm_z', 'results.surfaceEditor.odist', 'results.surfaceEditor.off', 'results.surfaceEditor.off.slider', 'results.surfaceEditor.p1', 'results.surfaceEditor.p1.pick', 'results.surfaceEditor.p1_x', 'results.surfaceEditor.p1_y', 'results.surfaceEditor.p1_z', 'results.surfaceEditor.p2', 'results.surfaceEditor.p2.pick', 'results.surfaceEditor.p2_x', 'results.surfaceEditor.p2_y', 'results.surfaceEditor.p2_z', 'results.surfaceEditor.p3', 'results.surfaceEditor.p3.pick', 'results.surfaceEditor.p3_x', 'results.surfaceEditor.p3_y', 'results.surfaceEditor.p3_z', 'results.surfaceEditor.ppatch', 'results.surfaceEditor.pt', 'results.surfaceEditor.pt.pick', 'results.surfaceEditor.pt_x', 'results.surfaceEditor.pt_y', 'results.surfaceEditor.pt_z', 'results.surfaceEditor.save', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.useIt', 'results.surfaceEditor.widget'],
    'point': ['qt_spinbox_lineedit', 'results.surfaceEditor.advanced', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.eye', 'results.surfaceEditor.ffield', 'results.surfaceEditor.fpatch', 'results.surfaceEditor.interp', 'results.surfaceEditor.live', 'results.surfaceEditor.method', 'results.surfaceEditor.name', 'results.surfaceEditor.pt', 'results.surfaceEditor.pt.pick', 'results.surfaceEditor.pt_x', 'results.surfaceEditor.pt_y', 'results.surfaceEditor.pt_z', 'results.surfaceEditor.save', 'results.surfaceEditor.snap', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.useIt', 'results.surfaceEditor.which', 'results.surfaceEditor.widget'],
    'rake': ['qt_spinbox_lineedit', 'results.surfaceEditor.N', 'results.surfaceEditor.advanced', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.eye', 'results.surfaceEditor.interp', 'results.surfaceEditor.live', 'results.surfaceEditor.name', 'results.surfaceEditor.p1', 'results.surfaceEditor.p1.pick', 'results.surfaceEditor.p1_x', 'results.surfaceEditor.p1_y', 'results.surfaceEditor.p1_z', 'results.surfaceEditor.p2', 'results.surfaceEditor.p2.pick', 'results.surfaceEditor.p2_x', 'results.surfaceEditor.p2_y', 'results.surfaceEditor.p2_z', 'results.surfaceEditor.save', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.useIt', 'results.surfaceEditor.widget'],
    'region': ['qt_spinbox_lineedit', 'results.surfaceEditor.advanced', 'results.surfaceEditor.bmax', 'results.surfaceEditor.bmax.pick', 'results.surfaceEditor.bmax_x', 'results.surfaceEditor.bmax_y', 'results.surfaceEditor.bmax_z', 'results.surfaceEditor.bmin', 'results.surfaceEditor.bmin.pick', 'results.surfaceEditor.bmin_x', 'results.surfaceEditor.bmin_y', 'results.surfaceEditor.bmin_z', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.expr', 'results.surfaceEditor.eye', 'results.surfaceEditor.interp', 'results.surfaceEditor.live', 'results.surfaceEditor.method', 'results.surfaceEditor.name', 'results.surfaceEditor.save', 'results.surfaceEditor.set', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.useIt', 'results.surfaceEditor.widget', 'results.surfaceEditor.zone'],
    'sphere': ['qt_spinbox_lineedit', 'results.surfaceEditor.advanced', 'results.surfaceEditor.c', 'results.surfaceEditor.c.pick', 'results.surfaceEditor.c_x', 'results.surfaceEditor.c_y', 'results.surfaceEditor.c_z', 'results.surfaceEditor.export', 'results.surfaceEditor.export.allTimes', 'results.surfaceEditor.export.format', 'results.surfaceEditor.eye', 'results.surfaceEditor.interp', 'results.surfaceEditor.lat', 'results.surfaceEditor.live', 'results.surfaceEditor.lon', 'results.surfaceEditor.name', 'results.surfaceEditor.r', 'results.surfaceEditor.save', 'results.surfaceEditor.stats.compute', 'results.surfaceEditor.useIt', 'results.surfaceEditor.widget'],
}

# the classic scaffold dialogs' widgets
DIALOG_ROWS = {
    'BoundaryScaffoldDialog': ['boundaries', 'name', 'ok', 'select'],
    'CurveScaffoldDialog': ['initOk', 'name', 'results.curveFeatureAngle', 'results.curveMethod', 'results.curvePatch', 'results.curvePoints', 'results.curveSamples'],
    'DiskScaffoldDialog': ['centerX', 'centerY', 'centerZ', 'circumferentialSamples', 'innerRadius', 'makeButtonBtn_0', 'name', 'normalX', 'normalY', 'normalZ', 'ok', 'outerRadius', 'radialSamples'],
    'IsoClipDialog': ['field', 'fieldComponent', 'initOk', 'maxValue', 'minValue', 'name'],
    'IsoSurfaceDialog': ['computeRange', 'field', 'fieldComponent', 'isoValues', 'name', 'ok', 'qt_spinbox_lineedit', 'slider', 'spacing', 'surfacesPerValue'],
    'LineScaffoldDialog': ['makeButtonBtn_0', 'makeButtonBtn_1', 'name', 'numberOfSamples', 'ok', 'point1X', 'point1Y', 'point1Z', 'point2X', 'point2Y', 'point2Z'],
    'ParallelogramDialog': ['makeButtonBtn_0', 'makeButtonBtn_1', 'makeButtonBtn_2', 'name', 'ok', 'originX', 'originY', 'originZ', 'point1Samples', 'point1X', 'point1Y', 'point1Z', 'point2Samples', 'point2X', 'point2Y', 'point2Z'],
    'PlaneScaffoldDialog': ['bounded', 'boundsMax', 'boundsMax_x', 'boundsMax_y', 'boundsMax_z', 'boundsMin', 'boundsMin_x', 'boundsMin_y', 'boundsMin_z', 'constructor', 'flip', 'makeButtonBtn_0', 'makeButtonBtn_1', 'makeButtonBtn_2', 'name', 'normalX', 'normalY', 'normalZ', 'offset', 'ok', 'originX', 'originY', 'originZ', 'p2', 'p2_x', 'p2_y', 'p2_z', 'p3', 'p3_x', 'p3_y', 'p3_z'],
    'PointScaffoldDialog': ['initOk', 'makeButtonBtn_0', 'name', 'x', 'y', 'z'],
    'RakeScaffoldDialog': ['makeButtonBtn_0', 'makeButtonBtn_1', 'name', 'numberOfSamples', 'ok', 'point1X', 'point1Y', 'point1Z', 'point2X', 'point2Y', 'point2Z'],
    'RegionScaffoldDialog': ['initOk', 'name', 'results.regionBoxMaxX', 'results.regionBoxMaxY', 'results.regionBoxMaxZ', 'results.regionBoxMinX', 'results.regionBoxMinY', 'results.regionBoxMinZ', 'results.regionExpression', 'results.regionMethod', 'results.regionSet', 'results.regionZone'],
    'SphereScaffoldDialog': ['centerX', 'centerY', 'centerZ', 'latitudeSamples', 'longitudeSamples', 'makeButtonBtn_0', 'name', 'ok', 'radius'],
}
OTHER = [
    "s:su2flow_ui/view/results/scaffolds/point_pick_helper.py:PointPickController:widget:QPushButton:btn",
    "s:su2flow_ui/view/results/workspace/surface_editor.py:SurfaceEditor:action:Plot along it",
    "s:su2flow_ui/view/results/workspace/surface_editor.py:SurfaceEditor:action:Report on it (average, integral, flux)",
    "s:su2flow_ui/view/results/workspace/surface_editor.py:SurfaceEditor:file_picker:Import points",
    "s:su2flow_ui/view/results/workspace/surface_editor_derived.py:<module>:file_picker:Export surface",
    "s:su2flow_ui/view/results/workspace/surface_editor_derived.py:<module>:widget:QCheckBox:_exportAll",
    "s:su2flow_ui/view/results/workspace/surface_editor_derived.py:<module>:widget:QComboBox:_exportFormat",
    "s:su2flow_ui/view/results/workspace/surface_editor_derived.py:<module>:widget:QComboBox:combo",
    "s:su2flow_ui/view/results/workspace/surface_editor_derived.py:<module>:widget:QListWidget:listing",
    "s:su2flow_ui/view/results/workspace/surface_editor_derived.py:<module>:widget:QListWidget:listing#2",
    "s:su2flow_ui/view/results/workspace/surface_editor_derived.py:<module>:widget:QPushButton:_exportButton",
    "s:su2flow_ui/view/results/workspace/surface_editor_derived.py:<module>:widget:QPushButton:_statsButton"
]

SAVE = 'results.surfaces.save'
PREFS = 'results.surfaces.prefs_set'
PREFS_UPDATE = 'results.surfaces.prefs_update'
SAMPLE = 'results.scaffolds.sample'          # the size readout and the data range read the sampled surface
GRAPHIC = 'results.graphics.create'          # Use it > a contour / vectors / pathlines graphic on it
PLOT = 'results.plots.create'
REPORT = 'results.reports.create'

EXPORT_GAP = ('the surface export writes the dataset built from the results mesh the window holds '
              '(one time) or reads per time; no operation holds a results mesh (core gap, recorded '
              'in S6A_PROGRESS.md)')
EYE = ('shows or hides the surface in the 3D view (the workspace visibility model): view state of '
       'the window, nothing stored')


def _editorRoute(row: str):
    name = row.rsplit('results.surfaceEditor.', 1)[-1] if 'results.surfaceEditor.' in row else row
    if name == 'interp':
        return PREFS
    if name in ('live', 'widget', 'export.format', 'export.allTimes'):
        return PREFS_UPDATE
    if name in ('stats.compute', 'drange.compute'):
        return SAMPLE
    if name == 'useIt':
        return GRAPHIC
    if name == 'export':
        return None, EXPORT_GAP
    if name == 'eye':
        return None, EYE
    return SAVE


_OTHER_ROUTES = {
    'scaffolds/point_pick_helper.py:PointPickController:widget:QPushButton:btn': SAVE,
    'workspace/surface_editor.py:SurfaceEditor:action:Plot along it': PLOT,
    'workspace/surface_editor.py:SurfaceEditor:action:Report on it (average, integral, flux)': REPORT,
    'workspace/surface_editor.py:SurfaceEditor:file_picker:Import points': SAVE,
    'workspace/surface_editor_derived.py:<module>:file_picker:Export surface': (None, EXPORT_GAP),
    'workspace/surface_editor_derived.py:<module>:widget:QCheckBox:_exportAll': PREFS_UPDATE,
    'workspace/surface_editor_derived.py:<module>:widget:QComboBox:_exportFormat': PREFS_UPDATE,
    'workspace/surface_editor_derived.py:<module>:widget:QComboBox:combo': SAVE,
    'workspace/surface_editor_derived.py:<module>:widget:QListWidget:listing': SAVE,
    'workspace/surface_editor_derived.py:<module>:widget:QListWidget:listing#2': SAVE,
    'workspace/surface_editor_derived.py:<module>:widget:QPushButton:_exportButton': (None, EXPORT_GAP),
    'workspace/surface_editor_derived.py:<module>:widget:QPushButton:_statsButton': SAMPLE,
}


def _build():
    covers, not_covered = {}, {}

    def put(control, route):
        if isinstance(route, tuple):
            not_covered[control] = route[1]
        else:
            covers.setdefault(route, []).append(control)

    for kind, rows in EDITOR_ROWS.items():
        for row in rows:
            put(f'{_E}[{kind}]:{row}', _editorRoute(row))
    for dialog, rows in DIALOG_ROWS.items():
        for row in rows:
            put(f'w:auto:{dialog}:{row}', SAVE)
    for control in OTHER:
        put(control, _OTHER_ROUTES[control[len(_S):]])
    return covers, not_covered


COVERS, NOT_COVERED = _build()
from . import coverage_s6bc as _s6bc  # noqa: E402  the eye and Export... (sub-stream S6Bc)
_s6bc.join(COVERS, NOT_COVERED)

__all__ = ['COVERS', 'NOT_COVERED']


# GW6W-SURF 2026-12-08 (surface re-harvest 666b34ee -> 786ca8d6): controls the GW.6 regroup first put on
# the surface that hold no case value. Each id is a reviewed `view` row of planning/app_api/CLIENT_ONLY_REVIEWED.csv
# (or a navigation button), so it is named here with the same reason and no route.
_GW6W_SURF_TOG = 'an open/close toggle: shows or hides a group of the page on screen (CollapsibleGroup, checkable group); holds no case value, its inputs are listed on their own'
for _gw6w_cid, _gw6w_reason in (
        ('w:results:SurfaceEditor[boundary]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
        ('w:results:SurfaceEditor[curve]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
        ('w:results:SurfaceEditor[disk]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
        ('w:results:SurfaceEditor[isoClip]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
        ('w:results:SurfaceEditor[isoSurface]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
        ('w:results:SurfaceEditor[line]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
        ('w:results:SurfaceEditor[parallelogram]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
        ('w:results:SurfaceEditor[plane]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
        ('w:results:SurfaceEditor[point]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
        ('w:results:SurfaceEditor[rake]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
        ('w:results:SurfaceEditor[region]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
        ('w:results:SurfaceEditor[sphere]:results.surfaceEditor.foSection_toggle', _GW6W_SURF_TOG),
):
    NOT_COVERED[_gw6w_cid] = _gw6w_reason

# GW6W fx3 (2026-12-09): the Plane dialog's imported-datum picker (HO3 G5, ho3-w3b ed04cde9; GUI_CHANGE_REGISTER
# row 71) has two `wrapper` rows in the inventory that no family named. Its combo and Use button hold no value
# of their own: they fill the dialog's origin and normal rows, which the dialog's OK saves (DIALOG_ROWS above).
_FX3_DATUM = ('imported-datum picker: the combo picks a datum plane or axis and Use fills the dialog\'s origin and '
              'normal (Point + normal); it holds no value of its own and nothing is stored until OK, which saves '
              'those rows')
for _fx3_cid in ('w:auto:PlaneScaffoldDialog:planeDatumPickerDatum', 'w:auto:PlaneScaffoldDialog:planeDatumPickerUse'):
    NOT_COVERED[_fx3_cid] = _FX3_DATUM
