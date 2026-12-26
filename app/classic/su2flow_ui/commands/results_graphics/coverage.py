# -*- coding: utf-8 -*-
"""Which route covers each real control of work package S6-3 (the Results
graphics pages) and of S6-4 parts 4a (the scene tools), 4b (the Scenes page)
and 4c (the section tool), part by part.

Ids are the ``id`` column of planning/app_api/control_coverage.json.
``COVERS = {route_id: [control ids]}``; ``NOT_COVERED = {control_id: reason}``.

A dialog's inputs are the values its OK (or the control itself) writes onto
the graphic and persists: ``results.graphic_edit.apply`` (persist and redraw)
or ``results.graphic_edit.save`` (persist). Controls that write elsewhere name
their own route.
"""
from __future__ import annotations

APPLY = 'results.graphic_edit.apply'
SAVE = 'results.graphic_edit.save'
EXPORT = 'results.graphic_edit.colormap_export'
DEFAULT_SET = 'results.graphic_edit.colormap_default_set'
DEFAULT_CLEAR = 'results.graphic_edit.colormap_default_clear'
LEGENDS = 'viewport.legends.set'
ITEM = 'results.graphic_edit.item_apply'
COPY = 'results.graphic_edit.copy_settings'
GV = 'results.graphic_view.'
PAGE = GV + 'page_select'          # navigation: a page / section / tab / item / search of an open editor
HIST = GV + 'histogram'            # the value histogram the colour-map section draws
EDITOR_BUTTON = GV + 'editor_button'   # a button of the editor that opens a window or re-reads the cloud
SET_TIME = 'results.graphics.set_time'
PLAY = GV + 'playback_set'
CAMERA_ANIMATION = GV + 'camera_animation'
VIDEO = GV + 'video_record'
FIND = GV + 'find_by_id'
SELECT = GV + 'cells_select'
EXTRACT = GV + 'selection_extract'
CLOSE = 'closes its dialog: nothing done, read or stored (the dialog\'s work is its Show button)'

NAVIGATION = ('switches the page or section of the dialog shown: navigation of the window, nothing '
              'stored or run')
HISTOGRAM = ('draws the value histogram of the shown data (a picture of the range; its range edits are '
             'the custom range fields, which OK applies)')

WINDOW = 'opens another window (its own controls name their routes); nothing stored or run'
VIEW_STATE = 'opens, closes or pins the list in the window: view state, nothing stored'
STREAM_EXPORT = ('writes the pathlines the 3D view traced (the window\'s live tracer output); no operation '
                 'holds a results mesh or a trace (core gap)')

_S = 's:su2flow_ui/view/results/graphics/'
_WS = 's:su2flow_ui/view/results/workspace/'

# ---------------------------------------------------------------- part 1: colour map and legend
COLORMAP_DIALOG = [
    "<unnamed Swatch '#3b4cc0'>", "<unnamed Swatch '#b40426'>", "<unnamed Swatch '#dddddd'>", 'aboveColor',
    'autoPosition', 'banded', 'belowColor', 'clipToRange', 'cmapAddPoint', 'cmapBackground', 'cmapBackgroundColor',
    'cmapCentre', 'cmapClearFieldDefault', 'cmapExportMap', 'cmapFontFamily', 'cmapFontSize', 'cmapFrame',
    'cmapFrameColor', 'cmapHistogram', 'cmapLockRange', 'cmapNanColor', 'cmapOpacity',
    'cmapPointsFromScheme', 'cmapPointsTable', 'cmapRangeLabels', 'cmapRangeMode', 'cmapRemovePoint',
    'cmapRescaleVisible', 'cmapReverse', 'cmapSaveFieldDefault', 'cmapSections',
    'cmapTextColor', 'cmapTicks', 'cmapUnits', 'cmapUsePoints', 'computeRange', 'logScaleUseMin', 'customRangeMax',
    'customRangeMin', 'fieldDisplayName', 'importPreset', 'labelCount', 'labelFormat', 'legendH',
    'legendPreset', 'legendW', 'legendX', 'legendY', 'logScale', 'numberOfLevels', 'ok', 'orientation',
    'qt_spinbox_lineedit', 'qt_tabwidget_tabbar', 'quickPreset', 'rangeMax', 'rangeMin',
    'relevantScaffoldsOnly', 'select', 'title', 'useAboveRangeColor', 'useCustomColorScheme',
    'useCustomRange', 'useNodeValues', 'usePresetColorScheme', 'useRangeColors']
_COLORMAP_SPECIAL = {'cmapExportMap': EXPORT, 'cmapSaveFieldDefault': DEFAULT_SET,
                     'cmapClearFieldDefault': DEFAULT_CLEAR, 'cmapHistogram': HIST,
                     'cmapSections': PAGE, 'qt_tabwidget_tabbar': PAGE}
LEGEND_POPUP = ['qt_spinbox_lineedit', 'results.legendPopup.autoRange', 'results.legendPopup.colorScheme',
                'results.legendPopup.editColormap', 'results.legendPopup.field', 'results.legendPopup.levels',
                'results.legendPopup.lockRange', 'results.legendPopup.rangeMax', 'results.legendPopup.rangeMin',
                'results.legendPopup.rangeMode', 'results.legendPopup.rescaleVisible',
                'results.legendPopup.reverse', 'results.legendPopup.show']
EXTRAS = ['background', 'frame', 'lockRange', 'rangeLabels', 'reverse', 'usePoints']
PART1_OTHER = {
    _S + 'colormap_dialog.py:ColormapDialog:file_picker:Import Colour Map': APPLY,
    _S + 'colormap_dialog_layout.py:<module>:widget:QComboBox:box': APPLY,
    _S + 'colormap_dialog_layout.py:<module>:widget:QComboBox:combo': APPLY,
    _S + 'colormap_dialog_layout.py:<module>:widget:QTabWidget:tabs': PAGE,      # = cmapSections
    _S + 'colormap_extras.py:ColormapExtras:file_picker:Export Colour Map': EXPORT,
    _S + 'colormap_extras.py:ColormapExtras:widget:QComboBox:fontFamily': APPLY,
    _S + 'colormap_extras.py:ColormapExtras:widget:QLineEdit:centre': APPLY,
    _S + 'colormap_extras.py:ColormapExtras:widget:QLineEdit:opacity': APPLY,
    _S + 'colormap_extras.py:ColormapExtras:widget:QLineEdit:ticks': APPLY,
    _S + 'colormap_extras.py:ColormapExtras:widget:QLineEdit:units': APPLY,
    _S + 'colormap_extras.py:ColormapExtras:widget:QPushButton:addPoint': APPLY,
    _S + 'colormap_extras.py:ColormapExtras:widget:QPushButton:clearDefault': DEFAULT_CLEAR,
    _S + 'colormap_extras.py:ColormapExtras:widget:QPushButton:exportMap': EXPORT,
    _S + 'colormap_extras.py:ColormapExtras:widget:QPushButton:fromScheme': APPLY,
    _S + 'colormap_extras.py:ColormapExtras:widget:QPushButton:removePoint': APPLY,
    _S + 'colormap_extras.py:ColormapExtras:widget:QPushButton:rescaleVisible': APPLY,
    _S + 'colormap_extras.py:ColormapExtras:widget:QPushButton:saveDefault': DEFAULT_SET,
    _S + 'colormap_extras.py:ColormapExtras:widget:QSpinBox:fontSize': APPLY,
    _S + 'colormap_extras.py:PointsEditor:widget:QDoubleSpinBox:spin': APPLY,
    _S + 'colormap_extras.py:PointsEditor:widget:QTableWidget:table': APPLY,
    _S + 'scalar_bar_widget.py:ScalarBarWidget:action:Full editor…': APPLY,
    _S + 'scalar_bar_widget.py:ScalarBarWidget:action:Quick edit…': APPLY,
    'w:results:ColormapSchemeDialog:ok': APPLY,
    'w:results:ColormapSchemeDialog:schemes': APPLY,
}


def _part1(put):
    for name in COLORMAP_DIALOG:
        put(f'w:auto:ColormapDialog:{name}', _COLORMAP_SPECIAL.get(name, APPLY))
    for name in LEGEND_POPUP:
        put(f'w:results:LegendPopup:{name}', LEGENDS if name.endswith('.show') else APPLY)
    for name in EXTRAS:
        put(_S + f'colormap_extras.py:ColormapExtras:widget:QCheckBox:{name}', APPLY)
    for control, route in PART1_OTHER.items():
        put(control, route)


# ---------------------------------------------------------------- part 2: graphic dialog and workspace editor
EDITOR_KINDS = ('contour', 'custom:mqf', 'custom:oil', 'custom:vortex', 'custom:zone', 'mesh', 'pathlines', 'vectors')
#: names every kind's editor shows (the colour-map tab, the data dialog, the footer)
EDITOR_COMMON = [n for n in COLORMAP_DIALOG if n not in ('select', 'title')] + [
    'accuracyControl', 'field', 'fieldComponent', 'fieldSearch', 'lineStyle', 'lineWidth', 'maxLength', 'maxSteps',
    'name', 'results.graphicEditor.advanced', 'results.graphicEditor.colour.select',
    'results.graphicEditor.copySettings', 'results.graphicEditor.item', 'results.graphicEditor.reset',
    'results.graphicEditor.save', 'results.graphicEditor.search', 'results.graphicEditor.showAdvanced',
    'results.graphicEditor.tabs', 'results.graphicEditor.undo', 'scaffolds', 'scaleFactor', 'select', 'slider',
    'stepSize', 'title', 'tolerance', 'update', 'vectorField', 'vectorFixedLength', 'vectorNumMax']
_LEGEND_TAB = ['results.graphicEditor.customScheme', 'results.graphicEditor.legendPosition',
               'results.graphicEditor.legendShow', 'results.graphicEditor.range', 'results.graphicEditor.scheme']
_APPLY_BUTTON = "<unnamed QPushButton 'Apply'>"
EDITOR_BY_KIND = {
    'contour': _LEGEND_TAB + ['results.graphicEditor.region', 'results.graphicEditor.values'],
    'custom:mqf': _LEGEND_TAB + ['results.graphicEditor.mqf.' + n for n in (
        'cellAspectRatio', 'cellDeterminant', 'cellVolume', 'faceWeight', 'nonOrthoAngle', 'skewness')]
    + ['results.graphicEditor.mqfDialog', 'results.graphicEditor.mqfWrite'],
    'custom:oil': _LEGEND_TAB + [_APPLY_BUTTON, 'patch', 'results.graphicEditor.definition.maxSteps', 'seeds'],
    'custom:vortex': _LEGEND_TAB + ['results.graphicEditor.vortexColourBy', 'results.graphicEditor.vortexMethod',
                                    'results.graphicEditor.vortexSmooth', 'results.graphicEditor.vortexValue'],
    'custom:zone': _LEGEND_TAB + [_APPLY_BUTTON, 'list'],
    'mesh': ['results.graphicEditor.meshQualityColour', 'results.graphicEditor.mqDialog',
             'results.graphicEditor.mqGenerate', 'results.graphicEditor.onlyBadCells'],
    'pathlines': _LEGEND_TAB + ['results.graphicEditor.region', 'results.graphicEditor.streamUnits'],
    'vectors': ['results.graphicEditor.region'] + _LEGEND_TAB + ['results.graphicEditor.' + n for n in ('addToWindow', 'boundsMax', 'boundsMin', 'clamp', 'colourMode', 'cull', 'displayMode', 'glyphOrient', 'glyphScaleField', 'maxSamplingPoints', 'opacity', 'randomSeed', 'scaleBy', 'shaftRadius', 'solidColour0', 'solidColour1', 'threshold', 'tipLength', 'vectorColourBy', 'viewport1', 'viewport2', 'viewport3', 'viewport4')] + ['volume' + n for n in ('Field', 'On', 'Opacity', 'OpacityPreset', 'Resolution', 'Shade')],  # FF-H1402 f997b51d: with a display item the vectors editor shows its Display tab (graphic_editor.py:780-1080) and the volume rows (display_tab_extras.py:64), written by its Apply; its embedded Vectors / Filters panels are claimed in PART3B
}
_EDITOR_SPECIAL = {
    'cmapExportMap': EXPORT, 'cmapSaveFieldDefault': DEFAULT_SET, 'cmapClearFieldDefault': DEFAULT_CLEAR,
    'cmapHistogram': HIST, 'cmapSections': PAGE, 'qt_tabwidget_tabbar': PAGE,
    'results.graphicEditor.tabs': PAGE, 'results.graphicEditor.search': PAGE,
    'results.graphicEditor.item': PAGE, 'results.graphicEditor.showAdvanced': PAGE,
    'fieldSearch': PAGE, 'results.graphicEditor.copySettings': COPY,
    'results.graphicEditor.mqfDialog': EDITOR_BUTTON, 'results.graphicEditor.mqDialog': EDITOR_BUTTON,
    'results.graphicEditor.addToWindow': 'workspace.graphic.add_to_window',  # FF-H1402: _addToActiveWindow = viewport.addGraphic
}
GRAPHIC_DIALOG = ['accuracyControl', 'field', 'fieldComponent', 'fieldSearch', 'lineStyle', 'lineWidth', 'maxLength',
                  'maxSteps', 'name', 'qt_spinbox_lineedit', 'scaffolds', 'scaleFactor', 'select', 'slider',
                  'stepSize', 'tolerance', 'update', 'vectorField', 'vectorFixedLength', 'vectorNumMax']
PART2_OTHER = {
    _WS + 'display_list.py:DisplayList:widget:QToolButton:_head': GV + 'display_list_set',
    _WS + 'display_list.py:DisplayList:widget:QToolButton:_pin': GV + 'display_list_set',
    _WS + 'display_list.py:_EyeButton:mouse:_EyeButton.mouseReleaseEvent': ITEM,
    _WS + 'graphic_custom.py:Definition:widget:QCheckBox:box': APPLY,
    _WS + 'graphic_custom.py:Definition:widget:QCheckBox:smooth': APPLY,
    _WS + 'graphic_custom.py:Definition:widget:QComboBox:box': APPLY,
    _WS + 'graphic_custom.py:Definition:widget:QLineEdit:value': APPLY,
    _WS + 'graphic_custom.py:Definition:widget:QPushButton:dialog': EDITOR_BUTTON,   # = mqfDialog
    _WS + 'graphic_editor.py:GraphicEditor:file_picker:Export streamlines': GV + 'streamlines_export',
    _WS + 'graphic_editor_forms.py:<module>:widget:QComboBox:box': APPLY,
    _WS + 'graphic_editor_gfxb.py:<module>:widget:QLineEdit:release': APPLY,
    _WS + 'graphic_editor_gfxb.py:<module>:widget:QListWidget:lst': COPY,
    _WS + 'graphic_editor_gfxb.py:<module>:widget:QPushButton:button': COPY,
    _WS + 'graphic_editor_gfxb.py:<module>:widget:QSpinBox:steps': APPLY,
    'w:auto:DisplayItemDialog:maxNumberOfSamplingPoints': ITEM,
    'w:auto:DisplayItemDialog:ok': ITEM,
    'w:auto:DisplayItemDialog:streamlinesIntegrateBackward': ITEM,
    'w:auto:DisplayItemDialog:streamlinesIntegrateForward': ITEM,
}


def _part2(put):
    for kind in EDITOR_KINDS:
        for name in dict.fromkeys(EDITOR_COMMON + EDITOR_BY_KIND[kind]):
            put(f'w:results:GraphicEditor[{kind}]:{name}', _EDITOR_SPECIAL.get(name, APPLY))
    for name in GRAPHIC_DIALOG:
        put(f'w:auto:GraphicDialog:{name}', PAGE if name == 'fieldSearch' else APPLY)
    for control, route in PART2_OTHER.items():
        put(control, route)


# ---------------------------------------------------------------- part 4: viewport, time and split menu
TIME_STEP = ('steps the shown time of the window\'s live graphic (the stored time is unchanged); '
             'results.graphics.set_time makes the same live switch for an API caller, the window keeps '
             'its own time controller')
PLAYBACK = 'playback state of the window (play, loop, speed, play mode, follow latest): nothing stored or run'
ANIMATION = 'animates the live camera of the window (camera path, orbit): nothing stored'
RECORD = ('records the live view into a video (the window\'s video controller); results.media.record_video '
          'records for an API caller holding a RenderContext (in-process)')
TOOL = ('an interactive tool of the 3D view (zoom box, find, select, highlight): view state of the window, '
        'nothing stored')
PROBE_READ = ('reads the field values under the cursor in the window; results.graphics.probe reads the same '
              'for an API caller')
SELECTION_EXPORT = ('writes the cells selected in the 3D view (the window\'s live selection); no operation '
                    'holds a view selection (core gap)')
PREFERENCE = 'a preference of the application (QSettings), not the project: nothing stored in the case'
CLIPBOARD = 'copies the shown values to the clipboard: nothing stored'
TABLE = 'a read-only table of the window'
SHORTCUTS = ('the keyboard shortcuts of the viewport tools; the tools that store (measurements, view cube) '
             'are counted on their menu items')

_VI = _S + 'viewport_interaction.py:ViewportTools:'
_VD = _S + 'viewport_dialogs.py:'
_TS = 'w:results:TimeStrip:results.'
_TT = 'w:results:TimeToolbar:'
PART4 = {
    'r:timeToolbar//cameraButton#0': CAMERA_ANIMATION, 'r:timeToolbar//orbitButton#0': CAMERA_ANIMATION,
    'r:timeToolbar//initB#2': PLAY, 'r:timeToolbar//recordButton#0': VIDEO,
    'r:timeToolbar//sweepButton#0': ITEM,
    _S + 'split_menu.py:SplitMenu:action:Linked cameras': SAVE,
    'w:results:TimeToolbar:playMode': PLAY,   # RG-203: the direction list is a FitPopupCombo, harvested by name
    # FF-H1400: CameraDialog, FindByIdDialog and ShortcutsDialog are harvested (surface rows).
    'w:results:CameraDialog:results.camera.parallel': SAVE, **{'w:results:CameraDialog:' + n: 'viewport.camera.set' for n in ("<unnamed QPushButton 'Apply'>", "<unnamed QPushButton 'OK'>", 'qt_spinbox_lineedit', 'results.camera.focalPoint.x', 'results.camera.focalPoint.y', 'results.camera.focalPoint.z', 'results.camera.parallelScale', 'results.camera.position.x', 'results.camera.position.y', 'results.camera.position.z', 'results.camera.roll', 'results.camera.viewAngle', 'results.camera.viewUp.x', 'results.camera.viewUp.y', 'results.camera.viewUp.z')}, 'w:results:CameraDialog:results.camera.read': (None, 'reads the live camera of the window into the fields: nothing is stored or run'),  # FF-H1400 probe: CameraDialog.apply sets the live camera (viewport.camera.set, as the Camera action)
    'w:results:FindByIdDialog:results.findById.centre': FIND,
    'w:results:FindByIdDialog:results.findById.meshIds': FIND,
    'w:results:FindByIdDialog:results.findById.kind': FIND,
    'w:results:FindByIdDialog:results.findById.source': FIND,
    "w:results:FindByIdDialog:<unnamed QPushButton 'Close'>": (None, CLOSE), 'w:results:FindByIdDialog:qt_spinbox_lineedit': FIND, 'w:results:FindByIdDialog:results.findById.table': (None, TABLE + ': selects rows, nothing is stored'),  # FF-H1400 probe
    'w:results:FindByIdDialog:results.findById.show': FIND,
    'w:results:FindByIdDialog:results.findById.id': FIND,
    'w:results:ShortcutsDialog:results.shortcuts.table': GV + 'shortcuts',
    _VI + 'action:Camera… C': 'viewport.camera.set',
    _VI + 'action:Clear Measurements Shift+D': SAVE,
    _VI + 'action:Clear Selection and Highlights Shift+R': GV + 'selection_clear',
    _VI + 'action:Cursor Coordinates': GV + 'cursor_readout_set',
    _VI + 'action:Extract Selection…': EXTRACT,
    _VI + 'action:Field Values at a Point (probe click) Q': 'results.graphics.probe',
    _VI + 'action:Find Cell / Node by ID… Ctrl+G': FIND,
    _VI + 'action:Keyboard Shortcuts… ?': GV + 'shortcuts',
    _VI + 'action:Measure Angle A': SAVE,
    _VI + 'action:Measure Distance D': SAVE,
    _VI + 'action:Select Cells in Polygon L': SELECT,
    _VI + 'action:Select Cells in Rectangle R': SELECT,
    _VI + 'action:Select Visible Surface Only': GV + 'selection_visible_only_set',
    _VI + 'action:View Cube V': SAVE,
    _VI + 'action:Zoom to Box B': GV + 'zoom_box',
    _VI + 'file_picker:Extract selection': EXTRACT,
    _VI + 'shortcut:QKeySequence(Qt.Key.Key_Escape)': GV + 'tool_cancel',
    _VI + 'shortcut:QKeySequence(key)': GV + 'shortcut_press',
    'w:auto:FieldValuesDialog:results.fieldValues.copy': GV + 'field_values_copy',
    'w:auto:FieldValuesDialog:results.fieldValues.table': GV + 'field_values',
    'w:auto:SelectionDialog:results.selection.clear': GV + 'selection_clear',
    'w:auto:SelectionDialog:results.selection.extract': EXTRACT,
    'w:auto:SelectionDialog:results.selection.table': GV + 'selection_read',
    'w:results:TimeStrip:qt_spinbox_lineedit': PLAY,
    _TS + 'timeDialog': SET_TIME, _TS + 'timeFirst': SET_TIME,
    _TS + 'timeFollowLatest': PLAY, _TS + 'timeFps': PLAY,
    _TS + 'timeLatest': SET_TIME, _TS + 'timeLoop': PLAY,
    _TS + 'timeNext': SET_TIME, _TS + 'timePlay': PLAY,
    _TS + 'timePlayMode': PLAY, _TS + 'timePrevious': SET_TIME,
    _TS + 'timeSlider': SET_TIME,
    _TT + 'cameraButton': CAMERA_ANIMATION, _TT + 'followLatest': PLAY, _TT + 'fps': PLAY,
    _TT + 'initB': SET_TIME, _TT + 'latestButton': SET_TIME, _TT + 'loop': PLAY,
    _TT + 'orbitButton': CAMERA_ANIMATION, _TT + 'playMode': PLAY,
    _TT + 'qt_spinbox_lineedit': PLAY, _TT + 'recordButton': VIDEO,
    _TT + 'sweepButton': ITEM,
}


def _part4(put):
    for control, route in PART4.items():
        put(control, route)


# ---------------------------------------------------------------- part 3a: graphic view and display controls
IMPORT = 'results.graphic_edit.colormap_import'
_GV = _S + 'graphic_view.py:VisualReportView:'
_A, _V = 'r:ctx.actor/', 'r:ctx.viewport/'
_VW = 'w:results:VisualReportView:'
PART3A = {
    **{_A + '/' + n + '#0': ITEM for n in (
        'Colour', 'Cull Front-face', 'Filters & Contours...', 'Hide Streamlines', 'Hide Vectors', 'Hide', 'More...',
        'Opacity', 'Reveal Front-face', 'Show Streamlines', 'Show Vectors', 'Show', 'Streamline options...',
        'Vector options...')},
    **{_A + n + '#0': ITEM for n in ('Colour Mode/Field', 'Colour Mode/Solid', 'Display Mode/Surface with Edges',
                                      'Display Mode/Surface', 'Display Mode/Wireframe')},
    _A + '/Export Streamlines...#0': GV + 'streamlines_export',
    _V + '/Annotations...#0': SAVE, _V + '/Case / Time Stamp#0': SAVE,
    _V + '/Import ParaView Colour Map (.json)...#0': IMPORT,
    _V + '/Lights...#0': SAVE,
    _V + '/Log-scale Colour Map#0': 'viewport.colormap.log.set', _V + '/Mirror / Periodic Repeats...#0': SAVE,
    _V + '/Oil-flow lines on a wall...#0': GV + 'oil_flow',
    _V + '/Publication Preset#0': SAVE, _V + '/Screenshot...#0': 'viewport.snapshot',
    'r:ctx.viewportNoGraphic//Screenshot...#0': 'viewport.snapshot',
    _V + '/Time / Animation...#0': GV + 'time_toolbar_show', _V + '/Viewports...#0': SAVE,
    _V + '/Zone Surfaces...#0': SAVE,
    _V + 'Background/Default#0': 'viewport.background.preset.set',
    _V + 'Background/White paper#0': 'viewport.background.preset.set',
    _V + 'Mouse Mapping/Left-drag modifiers#0': 'viewport.mouse_mapping.set',
    _V + 'Mouse Mapping/Standard#0': 'viewport.mouse_mapping.set',
    **{_V + f'Views/{k}#0': 'viewport.camera.standard_view' for k in ('+X', '+Y', '+Z', '-X', '-Y', '-Z', 'ISO')},
    _V + 'Views/Parallel Projection#0': 'viewport.projection.set',
    _V + 'Views/Restore View...#0': 'viewport.named_view.restore',
    _V + 'Views/Save View...#0': 'viewport.named_view.save',
    _V + 'Vortex Cores/Q-criterion Iso-surface#0': GV + 'vortex_preset',
    _V + 'Vortex Cores/λ2 Iso-surface#0': GV + 'vortex_preset',
    'r:renderingView/frame/widget/legendButton#0': LEGENDS,
    _GV + 'action:Fit': 'viewport.camera.fit', _GV + 'action:Fit#2': 'viewport.camera.fit',
    _GV + 'action:Outline': ITEM, _GV + 'action:Points': ITEM, _GV + 'action:Volume Rendering...': SAVE,
    _GV + 'file_picker:Export Streamlines': GV + 'streamlines_export',
    _GV + 'file_picker:Import Colour Map': IMPORT,
    _GV + 'shortcut:QKeySequence(Qt.Key.Key_Escape)': 'viewport.pick_mode.set',
    _VW + "<unnamed QPushButton 'OK'>": ITEM, _VW + 'axis': 'viewport.axes.set',
    _VW + 'cubeAxis': 'viewport.cube_axes.set', _VW + 'legendButton': LEGENDS,
    _VW + 'maxNumberOfSamplingPoints': ITEM, _VW + 'ok': ITEM, _VW + 'perspective': 'viewport.projection.set',
    _VW + 'renderingMode': GV + 'rendering_mode_set', _VW + 'rotationCenter': 'viewport.rotation_center.set',
    _VW + 'ruler': 'viewport.ruler.set', _VW + 'slider': ITEM, _VW + 'streamlinesIntegrateBackward': ITEM,
    _VW + 'streamlinesIntegrateForward': ITEM, _VW + 'treeWidget': GV + 'items_select',
}


def _part3a(put):
    for control, route in PART3A.items():
        put(control, route)


# ---------------------------------------------------------------- part 3b: panels, oil-flow, lights
_WR = 'w:results:'
_VOL = _S + 'volume_panel.py:VolumeControls:widget:'
_LIGHTS = 'w:results:LightsDialog:openLightsDialog'  # FF-H1400: the LightsDialog probe
#: the panels' OK edits the display item the graphic view persists (item_apply);
#: Zone Surfaces / Volume / Lights store the graphic's render
#: options (save); the oil-flow dialog's Apply is results.graphic_view.oil_flow
PART3B_NAMES = {
    (ITEM, 'FiltersPanel'): (
        "<unnamed QPushButton 'OK'>", 'ambient', 'clipBounds', 'clipCap', 'clipCapMode', 'clipCrinkle',
        'clipInvert', 'clipRadius', 'clipShape', 'contourBands', 'contourLabels', 'contourMode',
        'curvature', 'diffuse', 'edgeColor', 'featureAngle', 'featureColor', 'featureEdges', 'featureWidth',
        'licContrast', 'licEnhanced', 'licField', 'licIntensity', 'licOn', 'licStepSize', 'licSteps',
        'lodDisabled', 'normalGlyphs', 'normalMax', 'normalScale', 'pointSize', 'processorColor',
        'qt_spinbox_lineedit', 'shading', 'show3dWidget', 'specular', 'specularColor', 'specularPower',
        'threshField', 'threshMax', 'threshMin', 'warpFactor', 'warpField', 'warpMode'
    ),
    (GV + 'oil_flow', 'OilFlowDialog'): (
        "<unnamed QPushButton 'Apply'>", 'maxSteps', 'patch', 'qt_spinbox_lineedit', 'seeds'
    ),
    (ITEM, 'PathlinesPanel'): (
        "<unnamed QPushButton 'OK'>", 'colorMode', 'count', 'fromRake', 'nx', 'ny', 'preview', 'pulseMode',
        'pulseSpeed', 'pulseWidth', 'qt_spinbox_lineedit', 'radius', 'ribbonTwist', 'seedType', 'style',
        'terminalSpeed', 'tubeRadius', 'tubeRadiusBy', 'tubeSides', 'vec3EditE'
    ),
    (ITEM, 'VectorsPanel'): (
        "<unnamed QPushButton 'OK'>", 'clampMax', 'clampMin', 'colorField', 'inPlane', 'planeNormal',
        'qt_spinbox_lineedit', 'sampling', 'stride', 'style', 'tangential', 'volumeBox'
    ),
    (SAVE, 'ZonesPanel'): (
        "<unnamed QPushButton 'Apply'>", 'list'
    ),
}
PART3B = {
    **{_WR + owner + ':' + n: route for (route, owner), names in PART3B_NAMES.items() for n in names},
    **{_LIGHTS + n: SAVE for n in ('Ambient', 'Azimuth', 'Elevation', 'Head', 'ColorHex', 'Coloured')}, **{_WR + 'LightsDialog:' + n: SAVE for n in ("<unnamed QPushButton 'OK'>", 'qt_spinbox_lineedit')},  # FF-H1400 probe
    **{_VOL + n: SAVE for n in ('QCheckBox:on', 'QCheckBox:shade', 'QComboBox:preset', 'QLineEdit:field',
                                'QLineEdit:opacity', 'QSpinBox:resolution')},
    'skip:su2flow_ui.view.results.graphics.volume_panel:VolumeDialog': SAVE, **{_WR + 'VolumeDialog:' + n: SAVE for n in ("<unnamed QPushButton 'OK'>", 'qt_spinbox_lineedit', 'volumeField', 'volumeOn', 'volumeOpacity', 'volumeOpacityPreset', 'volumeResolution', 'volumeShade')}, **{_WR + 'UnsteadyTracer:' + n: ITEM for n in PART3B_NAMES[(ITEM, 'PathlinesPanel')]}, **{_WR + 'GraphicEditor[vectors]:' + n: ITEM for n in PART3B_NAMES[(ITEM, 'FiltersPanel')] + PART3B_NAMES[(ITEM, 'VectorsPanel')] if n != 'qt_spinbox_lineedit'},  # FF-H1400 probes: VolumeDialog's widgets (its skip row's route); UnsteadyTracer = PathlinesPanel on a DisplayItem (results_probes.py); the vectors editor's embedded Vectors / Filters panels stage through item_apply (graphic_editor.py _stagePanel)
    # the small dialogs and helpers: only the opacity dialog has controls (its
    # value is the display item's opacity, DisplayControl.setOpacity)
    "w:auto:OpacityDialog:<unnamed QPushButton 'OK'>": ITEM, 'w:auto:OpacityDialog:slider': ITEM,
}


def _part3b(put):
    for control, route in PART3B.items():
        put(control, route)


# ---------------------------------------------------------------- S6-4 part 4a: scene tools
# The scene-tools dialogs: Repeats, Annotations and Viewports write the graphic's
# render options and persist it (results.graphic_edit.save, the Viewports split
# as the Split menu does); Camera animation, Screenshot and Record their own
# window routes. A file picker / Browse fills the path the route takes.
SNAPSHOT = 'viewport.snapshot'
_SC_OK = "<unnamed QPushButton 'OK'>"
PART4A_NAMES = {
    (SAVE, 'w:results:RepeatsDialog:'): (_SC_OK, 'angle', 'axis', 'axisOrigin', 'count', 'mirrorNormal',
                                        'mirrorOn', 'mirrorOrigin', 'qt_spinbox_lineedit'),
    (SAVE, 'w:results:ViewportsDialog:'): (_SC_OK, 'layout', 'linked'),
    (SAVE, 'w:results:AnnotationsDialog:'): (_SC_OK, 'annotationLogoBrowse', 'corner', 'initAdd',
                                            'initRemove', 'logo', 'ruler'),
    (CAMERA_ANIMATION, 'w:results:CameraAnimationDialog:'): (_SC_OK, 'cameraAnimationFps', 'duration',
                                                             'initDown', 'initUp', 'list',
                                                             'qt_spinbox_lineedit'),
    (SNAPSHOT, 'w:auto:ScreenshotDialog:'): (_SC_OK, 'dpi', 'qt_spinbox_lineedit', 'samples',
                                            'screenshotAnnotations', 'screenshotBrowse', 'screenshotFormat',
                                            'screenshotLegend', 'screenshotPath', 'screenshotQuality',
                                            'screenshotScale', 'transparent', 'whitePaper'),
    (VIDEO, 'w:auto:VideoSettingsDialog:'): (_SC_OK, 'bitrate', 'end', 'loop', 'offscreen',
                                            'qt_spinbox_lineedit', 'range', 'start', 'videoAnnotations',
                                            'videoBrowse', 'videoFormat', 'videoFps', 'videoLegend', 'videoPath',
                                            'videoQuality', 'videoScale'),
}
PART4A = {
    **{prefix + n: route for (route, prefix), names in PART4A_NAMES.items() for n in names},
    _S + 'scene_tools.py:AnnotationsDialog:file_picker:Logo': SAVE,
    _S + 'scene_tools.py:ScreenshotDialog:file_picker:Save Screenshot': SNAPSHOT,
    _S + 'scene_tools.py:VideoSettingsDialog:file_picker:Record Video': VIDEO,
}


def _part4a(put):
    for control, route in PART4A.items():
        put(control, route)


# ---------------------------------------------------------------- S6-4 part 4b: the Scenes page
# The Scene tools rows write the graphic's render options and persist it
# through scene_tools (results.graphic_edit.save) or drive the viewport's own
# routes; Camera animation, Sweep, the Screenshot tab, the composed image, the
# 3D export, the macros and the tabs are the page's own routes
# (results.scenes.*). A file picker / Browse fills the path its route takes.
SC = 'results.scenes.'
_SP = 'w:results:ScenesPage:results.scenes.tool.'
_SW = 'w:results:ScenesPage:'
_SS = 's:su2flow_ui/view/results/workspace/'
PART4B_NAMES = {
    ('viewport.camera.standard_view', _SP): ('view+x', 'view+y', 'view+z', 'view-x', 'view-y', 'view-z', 'viewiso'),
    ('viewport.projection.set', _SP): ('parallel',),
    ('viewport.named_view.save', _SP): ('saveView',),
    ('viewport.named_view.restore', _SP): ('restoreView',),
    ('viewport.mouse_mapping.set', _SP): ('mouseFluent', 'mouseParaview'),
    ('viewport.background.preset.set', _SP): ('bg.default', 'bg.gradient', 'bg.paper'),
    ('viewport.background.colors.set', _SP): ('bg1', 'bg2'),
    (SAVE, _SP): ('headlight', 'ambient', 'annText', 'arrowText', 'fontBold', 'fontFamily', 'fontItalic',
                  'ruler', 'logo', 'logoCorner', 'logoFile', 'stampCase', 'stampCorner', 'stampTime',
                  'angle', 'axis.X', 'axis.Y', 'axis.Z', 'copies', 'mirror', 'mirrorNormal.x', 'mirrorNormal.y',
                  'mirrorNormal.z', 'mirrorOrigin.x', 'mirrorOrigin.y', 'mirrorOrigin.z', 'periodic',
                  'vpl.1', 'vpl.2h', 'vpl.2v', 'vpl.4', 'link', 'orbitFrames', 'publication',
                  'fontAuto', 'noteList', 'noteText', 'notePlace', 'noteSize', 'noteAdd', 'noteLine', 'noteRemove',
                  'publicationUndo'),
    (SAVE, _SW): ('qt_spinbox_lineedit',),
    (SAVE, _SS + 'scene_callouts.py:<module>:widget:'): ('QCheckBox:_fontBold', 'QCheckBox:_fontItalic',
                                                         'QComboBox:_fontFamily', 'QLineEdit:_arrowText'),
    (SAVE, _SS + 'scenes_page.py:ScenesPage:'): ('file_picker:Logo image',),
    (PLAY, _SP): ('tfps', 'tloop', 'tfollow'),
    (VIDEO, _SP): ('record',),
    (CAMERA_ANIMATION, _SP): ('orbit', 'camera'),
    (SC + 'camera_path', _SP): ('camDuration', 'camFps', 'camPreview', 'camSave'),
    (SC + 'sweep', _SP): ('sweep', 'sweepAxis', 'sweepSteps'),
    (SC + 'tab_select', _SW): ('results.scenes.tabs', 'qt_tabwidget_tabbar'),
    (SC + 'scene_save', _SW): ('results.scenes.saved.saveScene',),
    (SC + 'shot', _SW): ('results.shot.annotations', 'results.shot.browse', 'results.shot.copy',
                         'results.shot.dpi', 'results.shot.folder', 'results.shot.format', 'results.shot.legend', 'results.shot.name',
                         'results.shot.quality', 'results.shot.samples', 'results.shot.save', 'results.shot.scale',
                         'results.shot.transparent', 'results.shot.whitePaper'),
    (SC + 'shot', _SS + 'scenes_page.py:ScenesPage:'): ('file_picker:Screenshot folder',),
    (SC + 'export3d', _SW): ('results.export3d.format', 'results.export3d.save'),
    (SC + 'export3d', _WR + 'Export3D:'): ('results.export3d.format', 'results.export3d.save'),  # FF-H1400 probe
    (SC + 'montage', _SW): ('results.montage.add', 'results.montage.captions', 'results.montage.clear',
                            'results.montage.columns', 'results.montage.save'),
    (SC + 'montage', _WR + 'Montage:'): ('results.montage.captions',  # FF-H1400 probe
                                         'results.montage.columns', 'qt_spinbox_lineedit', 'results.montage.add', 'results.montage.clear', 'results.montage.save'),
    (SC + 'macro_record', _SW): ('results.macro.record',),
    (SC + 'macro_play', _SW): ('results.macro.play', 'results.macro.list'),
    (SC + 'macro_play', _SS + 'scene_macros.py:<module>:widget:'): ('QComboBox:_macroList',),
    (SC + 'macro_delete', _SW): ('results.macro.delete',),
    # the card's Rename... / Duplicate buttons are built in one loop (one id):
    # Duplicate is results.scenes.duplicate, Rename... results.scenes.rename
    (SC + 'duplicate', _SS + 'scene_manage.py:<module>:widget:'): ('QPushButton:button',),
}
PART4B = {
    **{prefix + n: route for (route, prefix), names in PART4B_NAMES.items() for n in names},
    _SS + 'scenes_page.py:ScenesPage:action:No saved views':
        ('', 'a disabled placeholder entry of the Restore menu when nothing is saved; it does nothing'),
}


def _part4b(put):
    for control, route in PART4B.items():
        put(control, route)


# ---------------------------------------------------------------- S6-4 part 4c: the section tool
# The section panel moves and saves the plane (results.sections.place), its
# options are results.sections.options_set, Copy plane here / Sweep / the
# quick graphics their own routes; Close and the S key open or close the tool
# (workspace.section.set); a Sections row is results.sections.section_set.
# The clip cap rows belong to the Filters panel's OK (item_apply).
SEC = 'results.sections.'
_SEC = 's:su2flow_ui/view/results/workspace/'
_SPANEL = _SEC + 'section_panel.py:SectionPanel:'
_WSP = 'w:results:SectionPanel:section'
PART4C_NAMES = {
    (ITEM, _SEC + 'section_cap.py:<module>:widget:'): ('QCheckBox:_clipCap', 'QComboBox:mode'),
    (SEC + 'section_set', _SEC + 'section_multi.py:SectionsGroup:widget:'): ('QCheckBox:shown',
                                                                            'QRadioButton:edit'),
    (SEC + 'place', _SPANEL): ('shortcut:QKeySequence(seq)',),
    # FF-H1400: the SectionPanel probe lists its widgets (w:results:SectionPanel:section<Name>)
    (SEC + 'place', _WSP): ('Flip', 'PresetX', 'PresetY', 'PresetZ', 'PresetView', 'Slider', 'StepMinus',
                            'StepPlus', 'NormalX', 'NormalY', 'NormalZ', 'OriginX', 'OriginY', 'OriginZ', 'Offset', 'StepSize'), (SEC + 'place', 'w:results:SectionPanel:'): ('qt_spinbox_lineedit',),  # FF-H1400 probe: the origin / normal / offset / step boxes (results.sections.place)
    (SEC + 'options_set', _WSP): ('RescaleOnRelease', 'AxisLock', 'LengthUnit', 'Lock', 'More'),
    (SEC + 'copy', _WSP): ('CopyPlane',),
    (SEC + 'sweep', _WSP): ('Sweep', 'SweepExport', 'SweepSteps'),
    (SEC + 'quick_graphic', _WSP): ('QuickContour', 'QuickVectors', 'QuickStreamlines'),
    # FF-H1400 (CW2): sectionClose is not claimed: like every Close button it is client_only in control_coverage (it unchecks the section action, the routed control)
    ('workspace.section.set', _SEC + 'section_tool.py:SectionToolController:'): ('shortcut:S',),
}
PART4C = {prefix + n: route for (route, prefix), names in PART4C_NAMES.items() for n in names}


def _part4c(put):
    for control, route in PART4C.items():
        put(control, route)


PARTS = (_part1, _part2, _part4, _part3a, _part3b, _part4a, _part4b, _part4c)


def _build():
    covers, not_covered = {}, {}

    def put(control, route):
        if isinstance(route, tuple):
            not_covered[control] = route[1]
        else:
            covers.setdefault(route, []).append(control)

    for part in PARTS:
        part(put)
    return covers, not_covered


COVERS, NOT_COVERED = _build()

__all__ = ['COVERS', 'NOT_COVERED']
from .coverage_vf3 import apply as _vf3; _vf3(COVERS, NOT_COVERED)  # noqa: E402,E702 VF3 (V-010/V-011)


# FF-0426 (D-WIRE): the Restore menu's "No saved views" entry is the menu's state
# text; results.scenes.state now reads the same list ('restore': entries,
# nothing_saved, placeholder), so the entry is claimed by that query.
_NO_SAVED_VIEWS = _SS + 'scenes_page.py:ScenesPage:action:No saved views'
NOT_COVERED.pop(_NO_SAVED_VIEWS, None)
COVERS.setdefault(SC + 'state', [])
if _NO_SAVED_VIEWS not in COVERS[SC + 'state']:
    COVERS[SC + 'state'].append(_NO_SAVED_VIEWS)


# OWNERQ5 D (owner decision 2026-12-04): the SectionPanel Close button stays client_only, declared in
# planning/app_api/CLIENT_ONLY_REVIEWED.csv. It only unchecks the section tool action (the routed control,
# workspace.section.set): nothing is read or stored by the button itself.
NOT_COVERED['w:results:SectionPanel:sectionClose'] = (
    'closes the section panel by unchecking the section tool action (the routed control, '
    'workspace.section.set): nothing is read or stored by the button; owner decision 2026-12-04')


# GW6W-SURF 2026-12-08: the GW.6 regroup gave the filters and pathlines panels a CollapsibleGroup "Advanced" fold
# and the filters panel a QTabWidget. Each is a reviewed client_only view control (planning/app_api/
# CLIENT_ONLY_REVIEWED.csv): it shows or hides part of the panel on screen and holds no case value.
for _cid in ('w:results:FiltersPanel:filtersAdvanced_toggle', 'w:results:GraphicEditor[vectors]:filtersAdvanced_toggle',
             'w:results:PathlinesPanel:pathlinesAdvanced_toggle', 'w:results:UnsteadyTracer:pathlinesAdvanced_toggle'):
    NOT_COVERED[_cid] = ('an open/close toggle (CollapsibleGroup) that shows or hides the Advanced group of the panel '
                         'on screen; holds no case value, its inputs are routed on their own (GW.6 regroup)')
for _cid in ('w:results:FiltersPanel:filtersTabs', 'w:results:FiltersPanel:qt_tabwidget_tabbar',
             'w:results:GraphicEditor[vectors]:filtersTabs'):
    NOT_COVERED[_cid] = ('the tab widget of the filters panel: switches which page is shown on screen; holds no case '
                         'value, the inputs of each page are routed on their own (GW.6 regroup)')
