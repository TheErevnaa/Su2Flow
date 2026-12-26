#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A new graphic in a case without a surface: the surface form first, then the graphic on that surface.

``start(page, preset)`` is asked by every entry to a new graphic that is drawn on a surface. It answers False
when nothing has to be done (a surface exists, or the graphic needs none). Otherwise it opens the surface form
the page has, filled in with a suggestion, and keeps the graphic waiting:

* the surface is saved: the graphic opens with exactly that surface;
* the form is closed, another page is opened or the project is closed: the graphic is forgotten, without a word.
"""
from __future__ import annotations

import dataclasses
import logging

from PySide6.QtCore import QCoreApplication, QEvent, QObject
from PySide6.QtWidgets import QLabel, QMessageBox

logger = logging.getLogger(__name__)

NOTE = 'results.surfaceEditor.reason'       # object name of the line above the form
#: preset -> the sentence that says why the form opened
REASONS = {
    'contour': 'A contour is drawn on a surface. Create one, and the contour opens next.',
    'vectors': 'Vectors are drawn on a surface. Create one, and the vectors open next.',
    'pathlines': 'Streamlines start from a surface. Create one, and the streamlines open next.',
    'custom': 'A graphic is drawn on a surface. Create one, and the graphic opens next.',
}
#: velocity is zero on a solid wall, so arrows and streamlines need a cut through the flow
CUTS = ('vectors', 'pathlines')


def _tr(text: str) -> str:
    return QCoreApplication.translate('GuidedSurface', text)


# -------------------------------------------------------------- the suggestion
def isFlat(bounds) -> bool:
    """The case is one sheet: it has no size in one direction."""
    sizes = [bounds[2*i + 1] - bounds[2*i] for i in range(3)]
    return min(sizes) <= 1e-9*max(sizes)


def suggestion(preset: str, bounds, boundaries):
    """(kind, name, fields) of the surface to suggest, or None without a mesh.

    2D: the whole flow area. 3D: the boundary faces, or the middle plane for a graphic that needs a cut."""
    from .quick_graphic import midPlane
    plane = midPlane(bounds)
    if plane is None:
        return None
    flat = isFlat(bounds)
    if not flat and preset not in CUTS and boundaries:
        return 'boundary', 'All_boundaries', {'boundaries': [str(b) for b in boundaries]}
    fields = {f'{part}{axis}': repr(float(value))
              for part, vector in zip(('origin', 'normal'), plane) for axis, value in zip('XYZ', vector)}
    return 'plane', 'Flow_area' if flat else 'Mid_plane', fields


def freeName(name: str, taken) -> str:
    taken = {str(t).casefold() for t in taken}
    found, n = name, 1
    while found.casefold() in taken:
        n += 1
        found = f'{name}_{n}'
    return found


def caseBoundaries() -> list[str]:
    """The ID of every boundary of the case."""
    from su2flow_ui.coredb.coredb_reader import CoreDBReader
    try:
        db = CoreDBReader()
        return [str(row[0]) for region in db.getRegions() for row in db.getBoundaryConditions(region)]
    except Exception:       # noqa: BLE001 - no project open
        logger.debug('guided surface: no boundary list', exc_info=True)
        return []


def suggestedScaffold(preset: str):
    """An unsaved surface that suits a ``preset`` graphic in the open case, with its kind; (None, None) without a mesh."""
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    from .scaffold_actions import newScaffold
    from .surface_geometry import meshBounds
    found = suggestion(preset, meshBounds(), caseBoundaries())
    if found is None:
        return None, None
    kind, name, fields = found
    name = freeName(name, (s.name for s in ScaffoldsDB().getScaffolds().values()))
    return kind, dataclasses.replace(newScaffold(kind), name=name, **fields)


def hasResults() -> bool:
    """There is something to draw: written times, or one steady solution."""
    from su2flow_ui.app import app
    from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
    if WorkflowAPIFacade.instance().get_times():
        return True
    from su2flow.desktop_snapshot_context import standalone
    return bool(standalone(getattr(app, 'window', None)))


# ------------------------------------------------------------------ the step
class Waiting(QObject):
    """The graphic that opens after the surface. It is forgotten when the user goes elsewhere."""

    def __init__(self, page, preset: str):
        super().__init__(page)
        self.page, self.preset = page, preset
        self.category = page.activeCategory()
        self.project = _project()
        self.window = self.note = None
        page.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Hide and not event.spontaneous():      # minimising the window is not leaving
            self.forget()
        return False

    def reason(self) -> str:
        return _tr(REASONS[self.preset])

    def alive(self) -> bool:
        return getattr(self.page, '_waitingGraphic', None) is self

    def forget(self) -> None:
        """Drop the graphic. The form stays usable, without the line that announces the graphic."""
        if not self.alive():
            return
        self.page._waitingGraphic = None
        self.page.removeEventFilter(self)
        try:
            self.note.hide()
        except (AttributeError, RuntimeError):      # the form is closed already
            pass
        self.deleteLater()

    def surfaceSaved(self, scaffold) -> None:
        if not self.alive():
            return
        same = self.project == _project() and self.category is self.page.activeCategory()
        self.forget()
        if same:
            self.page._startTask(_openOn(self.page, self.preset, scaffold.uuid))


def _project():
    from su2flow_ui.app import app
    project = getattr(getattr(app, 'window', None), '_project', None)
    return getattr(project, 'uuid', None) or project


async def _openOn(page, preset: str, uid) -> None:
    page._surfaceForGraphic = uid       # read by quick_graphic.preselectedSurface
    try:
        await page._newGraphic(preset)
    finally:
        page._surfaceForGraphic = None


def _note(text: str) -> QLabel:
    note = QLabel(text)
    note.setObjectName(NOTE)
    note.setWordWrap(True)
    return note


def _openForm(page, waiting, kind, scaffold) -> bool:
    """The form the page uses for a new surface, filled in from ``scaffold``. ``waiting`` is told how it ends."""
    from . import results_workspace_page as pages
    note = waiting.note = _note(waiting.reason())
    if pages.isClassicShell():
        dialog = pages.dialogFor(page, scaffold, isNew=True)
        if dialog is None:
            return False
        if note.text():
            dialog.layout().setMenuBar(note)        # the one place above any kind of layout
        waiting.window = dialog
        dialog.accepted.connect(lambda: page._startTask(_commit(page, waiting, scaffold)))
        dialog.rejected.connect(waiting.forget)
        page._showModeless(dialog)
        return True
    from .surface_editor import SurfaceEditor
    editor = SurfaceEditor(page)
    if not editor.load(kind):
        editor.deleteLater()
        return False
    if scaffold is not None:
        editor.suggest(scaffold)
    if note.text():
        editor.layout().insertWidget(0, note)
    editor.saved.connect(lambda saved: page._populate(selectUid=getattr(saved, 'uuid', None)))
    editor.saved.connect(waiting.surfaceSaved)
    page._surfaceEditor = editor
    waiting.window = page._showEditor(editor, page.tr('Surface'))
    waiting.window.finished.connect(lambda *_: waiting.forget())     # after ``saved``: nothing is left to forget
    return True


async def _commit(page, waiting, scaffold) -> None:
    if await page._saveNewScaffold(scaffold):
        page._populate(selectUid=scaffold.uuid)
        waiting.surfaceSaved(scaffold)
    else:
        waiting.forget()


def start(page, preset: str) -> bool:
    """True when this step took over: the surface form is open, or the user was told that there is nothing to draw."""
    if preset not in REASONS or page._userSurfaceCount():
        return False
    before = getattr(page, '_waitingGraphic', None)
    if before is not None:
        window = before.window
        if before.preset == preset and window is not None and window.isVisible():
            window.raise_()
            window.activateWindow()
            return True
        before.forget()
        if window is not None:
            window.close()
    kind, scaffold = suggestedScaffold(preset) if hasResults() else (None, None)
    if scaffold is None:
        from su2flow import no_results_yet
        no_results_yet.tell(page, page.tr('New graphic'), page.tr('No results to display yet.'))
        return True
    if preset == 'contour' and kind == 'plane' and getattr(scaffold, 'name', '').startswith('Flow_area'):
        page._startTask(_contourAtOnce(page, scaffold))      # A27: a flat case needs no surface window
        return True
    waiting = page._waitingGraphic = Waiting(page, preset)
    if not _openForm(page, waiting, kind, scaffold):
        waiting.forget()
        return False
    return True


async def _contourAtOnce(page, scaffold) -> None:
    from .quick_graphic import createOnSurfaces
    if await page._saveNewScaffold(scaffold):
        page._populate(selectUid=scaffold.uuid)
        await createOnSurfaces(page, 'contour', [scaffold.uuid])


def cutsOnlyALine(scaffold, bounds):
    """The sentence for a plane that stands across a flat mesh, else ''."""
    from .quick_graphic import midPlane
    plane = midPlane(bounds)
    if plane is None or not isFlat(bounds):
        return ''
    axis = plane[1].index(1.0)
    normal = [abs(float(v)) for v in (scaffold.normalX, scaffold.normalY, scaffold.normalZ)]
    if normal[axis] > 0:
        return ''
    return _tr('This plane stands across the flat mesh and cuts only a line. For the whole area let its normal '
               'point along {0}.').format('XYZ'[axis])


def install(Page) -> None:
    """Going to another category of Results drops the waiting graphic."""
    categoryBefore = Page.setActiveCategory

    def setActiveCategory(self, category, *args, **kwargs):
        waiting = getattr(self, '_waitingGraphic', None)
        if waiting is not None and category is not waiting.category:
            waiting.forget()
        return categoryBefore(self, category, *args, **kwargs)
    setActiveCategory.__wrapped__ = categoryBefore
    setActiveCategory.__qualname__ = 'ResultsWorkspacePage.setActiveCategory'
    Page.setActiveCategory = setActiveCategory
