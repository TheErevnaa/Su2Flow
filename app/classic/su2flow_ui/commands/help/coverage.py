# -*- coding: utf-8 -*-
"""Control coverage of the Help menu and its dialogs (work package S5-6 part B; control
ids of planning/app_api/control_coverage.json)."""
_M = 'w:auto:'
_UI = 's:su2flow_ui/view/main_window/main_window.ui:MainWindow:action:'
_ML = _M + 'MaterialLibraryAttributionDialog:'

COVERS = {
    'help.licenses': [
        _M + 'AboutDialog:thirdPartySoftwares',
    ],
    'help.material_library_attribution': [
        _M + 'AboutDialog:materialLibraryAttribution',
        # the dialog's tabs show one file each; the operation gives every file's text
        _ML + '<unnamed QTabWidget #0>', _ML + 'qt_tabwidget_tabbar',
        _ML + 'materialLibraryFile_coolprop_LICENSE.txt', _ML + 'materialLibraryFile_ht_LICENSE.txt',
        _ML + 'materialLibraryFile_nasa_cea_LICENSE.txt', _ML + 'materialLibraryFile_nasa_cea_NOTICE.txt',
    ],
    # Help > About shows the name, version and build: app.state gives version, build and commit
    'app.state': [
        _UI + 'actionAbout', 'r:menu/menuHelp/actionAbout#0',
    ],
}

NOT_COVERED = {
    's:su2flow_ui/view/main_window/menu/help/license_dialog.ui:LicenseDialog:widget:QPushButton:close':
        'closes the third-party software dialog: view-only',
    _UI + 'actionTutorials': (
        'does nothing: MainWindow._openTutorials is an empty slot ("Tutorial link disabled until SU2Flow '
        'documentation is available", main_window.py:1344-1346); offer only what works'),
    'r:menu/menuHelp/actionTutorials#0': 'the same Help > Tutorials action, reached through the menu: does nothing',
}

FILES = {
    'main_window/menu/help/about_dialog.py', 'main_window/menu/help/license_dialog.py',
    'main_window/menu/help/material_library_attribution_dialog.py',
    'main_window/menu/help/capability_matrix_dialog.py',
}
