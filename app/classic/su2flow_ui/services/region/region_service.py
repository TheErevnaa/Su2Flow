#!/usr/bin/env python
# -*- coding: utf-8 -*-

from su2flow_ui.base.cell_zone.cell_zone import CellZoneData
from su2flow_ui.base.region.poly_mesh import PolyMeshRegion
from su2flow_ui.base.region.regions_cache import regionCache, _RegionsCache
from su2flow_ui.coredb.cell_zone_db import CellZoneDB
from su2flow_ui.coredb.coredb import CoreDB

REGIONS_XPATH = '/regions'


class RegionService:
    @staticmethod
    def getCellZones():
        return regionCache.cellZones.values()

    @staticmethod
    def isMultiRegion():
        return len(regionCache.regions) > 1

    @staticmethod
    def reloadCellZone(czid: str):
        new = CellZoneData.fromElement(CoreDB().getElement(CellZoneDB.getXPath(czid)))
        regionCache.cellZones[czid].cellZone = new

    @staticmethod
    def matches(vtkMesh: dict):
        if regionCache is None:
            return False

        regions = regionCache.regions
        if set(regions) != set(rname for rname in vtkMesh if 'boundary' in vtkMesh[rname]):
            return False

        for rname, region in regions.items():
            if set(region.getBoundaryNames()) != set(vtkMesh[rname]['boundary'].keys()):
                return False

            if 'zones' in vtkMesh[rname] and 'cellZones' in vtkMesh[rname]['zones']:
                newCellZones = set(vtkMesh[rname]['zones']['cellZones'].keys())
            else:
                newCellZones = {}

            if set(region.getCellZoneNames(includeEntireZone=False)) != newCellZones:
                return False

        return True

    @staticmethod
    def clear():
        regionCache.clear()

    @staticmethod
    def replace(data: list[PolyMeshRegion]):
        regionCache.replace(data)

        element = regionCache.toElement()
        with CoreDB() as db:
            # replaceElement validates the document and counts the change; a second
            # whole-document validation (increaseConfigCount) doubled the GUI-thread
            # time of a mesh load (GH WB2).
            db.replaceElement(REGIONS_XPATH, element)

    @staticmethod
    async def buildAsync(data: list[PolyMeshRegion]):
        """``replace`` in two halves (GH WB2): the regions and their CoreDB element are
        built here in short steps, changing nothing; ``commit`` then puts them in
        place in one step, so no reader sees the old CoreDB with the new cache."""
        cache = _RegionsCache()
        cache.replace(data)
        element = await cache.toElementAsync()
        return cache, element

    @staticmethod
    def commit(built):
        """Put a ``buildAsync`` result in place, in one CoreDB transaction."""
        cache, element = built
        with CoreDB() as db:
            db.replaceElement(REGIONS_XPATH, element)
        regionCache.adopt(cache)

    @staticmethod
    def updatePolyMeshData(polyMeshBoundaries: dict):
        regionCache.updatePolyMeshData(polyMeshBoundaries)

            # db.increaseConfigCount()
