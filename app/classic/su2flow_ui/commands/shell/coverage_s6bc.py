# -*- coding: utf-8 -*-
"""S6Bc: which operation each real control of work package S6-9 reaches
(planning/app_api/control_coverage.json; the ``r:`` route rows of the
rendering canvas, its dialogs, the Results toolbar and tree, the time
toolbar, the docks, the navigator, the status bar and the Theme menu, whose
source file is empty in the surface or is widgets/rendering/rendering_widget.py,
su2flow_ui/base/render/animation.py or theme_manager.py).

A row is claimed (COVERS) only by an operation its slot calls when a project
is open: a dialog's OK and the dialog itself by the operation OK runs; each
field of that dialog by the same operation (OK carries its value); a panel
field of the Results editor by the operation its change slot runs. A control
that does something but whose slot does not call an operation yet is listed
in WITHOUT_ROUTE (with the operation that does the same by value, its slot and
why); it is neither claimed nor in NOT_COVERED. Kept in NOT_COVERED only what
does nothing (Cancel, a table's header and its corner button: they select,
they hold no value; a static caption) and the readouts that call nothing, each
with the operation that reads the value it shows.
"""
from __future__ import annotations

_D = 'r:dialog:'
_CANCEL = 'closes the dialog and keeps nothing: does nothing to the graphic, the view or the store'
_HEADER = ('a table header (or its corner select-all button): selects rows or columns of the table, holds no '
           'value and runs nothing')


def _dialog(name, fields):
    return [f'{_D}{name}//<dialog>#0', f'{_D}{name}//OK#0'] + [f'{_D}{name}/{f}#0' if '/' in f else f'{_D}{name}//{f}#0' for f in fields]  # GW.7 rc: 'group/leaf' = in a GW.6 group box


_RV = 'r:renderingView/frame/'
_MESH = 'r:dock:regionC.mesh/dockWidgetScrollArea/resultsCanvas/frame/'
_TB = 'r:resultsToolbar//'
_SPLIT = 'r:resultsToolbar/resultsCategorySplitter/'
_TIME = 'r:timeToolbar//'


def _split(*names):
    return [f'{_SPLIT}{n}#0' for n in names]


COVERS = {
    # -- dialogs of the Results canvas: OK stores the dialog's values on the graphic through the graphics
    #    client (scene_tools.editAnnotations, RepeatsDialog.applyRepeats, GraphicView.applyViewportState,
    #    -> commands.results_graphics.client.save)
    'results.graphic_edit.save': [
        *_dialog('AnnotationsDialog', ('annotationsTextGroup/QTableWidget', 'annotationsLogoGroup/annotationsLogoRow/annotationLogoBrowse', 'annotationsLogoGroup/corner', 'annotationsTextGroup/annotationsTextButtons/initAdd', 'annotationsTextGroup/annotationsTextButtons/initRemove',
                                       'annotationsLogoGroup/annotationsLogoRow/logo', 'annotationsLogoGroup/ruler')),
        *_dialog('RepeatsDialog', ('angle', 'axis', 'count', 'mirrorNormal', 'mirrorOn', 'mirrorOrigin')),
        *_dialog('ViewportsDialog', ('QTableWidget', 'layout', 'linked')),
    ],
    # -- dialogs whose OK runs an operation (scene_tools.py tail): Camera Animation's OK plays the selected
    #    views in the list's order (Up / Down order them) with its duration and fps, which the operation
    #    stores; Screenshot's OK saves the canvas picture; the Record dialog's OK starts the recording
    'results.graphic_view.camera_animation': _dialog(
        'CameraAnimationDialog', ('cameraPlaybackGroup/cameraAnimationFps', 'cameraPlaybackGroup/duration', 'cameraKeyViewsGroup/initDown', 'cameraKeyViewsGroup/initUp', 'cameraKeyViewsGroup/list')),
    'viewport.snapshot': _dialog('ScreenshotDialog', (
        'screenshotSizeGroup/dpi', 'screenshotSizeGroup/samples', 'screenshotContentGroup/screenshotAnnotations', 'screenshotFileGroup/screenshotPathRow/screenshotBrowse', 'screenshotFileGroup/screenshotFormat', 'screenshotContentGroup/screenshotLegend',
        'screenshotFileGroup/screenshotPathRow/screenshotPath', 'screenshotFileGroup/screenshotQuality', 'screenshotSizeGroup/screenshotScale', 'screenshotContentGroup/screenshotBackgroundRow/transparent', 'screenshotContentGroup/screenshotBackgroundRow/whitePaper')),
    'results.graphic_view.video_record': _dialog('VideoSettingsDialog', (
        'videoFileGroup/bitrate', 'videoRangeGroup/end', 'videoFileGroup/loop', 'videoRenderGroup/offscreen', 'videoRangeGroup/range', 'videoRangeGroup/start', 'videoContentGroup/videoAnnotations', 'videoFileGroup/videoPathRow/videoBrowse',
        'videoFileGroup/videoFormat', 'videoRangeGroup/videoFps', 'videoContentGroup/videoLegend', 'videoFileGroup/videoPathRow/videoPath', 'videoFileGroup/videoQuality', 'videoRenderGroup/videoScale')),
    # -- the display list of the 3D view: its tree's selection (graphic_view.py tail)
    'results.graphic_view.items_select': [p + 'view/DisplayControlPanel/treeWidget#0' for p in (_RV, _MESH)],
    # -- the time toolbar (time_toolbar.py tail): the step buttons and the slider; loop, follow latest, fps
    'results.graphic_view.time_step': [_TIME + n for n in ('initB#0', 'initB#1', 'initB#3', 'initB#4',
                                                         'latestButton#0', 'QSlider#0')],
    'results.graphic_view.playback_set': [_TIME + n for n in ('loop#0', 'followLatest#0', 'fps#0')],
    # -- the window (main_window.py, navigator_view.py tails): Theme, the Outline's filter and its page click
    'window.theme.set': ['r:menu/menuSetting/Theme/' + n + '#0' for n in ('Dark', 'Light', 'Follow System')],
    'window.outline.filter': ['r:navigator//navigatorFilter#0', 'r:navigator/navigatorFilter/QToolButton#0'],
    'window.page.open': ['r:navigator//navigatorView#0'],
    # -- the Results toolbar and its object tree (results_workspace_page window slots, results_tree)
    'workspace.surface.new': [_TB + 'addSurfaceButton#0'],
    'workspace.graphic.new': [_TB + 'newGraphicButton#0'],
    'workspace.object.open': [_TB + 'plotButton#0', _TB + 'reportButton#0', _SPLIT + 'ResultsTree#0'],
    'workspace.tree.eye.click': [_SPLIT + 'ResultsTree#0'],
    'workspace.tree.new': [_SPLIT + 'ResultsTree#0'],
    # -- the graphic's property panel (GraphicsObjectPanel field slots -> the workspace operation)
    'workspace.graphic.contour.set': _split(
        'colormap', 'contourMode', 'explicitLevels', 'legendFormat', 'legendLabels', 'legendOrientation',
        'legendTitle', 'levels', 'rangeMax', 'rangeMin'),
    'workspace.graphic.pathline.set': _split(
        'direction', 'lineStyle', 'lineWidth', 'maxLength', 'maxSteps', 'pathArrowSpacing', 'pathPattern',
        'stepSize', 'tolerance'),
    'workspace.graphic.vector.set': _split(
        'vectorClampMax', 'vectorClampMin', 'vectorColorBy', 'vectorMax', 'vectorSampling', 'vectorScale',
        'vectorStride', 'vectorStyle'),
    # -- the Console's Line Wrap (console_dock: the console operation)
    'console.wrap.set': ['r:dock:regionC.console/dockWidgetScrollArea/lineWrap#0'],
}

#: S6-9 controls claimed by the widget layer's family (su2flow_ui/commands/widgets, WID): the canvas
#: buttons (viewport operations) and the residual charts (widgets.chart.*)
ROUTED_BY_WIDGETS = tuple(
    [_RV + 'widget/' + n + '#0' for n in ('alignAxis', 'axis', 'cubeAxis', 'fit', 'perspective', 'rotate')]
    + [f'r:dock:regionC.residuals/dockWidgetScrollArea/WheelPlotWidget#{i}' for i in range(3)])

DISPLAY_ONLY = 'display only; value readable through '
FOLDS_ONLY = ('the overlay\'s collapse handle: it only folds the display-list overlay on screen; it holds no value '
              'and changes nothing in the graphic, the view or the store')


def _display(op, what):
    return f'{DISPLAY_ONLY}{op} ({what})'


#: controls that do something but do not reach an operation yet:
#: control id -> (the operation that does the same by value, its slot, why it has no route)
WITHOUT_ROUTE = {
    'r:statusbar//QLabel#0': (       # FF-H1199: not a readout; it opens a dialog
        'app_settings.solver_environment.set', 'MainWindow._openSolverEnvironmentDialog',
        'the solver label: a click opens the Solver Environment dialog (the slot of Settings > Solver '
        'Environment); opening the dialog runs no operation, its OK runs app_settings.solver_environment.set'),
}

NOT_COVERED = {
    **{f'{_D}{d}//Cancel#0': _CANCEL for d in ('AnnotationsDialog', 'CameraAnimationDialog', 'RepeatsDialog',
                                               'ScreenshotDialog', 'VideoSettingsDialog', 'ViewportsDialog')},
    **{f'{_D}{d}/{g}/{h}#{i}': _HEADER for d, g in (('AnnotationsDialog', 'annotationsTextGroup'), ('ViewportsDialog', '')) for h, i in
       (('QHeaderView', 0), ('QHeaderView', 1), ('QAbstractButton', 0))},
    _RV + 'view/DisplayControlPanel/treeWidget/QHeaderView#0': _HEADER,
    _MESH + 'view/DisplayControlPanel/treeWidget/QHeaderView#0': _HEADER,
    _SPLIT + 'QHeaderView#0': _HEADER,
    'r:navigator/navigatorView/QHeaderView#0': _HEADER,
    _TIME + 'QLabel#1': 'the static caption "fps" next to the speed box: shows nothing that changes, runs nothing',
    **{p + 'view/AspectRatioLabel#0': FOLDS_ONLY for p in (_RV, _MESH)},
    # -- readouts: they show a value and call nothing; each value is read back through the operation named
    #    (tests/test_app_cmd_s6bc_claims_reach_ops.py, the "t = ..." label in test_app_cmd_s6bc_repoint.py)
    _TB + 'resultsCategoryStatusStrip#0': _display('workspace.page.state', 'its status'),
    **{i: _display('console.text', 'the lines the Console shows; Copy and Select All copy or select that text')
       for i in ('r:ctx.console//Copy\tCtrl+C#0', 'r:ctx.console//Select All\tCtrl+A#0',
                 'r:dock:regionC.console/dockWidgetScrollArea/QPlainTextEdit#0')},
    _TIME + 'QLabel#0': _display('results.graphic_view.playback_set',
                                 'called with no values it changes nothing; its time is the label\'s text'),
    # 'r:statusbar//QLabel#0' (the solver label) is in WITHOUT_ROUTE (FF-H1199): its click opens a dialog. The
    # mode it shows is still app_settings.solver_environment.get's exec_mode (the warm-up state is read by no
    # operation), checked by tests/test_app_cmd_s6bc_claims_reach_ops.py (probe_readouts).
}


def join(covers, not_covered):
    """Merge these claims into a family's ``COVERS`` / ``NOT_COVERED``."""
    for op, ids in COVERS.items():
        have = covers.setdefault(op, [])
        have.extend(i for i in ids if i not in have)
    not_covered.update(NOT_COVERED)


__all__ = ['COVERS', 'DISPLAY_ONLY', 'FOLDS_ONLY', 'NOT_COVERED', 'ROUTED_BY_WIDGETS', 'WITHOUT_ROUTE', 'join']


# FF-0484 (D-SWP-1): the output dock tabs' click runs shell.dock.focus (dock_view.py tail,
# _dockTabClicked). Appended so no register-cited line moves.
COVERS['shell.dock.focus'] = ['r:dockTab//regionC.' + n + '#0' for n in ('console', 'mesh', 'monitor', 'residuals')]

# FF-H1199 (step 4 S5): the solver label's click triggers Settings > Solver Environment itself
# (main_window.py tail, _refreshSolverEnvStatusRoutedToMenu), one path with the menu item, and the dialog
# opens on app_settings.solver_environment.get (settings_solver_environment_dialog.py tail,
# _openOnStoredValues). So the label reaches that operation and is claimed under it here, in the shell's
# coverage (the status bar is a shell control; the menu item is claimed under the same operation in
# app_settings/coverage.py). Appended so no register-cited line moves.
SOLVER_LABEL = 'r:statusbar//QLabel#0'
WITHOUT_ROUTE.pop(SOLVER_LABEL, None)
COVERS.setdefault('app_settings.solver_environment.get', []).append(SOLVER_LABEL)
