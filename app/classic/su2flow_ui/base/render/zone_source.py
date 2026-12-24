# -*- coding: utf-8 -*-
"""ZoneSource display item: the outer surface of one zone of a multizone SU2 mesh.

The shell is made of the zone's volume in the loaded solution at the graphic's
time. The cells of a 2D zone are drawn as they are. No Qt imports.
"""
from __future__ import annotations

from typing import Optional

from vtkmodules.vtkCommonDataModel import vtkCompositeDataSet, vtkPolyData

from su2flow_ui.base.render.pipeline_item import DisplayItemBase


def zoneShell(root, zoneName: str) -> vtkPolyData:
    """Outer surface of zone ``zoneName`` in the named blocks of one time; ValueError when it is not there."""
    from su2flow_ui.volume_ops.rules import outerSurface
    for i in range(root.GetNumberOfBlocks()):
        meta = root.GetMetaData(i)
        if meta is None or meta.Get(vtkCompositeDataSet.NAME()) != zoneName:
            continue
        zone = root.GetBlock(i)
        for k in range(zone.GetNumberOfBlocks()):
            if zone.GetMetaData(k).Get(vtkCompositeDataSet.NAME()) == 'internalMesh':
                return outerSurface([zone.GetBlock(k)])
    raise ValueError(f'Zone "{zoneName}" is not in the loaded solution.')


class ZoneSource(DisplayItemBase):
    """Shell surface of one mesh zone."""

    ITEM_TYPE = 'zone'

    def __init__(self, root, zoneName: str, name: str = ''):
        super().__init__(name or f'zone:{zoneName}')
        self._root = root
        self._zoneName = zoneName
        self._shell: Optional[vtkPolyData] = None
        self._producer = None

    @property
    def zoneName(self) -> str:
        return self._zoneName

    def shell(self) -> Optional[vtkPolyData]:
        """The zone's shell as drawn (None before ``build``)."""
        return self._shell

    def _buildSource(self):
        from vtkmodules.vtkCommonExecutionModel import vtkTrivialProducer
        self._shell = zoneShell(self._root, self._zoneName)
        self._producer = vtkTrivialProducer()
        self._producer.SetOutput(self._shell)
        return self._producer.GetOutputPort()
