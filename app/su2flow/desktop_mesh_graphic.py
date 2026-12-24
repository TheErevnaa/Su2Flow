"""Bind classic boundary scaffolds to the SU2 snapshot being rendered."""

from functools import wraps

from vtkmodules.vtkCommonDataModel import (
    vtkCompositeDataSet,
    vtkMultiBlockDataSet,
    vtkPolyData,
)


def _children(group):
    if not isinstance(group, vtkMultiBlockDataSet):
        raise ValueError("The SU2 graphic has no matching boundary group.")
    children = {}
    for i in range(group.GetNumberOfBlocks()):
        if group.HasMetaData(i):
            key = group.GetMetaData(i).Get(vtkCompositeDataSet.NAME())
            if key in children:
                raise ValueError(f"Ambiguous SU2 graphic block {key!r}.")
            children[key] = group.GetBlock(i)
    return children


def _pairs(blocks, snapshot, markers):
    """Translate only a verified single-region root. Never match by marker alone across zones."""
    root = _children(snapshot)
    flat = len(blocks) == 1 and "boundary" in root
    groups = {}
    pairs = []
    for region, name in markers:
        if flat and region == "":
            region = next(iter(blocks))
        if region not in blocks:
            raise ValueError(f"Region {region!r} is unavailable in the SU2 graphic.")
        if region not in groups:
            node = root if flat else _children(root.get(region))
            groups[region] = _children(node.get("boundary"))
        patch = groups[region].get(name)
        actor = blocks[region]["boundary"].get(name)
        if actor is None or not isinstance(patch, vtkPolyData):
            raise ValueError(
                f"Boundary {name!r} is unavailable in SU2 region {region!r}."
            )
        expected = actor.dataSet
        if (
            patch.GetNumberOfCells() != expected.GetNumberOfCells()
            or patch.GetNumberOfPoints() != expected.GetNumberOfPoints()
        ):
            raise ValueError(
                f"Boundary {name!r} has changed since the SU2 mesh was loaded."
            )
        pairs.append(("" if flat else region, name))
    return pairs


def _default_geometry(graphic):
    items = list(graphic.displayItems.values())
    return (
        graphic.renderOptions.get("mesh.display") == "true"
        and bool(items)
        and all(item.itemType == "mesh" and item.solidColor for item in items)
    )


async def _planar_mesh(mesh):
    """Every element of a planar mesh, as the surface the graphic draws.

    The process that holds the cells builds it: this one, or the data server."""
    from su2flow_ui.volume_ops import client
    ref = client.refOf(mesh)
    bounds = ref.GetBounds()
    # Any margin does: the box only has to hold every cell centre.
    pad = max(high - low for low, high in zip(bounds[::2], bounds[1::2])) or 1.0
    result = await client.request("scaffold.region", dict(
        method="box", boxMin=[low - pad for low in bounds[::2]],
        boxMax=[high + pad for high in bounds[1::2]]), ref)
    return result.value


def _whole_region(window, scaffold):
    from su2flow_ui.commands.workspace.objects_vf4 import MESH_DISPLAY_SCAFFOLD_NAME
    from su2flow_ui.coredb.boundary_db import BoundaryDB

    if getattr(scaffold, "name", None) != MESH_DISPLAY_SCAFFOLD_NAME:
        return False
    all_markers = {
        (region, name)
        for region, block in window.su2_blocks.items()
        for name in block["boundary"]
    }
    selected = {
        (BoundaryDB.getBoundaryRegion(bcid), BoundaryDB.getBoundaryName(bcid))
        for bcid in scaffold.boundaries
    }
    return (
        bool(selected)
        and selected == all_markers
        and len(selected) == len(scaffold.boundaries)
    )


def install():
    import su2_results
    from su2flow_ui.app import app
    from su2flow_ui.base.scaffold.boundary_scaffold import (
        BoundaryScaffold,
        collectBoundaryMesh,
    )
    from su2flow_ui.coredb.boundary_db import BoundaryDB

    original = BoundaryScaffold.getDataSet
    if getattr(original, "su2_boundaries", False):
        return

    @wraps(original)
    async def data(scaffold, mBlock):
        window = app.window
        if getattr(window, "su2_document", None) is None:
            return await original(scaffold, mBlock)
        if not su2_results.active(window):
            raise ValueError(
                "Load an SU2 mesh in this project before displaying its boundaries."
            )
        try:
            markers = [(BoundaryDB.getBoundaryRegion(bcid), BoundaryDB.getBoundaryName(bcid))
                       for bcid in scaffold.boundaries]
        except LookupError as exc:
            raise ValueError("A selected boundary was removed. Reopen the boundary group.") from exc
        labels = [f"{region}:{name}" if region else name for region, name in markers]
        if labels != list(scaffold._boundaryNames):
            raise ValueError("A selected boundary changed. Reopen the boundary group.")
        pairs = _pairs(window.su2_blocks, mBlock, markers)
        # Use the actual requested time's coordinates and fields. The active window
        # can display another frame while a graphic or export is being prepared.
        return await collectBoundaryMesh(mBlock, pairs)

    data.su2_boundaries = True
    BoundaryScaffold.getDataSet = data

    import sys
    from su2flow_ui.base.graphic import graphic as graphics
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB

    from . import desktop_volume, graphic_vectors
    desktop_volume.install()
    graphic_vectors.install()
    read = graphics.readGraphicMesh     # now with the check for a missing field and the vortex measures
    from su2flow_ui.base.graphic import colour_sharing
    from su2flow_ui.view.results.graphics import time_playback
    from su2flow_ui.view.results.graphics.graphic_view import VisualReportView

    lookup = VisualReportView._updateLookupTable

    @wraps(lookup)
    def update_lookup(view, graphic=None, lookupTable=None, scalarBarActor=None):
        current = graphic or view._graphic
        if current is not None and su2_results.active(app.window):
            from su2flow_ui.base.graphic.graphic_kind import kindOf

            # Switching Node Values updates the mapper before the cached min/max.
            # Resolve the same association for the live contour and on reopen. A
            # shared scale, an all-times range and playback keep their own range.
            if (kindOf(current) == "contour" and not current.useCustomRange
                    and (current.renderOptions or {}).get("colormap.range") != "global"
                    and not colour_sharing.groupOf(current)
                    and time_playback.rangeWhilePlaying(current) is None):
                current.rangeMin, current.rangeMax = current.getValueRange(
                    current.useNodeValues, current.relevantScaffoldsOnly)
        return lookup(view, graphic, lookupTable, scalarBarActor)

    VisualReportView._updateLookupTable = update_lookup

    @wraps(read)
    async def render_mesh(graphic, time=None, scaffolds=None):
        mesh = await read(graphic, time, scaffolds)
        window = app.window
        if not su2_results.active(window):
            return mesh
        from su2flow_ui.case_io.solver_field import getSolverFieldName
        if graphic.field is not None and getSolverFieldName(graphic.field) == "p":     # None: the bare mesh of a plane
            error = graphic_vectors.pressure_missing(mesh.internalMesh)
            if error:
                raise ValueError(error)
        if not _default_geometry(graphic):
            return mesh
        # Only default the original option. Explicitly chosen visibility survives.
        graphic.renderOptions.setdefault("colormap.show", "false")
        if not all(zone.ndime == 2 for zone in window.su2_geometry[1].zones):
            return mesh
        for uid, item in graphic.displayItems.items():
            if (
                mesh.dataSets.get(uid) is not None
                and item.properties.get("mesh.display") == "true"
                and _whole_region(window, ScaffoldsDB().findScaffold(uid))
            ):
                # The scaffold stays boundary-only. Replace just the factory
                # graphic's materialized view for this frame, keeping the native
                # field arrays and original styling, filters and selection tools.
                mesh.dataSets[uid] = await _planar_mesh(mesh)
        return mesh

    graphics.readGraphicMesh = render_mesh
    dialog = sys.modules.get("su2flow_ui.view.results.graphics.graphic_dialog")
    if dialog is not None:      # it keeps its own name for the reader, also for one that was wrapped before
        dialog.readGraphicMesh = render_mesh

    from . import desktop_graphic_coordinates
    desktop_graphic_coordinates.install()
