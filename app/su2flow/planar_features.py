"""Feature edges and pathline seed handles for flat SU2 cases.

Companion of ``planar_view``. The base makes feature edges from faces, so the
line markers of a 2D mesh had none, and its seed handles can leave the sheet.
"""
import logging

from .planar_view import flat_case, only_lines

logger = logging.getLogger(__name__)


def edges_with_lines(original):
    """``featureEdgesOf`` that returns a line surface as its own feature edges."""
    def feature_edges(data):
        if not only_lines(data):
            return original(data)
        from vtkmodules.vtkCommonDataModel import vtkPolyData
        bare = vtkPolyData()
        bare.CopyStructure(data)
        return bare
    feature_edges.su2_flat = True
    return feature_edges


def on_sheet(before, after):
    """The changed seed points of ``after`` put back at the z of ``before``."""
    fixed = {}
    for key in ('p1', 'p2'):
        old, new = before.get(key), after.get(key)
        if old is not None and new is not None and new[2] != old[2]:
            fixed[key] = (new[0], new[1], old[2])
    return fixed


def keep_seeds(moved, finished, flat):
    """Wrap the two drag callbacks of ``SeedHandles``."""
    def move(handles, *args):
        # The shared plane handle is already kept in the sheet by planar_view.
        hold = not handles._busy and handles.handleKind() in ('point', 'line', 'sphere') and flat()
        before = handles._panel.seedGeometry() if hold else None
        moved(handles, *args)
        after = handles._panel.seedGeometry() if before is not None else None
        fixed = on_sheet(before, after) if after is not None else {}
        if fixed:
            handles._busy = True
            try:
                handles._panel.setSeedGeometry(**fixed)
            finally:
                handles._busy = False
            handles._updateMarker()

    def finish(handles, *args):
        finished(handles, *args)
        if flat():
            handles.sync()              # the handle goes to the place that was kept
    move.su2_flat = True
    return move, finish


def install():
    from su2flow_ui.mesh import mesh_model
    from su2flow_ui.mesh import polymesh_loader
    from su2flow_ui.view.results.workspace.seed_handles import SeedHandles
    if not getattr(mesh_model.featureEdgesOf, 'su2_flat', False):
        wrapped = edges_with_lines(mesh_model.featureEdgesOf)
        mesh_model.featureEdgesOf = wrapped
        polymesh_loader.featureEdgesOf = wrapped
    if not getattr(SeedHandles._moved, 'su2_flat', False):
        SeedHandles._moved, SeedHandles._dragFinished = keep_seeds(
            SeedHandles._moved, SeedHandles._dragFinished, flat_case)
