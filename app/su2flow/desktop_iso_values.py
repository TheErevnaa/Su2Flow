"""Individual isovalues and point ranges in the original Results Surface Editor."""

from functools import wraps
import math

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QGridLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget
from . import surface_units
from .desktop_surface_vectors import _valid

KINDS = ("isoSurface", "isoClip")
FIELD_KINDS = KINDS + ("surfaceThreshold",)
MESH_KINDS = ("plane", "disk", "line", "rake", "point", "sphere",
              "parallelogram", "curve", "region", "wallLayer", "wallOffset", "slices", "implicit", "merge", "surfaceSlice", "streamline", "resample")


class Values(QWidget):
    """Page long saved lists without creating a widget for every level."""

    SIZE = 3

    def __init__(self, original, prefix):
        super().__init__()
        self.original = original
        original.setParent(self)
        original.hide()
        original.setMaxLength(2147483647)
        self.prefix = prefix + "list."
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(1, 1)
        self.boxes = []
        self.remark = ""
        for row in range(self.SIZE):
            label = QLabel()
            edit = QLineEdit()
            label.setBuddy(edit)
            edit.textChanged.connect(lambda t, i=row: self.edit(i, t))
            delete = QPushButton("−")
            delete.setAutoDefault(False)
            delete.clicked.connect(lambda checked=False, i=row: self.remove(i))
            for column, widget in enumerate((label, edit, delete)):
                grid.addWidget(widget, row, column)
            self.boxes.append((label, edit, delete))
        self.warning = Note(wordWrap=True)
        self.warning.setObjectName(self.prefix + "warning")
        grid.addWidget(self.warning, self.SIZE, 0, 1, 3)
        for col, key, caption, fn in [
            (0, "prev", "‹", lambda: self.show_page(self.offset - self.SIZE)),
            (1, "add", "Add value", self.append),
            (2, "next", "›", lambda: self.show_page(self.offset + self.SIZE)),
        ]:
            button = QPushButton(caption)
            button.setAutoDefault(False)
            button.setObjectName(self.prefix + key)
            button.setAccessibleName(
                {"prev": "Previous isovalues", "next": "Next isovalues", "add": "Add isovalue"}[key]
            )
            button.clicked.connect(fn)
            setattr(self, key, button)
            grid.addWidget(button, self.SIZE + 1, col)
        self.setFocusProxy(self.boxes[0][1])
        self.updating = False
        original.textChanged.connect(self.restore)
        self.restore(original.text())

    def restore(self, text):
        if not self.updating:
            self.values = text.split() or [""]
            self.show_page(0)

    def show_page(self, index):
        self.offset = min(max(index, 0) // self.SIZE, (len(self.values) - 1) // self.SIZE) * self.SIZE
        self.prev.setVisible(len(self.values) > self.SIZE)
        self.next.setVisible(len(self.values) > self.SIZE)
        self.prev.setEnabled(self.offset > 0)
        self.next.setEnabled(self.offset + self.SIZE < len(self.values))
        for row, (label, edit, delete) in enumerate(self.boxes):
            i = row + self.offset
            for widget in (label, edit, delete):
                widget.setVisible(i < len(self.values))
            label.setText(str(i + 1))
            edit.setObjectName(self.prefix + str(i + 1))
            edit.setAccessibleName(f"Isovalue {i+1}")
            delete.setObjectName(self.prefix + f"remove.{i+1}")
            delete.setAccessibleName(f"Remove isovalue {i+1}")
            with QSignalBlocker(edit):
                edit.setText(self.values[i] if i < len(self.values) else "")
        self.check()

    def check(self):
        bad = next((i for i, value in enumerate(self.values) if not _valid(value)), None)
        error = "" if bad is None else f"Isovalue {bad+1} needs one finite number."
        self.warning.setText(error or self.remark)
        self.warning.setVisible(bool(error or self.remark))
        self.warning.fit()
        for row, (_, edit, _) in enumerate(self.boxes):
            edit.setAccessibleDescription(error if self.offset + row == bad else "")
        return error

    def note(self, text):
        """A remark about valid values. An error stays in front."""
        self.remark = text
        self.check()

    def edit(self, row, text):
        self.values[self.offset + row] = text
        self.check()
        self.sync()

    def sync(self):
        self.updating = True
        try:
            self.original.setText(" ".join(self.values))
        finally:
            self.updating = False

    def append(self):
        self.values.append("")
        self.show_page(len(self.values) - 1)
        self.boxes[len(self.values) - 1 - self.offset][1].setFocus()
        self.sync()

    def remove(self, row):
        del self.values[self.offset + row]
        if not self.values:
            self.values = [""]
        self.show_page(self.offset)
        self.sync()


def _range(grid, name, index):
    if grid is None:
        return None
    array = grid.GetPointData().GetArray(name)
    if (
        array is None
        or not grid.GetNumberOfPoints()
        or array.GetNumberOfTuples() != grid.GetNumberOfPoints()
    ):
        return None
    if index is not None and array.GetNumberOfComponents() == 2:
        from .surface_fields import planar

        if not planar(array):
            return None
        if index == 2:
            return 0.0, 0.0
    elif array.GetNumberOfComponents() != (1 if index is None else 3):
        return None
    lo, hi = array.GetFiniteRange(0 if index is None else index)
    if math.isfinite(lo) and math.isfinite(hi) and lo <= hi:
        return lo, hi


def outside_text(values, limits):
    """What to say about isovalues where the field has no such value; '' when all lie in its range."""
    from su2flow_ui.view.results.workspace.surface_editor import _num
    if limits is None or not values:
        return ""
    lo, hi = limits
    out = [v for v in values if not lo <= v <= hi]
    if not out:
        return ""
    span = f"the field goes from {lo:.6g} to {hi:.6g}"
    if len(out) == len(values):
        return f"Outside the data range: {span}. The surface will be empty."
    shown = ", ".join(_num(v) for v in out[:3]) + (", …" if len(out) > 3 else "")
    return f"No surface at {shown}: {span}."


def kept_text(low, high, limits):
    """The same for a clip that keeps the cells between two values."""
    if limits is None or not (high < limits[0] or low > limits[1]):
        return ""
    return f"Outside the data range: the field goes from {limits[0]:.6g} to {limits[1]:.6g}. No cell is kept."


class Note(QLabel):
    """A wrapped line that keeps the height its text needs, so that the row above is not squeezed."""

    def fit(self):
        self.setMinimumHeight(self.heightForWidth(self.width()) if self.text() else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


def _noted(row, name):
    """The input with a line below it for the note."""
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(3)
    note = Note(wordWrap=True)
    note.setObjectName(name)
    note.setProperty("role", "caption")
    note.hide()
    layout.addWidget(row)
    layout.addWidget(note)
    return box, note


def install():
    from su2flow_ui.view.results.workspace import surface_editor as se
    from su2flow_ui.app import app
    from su2flow_ui.base.constants import FieldType, VectorComponent
    from .surface_fields import PointField, available
    import su2_results

    cls = se.SurfaceEditor
    make = cls._makeInput
    if getattr(make, "su2_iso", False):
        return
    original_values = cls._isoValues
    original_range = cls.computeRange
    original_fill = cls._fillFieldCombos
    original_field = cls._fieldFields
    original_info = cls._refreshInfo

    def time_label(editor):
        if (
            editor._kind == "isoSurface"
            and su2_results.active(app.window)
        ):
            from .desktop_series import times

            selected = times(app.window)["selected"]
            if selected is not None:
                text = f"Follows the time bar · t = {selected} s"
            elif getattr(app.window, "su2_solution", None) is not None:
                text = "Loaded snapshot"
            else:
                text = "No result loaded"
            editor.edit("time").setText(text)

    def limits_of(editor):
        """The range of the chosen field in the loaded result; None when it is not known."""
        field = editor.edit("field").currentData()
        block = app.window.su2_blocks.get(su2_results.region(app.window))
        grid = block["internalMesh"].dataSet if block else None
        if field is None:
            return None
        component = None
        if field.type == FieldType.VECTOR:
            comp = editor.edit("comp").currentData()
            component = {VectorComponent.X: 0, VectorComponent.Y: 1, VectorComponent.Z: 2}.get(comp, -1)
        found = _range(grid, field.name, component)
        if found is None:
            return None
        factor = surface_units.of(field.name)[0]     # in the units of the legend
        return found[0] * factor, found[1] * factor

    def range_note(editor):
        if editor._kind not in KINDS:
            return
        notes = getattr(editor, "_su2_range_notes", {})
        method = editor.method()
        key = "lo" if editor._kind == "isoClip" else {"one": "val", "range": "from"}.get(method)
        text = ""
        try:
            if su2_results.active(app.window) and isinstance(editor.edit("field").currentData(), PointField):
                limits = limits_of(editor)
                if editor._kind == "isoClip":
                    text = kept_text(float(editor.edit("lo").text()), float(editor.edit("hi").text()), limits)
                else:
                    text = outside_text([float(v) for v in original_values(editor).split()], limits)
                unit = surface_units.of_editor(editor)[1]
                if limits is not None and unit:
                    text = (text + surface_units.unit_text(unit)).strip()
        except (ValueError, TypeError):      # an unfinished input has its own message on Save
            text = ""
        for (kind, name), note in notes.items():
            if kind == editor._kind:
                own = text if name == key else ""
                note.setText(own)
                note.setHidden(not own)
                note.fit()
        if editor._kind == "isoSurface":
            editor.edit("list").su2_values.note(text if method == "list" else "")

    @wraps(original_info)
    def info(editor):
        original_info(editor)
        time_label(editor)
        range_note(editor)

    @wraps(make)
    def inputs(editor, key, wkind, extra):
        binding, row = make(editor, key, wkind, extra)
        if editor._kind == "isoSurface" and key == "list":
            row = Values(binding, se.PREFIX)
            binding.su2_values = row
        if (editor._kind, key) in (("isoSurface", "val"), ("isoSurface", "from"), ("isoClip", "lo")):
            row, note = _noted(row, se.PREFIX + key + ".note")
            editor.__dict__.setdefault("_su2_range_notes", {})[editor._kind, key] = note
        return binding, row

    @wraps(original_values)
    def values(editor):
        if editor.method() == "list":
            issue = editor.edit("list").su2_values.check()
            if issue:
                raise se.FormError(issue)
        elif editor.method() == "one" and not _valid(editor.edit("val").text()):
            raise se.FormError("Value needs one finite number.")
        return original_values(editor)

    @wraps(original_fill)
    def fill(editor, scaffold):
        original_fill(editor, scaffold)
        if editor._kind not in KINDS or not su2_results.active(app.window):
            return
        combo = editor.edit("field")
        comp = editor.edit("comp")
        if editor._isNew:
            index = combo.findText("Velocity")
            if index >= 0:
                combo.setCurrentIndex(index)
        else:
            saved = scaffold.field
            index = next(
                (
                    i
                    for i in range(combo.count())
                    if combo.itemData(i) is not None
                    and combo.itemData(i).codeName == saved.codeName
                    and combo.itemData(i).category == saved.category
                ),
                None,
            )
            if index is None:
                combo._su2_missing = saved
                combo.addItem(f"{saved.text} (unavailable)", None)
                index = combo.count() - 1
            combo.setCurrentIndex(index)
        comp.setCurrentIndex(comp.findData(scaffold.fieldComponent))
        label = editor.edit("drange")

        def reset(*args):
            label.setText(editor.tr("not computed"))

        combo.currentIndexChanged.connect(reset)
        comp.currentIndexChanged.connect(reset)
        reset()

    @wraps(original_field)
    def fields(editor):
        if editor._kind in KINDS and su2_results.active(app.window):
            field = editor.edit("field").currentData()
            if field is None:
                raise se.FormError("Load the saved point field or choose another available field.")
            if field.type == FieldType.VECTOR and editor.edit("comp").currentData() is None:
                raise se.FormError("Select a vector component or magnitude.")
        return original_field(editor)

    @wraps(original_range)
    def compute(editor):
        if editor._kind == "surfaceThreshold" and su2_results.active(app.window):
            from .desktop_threshold import compute_range
            return compute_range(editor, app.window)
        if editor._kind not in KINDS or not su2_results.active(app.window):
            return original_range(editor)
        time_label(editor)
        field = editor.edit("field").currentData()
        if field is not None and not isinstance(field, PointField):
            return original_range(editor)
        label = editor.edit("drange")
        limits = limits_of(editor)
        if limits is None:
            label.setText("No point data for this field at the current time.")
            return None
        lo, hi = map(se._num, limits)
        label.setText(f"{lo} … {hi} {surface_units.of_editor(editor)[1]}".rstrip())
        if editor._kind == "isoSurface":
            for key, value in (("from", lo), ("to", hi)):
                if not editor.edit(key).text().strip():
                    editor.edit(key).setText(value)
        return limits

    from su2flow_ui.view.results.workspace.surface_editor_preview import SurfaceEditorPreview
    from su2flow_ui.services.results_api import scaffolds

    from . import desktop_surface_geometry, surface_resampling
    from . import desktop_wall_surfaces
    desktop_wall_surfaces.install()
    surface_resampling.install()
    desktop_surface_geometry.install()
    from su2flow_ui.base.scaffold.validation import scaffoldErrors
    from dataclasses import replace

    mesh_of = SurfaceEditorPreview._mesh
    show = SurfaceEditorPreview._showLayer
    draft = cls.previewDraft
    schedule = SurfaceEditorPreview.schedule
    remove = SurfaceEditorPreview._removeLayer

    def native_preview(preview):
        return (preview._meshOf is None and preview._editor._kind in FIELD_KINDS + MESH_KINDS
                and su2_results.active(app.window))

    @wraps(draft)
    def preview_draft(editor):
        record = draft(editor)
        if (record is not None and editor._kind in MESH_KINDS
                and su2_results.active(app.window)):
            # The draft may still be unnamed. Only geometry is relevant here.
            if scaffoldErrors(replace(record, name="Preview")):
                return None
        return record

    @wraps(show)
    def show_preview(preview, data):
        if native_preview(preview):
            mask = data.GetPointData().GetArray("vtkValidPointMask") if data is not None else None
            if (data is None or not data.GetNumberOfPoints() or not data.GetNumberOfCells()
                    or (mask is not None and mask.GetRange()[1] <= 0)):
                preview._removeLayer()
                return
        return show(preview, data)

    @wraps(mesh_of)
    def preview_mesh(preview):
        if not native_preview(preview):
            return mesh_of(preview)
        window = app.window
        region = su2_results.region(window)
        editor = preview._editor
        if region not in window.su2_blocks and editor._kind in desktop_wall_surfaces.WALLS + ('curve',):
            record = editor.previewDraft()
            if record is None:
                return None
            try:
                region = desktop_wall_surfaces.region_for(window.su2_blocks, region, editor._kind,
                    desktop_wall_surfaces.markers(record, editor._kind))
            except ValueError:
                return None
        block = window.su2_blocks.get(region)
        if not block or (editor._kind in FIELD_KINDS and editor.edit("field").currentData() is None):
            return None
        scaffolds._ensure_vtk_controller()
        needs_patches = (editor._kind in desktop_wall_surfaces.WALLS + desktop_wall_surfaces.LINKED or
                         (editor._kind == "curve" and editor.method() == "edge"))
        patches = block["boundary"] if needs_patches else {}
        volume = {"internalMesh": block["internalMesh"], "boundary": patches}
        return su2_results.Snapshot({region: volume}).GetOutput()

    @wraps(remove)
    def remove_preview(preview):
        if native_preview(preview):
            preview._generation += 1
            preview.lastDataSet = None
        return remove(preview)

    @wraps(schedule)
    def schedule_preview(preview, *args):
        if native_preview(preview):
            # Invalidate before the original debounce period. A late VTK
            # result must not put the previous zone's layer back on screen.
            preview._removeLayer()
        return schedule(preview, *args)

    cls.previewDraft = preview_draft
    SurfaceEditorPreview._showLayer = show_preview
    SurfaceEditorPreview._mesh = preview_mesh
    SurfaceEditorPreview._removeLayer = remove_preview
    SurfaceEditorPreview.schedule = schedule_preview

    refresh_menu = su2_results.fields

    @wraps(refresh_menu)
    def refresh_fields(window, data):
        result = refresh_menu(window, data)
        if window is not app.window or not su2_results.active(window):
            return result
        for editor in window.findChildren(cls):
            if editor._kind in MESH_KINDS + ("boundary",) and not editor._loading:
                desktop_surface_geometry.refresh_editor(editor)
                editor._changed()
                continue
            if (editor._kind not in FIELD_KINDS or editor._loading
                    or "field" not in editor._edits or "drange" not in editor._edits):
                continue
            # Refresh only the source choices. Reloading the scaffold here would
            # overwrite unsaved values, component, name and other editor state.
            combo = editor.edit("field")
            saved = combo.currentData() or getattr(combo, "_su2_missing", None)
            with QSignalBlocker(combo):
                combo.clear()
                selected = -1
                for candidate in available() or ():
                    combo.addItem(candidate.text, candidate)
                    if (saved is not None and candidate.codeName == saved.codeName
                            and candidate.category == saved.category):
                        selected = combo.count() - 1
                combo._su2_missing = None
                if selected < 0 and saved is not None:
                    combo._su2_missing = saved
                    combo.addItem(f"{saved.text} (unavailable)", None)
                    selected = combo.count() - 1
                combo.setCurrentIndex(selected)
            if editor._kind == "surfaceThreshold":
                from .desktop_threshold import reset
                reset(editor)
            editor.edit("drange").setText(editor.tr("not computed"))
            editor._refreshRows()
            editor._changed()
        return result

    su2_results.fields = refresh_fields
    inputs.su2_iso = True
    cls._makeInput = inputs
    cls._isoValues = values
    cls._fillFieldCombos = fill
    cls._fieldFields = fields
    cls.computeRange = compute
    cls._refreshInfo = info
    from . import desktop_curve_points
    desktop_curve_points.install()
    from . import desktop_surface_actions
    desktop_surface_actions.install(cls, FIELD_KINDS + MESH_KINDS + ("boundary",))
    surface_units.install(cls)
