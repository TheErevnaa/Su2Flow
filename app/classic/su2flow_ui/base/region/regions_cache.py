#!/usr/bin/env python
# -*- coding: utf-8 -*-

import asyncio
import time

from su2flow_ui.base.boundary.boundary_data import BoundaryData
from su2flow_ui.base.cell_zone.cell_zone import CellZoneData
from su2flow_ui.base.model.DPM_model import DPMModelManager
from su2flow_ui.base.region.poly_mesh import PolyMeshRegion
from su2flow_ui.base.region.region_data import RegionModel, BoundaryModel, CellZoneModel
from su2flow_ui.coredb.boundary_db import GeometricalType, BoundaryType
from su2flow_ui.coredb.coredb import CoreDB
from su2flow_ui.coredb.libdb import E, nsmap
from su2flow_ui.coredb.material_db import MaterialDB
from su2flow_ui.coredb.region_db import CELL_ZONE_NAME_FOR_REGION

REGIONS_XPATH = '/regions'


def boundaryFaces(regionName: str) -> dict:
    """``{boundary name: {'startFace': first face}}`` of a region of the open mesh.
    The SU2 mesh loader sets the function that reads it."""
    raise RuntimeError(f'No mesh is open for region {regionName!r}')


#: GH WB2: toElementAsync gives the event loop a turn after about this long
YIELD_SECONDS = 0.015


class _RegionsCache:
    initialPressure = '0'
    defaultMaterial = '1'

    def __init__(self):
        self._regions: dict[str, RegionModel] = {}
        self._boundaries: dict[str, BoundaryModel] = {}
        self._cellZones: dict[str, CellZoneModel] = {}

    @property
    def regions(self):
        return self._regions

    @property
    def boundaries(self):
        return self._boundaries

    @property
    def cellZones(self):
        return self._cellZones

    def reload(self):
        self.clear()
        self.load()

    def load(self):
        self.clear()
        db = CoreDB()

        for r in db.getElements(REGIONS_XPATH + '/region'):
            region = RegionModel.fromElement(r)
            self._regions[region.name] = region

            polyMeshBoundaries = boundaryFaces(region.name)

            for model in region.boundaries:
                model.startFace = polyMeshBoundaries[model.name]['startFace']
                self._boundaries[model.bcid] = model

            region.sortBoundaries()

            for model in region.cellZones:
                self._cellZones[model.czid] = model

    def clear(self):
        self._regions.clear()
        self._boundaries.clear()
        self._cellZones.clear()

    def replace(self, data: list[PolyMeshRegion]):
        self.clear()

        self.defaultMaterial = MaterialDB.getMaterials()[0][0]

        for r in data:
            self._addRegion(r.rname)

            for name, bc in r.boundaries.items():
                boundary = BoundaryData(name=name,
                                        geometricalType=GeometricalType(bc['type']),
                                        bctype=BoundaryType(bc['bctype']))
                boundary.patchInteraction.type = DPMModelManager.getDefaultPatchInteractionType(boundary.bctype)

                self._addBoundary(BoundaryModel(boundary=boundary,
                                                startFace=bc['startFace'],
                                                rname=r.rname))

            self._regions[r.rname].sortBoundaries()

            for name in r.cellZones:
                self._addCellZone(CellZoneModel(cellZone=CellZoneData(name=name,
                                                                      rname=r.rname),
                                                rname=r.rname))

    def updatePolyMeshData(self, polyMeshBoundaries: dict):
        for region in self._regions.values():
            for model in region.boundaries:
                model.startFace = polyMeshBoundaries[region.name][model.name]['startFace']

            region.sortBoundaries()


    def toElement(self):
        element = E('regions')

        for region in self._regions.values():
            element.append(region.toElement())

        return element

    async def toElementAsync(self):
        """``toElement`` in short steps with event-loop turns between them (GH WB2: a
        mesh with 300 patches took 100 ms in one piece).  Each region is put in the
        result before its boundaries, so every boundary element moves document once."""
        element = E('regions')
        last = time.perf_counter()
        for region in self._regions.values():
            # The region element without its boundaries: the models are lent out for
            # the one synchronous toElement call (this cache is not shared yet).
            boundaries, region.boundaries = region.boundaries, []
            try:
                regionElement = region.toElement()
            finally:
                region.boundaries = boundaries
            element.append(regionElement)
            boundaryConditions = regionElement.find('boundaryConditions', namespaces=nsmap)
            for model in boundaries:
                boundaryConditions.append(model.toElement())
                if time.perf_counter() - last > YIELD_SECONDS:
                    await asyncio.sleep(0)
                    last = time.perf_counter()

        return element

    def adopt(self, other: '_RegionsCache'):
        """Take the contents of ``other`` (built by RegionService.buildAsync)."""
        self._regions = other._regions
        self._boundaries = other._boundaries
        self._cellZones = other._cellZones
        self.defaultMaterial = other.defaultMaterial

    def _addRegion(self, rname):
        self._regions[rname] = RegionModel(name=rname, material=self.defaultMaterial)
        self._regions[rname].initialization.initialValues.pressure = self.initialPressure
        self._addCellZone(CellZoneModel(cellZone=CellZoneData(name=CELL_ZONE_NAME_FOR_REGION,
                                                              rname=rname),
                                        rname=rname))

    def _addBoundary(self, model: BoundaryModel):
        model.setID(str(len(self._boundaries) + 1))
        self._boundaries[model.bcid] = model
        self._regions[model.rname].addBoundary(model)

    def _addCellZone(self, model: CellZoneModel):
        model.setID(str(len(self._cellZones) + 1))
        self._cellZones[model.czid] = model
        self._regions[model.rname].addCellZone(model)


regionCache = _RegionsCache()

# ---- MRMP / FF-0841: the region elements carry their own <multiphase> ----------------------------------
# A region built from a mesh gets a multiphase element seeded from the New Project wizard's recorded choice
# (/models/multiphaseRequested; the wizard runs before any mesh exists, so before any region). A region
# read back by load() keeps the element it had. Appended so no register-cited line moves.
import copy as _copy  # noqa: E402

from su2flow_ui.coredb.region_db import insertRegionMultiphase, requestedMultiphaseModel  # noqa: E402


def _regionMultiphase(self, rname):
    """The multiphase element a region element is written with: the loaded one, else a seeded new one."""
    kept = getattr(self, '_multiphaseElements', {}).get(rname)
    if kept is not None:
        return _copy.deepcopy(kept)
    return None


def _withMultiphase(self, regionElement, rname):
    kept = _regionMultiphase(self, rname)
    if kept is not None:
        anchor = regionElement.find('cellZones', namespaces=nsmap)
        anchor.addprevious(kept)
    else:
        insertRegionMultiphase(regionElement, requestedMultiphaseModel(CoreDB().getXmlTree().getroot()))
    return regionElement


_loadWithoutMultiphase = _RegionsCache.load
_clearWithoutMultiphase = _RegionsCache.clear
_toElementWithoutMultiphase = _RegionsCache.toElement
_toElementAsyncWithoutMultiphase = _RegionsCache.toElementAsync
_adoptWithoutMultiphase = _RegionsCache.adopt


def _load(self):
    _loadWithoutMultiphase(self)
    self._multiphaseElements = {}
    for r in CoreDB().getElements(REGIONS_XPATH + '/region'):
        e = r.find('multiphase', namespaces=nsmap)
        if e is not None:
            name = r.find('name', namespaces=nsmap).text or ''
            self._multiphaseElements[name] = _copy.deepcopy(e)


def _clear(self):
    _clearWithoutMultiphase(self)
    self._multiphaseElements = {}


def _toElement(self):
    element = _toElementWithoutMultiphase(self)
    for regionElement in element.findall('region', namespaces=nsmap):
        _withMultiphase(self, regionElement, regionElement.find('name', namespaces=nsmap).text or '')
    return element


async def _toElementAsync(self):
    element = await _toElementAsyncWithoutMultiphase(self)
    for regionElement in element.findall('region', namespaces=nsmap):
        _withMultiphase(self, regionElement, regionElement.find('name', namespaces=nsmap).text or '')
    return element


def _adopt(self, other):
    _adoptWithoutMultiphase(self, other)
    self._multiphaseElements = dict(getattr(other, '_multiphaseElements', {}))


_RegionsCache.load = _load
_RegionsCache.clear = _clear
_RegionsCache.toElement = _toElement
_RegionsCache.toElementAsync = _toElementAsync
_RegionsCache.adopt = _adopt
