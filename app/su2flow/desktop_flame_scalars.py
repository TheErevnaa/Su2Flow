"""Models > User-defined Scalars for the auxiliary scalars of the SU2 flamelet model."""

import qasync
from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)
from su2flow_ui.base.model.model import Models
from su2flow_ui.view.widgets.resizable_dialog import ResizableDialog
from widgets.async_message_box import AsyncMessageBox
from widgets.flat_push_button import FlatPushButton
from widgets.themed_icon import load_themed_icon
from .boundary_names import shown
from .desktop_energy import document
from . import flame_scalars as fs
from .species import number
from .zone_status import by_zone


NAME, SOURCES, REMOVE = range(3)


def buttons(dialog, accept):
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    box.accepted.connect(accept)
    box.rejected.connect(dialog.reject)
    return box


class Editor(ResizableDialog):
    def __init__(self, parent, index):
        super().__init__(parent)
        self.index = index
        self.owner = parent
        self.setObjectName("UserDefinedScalarDialog")
        self.setWindowTitle("User-defined Scalar")
        case = parent.original
        row = parent.rows[index] if index is not None else None
        layout = QVBoxLayout(self)
        top = QFormLayout()
        self.name = QLineEdit(row.name if row else "")
        self.name.setObjectName("fieldName")
        self.name.setReadOnly(parent.restart)
        top.addRow("Name", self.name)
        layout.addLayout(top)
        self.note = QLabel(
            "Use lookup table source names. Confirm they exist before solving. NULL gives zero consumption."
        )
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        groups = []
        for title in ("Flamelet sources", "Transport values"):
            group = QGroupBox(title)
            groups.append(QFormLayout(group))
            layout.addWidget(group)
        sources, transport = groups
        layout.addStretch()
        layout.addWidget(buttons(self, self.save))
        self.inputs = {}

        def field(layout, label, key, value):
            edit = QLineEdit(
                "" if value is None else str(float(value)) if isinstance(value, float) else str(value)
            )
            edit.setObjectName(key)
            edit.setAccessibleName(label)
            self.inputs[key] = edit
            layout.addRow(label, edit)

        field(sources, "Production", fs.SOURCES + "_0", row.production if row else "")
        field(sources, "Consumption", fs.SOURCES + "_1", row.consumption if row else "NULL")
        field(transport, "Initial value", fs.INITIAL, row.initial if row else None)
        self.limits = fs.BOUNDS if case.get(fs.BOUNDS[0]).value else ()
        for i, k in enumerate(self.limits):
            field(transport, ("Minimum", "Maximum")[i], k, row.limits[i] if row else None)
        self.inlets = []
        for i, inlet in enumerate(case.get(fs.INLETS).value or ()):
            key = fs.INLETS + "_" + str(i)
            self.inlets.append(key)
            field(transport, inlet.marker, key, row.inlets[i] if row else None)

    def save(self):
        def value(key):
            return number(self.inputs[key].text(), self.inputs[key].accessibleName())

        try:
            row = fs.Scalar(
                self.name.text().strip(),
                self.inputs[fs.SOURCES + "_0"].text().strip(),
                self.inputs[fs.SOURCES + "_1"].text().strip(),
                value(fs.INITIAL),
                tuple(map(value, self.limits)),
                tuple(map(value, self.inlets)),
            )
            rows = self.owner.rows.copy()
            if self.index is None:
                rows.append(row)
            else:
                rows[self.index] = row
            self.owner.stage(rows)
        except ValueError as exc:
            self.note.setText(shown(exc))
            return
        self.accept()


class Scalars(ResizableDialog):
    def preferredSize(self):
        return QSize(460, 340)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("UserDefinedScalarsDialog")
        self.setWindowTitle("User-defined Scalars")
        self._dialog = None
        layout = QVBoxLayout(self)
        heading = QLabel("User-defined Scalars")
        heading.setProperty("role", "heading")
        layout.addWidget(heading)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.tree = QTreeWidget()
        self.tree.setObjectName("scalars")
        self.tree.setHeaderLabels(["Name", "Production / consumption", ""])
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(NAME, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(SOURCES, QHeaderView.Stretch)
        self.tree.setColumnWidth(REMOVE, 20)
        self.tree.itemDoubleClicked.connect(self._openScalarEditDialog)
        layout.addWidget(self.tree)
        self.empty = QLabel("No scalars yet - press Add")
        self.empty.setObjectName("emptyHint")
        layout.addWidget(self.empty)
        row = QHBoxLayout()
        self.add = QPushButton("Add")
        self.add.setObjectName("add")
        self.add.clicked.connect(self._openScalarAddDialog)
        row.addWidget(self.add)
        row.addStretch()
        layout.addLayout(row)
        self.box = buttons(self, self._accept)
        layout.addWidget(self.box)
        self._load()

    def showEvent(self, event):
        # the list is never narrower than its headings, which need the final font
        header = self.tree.header()
        self.tree.setMinimumWidth(header.sectionSizeHint(NAME) + header.sectionSizeHint(SOURCES)
                                  + self.tree.columnWidth(REMOVE) + 2 * self.tree.frameWidth() + 8)
        super().showEvent(event)

    def _load(self):
        self.rows = []
        self.original = None
        self.restart = False
        try:
            case = document().current().case
            self.rows = fs.read(case)
        except (AttributeError, TypeError, ValueError) as exc:
            self.note.setText(shown(exc))
            self.add.hide()
            self.box.button(QDialogButtonBox.Ok).setEnabled(False)
            self.box.button(QDialogButtonBox.Ok).setToolTip(str(exc))
            self._updateEmptyHint()
            return
        self.original = case
        self.restart = bool(case.get("RESTART_SOL").value)
        self.add.setEnabled(not self.restart)
        if self.restart:
            self.add.setToolTip("Restart fixes the scalar names and count.")
        self.render()

    def _updateEmptyHint(self):
        self.empty.setVisible(self.original is not None and not self.rows and not self.restart)

    def render(self):
        tree = self.tree
        tree.clear()
        self.note.setText(
            "Restart fixes the scalar names and count. Double-click to inspect sources."
            if self.restart
            else "Double-click to edit. The flamelet table supplies diffusivity."
        )
        for i, row in enumerate(self.rows):
            item = QTreeWidgetItem([row.name, f"{row.production} / {row.consumption}"])
            tree.addTopLevelItem(item)
            button = FlatPushButton(load_themed_icon(":/icons/trash-outline.svg"), "")
            button.setObjectName("addScalarRemoveButton")
            button.setAccessibleName("Remove " + row.name)
            button.setEnabled(not self.restart)
            button.setToolTip("Restart fixes the scalar names and count." if self.restart else "Remove")
            button.clicked.connect(lambda checked=False, index=i: self._removeScalar(index))
            tree.setItemWidget(item, REMOVE, button)
        self._updateEmptyHint()

    def _openScalarAddDialog(self):
        self._dialog = Editor(self, None)
        self._dialog.open()

    def _openScalarEditDialog(self, item):
        self._dialog = Editor(self, self.tree.indexOfTopLevelItem(item))
        self._dialog.open()

    def stage(self, rows):
        fs.changes(self.original, rows)
        self.rows = rows
        self.render()

    @qasync.asyncSlot()
    async def _removeScalar(self, index):
        current = self.rows
        if await AsyncMessageBox().confirm(
            self, "Delete Scalar", f'Remove "{current[index].name}" and its transport entries?'
        ):
            if self.rows is current:
                try:
                    self.stage(current[:index] + current[index + 1 :])
                except ValueError as exc:
                    self.note.setText(shown(exc))

    def _accept(self):
        doc = document()
        if self.original is None or doc.pending or doc.session.case is not self.original:
            self.note.setText("Settings changed. Cancel and reopen User-defined Scalars.")
            return
        try:
            edits = fs.changes(self.original, self.rows)
            if edits:
                doc.session.apply_fields(edits)
                doc.refresh()
        except ValueError as exc:
            self.note.setText(shown(exc))
            return
        QDialog.accept(self)


def status():
    doc = document()
    if not doc:
        return "—"
    case = doc.session.case

    def state(scope):
        if case.get("KIND_SCALAR_MODEL", scope).value != "FLAMELET":
            return "Off"
        return f"Flamelet · {len(case.get(fs.NAMES, scope).value or ())}"
    return by_zone(case, state) if case.zone_scopes() else state("master")


def bind(page):
    item = page.su2_scalars = page._items[Models.SCALARS]
    item.dialogClass = Scalars
    item._load = status
    item.load()
