"""The key of the zone surfaces: one colour and name for each zone on screen."""
from vtkmodules.vtkFiltersSources import vtkPlaneSource
from vtkmodules.vtkRenderingAnnotation import vtkLegendBoxActor

from su2flow_ui.base.render.pipeline_item import DisplayItemBase


class ZoneKey(DisplayItemBase):
    ITEM_TYPE = 'zoneKey'

    def __init__(self, rows):
        super().__init__('zone key')
        self.rows = list(rows)                  # [(zone name, (r, g, b))]

    def _buildSource(self):
        return None

    def build(self):
        if self._built:
            return
        square = vtkPlaneSource()
        square.Update()
        box = vtkLegendBoxActor()
        box.SetNumberOfEntries(len(self.rows))
        for i, (name, colour) in enumerate(self.rows):
            box.SetEntry(i, square.GetOutput(), name, colour)
        height = min(0.6, 0.04 * len(self.rows) + 0.01)
        box.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
        box.GetPositionCoordinate().SetValue(0.01, 0.99 - height)
        box.GetPosition2Coordinate().SetCoordinateSystemToNormalizedViewport()
        box.GetPosition2Coordinate().SetValue(0.2, height)
        box.UseBackgroundOn()
        box.SetBackgroundColor(1.0, 1.0, 1.0)
        box.GetEntryTextProperty().SetColor(0.0, 0.0, 0.0)
        self._actors = [box]
        self._built = True
        self._applyState()

    def setSolidColor(self, r, g, b):
        pass

    def _applyState(self):
        for actor in self._actors:
            actor.SetVisibility(self._visible)
