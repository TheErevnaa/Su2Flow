# -*- coding: utf-8 -*-
"""Where the three material sources live.

* shipped library: ``resources/material_library/`` (read-only), resolved
  through ``resources/resource.py`` like every other bundled resource;
* user library: ``<settings home>/material_library_user/``, where the settings
  home is the same directory that holds ``materials.yaml``
  (``AppSettings.settingsPath()``, normally ``~/.SU2Flow``);
* FoamFlow classic: the user's ``materials.yaml`` copy when AppSettings has
  been set up, else the bundled ``resources/materials.yaml``.

Nothing here imports Qt or ``su2flow_ui.coredb``: AppSettings is only consulted
if some other code has already imported and set it up, which is exactly the
case in which it knows a better home than ``Path.home()/.SU2Flow``. Tests
isolate ``Path.home()`` (tests/_settings_isolation.py), so the fallback is
isolated too.
"""
from __future__ import annotations

import sys
from pathlib import Path

from resources import resource

SHIPPED_DIRNAME = 'material_library'
USER_DIRNAME = 'material_library_user'
SETTINGS_DIRNAME = '.SU2Flow'
CLASSIC_FILE_NAME = 'materials.yaml'


def _app_settings():
    module = sys.modules.get('su2flow_ui.coredb.app_settings')
    return getattr(module, 'AppSettings', None) if module is not None else None


def shipped_library_path() -> Path:
    return resource.file(SHIPPED_DIRNAME)


def settings_home() -> Path:
    settings = _app_settings()
    path = getattr(settings, '_settingsPath', None) if settings is not None else None
    if path:
        return Path(path)
    return Path.home() / SETTINGS_DIRNAME


def user_library_path() -> Path:
    return settings_home() / USER_DIRNAME


def classic_materials_path() -> Path:
    settings = _app_settings()
    path = getattr(settings, '_materialsDBFile', None) if settings is not None else None
    if path and Path(path).is_file():
        return Path(path)
    return resource.file(CLASSIC_FILE_NAME)
