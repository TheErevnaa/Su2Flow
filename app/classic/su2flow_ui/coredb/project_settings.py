#!/usr/bin/env python
# -*- coding: utf-8 -*-

from enum import Enum
import logging
from filelock import FileLock

from su2flow_ui.core_utils.atomic_io import dump_yaml_settings, load_yaml_settings
from su2flow_ui.coredb.app_settings import AppSettings


SETTINGS_FILE_NAME = 'case.cfg.yaml'
FORMAT_VERSION = 1
logger = logging.getLogger(__name__)


class ProjectSettingKey(Enum):
    FORMAT_VERSION = 'format_version'
    UUID = 'case_uuid'
    PATH = 'case_full_path'
    JOB_ID = 'job_id'
    JOB_START_TIME = 'job_start_time'
    PROCESS_ID = 'process_id'
    PROCESS_START_TIME = 'process_start_time'


class ProjectSettings:
    def __init__(self):
        self._settingsPath = None
        self._settingsFile = None
        self._settings = {
            ProjectSettingKey.FORMAT_VERSION.value: FORMAT_VERSION,
        }

    @property
    def path(self):
        return self.get(ProjectSettingKey.PATH)

    def get(self, key):
        return self._settings[key.value] if key.value in self._settings else None

    def acquireLock(self, timeout):
        lock = FileLock(self._settingsPath / 'case.lock')
        lock.acquire(timeout=timeout)
        return lock

    def saveAs(self, project):
        self._setPath(project.uuid, True)
        self._set(ProjectSettingKey.UUID, project.uuid)
        self._set(ProjectSettingKey.PATH, str(project.path))
        self._remove(ProjectSettingKey.PROCESS_ID)
        self._remove(ProjectSettingKey.PROCESS_START_TIME)
        self._remove(ProjectSettingKey.JOB_ID)
        self._remove(ProjectSettingKey.JOB_START_TIME)
        self.save()

    def save(self):
        self._set(ProjectSettingKey.FORMAT_VERSION, FORMAT_VERSION)

        # STB-12: atomic write, so a crash mid-write cannot truncate the file.
        dump_yaml_settings(self._settingsFile, self._settings)

    def load(self, uuid_):
        self._setPath(uuid_)

        if self._settingsFile.is_file():
            # STB-12: safe_load; an unreadable file is set aside as .corrupt
            # and treated as missing, so the project gets fresh settings.
            settings = load_yaml_settings(self._settingsFile)
            if settings is not None:
                self._settings = settings
                return True

        return False

    def _setPath(self, uuid_, create=False):
        self._settingsPath = AppSettings.casesPath() / uuid_
        self._settingsFile = self._settingsPath / SETTINGS_FILE_NAME
        if create:
            self._settingsPath.mkdir(exist_ok=True)

    def _set(self, key, value):
        self._settings[key.value] = value

    def _remove(self, key):
        self._settings.pop(key.value, None)
