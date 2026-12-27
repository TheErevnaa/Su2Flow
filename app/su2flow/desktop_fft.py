"""SU2 point FFT and original plot editor. Amplitude uses native field units."""
from functools import wraps
import math
from pathlib import Path

import numpy as np
from su2flow.late_imports import pd


def _number(value, label, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value) or (positive and value <= 0):
        qualifier = "positive finite" if positive else "finite"
        raise ValueError(f"Enter a {qualifier} {label}.")
    return float(value)


NO_ROWS = "This history has no rows yet."


def amplitude(data, column, *, window="hann", output="hz", time_from=None,
              time_to=None, length_m=None, velocity_m_s=None):
    """Retain FoamFlow's linear resampling and amplitude convention except Nyquist.

    The 1.1.7 base removes the mean and a straight-line drift in time first.
    """
    from su2flow_ui.base.plot import plot_builder
    from su2flow_ui.base.render.plot_math import isUniformDt

    if window not in ("hann", "none") or output not in ("hz", "period", "St"):
        raise ValueError("Choose hann or none and output hz, period or St.")
    if time_from is not None:
        time_from = _number(time_from, "start time in seconds")
    if time_to is not None:
        time_to = _number(time_to, "end time in seconds")
    if time_from is not None and time_to is not None and time_from > time_to:
        raise ValueError("The end time precedes the start time.")
    if data.empty:
        raise ValueError(NO_ROWS)
    ref = None
    if output == "St":
        ref = {"L": _number(length_m, "characteristic length in metres", True),
               "U": _number(velocity_m_s, "reference speed in m/s", True)}
    elif length_m is not None or velocity_m_s is not None:
        raise ValueError("Length and speed apply only to Strouhal output.")
    if column not in data.columns or not isinstance(data[column], pd.Series):
        raise ValueError(f"Choose a unique scalar column. Available: {', '.join(map(str, data.columns))}")
    from .plot_histories import spectrum_reason
    if spectrum_reason(data):
        raise ValueError(spectrum_reason(data))
    span = plot_builder.timeWindow(data[[column]], time_from, time_to)
    times = span.index.to_numpy(dtype=float)
    valid = np.isfinite(times) & np.isfinite(span[column].to_numpy(dtype=float))
    times = times[valid]
    if len(times) < 4 or np.any(np.diff(times) <= 0):
        raise ValueError("Choose at least four finite samples with increasing time in seconds.")
    frame = plot_builder.fftFrame(span[valid], column, window, output, ref=ref)
    # rfft has no separate negative-frequency partner for an even Nyquist bin.
    # The inherited period axis reverses the bin order.
    if len(times) % 2 == 0:
        frame.iloc[0 if output == "period" else -1, 0] *= 0.5
    if not np.isfinite(frame.to_numpy()).all() or not np.isfinite(frame.index.to_numpy()).all():
        raise ValueError("FFT outside the numeric range. Check times, samples and reference values.")
    frame.attrs.update(samples=len(times), resampled=not isUniformDt(times),
                       omitted=int((~valid).sum()), start_s=float(times[0]), end_s=float(times[-1]))
    return frame


def commands(window):
    desktop = window

    def fft(point, field, element=None, window="hann", output="hz", time_from=None,
            time_to=None, length_m=None, velocity_m_s=None):
        from .desktop_probes import trace
        from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME

        signal = trace(desktop, point, field, element)
        data = pd.DataFrame({field: signal["values"]}, index=signal["seconds"])
        frame = amplitude(data, field, window=window, output=output, time_from=time_from,
                          time_to=time_to, length_m=length_m, velocity_m_s=velocity_m_s)
        return dict(point=point, field=field, element=element,
                    zone=signal.get("zone", DEFAULT_REGION_NAME), moving="trajectory" in signal,
                    output=output, window=window, length_m=length_m, velocity_m_s=velocity_m_s,
                    x_name=frame.index.name, x=frame.index.tolist(),
                    amplitude=frame.iloc[:, 0].tolist(), **frame.attrs)

    return {"results.fft": fft}


def _install_service(plots):
    """Run saved FFT definitions through the same calculation as the live editor."""
    original = plots.normalize_options

    @wraps(original)
    def normalize(kind, patch, base=None):
        opts, errors, warnings, links = original(kind, patch, base)
        if kind == "fft" and opts.get("output") == "St":
            for key in ("length_m", "velocity_m_s"):
                try:
                    ok, value = plots._float_value(key, opts.get(key), [])
                    _number(value if ok else None, key, True)
                except (ValueError, TypeError, AttributeError):
                    errors.append(plots._err(key, "range", "Enter a positive finite value."))
        return opts, errors, warnings, links

    def saved(service, root, opts):
        from su2flow_ui.case_io.post_file_reader import readOutputSeries
        path = service._case_path(root, opts["file"].strip())
        if not path.is_file():
            raise plots.NotFoundError(f"no series file {path}", path=str(path))
        data = plots._plot_frames._unique_columns(readOutputSeries(path))
        data, masked = plots._plot_frames._mask_sentinels(data)
        if data.empty:
            raise plots.ValidationError(errors=[plots._err("file", "unavailable", NO_ROWS)])
        column = opts.get("column", "").strip() or (str(data.columns[0]) if len(data.columns) else "")
        if column not in data.columns:
            raise plots.ValidationError(errors=[plots._err("column", "stale_or_missing_reference",
                f"column {column!r} not found", available=list(map(str, data.columns)))])
        if column in masked:
            raise plots.ValidationError(errors=[plots._err("column", "sentinel_values",
                "A probe outside the mesh has no spectrum.")])
        output = opts.get("output", "hz")
        try:
            refs = {k: plots._float_or_none(opts.get(k)) for k in
                    ("length_m", "velocity_m_s")} if output == "St" else {}
            frame = amplitude(data, column, window=opts.get("window", "hann"), output=output,
                              time_from=plots._float_or_none(opts.get("from")),
                              time_to=plots._float_or_none(opts.get("to")), **refs)
        except ValueError as exc:
            raise plots.ValidationError(errors=[plots._err("output", "unavailable", str(exc))]) from exc
        return frame, {"column": column, "file": str(path)}

    plots.normalize_options = normalize
    plots.PlotsAPI._fft_frame = saved


def install():
    from PySide6.QtWidgets import QLabel
    from .component_inputs import Components
    from su2flow_ui.view.results.plots import plots_page as pp
    from su2flow_ui.view.results.plots.plot_editor_builder import _float
    from su2flow_ui.view.widgets.layout_items import layoutAt

    from su2flow_ui.services.results_api import plots
    plots.KIND_DEFAULTS["fft"].update(length_m="", velocity_m_s="")
    cls = pp.PlotEditor
    adapt = cls._adaptTabs
    if getattr(adapt, "su2_fft", False):
        return
    _install_service(plots)
    collect = cls._builderOptions
    restore = cls._applyBuilderOptions
    series = cls._timeSeriesFrame

    @wraps(adapt)
    def tabs(editor):
        adapt(editor)
        tab = editor.tab("fft")
        from PySide6.QtCore import Qt
        idx = tab._output.findData("St")
        tab._output.setItemData(idx, tab._output.itemText(idx), Qt.ToolTipRole)
        tab._output.setItemText(idx, editor.tr("Strouhal f·D/U∞ [–]"))
        form = layoutAt(tab.layout(), 0)
        row = Components(("D [m]", "U∞ [m/s]"))
        tab.su2_refs = dict(zip(("length_m", "velocity_m_s"), row.fields))
        message = QLabel(wordWrap=True)
        row.grid.addWidget(message, 2, 0, 1, 2)
        for key, box in tab.su2_refs.items():
            box.setObjectName("results.plots.fft." + key)
            box.setToolTip(editor.tr("Use positive physical values for f · D / U∞."))
        form.addRow(editor.tr("References"), row)

        def validate():
            problems = []
            for key, box in tab.su2_refs.items():
                ok, number = plots._float_value(key, box.text(), [])
                error = "" if ok and number > 0 else f"Enter one positive number for {box.accessibleName()}."
                box.setAccessibleDescription(error)
                if error:
                    problems.append(error)
            message.setText(problems[0] if problems else "")
            message.setVisible(bool(problems))

        def sync():
            form.setRowVisible(row, tab._output.currentData() == "St")
            validate()

        row.changed.connect(validate)
        tab._output.currentIndexChanged.connect(sync)
        sync()

    @wraps(collect)
    def options(editor, kind):
        values = collect(editor, kind)
        if kind == "fft":
            values.update({key: box.text() for key, box in editor.tab(kind).su2_refs.items()})
        return values

    @wraps(restore)
    def load(editor, kind, options):
        restore(editor, kind, options)
        if kind == "fft":
            for key, box in editor.tab(kind).su2_refs.items():
                box.setText(str(options.get(key, "")))

    @wraps(series)
    def calculate(editor, kind):
        if kind != "fft":
            return series(editor, kind)
        tab = editor.tab(kind)
        path = tab._file.text().strip()
        if not path:
            raise ValueError(editor.tr("Choose the series file."))
        from su2flow_ui.view.results.plots.plot_editor_builder import _casePath
        if not Path(_casePath(path)).is_file():
            raise ValueError(editor.tr("The file {0} was not found. Choose it again.").format(path))
        data = pp.readOutputSeries(_casePath(path))
        if data.empty:
            raise ValueError(editor.tr(NO_ROWS))
        column = tab._column.text().strip() or pp._firstColumn(data)
        output = tab._output.currentData()
        refs = {}
        if output == "St":
            for key, box in tab.su2_refs.items():
                ok, value = plots._float_value(key, box.text(), [])
                refs[key] = _number(value if ok else None, key, True)
        return amplitude(data, column, window=tab._window.currentData(), output=output,
                         time_from=_float(editor._fftFrom.text()), time_to=_float(editor._fftTo.text()),
                         **refs)

    tabs.su2_fft = True
    cls._adaptTabs = tabs
    cls._builderOptions = options
    cls._applyBuilderOptions = load
    cls._timeSeriesFrame = calculate
