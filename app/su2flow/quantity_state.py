"""Guard saved state in the original SU2-backed report forms."""
from functools import wraps

from su2flow_ui.services.results_api import _quantity as qc

from .boundary_names import shown as plain_text
from . import quantity_readability


def _supported(result):
    """Only generated labels carry row units. A marker can literally be 'exit [N]'."""
    if result is None:
        return set()
    native = getattr(result, "si", None) or result
    units = native.units + native.seriesUnits
    if hasattr(native,'_su2_measures'):
        units = [unit for _,_,unit,_ in native._su2_measures]
    elif native.kind == "force" or (
        native.kind == "volume" and native.headers == ["Quantity", "Value"]
    ):
        units = qc.resultUnits(native)
    return {unit for unit, _ in qc.unitChoices(units) if unit}


def compute(backend, window, settings, over_time):
    """Both the API and desktop calculate in native units before presentation."""
    unit = settings.get("displayUnit")
    if unit is None or unit == "":
        return backend.compute(window, settings, overTime=over_time)
    native = dict(settings)
    native.pop("displayUnit")
    result = backend.compute(window, native, overTime=over_time)
    if not isinstance(unit, str) or unit not in _supported(result):
        raise qc.QuantityRefusal(
            f"Display unit {unit!r} does not match this result. Choose Native and compute again."
        )
    return qc.convertResult(result, unit)


OUTDATED = ("The saved value belongs to another solution, time or configuration. "
            "Compute again to update it.")


def _value(entry):
    from .quantity_provenance import summary
    from su2flow_ui.app import app

    return summary(app.window, entry.kind, entry.options, cached=True)


def mark(page):
    """Show which saved values belong to the loaded data. A table of other data is taken off."""
    from .quantity_provenance import state
    from su2flow_ui.app import app

    for row, entry in enumerate(page._entries):
        item = page._definitions.item(row, 3)
        if not _active(entry.kind) or not entry.options.get("lastValue") or item is None:
            continue
        item.setText(_value(entry))
        shown = entry.name == getattr(page._current, "name", None)
        if state(app.window, entry.kind, entry.options, cached=True) == "outdated":
            page._results_by_name.pop(entry.name, None)
            page._lastValues.pop(entry.name, None)
            if shown:
                if page.result() is not None:
                    page._clearResult()
                    page.syncUnitCombo()
                page._showStatus(page.tr(OUTDATED), top=True)
        elif shown and page._status.text() == page.tr(OUTDATED):
            page._status.setText("")


def refresh(window):
    """Called after another solution, zone or time is shown, and at the end of a run."""
    from su2flow_ui.view.results.workspace.quantities_page import QuantitiesPage

    for page in window.findChildren(QuantitiesPage):
        mark(page)
        _renew(page, window)


def _offers(window):
    """The boundaries and times that the force form offers."""
    from . import quantity_force

    found = []
    for part in (quantity_force.boundary_choices, quantity_force.seconds):
        try:
            found.append(part(window))
        except ValueError:
            found.append(None)
    return found


def _renew(page, window):
    """The force form shows the run of the loaded result. Its entries stay."""
    form = page._form
    if form is None or form._kind != "force" or not _active("force"):
        return
    if _offers(window) != getattr(form, "su2_offers", None):
        page._select(page._current)
    else:
        form.refresh()


def _run_told(page, status, *_):
    """A run that ends brings a new history to the force form."""
    from shiboken6 import isValid
    from su2flow_ui.app import app
    from su2flow_ui.solver_status import SolverStatus

    if status != SolverStatus.RUNNING and isValid(page) and _active("force"):
        mark(page)
        _renew(page, app.window)


def _listen(page):
    """Listen to the open project. Another project is another object."""
    from su2flow_ui.coredb.project import Project

    project = Project.instance() if Project.loaded() else None
    if project is not None and getattr(page, "su2_project", None) is not project:
        page.su2_project = project
        project.solverStatusChanged.connect(page.su2RunTold)


def _active(kind):
    from .desktop_quantities import KINDS

    return kind in KINDS and quantity_readability._su2()


def _bound(page):
    return _active(getattr(page._current, "kind", None))


def _invalidate(page):
    from su2flow_ui.view.results.graphics import report_annotation

    entry = page._current
    name = entry.name
    page._results_by_name.pop(name, None)
    page._lastValues.pop(name, None)
    entry.options.pop("lastValue", None)
    entry.options.pop("lastTime", None)
    entry.options.pop("su2Source", None)
    entry.options.pop("su2Run", None)
    page._clearResult()
    row = page._definitions.currentRow()
    if row >= 0:
        item = page._definitions.item(row, 3)
        if item is not None:
            item.setText(page.tr("not computed yet"))
    report_annotation.notify(name, "")
    page.syncUnitCombo()


def _guard_times(form, row):
    """Keep native defaults for empty boxes. Preserve previously entered values."""
    from PySide6.QtCore import QSignalBlocker
    from PySide6.QtWidgets import QLabel
    from su2flow_ui.services.results_api import _quantity_p4 as p4

    spec, holder, sync = form._rows[-1]

    def restore():
        saved = {key: form.data.get(key) for key in row.keys}
        sync()
        if row.cond and not row.cond(form.data):
            return
        for key, value in saved.items():
            if value is None or value == "":
                continue
            combo = form.control(key)
            form.data[key] = value
            if combo.findData(str(value)) < 0:
                with QSignalBlocker(combo):
                    combo.addItem(form.tr("{0} (saved)").format(value), str(value))
                    combo.setCurrentIndex(combo.count() - 1)
        if len(row.keys) == 2:
            hint = holder.findChild(QLabel, form._name(row.key) + "Hint")
            problem = p4.rangeOrderProblem(*(form.data.get(k) for k in row.keys))
            hint.setText(plain_text(problem or ""))
            hint.setVisible(bool(problem))

    form._rows[-1] = spec, holder, restore


def install():
    from . import quantity_flow_units
    quantity_flow_units.install(qc)
    from PySide6.QtCore import QSignalBlocker
    from su2flow_ui.view.results.workspace.quantity_forms import QuantityForm
    from su2flow_ui.view.results.workspace.quantities_page import (
        QuantitiesCommandHost, QuantitiesPage)
    from su2flow_ui.services.results_api._quantity import inputs

    original = QuantitiesPage._select
    if getattr(original, "su2_state", False):
        return
    trange = QuantityForm._trange
    sync = QuantitiesPage.syncUnitCombo
    listed = QuantitiesPage.refresh
    host_state = QuantitiesCommandHost.state

    @wraps(listed)
    def refreshed(page, *args, **kwargs):
        listed(page, *args, **kwargs)
        mark(page)
        _listen(page)

    @wraps(host_state)
    def command_state(host):
        out = host_state(host)
        for row, entry in zip(out["definitions"], host._page._entries):
            if _active(entry.kind):
                row["last_value"] = _value(entry)
        return out

    @wraps(trange)
    def time_row(form, row):
        trange(form, row)
        if _active(form._kind):
            _guard_times(form, row)

    @wraps(sync)
    def sync_units(page, result=None):
        sync(page, result)
        if not _bound(page):
            return
        combo = page._unitCombo
        supported = _supported(result)
        saved = page._current.options.get("displayUnit")
        with QSignalBlocker(combo):
            for index in reversed(range(combo.count())):
                unit = combo.itemData(index)
                if unit and unit != saved and unit not in supported:
                    combo.removeItem(index)
            if saved and saved not in supported:
                combo.setToolTip(page.tr(
                    "This saved unit needs a matching dimensional result. "
                    "Choose Native to clear the conversion."
                ))

    @wraps(original)
    def select(page, entry):
        out = original(page, entry)
        if entry is not None and page._status.text() == page.tr(OUTDATED):
            page._status.setText("")
        if any(entry is e for e in page._entries):
            mark(page)
        if not _bound(page) or page._form is None:
            return out
        form = page._form
        if entry.kind == "force":
            from su2flow_ui.app import app
            form.su2_offers = _offers(app.window)
        previous = inputs(entry.options, "displayUnit")

        def changed(key):
            if page._form is not form or not _bound(page):
                return
            # One press can change more than its own key, such as Over and the mesh section.
            if previous == inputs(entry.options, "displayUnit"):
                return
            if entry.kind == "point" and key == "fields" and not qc.words(entry.options.get(key)):
                for token in ("field", "fieldCategory", "fieldCodeName", "fieldComponent"):
                    entry.options.pop(token, None)
            previous.clear()
            previous.update(inputs(entry.options, "displayUnit"))
            if (entry.options.get("lastValue") or entry.options.get("lastTime")
                    or entry.name in page._results_by_name or entry.name in page._lastValues):
                _invalidate(page)
                page._showStatus(page.tr("Definition changed. Compute again to update the result."), top=True)

            if entry.kind == "surface" and key == "region":
                # The classic marker checkboxes capture their choices at construction.
                page._select(entry)

        form.changed.connect(changed)
        page._exportForm.changed.connect(lambda key: changed(key) if key == "overTime" else None)
        return out

    def guarded_unit(method):
        @wraps(method)
        def apply(page, unit):
            if _bound(page) and unit and unit not in _supported(page.result()):
                page._status.setText(page.tr("Choose Native or a unit matching the computed result."))
                page.syncUnitCombo(page.result())
                return None
            converted = method(page, unit)
            if _bound(page) and converted is not None and converted.lastValue:
                options = page._current.options
                if options.get("lastValue") != converted.lastValue:
                    options["lastValue"] = converted.lastValue
                    page._saveCurrent()
            return converted
        return apply

    def guarded_compute(method):
        @wraps(method)
        async def run(page):
            entry = page._current
            result = await method(page)
            if entry is not None and entry is page._current and _bound(page):
                if result is None and page.result() is None:
                    _invalidate(page)
                    page._saveCurrent()
                elif result is not None and result.time is None and "lastTime" in entry.options:
                    entry.options.pop("lastTime")
                    page._saveCurrent()
            return result
        return run

    select.su2_state = True
    QuantityForm._trange = time_row
    QuantitiesPage._select = select
    QuantitiesPage.refresh = refreshed
    QuantitiesPage.su2RunTold = _run_told
    QuantitiesCommandHost.state = command_state
    QuantitiesPage.syncUnitCombo = sync_units
    for suffix in ("", "Local"):
        for name, guard in (("setDisplayUnit", guarded_unit), ("computeCurrent", guarded_compute)):
            setattr(QuantitiesPage, name + suffix, guard(getattr(QuantitiesPage, name + suffix)))
