"""Spatial SU2 contour and vector support for one steady solution without a clock."""

from contextvars import ContextVar
from dataclasses import dataclass, replace
from hashlib import sha256
from core.source_store import StoredBytes, digest_of
from .boundary_names import shown
from .result_fields import HIDDEN, SOURCE as DRAWN_FROM, arrays, grids
import re
from uuid import UUID
from .graphic_results import MESH, mesh_identity

SOURCE = "su2.snapshot"
MARKER = "snapshot"
COORDINATE = "Coordinate"
RELOAD = "Reload the matching result and mesh."
NO_TIME = "An imported snapshot has no recorded time."
REPLAY = ContextVar("su2_snapshot_replay", default=None)


STATUS = "results.graphics.contour.snapshot_status"
SELECT = "results.graphics.contour.select_snapshot"
FLOW_STATUS = "results.graphics.flow.snapshot_status"
FLOW_SELECT = "results.graphics.flow.select_snapshot"
FLOW_CREATE = "results.graphics.flow.create_snapshot_vectors"
DIGEST = r"^[0-9a-f]{64}$"


class SnapshotError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def identity(w):
    """Bind to exact source bytes. Cache only while that immutable import remains."""
    solution = w.su2_solution
    zones = getattr(solution, "sources", None)      # one file per zone, else one file
    payload = solution[1]
    contents = [raw for _, _, raw in zones] if zones is not None else [payload]
    mesh = getattr(w, "su2_raw_mesh", None)
    if (
        not isinstance(mesh, (bytes, StoredBytes))
        or not mesh
        or not contents
        or any(not isinstance(raw, bytes) or not raw for raw in contents)
    ):
        raise SnapshotError("snapshot_source_changed", RELOAD)
    cached = getattr(w.su2_snapshot, "_su2_digest", None)
    if cached and cached[0] is mesh and cached[1] is payload:
        return cached[2]
    parts = [bytes.fromhex(digest_of(raw)) for raw in (mesh, *contents)]
    if zones is not None:
        parts += [str(name).encode("utf8") + b"\0" for name, _, _ in zones]
    digest = sha256(b"".join(parts)).hexdigest()
    w.su2_snapshot._su2_digest = (mesh, payload, digest)
    return digest


def standalone(w):
    """One steady solution is loaded: one file, or one file for each zone."""
    import su2_results
    from .project_store import ZoneSnapshot

    raw = getattr(w, "su2_solution", None)
    if isinstance(raw, ZoneSnapshot):
        zones = len(raw.sources)
        if raw.frames or zones < 2:
            return False
    elif type(raw) is tuple and len(raw) == 2:
        zones = 1
    else:
        return False
    return (
        not getattr(w, "su2_frames", None)
        and su2_results.active(w)
        and len(w.su2_geometry[1].zones) == zones
        and len(getattr(w, "su2_blocks", {})) == zones
        and getattr(w, "su2_snapshot", None) is not None
    )


def source_of(window, name):
    """The SU2 array behind the array ``name`` that a graphic draws."""
    if name == "coord":
        return COORDINATE
    if name == "Q" and "Q_Criterion" not in arrays(grids(window)):
        return "Velocity"
    from .vortex import NAMES
    if name in NAMES:
        return "Velocity"
    return DRAWN_FROM.get(name, name)


def _usable(grid, name):
    """The volume has one value per point (or cell) of this array."""
    if not grid.GetNumberOfPoints() or not grid.GetNumberOfCells():
        return False
    if name in HIDDEN:
        return False
    if name == COORDINATE:
        return True
    array = grid.GetPointData().GetArray(name)
    if array is not None:
        parts = (2, 3) if name == "Velocity" else (1, 2, 3)
        return array.GetNumberOfComponents() in parts and array.GetNumberOfTuples() == grid.GetNumberOfPoints()
    if name == "Velocity":
        from .graphic_vectors import has_velocity
        data = grid.GetPointData()
        if has_velocity({data.GetArrayName(i) for i in range(data.GetNumberOfArrays())}):
            return True
    array = grid.GetCellData().GetArray(name)
    return array is not None and array.GetNumberOfTuples() == grid.GetNumberOfCells()


NO_FIELD = object()


@dataclass(frozen=True)
class SnapshotContext:
    window: object
    snapshot: object
    field: str
    source: str
    time: None = None

    def verify(self):
        w = self.window
        if (
            not standalone(w)
            or w.su2_snapshot is not self.snapshot
            or identity(w) != self.source
        ):
            raise SnapshotError("snapshot_source_changed", RELOAD)
        if self.field is NO_FIELD:      # a mesh picture uses no field (A45)
            return self
        if not self.field or not any(_usable(grid, self.field) for grid in grids(w)):
            raise SnapshotError(
                "snapshot_field_unavailable",
                f"{self.field or 'This field'} is not in the loaded result.",
            )
        return self


def context(w, field):
    if not standalone(w):
        return None
    return SnapshotContext(w, w.su2_snapshot, field, identity(w)).verify()


def tagged(graphic):
    return bool(
        graphic
        and (
            getattr(graphic, "time", None) == MARKER
            or SOURCE in getattr(graphic, "renderOptions", {})
        )
    )


def match(graphic, field=None):
    from su2flow_ui.app import app
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    from .graphic_results import follow

    if not tagged(graphic) or follow(graphic, app.window):
        return None
    if (
        not standalone(app.window)
        or graphic.time != MARKER
        or graphic.renderOptions.get(SOURCE) != identity(app.window)
    ):
        raise SnapshotError("snapshot_source_changed", RELOAD)
    if field is None and graphic.renderOptions.get("mesh.display") == "true":
        return SnapshotContext(app.window, app.window.su2_snapshot, NO_FIELD, identity(app.window)).verify()
    key = getSolverFieldName(field if field is not None else graphic.field)
    from su2flow_ui.base.graphic.graphic_kind import kindOf

    ctx = context(app.window, source_of(app.window, key))
    if kindOf(graphic) in ("vectors", "pathlines"):
        vector = getSolverFieldName(graphic.vectorField)
        if vector == "U":
            _velocity_context(app.window)
        elif kindOf(graphic) == "pathlines":
            raise SnapshotError(
                "snapshot_field_unavailable", "Select Velocity as the vector field."
            )
        else:
            context(app.window, source_of(app.window, vector))
    if kindOf(graphic) == "pathlines":
        steady_only(graphic)
    return ctx


def refusal(graphic):
    """Why the loaded result cannot draw this saved graphic. None when it can."""
    from su2flow_ui.app import app

    try:
        match(graphic)
    except ValueError as error:
        from .result_fields import missing

        lost = missing(app.window, graphic.field, graphic.region) if standalone(app.window) else ""
        return lost or str(error)
    return None


def beside(current, graphic):
    """Why ``graphic`` cannot be laid over ``current``. None when it can. The mesh has no time: it fits every result."""
    problem = refusal(graphic)
    if problem or current is None:
        return problem
    if refusal(current):
        return "The graphic on the view belongs to another result. Show this one alone first."
    from su2flow_ui.base.graphic.graphic_kind import findMeshDisplayGraphic

    if tagged(current) != tagged(graphic) and findMeshDisplayGraphic((current, graphic)) is None:
        return "One of the two graphics has recorded times, the other has none."
    return None


def steady_only(graphic):
    """Tracing through written times needs a recorded series."""
    from su2flow_ui.base.render.unsteady_pathlines import settings

    for item in getattr(graphic, "displayItems", {}).values():
        if settings(getattr(item, "properties", None) or {}).unsteady:
            raise SnapshotError(
                "snapshot_no_time",
                NO_TIME + " Choose steady streamlines or load a time series.",
            )


def install():
    from su2flow import desktop_contour_api

    if getattr(desktop_contour_api.create_contour, "_su2_snapshot", False):
        return
    _install_reader()
    _install_editor()
    _install_view()
    _install_recipes()


def _snapshot_api(api, ctx, preset):
    """A request-scoped builder, retaining all other GraphicsAPI guards."""

    class Current(type(api)):
        def _preconditions(self, kind):
            issues = super()._preconditions(kind)
            if kind == preset and ctx.verify() and not self.api.context.times():
                return [e for e in issues if e["code"] != "no_time"]
            return issues

        def _new_graphic(self, *args, **kwargs):
            graphic = super()._new_graphic(*args, **kwargs)
            graphic.time = MARKER
            graphic.renderOptions[SOURCE] = ctx.verify().source
            graphic.renderOptions[MESH] = mesh_identity(ctx.window)
            return graphic

    return Current(api.api)


def _velocity_context(window):
    from .quantity_streamline import require_velocity

    ctx = context(window, "Velocity")
    if ctx is None:
        raise SnapshotError("snapshot_source_changed", RELOAD)
    problem = None
    for grid, zone in zip(grids(window), window.su2_geometry[1].zones):
        try:
            require_velocity(grid, zone.ndime)
            return ctx
        except ValueError as error:     # a solid zone has no velocity
            problem = problem or error
    raise SnapshotError("snapshot_field_unavailable", str(problem)) from None


def _install_reader():
    from su2flow_ui.app import app
    from su2flow import desktop_contour_api as contours
    from su2flow_ui.base.graphic import graphic as g, validation
    from su2flow_ui.view.results.graphics import graphic_dialog

    create, read = contours.create_contour, g.readGraphicMesh

    def build(api, field, name, ids, settings):
        drawn = field["name"] if isinstance(field, dict) else field
        ctx = context(app.window, source_of(app.window, drawn))
        if ctx is None:
            return create(api, field, name, ids, settings)

        return create(_snapshot_api(api, ctx, "contour"), field, name, ids, settings)

    async def mesh(graphic, time=None, scaffolds=None):
        ctx = match(graphic)
        if ctx is None:
            return await read(graphic, _state_time(app.window, time), scaffolds)
        if time not in (None, MARKER):
            raise SnapshotError("snapshot_no_time", NO_TIME)
        from .desktop_volume import cell_values, frame_async, require_q

        if g.getSolverFieldName(graphic.field) == "Q":
            await require_q(ctx.window, None)
        field = g.getSolverFieldName(g.COORDINATE)
        # The prepared copy carries U and p, as every other graphic read does.
        block = await cell_values(await frame_async(ctx.window, ctx.snapshot.GetOutput()))
        poly = g.regionView(await g.addCoordinateVector(block, field), graphic.region)
        inner = await g.collectInternalMesh(poly, (field,))
        data = {}
        for uid in (list(graphic.displayItems) if scaffolds is None else scaffolds):
            surface = g.ScaffoldsDB().findScaffold(uid)
            if surface is None:
                raise ValueError("Missing surface.")
            data[uid] = await surface.getDataSet(poly)
        ctx.verify()
        from .graphic_volume import graphic_mesh

        return await graphic_mesh(MARKER, graphic.region, poly, inner, data)

    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from .graphic_results import install as remember_result, read_again

    remember_result()

    async def update_all(db):
        # A graphic of another mesh stays as it is. It must not stop the loading of this one.
        for graphic in list(db.getVisualReports().values()):
            if refusal(graphic) is not None:
                continue
            await read_again(graphic)

    GraphicsDB.updatePolyMeshAll = update_all

    original_problems = validation.graphicProblems

    def problems(graphic):
        issues = original_problems(graphic)
        if not tagged(graphic):
            return issues
        try:
            match(graphic)
        except ValueError as exc:
            issues.append(
                validation.Problem("graphic.time", "snapshot_unavailable", str(exc))
            )
        return [
            p
            for p in issues
            if not (p.path == "graphic.time" and p.code == "not_a_number")
        ]

    build._su2_snapshot = True
    contours.create_contour = build
    g.readGraphicMesh = mesh
    if getattr(graphic_dialog, "readGraphicMesh", None) is read:
        graphic_dialog.readGraphicMesh = mesh
    validation.graphicProblems = problems


def _state_time(window, time):
    """The time to read. A graphic made with a series keeps its time when one steady solution
    replaces the series. That solution has a single state, held at 0."""
    import su2_results
    from su2flow.desktop_series import times

    steady = (
        su2_results.active(window)
        and getattr(window, "su2_solution", None) is not None
        and not times(window)["seconds"]
    )
    return "0" if steady else time


def _install_editor():
    from su2flow_ui.app import app
    import su2_results
    from su2flow.desktop_series import times
    from su2flow_ui.view.results.graphics import graphic_dialog as dialog
    from su2flow_ui.view.results.workspace import results_workspace_page as pages
    from su2flow_ui.view.results.workspace import graphic_editor, quick_graphic
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    from widgets import time_slider
    from PySide6.QtWidgets import QMessageBox

    confirm = pages._confirmGraphicTimeOnEdit

    def can_edit(page, graphic):
        try:
            if match(graphic):
                return True
            # A steady SU2 result has no list of times, so no time can be missing from it.
            untimed = su2_results.active(app.window) and not times(app.window)["seconds"]
            return untimed or confirm(page, graphic)
        except ValueError as exc:
            QMessageBox.warning(page, page.tr("Edit Graphic"), shown(exc))
            return False

    pages._confirmGraphicTimeOnEdit = can_edit
    old_load = graphic_editor.GraphicEditor.load

    def load(editor, ref, times=None, kind=None, customKind=None):
        if tagged(ref) and match(ref):
            times = [MARKER]
        return old_load(editor, ref, times, kind, customKind)

    graphic_editor.GraphicEditor.load = load
    orig_init = dialog.GraphicDialog.__init__

    def init(d, parent, graphic, times):
        return orig_init(d, parent, graphic, [MARKER] if match(graphic) else times)

    dialog.GraphicDialog.__init__ = init
    validate, build = dialog.GraphicDialog._valid, dialog.GraphicDialog._build

    async def valid(editor):
        if tagged(editor._graphic):
            try:
                field = editor._ui.field.currentData()
                if field is None:
                    raise ValueError("Select an imported snapshot field.")
                from su2flow_ui.base.graphic.graphic_kind import kindOf

                if (
                    kindOf(editor._graphic) == "vectors"
                    and editor._ui.vectorField.currentData() is None
                ):
                    raise ValueError("Select a vector field.")
                match(editor._graphic, field)
            except ValueError as exc:
                await dialog.AsyncMessageBox().critical(
                    editor, editor.tr("Snapshot"), shown(exc)
                )
                return False
        return await validate(editor)

    async def build_snapshot(editor, field, time, selected, progressDialog):
        if not tagged(editor._graphic):
            return await build(editor, field, time, selected, progressDialog)
        # The original editor commits its field only after Update returns.
        # Prepare aliases for the selected field on a detached read, never
        # temporarily mutate the displayed graphic. Q is computed from Velocity.
        from copy import copy
        from su2flow_ui.base.field import Q
        from su2flow_ui.base.graphic.graphic import readGraphicMesh

        if field == Q and await dialog.calculateCollateralField([field], [MARKER]):
            return dialog._FIELD_FAILED
        draft = copy(editor._graphic)
        draft.field = field
        ctx = match(draft)
        if not selected:
            return None
        result = await readGraphicMesh(draft, time, selected)
        ctx.verify()
        return result

    dialog.GraphicDialog._valid = valid
    dialog.GraphicDialog._build = build_snapshot
    with_unit = time_slider._withUnit
    time_slider._withUnit = lambda t: "Steady" if t == MARKER else with_unit(t)

    quick = quick_graphic.newQuickGraphic

    def make(preset, times, fields):
        if preset not in ("contour", "vectors") or times or not standalone(app.window):
            return quick(preset, times, fields)
        available = []
        for field in fields:
            try:
                context(app.window, source_of(app.window, getSolverFieldName(field)))
            except ValueError:
                continue
            available.append(field)
        if not available:
            raise ValueError("The loaded result has no field to display.")
        graphic = quick(preset, [MARKER], available)
        if preset == "vectors" and getSolverFieldName(graphic.vectorField) == "U":
            _velocity_context(app.window)
        graphic.renderOptions[SOURCE] = identity(app.window)
        return graphic

    quick_graphic.newQuickGraphic = make
    new = pages.ResultsWorkspacePage._newGraphic

    async def new_graphic(page, preset="custom"):
        if (
            preset not in ("contour", "vectors")
            or not standalone(app.window)
            or not page._userSurfaceCount()
        ):
            return await new(page, preset)
        try:
            graphic = make(preset, [], quick_graphic._availableFields())
        except ValueError as exc:
            return quick_graphic._warn(page, str(exc))
        if not pages.isClassicShell():
            return page._createInEditor(graphic, preset, [MARKER])
        editor = dialog.GraphicDialog(page, graphic, [MARKER])
        editor.creating = True
        editor.accepted.connect(
            lambda: page._startTask(page._commitGraphicCreated(graphic, preset))
        )
        page._showModeless(editor)

    pages.ResultsWorkspacePage._newGraphic = new_graphic


def _install_view():
    import su2_results
    from su2flow import desktop_series
    from su2flow_ui.view.results.workspace.graphics_viewport_host import (
        GraphicsViewportHost as Host,
    )
    from su2flow_ui.view.results.graphics.graphic_view import VisualReportView as View

    from .graphic_results import changed as invalidate

    publish = su2_results.publish

    def snapshot(window, blocks):
        publish(window, blocks)
        invalidate(window)

    su2_results.publish = snapshot
    series = desktop_series.publish_series

    def frames(window, frames, selected, solution, restore):
        series(window, frames, selected, solution, restore)
        invalidate(window)

    desktop_series.publish_series = frames
    show, add = Host.showGraphic, Host.addGraphic

    def display(host, graphic, force=False):
        problem = refusal(graphic)
        if problem:
            from su2flow_ui.view.results.graphics import results_notice

            results_notice.tell(f"{graphic.name}: {problem}", host)
            return False
        return show(host, graphic, force)

    def overlay(host, graphic):
        problem = beside(getattr(host.currentView(), "_graphic", None), graphic)
        if problem:
            from su2flow_ui.view.results.graphics import results_notice

            results_notice.tell(f"{graphic.name}: {problem}", host)
            return False
        return add(host, graphic)

    Host.showGraphic = display
    Host.addGraphic = overlay

    from su2flow_ui.view.results.graphics import graphic_view

    follow = graphic_view._followShownTime

    def follow_shown(view, graphic):
        """A steady result has no time to follow, and a mesh display beside it none to give."""
        if not tagged(getattr(view, "_graphic", None)) and not tagged(graphic):
            follow(view, graphic)

    graphic_view._followShownTime = follow_shown

    from su2flow import time_sync

    clock, move = View.timeController, View._applyGlobalGraphicTime

    def controller(view):
        if tagged(getattr(view, "_graphic", None)):
            return None
        return time_sync.watch(view, clock(view))

    async def set_time(view, value):
        if tagged(view._graphic) or any(map(tagged, view._overlayGraphics.values())):
            raise SnapshotError("snapshot_no_time", NO_TIME)
        applied = await move(view, value)
        time_sync.follow(view)
        return applied

    View.timeController = controller
    View._applyGlobalGraphicTime = set_time


def _install_recipes():
    from su2flow_ui.base.render import image_recipes_store as store
    from su2flow_ui.view.results.workspace.image_recipes import (
        WorkspaceRecipeBackend as Backend,
        RecipeEditor,
    )

    capture = Backend.recipeFor
    apply = Backend.apply
    resolve = store.resolveTime
    replay = REPLAY

    def recipe_for(backend, graphic=None, size=(1920, 1080), timeValue=None):
        recipe = capture(backend, graphic, size, timeValue)
        if not recipe or recipe.graphicUid.startswith("su2:mesh:"):
            return recipe
        current = graphic or backend._graphicFn(recipe.graphicUid)
        ctx = match(current)
        if ctx:
            if timeValue not in (None, "snapshot"):
                raise ValueError("The active graphic has no recorded time.")
            recipe.t = None
            recipe.camera = dict(
                recipe.camera or {},
                su2Snapshot={"id": recipe.graphicUid, "source": ctx.source},
            )
        return recipe

    def resolve_time(value, times, dirName=None):
        ctx = replay.get()
        if ctx is not None and value is None and not times:
            ctx.verify()
            return "snapshot"
        return resolve(value, times, dirName)

    async def apply_recipe(backend, recipe):
        marker = (recipe.camera or {}).get("su2Snapshot")
        if recipe.graphicUid.startswith("su2:mesh:"):
            if marker is not None:
                raise ValueError("A snapshot cannot silently change graphic.")
            return await apply(backend, recipe)
        ctx = match(backend._graphicFn(recipe.graphicUid))
        if not ctx and marker is None:
            return await apply(backend, recipe)
        if (
            not ctx
            or recipe.t is not None
            or marker != {"id": recipe.graphicUid, "source": ctx.source}
        ):
            raise SnapshotError("snapshot_source_changed", RELOAD)
        token = replay.set(ctx)
        try:
            return await apply(backend, recipe)
        finally:
            replay.reset(token)

    Backend.recipeFor = recipe_for
    Backend.apply = apply_recipe
    store.resolveTime = resolve_time
    recipe_load = RecipeEditor.load
    recipe_value = RecipeEditor.recipe

    def load_recipe(editor, recipe, note=""):
        special = recipe.t is None and bool((recipe.camera or {}).get("su2Snapshot"))
        spin = editor.timeBox
        spin.setReadOnly(special)
        spin.setSpecialValueText("Steady" if special else "")
        if special:
            from PySide6.QtCore import QSignalBlocker

            with QSignalBlocker(spin):
                recipe_load(editor, replace(recipe, t=spin.minimum()), note)
            editor._recipe.t = None
        else:
            recipe_load(editor, recipe, note)

    def edited_recipe(editor):
        recipe = recipe_value(editor)
        if recipe and (recipe.camera or {}).get("su2Snapshot"):
            recipe.t = None
        return recipe

    RecipeEditor.load = load_recipe
    RecipeEditor.recipe = edited_recipe

    # Preserve the Gallery's own project, busy and filename guards. Its original
    # replay whitelist accepts only scalar overlays and scenes.
    from su2flow import desktop_images as gallery

    saved, render = gallery.saved_recipe, gallery.replay

    def saved_recipe(w, item):
        try:
            return saved(w, item)
        except ValueError:
            page = gallery.page_for(w)
            if page._exporting or page.recipeBusy:
                raise
            entry = page.model.item(item)
            if (
                not entry
                or entry.kind != gallery.images.KIND_FILE
                or entry.path.resolve().parent != gallery.media_folder(w).resolve()
            ):
                raise
            recipe = page.recipeFor(item)
            if not recipe or not (recipe.camera or {}).get("su2Snapshot"):
                raise
            ctx = match(page.recipeBackend._graphicFn(recipe.graphicUid))
            if (
                not ctx
                or recipe.t is not None
                or recipe.camera["su2Snapshot"]
                != {"id": recipe.graphicUid, "source": ctx.source}
            ):
                raise SnapshotError("snapshot_source_changed", RELOAD) from None
            return recipe

    async def replay_image(w, item, field=None, time=None, colour=None):
        if field is not None or time is not None:
            recipe = saved_recipe(w, item)
            if (recipe.camera or {}).get("su2Snapshot"):
                raise ValueError(
                    "Use the original field and untimed source for this snapshot."
                )
        return await render(w, item, field, time, colour)

    gallery.saved_recipe = saved_recipe
    gallery.replay = replay_image


def describe(op, parameters):
    if op not in (SELECT, FLOW_SELECT, FLOW_CREATE):
        return {}
    specs = {
        "graphic_id": dict(
            type="string",
            nullable=False,
            schema={"format": "uuid"},
            description=(
                "Saved contour UUID from snapshot_status."
                if op == SELECT
                else "Saved vectors UUID from results.graphics.flow.snapshot_status."
            ),
        ),
        "source": dict(
            type="string",
            nullable=False,
            schema={"pattern": DIGEST},
            description="Current mesh and solution digest returned by snapshot_status.",
        ),
    }
    if op == FLOW_CREATE:
        specs.update(
            name=dict(
                type="string",
                nullable=False,
                description="Unique local graphic name without path separators.",
            ),
            scaffold_ids=dict(
                type="array",
                nullable=False,
                schema=dict(
                    minItems=1,
                    uniqueItems=True,
                    items=dict(type="string", format="uuid"),
                ),
                description="Nonempty saved surface UUIDs from results.scaffolds.list.",
            ),
        )
    return {key: specs[key] for key in parameters if key in specs}


def _source_input(source):
    if not isinstance(source, str) or not re.fullmatch(DIGEST, source):
        raise SnapshotError(
            "snapshot_source_invalid", "Use the source digest from snapshot_status."
        )


def _selection_input(graphic_id, source):
    _source_input(source)
    try:
        uid = UUID(graphic_id) if isinstance(graphic_id, str) else None
    except ValueError:
        uid = None
    if uid is None or str(uid) != graphic_id.lower():
        raise SnapshotError(
            "snapshot_graphic_invalid", "Use a saved contour UUID from snapshot_status."
        )
    return uid


def _saved(graphic, kind="contour"):
    from su2flow_ui.base.graphic.graphic_kind import kindOf

    if not tagged(graphic) or kindOf(graphic) != kind:
        raise SnapshotError(
            "snapshot_graphic_invalid", f"Select a saved {kind} snapshot graphic."
        )
    ctx = match(graphic)
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB

    if not graphic.displayItems or any(
        ScaffoldsDB().findScaffold(uid) is None for uid in graphic.displayItems
    ):
        raise SnapshotError(
            "snapshot_surface_missing", "The graphic needs its original surface."
        )
    return ctx


def _status(window, kind="contour"):
    """Selection is separate from the real seconds in results.times."""
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from su2flow.desktop_tree import _page
    import su2_results

    status = dict(
        mode="empty",
        source=None,
        eligible=False,
        reason="snapshot_no_mesh",
        fields=[],
        blocked_fields={},
        panel_open=False,
        can_create=False,
        selected=None,
        graphics=[],
    )
    if not su2_results.active(window):
        return status
    try:
        page = _page(window)
    except ValueError:
        page = None
    status["panel_open"] = page is not None
    raw = getattr(window, "su2_solution", None)
    if raw is None:
        status.update(mode="mesh", reason="snapshot_no_solution")
    elif getattr(window, "su2_frames", None):
        status.update(mode="series", reason="snapshot_series")
    elif standalone(window):
        status.update(mode="snapshot", reason="snapshot_field_unavailable")
        try:
            status["source"] = identity(window)
        except SnapshotError as exc:
            status["reason"] = exc.code
            return status
        names = ["Velocity"] if kind == "vectors" else list(
            dict.fromkeys(["Velocity", "Pressure", *arrays(grids(window))])
        )
        for label in names:
            try:
                if kind == "vectors":
                    _velocity_context(window)
                else:
                    context(window, label)
            except SnapshotError as exc:
                status["blocked_fields"][label] = exc.code
                continue
            status["fields"].append(label)
        if status["fields"]:
            status["eligible"] = True
            status["can_create"] = bool(page is not None and page._userSurfaceCount())
            status["reason"] = (
                "snapshot_panel_closed"
                if page is None
                else None if status["can_create"] else "snapshot_surface_missing"
            )
    else:
        status.update(mode="unavailable", reason="snapshot_source_changed")
    from su2flow_ui.base.graphic.graphic_kind import kindOf

    for uid, graphic in GraphicsDB().getVisualReports().items():
        if not tagged(graphic) or kindOf(graphic) != kind:
            continue
        row = dict(graphic_id=str(uid), selectable=False, reason=status["reason"])
        if status["eligible"]:
            try:
                ctx = _saved(graphic, kind)
                row.update(
                    field=ctx.field,
                    selectable=page is not None,
                    reason=None if page is not None else "snapshot_panel_closed",
                )
            except SnapshotError as exc:
                row["reason"] = exc.code
        if row["selectable"] and uid == page._viewport.currentGraphicUid:
            status["selected"] = str(uid)
        status["graphics"].append(row)
    return status


def commands(window):
    def snapshot_status():
        return _status(window)

    async def select(graphic_id, source, kind):
        uid = _selection_input(graphic_id, source)
        from su2flow_ui.base.graphic.graphics_db import GraphicsDB
        from su2flow_ui.base.graphic.graphic import readGraphicMesh
        from su2flow_ui.services.results_api import results
        from su2flow.desktop_tree import _page

        if not standalone(window) or source != identity(window):
            raise SnapshotError("snapshot_source_changed", RELOAD)
        try:
            page = _page(window)
        except ValueError:
            raise SnapshotError(
                "snapshot_panel_closed", "Open Results first."
            ) from None
        graphic = GraphicsDB().getVisualReports().get(uid)
        ctx = _saved(graphic, kind)
        before = page._viewport.activeGraphicUids()
        etag = results().graphics.get(str(uid)).etag
        mesh = None

        def drop():
            # A volume that no graphic shows must not stay held.
            from su2flow_ui import volume_ops

            if mesh is not None and mesh.volumeRef is not None:
                volume_ops.release(mesh.volumeRef)

        try:
            mesh = await readGraphicMesh(graphic)
            ctx.verify()
            if (
                _page(window) is not page
                or GraphicsDB().getVisualReports().get(uid) is not graphic
                or results().graphics.get(str(uid)).etag != etag
                or before != page._viewport.activeGraphicUids()
            ):
                raise SnapshotError(
                    "snapshot_changed",
                    "The active view or saved graphic changed. Read snapshot_status again.",
                )
        except SnapshotError:
            drop()
            raise
        except Exception:
            drop()
            raise SnapshotError(
                "snapshot_read_failed", "Could not load the saved graphic."
            ) from None
        if not mesh.dataSets or any(
            d is None or not d.GetNumberOfPoints() for d in mesh.dataSets.values()
        ):
            drop()
            raise SnapshotError(
                "snapshot_surface_missing",
                "The saved graphic requires a nonempty surface.",
            )
        mesh.applyTo(graphic)
        if not page._viewport.showGraphic(graphic, force=True):
            raise SnapshotError(
                "snapshot_display_failed",
                "The Results viewport could not show the graphic.",
            )
        return dict(
            graphic_id=str(uid),
            source=ctx.source,
            field=ctx.field,
            mode="snapshot",
            time=None,
        )

    async def select_snapshot(graphic_id, source):
        return await select(graphic_id, source, "contour")

    def flow_status():
        return _status(window, "vectors")

    async def flow_select(graphic_id, source):
        return await select(graphic_id, source, "vectors")

    async def create_snapshot_vectors(name, scaffold_ids, source):
        import asyncio
        from su2flow_ui.services.results_api import results, ResultsApiError
        from su2flow_ui.services.results_api.graphics import _live
        from .desktop_contour_api import creation
        from .desktop_tree import _page
        from .desktop_surfaces import sample

        _source_input(source)
        if not standalone(window) or source != identity(window):
            raise SnapshotError("snapshot_source_changed", RELOAD)
        ids = creation(name, "U", scaffold_ids, None, ())
        ctx = _velocity_context(window)
        try:
            page = _page(window)
        except ValueError:
            raise SnapshotError("snapshot_panel_closed", "Open Results first.") from None
        api = results().graphics
        if any(entry.name.casefold() == name.casefold() for entry in api.list()):
            raise ValueError("Choose a new graphic name.")
        try:
            for uid in ids:
                sampled = await sample(window, uid, fields=["Velocity"])
                if sampled["empty"]:
                    raise SnapshotError(
                        "snapshot_surface_missing", "Choose a nonempty surface."
                    )
            ctx.verify()
            if _page(window) is not page:
                raise SnapshotError(
                    "snapshot_changed", "Open the original Results panel."
                )
            receipt = _snapshot_api(api, ctx, "vectors").create(
                "vectors",
                dict(field="U", vectors=dict(include=True, field="U")),
                name=name,
                scaffold_ids=ids,
            )
        except ResultsApiError as exc:
            raise ValueError(str(exc)) from exc
        gid = str(receipt.object.id)
        for _ in range(150):
            await asyncio.sleep(0.1)
            ctx.verify()
            if _page(window) is not page:
                raise SnapshotError(
                    "snapshot_changed", f"Saved vectors {gid}. Reopen Results."
                )
            graphic = _live(UUID(gid))
            if graphic is not None and graphic.polyMesh is not None:
                if not page._viewport.showGraphic(graphic):
                    raise SnapshotError(
                        "snapshot_display_failed",
                        f"Saved vectors {gid}. Reopen the graphic.",
                    )
                return dict(
                    graphic_id=gid,
                    source=source,
                    field="Velocity",
                    mode="snapshot",
                    time=None,
                )
        raise SnapshotError(
            "snapshot_read_failed", f"Saved vectors {gid}. Waiting for the mesh."
        )

    return {
        STATUS: snapshot_status,
        SELECT: select_snapshot,
        FLOW_STATUS: flow_status,
        FLOW_SELECT: flow_select,
        FLOW_CREATE: create_snapshot_vectors,
    }
