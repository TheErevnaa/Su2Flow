"""Checks for the FoamFlow 1.1.7 X, Y, Z boxes, and separate grid point counts."""

from functools import wraps
import math
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy
from .component_inputs import Components


def _split(text):
    if "," in text or ";" in text:
        parts = re.split(r"[,;\s]+", text.strip())
        if len(parts) == 3 and not re.search(r"[,;]\s*[,;]", text):
            return parts
        return [part.strip() for part in re.split("[,;]", text, maxsplit=2)]
    return text.split(None, 2)


def _valid(text):
    return bool(
        re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", text.strip())
        and math.isfinite(float(text))
    )


class Vector(Components):
    def __init__(self, original, title, name, dimensions):
        super().__init__("XYZ")
        self.original = original
        self.dimensions = dimensions
        original.setMaxLength(sum(box.maxLength() for box in self.fields) + 4)
        self.busy = False
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setObjectName(name + ".error")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.grid.setHorizontalSpacing(4)
        for i, (axis, box, caption) in enumerate(zip("XYZ", self.fields, self.captions)):
            caption.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)       # beside its box here
            self.grid.addWidget(caption, 0, 2 * i)
            self.grid.addWidget(box, 0, 2 * i + 1)
            self.grid.setColumnStretch(2 * i, 0)
            self.grid.setColumnStretch(2 * i + 1, 1)
            box.setAccessibleName(f"{title} {axis}")
            box.setObjectName(name + "." + axis.lower())
            box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            box.setMinimumWidth(52 if dimensions else 40)
        self.grid.addWidget(self.warning, 1, 0, 1, 6)
        self.setFocusProxy(self.fields[0])
        self.restore(original.text())
        original.textChanged.connect(self.restore)
        self.changed.connect(self.edited)

    def restore(self, text):
        if self.busy:
            return
        self.busy = True
        try:
            parts = _split(text)
            self.fill(parts + [""] * (3 - len(parts)))
            self.check()
        finally:
            self.busy = False

    def check(self):
        first = ""
        for box in self.fields:
            if self.dimensions:
                text = box.text().strip()
                flat_z = getattr(self, 'planar', False) and box is self.fields[2]
                valid = re.fullmatch(r"\+?[0-9]{1,10}", text) and (
                    int(text) == 1 if flat_z else 2 <= int(text) <= 50000000)
                hint = (
                    ""
                    if valid
                    else "Use one grid point on planar Z." if flat_z else f"Enter a whole number from 2 to 50000000 for {box.accessibleName()}."
                )
            else:
                hint = (
                    "" if _valid(box.text()) else f"Enter one finite number for {box.accessibleName()}."
                )
            box.setAccessibleDescription(hint)
            box.setToolTip(hint or box.accessibleName())
            first = first or hint
        self.warning.setText(first)
        self.warning.setVisible(bool(first))
        return first

    def edited(self):
        if self.busy:
            return
        self.busy = True
        try:
            self.check()
            self.original.setText(", ".join(box.text() for box in self.fields))
        finally:
            self.busy = False


def box_problem(boxes, title):
    """The first problem of a base X, Y, Z row, in the words of the empty or bad box."""
    for index, axis in enumerate("XYZ"):
        if not _valid(boxes.boxes[index].text()):
            return f"Enter one finite number for {title} {axis}."
    for index, axis in enumerate("XYZ"):
        if problem := boxes.problem(index):
            return f"{title} {axis}: {problem}"
    return ""


def install():
    from su2flow_ui.view.results.workspace import surface_editor as se
    from su2flow_ui.view.widgets.xyz_boxes import XyzBoxes, boxesOf

    cls = se.SurfaceEditor
    make = cls._makeInput
    vec = cls._vec
    draft = cls._draft
    if getattr(make, "su2_vectors", False):
        return

    @wraps(make)
    def make_input(editor, key, wkind, extra):
        original, row = make(editor, key, wkind, extra)
        # 1.1.7 gives every vector its own boxes. Grid point counts are still one field.
        if editor._kind != "resample" or key != "dims":
            return original, row
        label = next(label for name, label, *_ in se._FIELDS[editor._kind] if name == key)
        components = Vector(original, editor.tr(label), se.PREFIX + key, True)
        original.setParent(components)
        original.hide()
        original.su2_components = components
        original.setFocusProxy(components.fields[0])
        return original, components

    @wraps(draft)
    def checked_draft(editor):
        if editor._kind == "resample":
            problem = editor._edits["dims"].su2_components.check()
            if problem:
                raise se.FormError(problem)
        return draft(editor)

    @wraps(vec)
    def vector(editor, key, label):
        boxes = boxesOf(editor._edits[key])
        if isinstance(boxes, XyzBoxes) and (problem := box_problem(boxes, editor.tr(label))):
            raise se.FormError(problem)
        return vec(editor, key, label)

    make_input.su2_vectors = True
    cls._makeInput = make_input
    cls._vec = vector
    cls._draft = checked_draft
