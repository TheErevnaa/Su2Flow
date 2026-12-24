"""Scope the existing polygon tools to one SU2 dataset per scalar overlay."""

import numpy as np
from vtkmodules.vtkFiltersGeometry import vtkDataSetSurfaceFilter

from su2flow_ui.view.results.graphics import viewport_geometry as geo


def active_overlay(window, controller):
    """Only the SU2 scalar shown on the mesh canvas, never a saved graphic."""
    props = getattr(window, "su2_props", None)
    if not props or controller.graphic() is not None or controller._owner is not window.renderingView():
        return None
    actor = props[0]
    if not actor.GetVisibility() or not controller.renderer().HasViewProp(actor):
        return None
    return actor


def visible_target(controller, actor, moving=False):
    data = actor.GetMapper().GetInput()
    if not data.GetNumberOfCells() or data.GetCell(0).GetCellDimension() != 3:
        return data
    # The original setup renderer also contains wireframe boundary actors.
    # Use the actual scalar's exterior once, retaining the parent cell fields.
    cached = getattr(controller, "_su2_surface", None)
    key = (data.GetAddressAsString(""), data.GetMTime(), moving)
    if cached is None or cached[0] != key:
        surface = vtkDataSetSurfaceFilter()
        surface.SetInputData(data)
        if moving:
            name = '_su2_motion_point'
            while data.GetPointData().HasArray(name):
                name += '_'
            surface.PassThroughPointIdsOn()
            surface.SetOriginalPointIdsName(name)
        surface.Update()
        poly = surface.GetOutput()
        signature = None
        if moving:
            # A surface filter can renumber faces independently of volume cells.
            # Verify their ordered source vertices before transferring a selection.
            from hashlib import sha256
            from vtkmodules.util.numpy_support import vtk_to_numpy
            digest = sha256()
            arrays = poly.GetPointData()
            original = vtk_to_numpy(arrays.GetArray(name))
            polys = poly.GetPolys()
            digest.update(vtk_to_numpy(polys.GetOffsetsArray()))
            digest.update(original[vtk_to_numpy(polys.GetConnectivityArray())])
            signature = digest.digest()
            arrays.RemoveArray(name)
        controller._su2_surface = (key, poly, signature)
    return controller._su2_surface[1]


def reset_zone(window):
    """A transient area selection belongs to the zone supplying its cell IDs."""
    from su2flow_ui.view.results.graphics.viewport_interaction import toolsOf

    controller = toolsOf(window.renderingView())
    if controller is None or controller.graphic() is not None:
        return
    controller.clearSelection()
    controller.clearMeasurements()
    controller._su2_surface = None
    controller._su2_selection = None


def _selection_key(target, visible, actor):
    transform = None
    if actor is not None:
        matrix = actor.GetMatrix()
        transform = (actor.GetAddressAsString(""),
                     tuple(matrix.GetElement(i, j) for i in range(4) for j in range(4)))
    # A direct edit of an offsets/connectivity array may not propagate its
    # modification time to the enclosing vtkPolyData.
    topology = ()
    if target.IsA("vtkPolyData"):
        topology = tuple((a.GetConnectivityArray().GetMTime(), a.GetOffsetsArray().GetMTime())
                         for a in (target.GetVerts(), target.GetLines(), target.GetPolys(), target.GetStrips())
                         if a.GetNumberOfCells())
    return visible, target.GetAddressAsString(""), target.GetMTime(), topology, transform


def selected(controller, polygon, target, visible, add, actor, window=None):
    """Use original screen-space selection, unioning cell IDs before extraction."""
    from su2flow_ui.view.results.graphics.viewport_interaction import TOOL_SELECT_RECT, TOOL_SELECT_POLYGON

    if controller._tool in (TOOL_SELECT_RECT, TOOL_SELECT_POLYGON):
        controller.cancelTool()
    previous = getattr(controller, "_su2_selection", None)
    combine = add and controller.selection is not None
    if combine and (not previous or previous[0] != _selection_key(target, visible, actor)
                    or previous[1] != id(controller.selection)):
        raise ValueError("Start a new selection after changing the dataset or visibility mode.")
    renderer = controller.renderer()
    depth = None
    if visible:
        renderer.GetRenderWindow().Render()
        depth = geo.zBuffer(renderer)
        if depth is None:
            raise ValueError("The current viewport has no depth buffer for visible-only selection.")
    ids = geo.selectCellIds(renderer, target, polygon, visible, depth)
    if visible and actor is not None and ids.size:
        planes = actor.GetMapper().GetClippingPlanes()
        if planes is not None:
            centres = geo.cellCentres(target)
            for i in range(planes.GetNumberOfItems()):
                plane = planes.GetItem(i)
                ids = ids[(centres[ids] - plane.GetOrigin()) @ plane.GetNormal() >= 0]
    if combine:
        ids = np.union1d(previous[2], ids)
    data = geo.extractCells(target, ids) if ids.size else None
    controller._releaseSelection()
    controller.selection = data
    # vtkExtractCells itself can advance the input points' modification time.
    controller._su2_selection = (_selection_key(target, visible, actor), id(data), ids) if data is not None else None
    if (window is not None and data is not None and getattr(getattr(window, 'su2_solution', None), 'moving', False)
            and not getattr(window, 'su2_surface_view', None) and getattr(window, 'su2_frames', None)):
        import su2_results
        region = su2_results.region(window)
        internal = window.su2_blocks[region]['internalMesh'].dataSet
        cache = getattr(controller, '_su2_surface', None)
        if target is internal or (visible and cache and cache[1] is target and cache[2] is not None):
            signature = None if target is internal else cache[2]
            controller._su2_selection += ((window._su2_motion_scope, region, signature),)
    controller.highlight.showCells(data)
    controller.refresh()
    controller.selectionChanged.emit(data)
    controller._tell(controller.tr("{} cells selected").format(len(ids)))
    controller._showSelection()
    return data


def follow_frame(window):
    """Keep the selected physical cells, not their previous values or screen pixels."""
    from su2flow_ui.view.results.graphics.viewport_interaction import toolsOf
    import su2_results

    controller = toolsOf(window.renderingView())
    state = getattr(controller, '_su2_selection', None)
    if (not state or len(state) != 4 or id(controller.selection) != state[1]
            or controller.graphic() is not None):
        return
    key, _, ids, binding = state
    token, region, signature = binding
    visible = key[0]
    actor = active_overlay(window, controller)
    if (token is not window._su2_motion_scope or region != su2_results.region(window)
            or (visible and actor is None)):
        controller.clearSelection()
        controller._su2_selection = None
        controller._tell(controller.tr('Select cells again on the current mesh.'))
        return
    target = window.su2_blocks[region]['internalMesh'].dataSet
    if visible:
        target = visible_target(controller, actor, moving=True)
        if signature is not None and controller._su2_surface[2] != signature:
            controller.clearSelection()
            controller._su2_selection = None
            controller._tell(controller.tr('The surface changed. Select faces again.'))
            return
    data = geo.extractCells(target, ids)
    controller.selection = data
    controller._su2_selection = (_selection_key(target, visible, actor), id(data), ids, binding)
    controller.highlight.showCells(data)
    if controller._selectionDialog is not None:
        controller._selectionDialog.setSummary(*controller.selectionSummary())
    controller.selectionChanged.emit(data)
    controller.refresh()
