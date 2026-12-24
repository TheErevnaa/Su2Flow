# -*- coding: utf-8 -*-
"""Control coverage of the Settings menu's dialogs (work package S5-6 part B; control
ids of planning/app_api/control_coverage.json)."""
_M = 'w:auto:'
_S = 's:su2flow_ui/view/main_window/'
_UI = _S + 'main_window.ui:MainWindow:action:'

COVERS = {
    'app_settings.viewport_quality.get': [
        _S + 'main_window.py:MainWindow:action:3D view quality...', _M + 'ViewportQualityDialog:gpu',
    ],
    'app_settings.viewport_quality.set': [
        _M + 'ViewportQualityDialog:antiAliasing',
        _M + "ViewportQualityDialog:<unnamed QPushButton 'OK'>",
    ],
}
