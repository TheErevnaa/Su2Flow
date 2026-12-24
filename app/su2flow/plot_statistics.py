"""Numerically stable time statistics shared by Plots and the original PlotsAPI."""
from functools import wraps
import math

import numpy as np
from su2flow.late_imports import pd


def _bounds(window):
    lo, hi = window or (None, None)
    if any(v is not None and not math.isfinite(v) for v in (lo, hi)):
        raise ValueError("Enter a finite averaging time in seconds or auto.")
    if lo is not None and hi is not None and hi < lo:
        raise ValueError("The averaging end time precedes the start time.")
    return lo, hi


def statistics(frames, stat="mean", window=(None, None)):
    """Join by X like the original editor, retaining one sample per X and time."""
    from su2flow_ui.base.plot.plot_stats import _timeValue

    lo, hi = _bounds(window)
    picked = []
    for t, frame in frames:
        if frame is None or frame.empty:
            continue
        value = _timeValue(t)
        if value is not None and ((lo is not None and value < lo) or
                                  (hi is not None and value > hi)):
            continue
        picked.append((t, frame.loc[~frame.index.duplicated()]))
    if not picked:
        return None
    index = picked[0][1].index
    for _, frame in picked[1:]:
        index = index.union(frame.index)
    result = {}
    for name in dict.fromkeys(c for _, frame in picked for c in frame.columns):
        values = np.vstack([
            pd.to_numeric(frame[name], errors="coerce").reindex(index).to_numpy(dtype=float)
            for _, frame in picked if name in frame
        ])
        valid = np.isfinite(values)
        count = valid.sum(axis=0)
        divisor = np.maximum(count, 1)
        # Center before squaring. Subtracting mean(y)^2 from mean(y^2)
        # cancelled small fluctuations in the recorded SU2 density history.
        # A missing sample is skipped. An explicit infinity propagates into
        # a mixed mean and makes the fluctuation undefined, as in FoamFlow.
        with np.errstate(invalid="ignore"):
            mean = np.nansum(values, axis=0) / divisor
        if stat in ("mean", "both"):
            result[f"{name} @ mean"] = np.where(count, mean, np.nan)
        if stat in ("rms", "both"):
            measured = (count > 0) & np.isfinite(mean)
            delta = np.subtract(values, mean, where=valid & measured, out=np.zeros_like(values))
            rms = np.hypot.reduce(delta / np.sqrt(divisor), axis=0)
            result[f"{name} @ rms"] = np.where(measured, rms, np.nan)
    out = pd.DataFrame(result, index=index)
    out.index.name = picked[0][1].index.name
    out.attrs["times"] = [str(t) for t, _ in picked]
    return out


def install():
    from su2flow_ui.base.plot import plot_chart_options, plot_stats
    from su2flow_ui.services.results_api import plots
    from su2flow_ui.view.results.plots import plot_p4_panels

    original = plots._cross_checks
    if getattr(original, "su2_stats", False):
        return
    args = plot_p4_panels.timeStatArgs

    @wraps(original)
    def checks(kind, opts, errors, warnings):
        original(kind, opts, errors, warnings)
        if (kind not in ("time", "fft") and opts.get("times") in ("list", "all")
                and opts.get("tavg", "off") != "off"
                and not any(e["path"] in ("tw0", "tw1") for e in errors)):
            try:
                _bounds(plot_chart_options.timeStatArgs(opts)["window"])
            except ValueError as exc:
                errors.append(plots._err("tw1", "range_order", str(exc)))

    @wraps(args)
    def checked(editor):
        options = args(editor)
        if options.get("stat", "off") != "off":
            _bounds(options["window"])
        return options

    checks.su2_stats = True
    plots._cross_checks = checks
    plot_p4_panels.timeStatArgs = checked
    plot_stats.timeStatistics = statistics
