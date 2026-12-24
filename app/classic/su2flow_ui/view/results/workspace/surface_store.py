#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""What the surface editor keeps per surface beside the project (``surface_editor.json``)."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

STORE_NAME = 'surface_editor.json'


class SurfaceEditorStore:
    """JSON file of per-surface editor state.
    ``path`` None keeps it in memory (no project open)."""

    def __init__(self, path: Optional[Path] = None):
        self._path = Path(path) if path is not None else None
        self._data = {'version': 1, 'surfaces': {}}
        if self._path is not None and self._path.is_file():
            try:
                loaded = json.loads(self._path.read_text(encoding='utf-8'))
                if isinstance(loaded, dict):
                    self._data['surfaces'].update(loaded.get('surfaces') or {})
            except (OSError, ValueError):
                logger.warning('surface editor store: %s unreadable; starting empty', self._path)

    @property
    def path(self) -> Optional[Path]:
        return self._path

    def _save(self):
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix('.tmp')
            tmp.write_text(json.dumps(self._data, indent=1, sort_keys=True), encoding='utf-8')
            tmp.replace(self._path)
        except OSError:
            logger.exception('surface editor store: could not write %s', self._path)

    def prefs(self, uuid) -> dict:
        return dict(self._data['surfaces'].get(str(uuid)) or {})

    def setPrefs(self, uuid, prefs: dict):
        self._data['surfaces'][str(uuid)] = dict(prefs)
        self._save()

    def forget(self, uuid):
        self._data['surfaces'].pop(str(uuid), None)
        self._save()


_stores: dict = {}


def store() -> SurfaceEditorStore:
    """The store of the open project (one per project folder), else an in-memory one."""
    path = None
    try:
        from su2flow_ui.coredb.project import Project
        if Project.loaded():
            path = Path(Project.instance().path) / STORE_NAME
    except Exception:
        logger.debug('surface editor store: no project', exc_info=True)
    key = str(path)
    if key not in _stores:
        _stores[key] = SurfaceEditorStore(path)
    return _stores[key]
