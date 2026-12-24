# -*- coding: utf-8 -*-
"""The zones of the open SU2 mesh that the zone surfaces can draw. No Qt."""
from __future__ import annotations

from typing import List


def meshZones(window=None) -> List[str]:
    """Zone names of a loaded multizone mesh, in file order. A single-zone mesh has none to tell apart."""
    import su2_results
    if window is None:
        from su2flow_ui.app import app
        window = app.window
    if not su2_results.active(window):
        return []
    names = list(getattr(window, 'su2_blocks', None) or ())
    return names if len(names) > 1 else []
