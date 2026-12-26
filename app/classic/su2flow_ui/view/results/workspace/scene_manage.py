#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""P4 SCN-04: rename and duplicate a saved scene.

Pure helpers over ``ResultsWorkspaceStateManager`` (the same store the
Scenes page and the results tree read), plus the two card buttons the Scenes
page adds to every saved-scene card.
"""
import json
import logging
from types import SimpleNamespace

from su2flow_ui.commands.results_graphics import client as _gclient   # results.scenes.*

from PySide6.QtWidgets import QInputDialog, QMessageBox, QPushButton

from su2flow_ui.base.graphic.scene_model import ResultsWorkspaceStateManager, Scene

logger = logging.getLogger(__name__)


def sceneNames(manager=ResultsWorkspaceStateManager) -> set:
    try:
        return {s.name for s in manager.scenes()}
    except Exception:
        return set()


def uniqueName(base: str, taken: set) -> str:
    """``base`` if free, else ``base (2)``, ``base (3)`` ..."""
    base = base.strip()
    if base not in taken:
        return base
    n = 2
    while f'{base} ({n})' in taken:
        n += 1
    return f'{base} ({n})'


def renameScene(scene: Scene, newName: str, manager=ResultsWorkspaceStateManager) -> str:
    """Rename in place and persist; refuses an empty name or one another
    scene already has (``ValueError``)."""
    newName = (newName or '').strip()
    if not newName:
        raise ValueError('A scene needs a name.')
    if newName == scene.name:
        return newName
    others = {s.name for s in manager.scenes() if s.uuid != scene.uuid}
    if newName in others:
        raise ValueError(f'A scene called "{newName}" already exists.')
    # results.scenes.rename: the stored scene renamed, then this one
    _gclient.scene_rename(scene, newName)
    return newName


def duplicateScene(scene: Scene, manager=ResultsWorkspaceStateManager) -> Scene:
    """A new scene with a new uuid, the same members, camera and look, and the
    name ``<name> copy`` (made unique)."""
    # results.scenes.duplicate: a new uuid, the same members, camera and look,
    # the name made unique with the rule of uniqueName below
    out = _gclient.scene_duplicate(scene)
    for twin in manager.scenes():
        if str(twin.uuid) == out['scene']:
            return twin


# ---------------------------------------------------------------------- #
# Saving: one way for the menu, the toolbar, the tree and the Scenes page
def nextName(base: str, taken) -> str:
    """``base-1``, or the next number that is free."""
    n = 1
    while f'{base}-{n}' in taken:
        n += 1
    return f'{base}-{n}'


def _pageOf(workspace):
    """What the capture functions of the Scenes page read, also when that page was never opened."""
    return SimpleNamespace(_workspace=workspace, _quietView=lambda: workspace._viewport.currentView())


def _askName(workspace, scenes):
    """(name, the scene it replaces or None), or None when the user stops."""
    text = nextName('scene', {s.name for s in scenes})
    title = workspace.tr('Save Scene')
    while True:
        name, ok = QInputDialog.getText(workspace, title, workspace.tr('Scene name:'), text=text)
        name = name.strip()
        if not ok or not name:
            return None
        old = next((s for s in scenes if s.name == name), None)
        if old is None or QMessageBox.question(
                workspace, title, workspace.tr('A scene called "{0}" already exists. Replace it?').format(name)) \
                == QMessageBox.StandardButton.Yes:
            return name, old
        text = name


def saveView(workspace):
    """Save the view as a scene with its graphics, camera and look, in one step of Undo."""
    from su2flow_ui.view.results.workspace.scenes_page import ScenesPage, ScenesPageProvider
    uids = workspace._activeGraphicUidsOrWarn()
    if not uids:
        return None
    answer = _askName(workspace, ResultsWorkspaceStateManager.scenes())
    if answer is None:
        return None
    name, old = answer
    page = _pageOf(workspace)
    try:
        workspace._viewport.serializeCamera()       # a camera that cannot be read stops here and says why
        scene = Scene.new(name, uids)
        if old is not None:
            scene.uuid = old.uuid
        ScenesPage._captureInto(page, scene, uids)
        _gclient.scene_update(scene)
    except Exception as exc:
        logger.exception('workspace: failed to save scene')
        QMessageBox.warning(workspace, workspace.tr('Save Scene'), str(exc))
        return None
    ScenesPage._storeSceneThumb(page, scene)
    workspace._populate()
    for shown in ScenesPageProvider.pages():
        if shown._workspace is workspace:
            shown.refresh()
    return scene


# ---------------------------------------------------------------------- #
# Saved views: named views of a graphic and display states
def renamedView(views: dict, old: str, new: str) -> dict:
    """``views`` with ``old`` called ``new``, in the same order. A blank or used name is a ``ValueError``."""
    new = (new or '').strip()
    if old not in views:
        raise ValueError(f'There is no view called "{old}".')
    if not new:
        raise ValueError('A view needs a name.')
    if new != old and new in views:
        raise ValueError(f'A view called "{new}" already exists.')
    return {new if name == old else name: camera for name, camera in views.items()}


def writeViews(page, views: dict) -> None:
    graphic = page._workspace._viewport.currentView()._graphic
    graphic.renderOptions['views.named'] = json.dumps(views)
    _gclient.save(graphic)
    page.refresh()


def deleteView(page, name: str) -> None:
    if page._workspace._confirmDelete(page.tr('Delete view'), name):
        writeViews(page, {k: v for k, v in page._namedViews().items() if k != name})


def addViewRename(page, row, objectName: str, kind: str, key: str, payload) -> None:
    """Rename... on the card of a named view or a display state."""
    button = QPushButton(page.tr('Rename…'))
    button.setObjectName(f'{objectName}.rename')
    button.clicked.connect(lambda: promptRenameView(page, kind, key, payload))
    row.addWidget(button)


def promptRenameView(page, kind: str, key: str, payload) -> bool:
    old = payload.name if kind == 'state' else key
    title = page.tr('Rename View')
    name, ok = QInputDialog.getText(page, title, page.tr('View name:'), text=old)
    if not ok:
        return False
    try:
        if kind == 'state':
            _gclient.display_state_rename(payload, name)
        else:
            writeViews(page, renamedView(page._namedViews(), key, name))
    except ValueError as exc:
        QMessageBox.warning(page, title, str(exc))
        return False
    _afterChange(page)
    return True


# ---------------------------------------------------------------------- #
# Scenes page wiring
def addSceneCardButtons(page, row, name: str, scene: Scene) -> None:
    """Rename… and Duplicate on a saved-scene card."""
    for suffix, text, slot in (
            ('rename', page.tr('Rename…'), lambda: promptRename(page, scene)),
            ('duplicate', page.tr('Duplicate'), lambda: duplicateFromPage(page, scene))):
        button = QPushButton(text)
        button.setObjectName(f'{name}.{suffix}')
        button.clicked.connect(slot)
        row.addWidget(button)


def _afterChange(page):
    populate = getattr(page._workspace, '_populate', None)
    if callable(populate):
        try:
            populate()          # the results tree lists scenes by name
        except Exception:
            logger.debug('scene_manage: tree not repopulated', exc_info=True)
    page.refresh()


def promptRename(page, scene: Scene) -> bool:
    name, ok = QInputDialog.getText(page, page.tr('Rename Scene'),
                                    page.tr('Scene name:'), text=scene.name)
    if not ok:
        return False
    try:
        renameScene(scene, name)
    except ValueError as exc:
        QMessageBox.warning(page, page.tr('Rename Scene'), str(exc))
        return False
    _afterChange(page)
    return True


def duplicateFromPage(page, scene: Scene):
    try:
        twin = duplicateScene(scene)
    except Exception as exc:
        logger.exception('scene_manage: duplicate failed')
        QMessageBox.warning(page, page.tr('Duplicate Scene'), str(exc))
        return None
    _afterChange(page)
    return twin
