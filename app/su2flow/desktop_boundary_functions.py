"""Function arguments for the serial SU2Flow inlet and thermal overrides."""

import ast

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from .boundary_names import shown
from .thermal_driver import FUNCTIONS, expression


def _arguments(text):
    """Recognise an existing complete call, preserving the argument literals."""
    text = text.strip()
    if text:
        try:
            expression(text)
        except ValueError:
            pass
        else:
            node = ast.parse(text, mode="eval").body
            if isinstance(node, ast.Call):
                return node.func.id, [
                    ast.get_source_segment(text, arg) for arg in node.args
                ]
    return "fmax", [text]


def attach(field):
    """Use a native, field-local action without moving the adjacent controls."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    font = field.font()
    font.setPixelSize(44)
    font.setBold(True)
    font.setItalic(True)
    painter.setFont(font)
    painter.setPen(field.palette().color(QPalette.Text))
    painter.drawText(pixmap.rect(), Qt.AlignCenter, "fx")
    painter.end()
    action = field.addAction(QIcon(pixmap), QLineEdit.TrailingPosition)
    action.setObjectName("su2.boundary.function")
    action.setText("Edit function arguments")
    action.setToolTip("Edit function arguments (Ctrl+Space)")
    action.setShortcut("Ctrl+Space")
    action.setShortcutContext(Qt.WidgetShortcut)
    field.setAccessibleDescription(action.toolTip())

    def edit():
        if field.isEnabled() and not field.isReadOnly():
            dialog = FunctionDialog(field)
            dialog.setAttribute(Qt.WA_DeleteOnClose)
            dialog.open()

    action.triggered.connect(edit)


class FunctionDialog(QDialog):
    def __init__(self, field):
        super().__init__(field)
        self.field = field
        self.original = field.text()
        self.start = max(0, field.selectionStart())
        self.end = (
            field.selectionEnd() if field.hasSelectedText() else len(self.original)
        )
        name, values = _arguments(self.original[self.start : self.end])
        self.setWindowTitle("Boundary function")
        self.resize(360, 215)
        layout = QVBoxLayout(self)
        title = QLabel(wordWrap=True)
        title.setTextFormat(Qt.PlainText)
        title.setText(field.accessibleName())
        layout.addWidget(title)
        self.function = QComboBox()
        self.function.setAccessibleName("Function")
        self.function.addItems(sorted(FUNCTIONS))
        self.function.setCurrentText(name)
        layout.addWidget(self.function)
        grid = self.grid = QGridLayout()
        layout.addLayout(grid)
        self.fields = []
        self.labels = []
        for i in range(2):
            box = QLineEdit(values[i] if i < len(values) else "")
            box.setMinimumWidth(60)
            box.setMinimumHeight(box.sizeHint().height())
            attach(box)
            label = QLabel(wordWrap=True)
            label.setBuddy(box)
            grid.addWidget(label, 0, i)
            grid.addWidget(box, 1, i)
            self.fields.append(box)
            self.labels.append(label)
        layout.addWidget(
            QLabel(
                "Enter one number or formula per box. Use fx to nest a function.",
                wordWrap=True,
            )
        )
        self.error = QLabel(wordWrap=True)
        self.error.setTextFormat(Qt.PlainText)
        self.error.hide()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.function.currentTextChanged.connect(self.update_inputs)
        self.update_inputs(name)
        self.fields[0].setFocus()

    def update_inputs(self, name):
        self.error.hide()
        count = FUNCTIONS[name][1]
        if count == 1 and self.fields[1].text().strip():
            self.function.blockSignals(True)
            self.function.setCurrentText(self.previous)
            self.function.blockSignals(False)
            self.problem(
                self.fields[1],
                "Clear the second argument before choosing a one-input function.",
            )
            return
        self.previous = name
        captions = {"pow": ("Base", "Exponent"), "atan2": ("Y", "X")}.get(
            name, ("First value", "Second value") if count == 2 else ("Value", "")
        )
        for i, (label, box) in enumerate(zip(self.labels, self.fields)):
            self.grid.setColumnStretch(i, int(i < count))
            label.setVisible(i < count)
            box.setVisible(i < count)
            label.setText(captions[i])
            box.setAccessibleName(captions[i])

    def problem(self, field, message):
        self.error.setText(shown(message))
        self.error.show()
        self.layout().activate()
        self.resize(
            self.width(),
            max(self.height(), self.layout().totalHeightForWidth(self.width())),
        )
        field.setFocus()
        field.selectAll()

    def accept(self):
        name = self.function.currentText()
        args = []
        for box in self.fields[: FUNCTIONS[name][1]]:
            text = box.text().strip()
            try:
                expression(text)
            except ValueError as exc:
                if "," in text:
                    self.problem(
                        box,
                        f"{box.accessibleName()} needs one value. Use fx to enter function arguments separately.",
                    )
                    return
                self.problem(
                    box, f"{box.accessibleName()} needs one value or formula. {exc}"
                )
                return
            args.append(text)
        call = f"{name}({', '.join(args)})"
        target = self.field
        combined = self.original[: self.start] + call + self.original[self.end :]
        if (
            target.text() != self.original
            or not target.isEnabled()
            or target.isReadOnly()
        ):
            self.problem(
                self.fields[0],
                "The original formula changed. Cancel and reopen this editor.",
            )
            return
        try:
            expression(combined)
        except ValueError as exc:
            self.problem(self.fields[0], str(exc))
            return
        if combined != self.original:
            target.setSelection(self.start, self.end - self.start)
            target.insert(call)
        super().accept()
