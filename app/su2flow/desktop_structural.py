"""Original Structural Mechanics dialog bound to a single SU2 solid solver."""

from math import isfinite
import re

from PySide6.QtWidgets import QComboBox, QFormLayout, QLineEdit, QWidget
from su2flow_ui.base.model.model import Models
from su2flow_ui.view.setup.models.structural_dialog import StructuralDialog
from .boundary_names import shown
from .desktop_energy import document
from .plain_names import name

PLANE = "FORMULATION_ELASTICITY_2D"
GEOMETRY, MODEL, COMPRESS = "GEOMETRIC_CONDITIONS", "MATERIAL_MODEL", "MATERIAL_COMPRESSIBILITY"
SMALL, LARGE = "SMALL_DEFORMATIONS", "LARGE_DEFORMATIONS"
ALPHA = "MATERIAL_THERMAL_EXPANSION_COEFF"
REFERENCE = "MATERIAL_REFERENCE_TEMPERATURE"
TEMPERATURE = "FREESTREAM_TEMPERATURE"
SOLVERS = {"thermal": "HEAT_EQUATION", "structural": "ELASTICITY"}


def dimension(doc):
    fmt = doc.session.case.get("MESH_FORMAT").value
    if fmt in ("RECTANGLE", "BOX"):
        return 2 if fmt == "RECTANGLE" else 3
    geometry = getattr(doc.window, "su2_geometry", None)
    if geometry and len(geometry[1].zones) == 1:
        return geometry[1].zones[0].ndime


def status():
    doc = document()
    if not doc:
        return "—"
    case = doc.session.case
    if case.zone_scopes():
        return "Per zone"
    solver = case.get("SOLVER").value
    if solver == "ELASTICITY":
        if dimension(doc) == 2:
            return "Structural · " + (
                "Plane stress" if case.get(PLANE).value == "PLANE_STRESS" else "Plane strain"
            )
        return "Structural"
    return "Off"


class SolidDialog(StructuralDialog):
    WORDS = {GEOMETRY: "Deformation", MODEL: "Material law", COMPRESS: "Compressibility"}

    def _load(self):
        self.original = None
        self.analysis_combo.relabel(
            {"thermal": "Solid (HEAT_EQUATION)", "structural": "Structural solid (ELASTICITY)"}
        )
        doc = document()
        try:
            case = doc.current().case
            if self._multiRegion or case.zone_scopes() or case.get("SOLVER").value == "MULTIPHYSICS":
                self._multiRegion = True
                self.multi_region_note.setText(
                    "Choose the solver for each solid zone in Zone Conditions."
                )
                self.multi_region_note.show()
                self.analysis_combo.hide()
                for form in self.findChildren(QFormLayout):
                    label = form.labelForField(self.analysis_combo)
                    if label:
                        label.hide()
                self.settings_group.hide()
                self.ok_btn.hide()
                self.cancel_btn.hide()
                self.open_cell_zones_btn.show()
                self.close_btn.show()
                return
            get = lambda key: case.get(key).value
            coefficients = tuple(float(a) for a in get(ALPHA))
            self.thermal = (
                get("SYSTEM_MEASUREMENTS") == "SI"
                and get("MATERIAL_MODEL") == "LINEAR_ELASTIC"
                and get("GEOMETRIC_CONDITIONS") == "SMALL_DEFORMATIONS"
                and len(coefficients) == 1
                and all(
                    len(get(k)) == 1 for k in ("ELASTICITY_MODULUS", "POISSON_RATIO", "MATERIAL_DENSITY")
                )
            )
            self.initial = {
                ALPHA: coefficients[0],
                REFERENCE: float(get(REFERENCE)),
                TEMPERATURE: float(get(TEMPERATURE)),
            }
        except (TypeError, ValueError, IndexError) as exc:
            self.analysis_combo.setEnabled(False)
            self.settings_group.setEnabled(False)
            self.ok_btn.setEnabled(False)
            self.warning_label.setText(shown(str(exc) or "Check solid settings."))
            return
        self.inputs = {}
        self.form = QWidget(self.settings_group)
        layout = QFormLayout(self.form)
        layout.setContentsMargins(0, 0, 0, 0)
        for key, label in (
            (ALPHA, "Expansion (1/K)"),
            (REFERENCE, "Reference (K)"),
            (TEMPERATURE, "Uniform (K)"),
        ):
            value = self.initial[key]
            edit = QLineEdit("" if key == ALPHA and not value else str(value))
            edit.setObjectName(key)
            edit.setToolTip('SU2 name: '+key)
            edit.setAccessibleName(label)
            layout.addRow(label, edit)
            self.inputs[key] = edit
        self.settings_group.layout().addWidget(self.form)
        self.deformation = QComboBox(objectName="deformation_combo")
        self.deformation.setAccessibleName("Deformation")
        self.deformation.setToolTip(GEOMETRY)
        self.deformation.addItem("Small", SMALL)
        self.deformation.addItem("Large", LARGE)
        self.deformation.setCurrentIndex(self.deformation.findData(get(GEOMETRY)))
        self.shape, self.law = get(GEOMETRY), get(MODEL)
        row = QFormLayout()
        row.addRow("Deformation", self.deformation)
        self.settings_group.layout().insertLayout(0, row)
        self.deformation.currentIndexChanged.connect(self._toggle_analysis)
        self.thermal_stress_cb.setChecked(any(coefficients))
        self.thermal_stress_cb.setEnabled(self.thermal)
        self.plane_stress_cb.setChecked(get(PLANE) == "PLANE_STRESS")
        self.ndim = dimension(doc)
        self.plane_stress_cb.setEnabled(self.ndim == 2)
        self.original = case
        self.solver = get("SOLVER")
        self.thermal_stress_cb.toggled.connect(self._toggle_analysis)
        self.analysis_combo.setCurrentIndex(
            self.analysis_combo.findData(next((k for k, v in SOLVERS.items() if v == self.solver), None))
        )
        self._toggle_analysis()

    def _toggle_analysis(self, *_):
        if getattr(self, "original", None) is None:
            return
        solver = SOLVERS.get(self.analysis_combo.currentText())
        structural = solver == "ELASTICITY"
        self.settings_group.setVisible(structural)
        self.settings_group.setEnabled(structural)
        small = self.deformation.currentData() == self.shape
        self.form.setVisible(self.thermal and small and self.thermal_stress_cb.isChecked())
        self.thermal_stress_cb.setEnabled(self.thermal and small)
        self.ok_btn.setEnabled(bool(solver))
        notes = []
        if not solver:
            notes.append("Select an analysis to replace the current solver.")
        elif solver != self.solver:
            notes.append(
                f"OK changes {self.solver} to {solver}. Review retained boundaries and materials before running."
            )
        if structural:
            if self.ndim != 2:
                notes.append("Plane stress requires a loaded 2D mesh or RECTANGLE.")
            if not self.thermal:
                notes.append(
                    "Edit thermal expansion under More settings for other units, materials or deformation models."
                )
            elif self.initial[ALPHA] and not self.thermal_stress_cb.isChecked():
                notes.append("OK sets thermal expansion to zero.")
            changes = self._deformation_edits()
            if changes:
                notes.append("OK also changes: " + ", ".join(
                    f"{self.WORDS[key]} to {name(key, value)}" for key, value in changes.items()) + ".")
        self.warning_label.setText(shown(" ".join(notes)))

    def _deformation_edits(self):
        """What the chosen deformation changes: the geometry and, with it, the material law that fits."""
        shape = self.deformation.currentData()
        if shape == self.shape:
            return {}
        edits = {GEOMETRY: shape}
        if shape == LARGE and self.law == "LINEAR_ELASTIC":
            edits[MODEL] = "NEO_HOOKEAN"
            edits[COMPRESS] = "COMPRESSIBLE"
        elif shape == SMALL and self.law != "LINEAR_ELASTIC":
            edits[MODEL] = "LINEAR_ELASTIC"
        return edits

    def _accept(self):
        doc = document()
        if (
            self.original is None
            or doc.pending
            or doc.session.case is not self.original
            or dimension(doc) != self.ndim
        ):
            self.warning_label.setText("Settings changed. Cancel and reopen Structural Mechanics.")
            return
        solver = SOLVERS.get(self.analysis_combo.currentText())
        if not solver:
            return
        edits = {}
        if solver != self.solver:
            edits["SOLVER"] = solver
        if solver == "ELASTICITY":
            plane = "PLANE_STRESS" if self.plane_stress_cb.isChecked() else "PLANE_STRAIN"
            if self.ndim == 2 and self.original.get(PLANE).value != plane:
                edits[PLANE] = plane
            changes = self._deformation_edits()
            edits.update(changes)
            if changes:
                pass                    # thermal stress is kept as the file has it
            elif self.thermal and self.thermal_stress_cb.isChecked():
                for key, edit in self.inputs.items():
                    try:
                        text = edit.text().strip()
                        if not re.fullmatch(
                            r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", text
                        ):
                            raise ValueError
                        value = float(text)
                        if not isfinite(value) or (value == 0 if key == ALPHA else value <= 0):
                            raise ValueError
                    except ValueError:
                        self.warning_label.setText(
                            "Enter a finite nonzero expansion coefficient and positive temperatures in K."
                        )
                        edit.setFocus()
                        return
                    if value != self.initial[key]:
                        edits[key] = [value] if key == ALPHA else value
            elif self.thermal and self.initial[ALPHA]:
                edits[ALPHA] = [0.0]
        if edits:
            try:
                doc.session.apply_fields([dict(key=k, value=v) for k, v in edits.items()])
            except ValueError as exc:
                self.warning_label.setText(shown(exc))
                return
            if "SOLVER" in edits:
                doc.bound = None
                doc.loaded = True
            doc.refresh()
        self.accept()


def bind(page):
    item = page.su2_structural = page._items[Models.STRUCTURAL]
    item.dialogClass = SolidDialog
    item._load = status
    item.load()
