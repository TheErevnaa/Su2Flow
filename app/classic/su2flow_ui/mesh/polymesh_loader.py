#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Puts the regions, boundaries and display model of a mesh into the project and the window.

su2_mesh.build makes the blocks and the boundaries; su2flow.desktop_project supplies ``loadVtk``
and ``loadAtOpen`` for a saved project.
"""
import asyncio
import re

from PySide6.QtCore import QObject, Signal

from su2flow_ui.app import app
from su2flow_ui.base.graphic.graphics_db import GraphicsDB
from su2flow_ui.base.model.DPM_model import DPMModelManager
from su2flow_ui.base.monitor.monitor import MonitorManager
from su2flow_ui.base.region.poly_mesh import PolyMeshRegion
from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.boundary_db import BoundaryType, GeometricalType
from su2flow_ui.coredb.cell_zone_db import CellZoneDB
from su2flow_ui.coredb.scalar_model_db import UserDefinedScalarsDB
from su2flow_ui.mesh.mesh_model import MeshModel, featureEdgesOf  # noqa: F401 - su2flow.planar_features wraps it here
from su2flow_ui.services.region.region_service import RegionService


inMatchPattern = re.compile('in([^a-zA-Z]|$)', re.IGNORECASE)
inletSearchPattern = re.compile('([^a-zA-Z]|^)inlet', re.IGNORECASE)
outMatchPattern = re.compile('out([^a-zA-Z]|$)', re.IGNORECASE)
outletSearchPattern = re.compile('([^a-zA-Z]|^)outlet', re.IGNORECASE)

emptyBoundaryName ='frontAndBackPlanes'

typesByName = {
    'symmetry':             BoundaryType.SYMMETRY,
    'empty':                BoundaryType.EMPTY,
    'wedge':                BoundaryType.WEDGE
}


def defaultBoundaryType(name, geometricalType: GeometricalType)->BoundaryType:
    if name == emptyBoundaryName:
        return BoundaryType.EMPTY

    if geometricalType == GeometricalType.PATCH or geometricalType == GeometricalType.WALL:
        if type_ := typesByName.get(name):
            return type_

        if inMatchPattern.match(name) or inletSearchPattern.search(name):
            return BoundaryType.VELOCITY_INLET

        if outMatchPattern.match(name) or outletSearchPattern.search(name):
            return BoundaryType.PRESSURE_OUTLET

        return BoundaryType.WALL

    if geometricalType in (GeometricalType.CYCLIC, GeometricalType.CYCLIC_SLIP):
        return BoundaryType.CYCLIC

    if geometricalType == GeometricalType.CYCLIC_AMI:
        return BoundaryType.INTERFACE




    if geometricalType == GeometricalType.NON_CONFORMAL_CYCLIC:
        return BoundaryType.NON_CONFORMAL_CYCLIC

    if geometricalType == GeometricalType.NON_CONFORMAL_ERROR:
        return BoundaryType.NON_CONFORMAL_ERROR

    if geometricalType == GeometricalType.MAPPED_WALL:
        return BoundaryType.THERMO_COUPLED_WALL

    if geometricalType in (GeometricalType.SYMMETRY, GeometricalType.SYMMETRY_PLANE):
        return BoundaryType.SYMMETRY

    if geometricalType == GeometricalType.NON_CONFORMAL_MAPPED_WALL:
        return BoundaryType.THERMO_COUPLED_WALL

    if geometricalType == GeometricalType.EMPTY:
        return BoundaryType.EMPTY

    if geometricalType == GeometricalType.WEDGE:
        return BoundaryType.WEDGE

    if geometricalType == GeometricalType.INTERNAL:
        return BoundaryType.WALL

    return BoundaryType.WALL


class PolyMeshLoader(QObject):
    progress = Signal(str)

    async def _updateDBAsync(self, vtkMesh, boundaries):
        """Write the regions. A mesh of hundreds of patches is built in short steps."""
        if RegionService.matches(vtkMesh):
            RegionService.updatePolyMeshData(boundaries)
            return False
        regions = [PolyMeshRegion(rname=rname, boundaries=boundaries[rname],
                                  cellZones=(vtkMesh[rname].get('zones') or {}).get('cellZones', {}).keys())
                   for rname in boundaries]
        built = await RegionService.buildAsync(regions)
        UserDefinedScalarsDB.clearUserDefinedScalars(coredb.CoreDB())
        RegionService.clear()
        MonitorManager.clearMonitors()
        DPMModelManager.turnOff(meshUpdated=True)
        RegionService.commit(built)
        await asyncio.sleep(0.005)
        return True

    async def _updateMeshModel(self, vtkMesh):
        db = coredb.CoreDB()

        # Publish view-neutral datasets before either renderer builds actors.
        # Setup MeshModel and the permanent Results canvas intentionally create
        # separate actor/mapper instances from this one immutable generation.
        from su2flow_ui.services.mesh_dataset_provider import MeshDatasetProvider
        MeshDatasetProvider().replace(vtkMesh)

        meshModel = MeshModel()
        cellZones = {}
        internalMeshes = {}
        for rname in db.getRegions():
            for bcid, bcname, _ in db.getBoundaryConditions(rname):
                meshModel.setActorInfo(bcid, vtkMesh[rname]['boundary'][bcname])

            for czid, czname in db.getCellZones(rname):
                if not CellZoneDB.isRegion(czname):
                    cellZones[czid] = vtkMesh[rname]['zones']['cellZones'][czname]

            internalMeshes[rname] = vtkMesh[rname]['internalMesh']

        # Zone / internal-mesh ActorInfos carry no actor yet; the model hands their
        # surfaces out on request and releases them when it is replaced.
        meshModel.setVolumeInfos(cellZones, internalMeshes)
        from su2flow import flat_sheets
        await flat_sheets.add(meshModel, internalMeshes)        # the cells of a 2D mesh are drawn too
        app.updateMeshModel(meshModel, cellZones, internalMeshes)

        ScaffoldsDB().rematchBoundaries()

        await GraphicsDB().updatePolyMeshAll()

    async def loadVtk(self):
        raise RuntimeError('This project has no mesh.')

    async def loadAtOpen(self, loadGraphics, runCancelable) -> bool:
        await loadGraphics()
        return await runCancelable(self.loadVtk())
