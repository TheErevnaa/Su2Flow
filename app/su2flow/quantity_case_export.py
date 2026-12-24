"""Read checked SU2 quantity summaries for the existing Case Report builder."""

from functools import wraps
from urllib.parse import unquote

from su2flow_ui.services.results_api import _quantity as qc


def _marker(token):
    if token.startswith("scaffold:"):
        return qc.surfaceLabel(token)
    return unquote(token.removeprefix("boundary:"))


def _target(record):
    options = record.options or {}
    if record.kind == "collateral":
        count = len(qc.words(options.get("fields")))
        return "1 field" if count == 1 else f"{count} fields" if count else "—"
    if record.kind == "surface":
        return ", ".join(map(_marker, qc.surfaceTokens(options))) or "—"
    if record.kind == "force":
        return ", ".join(map(_marker, qc.words(options.get("boundaries")))) or "—"
    if record.kind in ("volume", "flux"):
        if record.kind == "volume" and options.get("selection"):
            return dict(qc.cellSelectionItems()).get(
                options["selection"], "Missing selection"
            )
        from .quantity_readability import _target as desktop_target

        target = desktop_target(record)
        if target:
            return target
    return qc.onText(record.kind, options)


def _label(record, options):
    return str(options.get("title") or "").strip() or record.name


def rows(window=None):
    """No live solver calls or recomputation. Read only committed records."""
    from su2flow_ui.base.report.report import ReportManager
    from .quantity_provenance import record_options, summary

    result = []
    for record in ReportManager.getReportDefinitions():
        options = record.options or {}
        if qc.flag(options.get("includeInCaseReport"), False):
            result.append(
                [
                    _label(record, options),
                    record.kind,
                    _target(record),
                    summary(window, record.kind, options) or "not computed yet",
                ]
            )
    for record in ReportManager.getFunctionObjectReports():
        kind, options = record_options(record)
        if qc.flag(options.get("includeInCaseReport"), False):
            result.append(
                [
                    _label(record, options),
                    kind,
                    record.region or "Active SU2 zone",
                    summary(window, kind, options) or "not computed yet",
                ]
            )
    return ["Report", "Type", "On", "Last value"], result


def install():
    from su2flow_ui.app import app

    original = qc.caseReportRows
    if getattr(original, "su2_case_rows", False):
        return

    @wraps(original)
    def included():
        if getattr(app.window, "su2_document", None) is None:
            return original()
        return rows(app.window)

    included.su2_case_rows = True
    qc.caseReportRows = included
