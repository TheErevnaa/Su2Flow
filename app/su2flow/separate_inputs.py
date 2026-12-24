"""One box per value in the inherited Results dialogs that asked for a typed list.

The original field stays hidden behind the boxes. Saving, presets and commands read and write it as before.
"""
from functools import wraps
import re

from PySide6.QtCore import QEvent, QSignalBlocker
from PySide6.QtWidgets import (QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from .desktop_contour_values import NumericRows


class StopRows(NumericRows):
    """Position and opacity of each stop. A volume has no opaque or constant choice."""

    def __init__(self, original):
        super().__init__(original, "opacity")
        self.mode.hide()

    def restore(self, text):
        if not re.search("[:,;]", text):
            text = text.strip() + ":"       # keep unreadable saved text in the first box
        super().restore(text)


class NameRows(QWidget):
    """One list per name. Only names of the current solution are offered."""

    def __init__(self, original, choices, noun="Field"):
        super().__init__(original.parentWidget())
        self.original, self.choices, self.noun = original, choices, noun
        self.setObjectName("su2." + original.objectName())
        self.rows, self.busy = [], False
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(3)
        self.empty = QLabel("None", self)
        self.column.addWidget(self.empty)
        original.setParent(self)
        original.hide()
        original.textChanged.connect(self.restore)
        original.installEventFilter(self)
        self.restore(original.text())

    def eventFilter(self, watched, event):
        if event.type() == QEvent.EnabledChange:
            self.enable()
        return False

    def enable(self):
        on = self.original.isEnabledTo(self)
        for row, _, _ in self.rows:
            row.setEnabled(on)

    def names(self):
        return [box.currentData() for _, box, _ in self.rows]

    def restore(self, text):
        names = text.replace(",", " ").split()
        if self.busy or names == self.names() and self.rows:
            return
        while self.rows:
            row = self.rows.pop()[0]
            self.column.removeWidget(row)
            row.hide()
            row.deleteLater()
        for name in names:
            self._row(name)
        self.empty.setVisible(not self.rows)
        self.enable()

    def _row(self, name):
        i = len(self.rows) + 1
        row = QWidget(self)
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(3)
        box = _Choices(self)
        box.setObjectName(f"{self.objectName()}.{i}")
        box.setAccessibleName(f"{self.noun} {i}")
        box.fill(name)
        label = QLabel(f"{self.noun} {i}")
        label.setBuddy(box)
        remove = QPushButton("−")
        remove.setAutoDefault(False)
        remove.setFixedWidth(28)
        remove.setStyleSheet("padding-left: 0px; padding-right: 0px;")
        remove.setObjectName(f"{self.objectName()}.remove.{i}")
        remove.setToolTip(f"Remove {self.noun.lower()} {i}")
        remove.setAccessibleName(remove.toolTip())
        line.addWidget(label)
        line.addWidget(box, 1)
        line.addWidget(remove)
        entry = (row, box, remove)
        self.rows.append(entry)
        self.column.addWidget(row)
        box.activated.connect(lambda *_: self.store(self.names()))
        remove.clicked.connect(lambda *_: self.remove(entry))

    def remove(self, entry):
        names = self.names()
        del names[self.rows.index(entry)]
        self.original.setText(" ".join(names))

    def store(self, names):
        self.busy = True
        try:
            self.original.setText(" ".join(names))
        finally:
            self.busy = False


class _Choices(QComboBox):
    """Reads the offered names when it opens. They change with the loaded solution."""

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(12)

    def fill(self, name):
        with QSignalBlocker(self):
            self.clear()
            for label, value in self.owner.choices():
                self.addItem(label, value)
            if self.findData(name) < 0:
                self.addItem(f"{name} (unavailable)", name)
            self.setCurrentIndex(self.findData(name))

    def showPopup(self):
        self.fill(self.currentData())
        super().showPopup()

    def wheelEvent(self, event):
        event.ignore()          # scrolling the dialog must not change a report


def volume_rows(controls, parent):
    original = controls.opacity
    rows = StopRows(original)
    rows.setParent(parent)
    original.setParent(rows)
    original.hide()
    rows.setToolTip("Position on the colour range and opacity there, both from 0 to 1.")
    controls.opacity = rows
    original.textChanged.connect(lambda *_: controls._syncPreset())
    return rows


def report_rows(dialog):
    from su2flow_ui.view.widgets.xyz_boxes import replaceField

    selector = dialog._fieldSelector

    def choices():
        return [(selector.itemText(i), selector.itemData(i)) for i in range(selector.count())
                if selector.itemData(i)]

    dialog.su2_fields = replaceField(
        dialog._fields, make=lambda carrier, **_: NameRows(carrier, choices))


def iso_rows(dialog):
    from su2flow_ui.view.widgets.xyz_boxes import replaceField
    from .desktop_iso_values import Values

    ui = dialog._ui
    ui.isoValues.su2_values = replaceField(
        ui.isoValues, make=lambda carrier, **_: Values(carrier, "su2.isoDialog."))
    ui.label_7.setText("One value per box. Use Add value for the next one.")


def curve_rows(dialog):
    from su2flow_ui.view.widgets.xyz_boxes import PointsTable

    label, original, methods = dialog._rows["points"]
    form = dialog._form
    row, role = form.getWidgetPosition(original)
    carrier = QLineEdit(dialog)
    carrier.setMaxLength(2147483647)
    carrier.setObjectName("su2.curvePoints")
    carrier.setText(dialog._pointsText())
    table = PointsTable(carrier)
    original.setParent(table)
    original.hide()
    form.setWidget(row, QFormLayout.FieldRole, table)
    title = form.labelForField(table)
    if title is not None:
        title.setText(dialog.tr("Points"))
    dialog._rows["points"] = (dialog.tr("Points"), table, methods)
    busy = []

    def to_text(text):
        if not busy:
            busy.append(1)
            original.setPlainText(text)
            busy.clear()

    def to_table():
        if not busy:
            busy.append(1)
            carrier.setText(dialog._pointsText())
            busy.clear()

    carrier.textChanged.connect(to_text)
    original.textChanged.connect(to_table)
    dialog.su2_points = table
    dialog._showMethod()


def install():
    from su2flow_ui.view.results.graphics.volume_panel import VolumeControls, VolumeDialog

    if getattr(VolumeControls, "_su2_separate", False):
        return
    VolumeControls._su2_separate = True
    from su2flow_ui.view.results.reports.function_object_report_dialog import FunctionObjectReportDialog
    from su2flow_ui.view.results.scaffolds.curve_scaffold_dialog import CurveScaffoldDialog
    from su2flow_ui.view.results.scaffolds.iso_surface_dialog import IsoSurfaceDialog
    from widgets.async_message_box import AsyncMessageBox

    def after(cls, action):
        build = cls.__init__

        @wraps(build)
        def init(self, *args, **kwargs):
            build(self, *args, **kwargs)
            action(self, *args, **kwargs)

        cls.__init__ = init

    after(VolumeControls, lambda self, parent, *_, **__: volume_rows(self, parent))

    def hint(self, *_, **__):
        caption = self.findChild(QLabel, "volumeOpacityHint")
        if caption is not None:
            caption.setText("Position on the colour range and opacity there, both from 0 to 1")

    after(VolumeDialog, hint)

    problems = VolumeControls.problems

    @wraps(problems)
    def checked(self):
        # The hidden field keeps its last valid text while a box is wrong.
        issue = self.opacity.problem()
        return [f"Volume opacity function: {issue}"] if issue else problems(self)

    VolumeControls.problems = checked

    def report(self, *_, **__):
        from .quantity_function_form import _window
        if _window() is not None:
            report_rows(self)

    after(FunctionObjectReportDialog, report)
    after(IsoSurfaceDialog, lambda self, *_, **__: iso_rows(self))
    after(CurveScaffoldDialog, lambda self, *_, **__: curve_rows(self))

    valid = IsoSurfaceDialog._valid

    @wraps(valid)
    async def iso_valid(self):
        # Joined text would hide two numbers in one box.
        rows = getattr(self._ui.isoValues, "su2_values", None)
        issue = rows.check() if rows is not None else ""
        if issue:
            await AsyncMessageBox().critical(self, self.tr("Input Error"), issue)
            return False
        return await valid(self)

    IsoSurfaceDialog._valid = iso_valid
