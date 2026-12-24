"""SU2 choices for the Function quantity form."""

from functools import wraps

from .boundary_names import shown
from .quantity_surface_choices import _window

LIMIT = "SU2 functions use volume and wall arrays directly. Clear saved boundaries and expressions and use direction 1 0 0 and one layer."
VARIABLE = {"fieldMinMax", "turbulenceFields", "cutLayerAverage", "streamLine"}


def _available(window):
    from . import quantity_function as backend

    try:
        return backend.availability(window)
    except (ValueError, KeyError, AttributeError) as error:
        return dict.fromkeys(backend.NAMES, str(error))


def _cached(owner, window):
    # Availability can load solution history and compute gradients. Avoid rescanning
    # the same case on every keystroke or field toggle in a single form.
    from .desktop_quantities import context

    try:
        region, blocks = context(window)
        grid = blocks["internalMesh"].dataSet
        job = getattr(getattr(window, "su2_job", None), "folder", None)
        session = window.su2_document.session
        identity = (
            region,
            job,
            id(session.case),
            len(session.events),
            id(grid),
            grid.GetMTime(),
            id(getattr(window, "su2_solution", None)),
            id(getattr(window, "su2_geometry", None)),
        )
    except (AttributeError, KeyError, ValueError):
        return _available(window)
    if getattr(owner, "_su2_report_stamp", None) != identity:
        owner._su2_report_off = _available(window)
        owner._su2_report_stamp = identity
    return owner._su2_report_off


def _items(window, key="fieldMinMax"):
    from . import desktop_quantities, quantity_function

    try:
        region, blocks = desktop_quantities.context(window)
        fields = quantity_function.field_choices(
            blocks["internalMesh"].dataSet, key=key
        )
        return [(region, region)], fields
    except (ValueError, KeyError, AttributeError):
        return [], []


def _reason(window, options, off):
    from su2flow_ui.services.results_api import _quantity as qc
    from . import quantity_function as backend

    key = options.get("key")
    if reason := off.get(key):
        return reason
    try:
        if key in backend.PROFILES:
            backend.PROFILES[key]._settings(window, options)
        else:
            backend._settings(qc, options)
    except (TypeError, ValueError) as exc:
        return str(exc)
    regions, fields = _items(window, key)
    if options.get("region") and options["region"] not in dict(regions):
        return "Select a zone from the active SU2 solution."
    selected = qc.words(options.get("fields"))
    if key == "streamLine" and not selected:
        return ""
    if key in VARIABLE and (not selected or not set(selected) <= set(dict(fields))):
        return "Choose fields from the current SU2 solution. Clear unavailable fields."
    return ""


def _dialog_reason(window, options, off):
    """The separate dialog has no reference-temperature box. Name the page that does."""
    from .quantity_heat_transfer import MISSING

    reason = _reason(window, options, off)
    if reason == MISSING:
        return "Compute this report on the Quantities page, which has the reference temperature box."
    return reason


def _mark(combo, unavailable, current):
    from PySide6.QtCore import QSignalBlocker
    from .quantity_function import NAMES

    with QSignalBlocker(combo):
        if current and combo.findData(current) < 0:
            combo.addItem(f"{current} (unavailable)", current)
        for i in range(combo.count()):
            key = combo.itemData(i)
            if not key:
                continue
            from .quantity_choices import mark
            reason = (
                unavailable.get(key, "") if key in NAMES else "Unknown SU2 function."
            )
            mark(combo, i, reason)
        combo.setCurrentIndex(combo.findData(current))


def _forms():
    from PySide6.QtWidgets import QCheckBox
    from su2flow_ui.view.results.workspace import quantity_forms as forms
    from . import quantity_function as backend
    from su2flow_ui.view.results.workspace.quantities_page import QuantitiesPage

    qc = forms.qc
    old_specs, old_defaults = qc.functionSpecs, forms.defaults
    previous = {kind: forms.SPECS[kind] for kind in ("functionObject",)}
    refresh, checks = forms.QuantityForm.refresh, forms.QuantityForm._ch

    def specs():
        window = _window()
        if window is None:
            return old_specs()
        return sorted(backend.NAMES.items(), key=lambda item: item[0] != "fieldMinMax")

    def defaults(kind):
        data = old_defaults(kind)
        if kind == "functionObject" and _window() is not None:
            data["fields"] = ""
        return data

    def rows(kind):
        rows = previous[kind]()
        window = _window()
        if window is None:
            return rows
        for row in rows:
            if row.key == "region":
                row.options = lambda: [("", "Active SU2 zone"), *_items(window)[0]]
            elif row.key == "preview":
                row.caption = "Show SU2 extraction preview"
                row.info = lambda options: backend.preview(window, options)
        if kind == "functionObject":
            rows.insert(1, forms.Row(
                "Reference temperature", "n", "referenceTemperature", unit="K",
                cond=lambda options: options.get("key") == "heatTransferCoeff"))
        return rows

    def chips(form, row):
        window = _window()
        if window is not None and form._kind == "functionObject":
            items = dict(_items(window)[1]) if row.key == "fields" else {}
            if row.key == "fields":
                items.update(_items(window, "turbulenceFields")[1])
                items.update(_items(window, "cutLayerAverage")[1])
                items.update(_items(window, "streamLine")[1])
            for token in qc.words(form.data.get(row.key)):
                items.setdefault(token, f"{token} (saved)")
            row.options = list(items.items())
            row.placeholder = {
                "patches": "Automatic SU2 scope",
                "expressionRefs": "No expression inputs",
            }.get(row.key, "No solution fields")
        return checks(form, row)

    @wraps(refresh)
    def sync(form):
        refresh(form)
        if form._kind not in previous or (window := _window()) is None:
            return
        key = form.data.get("key", "")
        combo = form.control("key")
        off = _cached(form, window)
        _mark(combo, off, key)
        if region := form.data.get("region"):
            from PySide6.QtCore import QSignalBlocker

            control = form.control("region")
            if control.findData(region) < 0:
                with QSignalBlocker(control):
                    control.addItem(f"{region} (unavailable)", region)
                    control.setCurrentIndex(control.count() - 1)
        allowed = dict(_items(window, key)[1]) if key in VARIABLE else {}
        for row, holder, _ in form._rows:
            if row.type == "ch":
                for box in holder.findChildren(QCheckBox):
                    token = box.objectName().removeprefix(form._name(row.key + "."))
                    supported = row.key == "fields" and token in allowed
                    box.setEnabled(supported or box.isChecked())
                    box.setToolTip(
                        ""
                        if supported
                        else "Unavailable for this function. Uncheck to remove."
                    )
            if row.key == "layerCount" or "dirX" in row.keys:
                layer = key == "cutLayerAverage"
                try:
                    reset = any(
                        float(form.data.get(k, v)) != v
                        for k, v in zip(
                            ("dirX", "dirY", "dirZ", "layerCount"), (1, 0, 0, 1)
                        )
                    )
                except (TypeError, ValueError):
                    reset = True
                holder.setEnabled(layer or reset)
                holder.setToolTip("" if layer else LIMIT)
        error = _reason(window, form.data, off)
        was_invalid = bool(combo.styleSheet())
        form._showInputError("key", combo, error)
        if was_invalid and not error:
            # Qt can cache the previous border after the local style is cleared.
            combo.style().unpolish(combo)
            combo.style().polish(combo)
            combo.update()

    original_select = QuantitiesPage._select

    @wraps(original_select)
    def select(page, entry):
        result = original_select(page, entry)
        if entry and entry.kind == "functionObject" and _window() is not None:
            form = page._form
            page._include.show()
            page._exportForm.show()

            def update(key):
                if key == "overTime" and form is page._form:
                    form.refresh()

            page._exportForm.changed.connect(update)
        return result

    QuantitiesPage._select = select

    qc.functionSpecs = specs
    forms.defaults = defaults
    for kind in previous:
        forms.SPECS[kind] = lambda kind=kind: rows(kind)
    forms.QuantityForm.refresh = sync
    forms.QuantityForm._ch = chips


def _function_dialog():
    from su2flow_ui.view.results.reports import function_object_report_dialog as source
    from su2flow_ui.services.results_api import _quantity as qc
    from . import desktop_quantities, quantity_function as backend

    dialog = source.FunctionObjectReportDialog

    def route(name):
        def install_method(method):
            original = getattr(dialog, name)

            @wraps(original)
            def dispatch(self, *args, **kwargs):
                # The wrapper accepts varargs, so Qt passes signal values that the
                # original zero-argument slots would normally discard.
                if name in {"_updatePreview", "_updateFunctionObjectUi",
                            "_savedReportChanged", "_selectBoundaries"}:
                    args = ()
                window = _window()
                if window is None:
                    return original(self, *args, **kwargs)
                return method(self, window, *args, **kwargs)

            setattr(dialog, name, dispatch)
            return method

        return install_method

    @route("_loadFunctionObjects")
    def functions(self, window):
        self._layers.setText("1")
        box = self._functionObject
        self._su2_off = _cached(self, window)
        for key, label in backend.NAMES.items():
            box.addItem(label, key)
        selected = next(
            (key for key in backend.NAMES if key not in self._su2_off),
            box.currentData(),
        )
        _mark(box, self._su2_off, selected)
        self._direction.textChanged.connect(self._updatePreview)
        self._layers.textChanged.connect(self._updatePreview)

    @route("_loadRegions")
    def regions(self, window):
        self._region.addItem("Active SU2 zone", "")
        for key, label in _items(window)[0]:
            self._region.addItem(label, key)

    @route("_loadFields")
    def fields(self, window):
        self._fieldSelector.clear()
        for token, label in _items(window, self._functionObject.currentData())[1]:
            self._fieldSelector.addItem(label, token)

    @route("_loadExpressions")
    def expressions(self, window):
        for control in (self._expressionSelector, self._addExpression):
            control.setEnabled(False)
            control.setToolTip(LIMIT)

    @route("_updateFunctionObjectUi")
    def controls(self, window):
        fields(self, window)
        self._updatePreview()

    @route("_updatePreview")
    def preview(self, window):
        options = self.reportDefinitionOptions()
        key = options["key"]
        off = _cached(self, window)
        if off is not self._su2_off:
            self._su2_off = off
            _mark(self._functionObject, off, key)
            fields(self, window)
        if getattr(self, "_resultRowsData", None):
            self._showResultRows([])
            self._lastStatus = "Not run"
        variable = key in VARIABLE
        self._fields.setEnabled(
            bool(variable or options["fields"] or self._expressionRefs)
        )
        self._fieldSelector.setEnabled(variable)
        self._addField.setEnabled(variable)
        self._selectPatches.setEnabled(bool(self._patches))
        self._selectPatches.setText(
            self.tr("Clear") if self._patches else self.tr("Select")
        )
        self._selectPatches.setToolTip("Clear saved boundaries to use this SU2 report.")
        self._removeExpressions.setEnabled(bool(self._expressionRefs))
        layer = key == "cutLayerAverage"
        try:
            reset = any(
                float(options[k]) != v
                for k, v in zip(("dirX", "dirY", "dirZ", "layerCount"), (1, 0, 0, 1))
            )
        except ValueError:
            reset = True
        self._direction.setEnabled(layer or reset)
        self._layers.setEnabled(layer or reset)
        reason = _dialog_reason(window, options, self._su2_off)
        self._compute.setEnabled(not reason)
        self._compute.setToolTip(reason)
        self._description.setText(reason or backend.preview(window, options))
        self._previewType.setText(backend.NAMES.get(key, key))
        self._previewRegion.setText(options["region"] or "Active SU2 zone")
        self._previewFields.setText(options["fields"] or ("Velocity" if key == "streamLine" else "Function inputs"))
        self._previewPatches.setText(options["patches"] or "None")
        self._previewOutput.setText("Streamline samples" if key == "streamLine" else "SU2 report table")
        self._previewTiming.setText("Latest frame")

    @route("_selectBoundaries")
    def clear(self, window):
        self._patches = []
        self._patchesLabel.setText(self.tr("None"))
        self._updatePreview()

    @route("_updateExpressionRefsLabel")
    def refs(self, window):
        self._expressionRefsLabel.setText(
            ", ".join(self._expressionRefs) or self.tr("None")
        )
        self._updatePreview()

    @route("_missingRequiredInput")
    def check(self, window):
        return (
            _dialog_reason(window, self.reportDefinitionOptions(), _cached(self, window))
            or None
        )

    @route("applyReportDefinitionOptions")
    def apply(self, window, options):
        key = (
            options.get("key")
            or options.get("functionObjectKey")
            or self._functionObject.currentData()
        )
        _mark(self._functionObject, self._su2_off, key)
        region = options.get("region", "")
        if self._region.findData(region) < 0:
            self._region.addItem(f"{region} (unavailable)", region)
        self._region.setCurrentIndex(self._region.findData(region))
        self._patches = qc.words(options.get("patches"))
        self._patchesLabel.setText(", ".join(self._patches) or self.tr("None"))
        self._fields.setText(" ".join(qc.words(options.get("fields"))))
        self._setExpressionRefs(qc.words(options.get("expressionRefs")))
        direction = options.get("direction") or [
            options.get(k, v) for k, v in zip(("dirX", "dirY", "dirZ"), (1, 0, 0))
        ]
        self._direction.setText(
            direction if isinstance(direction, str) else " ".join(map(str, direction))
        )
        self._layers.setText(str(options.get("layerCount", 1)))
        self._updateFunctionObjectUi()

    @route("_savedReportChanged")
    def saved(self, window):
        from su2flow_ui.view.results.workspace.quantities_page import _foOptions

        record = self._savedReports.currentData()
        self._name.setText(record.name if record else source.ReportManager.newName())
        self.applyReportDefinitionOptions(_foOptions(record) if record else {})

    @route("_exportRows")
    def export(self, window):
        options = self.reportDefinitionOptions()
        return [
            ["name", self._name.text().strip()],
            ["function", self._functionObject.currentText()],
            *[[key, value] for key, value in options.items() if key != "key"],
            ["lastStatus", self._lastStatus],
            *self._resultRows(),
        ]

    remove_refs = source._removeExpressionRefs

    def remove(dialog):
        if _window() is None:
            return remove_refs(dialog)
        dialog._setExpressionRefs([])

    source._removeExpressionRefs = remove

    compute = source._computeReportUnsaved

    @wraps(compute)
    async def run(self, *args):
        from su2flow_ui.services.results_api.reports import solver_running_refusal

        window = _window()
        if window is None:
            return await compute(self, *args)
        try:
            reason = (
                solver_running_refusal("function report")
                or self._missingRequiredInput()
            )
            if reason:
                raise qc.QuantityRefusal(reason)
            result = desktop_quantities.evaluate(
                window, "functionObject", self.reportDefinitionOptions(), False
            )
        except (ValueError, ArithmeticError, OSError) as exc:
            self._showResultRows([])
            self._lastStatus = "Failed"
            self._description.setText(shown(exc))
            return
        self._lastStatus = "Completed"
        if len(result.headers) == 2:
            rows = [("SU2", label, value) for label, value in result.rows]
        elif result.headers[:2] == ["seed", "step"]:
            rows = [
                (f"Seed {row[0]} · step {row[1]}", label, value)
                for row in result.rows
                for label, value in zip(result.headers[2:], row[2:])
            ]
        else:
            rows = [
                (f"Layer {index}", label, value)
                for index, row in enumerate(result.rows, 1)
                for label, value in zip(result.headers, row)
            ]
        self._showResultRows(rows)
        return result

    source._computeReportUnsaved = run


def install():
    from su2flow_ui.view.results.workspace.quantity_forms import QuantityForm

    if getattr(QuantityForm, "_su2_function_form", False):
        return
    _forms()
    _function_dialog()
    QuantityForm._su2_function_form = True
