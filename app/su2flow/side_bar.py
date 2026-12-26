"""The side bar of a graphic follows the surfaces and the eyes."""
from PySide6.QtCore import QTimer


def follow(panel):
    """Fill the surface list of ``panel`` again when a surface is made, renamed or removed."""
    if getattr(panel, '_su2_follows', False):
        return
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB

    def again():
        try:
            ref = getattr(panel, '_ref', None)
            if ref is not None:
                panel._bindSurfaces(ref.payload)        # the ticks are read from the graphic
        except RuntimeError:        # the panel is gone
            pass

    async def changed(_uid):
        QTimer.singleShot(0, again)         # "removing" is told while the surface is still there

    db = ScaffoldsDB()
    for signal in (db.scaffoldAdded, db.scaffoldUpdated, db.removingScaffold):
        signal.asyncConnect(changed, panel)
    panel._su2_follows = True


def shown_count(items) -> int:
    """Surfaces with anything on the screen: the fill, arrows or lines."""
    from su2flow_ui.view.results.graphics import graphic_eye
    return sum(1 for item in items if any(graphic_eye.parts(item)))


def eye_changed(page, graphic):
    """Paint the card of the selected graphic again; its floating panel hides or shows with it."""
    tree, host = getattr(page, '_tree', None), getattr(page, '_propertyHost', None)
    bar = getattr(getattr(host, '_graphicObject', None), '_optionsBar', None)
    if bar is not None:
        bar.eyeChanged(graphic)
    ref = tree.selectedRef() if tree is not None else None
    if ref is not None and host is not None and graphic.uuid in (ref.uid, ref.owner_uid):
        host.showRef(ref)
