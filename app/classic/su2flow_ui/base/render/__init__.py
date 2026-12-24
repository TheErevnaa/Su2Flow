# -*- coding: utf-8 -*-
"""FOAMFlow rendering pipeline foundation (Results overhaul, Phase R1).

Pure-VTK package: NO Qt imports allowed anywhere in su2flow_ui.base.render.
The Qt layer (su2flow_ui/view/results/*) adapts these classes to widgets.

Model (simplified ParaView):
    source (vtkAlgorithm / vtkDataObject) -> [filters] -> mapper -> actor(s)

Modules:
    pipeline_item  DisplayItemBase and the filter-chain plumbing
    sources        Seed generation, sets-VTK reader, streamline tracer,
                   Lagrangian (particle) reader
    filters        Clip / Threshold / IsoVolume / Tube / Glyph / BandedContour
    scene          SceneManager: renderer-level state (color bars, triad,
                   background, transform repeats)
    animation      TimeClock (pure logic; the Qt layer provides the timer)
    exporters      screenshot / video / CSV / VTP writers
"""

from su2flow_ui.base.render.pipeline_item import DisplayItemBase, FilterChain
from su2flow_ui.base.render.animation import TimeClock
