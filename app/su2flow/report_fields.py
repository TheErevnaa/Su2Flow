"""The report's title page is kept in the project, and the report is named after the project (A28)."""
import json
from pathlib import Path

import h5py

ATTRIBUTE = 'su2flow_report'
KEYS = ('title', 'author', 'org', 'notes')
UNSAVED = 'Unsaved project'


def _project():
    from su2flow_ui.coredb.project import Project
    return Project.instance() if Project.loaded() else None


def project_name():
    """The name of the open project, None without one."""
    project = _project()
    if project is None:
        return None
    return UNSAVED if project.isTempProject else Path(project.path).stem


def _window():
    from su2flow_ui.app import app
    return getattr(app, 'window', None)


def kept():
    return dict(getattr(_window(), 'su2_report_title', None) or {})


def keep(key, text):
    """A title-page box was typed in: it belongs to the project and is not saved yet."""
    window = _window()
    if window is None or _project() is None:
        return
    window.su2_report_title = dict(kept(), **{key: text})
    database = _project().fileDB()
    database._modifiedAfterSaved = True


def fill(fields):
    for key, text in kept().items():
        if key in KEYS and isinstance(text, str):
            fields[key].setText(text)


def write(target, values):
    if values:
        with h5py.File(target, 'a') as db:
            db.attrs[ATTRIBUTE] = json.dumps(values)


def read(path):
    try:
        with h5py.File(path, 'r') as db:
            values = json.loads(db.attrs[ATTRIBUTE])
        return values if isinstance(values, dict) else {}
    except (OSError, KeyError, ValueError, TypeError):
        return {}
