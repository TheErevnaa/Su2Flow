#!/usr/bin/env python
# -*- coding: utf-8 -*-
import asyncio
import logging
from enum import Enum, auto

from PySide6.QtCore import QObject, Signal
from vtkmodules.vtkCommonColor import vtkNamedColors
from vtkmodules.vtkCommonCore import VTK_POLY_DATA
from vtkmodules.vtkFiltersCore import vtkFeatureEdges
from vtkmodules.vtkFiltersGeometry import vtkGeometryFilter
from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper

from su2flow_ui.app import app
from su2flow_ui.core_utils import tasks
from su2flow_ui.mesh import cell_locator_cache, first_view


logger = logging.getLogger(__name__)


class DisplayMode(Enum):
    DISPLAY_MODE_FEATURE        = 0
    DISPLAY_MODE_POINTS         = auto()
    DISPLAY_MODE_SURFACE        = auto()
    DISPLAY_MODE_SURFACE_EDGE   = auto()
    DISPLAY_MODE_WIREFRAME      = auto()


def surfaceOf(dataset):
    """The outer surface of ``dataset`` as vtkPolyData.

    Boundary patches already come from the reader as vtkPolyData: they are passed
    through untouched (FRZ-01).  Only volume blocks (internal mesh, cell zones) run
    vtkGeometryFilter, on whatever thread calls this.
    """
    if dataset.GetDataObjectType() == VTK_POLY_DATA:
        return dataset

    gFilter = vtkGeometryFilter()
    gFilter.SetInputData(dataset)
    gFilter.Update()

    return gFilter.GetOutput()


def featureEdgesOf(polyData):
    """Feature edges of a surface (runs the filter on the calling thread)."""
    edges = vtkFeatureEdges()
    edges.SetInputData(polyData)
    edges.Update()

    return edges.GetOutput()


def actorFromSurface(polyData):
    """A plain actor over ``polyData``.  Cheap: no filter runs.

    A plain vtkActor, not vtkQuadricLODActor: that one runs vtkQuadricClustering
    inside Render(), on the GUI thread, the first time it needs its LOD."""
    mapper = vtkPolyDataMapper()
    mapper.SetInputData(polyData)
    mapper.ScalarVisibilityOff()

    actor = vtkActor()
    actor.SetMapper(mapper)

    return actor


#: Attribute that marks a mesh patch face actor: the canvas's interaction detail
#: (GH WB, S10c) draws a reduced stand-in of these while the camera moves.
MESH_PART = '_ffMeshPart'


def markMeshPart(actor):
    setattr(actor, MESH_PART, True)
    return actor


def isMeshPart(actor) -> bool:
    return bool(getattr(actor, MESH_PART, False))


def getActor(dataset):
    return actorFromSurface(surfaceOf(dataset))


def getFeatureActor(dataset):
    return actorFromSurface(featureEdgesOf(dataset))


async def _inVtkWorker(func, *args):
    """Run a VTK filter job in the VTK worker thread (inline when no loop is set up)."""
    from su2flow_core import vtk_threads
    if vtk_threads.vtkThreadLock is None:
        return func(*args)
    return await vtk_threads.vtk_run_in_thread(func, *args)


def pendingCellZoneInfo(czid):
    """The lazy ActorInfo of cell zone ``czid`` when its surface is not built yet and
    a running event loop can build it off the GUI thread (``await info.faceAsync()``).
    None otherwise: the caller then uses ``app.cellZoneActor(czid)`` as before."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return None
    model = app.meshModel()
    getter = getattr(model, 'cellZoneInfo', None) if model is not None else None
    info = getter(czid) if callable(getter) else None
    if info is None or info.hasFace():
        return None
    return info


def zoneTreeOf(cellZoneInfos):
    """R11.14 win: a reader-shaped tree of the Setup cell zones (one ``cellZones``
    group, one leaf per zone named by its czid) for ``zone.surface``; None when
    no zone has its cells.  A zone whose cells are still being read is left out
    (its surface is then built on the VTK worker as before)."""
    from vtkmodules.vtkCommonDataModel import vtkCompositeDataSet, vtkMultiBlockDataSet
    group = vtkMultiBlockDataSet()
    n = 0
    for czid, info in (cellZoneInfos or {}).items():
        dataSet = getattr(info, '_dataSet', None)
        if dataSet is None or dataSet.GetDataObjectType() == VTK_POLY_DATA:
            continue
        group.SetBlock(n, dataSet)
        group.GetMetaData(n).Set(vtkCompositeDataSet.NAME(), str(czid))
        n += 1
    if not n:
        return None
    root = vtkMultiBlockDataSet()
    root.SetBlock(0, group)
    root.GetMetaData(0).Set(vtkCompositeDataSet.NAME(), 'cellZones')
    return root


def _computeFeatureEdges(polyDatas):
    """VTK worker job: feature edges of each surface, in order."""
    return [featureEdgesOf(p) for p in polyDatas]


_applyDisplayMode = {
    DisplayMode.DISPLAY_MODE_POINTS         : lambda actor: _applyPointsMode(actor),
    DisplayMode.DISPLAY_MODE_WIREFRAME      : lambda actor: _applyWireframeMode(actor),
    DisplayMode.DISPLAY_MODE_SURFACE        : lambda actor: _applySurfaceMode(actor),
    DisplayMode.DISPLAY_MODE_SURFACE_EDGE   : lambda actor: _applySurfaceEdgeMode(actor),
    DisplayMode.DISPLAY_MODE_FEATURE        : lambda actor: _applyFeatureMode(actor)
}


_namedColors = None


def _colour(name):
    """RGB of a VTK named colour.  One vtkNamedColors serves every call: building
    its table each time cost about 0.2 ms, three times per patch per mode change."""
    global _namedColors
    if _namedColors is None:
        _namedColors = vtkNamedColors()
    return _namedColors.GetColor3d(name)


def _applyPointsMode(actor):
    actor.GetProperty().SetPointSize(3)
    actor.GetProperty().SetColor(_colour('Gainsboro'))
    actor.GetProperty().SetRepresentationToPoints()


def _applyWireframeMode(actor):
    actor.GetProperty().SetColor(_colour('Gainsboro'))
    actor.GetProperty().SetLineWidth(1.0)
    actor.GetProperty().SetRepresentationToWireframe()


def _applySurfaceMode(actor):
    actor.GetProperty().SetColor(_colour('Gainsboro'))
    actor.GetProperty().SetRepresentationToSurface()
    actor.GetProperty().EdgeVisibilityOff()


def _applySurfaceEdgeMode(actor):
    actor.GetProperty().SetColor(_colour('Gainsboro'))
    actor.GetProperty().SetRepresentationToSurface()
    actor.GetProperty().EdgeVisibilityOn()
    actor.GetProperty().SetEdgeColor(_colour('Gray'))
    actor.GetProperty().SetLineWidth(1.0)


def _applyFeatureMode(actor):
    actor.GetProperty().SetColor(_colour('Gainsboro'))
    actor.GetProperty().SetEdgeColor(_colour('WhiteSmoke'))
    actor.GetProperty().SetLineWidth(1.0)


def _applyHighlight(actor):
    actor.GetProperty().SetColor(_colour('White'))
    actor.GetProperty().SetEdgeColor(_colour('Magenta'))
    actor.GetProperty().EdgeVisibilityOn()
    actor.GetProperty().SetRepresentationToSurface()
    actor.GetProperty().SetLineWidth(2)


def dress(actor, view):
    """Give ``actor`` the display mode that ``view`` has now, as MeshModel does when it is activated."""
    _applyDisplayMode[view.renderingMode()](actor)
    if not view.isMeshVisible():
        actor.GetProperty().EdgeVisibilityOff()


class ActorInfo:
    """Display data of one mesh block.

    Boundary patch (vtkPolyData): the face actor wraps the reader's polydata
    (no filter); feature edges are given by the load job, or built on first need.
    Volume block (internal mesh, cell zone) with ``lazy=True``: no actor until asked.
    ``await faceAsync()`` builds the surface in the VTK worker once and caches it;
    the ``face`` property is the synchronous fallback (builds on the calling thread).
    """
    def __init__(self, dataSet, *, featureEdges=None, lazy=False):
        self._visibility = True
        self._selected = False
        self._dataSet = dataSet
        self._face = None
        self._feature = None
        self._facePending = None
        self._surfaceRequest = None
        self._isSurface = dataSet.GetDataObjectType() == VTK_POLY_DATA

        if self._isSurface:
            self._face = markMeshPart(actorFromSurface(dataSet))
            if featureEdges is not None:
                self._feature = actorFromSurface(featureEdges)
            elif not lazy:
                self._feature = getFeatureActor(dataSet)
        elif not lazy:
            self._face = getActor(dataSet)

    @property
    def face(self):
        if self._face is None:
            dataSet = self.dataSet
            if dataSet is not None and self._face is None:
                self._face = getActor(dataSet)
        return self._face

    @property
    def feature(self):
        return self._feature

    @property
    def dataSet(self):
        return self._dataSet

    async def dataSetAsync(self):
        """The dataset."""
        return self.dataSet

    def isSurface(self):
        return self._isSurface

    def setSurfaceRequest(self, request):
        """R11.14 win: ``await request()`` gives this volume block's surface where
        the volume is held (the Setup zone tree's ``zone.surface``); None or a
        failed request: ``surfaceOf`` on the VTK worker as before."""
        self._surfaceRequest = request

    def hasFace(self):
        return self._face is not None

    def needsFeature(self):
        return self._isSurface and self._feature is None

    def setFeatureEdges(self, featureEdges):
        if self._feature is None:
            self._feature = actorFromSurface(featureEdges)

    def useFeature(self, actor):
        """Take over a feature actor that was made for the same surface."""
        self._feature = actor

    def ensureFeature(self):
        """Synchronous fallback: build the feature actor on the calling thread."""
        if self.needsFeature():
            self._feature = getFeatureActor(self._dataSet)
        return self._feature

    async def faceAsync(self):
        """The face actor; a volume block's surface is computed in the VTK worker once."""
        if self._face is not None:
            return self._face
        if self._facePending is None:
            dataSet = await self.dataSetAsync()
            if self._face is not None:
                return self._face
            if dataSet is None:
                return None
        if self._facePending is None:
            self._facePending = tasks.spawn(self._surfaceJob(dataSet), owner=tasks.PROJECT,
                                            name='mesh face surface', report=False)
        pending = self._facePending
        try:
            surface = await asyncio.shield(pending)
        finally:
            if pending.done() and self._facePending is pending:
                self._facePending = None
        if self._face is None and self._dataSet is not None:
            self._face = actorFromSurface(surface)
        return self._face

    async def _surfaceJob(self, dataSet):
        request = self._surfaceRequest
        if request is not None:
            try:
                surface = await request()
                if surface is not None:
                    return surface
            except Exception:   # noqa: BLE001 - released or no server: the worker builds it below
                logger.debug('mesh face: surface request failed; built on the VTK worker', exc_info=True)
        return await _inVtkWorker(surfaceOf, dataSet)

    def containsPoint(self, point) -> bool:
        return cell_locator_cache.pointInDataSet(point, self.dataSet)

    async def containsPointAsync(self, point) -> bool:
        return await cell_locator_cache.pointInDataSetAsync(point, await self.dataSetAsync())

    def release(self):
        """Drop the built actors of a volume block (mesh reload); the dataset stays
        referenced until the ActorInfo itself goes."""
        if not self._isSurface:
            self._face = None
            self._feature = None

    def actor(self, featureMode):
        return self._feature if featureMode else self._face

    @property
    def visibility(self):
        return self._visibility

    @visibility.setter
    def visibility(self, visibility):
        self._visibility = visibility

class RenderingModel(QObject):
    def __init__(self):
        super().__init__()

        self._view = app.renderingView
        self._view.viewClosed.connect(self._viewClosed)

    def _viewClosed(self):
        self._view = None

    def close(self):
        view = self._view
        if view is not None:
            try:
                view.viewClosed.disconnect(self._viewClosed)
            except (RuntimeError, TypeError):
                pass
        self._view = None


class MeshModel(RenderingModel):
    currentActorChanged = Signal()

    def __init__(self):
        super().__init__()

        self._actorInfos = {}
        self._currentId = None
        self._featureMode = False
        self._hasFeatures = True
        self._bounds = None
        self._activation = False

        self._meshVisible = True
        self._modelVisible = True

        self._numCells = None
        self._smallestCellVolume = None
        self._largestCellVolume = None

        # Volume blocks (FRZ-01): no actor until a page asks; released on close.
        self._cellZoneInfos = {}
        self._internalMeshInfos = {}
        self._featureTask = None
        # R11.14 win: the Setup view's zone tree, held for volume_ops (zone.surface)
        self._zoneTree = None
        self._zoneRef = None
        self._zoneGeneration = 0

        self._connectSignalsSlots()

    def activate(self):
        if not self._activation and self._view:
            renderingMode = self._view.renderingMode()
            self._featureMode = renderingMode == DisplayMode.DISPLAY_MODE_FEATURE and self._hasFeatures
            if self._featureMode:
                # The load job builds the edges when Feature is the mode at load; this
                # only catches a mode changed while the mesh was loading.
                for actorInfo in self._actorInfos.values():
                    actorInfo.ensureFeature()
            for actorInfo in self._actorInfos.values():
                if actorInfo.visibility:
                    actor = actorInfo.actor(self._featureMode)
                    _applyDisplayMode[renderingMode](actor)
                    self._applyMeshEyeTo(actor)
                    if self._modelVisible:
                        self._view.addActor(actor)

            first_view.showFirst(self._view, self._actorInfos) or self._view.fitCamera()
            self._activation = True

    def deactivate(self):
        if self._view is None:
            return

        for actorInfo in self._actorInfos.values():
            if actorInfo.visibility:
                self._view.removeActor(actorInfo.actor(self._featureMode))

        self._view.refresh()
        self._activation = False

    def close(self):
        view = self._view
        self.deactivate()
        if view is not None:
            for signal, slot in ((view.renderingModeChanged,
                                  self._changeRenderingMode),
                                 (view.actorPicked, self._actorPicked),
                                 (view.meshVisibilityChanged, self.setMeshVisible),
                                 (view.modelVisibilityChanged, self.setModelVisible)):
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        if self._featureTask is not None and not self._featureTask.done():
            self._featureTask.cancel()
        self._featureTask = None
        self._actorInfos.clear()
        self.releaseVolumeInfos()
        super().close()

    def setActorInfo(self, id_, actorInfo):
        self._actorInfos[id_] = actorInfo

    def setVolumeInfos(self, cellZoneInfos, internalMeshInfos):
        """The lazy ActorInfos of cell zones (by czid) and internal meshes (by region).

        R11.14 win: the cell zones also form this view's zone tree (``zoneTree``),
        held for volume_ops on first ask, so a zone's surface is the
        ``zone.surface`` request (the outer-surface rule, FF-1115p)."""
        self._dropZoneTree()
        self._cellZoneInfos = dict(cellZoneInfos or {})
        self._internalMeshInfos = dict(internalMeshInfos or {})
        self._zoneTree = zoneTreeOf(self._cellZoneInfos)
        if self._zoneTree is not None and _serverActive():     # local mode: surfaceOf on the VTK worker, as before
            for czid, info in self._cellZoneInfos.items():
                setter = getattr(info, 'setSurfaceRequest', None)
                if callable(setter) and not info.isSurface():
                    setter(lambda czid=czid: self.zoneSurfaceAsync(czid))

    def zoneTree(self):
        """The Setup cell zones as a reader-shaped tree (a ``cellZones`` group,
        one leaf per zone named by its czid), or None."""
        return self._zoneTree

    async def zoneRef(self):
        """The ``VolumeRef`` of the zone tree (held on first ask), or None."""
        from su2flow_ui import volume_ops
        if self._zoneTree is None:
            return None
        if self._zoneRef is not None and volume_ops.isHeld(self._zoneRef):
            return self._zoneRef
        generation, tree = self._zoneGeneration, self._zoneTree
        ref = await volume_ops.holdAsync('setup', 'zones', tree, None, region='', generation=generation)
        if generation != self._zoneGeneration or tree is not self._zoneTree:   # replaced meanwhile
            volume_ops.release(ref)
            return None
        self._zoneRef = ref
        return ref

    async def zoneSurfaceAsync(self, czid):
        """The shell of cell zone ``czid`` (``zone.surface`` on the zone tree), or None."""
        from su2flow_ui import volume_ops
        ref = await self.zoneRef()
        if ref is None:
            return None
        result = await volume_ops.request('zone.surface', {'name': str(czid), 'region': None}, ref)
        return result.value if result.info.get('found', True) else None

    def _dropZoneTree(self):
        ref, self._zoneRef, self._zoneTree = self._zoneRef, None, None
        self._zoneGeneration += 1
        if ref is not None:
            from su2flow_ui import volume_ops
            volume_ops.release(ref)

    def cellZoneInfo(self, czid):
        return self._cellZoneInfos.get(czid)

    def internalMeshInfo(self, rname):
        return self._internalMeshInfos.get(rname)

    async def cellZoneActorAsync(self, czid):
        """The surface actor of a cell zone, built off the GUI thread on first request."""
        info = self._cellZoneInfos.get(czid)
        if info is None:
            return None
        return await info.faceAsync()

    def releaseVolumeInfos(self):
        """Drop built zone / internal-mesh surfaces (mesh reload or close)."""
        for info in list(self._cellZoneInfos.values()) + list(self._internalMeshInfos.values()):
            release = getattr(info, 'release', None)
            if callable(release):
                release()
        self._cellZoneInfos = {}
        self._internalMeshInfos = {}
        self._dropZoneTree()

    def actorInfo(self, id_):
        if id_ in self._actorInfos:
            return self._actorInfos[id_]

        return None

    def currentId(self):
        return self._currentId

    def currentActor(self):
        if self._currentId:
            actorInfo = self._actorInfos[self._currentId]
            return actorInfo.feature if self._featureMode else actorInfo.face

        return None

    def showActor(self, id_):
        if not self._actorInfos[id_].visibility:
            actor = self._actorInfos[id_].actor(self._featureMode)
            if self._modelVisible:
                self._view.addActor(actor)
            self._applyDisplayMode(actor)
            self._actorInfos[id_].visibility = True
            self._view.refresh()

    def hideActor(self, id_):
        if self._actorInfos[id_].visibility:
            self._view.removeActor(self._actorInfos[id_].actor(self._featureMode))
            self._actorInfos[id_].visibility = False
            self._view.refresh()

    def setCurrentId(self, id_):
        self._highlightActor(id_)
        self._currentId = id_

    def showCulling(self):
        for a in self._actorInfos.values():
            if not getattr(a.face, '_su2Sheet', False):     # the cells of a 2D mesh have no near side
                a.actor(self._featureMode).GetProperty().FrontfaceCullingOn()

    def hideCulling(self):
        for a in self._actorInfos.values():
            a.actor(self._featureMode).GetProperty().FrontfaceCullingOff()

    async def getBounds(self):
        if not self._bounds:
            self._bounds = [
                min([a.face.GetBounds()[0] for a in self._actorInfos.values()]),
                max([a.face.GetBounds()[1] for a in self._actorInfos.values()]),
                min([a.face.GetBounds()[2] for a in self._actorInfos.values()]),
                max([a.face.GetBounds()[3] for a in self._actorInfos.values()]),
                min([a.face.GetBounds()[4] for a in self._actorInfos.values()]),
                max([a.face.GetBounds()[5] for a in self._actorInfos.values()])
            ]

        return self._bounds

    async def getNumberOfCells(self):
        if self._numCells is None and getattr(self, '_checkMeshFailure', None) is None:
            await self._checkMesh()

        return self._numCells   # None: unavailable (AJ MT P1-04), see checkMeshFailure()

    async def getSmallestCellVolume(self):
        if self._smallestCellVolume is None and getattr(self, '_checkMeshFailure', None) is None:
            await self._checkMesh()

        return self._smallestCellVolume

    async def getLargestCellVolume(self):
        if self._largestCellVolume is None and getattr(self, '_checkMeshFailure', None) is None:
            await self._checkMesh()

        return self._largestCellVolume

    def _connectSignalsSlots(self):
        # a mesh loaded later obeys the switches as the user left them
        self._meshVisible = bool(self._view.isMeshVisible())
        self._modelVisible = bool(self._view.isModelVisible())
        self._view.renderingModeChanged.connect(self._changeRenderingMode)
        self._view.actorPicked.connect(self._actorPicked)
        self._view.meshVisibilityChanged.connect(self.setMeshVisible)
        self._view.modelVisibilityChanged.connect(self.setModelVisible)

    def isMeshVisible(self):
        return self._meshVisible

    def setMeshVisible(self, visible):
        """Cell edges on or off; the chosen display mode comes back when on again."""
        visible = bool(visible)
        if visible == self._meshVisible:
            return
        self._meshVisible = visible
        for a in self._actorInfos.values():
            for actor in (a.face, a.feature):
                if actor is not None:
                    self._applyDisplayMode(actor)
        if self._view is not None:
            self._view.refresh()

    def isModelVisible(self):
        return self._modelVisible

    def setModelVisible(self, visible):
        """All surfaces on or off. Per-patch visibility flags are not touched, so
        the patches that were hidden one by one stay hidden when the model returns."""
        visible = bool(visible)
        if visible == self._modelVisible:
            return
        self._modelVisible = visible
        if self._view is None:
            return
        for a in self._actorInfos.values():
            if a.visibility:
                actor = a.actor(self._featureMode)
                if visible:
                    self._view.addActor(actor)
                else:
                    self._view.removeActor(actor)
        self._view.refresh()

    def _missingFeatures(self):
        return [a for a in self._actorInfos.values() if a.needsFeature()]

    def _changeRenderingMode(self, displayMode):
        if displayMode == DisplayMode.DISPLAY_MODE_FEATURE and self._hasFeatures:
            missing = self._missingFeatures()
            if missing and self._scheduleFeatureBuild(missing):
                return      # switched when the edges are ready
            for a in missing:
                a.ensureFeature()
        self._switchRenderingMode(displayMode)

    def _scheduleFeatureBuild(self, missing) -> bool:
        """Feature edges of the patches that have none, built in the VTK worker; the
        Feature mode is applied when they are ready.  False when no loop runs."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return False
        if self._featureTask is not None and not self._featureTask.done():
            return True
        self._featureTask = tasks.spawn(self._buildFeatures(missing), owner=tasks.PROJECT,
                                        name='mesh feature edges')
        return True

    async def _buildFeatures(self, missing):
        try:
            edges = await _inVtkWorker(_computeFeatureEdges, [a.dataSet for a in missing])
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning('feature edges not built; computing them here', exc_info=True)
            edges = None
        for i, a in enumerate(missing):
            if edges is not None:
                a.setFeatureEdges(edges[i])
            else:
                a.ensureFeature()
        if self._view is None or not self._actorInfos:
            return
        # Apply the mode the user has now, which may have changed meanwhile.
        current = self._view.renderingMode()
        if current == DisplayMode.DISPLAY_MODE_FEATURE:
            for a in self._missingFeatures():
                a.ensureFeature()
            self._switchRenderingMode(current)

    def _switchRenderingMode(self, displayMode):
        if displayMode == DisplayMode.DISPLAY_MODE_FEATURE and self._hasFeatures:
            self._featureMode = True
            for a in self._actorInfos.values():
                if a.visibility:
                    self._view.removeActor(a.face)
                    if self._modelVisible:
                        self._view.addActor(a.feature)
                self._applyDisplayMode(a.feature)
        else:
            featureModeChanged = self._featureMode
            self._featureMode = False
            for a in self._actorInfos.values():
                if a.visibility:
                    if featureModeChanged:
                        self._view.removeActor(a.feature)
                        if self._modelVisible:
                            self._view.addActor(a.face)
                    self._applyDisplayMode(a.face)

        self._view.refresh()

    def _findActorInfo(self, actor):
        for id_ in self._actorInfos:
            if self._actorInfos[id_].actor(self._featureMode) == actor:
                return id_

        return None

    def _highlightActor(self, id_):
        # Reset properties of unselected actors
        if currentActor := self.currentActor():
            _applyDisplayMode[self._view.renderingMode()](currentActor)

        actor = None
        if id_:
            _applyHighlight(self._actorInfos[id_].actor(self._featureMode))

        if actor != currentActor:
            self._view.refresh()

    def hideSelection(self):
        """Draw the selected part like the others, for a picture. Returns the undo."""
        actor = self.currentActor()
        if actor is None or not self._view:
            return lambda: None
        _applyDisplayMode[self._view.renderingMode()](actor)
        self._applyMeshEyeTo(actor)
        return lambda: self._applyDisplayMode(actor)

    def _applyDisplayMode(self, actor):
        if actor == self.currentActor():
            _applyHighlight(actor)
        else:
            _applyDisplayMode[self._view.renderingMode()](actor)
            self._applyMeshEyeTo(actor)

    def _applyMeshEyeTo(self, actor):
        # the mesh eye off hides the cell-edge overlay whatever the display mode drew
        if not self._meshVisible:
            actor.GetProperty().EdgeVisibilityOff()

    def _actorPicked(self, actor):
        found = self._findActorInfo(actor)
        self.setCurrentId(None if str(found).startswith('su2-cells:') else found)     # the cells are no boundary
        self.currentActorChanged.emit()

    async def _checkMesh(self):
        """Measure the cells (su2flow.desktop_quality supplies this for an SU2 mesh)."""
        self._checkMeshFailure = 'Load a mesh first.'

    def checkMeshFailure(self):
        """Why the last checkMesh gave no measurements, or None (AJ MT P1-04)."""
        return getattr(self, '_checkMeshFailure', None)

    def clearCheckMeshFailure(self):
        """Let the next measurement request run checkMesh again (Mesh Info reopened)."""
        self._checkMeshFailure = None


def _serverActive() -> bool:
    """R11.14 win: a data server is running (zone surfaces go through ``zone.surface``)."""
    from su2flow_ui.volume_ops import client
    return client.serverActive()
