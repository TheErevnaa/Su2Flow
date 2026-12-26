"""Separate level, tick and opacity inputs in the inherited Results controls."""

from functools import wraps
import math
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QPushButton,
    QLineEdit,
    QComboBox,
    QHBoxLayout,
    QVBoxLayout,
    QScrollArea,
    QSizePolicy,
    QCheckBox,
)
from .contour_values import split_values, decode


def _column(widget):
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(3)
    return layout


class NumericRows(QWidget):
    """Retain a hidden inherited edit as the panel's serialization boundary."""

    def __init__(self, original, key, optional=True):
        super().__init__()
        self.key, self.original, self.optional = key, original, optional
        self.setObjectName("su2." + original.objectName())
        self.rows = []
        self.busy = False
        self.opacity = key == "opacity"
        self.noun = {"opacity": "Stop", "ticks": "Tick", "explicit_levels": "Level"}[
            key
        ]
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self.column = _column(self)
        self.mode = QComboBox()
        self.mode.setAccessibleName("Opacity function")
        self.mode.addItems(["Opaque", "Constant", "Stops"])
        self.column.addWidget(self.mode)
        self.mode.setVisible(self.opacity)
        self.constant = QLineEdit()
        self.constant.setAccessibleName("Opacity 0 to 1")
        self.constantLabel = QLabel("Opacity 0–1")
        self.constantLabel.setBuddy(self.constant)
        self.column.addWidget(self.constantLabel)
        self.column.addWidget(self.constant)
        self.caption = QLabel()
        self.caption.setWordWrap(True)
        self.column.addWidget(self.caption)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        container = QWidget()
        self.stack = _column(container)
        self.scroll.setWidget(container)
        self.column.addWidget(self.scroll)
        self.addButton = QPushButton("Add " + self.noun.lower())
        self.addButton.setAutoDefault(False)
        self.addButton.clicked.connect(self.add)
        self.column.addWidget(self.addButton)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.column.addWidget(self.warning)
        self.restore(original.text())
        original.textChanged.connect(self.restore)
        self.constant.textChanged.connect(self.changed)
        self.mode.currentIndexChanged.connect(self.changed)

    @property
    def textChanged(self):
        """The signal of the hidden edit: the colour bar of the window follows it."""
        return self.original.textChanged

    def text(self):
        return self.original.text()

    def setText(self, text):
        self.original.setText(text)

    def restore(self, text):
        if self.busy:
            return
        self.busy = True
        try:
            while self.rows:
                self._drop(self.rows[-1])
            if self.opacity:
                has_pairs = ":" in text or "," in text or ";" in text
                self.mode.setCurrentIndex(2 if has_pairs else int(bool(text.strip())))
                self.constant.setText(
                    text.strip() if text.strip() and not has_pairs else "1"
                )
                pairs = (
                    [p for p in re.split("[;,]", text) if p.strip()]
                    if has_pairs
                    else ["0:1", "1:1"]
                )
                for pair in pairs:
                    x, _, a = pair.partition(":")
                    self._row([x.strip(), a.strip()])
            else:
                for value in split_values(text):
                    self._row([value])
        finally:
            self.busy = False
        self.refresh()

    def _row(self, values):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        label = QLabel()
        layout.addWidget(label)
        fields = []
        for value in values:
            field = QLineEdit(value)
            field.setMinimumWidth(34)
            if self.opacity:
                cell = QWidget()
                column = _column(cell)
                column.addWidget(field)
                caption = QLabel("Position" if not fields else "Opacity")
                caption.setBuddy(field)
                column.addWidget(caption)
                layout.addWidget(cell, 1)
            else:
                layout.addWidget(field, 1)
            fields.append(field)
            field.textChanged.connect(self.changed)
            field.editingFinished.connect(self.finish)
        label.setBuddy(fields[0])
        remove = QPushButton("−")
        remove.setAutoDefault(False)
        remove.setFixedWidth(28)
        remove.setStyleSheet("padding-left: 0px; padding-right: 0px;")
        layout.addWidget(remove)
        row = (widget, label, fields, remove)
        self.rows.append(row)
        self.stack.addWidget(widget)
        remove.clicked.connect(lambda *_: self.remove(row))

    def _drop(self, row):
        self.rows.remove(row)
        self.stack.removeWidget(row[0])
        row[0].hide()
        row[0].deleteLater()

    def add(self):
        self._row(["", ""] if self.opacity else [""])
        self.refresh()
        first = self.rows[-1][2][0]
        first.setFocus()
        self.scroll.ensureWidgetVisible(first)

    def remove(self, row):
        self._drop(row)
        self.refresh()
        self.changed()
        self.finish()

    def refresh(self):
        constant = self.opacity and self.mode.currentIndex() == 1
        listing = not self.opacity or self.mode.currentIndex() == 2
        for widget in (self.constantLabel, self.constant):
            widget.setVisible(constant)
        self.scroll.setVisible(listing and bool(self.rows))
        self.addButton.setVisible(listing)
        caption = ""
        if self.opacity and listing:
            caption = "Position and opacity (0–1)"
        elif not self.rows and self.optional and listing:
            caption = "Automatic"
        self.caption.setText(caption)
        self.caption.setVisible(bool(caption))
        for i, (_, label, fields, remove) in enumerate(self.rows, 1):
            name = f"{self.noun} {i}"
            label.setText(str(i) if self.opacity else name)
            remove.setToolTip("Remove " + name)
            remove.setAccessibleName(remove.toolTip())
            for j, field in enumerate(fields):
                full = name + (
                    " " + ("position" if j == 0 else "opacity") + " 0–1"
                    if self.opacity
                    else ""
                )
                field.setAccessibleName(full)
                field.setObjectName(f"{self.objectName()}.{i}.{j + 1}")
                if self.opacity:
                    field.setPlaceholderText("Position" if j == 0 else "Opacity")
        if self.rows:
            h = max(30, self.rows[0][0].sizeHint().height())
            self.scroll.setFixedHeight((h + 3) * min(len(self.rows), 5))
        self.problem()

    def problem(self):
        self.warning.hide()
        self.warning.clear()
        if self.opacity and self.mode.currentIndex() == 0:
            return ""
        constant = self.opacity and self.mode.currentIndex() == 1
        groups = [[self.constant]] if constant else [r[2] for r in self.rows]
        first = ""
        for fields in groups:
            for field in fields:
                name = field.accessibleName()
                text = field.text().strip()
                error = ""
                if not re.fullmatch(
                    r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", text
                ) or not math.isfinite(float(text)):
                    error = f"Enter one finite number for {name}."
                elif self.opacity and not 0 <= float(text) <= 1:
                    error = f"Use {name} from 0 to 1."
                field.setAccessibleDescription(error)
                field.setToolTip(error or name)
                first = first or error
        if (
            not first
            and not constant
            and self.key != "ticks"
            and len(groups) < 2
            and (groups or not self.optional or self.opacity)
        ):
            first = f"Add at least two {self.noun.lower()}s."
        if first:
            self.warning.setText(first)
            self.warning.show()
        return first

    def changed(self, *_):
        if self.busy:
            return
        if self.sender() is self.mode:
            self.refresh()
        if self.problem():
            return
        if self.opacity and self.mode.currentIndex() < 2:
            text = self.constant.text().strip() if self.mode.currentIndex() else ""
        else:
            sep = " " if self.key == "explicit_levels" and not self.optional else ","
            text = sep.join(
                ":".join(field.text().strip() for field in fields)
                for _, _, fields, _ in self.rows
            )
        self.busy = True
        try:
            self.original.setText(text)
        finally:
            self.busy = False

    def finish(self):
        if not self.busy and not self.problem():
            self.original.editingFinished.emit()


def _replace(layout, original, key, optional=True):
    group = NumericRows(original, key, optional)
    if layout.replaceWidget(original, group) is None:
        raise RuntimeError(f"Cannot bind {key} to its Results row.")
    original.hide()
    original.setParent(group)
    return group


def bind(editor):
    form = editor.form("Levels")
    if form is None or editor.kind() != "contour":
        return
    original = form.field("Values")
    toggle = form.field("Explicit levels")
    if not isinstance(original, QLineEdit) or not isinstance(toggle, QCheckBox):
        return
    group = _replace(form._form, original, "explicit_levels", False)
    editor.su2_levels = group
    form._conditional = [
        (group if w is original else w, when) for w, when in form._conditional
    ]
    form._labels["Values"] = group

    def check(problems):
        if toggle.isChecked() and (message := group.problem()):
            problems.append(message)

    editor._checks.insert(0, check)
    form.refresh()


def install():
    from su2flow_ui.view.results.graphics.display_control import DisplayControl
    from su2flow_ui.view.results.graphics.colormap_extras import ColormapExtras
    from su2flow_ui.view.results.workspace.results_workspace_page import (
        GraphicsObjectPanel,
    )

    levels = DisplayControl._contourLevels
    if getattr(levels, "su2_values", False):
        return

    @wraps(levels)
    def render(control, props):
        text = props.get("contour.levels", "")
        if text:
            try:
                from su2flow_ui.base.units import field_units
                display = field_units.graphicDisplay(control._graphic)      # may convert the saved levels
                values = decode("explicit_levels", props.get("contour.levels", ""))
                if values:
                    return sorted(map(display.stored, values))
            except (TypeError, ValueError, OverflowError):
                pass  # Old malformed projects retain the original display fallback.
        return levels(control, props)

    render.su2_values = True
    DisplayControl._contourLevels = render

    build = ColormapExtras.__init__

    @wraps(build)
    def extras(self, dialog):
        build(self, dialog)
        self.opacity = _replace(self.form, self.opacity, "opacity")
        self.ticks = _replace(self.form, self.ticks, "ticks")

    ColormapExtras.__init__ = extras

    validate = ColormapExtras.problems

    @wraps(validate)
    def problems(self):
        messages = [
            msg for field in (self.opacity, self.ticks) if (msg := field.problem())
        ]
        return messages or validate(self)

    ColormapExtras.problems = problems

    export = ColormapExtras.exportTo

    @wraps(export)
    def checked_export(self, *args, **kwargs):
        if message := self.opacity.problem():
            raise OSError(message)
        return export(self, *args, **kwargs)

    ColormapExtras.exportTo = checked_export

    panel = GraphicsObjectPanel.__init__

    @wraps(panel)
    def quick(self, *args, **kwargs):
        panel(self, *args, **kwargs)
        self.su2_levels = _replace(
            self._contourBox.layout(), self._explicitLevels, "explicit_levels"
        )

    GraphicsObjectPanel.__init__ = quick

    from . import separate_inputs
    separate_inputs.install()
