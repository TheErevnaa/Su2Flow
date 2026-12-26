# -*- coding: utf-8 -*-
"""S6-5 part a2: which operation each real control of the Plots pages reaches
(planning/app_api/control_coverage.json ids of plots_page.py,
plot_p4_panels.py and chart_properties.py), claimed by pattern.

The Plots editor (``PlotEditor``) builds every kind's tab at once (the type
chips switch a stack), so the harvest lists each of its controls once per
kind: ``w:results:PlotEditor[<kind>]:<object name>``, 7 kinds x the names
below. One rule per object name holds for all seven ids; the reachability test
(tests/test_app_cmd_s6b_plot_pages.py) proves that each claimed name is found
and shown in at least one kind (some only in a state: a polar chart, several
times, a second series, a multi-region case, plotted statistics).

The editor hides its tabs' own Plot / Export buttons and some form rows
(``_hideButtons`` / ``setRowVisible(.., False)``). FF-H1186: XyTab, HistoryTab,
HistogramTab and FftTab are ALSO shown, buttons and all, in the old Plot dialog
(results_workspace_page ``_openPlot``), and so is ``PlotExportDialog``; those
30 ids are NOT_COVERED with that reason (``SHOWN_IN_OLD_DIALOG``, file tail).
Other tab ids follow the editor's rule by name.
"""
from __future__ import annotations

_P = 'workspace.plot_editor.'
_KINDS = ('line', 'curve', 'wall', 'time', 'fft', 'hist', 'scatter')
_RP = 'results.plots.'

#: object name -> operation, one rule per pattern (all kinds)
_SET = (  # value controls: text box, choice, box, number box (and its text part), editable table
    'bins', 'column', 'cumulative', 'file', 'live', 'n', 'output', 'p1', 'p2', 'qt_spinbox_lineedit',
    'window', 'xAxis',
    *(_RP + n for n in (
        'chart', 'compare.plot', 'curve.n', 'curve.pathline.direction', 'curve.pathline.field',
        'curve.pathline.seed', 'curve.pick', 'curve.points', 'curve.shape', 'curve.xAxis', 'decimals',
        'export.fontSize', 'export.format', 'export.height', 'export.legend', 'export.lineWidth',
        'export.marker', 'export.width', 'export.x0', 'export.x1', 'export.y0', 'export.y1', 'fft.from',
        'fft.to', 'font', 'grid', 'hist.weight',
        'legend', 'line.from', 'logX', 'logY', 'minorTicks', 'name', 'polar.clockwise', 'polar.r0',
        'polar.zero', 'region', 'reverseX', 'scatter.xField', 'series.0.field', 'series.0.style', 'showStats',
        'tickDirection', 'tickSize', 'ticks', 'time.average', 'time.from', 'time.to', 'timeList', 'timeStat',
        'timeStat.from', 'timeStat.to', 'times', 'wall.alsoWalls', 'wall.direction', 'wall.negativeUp',
        'wall.normal', 'wall.origin', 'wall.patch',
        'wall.start', 'wall.startPoint', 'wall.xAxis', 'xFormat', 'xLabel', 'yFormat', 'yLabel', 'yScale')),
    'fftBrowse',   # asks for the series file: the box ``file`` takes the path (plot_ops.PATH_BUTTONS)
)
_TRIGGER = ('initRefreshButton', *(_RP + n for n in (
    'addSeries', 'curve.addPoint', 'curve.removePoint', 'curve.pathline.pick', 'line.pickP1', 'line.pickP2',
    'line.swap', 'saveImage', 'series.0.remove', 'wall.pickStart', *('type.' + k for k in _KINDS))))
_RUN = tuple(_RP + n for n in ('plot', 'curve.pathline.trace', 'wall.scan'))
RULES = {
    _P + 'control.set': _SET,
    _P + 'control.trigger': _TRIGGER,
    _P + 'control.run': _RUN,
    _P + 'new': (_RP + 'newPlot',),
    _P + 'line.save_surface': (_RP + 'line.saveSurface',),
    _P + 'export_data': (_RP + 'exportCsv',),   # D-PLOT FF-0448: CSV or text
    _P + 'curve.import': (_RP + 'curve.import',),
    _P + 'experiment.set': (_RP + 'compare.experiment',),
    _P + 'data': (_RP + 'dataTable',),
    _P + 'state': (_RP + 'stats',),          # the statistics under the plot: shown values (state controls)
}

#: names never shown in the application, with the reason
_HIDDEN_BUTTON = ('hidden by the editor (plot_editor_builder._hideButtons): the editor\'s own Plot / Export CSV '
                  'buttons do this job')
_HIDDEN_ROW = ('a form row the editor hides for good (setRowVisible(.., False)): the series rows name the fields')
NEVER_SHOWN = {
    **{n: _HIDDEN_BUTTON for n in (
        'fftExportButton', 'fftPlotButton', 'histogramExportButton', 'histogramPlotButton', 'historyExportButton',
        'historyPlotButton', 'initProfileButton', 'initRakeButton', 'xyExportButton', 'xyPlotButton',
        _RP + 'curve.plot', _RP + 'wall.plot')},
    **{n: _HIDDEN_ROW for n in ('field', 'fields', 'logY', _RP + 'curve.fields', _RP + 'wall.fields')},
    _RP + 'kind': 'hidden for good (plots_page: self._kind.hide()); the type chips drive it '
                  '(control.trigger results.plots.type.<kind>, or the kind parameter)',
    'p1Pick': 'the standalone line tab\'s pickers; the editor rehouses P1 / P2 without them (its own Pick buttons '
              'are results.plots.line.pickP1 / pickP2)',
    'p2Pick': 'the standalone line tab\'s pickers; the editor rehouses P1 / P2 without them',
}

_W = 'w:results:'
_EXPORT_DIALOG = ('<unnamed QPushButton \'OK\'>', 'fontSize', 'format', 'height', 'legend', 'lineWidth', 'marker',
                  'path', 'plotExportBrowse', 'qt_spinbox_lineedit', 'width', 'xRange', 'yRange')
_EXPORT_REASON = ('PlotExportDialog is opened only by the tabs\' Export Plot buttons, which the editor hides: '
                  'never shown')

_PPS = 's:su2flow_ui/view/results/plots/plots_page.py:'
_P4 = 's:su2flow_ui/view/results/plots/plot_p4_panels.py:'
_CP = 's:su2flow_ui/view/results/plots/chart_properties.py:'
_P4M = _P4 + '<module>:widget:'
#: the static rows (s:...), each claimed by name
STATIC = {
    _P + 'control.set': [
        _PPS + 'FftTab:file_picker:Series file',                     # Browse...: the box ``file`` takes it
        _P4 + 'PathlineRow:widget:QLineEdit:field', _P4 + 'PathlineRow:widget:QLineEdit:seed'],
    _P + 'control.trigger': [_P4 + 'PathlineRow:widget:QPushButton:pick'],
    _P + 'control.run': [_P4 + 'PathlineRow:widget:QPushButton:trace'],
    # FF-H1400: plot_p4_panels has a probe (DataTableDialog), so its module-level builders (axis /
    # appearance boxes, the statistics table, the Data table button) are surface rows of the
    # PlotEditor[<kind>] probes, claimed by name through RULES.
    _P + 'data': ['w:results:DataTableDialog:results.plots.dataTable.view', 'w:results:DataTableDialog:results.plots.dataTable.copy'],  # copy: the same tab-separated text workspace.plot_editor.data returns (text_lines; plot_p4_panels.frameText)
    'workspace.chart_properties.set': [
        _CP + '<module>:widget:QDoubleSpinBox:spin',                     # the axis Min / Max boxes
        *(_CP + 'ChartPropertiesPanel:widget:' + n for n in (
            'QCheckBox:auto', 'QCheckBox:legendVisible', 'QCheckBox:logY', 'QCheckBox:seriesVisible',
            'QComboBox:legendOrientation', 'QComboBox:legendPosition', 'QComboBox:lineStyle', 'QComboBox:marker',
            'QComboBox:series', 'QLineEdit:label', 'QLineEdit:title', 'QSpinBox:width'))],
}
STATIC_NOT_COVERED = {
    _PPS + 'PlotExportDialog:file_picker:Export Plot': _EXPORT_REASON,
}

FILES = ('su2flow_ui/view/results/plots/plots_page.py', 'su2flow_ui/view/results/plots/plot_p4_panels.py',
         'su2flow_ui/view/results/plots/chart_properties.py')


_C, _WL = _RP + 'curve.', _RP + 'wall.'
#: the real controls of each tab, as the harvest of the tab alone lists them
TAB_NAMES = {
    'XyTab': ('cumulative', 'fields', 'initProfileButton', 'initRakeButton', 'logY', 'n', 'p1', 'p1Pick', 'p2',
              'p2Pick', 'qt_spinbox_lineedit', 'xAxis', 'xyExportButton', 'xyPlotButton'),
    'CurveTab': ('qt_spinbox_lineedit', *(_C + n for n in (
        'addPoint', 'fields', 'n', 'plot', 'points', 'removePoint', 'shape', 'xAxis'))),
    'WallTab': tuple(_WL + n for n in (
        'direction', 'fields', 'normal', 'origin', 'patch', 'plot', 'scan', 'start', 'startPoint', 'xAxis')),
    'HistoryTab': ('historyExportButton', 'historyPlotButton', 'initRefreshButton', 'live'),
    'FftTab': ('column', 'fftBrowse', 'fftExportButton', 'fftPlotButton', 'file', 'output', 'window'),
    'HistogramTab': ('bins', 'field', 'histogramExportButton', 'histogramPlotButton', 'qt_spinbox_lineedit'),
}
#: names that are controls of a tab built alone but not of the editor
_NOT_IN_EDITOR = ('p1Pick', 'p2Pick')


def _build():
    covers, not_covered = {}, {}
    by_name = {n: op for op, names in RULES.items() for n in names}

    def claim(n, ids):
        if n in by_name:
            covers.setdefault(by_name[n], []).extend(ids)
        else:
            not_covered.update({i: NEVER_SHOWN[n] for i in ids})
    for op, ids in STATIC.items():
        covers.setdefault(op, []).extend(ids)
    not_covered.update(STATIC_NOT_COVERED)
    for n in sorted(set(by_name) | set(NEVER_SHOWN)):
        if n not in _NOT_IN_EDITOR:
            claim(n, [f'{_W}PlotEditor[{k}]:{n}' for k in _KINDS])
    for tab, names in TAB_NAMES.items():
        for n in names:
            claim(n, [f'{_W}{tab}:{n}'])
    not_covered.update({f'{_W}PlotExportDialog:{n}': _EXPORT_REASON for n in _EXPORT_DIALOG})
    return covers, not_covered


#: operation -> ids, and id -> reason, merged into coverage.COVERS / NOT_COVERED
COVERS, NOT_COVERED = _build()


# ----------------------------------------------------------------------------- FF-H1186 (D-PLOT)
#: the ids the old Plot dialog shows (results_workspace_page._openPlot: New > Plot..., the tree's
#: xy / history / histogram / fft plots) that were claimed "never shown"
OLD_DIALOG_REASON = (
    "FF-H1186: shown in the old Plot dialog (results_workspace_page._openPlot: New > Plot..., the tree's "
    'xy / history / histogram / fft plots); no operation reaches it there. The Plots editor does the same '
    "through workspace.plot_editor.* (one plot generator, FF-0454); removing it is the owner's decision "
    '(FF-0491, planning/app_api/PLOTS_DUPLICATES_FOR_OWNER_2026-11-18.md)')
_OLD_DIALOG_TAB_IDS = {
    'XyTab': ('fields', 'initProfileButton', 'initRakeButton', 'logY', 'p1Pick', 'p2Pick', 'xyExportButton',
              'xyPlotButton'),
    'HistoryTab': ('historyExportButton', 'historyPlotButton'),
    'HistogramTab': ('field', 'histogramExportButton', 'histogramPlotButton'),
    'FftTab': ('fftExportButton', 'fftPlotButton'),
}
SHOWN_IN_OLD_DIALOG = (
    [f'{_W}{tab}:{n}' for tab, names in _OLD_DIALOG_TAB_IDS.items() for n in names]
    + [f'{_W}PlotExportDialog:{n}' for n in _EXPORT_DIALOG]
    + [_PPS + 'PlotExportDialog:file_picker:Export Plot'])
for _cid in SHOWN_IN_OLD_DIALOG:
    assert _cid in NOT_COVERED, _cid
    NOT_COVERED[_cid] = OLD_DIALOG_REASON
del _cid


# ----------------------------------------------------------------------------- D-PLOT2 (plan 1a, the owner's yes)
#: New > Plot..., the tree's plot rows and the saved xy / history / histogram / fft plots open in the Plots
#: editor (results_workspace_page._openPlotInEditor, file tail), so nothing shows the old Plot dialog again:
#: the FF-H1186 ids are never shown, as the rest of the old tabs' ids.
OLD_DIALOG_REASON = (
    'never shown since D-PLOT2 (plan 1a): New > Plot..., the tree\'s plot rows and the saved xy / history / '
    'histogram / fft plots open in the Plots editor, which hides this control and does its job through '
    'workspace.plot_editor.* (one plot generator, FF-0454)')
for _cid in SHOWN_IN_OLD_DIALOG:
    NOT_COVERED[_cid] = OLD_DIALOG_REASON
del _cid

# ----------------------------------------------------------------------------- D-PLOT2 removals (FF-0491)
#: The owner's yes (2026-11-18) to the 121 duplicate plot controls, groups 2a-2d of
#: planning/app_api/PLOTS_DUPLICATES_FOR_OWNER_2026-11-18.md. A removed control is no longer built;
#: control_coverage.json still lists it until the surface rebuild, so its id stays here, unclaimed,
#: with this reason. Parity: tests/test_app_def_plot2_parity.py.
REMOVED_REASON = ('never shown: removed by D-PLOT2 (the yes of the owner, FF-0491; one plot generator, FF-0454); '
                  'the Plots editor does its job through workspace.plot_editor.*; the id leaves '
                  'control_coverage.json at the surface rebuild')
_REMOVED_2A_TABS = {
    'XyTab': ('initProfileButton', 'initRakeButton', 'xyExportButton', 'xyPlotButton'),
    'HistoryTab': ('historyExportButton', 'historyPlotButton'),
    'HistogramTab': ('histogramExportButton', 'histogramPlotButton'),
    'FftTab': ('fftExportButton', 'fftPlotButton'),
    'CurveTab': (_RP + 'curve.plot',),
    'WallTab': (_RP + 'wall.plot',),
}
REMOVED = {
    '2a': (*(f'{_W}{tab}:{name}' for tab, names in _REMOVED_2A_TABS.items() for name in names),
           *(f'{_W}PlotEditor[{k}]:{name}' for k in _KINDS
             for names in _REMOVED_2A_TABS.values() for name in names)),
    '2b': (_PPS + 'PlotExportDialog:file_picker:Export Plot',
           *(f'{_W}PlotExportDialog:{n}' for n in _EXPORT_DIALOG)),
    '2c': (f'{_W}XyTab:p1Pick', f'{_W}XyTab:p2Pick'),
}
for _cid in (c for ids in REMOVED.values() for c in ids):
    assert _cid in NOT_COVERED, _cid
    NOT_COVERED[_cid] = REMOVED_REASON
del _cid


# ---- S5 (step 5, 2026-11-20): the PlotEditorExport probe -------------------------------------------------
# D-PLOT2 2b (ca0d5d85, FF-0491) replaced the PlotExportDialog probe with ``PlotEditorExport``: the Plots
# editor built on the line kind, whose export block now does the old dialog's job. The 2026-11-20 harvest
# is the first to build it, so every editor control appears once more as
# ``w:results:PlotEditorExport:<object name>`` -- the same widget as ``PlotEditor[line]:<object name>``.
# Each such id takes the claim of its line-kind twin (same operation, or the same never-shown reason).
_LINE, _EXPORT = f'{_W}PlotEditor[line]:', f'{_W}PlotEditorExport:'
_REMOVED_IDS = {c for ids in REMOVED.values() for c in ids}
for _op, _ids in list(COVERS.items()):
    _twins = [_EXPORT + i[len(_LINE):] for i in _ids if i.startswith(_LINE) and i not in _REMOVED_IDS]
    if _twins:
        COVERS[_op] = list(_ids) + [t for t in _twins if t not in _ids]
for _cid, _why in list(NOT_COVERED.items()):
    if _cid.startswith(_LINE) and _cid not in _REMOVED_IDS:
        NOT_COVERED.setdefault(_EXPORT + _cid[len(_LINE):], _why)
del _op, _ids, _twins, _cid, _why

# ---- S5 (step 5, 2026-11-21): two editor buttons the 2026-11-20 harvest lists in every editor ----------------
# ``results.plots.duplicateCurrent`` (plot_sections.py, the Duplicate beside the plot list) and
# ``results.plots.exportImage`` (plot_editor_exports.py, Export image...) are built in each kind's editor and in
# the PlotEditorExport probe. Their operations already exist (plot_new_ops / plot_ops.PATH_BUTTONS), so each id
# takes that claim here, as RULES does for the other buttons.
_NEW_BUTTONS = {_RP + 'duplicateCurrent': _P + 'duplicate_current', _RP + 'exportImage': _P + 'export_image'}
for _name, _op in _NEW_BUTTONS.items():
    _new = [f'{_W}PlotEditor[{k}]:{_name}' for k in _KINDS] + [_EXPORT + _name]
    COVERS[_op] = list(COVERS.get(_op, [])) + [i for i in _new if i not in COVERS.get(_op, [])]
    for _i in _new:
        NOT_COVERED.pop(_i, None)
# The D-PLOT2 removals stayed here "until the surface rebuild" (REMOVED_REASON). The 2026-11-20 harvest
# (0fd29fca) no longer builds any of the 121 ids, so they leave NOT_COVERED, as coverage.py does for the family.
GONE_AT_REBUILD = frozenset(_REMOVED_IDS)
for _i in GONE_AT_REBUILD:
    NOT_COVERED.pop(_i, None)
del _name, _op, _new, _i
