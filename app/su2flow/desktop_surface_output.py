"""Bind the Surface Editor's original output section to project-local SU2 sampling."""

from functools import wraps

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, Qt
from PySide6.QtWidgets import QMenu, QPushButton, QSizePolicy

NOTE = "SU2Flow samples saved volume files after a successful direct run on one fixed zone."


class Status(QObject):
    """Fit the original status row without changing the editor's minimum size."""

    def __init__(self, label):
        super().__init__(label)
        self.full = self.short = ""
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.installEventFilter(self)

    def update(self, full, short):
        self.full, self.short = full, short
        label = self.parent()
        label.setToolTip(full)
        label.setAccessibleDescription(full)
        self.fit(label)

    def fit(self, label):
        area = label.contentsRect()
        metrics = label.fontMetrics()
        bounds = metrics.boundingRect(area, Qt.TextFlag.TextWordWrap, self.full)
        if bounds.height() <= area.height() and bounds.width() <= area.width():
            text = self.full
        else:
            text = metrics.elidedText(self.short, Qt.TextElideMode.ElideRight, area.width())
        if text != label.text():
            label.setText(text)

    def eventFilter(self, label, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.FontChange):
            self.fit(label)
        return False


class Fields(QPushButton):
    """Check whole VTK names without interpreting whitespace or commas as separators."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.names = []
        self.setObjectName(editor._foFields.objectName() + ".select")
        self.setAccessibleName("SU2 surface output fields")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setAutoDefault(False)
        self.setMenu(QMenu(self))
        self.menu().aboutToShow.connect(self.populate)
        self.select([])

    def populate(self):
        from .surface_fields import available

        menu = self.menu()
        menu.clear()
        all_fields = menu.addAction("All available fields")
        all_fields.setCheckable(True)
        all_fields.setChecked(not self.names)
        all_fields.triggered.connect(lambda: self.select([], True))
        menu.addSeparator()
        names = [field.name for field in available() or ()]
        for index, name in enumerate(dict.fromkeys(names + self.names)):
            caption = name.replace("&", "&&")
            action = menu.addAction(caption if name in names else caption + " (unavailable)")
            action.setObjectName(f"{self.objectName()}.{index}")
            action.setData(name)
            action.setCheckable(True)
            action.setChecked(name in self.names)
            action.triggered.connect(lambda checked, n=name: self.change(n, checked))
        if not names:
            menu.addAction("Load a solution to choose fields").setEnabled(False)

    def change(self, name, checked):
        current = [n for n in self.names if n != name]
        if checked:
            current.append(name)
        self.select(current, True)

    def select(self, names, notify=False):
        self.names = list(names)
        text = ", ".join(self.names) or "All available fields"
        self.setText(text.replace("&", "&&") if len(text) < 24 else f"{len(self.names)} selected")
        self.setToolTip(text)
        self.setAccessibleDescription(text)
        self.editor._foFields.setText(" ".join(self.names))
        if notify:
            self.editor._foFields.editingFinished.emit()


def _setup(editor):
    if hasattr(editor, "su2_output_fields"):
        return
    original = editor._foFields
    holder = editor._foForm
    fields = Fields(editor)
    holder.replaceWidget(original, fields)
    original.hide()
    editor.su2_output_fields = fields
    editor.su2_output_status = Status(editor._foStatus)
    editor._interp.setItemText(editor._interp.findData("cell"), "Cell values (point averages)")
    editor._foControl.setItemText(editor._foControl.findData("writeTime"), "Every saved volume")
    editor._foControl.setItemText(editor._foControl.findData("timeStep"), "Every N time steps")
    editor._foControl.setToolTip("Only existing volume file indices divisible by N are sampled.")
    editor._foSection.setToolTip(NOTE)


def _formats(editor):
    from .surface_output import FORMATS

    choices = list(FORMATS)
    combo = editor._foFormat
    current = combo.currentData()
    if [combo.itemData(i) for i in range(combo.count())] != choices:
        with QSignalBlocker(combo):
            combo.clear()
            for fmt in choices:
                combo.addItem(fmt, fmt)
            combo.setCurrentIndex(max(0, combo.findData(current)))


def _id(editor):
    if editor._scaffold is not None and not editor._isNew:
        return str(editor._scaffold.uuid)
    return None


def _restore(editor, entry):
    _setup(editor)
    _formats(editor)
    data = entry or {}
    with QSignalBlocker(editor._foFormat), QSignalBlocker(editor._foControl), QSignalBlocker(
        editor._foInterval
    ), QSignalBlocker(editor._interp):
        editor._foFormat.setCurrentIndex(max(0, editor._foFormat.findData(data.get("format"))))
        editor._foControl.setCurrentIndex(max(0, editor._foControl.findData(data.get("writeControl"))))
        editor._foInterval.setValue(data.get("writeInterval", 1))
        editor._foInterval.setEnabled(editor._foControl.currentData() == "timeStep")
        if entry:
            editor._interp.setCurrentIndex(
                editor._interp.findData("point" if data["interpolate"] else "cell")
            )
        editor.su2_output_fields.select(data.get("fields", []))


def _options(editor):
    return dict(
        format=editor._foFormat.currentData(),
        fields=list(editor.su2_output_fields.names),
        writeControl=editor._foControl.currentData(),
        writeInterval=editor._foInterval.value(),
        interpolate=editor._interpolate(),
    )


def _title(editor, status):
    section = editor._foSection
    section._title = "Write after the run — " + status
    section._toggle.setText(section._title)
    section._elideTitle()


def _button(editor):
    from . import surface_output

    if not hasattr(editor, "_foForm"):
        return  # The form is still being built.
    uid = _id(editor)
    _setup(editor)
    try:
        entry = surface_output.entry(uid) if uid else None
    except (OSError, ValueError) as exc:
        editor._foOpenedFor = None
        editor._su2_schedule = None
        _restore(editor, None)
        _title(editor, "unavailable")
        editor._foButton.setEnabled(False)
        editor._foButton.setText("Review surface output settings")
        editor.su2_output_status.update(str(exc), "Invalid output settings")
        editor._foSection.setCollapsed(False)
        return
    key = getattr(editor._scaffold, "uuid", None)
    changed = key != getattr(editor, "_foOpenedFor", None)
    if changed:
        _restore(editor, entry)
        editor._foSection.setCollapsed(not entry)
        editor._foOpenedFor = key
    elif entry != getattr(editor, "_su2_schedule", None):
        _restore(editor, entry)
    editor._su2_schedule = entry
    editor._foButton.setEnabled(bool(uid))
    editor._foButton.setText("Remove surface output" if entry else "Add surface output")
    _title(editor, "set" if entry else "not set")
    if not uid:
        message = "Save the surface first."
    elif entry:
        every = entry["writeControl"] == "writeTime"
        message = (
            "Every saved volume."
            if every
            else f"Saved file indices divisible by {entry['writeInterval']}."
        )
    else:
        message = ""
    short = message or "One fixed zone, direct run"
    if uid and entry and entry["writeControl"] == "timeStep":
        short = f"File indices divisible by {entry['writeInterval']}"
    editor.su2_output_status.update((message + " " + NOTE).strip(), short)


def _write(editor, toggle):
    from . import surface_output

    uid = _id(editor)
    if not uid:
        return None
    existing = None
    try:
        existing = surface_output.entry(uid)
        if existing != getattr(editor, "_su2_schedule", None):
            _button(editor)
            raise ValueError("Surface output changed elsewhere. Review the reloaded settings.")
        if not toggle and not existing:
            return None
        if toggle and existing:
            surface_output.remove(uid)
            editor._su2_schedule = None
            names = []
        else:
            editor._su2_schedule = surface_output.put(uid, **_options(editor))
            names = [editor._scaffold.name]
    except (ValueError, OSError) as exc:
        if existing:
            _restore(editor, existing)
        _button(editor)
        editor._refuse(str(exc))
        editor._su2_output_error = str(exc)
        return None
    if editor.errorText() == getattr(editor, "_su2_output_error", None):
        editor._setError("")
    _button(editor)
    return names


def install():
    from su2flow_ui.view.results.workspace.surface_editor import SurfaceEditor as cls

    if getattr(cls, "su2_output", False):
        return

    chrome = cls._refreshChrome
    restore_prefs = cls._restorePrefs

    def restore(editor, scaffold):
        restore_prefs(editor, scaffold)
        # load() always follows with _refreshChrome, even for the same UUID.
        editor._foOpenedFor = None

    def refresh(editor):
        chrome(editor)
        if editor._kind in ("point", "region"):
            editor._values.layout().setRowVisible(editor._interp, True)

    cls._refreshChrome = refresh
    cls._restorePrefs = restore
    cls.su2_output = True
