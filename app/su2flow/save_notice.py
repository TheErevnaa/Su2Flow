"""A line in the status bar when a project was saved or edits were applied. Nothing is written here."""
from datetime import datetime
from functools import wraps
from pathlib import Path


def tell(text, window=None):
    from su2flow_ui.app import app
    show = getattr(getattr(window or app.window, '_statusWidgets', None), 'showToast', None)
    if text and callable(show):
        show(' '.join(str(text).split()), 6000)


def install(cls):
    save = cls._saveProject

    @wraps(save)
    async def saved(window):
        done = await save(window)
        if done:
            from su2flow_ui.coredb.project import Project
            name = Path(Project.instance().path).name if Project.loaded() else 'Project'
            tell(f'{name} saved at {datetime.now():%H:%M:%S}', window)
        return done
    cls._saveProject = saved
