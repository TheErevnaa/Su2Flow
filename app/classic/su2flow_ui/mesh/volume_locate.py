# -*- coding: utf-8 -*-
"""Point location on the Setup mesh through volume_ops (R11.14 A2.4 P4, FF-1115w).

The point dialogs (report point, point monitor) ask which region holds a point.
That test ran ``isPointInDataSet`` on the GUI thread (a whole-mesh locator).  Here
it is the ``locate.point`` request on the region's ``VolumeRef``
(``MeshDatasetProvider().volumeRef``): local mode answers on the VTK worker,
server mode where the mesh is held.

A region the provider holds no dataset for (scripts and tests that set the mesh
actors only) is tested on the actor's dataset, off the GUI thread as before.

No Qt here.
"""
from __future__ import annotations

import logging
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

async def _regionRef(region: str):
    from su2flow_ui.services.mesh_dataset_provider import MeshDatasetProvider
    try:
        return await MeshDatasetProvider().volumeRef(region)
    except Exception:       # noqa: BLE001 - no provider mesh: the actor path below
        logger.debug('volume_locate: no Setup ref for %r', region, exc_info=True)
        return None


async def pointInRegion(point, region: str) -> bool:
    """Is ``point`` inside ``region``'s internal mesh."""
    from su2flow_ui import volume_ops
    point = [float(v) for v in point]
    ref = await _regionRef(region)
    if ref is not None:
        try:
            result = await volume_ops.request('locate.point', {'point': point}, ref)
            return bool(result.value.get('inside'))
        except LookupError:     # the mesh was replaced meanwhile: ask the actor below
            logger.debug('volume_locate: Setup ref of %r released', region)
    from su2flow_ui.app import app
    from su2flow_ui.mesh import cell_locator_cache
    actor = app.internalMeshActor(region)
    if actor is None:
        return False
    loader = getattr(actor, 'dataSetAsync', None)
    dataSet = await loader() if loader is not None else getattr(actor, 'dataSet', None)
    if dataSet is None:
        return False
    return await cell_locator_cache.pointInDataSetAsync(point, dataSet)


async def regionForPoint(point, regions: Iterable[str]) -> Optional[str]:
    """The first of ``regions`` whose internal mesh holds ``point``, or None."""
    for region in regions:
        if await pointInRegion(point, region):
            return region
    return None

