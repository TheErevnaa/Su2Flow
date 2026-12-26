"""Let the surface editors offer, reopen and measure surfaces of Q and the vortex measures.

They are not arrays of the solution file, so the SU2 field lists do not have them.
Q is listed when the solution has SU2's own Q_Criterion or a velocity to derive Q
from. Lambda2, the swirling strength and helicity need the velocity.
"""
from functools import wraps

from . import desktop_volume as volume, vortex

KINDS = ("isoSurface", "isoClip")


def is_q(field):
    return getattr(field, "codeName", "") == "Q"


def array_of(field):
    """The array name of a computed field, else ''."""
    return "Q" if is_q(field) else vortex.ARRAYS.get(getattr(field, "codeName", ""), "")


def q_field():
    from su2flow_ui.base.field import Q
    return Q


def possible(window):
    """Whether the selected zone has what Q is made from. Its values are checked on use."""
    import su2_results
    from .graphic_vectors import has_velocity
    block = window.su2_blocks.get(su2_results.region(window))
    if not block:
        return False
    grid = block["internalMesh"].dataSet
    points = grid.GetPointData()
    own = points.GetArray("Q_Criterion")
    if own is not None and own.GetNumberOfComponents() == 1:
        return True
    return bool(grid.GetNumberOfCells()) and has_velocity({points.GetArrayName(i) for i in range(points.GetNumberOfArrays())})


def listed(window):
    """The computed fields the selected zone allows."""
    import su2_results
    from .result_fields import computed
    from .graphic_vectors import has_velocity
    if not possible(window):
        return []
    points = window.su2_blocks[su2_results.region(window)]["internalMesh"].dataSet.GetPointData()
    velocity = has_velocity({points.GetArrayName(i) for i in range(points.GetNumberOfArrays())})
    return [q_field(), *(computed(window) if velocity else ())]


def chosen(editor):
    """The editor describes a surface of a computed field of an SU2 result."""
    if editor._kind not in KINDS or "field" not in editor._edits or volume._active() is None:
        return False
    return bool(array_of(editor.edit("field").currentData()))


def offer(combo, fields=None):
    """List the computed fields in a combo. A saved one marked unavailable is selected again.

    Returns True when the selection was restored. Emits no signal."""
    from PySide6.QtCore import QSignalBlocker
    have = {array_of(combo.itemData(i)) for i in range(combo.count())}
    fields = [f for f in ([q_field()] if fields is None else fields) if array_of(f) not in have]
    if not fields:
        return False
    lost = array_of(getattr(combo, "_su2_missing", None))
    saved = bool(lost) and lost in map(array_of, fields)
    with QSignalBlocker(combo):
        if saved:
            for i in reversed(range(combo.count())):
                if combo.itemData(i) is None:
                    combo.removeItem(i)
            combo._su2_missing = None
        for field in fields:
            combo.addItem(field.text, field)
            if saved and array_of(field) == lost:
                combo.setCurrentIndex(combo.count() - 1)
    return saved


def with_q(fields, more=None):
    """An SU2 field list with the computed fields before the coordinate."""
    fields = list(fields)
    have = set(map(array_of, fields))
    more = [f for f in ([q_field()] if more is None else more) if array_of(f) not in have]
    at = next((i for i, f in enumerate(fields) if f.codeName == "Coordinate"), len(fields))
    return fields[:at] + more + fields[at:]


async def region_frame(window, name, time=None):
    """The selected zone of the prepared frame at ``time``, with the computed field ``name``."""
    import su2_results
    block = await volume.frame_with(window, await volume._raw_ahead(window, time), name)
    if len(window.su2_blocks) < 2:
        return block
    from su2flow_ui.base.graphic.graphic import regionView
    return regionView(block, su2_results.region(window))


class QMesh:
    """What the preview cuts. FoamFlow awaits ``mesh()`` when the result has one."""

    def __init__(self, window, name="Q"):
        self.window, self.name = window, name

    async def mesh(self):
        return await region_frame(self.window, self.name)


class ExportQ:
    """A block to export, still without the computed field. The surface asks for it when it is built."""

    def __init__(self, block, dimension, name="Q"):
        self.block, self.dimension, self.name = block, dimension, name

    async def mesh(self):
        from .held_volume import on_worker
        from .prepared_volume import prepare
        return await on_worker(prepare, self.block, self.dimension, self.name == "Q", (), self.name != "Q")


def _install_surfaces():
    """Let the iso surfaces wait for the Q of an export, off the window thread."""
    from su2flow_ui.base.scaffold.iso_clip import IsoClipScaffold
    from su2flow_ui.base.scaffold.iso_surface import IsoSurface

    def waiting(build):
        @wraps(build)
        async def surface(draft, block):
            return await build(draft, await block.mesh() if isinstance(block, ExportQ) else block)
        surface.su2_waits = True
        return surface
    for cls in (IsoSurface, IsoClipScaffold):
        if not getattr(cls.getDataSet, "su2_waits", False):
            cls.getDataSet = waiting(cls.getDataSet)


async def point_range(window, field, component, time=None):
    """(min, max) of a field's point values in the selected zone."""
    from su2flow_ui.base.constants import FieldType, VectorComponent
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    from su2flow_ui.volume_ops import scaffold_ops
    index = None
    if field.type == FieldType.VECTOR:
        index = {VectorComponent.X: 0, VectorComponent.Y: 1, VectorComponent.Z: 2}.get(component, "magnitude")
    mesh = await region_frame(window, array_of(field), time)
    value = (await scaffold_ops.run("field.range", dict(field=getSolverFieldName(field), component=index,
                                                        points=True), mesh)).value
    if value.get("min") is None or value.get("max") is None:
        raise ValueError(f"The solution has no finite {field.text} values.")
    return float(value["min"]), float(value["max"])


def _install_lists():
    from su2flow_ui.services.results_api import scaffolds
    from su2flow_ui.view.results.scaffolds import iso_clip_dialog, iso_surface_dialog as dialog

    def more():
        window = volume._active()
        return listed(window) if window is not None else []

    offered, api, load = dialog.getAvailableFields, scaffolds._available_fields, iso_clip_dialog.loadFieldsComboBox
    ranged = dialog._fieldPointRange

    @wraps(offered)
    def fields(includeCoordinate=False):
        return with_q(offered(includeCoordinate), more())

    def api_fields():
        return with_q(api(), more())

    @wraps(load)
    def fill(combo):
        load(combo)
        offer(combo, more())

    @wraps(ranged)
    async def limits(timeValue, field, fieldComponent):
        window = volume._active()
        # An untimed solution has no time the base could read.
        if window is None or getattr(window, "su2_frames", None):
            return await ranged(timeValue, field, fieldComponent)
        return await point_range(window, field, fieldComponent)

    dialog.getAvailableFields = fields
    dialog._fieldPointRange = limits
    scaffolds._available_fields = api_fields
    iso_clip_dialog.loadFieldsComboBox = fill


def _install_editor():
    import su2_results
    from su2flow_ui.app import app
    from su2flow_ui.view.results.workspace.surface_editor import SurfaceEditor as Editor
    from su2flow_ui.view.results.workspace.surface_editor_preview import SurfaceEditorPreview as Preview
    from . import desktop_surface_actions as actions

    make, compute, save, stats = Editor._makeInput, Editor.computeRange, Editor.saveAsync, Editor.computeStatsAsync
    mesh_of, export_mesh, refresh = Preview._mesh, actions._mesh, su2_results.fields

    @wraps(make)
    def make_input(editor, key, wkind, extra):
        made = make(editor, key, wkind, extra)
        window = volume._active()
        if wkind == "field" and editor._kind in KINDS and window is not None:
            offer(made[0], listed(window))
        return made

    @wraps(compute)
    def compute_range(editor):
        if not chosen(editor):
            return compute(editor)
        # Never read the displayed graphic: its volume may not have Q.
        return editor._run(editor.computeRangeAsync())

    @wraps(save)
    async def save_async(editor):
        if chosen(editor) and not editor.validate():
            try:
                # From here every prepared frame has the field, so a graphic can draw the surface.
                await volume.require(app.window, None, array_of(editor.edit("field").currentData()))
            except ValueError as exc:
                editor._refuse(str(exc))
                return False
        return await save(editor)

    @wraps(stats)
    async def compute_stats(editor, mesh=None):
        if mesh is None and chosen(editor):
            mesh = await region_frame(app.window, array_of(editor.edit("field").currentData()))
        return await stats(editor, mesh)

    @wraps(mesh_of)
    def preview_mesh(preview):
        mesh = mesh_of(preview)
        if mesh is None or preview._meshOf is not None or not chosen(preview._editor):
            return mesh
        return QMesh(app.window, array_of(preview._editor.edit("field").currentData()))

    @wraps(export_mesh)
    def surface_mesh(blocks, zone, kind, draft):
        block = export_mesh(blocks, zone, kind, draft)
        name = array_of(getattr(draft, "field", None))
        if kind in KINDS and name:
            return ExportQ(block, volume.dimension(app.window), name)
        return block

    @wraps(refresh)
    def refresh_fields(window, data):
        result = refresh(window, data)
        if window is not app.window or not su2_results.active(window) or not possible(window):
            return result
        for editor in window.findChildren(Editor):
            if editor._kind in KINDS and not editor._loading and "field" in editor._edits:
                if offer(editor.edit("field"), listed(window)):
                    editor._refreshRows()
                    editor._changed()
        return result

    Editor._makeInput = make_input
    Editor.computeRange = compute_range
    Editor.saveAsync = save_async
    Editor.computeStatsAsync = compute_stats
    Preview._mesh = preview_mesh
    actions._mesh = surface_mesh
    su2_results.fields = refresh_fields


def install():
    _install_lists()
    _install_surfaces()
    _install_editor()
