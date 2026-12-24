"""Refresh dependent SU2 reports after a saved cut or cell selection changes."""

from dataclasses import fields, replace
from functools import wraps

from . import quantity_state
from .quantity_sampled import _types
from .quantity_surface_choices import _window

DEPENDENT = ("surface", "volume")


def _signature(obj):
    if isinstance(obj, _types()) or getattr(obj, "operation", "") == "cellSelection":
        return type(obj), tuple(
            str(getattr(obj, f.name)) for f in fields(obj) if f.init
        )
    return None


def _uses(entry, key):
    from su2flow_ui.services.results_api import _quantity as qc

    token = f"scaffold:{key}"
    if entry.kind == "volume":
        options = entry.options
        return options.get("over") == "selection" and options.get("selection") == token
    return entry.kind == "surface" and token in qc.surfaceTokens(entry.options)


def _clear(options):
    for key in ("lastValue", "lastTime", "su2Source", "su2Run"):
        options.pop(key, None)


def _refresh(window, key, detached):
    from su2flow_ui.base.report.report import ReportManager
    from su2flow_ui.view.results.graphics import report_annotation
    from su2flow_ui.view.results.workspace.quantities_page import QuantitiesPage

    pages = window.findChildren(QuantitiesPage)
    for page in pages:
        if getattr(page._current, "kind", "") in DEPENDENT:
            page.flushPending()

    invalid = set()
    stored = {}
    for record in ReportManager.getReportDefinitions():
        if record.uuid in detached or _uses(record, key):
            invalid.add(record.name)
            stored[record.uuid] = record
            if "lastValue" in record.options or "lastTime" in record.options:
                _clear(record.options)
                ReportManager.updateReportDefinition(record)

    for page in pages:
        current = page._current
        for row, entry in enumerate(page._entries):
            if entry.kind not in DEPENDENT or not (
                entry.name in invalid or _uses(entry, key)
            ):
                continue
            invalid.add(entry.name)
            # An explicit API detach has already changed the persisted selection.
            # A stale payload could restore it when the user next opens this row.
            record = stored.get(getattr(entry.payload, "uuid", None))
            if record is not None:
                entry.payload.options = dict(record.options)
                if record.uuid in detached:
                    entry.options = dict(record.options)
                    entry.base = dict(record.options)
            _clear(entry.options)
            page._results_by_name.pop(entry.name, None)
            page._lastValues.pop(entry.name, None)
            item = page._definitions.item(row, 3)
            if item is not None:
                item.setText(page.tr("not computed yet"))
        if current and current.kind in DEPENDENT:
            affected = current.name in invalid or _uses(current, key)
            if affected:
                quantity_state._invalidate(page)
            # The original checklist and list capture labels and IDs only at construction.
            page.refresh()
            page._select(page._current)
            if affected:
                page._status.setText(
                    page.tr(
                        "Saved cell selection changed. Review it and compute again."
                        if current.kind == "volume"
                        else "Saved surface changed. Review the selection and compute again."
                    )
                )
        else:
            # Preserve the live form data binding on other tabs.
            from su2flow_ui.services.results_api import _quantity as qc

            for row, entry in enumerate(page._entries):
                if entry.name in invalid:
                    item = page._definitions.item(row, 2)
                    if item is not None:
                        item.setText(qc.onText(entry.kind, entry.options))
    for name in invalid:
        report_annotation.notify(name, "")


def install():
    from su2flow_ui.base.report.report import ReportManager
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    from su2flow_ui.services.results_api import _quantity as qc
    from su2flow_ui.services.results_api.scaffolds import ScaffoldsAPI
    from su2flow_ui.view.results.workspace.quantity_forms import QuantityForm, _choices

    store = ScaffoldsDB()
    if getattr(store, "_su2_tracking", False):
        return
    snapshots = {}

    def reset():
        snapshots.clear()
        for key, obj in store.getScaffolds().items():
            if (signature := _signature(obj)) is not None:
                snapshots[key] = signature

    def changed(key, detached=()):
        before = snapshots.get(key)
        after = _signature(store.findScaffold(key))
        if before == after and not detached:
            return
        window = _window()
        if window is not None:
            _refresh(window, key, detached)
        if after is None:
            snapshots.pop(key, None)
        else:
            snapshots[key] = after

    async def updated(key):
        changed(key)

    load = ScaffoldsDB.load
    remove = ScaffoldsDB.removeScaffold
    api_remove = ScaffoldsAPI.remove
    checks = QuantityForm._ch

    @wraps(load)
    def loaded(db):
        load(db)
        reset()

    @wraps(remove)
    async def removed(db, scaffold):
        # Classic emits removingScaffold before persistence, which may roll back.
        await remove(db, scaffold)
        changed(scaffold.uuid)

    @wraps(api_remove)
    def api_removed(api, id, *, policy="refuse", if_match=None):
        if _window() is None:
            return api_remove(api, id, policy=policy, if_match=if_match)
        # The API can explicitly detach references inside its own transaction.
        obj = store.findScaffold(id)
        detached = set()
        if _signature(obj) is not None and policy != "refuse":
            from su2flow_ui.view.results.workspace.quantities_page import QuantitiesPage

            for page in _window().findChildren(QuantitiesPage):
                page.flushPending()
            detached = {
                r.uuid
                for r in ReportManager.getReportDefinitions()
                if _uses(r, obj.uuid)
            }
        receipt = api_remove(api, id, policy=policy, if_match=if_match)
        if obj is not None:
            changed(obj.uuid, detached)
        return receipt

    @wraps(checks)
    def choices(form, row):
        if form._kind == "surface" and row.key == "surfaces" and _window() is not None:
            tokens = qc.surfaceTokens(form.data)
            if any(t.startswith("scaffold:") for t in tokens):
                items = _choices(row.options)
                known = {value for value, _ in items}
                for token in tokens:
                    if token.startswith("scaffold:") and token not in known:
                        items.append(
                            (
                                token,
                                form.tr("Unavailable surface ({0})").format(token[9:]),
                            )
                        )
                        known.add(token)
                row = replace(row, options=items)
                if not qc.words(form.data.get("surfaces")):
                    form.data["surfaces"] = " ".join(tokens)
        return checks(form, row)

    reset()
    store.scaffoldAdded.asyncConnect(updated)
    store.scaffoldUpdated.asyncConnect(updated)
    ScaffoldsDB.load = loaded
    ScaffoldsDB.removeScaffold = removed
    ScaffoldsAPI.remove = api_removed
    QuantityForm._ch = choices
    store._su2_tracking = True
