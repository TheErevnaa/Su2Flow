# -*- coding: utf-8 -*-
"""Control coverage of the main window's own controls (work package S5-6 part B3;
control ids of planning/app_api/control_coverage.json): the File menu and its
shortcuts and pickers, the Load Mesh and Mesh menus, Parallel > Environment,
View > Terminal, Help > Privacy Settings, Settings > Theme, the Outline and its
filter, File > Open Recent."""
_UI = 's:su2flow_ui/view/main_window/main_window.ui:MainWindow:action:'
_PY = 's:su2flow_ui/view/main_window/main_window.py:MainWindow:'
_F = 'r:menu/menuFile/'
_LM = _F + 'menuLoadMesh/'
_M = 'r:menu/menuMesh/'


def _sc(key):
    return [_PY + 'shortcut:' + key, 'r:shortcut//' + key + '#0']


_SETUP = ('GENERAL', 'MODELS', 'MATERIALS', 'CELL_ZONE_CONDITIONS', 'BOUNDARY_CONDITIONS', 'MULTI_REGION_COUPLING',
          'DYNAMIC_MESH', 'REFERENCE_VALUES')
_SOLUTION = ('NUMERICAL_CONDITIONS', 'MONITORS', 'FUNCTION_OBJECTS', 'EXPRESSIONS', 'INITIALIZATION',
             'RUN_CONDITIONS', 'RUN')
_RESULTS = ('SCAFFOLDS', 'GRAPHICS', 'SCENES', 'IMAGES', 'REPORTS', 'PLOTS', 'DISPLAY_STATES', 'VIEW_SETTINGS',
            'ANIMATIONS')

COVERS = {
    'window.project.new': [_F + 'New Project...#0'] + _sc('Ctrl+N'),
    'window.project.open': [
        _F + 'Open Project...#0', _PY + 'file_picker:Open SU2Flow Project',
        # File > Open Recent: one action per stored folder
        's:su2flow_ui/view/main_window/recent_projects.py:<module>:action:action',
    ] + _sc('Ctrl+O'),
    'window.project.save': [_UI + 'actionSave', _F + 'actionSave#0'] + _sc('Ctrl+S'),
    'window.project.save_as': [_F + 'Copy Project With Results...#0', _PY + 'file_picker:Choose Location for SU2Flow Project']
    + _sc('Ctrl+Shift+S'),
    'window.project.save_copy': [_UI + 'actionSaveAs', _F + 'actionSaveAs#0'],
    'window.project.close': [_UI + 'actionCloseProject', _F + 'actionCloseProject#0'] + _sc('Ctrl+E'),
    'app.quit': [_UI + 'actionExit', _F + 'actionExit#0'] + _sc('Ctrl+Q'),
    'mesh.import.run': [_PY + 'file_picker:Select Mesh Directory', _PY + 'file_picker:Select Mesh Directory#2'],
    'mesh.info.get': [_UI + 'actionMeshInfo', _M + 'actionMeshInfo#0'],
    'mesh.transform.apply': [_UI + 'actionMeshScale', _M + 'actionMeshScale#0', _UI + 'actionMeshTranslate',
                             _M + 'actionMeshTranslate#0', _UI + 'actionMeshRotate', _M + 'actionMeshRotate#0'],
    'parallel.environment.set': [_UI + 'actionParallelEnvironment', 'r:menu/menuParallel/actionParallelEnvironment#0']
    + _sc('Ctrl+P'),
    'window.terminal.open': [_UI + 'actionTerminal', 'r:menu/menuView/actionTerminal#0'],
    # Settings > Theme: Follow System / Light / Dark (one QAction per theme)
    'window.theme.set': [_PY + 'action:action'],
    'window.page.open': [_PY.replace('main_window.py', 'main_window.ui') + 'widget:QTreeWidget:navigatorView']
    + ['r:outline/Setup/MENU_SETUP_' + p + '#0' for p in _SETUP]
    + ['r:outline/Solution/MENU_SOLUTION_' + p + '#0' for p in _SOLUTION]
    + ['r:outline/Results/MENU_RESULTS_' + p + '#0' for p in _RESULTS],
    'window.outline.filter': [_PY + 'widget:QLineEdit:_navigatorFilter'],
}

NOT_COVERED = {}

FILES = {'main_window/main_window.py', 'main_window/recent_projects.py'}

# G1R (gate 1 burn-down): Settings > Theme as rebuilt at module level
# (_setupThemeMenuRouted): each theme QAction's _themeChosen runs window.theme.set,
# the same operation as the MainWindow-level action above.
COVERS['window.theme.set'] = COVERS['window.theme.set'] + [
    's:su2flow_ui/view/main_window/main_window.py:<module>:action:action']


# T6-B (2026-11-21): Settings > Local API... (S5-6, main_window.py tail) only opens the Local API dialog, whose
# one control is the on/off switch the owner kept for people only (FF-0290, 2026-11-20): an API client must
# not reach the switch that cuts off its own connection, so no operation opens it either.
NOT_COVERED['s:su2flow_ui/view/main_window/main_window.py:<module>:action:Local API, on at every start…'] = (
    'person only (FF-0290, owner 2026-11-20): opens the Local API dialog and holds no value; the dialog has one '
    'control, the person-only on/off switch, which no operation exposes')


# The CPU and RAM meters (2026-12-19): View > Show resource usage (view/main_window/resource_meters.py) is
# ticked by window.resource_usage (shown=true/false), which also reads the meters.
COVERS['window.resource_usage'] = ['s:su2flow_ui/view/main_window/resource_meters.py:<module>:action:Show resource usage']
FILES = FILES | {'main_window/resource_meters.py'}


# Show the steps a connected program makes (2026-12-20): View > Show steps made by a connected program
# (view/main_window/show_steps/menu.py, a submenu of holds: Off, 0.25-10 s) is set and read by window.show_steps.
COVERS['window.show_steps'] = ['s:su2flow_ui/view/main_window/show_steps/menu.py:<module>:action:' + _label
                               for _label in ('Off', '0.25 s', '0.5 s', '1 s', '2 s', '3 s', '5 s', '10 s')]
FILES = FILES | {'main_window/show_steps/menu.py'}
