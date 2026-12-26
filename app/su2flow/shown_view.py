"""The graphics and surfaces on the Results view and its camera, kept in the project and shown again on opening.

A display note beside the SU2 data of the project file. It never counts as an unsaved change and an
older project simply has none."""
import json

import h5py
from PySide6.QtCore import QTimer

ATTRIBUTE = 'su2flow_view'


def page_of(window):
    holder = getattr(window, '_visualResultsPage', None)
    page = getattr(holder, 'widget', None)
    return page if hasattr(page, '_shownObjects') else None


def capture(window):
    """What is on the view now. Before the Results page was opened, what the project already had."""
    page = page_of(window)
    pending = getattr(window, 'su2_last_view', None)
    if page is None or pending:
        return pending
    view = dict(graphics=[str(uid) for uid in page._viewport.activeGraphicUids()],
                surfaces=sorted(page._shownObjects._wanted),
                camera=page._viewport.serializeCamera())
    return view if view['graphics'] or view['surfaces'] or view['camera'] else None


def write(target, view):
    if view:
        with h5py.File(target, 'a') as db:
            db.attrs[ATTRIBUTE] = json.dumps(view)


def read(path):
    """None for a project without the note or with one that cannot be read."""
    try:
        with h5py.File(path, 'r') as db:
            view = json.loads(db.attrs[ATTRIBUTE])
        return view if isinstance(view, dict) else None
    except (OSError, KeyError, ValueError, TypeError):
        return None


def show(window, page):
    from .desktop_series import times
    view, window.su2_last_view = window.su2_last_view, None
    if not view:
        return
    from uuid import UUID
    time = times(window)['selected']
    for text in view.get('graphics') or ():
        graphic = page._resolveGraphic(UUID(text))
        if graphic is not None:
            page._startTask(_add(page, graphic, view.get('camera'), time))
    for key in view.get('surfaces') or ():
        page._shownObjects.drawSurface(key)
    if view.get('camera'):
        page._viewport.restoreCamera(view['camera'])


async def _add(page, graphic, camera, time=None):
    if time is not None:            # a graphic is read at the last time; the project was saved at this one
        graphic.time = time
    await graphic.updatePolyMesh()
    page._viewport.addGraphic(graphic)
    if camera:                      # binding a first graphic frames it; the saved view comes after
        page._viewport.restoreCamera(camera)


def restore(window, view, later=QTimer.singleShot):
    """Keep ``view`` until the Results page exists, then show it in the background."""
    window.su2_last_view = view

    def attempt(left=600):
        if not getattr(window, 'su2_last_view', None):
            return
        page = page_of(window)
        if page is not None and not getattr(window, 'su2_transform_busy', False):
            show(window, page)
        elif left:
            later(500, lambda: attempt(left-1))
    if view:
        later(0, attempt)
