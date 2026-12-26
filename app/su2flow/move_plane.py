"""A graphic on a section plane: a click selects it, "Move this plane" opens Section."""
from PySide6.QtCore import QCoreApplication


def _tr(text):
    return QCoreApplication.translate('MovePlane', text)


def label():
    return _tr('Move this plane')


def plane_of(graphic):
    """The first section plane ``graphic`` is drawn on, else None."""
    from su2flow_ui.base.scaffold.plane_scaffold import PlaneScaffold
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    for uid in (getattr(graphic, 'displayItems', None) or {}):
        if isinstance(ScaffoldsDB().findScaffold(uid), PlaneScaffold):
            return uid
    return None


def selected(page, uid):
    """Say in the status line what the click selected and how to move it."""
    from su2flow_ui.app import app
    graphic = page._resolveGraphic(uid)
    bar = getattr(getattr(app, 'window', None), '_statusWidgets', None)
    if graphic is not None and bar is not None:
        bar.showToast(_tr('{} selected. "Move this plane" moves its plane.').format(graphic.name))


def move(page, uid):
    """Open Section on the plane of the graphic ``uid``."""
    graphic = page._resolveGraphic(uid)
    plane = plane_of(graphic) if graphic is not None else None
    handles = getattr(page, '_pickToSelect', None)
    if plane is not None and handles is not None:
        handles._openHandles(plane)


def move_from(widget, ref):
    """The button of the object panel: the page is above the panel."""
    page = widget
    while page is not None and not hasattr(page, '_pickToSelect'):
        page = page.parentWidget()
    if page is not None and ref is not None:
        move(page, ref.owner_uid)


def add_action(menu, page, uid):
    graphic = page._resolveGraphic(uid)
    if graphic is not None and plane_of(graphic) is not None:
        menu.addAction(label(), lambda: move(page, uid)).setObjectName('results.graphic.movePlane')
