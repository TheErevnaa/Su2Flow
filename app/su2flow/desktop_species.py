"""Models > Species & Combustion for the nonreacting mass fractions of SU2 8.6.0."""

from copy import copy
from math import fsum

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtGui import QColor, QValidator
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPushButton, QRadioButton, QScrollArea, QSizePolicy, QSpinBox, QTableWidget, QTableWidgetItem,
    QTabWidget, QVBoxLayout, QWidget,
)
from su2flow_ui.base.model.model import Models
from su2flow_ui.view.theming import status_colors
from su2flow_ui.view.setup.models.themed_style import themedStyle
from su2flow_ui.view.widgets.layout_sizing import configure_form_layout, configure_responsive_tabs, rows_height
from su2flow_ui.view.widgets.resizable_dialog import ResizableDialog
from .boundary_names import shown
from .desktop_energy import document
from .desktop_model_checks import ModelChecks
from .plain_names import option, species
from . import species as sp
from . import table_enter
from .quantity_choices import mark
from .zone_status import by_zone


def status():
    doc = document()
    if not doc:
        return "—"
    case = doc.session.case

    def state(scope):
        model = case.get(sp.MODEL, scope).value
        return {"NONE": "Off", sp.SPECIES: "Species Transport"}.get(model, str(model))
    return by_zone(case, state) if case.zone_scopes() else state("master")


def fixed(label):
    item = QTableWidgetItem(label)
    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
    return item


def guard(widget, reason):
    widget.setEnabled(False)
    widget.setToolTip(reason)


class SchmidtValidator(QValidator):
    """Keep invalid pastes visible for correction. The shared writer rejects them."""

    def validate(self, text, pos):
        try:
            sp.number(text, sp.TURBULENT, positive=True)
        except ValueError:
            return self.State.Intermediate, text, pos
        return self.State.Acceptable, text, pos


class SpeciesDialog(ResizableDialog):
    LAYOUT_VERSION = 3

    def preferredSize(self):
        return QSize(1100, 760)

    def contentSafeMinimumSize(self):
        return QSize(860, 600)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Species & Combustion")
        self._build()
        self._radioGroup.buttonToggled.connect(self._workflow)
        self._btnCopyMixture.clicked.connect(self._copy)
        self.tabs.currentChanged.connect(self._preview)
        self._load()

    def _build(self):
        outer = QHBoxLayout(self)
        self._workflowGroup = QGroupBox("Model")
        self._workflowGroup.setMinimumWidth(200)
        self._workflowGroup.setMaximumWidth(240)
        self._workflowGroup.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        choices = QVBoxLayout(self._workflowGroup)
        self._radioGroup = QButtonGroup(self)
        self._offRadio, self._speciesRadio = QRadioButton("Off"), QRadioButton("Species Transport")
        for button, name, tip in (
            (self._offRadio, "offRadio", "KIND_SCALAR_MODEL = NONE"),
            (self._speciesRadio, "speciesRadio", "Transport of nonreacting mass fractions\nKIND_SCALAR_MODEL = SPECIES_TRANSPORT"),
        ):
            button.setObjectName(name)
            button.setToolTip(tip)
            self._radioGroup.addButton(button)
            choices.addWidget(button)
        choices.addStretch()
        outer.addWidget(self._workflowGroup)

        right = QVBoxLayout()
        outer.addLayout(right, 1)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("tabs")
        right.addWidget(self.tabs)
        self._buttonBox = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self._buttonBox.accepted.connect(self.accept)
        self._buttonBox.rejected.connect(self.reject)
        right.addWidget(self._buttonBox)
        self.ok = self._buttonBox.button(QDialogButtonBox.Ok)
        self.ok.setDefault(False)                    # Enter in a box or a table never closes the window
        self.ok.setAutoDefault(False)
        self._problem = QLabel()
        self._problem.setObjectName("problemLabel")
        self._problem.setWordWrap(True)
        themedStyle(self._problem, lambda: f"font-weight: bold; color: {status_colors.danger()};")
        self._problem.hide()
        right.insertWidget(right.indexOf(self._buttonBox), self._problem)

        overview = QWidget()
        page = QVBoxLayout(overview)
        self._activeWorkflowLabel = QLabel()
        self._activeWorkflowLabel.setWordWrap(True)
        font = self._activeWorkflowLabel.font()
        font.setBold(True)
        self._activeWorkflowLabel.setFont(font)
        themedStyle(self._activeWorkflowLabel, lambda: f"color: {status_colors.accent()};")
        page.addWidget(self._activeWorkflowLabel)
        self._mixGroup = QGroupBox("Mixture")
        form = QFormLayout(self._mixGroup)
        configure_form_layout(form, wrap=True)
        self.count = QSpinBox()
        self.count.setRange(1, 20)
        self.count.setObjectName(sp.INITIAL + "_count")
        self.count.setAccessibleName("Transported species")
        form.addRow("Transported species", self.count)
        self._mixture = QLabel()
        form.addRow("Fluid", self._mixture)
        self._mixtureSpeciesTable = QTableWidget(0, 2)
        self._mixtureSpeciesTable.setHorizontalHeaderLabels(["Species", "Initial mass fraction (0–1)"])
        self._mixtureSpeciesTable.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self._mixtureSpeciesTable.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self._mixtureSpeciesTable.setToolTip("The solver calculates the last species as 1 − the sum of the others.")
        form.addRow(self._mixtureSpeciesTable)
        page.addWidget(self._mixGroup)
        page.addStretch()

        body = QWidget()
        page = QVBoxLayout(body)
        group = QGroupBox("Diffusion")
        form = QFormLayout(group)
        configure_form_layout(form, wrap=True)
        self._diffusionModelCombo = QComboBox()
        self._diffusionModelCombo.setObjectName("diffusionModelCombo")
        self._diffusionModelCombo.setToolTip("DIFFUSIVITY_MODEL selects the active transport coefficient.")
        form.addRow("Diffusion model", self._diffusionModelCombo)
        self._diffTable = QTableWidget(2, 2)
        self._diffTable.setHorizontalHeaderLabels(["Parameter", "Value"])
        self._diffTable.setToolTip("One positive coefficient applies to all transported species.")
        form.addRow(self._diffTable)
        self._sctEdit = QLineEdit()
        self._sctEdit.setObjectName("sctEdit")
        form.addRow("Turbulent Schmidt number", self._sctEdit)
        page.addWidget(group)
        self._boundGroup = QGroupBox("Inlet mass fractions (0–1, sum at most 1)")
        inlet = QVBoxLayout(self._boundGroup)
        self._boundariesTable = QTableWidget()
        inlet.addWidget(self._boundariesTable)
        row = QHBoxLayout()
        self._btnCopyMixture = QPushButton("Copy initial fractions to inlets")
        self._btnCopyMixture.setObjectName("btnCopyMixture")
        row.addWidget(self._btnCopyMixture)
        row.addStretch()
        inlet.addLayout(row)
        self._boundaryStatusLabel = QLabel()
        themedStyle(self._boundaryStatusLabel, lambda: f"font-weight: bold; color: {status_colors.danger()};")
        inlet.addWidget(self._boundaryStatusLabel)
        page.addWidget(self._boundGroup)
        # At compact heights the body scrolls. The inlet table keeps its rows.
        transport = QScrollArea()
        transport.setFrameShape(QScrollArea.NoFrame)
        transport.setWidgetResizable(True)
        transport.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        transport.setWidget(body)

        self._diagnosticsPanel = ModelChecks(self)
        self._previewText = self._diagnosticsPanel.preview_text
        self._validationList = self._diagnosticsPanel.validation_list
        for widget, title, tip in (
            (overview, "Overview", "Species and initial mass fractions"),
            (transport, "Transport", "Diffusion and inlets"),
            (self._diagnosticsPanel, "Checks", "Checks and the configuration"),
        ):
            self.tabs.setTabToolTip(self.tabs.addTab(widget, title), tip)
        configure_responsive_tabs(self.tabs, ["Mix", "Tr.", "Check"])

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not isinstance(self.focusWidget(), QPushButton):
            event.accept()
            if isinstance(self.focusWidget(), QTableWidget):
                table_enter.advance(self.focusWidget())
            return
        super().keyPressEvent(event)

    def _load(self):
        self.original = None
        self._typed = False
        for table in (self._mixtureSpeciesTable, self._boundariesTable, self._diffTable):
            table_enter.bind(table)
        try:
            case = document().current().case
            initial, self.markers, self.supplied = sp.read(case)
        except (ValueError, TypeError, AttributeError) as exc:
            self._offRadio.setChecked(True)          # a model is always chosen
            self._workflowGroup.setEnabled(False)
            self._workflowGroup.setToolTip(shown(exc))
            self._activeWorkflowLabel.setText(shown(exc))
            self._activeWorkflowLabel.show()
            self._mixGroup.hide()
            self.tabs.setTabVisible(1, False)
            self.ok.setEnabled(False)
            self.ok.setToolTip(str(exc))
            self._validationList.addItem(shown(exc))
            return
        self.original = case
        mixture = {
            "STANDARD_AIR": "Compressible standard air",
            "IDEAL_GAS": "Compressible ideal gas",
            "CONSTANT_DENSITY": "Constant-density mixture",
            "FLUID_MIXTURE": "Variable-density species mixture",
        }
        self._mixture.setText(mixture[case.get("FLUID_MODEL").value])
        components = case.get("MOLECULAR_WEIGHT").value if case.get("FLUID_MODEL").value == "FLUID_MIXTURE" else ()
        self.count.setValue(len(initial) or max(len(components or ()) - 1, 1))
        if initial:
            guard(
                self.count, "Change existing species counts and related lists together under More settings."
            )
        self._mixtureSpeciesTable.itemChanged.connect(self._remainder)
        self._resize()
        self.count.valueChanged.connect(self._resize)
        self._sctEdit.setText(str(float(case.get(sp.TURBULENT).value)))
        if case.get("SOLVER").value not in ("RANS", "INC_RANS"):
            guard(self._sctEdit, "The turbulent Schmidt number needs a RANS solver.")
        else:
            self._sctEdit.setValidator(SchmidtValidator(self._sctEdit))
            self._sctEdit.setToolTip("Enter one positive turbulent Schmidt number (dimensionless).")
        for key in sp.COEFFICIENT:
            self._diffusionModelCombo.addItem(option(sp.DIFF, key)[0], key)
        flamelet = self._diffusionModelCombo.count()
        self._diffusionModelCombo.addItem(option(sp.DIFF, "FLAMELET")[0], "FLAMELET")
        mark(self._diffusionModelCombo, flamelet, "needs the flamelet fluid model")
        self._diffusionModelCombo.setCurrentIndex(
            self._diffusionModelCombo.findData(case.get(sp.DIFF).value)
        )
        for row, key in enumerate(sp.COEFFICIENT.values()):
            self._diffTable.setItem(row, 0, fixed(("Diffusivity (m²/s)", "Laminar Schmidt")[row]))
            self._diffTable.setItem(row, 1, QTableWidgetItem(str(float(case.get(key).value))))
        self._diffTable.horizontalHeader().setStretchLastSection(True)
        self._diffTable.resizeColumnToContents(0)
        self._boundariesTable.itemChanged.connect(self._boundaryStatusLabel.clear)
        for table in (self._mixtureSpeciesTable, self._boundariesTable, self._diffTable):
            table.itemChanged.connect(self._check_cell)
        self._diffusionModelCombo.currentIndexChanged.connect(self._diffusion)
        self._diffusion()
        (self._speciesRadio if case.get(sp.MODEL).value == sp.SPECIES else self._offRadio).setChecked(
            True
        )
        self._workflow()

    def _check_cell(self, item):
        table = item.tableWidget()
        if not item.column() or not item.flags() & Qt.ItemIsEditable:
            return
        coefficient = table is self._diffTable
        if coefficient:
            name = table.item(item.row(), 0).text()
        elif table is self._boundariesTable:
            name = f"{self.markers[item.row()]} {self._species(item.column() - 1)}"
        else:
            name = f"Initial {self._species(item.row())}"
        limit = "positive number" if coefficient else "mass fraction from 0 to 1"
        try:
            value = sp.number(item.text(), name, positive=coefficient)
            valid = coefficient or 0 <= value <= 1
        except ValueError:
            valid = False
        with QSignalBlocker(table):
            item.setToolTip(f"{name} requires one {limit}.")
            item.setData(Qt.ForegroundRole, None if valid else QColor(status_colors.danger()))

    def _workflow(self, *_):
        if getattr(self, "original", None) is None:
            return
        enabled = self._speciesRadio.isChecked()
        self._mixGroup.setVisible(enabled)
        self.tabs.setTabVisible(1, enabled)
        self._activeWorkflowLabel.setText(
            "Select Species Transport to solve nonreacting mass fractions. Off retains the existing species inputs."
        )
        self._activeWorkflowLabel.setVisible(not enabled)
        self._preview()

    def _species(self, index):
        return species(self.original, index)

    def _diffusion(self):
        for row in range(2):
            self._diffTable.setRowHidden(row, row != self._diffusionModelCombo.currentIndex())
        rows_height(self._diffTable, 1)
        self._diffTable.setMaximumHeight(self._diffTable.minimumHeight())

    def _resize(self):
        count = self.count.value()
        table = self._mixtureSpeciesTable
        old = table.rowCount()
        table.blockSignals(True)
        if old:
            table.removeRow(old - 1)
        table.setRowCount(count + 1)
        values = self.original.get(sp.INITIAL).value or ()
        inlet = self._boundariesTable
        inlet.setColumnCount(count + 1)
        inlet.setHorizontalHeaderLabels(["Inlet"] + [self._species(i) for i in range(count)])
        inlet.setRowCount(len(self.markers))
        for row, marker in enumerate(self.markers):
            inlet.setItem(row, 0, fixed(marker))
            for i, value in enumerate(self.supplied.get(marker, [""] * count)):
                if not inlet.item(row, i + 1):
                    inlet.setItem(
                        row, i + 1, QTableWidgetItem(str(value) if value == "" else str(float(value)))
                    )
        for i in range(count):
            table.setItem(i, 0, fixed(self._species(i)))
            if not table.item(i, 1):
                table.setItem(i, 1, QTableWidgetItem(str(float(values[i])) if values else ""))
        table.setItem(count, 0, fixed(f"{self._species(count)} (remainder)"))
        table.setItem(count, 1, fixed(""))
        table.blockSignals(False)
        rows_height(table)
        rows_height(inlet)
        self._remainder()

    def _initial(self):
        return [self._mixtureSpeciesTable.item(i, 1).text() for i in range(self.count.value())]

    def _remainder(self, item=None):
        self._typed = self._typed or item is not None
        table = self._mixtureSpeciesTable
        try:
            remaining = str(round(1 - fsum(sp.fractions(self._initial(), sp.INITIAL)), 14))
        except ValueError:
            remaining = "Check fractions" if self._typed else ""
        table.blockSignals(True)
        table.item(self.count.value(), 1).setText(remaining)
        table.blockSignals(False)

    def _copy(self):
        try:
            values = sp.fractions(self._initial(), sp.INITIAL)
        except ValueError as exc:
            self._boundaryStatusLabel.setText(shown(exc))
            return
        for row in range(len(self.markers)):
            for i, value in enumerate(values):
                self._boundariesTable.item(row, i + 1).setText(str(value))
        self._boundaryStatusLabel.setText("Copied initial fractions to every inlet.")

    def _changes(self):
        doc = document()
        if self.original is None or doc.pending or doc.session.case is not self.original:
            raise ValueError("Settings changed. Cancel and reopen Species & Combustion.")
        inlets = {
            marker: [self._boundariesTable.item(row, i + 1).text() for i in range(self.count.value())]
            for row, marker in enumerate(self.markers)
        }
        model = self._diffusionModelCombo
        return sp.edits(
            self.original,
            self._speciesRadio.isChecked(),
            self._initial(),
            inlets,
            model.currentData(),
            self._diffTable.item(model.currentIndex(), 1).text(),
            self._sctEdit.text(),
        )

    def _preview(self):
        if (
            getattr(self, "original", None) is None
            or self.tabs.currentWidget() != self._diagnosticsPanel
        ):
            return
        self._validationList.clear()
        self._previewText.clear()
        try:
            changes = self._changes()
            draft = copy(document().session)
            draft.events = []
            if changes:
                draft.apply_fields(changes)
            self._previewText.setPlainText(
                draft.case.to_bytes("master").decode("utf-8", errors="replace")
            )
            issues = draft.validate_case()
            for issue in issues:
                self._validationList.addItem(shown(f"{issue['key']} · {issue['message']}"))
            if not issues:
                self._validationList.addItem("Species inputs checked.")
        except ValueError as exc:
            self._validationList.addItem(shown(exc))

    def accept(self):
        self._problem.hide()
        try:
            changes = self._changes()
            if changes:
                doc = document()
                doc.session.apply_fields(changes)
                doc.refresh()
        except ValueError as exc:
            self._point_at(shown(exc))
            return
        QDialog.accept(self)

    def _point_at(self, reason):
        """Keep the window open, say why, and go to the first cell that holds a wrong value."""
        wrong = None
        for tab, table in ((0, self._mixtureSpeciesTable), (1, self._boundariesTable), (1, self._diffTable)):
            for row in range(table.rowCount()):
                for column in range(1, table.columnCount()):
                    item = table.item(row, column)
                    if item is None or not item.flags() & Qt.ItemIsEditable or table.isRowHidden(row):
                        continue
                    self._check_cell(item)
                    if wrong is None and item.data(Qt.ForegroundRole) is not None:
                        wrong = tab, table, row, column, item.toolTip()
        if wrong:
            tab, table, row, column, cell_reason = wrong
            self.tabs.setCurrentIndex(tab)
            table.setCurrentCell(row, column)
            reason = cell_reason
        self._problem.setText(reason)
        self._problem.show()


def bind(page):
    item = page.su2_species = page._items[Models.SPECIES_COMBUSTION]
    item.dialogClass = SpeciesDialog
    item._load = status
    item.load()
