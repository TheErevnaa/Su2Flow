# -*- coding: utf-8 -*-
"""Which route covers each real control of work package S6-1 (the Results
report dialogs, the export dialog, the Case report page).

Ids are the ``id`` column of planning/app_api/control_coverage.json.
``COVERS = {route_id: [control ids]}``; ``NOT_COVERED = {control_id: reason}``.

The report dialogs' inputs are the options their saved definition holds:
``results.reports.definition_options_save`` writes them (a Select button's
answer -- boundaries, a surface, a volume, a point -- is one of those values).
Their Compute buttons run the report: ``results.reports.compute`` (the
Results API, which takes the same kind and options as a spec or a saved id).
"""
from __future__ import annotations

_R = 's:su2flow_ui/view/results/reports/'
_A = 'w:auto:'


def _w(cls, *names):
    return [f'{_A}{cls}:{n}' for n in names]


# FF-H1400 harvests ReportExportDialog and CaseReportWidget (results probes), so their
# controls are surface rows (w:results:<probe>:<object name>), not static-scan rows.
_EXPORT_DIALOG = [f'w:results:ReportExportDialog:{w}' for w in (
    'append', 'headers', 'units', 'format', 'rowScope', 'delimiter', 'path', 'columns', 'initBrowse',
    'precision', 'rowEnd', 'rowStart', "<unnamed QPushButton 'OK'>", 'qt_spinbox_lineedit')] + \
    [f'{_R}report_export.py:ReportExportDialog:file_picker:Export Report']
_CASE = 'w:results:CaseReportWidget:results.caseReport.'
_EXPORT_BUTTONS = ('attachExportButtonsCsv', 'attachExportButtonsMd')

COVERS = {
    'results.reports.definition_options_save': (
        _w('CollateralFieldsReportDialog', 'age', 'heatTransferCoefficient', 'machNumber', 'q', 'totalPressure',
           'vorticity', 'wallHeatFlux', 'wallShearStress', 'wallYPlus')
        + _w('FluxReportDialog', 'field', 'includeNet', 'regionFilter')
        + _w('ForceReportDialog', 'AoA', 'AoS', 'boundaries', 'centerOfRotationX', 'centerOfRotationY',
             'centerOfRotationZ', 'dragDirectionX', 'dragDirectionY', 'dragDirectionZ', 'liftDirectionX',
             'liftDirectionY', 'liftDirectionZ', 'pitchAxisX', 'pitchAxisY', 'pitchAxisZ', 'select',
             'specificationMethod')
        + _w('PointReportDialog', 'coordinateX', 'coordinateY', 'coordinateZ', 'field', 'fieldComponent', 'select',
             'snapOntoBoundary')
        + _w('SurfaceReportDialog', 'field', 'fieldComponent', 'reportType', 'select', 'surface')
        + _w('VolumeReportDialog', 'fieldComponent', 'fieldVariable', 'reportType', 'select', 'volume')),
    'results.reports.compute': (
        _w('CollateralFieldsReportDialog', 'compute')
        + _w('FluxReportDialog', 'computeButton') + _w('ForceReportDialog', 'compute')
        + _w('FunctionObjectReportDialog', 'compute') + _w('PointReportDialog', 'compute')
        + _w('SurfaceReportDialog', 'compute') + _w('VolumeReportDialog', 'compute')),
    'results.reports.rows_text': (
        _w('FluxReportDialog', 'initCopyButton')
        + [c for cls in ('ForceReportDialog', 'FunctionObjectReportDialog', 'PointReportDialog',
                         'SurfaceReportDialog', 'VolumeReportDialog') for c in _w(cls, 'attachExportButtonsCopy')]),
    'results.reports.rows_export': (
        _EXPORT_DIALOG
        + _w('FluxReportDialog', 'initCsvButton', 'initMdButton')
        + [c for cls in ('ForceReportDialog', 'FunctionObjectReportDialog', 'PointReportDialog',
                         'SurfaceReportDialog', 'VolumeReportDialog') for c in _w(cls, *_EXPORT_BUTTONS)]),
    'results.reports.case_report_export': [_CASE + w for w in (
        'format', 'paper', 'folder', 'name', 'title', 'author', 'org', 'notes',
        'setupOnly', 'all', 'export', 'media')] + [_CASE + 'sec.' + k for k in ('bc', 'case', 'conv', 'dicts', 'fo', 'init', 'materials', 'media', 'mesh', 'models', 'parallel', 'ref', 'results', 'run', 'schemes', 'solution', 'zones')],  # FF-H1400 probe: the section boxes are the sections param, media the images param
    'results.reports.case_report_document': [_CASE + 'preview'], 'results.reports.case_report_output_path': [_CASE + 'willWrite'],  # willWrite shows the path case_report_output_path computes
    'results.reports.case_report_template_get': [_CASE + 'template'],
    'results.reports.case_report_template_rename': [_CASE + 'renameTemplate'],
    'results.reports.case_report_template_delete': [_CASE + 'deleteTemplate'],
    'results.reports.case_report_template_save': [_CASE + 'saveTemplate',
                                                 _CASE + 'open'],
}

# The preview window's Export (results.caseReport.previewExport) and Close are built when
# Preview is pressed, so the CaseReportWidget harvest does not list them (no inventory row).
NOT_COVERED = {}

# Notes the coverage test does not read: _openWhenDone is a template choice
# ('open') -- opening the written file with the desktop's viewer is the
# window's own act after case_report_export answers.

__all__ = ['COVERS', 'NOT_COVERED']


# GW6W-SURF 2026-12-08 (surface re-harvest 666b34ee -> 786ca8d6): controls the GW.6 regroup first put on
# the surface that hold no case value. Each id is a reviewed `view` row of planning/app_api/CLIENT_ONLY_REVIEWED.csv
# (or a navigation button), so it is named here with the same reason and no route.
_GW6W_SURF_TOG = 'an open/close toggle: shows or hides a group of the page on screen (CollapsibleGroup, checkable group); holds no case value, its inputs are listed on their own'
for _gw6w_cid, _gw6w_reason in (
        ('w:auto:FunctionObjectReportDialog:previewSection_toggle', _GW6W_SURF_TOG),
):
    NOT_COVERED[_gw6w_cid] = _gw6w_reason
