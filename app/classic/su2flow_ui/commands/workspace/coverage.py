# -*- coding: utf-8 -*-
"""Which operation each real control of the Results workspace page reaches
(planning/app_api/control_coverage.json ids). Work package S6-unlisted.

The same control is listed in up to three forms: ``s:`` (the source
scan: file, class, widget type, attribute), ``w:`` (the window harvest: the
object name) and ``r:`` (the route scan of the check boxes, by object path).

Part 1: the graphic property panel's value controls (``GraphicsObjectPanel``).
Part 2a: the page's store-writing object actions (``PART_2A``: toolbar
buttons and menus, context menus, panel buttons).
"""
from __future__ import annotations

FILES = ('su2flow_ui/view/results/workspace/results_workspace_page.py',)

_PAGE = 'su2flow_ui/view/results/workspace/results_workspace_page.py'
_S = 's:' + _PAGE + ':GraphicsObjectPanel:widget:'
_W = 'w:page:ResultsWorkspacePage:'
_R = 'r:resultsToolbar/resultsCategorySplitter/'

# object name -> widget class of the s: row ('' : the source scan has no row)
_PANEL = {
    'workspace.graphic.contour.set': {
        'levels': '', 'contourMode': 'QComboBox', 'explicitLevels': 'QLineEdit', 'colormap': 'QComboBox',
        'legendTitle': 'QLineEdit', 'legendLabels': '', 'legendFormat': 'QLineEdit',
        'legendOrientation': 'QComboBox', 'useRange': 'QCheckBox', 'rangeMin': 'QLineEdit',
        'rangeMax': 'QLineEdit', 'clip': 'QCheckBox'},
    'workspace.graphic.vector.set': {
        'vectorScale': 'QLineEdit', 'vectorStyle': 'QComboBox', 'vectorMax': 'QSpinBox',
        'vectorSampling': 'QComboBox', 'vectorStride': 'QSpinBox', 'vectorFixed': 'QCheckBox',
        'vectorColorBy': 'QLineEdit', 'vectorClampMin': 'QDoubleSpinBox', 'vectorClampMax': 'QDoubleSpinBox'},
    'workspace.graphic.pathline.set': {
        'stepSize': 'QLineEdit', 'maxSteps': 'QSpinBox', 'maxLength': 'QLineEdit', 'accuracy': 'QCheckBox',
        'tolerance': 'QLineEdit', 'lineStyle': 'QComboBox', 'lineWidth': 'QLineEdit',
        'pathPattern': 'QComboBox', 'pathArrows': 'QCheckBox', 'pathArrowSpacing': 'QSpinBox',
        'direction': 'QComboBox'},
}
# the check boxes the route scan lists by object path
_ROUTED = ('accuracy', 'clip', 'pathArrows', 'useRange', 'vectorFixed')


def _ids(names: dict) -> list:
    out = []
    for name, widget in names.items():
        if widget:
            out.append(f'{_S}{widget}:_{name}')
        out.append(_W + name)
        if name in _ROUTED:
            out.append(f'{_R}{name}#0')
    return out


COVERS = {op: _ids(names) for op, names in _PANEL.items()}

# --------------------------------------------------------------------------- part 2a
_SP = 's:' + _PAGE + ':'
_TB = 'r:resultsToolbar//'
_PLOT_TITLES = ('XY', 'History', 'Histogram', 'FFT')
_REPORT_TITLES = ('Force', 'Point', 'Surface', 'Volume', 'Flux', 'Collateral Fields')


def _panel(name: str) -> list:
    return [f'{_R}{name}#0', _W + name]


PART_2A = {
    'workspace.scene.add_graphic': ['r:ctx.results.graphic//Add To > Scene...#0'],
    'workspace.scene.save': ['r:ctx.resultsCategory.scenes//Save Active Window as Scene...#0',
                             _TB + 'saveSceneButton#0', _W + 'saveSceneButton'],
    'workspace.scene.member.set': [_SP + 'ScenePanel:widget:QCheckBox:visible',
                                   _SP + 'ScenePanel:widget:QDoubleSpinBox:opacity'],
    # _ActionSummaryPanel._delete is the Scene and the Display State panels' Delete
    'workspace.scene.delete': ['r:ctx.results.scene//Delete Scene#0', _SP + '_ActionSummaryPanel:widget:QPushButton:_delete',
                               *_panel('sceneDelete')],
    'workspace.display_state.save': ['r:ctx.resultsCategory.display_states//Save Current Display State...#0',
                                     _TB + 'saveDisplayStateButton#0', _W + 'saveDisplayStateButton'],
    'workspace.display_state.update': [_SP + 'DisplayStatePanel:widget:QPushButton:_update', *_panel('update')],
    'workspace.display_state.delete': ['r:ctx.results.displayState//Delete Display State#0',
                                       *_panel('displayStateDelete')],
    'workspace.plot.new': ([f'r:buttonMenu/resultsToolbar//plotButton@0::New {t} Definition...#0' for t in _PLOT_TITLES]
                           + [f'r:ctx.resultsCategory.plots//New {t} Plot Definition...#0' for t in _PLOT_TITLES]),
    'workspace.plot.delete': ['r:ctx.results.plot//Delete Plot Definition#0', _SP + 'PlotPanel:widget:QPushButton:_delete',
                              *_panel('plotDelete')],
    'workspace.report.new': ([f'r:buttonMenu/resultsToolbar//reportButton@0::New {t} Definition...#0'
                              for t in _REPORT_TITLES]
                             + [f'r:ctx.resultsCategory.reports//New {t} Report Definition...#0' for t in _REPORT_TITLES]),
    'workspace.report.delete': ['r:ctx.results.report//Delete Report Definition#0',
                                'r:ctx.results.reportFunctionObject//Delete Report#0',
                                _SP + 'ReportPanel:widget:QPushButton:_delete', *_panel('reportDelete')],
    'workspace.report.duplicate': ['r:ctx.results.reportFunctionObject//Duplicate#0'],
    'workspace.media.rename': ['r:ctx.results.image//Rename...#0'],
    'workspace.media.delete': ['r:ctx.results.image//Delete#0'],
    'workspace.graphic.delete': ['r:ctx.results.graphic//Delete graphic#0',
                                 _SP + 'GraphicsObjectPanel:widget:QPushButton:_delete', *_panel('graphicDelete')],
    # the surface delete is the Surfaces editor's operation (S6A, results_pages/surfaces.py)
    'results.surfaces.remove': ['r:ctx.results.surface//Delete#0', _SP + 'SurfacePanel:widget:QPushButton:_delete',
                                *_panel('surfaceDelete')],
}
COVERS.update(PART_2A)

# --------------------------------------------------------------------------- part 2b-1
_RTB = 'r:resultsToolbar//'
_MENU = 'r:buttonMenu/resultsToolbar//'
_RPT_TITLES = ('Collateral Fields', 'Flux', 'Force', 'Function', 'Point', 'Surface', 'Volume')
_SURF_TITLES = ('Boundary', 'Disk', 'Iso Surface', 'Iso-Clip', 'Line', 'Parallelogram', 'Plane', 'Point', 'Rake',
                'Sphere')
_ACT = _SP + 'ResultsWorkspacePage:action:'


def _wr(name: str) -> list:
    """The window harvest and route rows of a property-panel button."""
    return [_W + name, f'{_R}{name}#0']


PART_2B1 = {
    'workspace.page.state': [_W + 'resultsCategoryStatusStrip'],
    'workspace.object.open': (
        ['r:ctx.results.displayState//Apply Display State#0', 'r:ctx.results.graphic//Display#0',
         'r:ctx.results.image//Open#0', 'r:ctx.results.plot//Open Plot#0', 'r:ctx.results.report//Open Report#0',
         'r:ctx.results.reportFunctionObject//Open Report#0', 'r:ctx.results.scene//Activate Scene#0']
        + [f'r:ctx.resultsCategory.animations//{t}#0' for t in ('Camera path', 'Orbit', 'Time playback')]
        + [f'{_MENU}plotButton@0::{t}...#0' for t in ('FFT', 'Histogram', 'History', 'XY')]
        + [f'{_MENU}reportButton@0::{t}...#0' for t in _RPT_TITLES]
        + [x for n in ('display', 'displayStatePrimary', 'infoPanelOpen', 'plotOpen', 'reportOpen', 'scenePrimary')
           for x in _wr(n)]
        + [_SP + 'GraphicsObjectPanel:widget:QPushButton:_display', _SP + 'PlotPanel:widget:QPushButton:_open',
           _SP + 'ReportPanel:widget:QPushButton:_open', _SP + '_ActionSummaryPanel:widget:QPushButton:_primary',
           _SP + '_InfoPanel:widget:QPushButton:_open', _W + 'plotButton', _W + 'reportButton']),
    'workspace.object.edit': ['r:ctx.results.graphic//Edit graphic...#0', 'r:ctx.results.surface//Edit...#0',
                              *_wr('graphicEdit'), *_wr('surfaceEdit'),
                              _SP + 'GraphicsObjectPanel:widget:QPushButton:_edit',
                              _SP + 'SurfacePanel:widget:QPushButton:_edit'],
    'workspace.graphic.settings.open': [*_wr('settings'), _SP + 'GraphicsObjectPanel:widget:QPushButton:_settings'],
    'workspace.graphic.add_to_window': ['r:ctx.results.graphic//Add To > Active Window#0', *_wr('add'),
                                        _SP + 'GraphicsObjectPanel:widget:QPushButton:_add'],
    'workspace.graphic.new': (
        [f'{_MENU}newGraphicButton@0::{t}#0' for t in ('Custom...', 'Mesh Display')]
        + [f'r:ctx.resultsGroup.graphics.{g}//New...#0'
           for g in ('contours', 'mesh', 'more', 'pathlines', 'vectors')]
        + [_RTB + f'{b}#0' for b in ('contourButton', 'pathlinesButton', 'vectorsButton')]
        + [_W + b for b in ('contourButton', 'pathlinesButton', 'vectorsButton', 'newGraphicButton')]),
    'workspace.surface.new': ([f'{_MENU}addSurfaceButton@0::{t}#0' for t in _SURF_TITLES]
                              + [f'r:ctx.resultsCategory.surfaces//New {t}...#0' for t in _SURF_TITLES]
                              + [_ACT + 'New boundary surface...', _W + 'addSurfaceButton']),
    'workspace.tool.open': [_RTB + 'sceneToolsButton#0', _RTB + 'animationButton#0', _W + 'sceneToolsButton',
                            _W + 'animationButton'],
    'workspace.recording.toggle': ['r:ctx.resultsCategory.images//Start/Stop Recording#0', _RTB + 'recordButton#0',
                                   _W + 'recordButton'],
    'workspace.application_docks.toggle': [_RTB + 'applicationDocksButton#0', _W + 'applicationDocksButton'],
    'workspace.refresh': [_RTB + 'refreshButton#0', _W + 'refreshButton'],
    'workspace.media.show_in_folder': ['r:ctx.results.image//Show in Folder#0'],
    # the view-setting menu and the toolbar's Fit / Image are the viewport family's operations
    'viewport.camera.fit': [_RTB + 'fitButton#0', _W + 'fitButton', _ACT + 'Fit'],
    'viewport.named_view.save': [_ACT + 'Save View...'],
    'viewport.named_view.restore': [_ACT + 'Restore View...'],
    'viewport.colormap.log.set': [_ACT + 'Log-scale Colour Map'],
    'viewport.snapshot': ['r:ctx.resultsCategory.images//Take Screenshot...#0', _RTB + 'imageButton#0',
                          _W + 'imageButton'],
    # a spin box's inner line edit (the Scene panel's member opacity; every spin box has its own route)
    'workspace.scene.member.set': [_W + 'qt_spinbox_lineedit'],
}
for _op, _ids_ in PART_2B1.items():
    COVERS.setdefault(_op, [])
    COVERS[_op] = COVERS[_op] + [i for i in _ids_ if i not in COVERS[_op]]
del _op, _ids_

NOT_COVERED: dict = {
    _ACT + 'Import ParaView Colour Map (.json)...': 'opens the colour-map import of the Results canvas '
                                                  '(graphic_view._importColormap, a file dialog of work package '
                                                  'S6-3); that import has no operation yet',
}

# part 2b-2: the media toast, the tree filter, the Section action, the remesh event timeline panel
_TOAST = 'r:resultsToolbar/resultsMediaSavedToast/'
_TL = 's:su2flow_ui/view/results/workspace/remesh_timeline_panel.py:RemeshTimelinePanel:'
PART_2B2 = {
    'workspace.toast.action': [_TOAST + 'mediaSavedOpen#0', _TOAST + 'show#0', _TOAST + 'dismiss#0',
                               _SP + '_MediaSavedToast:widget:QPushButton:_open',
                               _SP + '_MediaSavedToast:widget:QPushButton:_show',
                               _SP + '_MediaSavedToast:widget:QToolButton:_dismiss', _W + 'mediaSavedOpen'],
    'workspace.tree.filter.set': [_R + 'treeFilter#0', _W + 'treeFilter', _W + 'treeFilterClear'],
    'workspace.section.set': [_SP + '<module>:action:Section', _W + 'results.sectionButton'],
}
for _op, _ids_ in PART_2B2.items():
    COVERS.setdefault(_op, [])
    COVERS[_op] = COVERS[_op] + [i for i in _ids_ if i not in COVERS[_op]]
del _op, _ids_

# part 3: the object tree, the grouped action bar, the graphic editor's property tools
FILES = FILES + ('su2flow_ui/view/results/workspace/results_tree.py',
                 'su2flow_ui/view/results/workspace/results_action_bar.py',
                 'su2flow_ui/view/results/workspace/property_tools.py')
_TREE = 's:su2flow_ui/view/results/workspace/results_tree.py:ResultsTree:'
_BAR = 's:su2flow_ui/view/results/workspace/results_action_bar.py:ResultsActionBar:'
_PT = 's:su2flow_ui/view/results/workspace/property_tools.py:PropertyTools:widget:'
_MOUSE = [_TREE + 'mouse:ResultsTree.mousePressEvent', _TREE + 'mouse:ResultsTree.mouseDoubleClickEvent']
PART_3 = {
    # a press on the eye column (show / hide, Alt: isolate) or the "+" / duplicate column
    'workspace.tree.eye.click': list(_MOUSE),
    'workspace.tree.new': list(_MOUSE),
    'workspace.surface.duplicate': list(_MOUSE),
    'workspace.scene.rename': [_TREE + 'action:Rename...'],
    'workspace.action_bar.state': [_W + 'results.newButton', _W + 'results.captureButton', _W + 'results.saveButton'],
    'workspace.action_bar.trigger': [_BAR + 'action:action', _BAR + 'widget:QToolButton:button',
                                     _BAR + 'widget:QToolButton:button#2', _W + 'results.newButton',
                                     _W + 'results.captureButton', _W + 'results.saveButton',
                                     _W + 'results.fitButton', _W + 'results.refreshButton',
                                     _W + 'results.consoleButton'],
    'workspace.graphic_editor.search.set': [_PT + 'QLineEdit:search'],
    'workspace.graphic_editor.advanced.set': [_PT + 'QCheckBox:advanced'],
    'workspace.graphic_editor.reset': [_PT + 'QPushButton:resetButton'],
    'workspace.graphic_editor.undo': [_PT + 'QPushButton:undoButton'],
}
for _op, _ids_ in PART_3.items():
    COVERS.setdefault(_op, [])
    COVERS[_op] = COVERS[_op] + [i for i in _ids_ if i not in COVERS[_op]]
del _op, _ids_

# ----------------------------------------------------------------------------- S6-5 a1: the Plots editor
FILES = FILES + ('su2flow_ui/view/results/plots/plot_editor_builder.py',
                 'su2flow_ui/view/results/plots/plot_sections.py')
_PEB = 's:su2flow_ui/view/results/plots/plot_editor_builder.py:'
_PM = _PEB + 'PlotBuilderMixin:'
_PS = 's:su2flow_ui/view/results/plots/plot_sections.py:'
PART_A1 = {
    'workspace.plot_editor.control.set': [
        _PEB + '<module>:widget:QComboBox:combo',      # the helper that sets the editor's choices on a load
        _PM + 'widget:QComboBox:_lineFrom', _PM + 'widget:QComboBox:_weight',
        _PM + 'widget:QLineEdit:_fftFrom', _PM + 'widget:QLineEdit:_fftTo',
        _PM + 'widget:QLineEdit:_timeFrom', _PM + 'widget:QLineEdit:_timeTo',
        _PM + 'widget:QPushButton:_curvePick',          # checkable: on arms the picker
        _PS + 'ScatterTab:widget:QComboBox:_xField', _PS + 'SeriesEditor:widget:QComboBox:field',
        _PS + 'SeriesEditor:widget:QComboBox:st'],
    'workspace.plot_editor.control.trigger': [
        _PM + 'widget:QPushButton:_pickP1', _PM + 'widget:QPushButton:_pickP2',
        _PM + 'widget:QPushButton:pickStart', _PM + 'widget:QPushButton:swap',
        _PS + 'SeriesEditor:widget:QToolButton:rm'],
    'workspace.plot_editor.curve.import': [_PM + 'file_picker:Curve points', _PM + 'widget:QPushButton:imp'],
    'workspace.plot_editor.experiment.set': [_PM + 'file_picker:Experiment data'],
    'workspace.plot_editor.export_data': [_PM + 'file_picker:Export CSV'],   # D-PLOT FF-0448
    'workspace.plot_editor.line.save_surface': [_PM + 'widget:QPushButton:_lineSurface'],
    'workspace.plot_editor.new': [_PS + 'PlotListBar:widget:QToolButton:add'],
    'workspace.plot_editor.duplicate': [_PS + 'PlotListBar:widget:QToolButton:b'],
    'workspace.plot_editor.delete': [_PS + 'PlotListBar:widget:QToolButton:b'],   # the card's two glyphs
    'workspace.plot_editor.select': [_PS + '_Card:mouse:_Card.mousePressEvent'],
}
for _op, _ids_ in PART_A1.items():
    COVERS.setdefault(_op, [])
    COVERS[_op] = COVERS[_op] + [i for i in _ids_ if i not in COVERS[_op]]
del _op, _ids_

# ----------------------------------------------------------------------------- S6-5 a2: the Plots pages by pattern
from . import coverage_plots as _plots  # noqa: E402

FILES = FILES + _plots.FILES
for _op, _ids_ in _plots.COVERS.items():
    COVERS[_op] = COVERS.get(_op, []) + [i for i in _ids_ if i not in COVERS.get(_op, [])]
NOT_COVERED.update(_plots.NOT_COVERED)
del _op, _ids_
from . import coverage_s6bb as _s6bb  # noqa: E402  S6-5 parts b, c, d (sub-stream S6Bb)
_s6bb.join(COVERS, NOT_COVERED)
from . import coverage_s6bc as _s6bc  # noqa: E402  results_workspace_page leftovers (sub-stream S6Bc)
_s6bc.join(COVERS, NOT_COVERED)
from . import coverage_dwire as _dwire  # noqa: E402  defect stage D-WIRE (FF-0398 Duplicate)
_dwire.join(COVERS, NOT_COVERED)
from . import plot_new_ops as _plotNew  # noqa: E402  D-PLOT2 owner question 18 (Duplicate beside + New plot)
_plotNew.join(COVERS, NOT_COVERED)
from . import coverage_g1r as _g1r  # noqa: E402  G1R gate 1 burn-down (module-level slots and menus)
_g1r.join(COVERS, NOT_COVERED)

# S5 (step 5, 2026-11-20): the surface rebuild. The ids below are no longer in control_coverage.json.
# - The Plots editor's two save dialogs moved from plot_editor_builder.py (PlotBuilderMixin) into
#   plot_editor_exports.py (<module>) with 1de3fb27 (FF-0448, FF-0476); coverage_g1r claims them there
#   ('Export data', 'OpenFOAM profile'), so the old ids leave PART_A1 and COVERS.
# - The D-PLOT2 removals (FF-0491, coverage_plots.REMOVED, 2a-2d: 118 ids) stayed in NOT_COVERED "until the
#   surface rebuild"; the 2026-11-20 harvest no longer builds them, so they leave NOT_COVERED here.
for _op, _gone in (('workspace.plot_editor.export_data', _PM + 'file_picker:Export CSV'),):
    PART_A1[_op] = [i for i in PART_A1[_op] if i != _gone]
    COVERS[_op] = [i for i in COVERS[_op] if i != _gone]
for _gone in (c for ids in _plots.REMOVED.values() for c in ids):
    NOT_COVERED.pop(_gone, None)
del _op, _gone
# - The plot list bar's Duplicate (plot_sections.py, appended button, 37d60368 D-PLOT2 q18) is built at
#   module level, so the 2026-11-20 harvest is the first to list it; coverage_g1r claims it for
#   workspace.plot_editor.duplicate_current, and PART A1 (the editor's own controls) names it there too.
PART_A1.setdefault('workspace.plot_editor.duplicate_current', [])
PART_A1['workspace.plot_editor.duplicate_current'] = (
    PART_A1['workspace.plot_editor.duplicate_current'] + [_PS + '<module>:widget:QToolButton:duplicateCurrent'])


# GW6W-SURF 2026-12-08 (surface re-harvest 666b34ee -> 786ca8d6): controls the GW.6 regroup first put on
# the surface that hold no case value. Each id is a reviewed `view` row of planning/app_api/CLIENT_ONLY_REVIEWED.csv
# (or a navigation button), so it is named here with the same reason and no route.
_GW6W_SURF_TAB = 'a tab bar of the window: switches which page is shown on screen, holds no case value; the inputs of each page are listed on their own'
_GW6W_SURF_TOG = 'an open/close toggle: shows or hides a group of the page on screen (CollapsibleGroup, checkable group); holds no case value, its inputs are listed on their own'
for _gw6w_cid, _gw6w_reason in (
        ('w:results:ImagesExportForm:results.images.section.background_toggle', _GW6W_SURF_TOG),
        ('w:results:ImagesExportForm:results.images.section.crop_toggle', _GW6W_SURF_TOG),
        ('w:results:ImagesExportForm:results.images.section.file_toggle', _GW6W_SURF_TOG),
        ('w:results:ImagesExportForm:results.images.section.picture_toggle', _GW6W_SURF_TOG),
        ('w:results:ImagesExportForm:results.images.section.size_toggle', _GW6W_SURF_TOG),
        ('w:results:ImagesExportForm:results.images.section.whatwhere_toggle', _GW6W_SURF_TOG),
        ('w:results:ImagesPage:results.images.section.background_toggle', _GW6W_SURF_TOG),
        ('w:results:ImagesPage:results.images.section.crop_toggle', _GW6W_SURF_TOG),
        ('w:results:ImagesPage:results.images.section.file_toggle', _GW6W_SURF_TOG),
        ('w:results:ImagesPage:results.images.section.picture_toggle', _GW6W_SURF_TOG),
        ('w:results:ImagesPage:results.images.section.size_toggle', _GW6W_SURF_TOG),
        ('w:results:ImagesPage:results.images.section.whatwhere_toggle', _GW6W_SURF_TOG),
        ('w:results:QuantitiesPage:results.reports.tabBar', _GW6W_SURF_TAB),
):
    NOT_COVERED[_gw6w_cid] = _gw6w_reason

# GUI register 591: the Classic More graphics menu's "Contour / Vectors on mid-plane" (results_workspace_page.py
# tail, _buildToolbarWithMidPlane) route to workspace.graphic.quick_mid_plane. They were added after the GW.7
# surface harvest, so control_coverage.json has no row for them yet: the claims wait here (not joined to COVERS,
# which would be a coverage problem) until the next re-harvest has the rows; then move them into PART_2B1.
PENDING_HARVEST_COVERS = {
    'workspace.graphic.quick_mid_plane': [f'{_MENU}newGraphicButton@0::{t}#0'
                                          for t in ('Contour on mid-plane', 'Vectors on mid-plane')],
}
