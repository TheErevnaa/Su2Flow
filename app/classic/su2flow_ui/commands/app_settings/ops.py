# -*- coding: utf-8 -*-
"""Operations of the family ``app_settings`` (work package S5-6 part B).

They read and write the application settings file (AppSettings), never the
project store: no case is needed and none is touched."""
from __future__ import annotations

from ..errors import FieldError, ValidationFailed
from ..operations import Operation, Param
from . import rules

FAMILY = 'app_settings'

QUALITY_SCHEMA = {'type': 'object', 'additionalProperties': False, 'properties': {
    'anti_aliasing': {'type': 'string'}, 'better_transparency': {'type': 'boolean'}, 'gpu': {'type': 'string'}}}


def _refuse(problems):
    raise ValidationFailed(problems[0][2], errors=[FieldError(k, c, t) for k, c, t in problems],
                           field=problems[0][0])


def _values(values):
    if values is None:
        return {}
    if not isinstance(values, dict):
        _refuse([('values', 'wrong_type', 'values must be an object')])
    return values


# --------------------------------------------------------------------------- 3D view quality

def quality_get() -> dict:
    out = rules.viewport_quality()
    out['choices'] = rules.quality_choices()
    return out


def quality_set(values) -> dict:
    values = _values(values)
    problems = rules.quality_problems(values)
    if problems:
        _refuse(problems)
    current = rules.viewport_quality()
    if values.get('gpu', current['gpu']) != current['gpu']:
        _refuse([('gpu', 'not_allowed', 'gpu changes a setting of Windows, so only the user can change it, in '
                                        'Settings > 3D view quality')])
    merged = dict(current, **values)
    return dict(merged, views_updated=rules.apply_viewport_quality(merged))


def operations() -> list:
    return [
        Operation('app_settings.viewport_quality.get', FAMILY, quality_get, (), errors=('validation_failed',), result='object',
                  needs_case=False, result_schema={'type': 'object', 'properties': dict(
                      QUALITY_SCHEMA['properties'], choices={'type': 'object', 'properties': {
                          'anti_aliasing': {'type': 'array', 'items': {'type': 'string'}},
                          'gpu': {'type': 'array', 'items': {'type': 'string'}}}})},
                  description='anti-aliasing, better transparency and graphics processor, with their choices'),
        Operation('app_settings.viewport_quality.set', FAMILY, quality_set,
                  (Param('values', 'object', schema=QUALITY_SCHEMA,
                         description='anti_aliasing, better_transparency; keys not given are kept'),),
                  result='object', needs_case=False, errors=('validation_failed',), writes=True,
                  result_schema={'type': 'object', 'properties': dict(
                      QUALITY_SCHEMA['properties'], views_updated={'type': 'integer'})},
                  description="the dialog's OK: store anti-aliasing and transparency and apply them to the open "
                  '3D views; only the user can change the graphics processor',
                  source='view.main_window.menu.settings.viewport_quality_dialog.ViewportQualityDialog.accept'),
        Operation('app_settings.recent_projects.list', FAMILY, recent_list, (), errors=('validation_failed',), result='object', needs_case=False,
                  result_schema=_RECENT, description='File > Open Recent: the folders, newest first (a folder '
                  'that no longer exists is listed with exists false; the menu shows it disabled)',
                  source='view.main_window.recent_projects.refreshRecentMenu'),
        Operation('app_settings.recent_projects.clear', FAMILY, recent_clear, (), errors=('validation_failed',), result='object',
                  needs_case=False, reads=False, result_schema=_RECENT,
                  writes=True, description='File > Open Recent > Clear list'),
    ]


_RECENT = {'type': 'object', 'required': ['projects'], 'properties': {'projects': {'type': 'array', 'items': {
    'type': 'object', 'required': ['path', 'exists'], 'properties': {
        'path': {'type': 'string'}, 'exists': {'type': 'boolean'}}}}}}


def recent_list() -> dict:
    from . import recent
    return recent.listing()


def recent_clear() -> dict:
    from . import recent
    recent.clearRecentProjects()
    return recent.listing()


# --------------------------------------------------------------------------- #
# FF-0462 (one code path, 2026-11-20): the main window's own settings. Closing
# the window stores its rectangle, whether it was maximised and the Classic
# shell's three splitter sizes; File > Load Mesh stores the folder it opened
# last. The window calls these operations; an API client calls the same ones.
# They write the application settings file only (no case). EOF override; no
# line above moves.
# --------------------------------------------------------------------------- #
_GEOMETRY_KEYS = ('x', 'y', 'width', 'height')
GEOMETRY_SCHEMA = {'type': 'object', 'required': list(_GEOMETRY_KEYS), 'additionalProperties': False,
                   'properties': {'x': {'type': 'integer'}, 'y': {'type': 'integer'},
                                  'width': {'type': 'integer', 'minimum': 1},
                                  'height': {'type': 'integer', 'minimum': 1}}}
LAYOUT_SCHEMA = {'type': 'object', 'additionalProperties': False, 'properties': {
    'geometry': GEOMETRY_SCHEMA, 'maximized': {'type': 'boolean'},
    'shell_splitter_sizes': {'type': 'array', 'minItems': 3, 'maxItems': 3,
                             'items': {'type': 'integer', 'minimum': 1}}}}


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def layout_problems(values: dict) -> list:
    """``[(field, code, text)]``: each says why the value is refused and what to enter."""
    out = []
    unknown = sorted(set(values) - set(LAYOUT_SCHEMA['properties']))
    if unknown:
        out.append(('values', 'unknown_field', f'not a window setting: {unknown}; enter geometry, maximized '
                                                'or shell_splitter_sizes'))
    if 'geometry' in values:
        g = values['geometry']
        if not isinstance(g, dict) or sorted(g) != sorted(_GEOMETRY_KEYS) or not all(_is_int(g[k]) for k in g):
            out.append(('values.geometry', 'wrong_type', 'geometry is {x, y, width, height}: four whole numbers '
                                                          'in screen pixels'))
        elif g['width'] < 1 or g['height'] < 1:
            out.append(('values.geometry', 'out_of_range', 'the window width and height must be at least 1 '
                                                            'pixel; enter the size of the window as it is shown'))
    if 'maximized' in values and not isinstance(values['maximized'], bool):
        out.append(('values.maximized', 'wrong_type', 'maximized is true or false'))
    if 'shell_splitter_sizes' in values:
        s = values['shell_splitter_sizes']
        if not isinstance(s, (list, tuple)) or len(s) != 3 or not all(_is_int(v) for v in s):
            out.append(('values.shell_splitter_sizes', 'wrong_type',
                        "three whole numbers: the widths in pixels of the Classic shell's three panes"))
        elif not all(v > 0 for v in s):
            out.append(('values.shell_splitter_sizes', 'out_of_range',
                        'each pane width must be at least 1 pixel (a collapsed pane is not stored); open the '
                        'pane, then store the sizes'))
    return out


def layout_get() -> dict:
    from su2flow_ui.coredb.app_settings import AppSettings
    r = AppSettings.getLastMainWindowGeometry()
    return {'geometry': {'x': r.x(), 'y': r.y(), 'width': r.width(), 'height': r.height()},
            'maximized': AppSettings.getLastMainWindowMaximized(),
            'shell_splitter_sizes': AppSettings.getShellSplitterSizes()}


def layout_set(values) -> dict:
    values = _values(values)
    problems = layout_problems(values)
    if problems:
        _refuse(problems)
    from su2flow_ui.coredb.app_settings import AppSettings
    if 'geometry' in values:
        from PySide6.QtCore import QRect
        g = values['geometry']
        AppSettings.updateLastMainWindowGeometry(QRect(g['x'], g['y'], g['width'], g['height']))
    if 'maximized' in values:
        AppSettings.setLastMainWindowMaximized(values['maximized'])
    if 'shell_splitter_sizes' in values:
        AppSettings.setShellSplitterSizes([int(v) for v in values['shell_splitter_sizes']])
    return layout_get()


def recent_mesh_directory_get() -> dict:
    from su2flow_ui.coredb.app_settings import AppSettings
    return {'path': str(AppSettings.getRecentMeshDirectory())}


def recent_mesh_directory_set(path) -> dict:
    if not isinstance(path, str) or not path.strip():
        _refuse([('path', 'empty', 'enter the folder or mesh file File > Load Mesh opened last; the next '
                                   'file dialog starts there')])
    from su2flow_ui.coredb.app_settings import AppSettings
    AppSettings.updateRecentMeshDirectory(path)
    return recent_mesh_directory_get()


_LAYOUT_RESULT = {'type': 'object', 'required': ['geometry', 'maximized', 'shell_splitter_sizes'], 'properties': {
    'geometry': GEOMETRY_SCHEMA, 'maximized': {'type': 'boolean'},
    'shell_splitter_sizes': {'type': 'array', 'items': {'type': 'integer'}}}}
_RECENT_MESH = {'type': 'object', 'required': ['path'], 'properties': {'path': {'type': 'string'}}}

_operations_local_ff0462 = operations


def operations() -> list:
    return _operations_local_ff0462() + [
        Operation('app_settings.main_window_layout.get', FAMILY, layout_get, (), errors=('validation_failed',),
                  result='object', needs_case=False, result_schema=_LAYOUT_RESULT,
                  description="the main window's stored rectangle, maximised state and Classic shell splitter "
                              'sizes (what the next start opens with)',
                  source='coredb.app_settings.AppSettings.getLastMainWindowGeometry'),
        Operation('app_settings.main_window_layout.set', FAMILY, layout_set,
                  (Param('values', 'object', schema=LAYOUT_SCHEMA,
                         description='geometry {x, y, width, height}, maximized, shell_splitter_sizes [3]; keys '
                                     'not given keep their stored value'),),
                  result='object', needs_case=False, reads=False, writes=True, result_schema=_LAYOUT_RESULT,
                  errors=('validation_failed',),
                  description="store the main window's rectangle, maximised state and Classic shell splitter "
                              'sizes, as closing the window does (the next start opens with them)',
                  source='view.main_window.main_window.MainWindow._asyncCloseSteps'),
        Operation('app_settings.recent_mesh_directory.get', FAMILY, recent_mesh_directory_get, (),
                  errors=('validation_failed',), result='object', needs_case=False, result_schema=_RECENT_MESH,
                  description='where the File > Load Mesh file dialogs start (the folder or file opened last)',
                  source='coredb.app_settings.AppSettings.getRecentMeshDirectory'),
        Operation('app_settings.recent_mesh_directory.set', FAMILY, recent_mesh_directory_set,
                  (Param('path', 'string', description='the folder or mesh file File > Load Mesh opened last'),),
                  result='object', needs_case=False, reads=False, writes=True, result_schema=_RECENT_MESH,
                  errors=('validation_failed',),
                  description='store where the next File > Load Mesh file dialog starts, as choosing a mesh '
                              'folder or file does',
                  source='view.main_window.main_window.MainWindow._meshFileSelected'),
    ]
