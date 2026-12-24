# -*- coding: utf-8 -*-
"""Which operation each real control reaches (planning/app_api/control_coverage.json ids).

Work package S6-6 (viewport_tools.py, viewport_chrome.py,
graphics_viewport_host.py) plus the viewport rows of the shell routes
(ROUTES.json, work package S6-9) that these operations serve: the canvas
toolbar of the Results canvas and the camera / background / mouse-mapping /
screenshot items of the scene menu.
"""
from __future__ import annotations

_S = 's:su2flow_ui/view/'
_VT = _S + 'shell/viewport_tools.py:ViewportTools:'
_VC = _S + 'shell/viewport_chrome.py:'
_HOST = _S + 'results/workspace/graphics_viewport_host.py:GraphicsViewportHost:widget:QPushButton:button'
_TB = 'r:dock:regionC.mesh/dockWidgetScrollArea/resultsCanvas/frame/widget/'
_CTX = 'r:ctx.viewport/'

VIEW_ACTION = _VT + 'action:a'            # every item of the View ▾ menu (one control id)
VIEW_BUTTON = _VT + 'widget:QToolButton:b'
LOG_ACTION = _VT + 'action:Log-scale colour map'
SLOT_BUTTON = _VC + 'ViewportChrome:widget:QToolButton:b'   # the tool slots (select, probe, clip, display, charts)

COVERS = {
    'viewport.state': [VIEW_BUTTON],
    'viewport.camera.look_along': [VIEW_ACTION],
    'viewport.camera.fit': [VIEW_ACTION, _TB + 'fit#0', _CTX + 'Views/Fit#0', 'r:ctx.viewportNoGraphic//Fit#0'],
    'viewport.camera.snap_axis': [VIEW_ACTION, _TB + 'alignAxis#0'],
    'viewport.camera.roll': [_TB + 'rotate#0'],
    'viewport.camera.standard_view': [_CTX + 'Views/%s#0' % k for k in ('+X', '-X', '+Y', '-Y', '+Z', '-Z', 'ISO')],
    'viewport.projection.set': [_TB + 'perspective#0', _CTX + 'Views/Parallel Projection#0'],
    'viewport.axes.set': [_TB + 'axis#0'],
    'viewport.cube_axes.set': [_TB + 'cubeAxis#0'],
    'viewport.ruler.set': [_TB + 'ruler#0'],
    'viewport.rotation_center.set': [_TB + 'rotationCenter#0'],
    # R11.19 r1119-g: the Display list's Setup mesh rows on Results pages (an eye click)
    'viewport.mesh_context.set': [_S + 'results/workspace/display_list.py:_EyeButton:mouse:_EyeButton.mouseReleaseEvent'],
    'viewport.background.colors.set': [_TB + 'frame_2/bg1#0', _TB + 'frame_2/bg2#0'],
    'viewport.background.preset.set': [VIEW_ACTION, _CTX + 'Background/Default#0', _CTX + 'Background/White paper#0'],
    'viewport.colormap.log.set': [LOG_ACTION, _CTX + '/Log-scale Colour Map#0'],
    'viewport.legends.set': [_TB + 'legendButton#0'],
    'viewport.mouse_mapping.set': [_CTX + 'Mouse Mapping/Standard#0', _CTX + 'Mouse Mapping/Left-drag modifiers#0'],
    'viewport.pick_mode.set': [SLOT_BUTTON],
    'viewport.clip.set': [SLOT_BUTTON],
    'viewport.tool.trigger': [SLOT_BUTTON],
    'viewport.snapshot': [_CTX + '/Screenshot...#0', 'r:ctx.viewportNoGraphic//Screenshot...#0'],
    'viewport.named_view.save': [VIEW_ACTION, _CTX + 'Views/Save View...#0'],
    'viewport.named_view.restore': [VIEW_ACTION, _CTX + 'Views/Restore View...#0'],
    'viewport.chrome.pin.set': [_VC + 'ViewportChrome:widget:QToolButton:p'],
    'viewport.host.action': [_HOST],
}

#: real controls of the S6-6 files without a route (none: every one has one)
NOT_COVERED: dict = {}

#: the files of work package S6-6 (their real controls must all be named above)
FILES = ('su2flow_ui/view/shell/viewport_tools.py', 'su2flow_ui/view/shell/viewport_chrome.py',
         'su2flow_ui/view/results/workspace/graphics_viewport_host.py')
