"""Opt-in controls for the active saved SU2 Results plot."""
import asyncio
from math import isfinite
from functools import wraps

PREFIX = "workspace.plot_editor."
P = "results.plots."
XYZ = {"p1", "p2", P+"wall.origin", P+"wall.startPoint", P+"curve.pathline.seed"}
POINTS = P+"curve.points"
TIMES = P+"timeList"
REGION = P+"region"
PLOT_SPECIFIC = {"n": "line", "xAxis": "line", "cumulative": "line",
                 "bins": "hist", P+"hist.weight": "hist", "window": "fft"}
AVERAGE = P+"time.average"
FFT_REFS = {P+"fft.length_m", P+"fft.velocity_m_s"}
PLOT_SPECIFIC.update(dict.fromkeys(FFT_REFS, "fft"))
FFT_FILES = {"file", "fftBrowse", "column"}
PLOT_SPECIFIC.update(dict.fromkeys(FFT_FILES, "fft"))
PLOT_SPECIFIC.update({"output": "fft", AVERAGE: "time"})
INTERVALS = {P+kind+"."+end: (kind, end) for kind in ("fft", "time") for end in ("from", "to")}
PLOT_SPECIFIC.update({name: kind for name, (kind, _) in INTERVALS.items()})
AXIS_LIMITS = {P+"export."+key for key in ("x0", "x1", "y0", "y1")}
SET = {REGION} | AXIS_LIMITS | XYZ | set(PLOT_SPECIFIC) | {P+k for k in (
    "curve.pathline.direction", "curve.pathline.field",
    "curve.points", "curve.n", "curve.shape", "curve.xAxis", "chart", "polar.clockwise",
    "polar.zero", "polar.r0", "decimals", "xFormat", "yFormat", "grid", "legend",
    "logX", "logY", "reverseX", "minorTicks", "times", "timeList", "timeStat",
    "timeStat.from", "timeStat.to", "xLabel", "yLabel", "tickDirection", "tickSize",
    "ticks", "font", "showStats", "wall.xAxis", "wall.direction", "wall.start",
    "export.width", "export.height", "export.lineWidth", "export.fontSize",
    "export.legend", "export.marker", "export.format")}
LINE_FROM, COMPARE = P+"line.from", P+"compare.plot"
PATCH, NORMAL = P+"wall.patch", P+"wall.normal"
ADD, REMOVE = P+"curve.addPoint", P+"curve.removePoint"
PLOT_SPECIFIC.update({LINE_FROM: "line", PATCH: "wall", NORMAL: "wall", ADD: "curve", REMOVE: "curve"})
SET.update({LINE_FROM, COMPARE, PATCH, NORMAL})
CURVE_PICK = P+"curve.pick"
PICKS = {P+"line.pickP1": "line", P+"line.pickP2": "line", P+"wall.pickStart": "wall",
         P+"curve.pathline.pick": "curve", CURVE_PICK: "curve"}
PLOT_SPECIFIC.update(PICKS)
SET.add(CURVE_PICK)
NAME = P+"name"
SET.add(NAME)
TYPES = {P+"type."+k: k for k in ("line", "curve", "wall", "hist", "scatter", "time", "fft")}
LIVE, RESCAN = "live", "initRefreshButton"
PLOT_SPECIFIC.update({LIVE: "time", RESCAN: "time"})
SET.add(LIVE)
SAVE_IMAGE = P+"saveImage"
TRIGGER = {RESCAN, SAVE_IMAGE, ADD, REMOVE, P+"line.swap", P+"addSeries"} | set(TYPES) | (set(PICKS) - {CURVE_PICK})
SCATTER = P+"scatter.xField"
SCALE = P+"yScale"
SET.update({SCATTER, SCALE})


def series_controls(ed, action):
    suffixes = ("field", "style") if action == "set" else ("remove",)
    return {P+f"series.{i}.{suffix}" for i in range(len(ed._series.series())) for suffix in suffixes}

RUN = {P+"plot", P+"wall.scan", P+"curve.pathline.trace"}


class PlotActionError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


async def _await_action(ed, host, control):
    """Observe outcomes discarded by the original command host, without parsing translated status text."""
    if control == P+"plot":
        return await host.controlRun(control)
    caller = asyncio.current_task()
    if control == P+"curve.pathline.trace":
        row, key = ed._p4["pathline"], "trace"
        original = row.trace

        @wraps(original)
        async def observed(*args, **kwargs):
            points = await original(*args, **kwargs)
            if points is None and asyncio.current_task() is caller:
                raise PlotActionError("plot_trace_unavailable", ed._status.text() or "No streamline was traced.")
            return points
    else:
        row, key = ed._tabs["wall"], "onScanned"
        original = row.onScanned

        @wraps(original)
        def observed(note):
            original(note)
            if note and asyncio.current_task() is caller:
                raise PlotActionError("plot_scan_unavailable", note)

    # Do not leave a shadow of the class method or undo a later editor rebind.
    was_local = key in vars(row)
    setattr(row, key, observed)
    try:
        return await host.controlRun(control)
    finally:
        if vars(row).get(key) is observed:
            if was_local:
                setattr(row, key, original)
            else:
                delattr(row, key)


def endpoint(value):
    """Preserve open ends and numeric text without asking the user for delimiters."""
    if isinstance(value, str) and value.strip().lower() in ("", "auto"):
        return None
    try:
        if not isinstance(value, bool) and isfinite(float(value)):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        pass
    raise ValueError("Use one finite number or auto for this endpoint.")


def validate(control, value):
    def number(v):
        return type(v) in (float, int) and isfinite(v)
    def triple(row):
        return isinstance(row, list) and len(row) == 3 and all(map(number, row))
    if control == "output" and isinstance(value, list):
        if len(value) != 3 or value[0] != "St":
            raise ValueError("Supply St, length in metres and speed in metres per second as an array.")
        validate(P+"fft.length_m", value[1])
        validate(P+"fft.velocity_m_s", value[2])
        return
    if control in FFT_REFS and (not number(value) or value <= 0):
        raise ValueError("Enter one positive finite reference in metres or metres per second.")
    if control in XYZ and not triple(value):
        raise ValueError("Supply X, Y and Z as three finite numbers.")
    if control == POINTS and (not isinstance(value, list) or len(value) < 2 or
                              not all(map(triple, value))):
        raise ValueError("Supply at least two points with three finite coordinates per row.")
    if control == TIMES and (not isinstance(value, list) or not value or not all(map(number, value))):
        raise ValueError("Supply a list of finite times.")
    if control not in XYZ | {POINTS, TIMES} and not (isinstance(value, (str, bool)) or number(value)):
        raise ValueError("Supply one value for this control.")


def _probe_ref(value):
    from .probe_paths import relative
    if isinstance(value, str):
        ref = relative(value)
        if ref is not None and value == ref.as_posix():
            return ref
    raise ValueError("Choose a case-relative probe from the FFT file list.")


def _probe_choices():
    """Reuse the History index and restrict discovery to complete project probe pairs."""
    from su2flow_ui.services.results import result_files
    from . import desktop_probes, probe_paths
    project, case = desktop_probes._location()
    base = probe_paths.root(project, case)
    choices = {}
    for path in result_files.series_paths(base):
        if path.name != "probe.dat" or path.parent.parent != base:
            continue
        try:
            ref = _probe_ref(path.relative_to(case).as_posix())
            pair = probe_paths.checked(ref, project, case)
        except (OSError, ValueError):
            continue
        choices[ref.as_posix()] = pair
    from . import plot_histories
    for history in plot_histories.histories():
        choices[plot_histories.portable(history.path)] = history.path
    return choices


def _probe_columns(pair):
    from su2flow_ui.view.results.plots.plots_page import readOutputSeries
    try:
        frame = readOutputSeries(pair)
    except (ValueError, RuntimeError, OSError) as exc:
        raise ValueError("The selected probe cannot be read.") from exc
    if frame.empty or not frame.columns.is_unique:
        raise ValueError("Select a nonempty probe with unique columns.")
    return ["", *map(str, frame.columns)]


def _current_probe(ed, choices):
    raw = ed.tab("fft")._file.text()
    return next((ref for ref, path in choices.items() if raw in (ref, str(path))), None)


def _set_probe(ed, host, control, value):
    if not isinstance(value, str):
        raise ValueError("Supply a probe reference or a column name.")
    if control == "column" and value == "":
        # Allow recovery when the previous probe has moved or disappeared.
        answer = host.controlSet(control, value)
        if answer.get("saved") is False:
            raise ValueError("The FFT settings could not be saved.")
        return dict(control=control, value=value, saved=answer.get("saved"))
    choices = _probe_choices()
    if control != "column" and value not in choices:
        _probe_ref(value)
    ref = _current_probe(ed, choices) if control == "column" else value
    if ref not in choices:
        raise ValueError("Choose a complete probe pair in the active project.")
    columns = _probe_columns(choices[ref])
    if control == "column":
        if value not in columns:
            raise ValueError("Choose a column of the selected probe.")
        field, text = "column", value
    else:
        if ed.tab("fft")._column.text() not in columns:
            raise ValueError("Clear the previous column before switching probes.")
        field, text = "file", str(choices[ref])
    answer = host.controlSet(field, text)
    if answer.get("saved") is False:
        raise ValueError("The FFT settings could not be saved.")
    return dict(control=control, value=value, saved=answer.get("saved"), columns=columns)


def _rescan_history(ed, host, plot):
    from PySide6.QtCore import Qt, QSignalBlocker
    from . import desktop_probes, plot_histories, probe_paths
    probe_paths.root(*desktop_probes._location())
    tab = ed.tab("time")
    tree = tab._tree
    selected = list(tab.selectedPaths() or tab._selectedPaths)
    with QSignalBlocker(tree):
        result = host.controlTrigger(RESCAN)
        items = {}
        for item in plot_histories.walk(tree):
            items[item.data(0, Qt.ItemDataRole.UserRole)] = item
        for path in selected:
            if path in items:
                items[path].setSelected(True)
    tab._selectedPaths = selected
    return dict(result, plot=plot, entries=len(items), selected=len(tab.selectedPaths()),
                missing=sum(path not in items for path in selected),
                choices=[dict(path=plot_histories.portable(path), name=item.text(0)) for path, item in items.items()])


def _history_live(ed, host, plot, value):
    from su2flow_ui.view.results.plots.plot_editor_builder import _FRAME_CACHE
    from shiboken6 import isValid
    if type(value) is not bool:
        raise ValueError("Use true or false for History live refresh.")
    tab = ed.tab("time")
    if value:
        frame = ed._lastFrame
        if (frame is None or ed._lastKind != "time" or tab._dock is None or not isValid(tab._dock)
                or _FRAME_CACHE.get(plot, (None, None))[1] is not frame):
            raise ValueError("Plot this History in a chart before enabling live refresh.")
    result = host.controlSet(LIVE, value)
    if result.get("saved") is False:
        raise ValueError("History live refresh could not be saved.")
    return dict(result, plot=plot, running=tab._timer.isActive(), interval_ms=tab._timer.interval())


def _save_image(window, ed, plot):
    """Use the plot editor's own renderer and publish only verified project media."""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from xml.etree import ElementTree
    from PySide6.QtCore import QSignalBlocker
    from su2flow_ui.base.plot.plot_builder import foName
    from su2flow_ui.services.results.media_service import MediaService, mediaUids
    from su2flow_ui.view.results.plots.plot_editor_builder import _FRAME_CACHE
    from .desktop_images import media_folder
    from .desktop_scene_export import _publish

    frame = ed.currentData()
    if frame is None or frame.empty or _FRAME_CACHE.get(plot, (None, None))[1] is not frame:
        raise ValueError("Plot the selected data before saving an image.")
    fmt = ed._format.currentData()
    if fmt not in ("png", "pdf", "svg"):
        raise ValueError("Choose PNG, SVG or PDF.")
    document = window.su2_document
    folder = media_folder(window).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    base = foName(ed._plotTitle())[:100]
    if base.upper() in {"CON", "AUX", "PRN", "NUL"} or (
            len(base) == 4 and base[:3].upper() in ("COM", "LPT") and base[3].isdigit()):
        base = "plot_" + base
    size = None
    with TemporaryDirectory(dir=folder, prefix=".plot-") as tmp:
        source = Path(tmp) / ("plot." + fmt)
        with QSignalBlocker(ed):
            result = ed.exportImage(source, frame)
        if ([Path(path) for path in result.paths] != [source] or source.resolve(strict=True) != source
                or not source.is_file() or source.stat().st_nlink != 1):
            raise ValueError("The expected plot file was not created.")
        if fmt == "png":
            from PIL import Image
            with Image.open(source) as image:
                if image.format != "PNG":
                    raise ValueError("Unexpected plot image format.")
                size = image.size
                image.verify()
        elif fmt == "pdf":
            from pypdf import PdfReader
            with source.open("rb") as stream:
                if len(PdfReader(stream).pages) != 1:
                    raise ValueError("Expected a single plot page.")
        elif ElementTree.parse(source).getroot().tag != "{http://www.w3.org/2000/svg}svg":
            raise ValueError("Expected an SVG plot.")
        if (window.su2_document is not document or media_folder(window).resolve(strict=True) != folder
                or str(ed._uuid) != plot or ed.currentData() is not frame):
            raise ValueError("The active project or plot changed during image export.")
        for i in range(1, 10001):
            stem = base if i == 1 else f"{base}_{i}"
            try:
                path = _publish(source, folder, f"{stem}.{fmt}")
                break
            except FileExistsError:
                continue
        else:
            raise ValueError("Choose a different plot name before exporting.")
    uid = mediaUids(folder, [path.name])[path.name]
    ed.imageSaved.emit(str(path))
    MediaService().announce(path)
    ed._status.setText(ed.tr("Added {0} to the Images page.").format(path.name))
    return dict(plot=plot, control=SAVE_IMAGE, name=path.name, path=str(path), id=str(uid), format=fmt,
                dimensions=size, bytes=path.stat().st_size, status=ed._status.text())


def _table_page(frame, from_line, max_lines):
    """Use the original Copy all formatting, but only format visible numeric rows."""
    from pandas.api.types import is_numeric_dtype
    from su2flow_ui.commands.shell import kit
    from su2flow_ui.view.results.plots.plot_p4_panels import frameText

    # Text cells and labels can span physical lines. Preserve the original
    # line numbering for those tables instead of treating each row as a line.
    if (not is_numeric_dtype(frame.index.dtype)
            or not all(is_numeric_dtype(dtype) for dtype in frame.dtypes)
            or any(len(('a' + str(label) + 'b').splitlines()) != 1
                   for label in (frame.index.name, *frame.columns))):
        return kit.text_lines(frameText(frame).splitlines(), from_line, max_lines)
    end = len(frame.index) + 1  # The first line is the header.
    start = min(end, max(0, end + from_line if from_line < 0 else from_line))
    stop = min(start + max_lines, end)
    page = frame.iloc[max(0, start - 1):stop - 1]
    lines = frameText(page).splitlines()
    if start:
        lines = lines[1:]
    return dict(lines=lines, from_line=start, next_line=stop, first_line=0,
                end_line=end, truncated=stop < end)


def commands(window):
    from su2flow_ui.view.results.plots.plots_page import PlotEditor, _controlValue
    from su2flow_ui.view.results.plots.plot_sections import comboValue
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QWidget, QComboBox
    from su2flow_ui.commands import CommandError
    from su2flow_ui.services.results_api import ResultsApiError, results

    def checked(fn):
        @wraps(fn)
        def invoke(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except (CommandError, ResultsApiError) as exc:
                raise ValueError(str(exc)) from exc
        return invoke

    def list_plots():
        # Query persisted definitions without opening a card or flushing live edits.
        return [record.to_json() for record in results().plots.list()]

    def get_plot(id):
        if not isinstance(id, str) or not id.strip():
            raise ValueError("Supply a saved plot UUID from results.plots.list.")
        return results().plots.get(id).to_json()

    def active(plot=None, kind=None):
        editors = [e for e in window.findChildren(PlotEditor) if e.isVisibleTo(window)]
        if len(editors) != 1:
            raise ValueError("Open one Results plot editor.")
        ed = editors[0]
        if ed._uuid is None or ed._definition(ed._uuid) is None:
            raise ValueError("Save or select a plot first.")
        if plot is not None and plot != str(ed._uuid):
            raise ValueError("The active plot has changed. Refresh the plot state.")
        if kind is not None and kind != ed.kind():
            raise ValueError("Select the requested plot type in Results first.")
        return ed, ed._plotEditorCommandHost

    def resolve(ed, host, control):
        matches = [w for w in ed.findChildren(QWidget, control) if w.isVisibleTo(ed)]
        if len(matches) > 1:
            raise ValueError("Multiple visible inputs share this name.")
        return host._find(control, None)

    def choice(widget, index):
        data = widget.itemData(index)
        return widget.itemText(index) if data is None else data

    def available(widget, index, control):
        if control == REGION and widget.itemData(index) and widget.itemData(index) not in getattr(window,'su2_blocks',{}):
            return False
        if control == SCALE and widget.itemData(index) not in ("none", "max", "ref"):
            return False
        return widget.model().index(index, widget.modelColumn()).flags() & Qt.ItemFlag.ItemIsEnabled

    def target(control, allowed, plot, kind):
        if not isinstance(control, str):
            raise ValueError("This control is unavailable through this operation.")
        if not isinstance(plot, str) or not plot:
            raise ValueError("Supply the active plot ID.")
        ed, host = active(plot, kind)
        if control not in allowed and (allowed is RUN or control not in series_controls(
                ed, "set" if allowed is SET else "trigger")):
            raise ValueError("This control is unavailable through this operation.")
        if getattr(window, "_su2_plot_running", False) or getattr(ed, "_su2_plot_request", None):
            raise ValueError("Wait for the active plot action to finish.")
        if PLOT_SPECIFIC.get(control, ed.kind()) != ed.kind():
            raise ValueError("Select the owning plot type in Results first.")
        resolve(ed, host, control)
        return ed, host

    def pick(ed, host, plot, control, on=True):
        picker = ed._picker
        if type(on) is not bool:
            raise ValueError("Use true to start picking or false to stop.")
        if not on:
            if ed._curvePick.isChecked():
                host.controlSet(control, False)
            return dict(plot=plot, control=control, value=False, armed=False)
        if not picker.available():
            raise ValueError("Open the Results viewport before picking.")
        refusal = host._refusal()
        if refusal:
            raise ValueError(refusal[1])
        if picker.isPicking():
            if getattr(picker._fill, "su2_target", None) == (plot, control):
                return dict(plot=plot, control=control, armed=True)
            raise ValueError("Finish the current pick before starting another.")
        if control == CURVE_PICK:
            answer = host.controlSet(control, True)
        else:
            answer = host.controlTrigger(control)
        if not picker.isPicking() or picker._picker is None or not picker._picker.isArmed():
            picker.stop()
            raise ValueError("Could not arm the Results viewport picker.")
        fill = picker._fill

        def fill_active(x, y, z):
            # A desktop user may select another plot while the client awaits a click.
            if str(ed._uuid) != plot or ed.kind() != PICKS[control] or not ed.isVisibleTo(window):
                picker.stop()
                return
            fill(x, y, z)
        fill_active.su2_target = (plot, control)
        picker._fill = fill_active
        return dict(answer, plot=plot, armed=True)

    def state(controls=False):
        ed, host = active()
        result = host.state()
        if controls:
            rows = []
            if ed.kind() == "fft":
                try:
                    probes = _probe_choices()
                except (OSError, ValueError):
                    probes = {}
                ref = _current_probe(ed, probes)
            for action, names in (("set", SET), ("trigger", TRIGGER), ("run", RUN)):
                for key in sorted(names if action == "run" else names | series_controls(ed, action)):
                    if PLOT_SPECIFIC.get(key, ed.kind()) != ed.kind():
                        continue
                    try:
                        widget = resolve(ed, host, key)
                    except CommandError as exc:
                        if getattr(exc, "reason", None) in ("not_shown","disabled","no_control"):
                            continue
                        raise
                    row = dict(control=key, action=action)
                    if key in PICKS:
                        row["armed"] = getattr(ed._picker._fill, "su2_target", None) == (result["plot"],key)
                        row["available"] = ed._picker.available()
                    if action == "set":
                        if key == LIVE:
                            timer = ed.tab("time")._timer
                            row.update(value=widget.isChecked(), running=timer.isActive(), interval_ms=timer.interval())
                        elif key in ("file", "fftBrowse"):
                            row.update(value=ref, choices=list(probes))
                            if key == "fftBrowse":
                                row["alias"] = "file"
                        elif key == "column":
                            # A state poll must not parse the entire time series.
                            # Selecting a file returns its validated column choices.
                            row.update(value=widget.text(), choicesFrom="file")
                        elif key in (LINE_FROM, COMPARE, PATCH, NORMAL, REGION):
                            row["value"] = _controlValue(widget)
                            row["choices"] = [choice(widget, i) for i in range(widget.count())
                                              if available(widget, i, key)]
                        elif key in (SCATTER, SCALE, "output") or key.startswith(P+"series."):
                            row["value"] = comboValue(widget)
                            if key == SCALE:
                                from .plot_reference import GUIDE
                                row["referenceLimit"] = GUIDE
                            if key == "output":
                                row["strouhal"] = ["St", "length_m", "velocity_m_s"]
                            row["choices"] = [widget.itemData(i) for i in range(widget.count())
                                              if available(widget, i, key)]
                        elif key in XYZ:
                            row["value"] = [f.text() for f in ed.su2_coordinates[key].fields]
                        elif key == TIMES:
                            row["value"] = [f.text() for f in ed._timeList.fields]
                        else:
                            row["value"] = _controlValue(widget)
                    rows.append(row)
            result["controls"] = rows
        return result

    def data(from_line=0, max_lines=500):
        from su2flow_ui.commands.shell import kit
        kit.check_page(from_line, max_lines)
        ed, host = active()
        if getattr(window, "_su2_plot_running", False) or getattr(ed, "_su2_plot_request", None):
            raise ValueError("Wait for the active plot action to finish.")
        frame = ed.currentData()
        if frame is None or frame.empty:
            return host.data(from_line, max_lines)  # Original status and refusal.
        return _table_page(frame, from_line, max_lines)

    def assign(plot, control, value, kind=None):
        ed, host = target(control, SET, plot, kind)
        validate(control, value)
        widget = resolve(ed, host, control)
        if control == LIVE:
            return _history_live(ed, host, plot, value)
        if control in FFT_FILES:
            try:
                return dict(_set_probe(ed, host, control, value), plot=plot)
            except OSError as exc:
                raise ValueError("Could not access the selected project probe.") from exc
        if control == CURVE_PICK:
            return pick(ed, host, plot, control, value)
        if control == NAME:
            from su2flow_ui.services.results_api.plots import check_name, name_conflict, name_conflict_text
            errors = []
            if check_name(value, errors) is None:
                raise ValueError(errors[0]["message"])
            if len(value.encode("utf-16-le")) > 2 * widget.maxLength():
                raise ValueError("The plot name is too long.")
            conflict = name_conflict(value, list(ed._store.plots()), ed._uuid)
            if conflict is not None:
                raise ValueError(name_conflict_text(value, conflict))
        if control in FFT_REFS:
            value = str(value)
        if control in AXIS_LIMITS or control in INTERVALS:
            number = endpoint(value)
            if control in INTERVALS and number is not None:
                mode, end = INTERVALS[control]
                other = "to" if end == "from" else "from"
                opposite = endpoint(resolve(ed, host, P+mode+"."+other).text())
                if opposite is not None:
                    lo, hi = (number, opposite) if end == "from" else (opposite, number)
                    if lo > hi or (mode == "fft" and lo == hi):
                        raise ValueError("Choose an ordered interval. FFT needs two distinct endpoints.")
            value = str(value)
        if control == AVERAGE and type(value) in (float, int) and round(value, widget.decimals()) != value:
            raise ValueError("Use at most four decimal places for moving average seconds.")
        refs = None
        if control == "output":
            boxes = ed.tab("fft").su2_refs
            if isinstance(value, list):
                value, length, speed = value
                refs = {"length_m": str(length), "velocity_m_s": str(speed)}
        if isinstance(widget, QComboBox):
            exact = [i for i in range(widget.count()) if str(widget.itemData(i)) == str(value)]
            choices = exact or [i for i in range(widget.count()) if widget.itemText(i) == str(value)]
            if len(choices) != 1 or not available(widget, choices[0], control):
                raise ValueError("Choose a unique available plot option.")
            if control == SCALE and widget.itemData(choices[0]) == "ref":
                from .plot_reference import resolve as reference
                reference(window, ed)
            if control in (LINE_FROM, COMPARE, PATCH, NORMAL, REGION):
                selected = choice(widget, choices[0])
                if type(value) is not type(selected) or value != selected:
                    raise ValueError("Use a value listed in the plot choices.")
                if control == LINE_FROM and selected:
                    if not any(str(s.uuid) == selected for s in ed._lineScaffolds()):
                        raise ValueError("The selected line surface is unavailable.")
                if control == COMPARE and selected:
                    from su2flow_ui.view.results.plots.plot_editor_builder import _FRAME_CACHE
                    if selected not in _FRAME_CACHE or not ed._definition(selected):
                        raise ValueError("Plot the comparison data first.")
            if control == "output" and widget.itemData(choices[0]) == "St" and refs is None:
                for box in boxes.values():
                    if (endpoint(box.text()) or 0) <= 0:
                        raise ValueError("First supply an array with St, length in metres and speed in metres per second.")
            if (control in (SCATTER, PATCH) or control.startswith(P+"series.")) and widget.isEditable():
                # Re-selecting the same index does not clear typed text on all Qt versions.
                if widget.currentIndex() == choices[0] and widget.currentText() != widget.itemText(choices[0]):
                    widget.setEditText(widget.itemText(choices[0]))
        if refs:
            for key, text in refs.items():
                boxes[key].setText(text)
        answer = host.controlSet(control, value)
        if answer.get("saved") is False:
            raise ValueError(answer.get("status") or "Plot edit was not saved. Review the editor.")
        if control in (SCATTER, SCALE, "output") or control.startswith(P+"series."):
            answer["value"] = comboValue(widget)
        return dict(answer, plot=plot)

    def trigger(plot, control, kind=None):
        ed, host = target(control, TRIGGER, plot, kind)
        if control == RESCAN:
            return _rescan_history(ed, host, plot)
        if control == SAVE_IMAGE:
            refusal = host._refusal()
            if refusal:
                raise ValueError(refusal[1])
            try:
                return _save_image(window, ed, plot)
            except OSError as exc:
                raise ValueError("The plot could not be saved in project media.") from exc
        if control in PICKS:
            return pick(ed, host, plot, control)
        if control in (ADD, REMOVE):
            curve = ed.tab("curve")
            table = curve._table
            points = curve.points()
            if control == REMOVE:
                selected = {item.row() for item in table.selectedItems()} or {len(points)-1}
                points = [point for i, point in enumerate(points) if i not in selected]
                if len(points) < 2:
                    raise ValueError("Keep at least two points in the curve.")
            else:
                points.append((0., 0., 0.))
            refusal = host._refusal()
            if refusal:
                raise ValueError(refusal[1])
            result = host.controlTrigger(control)
            if curve.points() != points:
                raise ValueError("The curve table did not update.")
            if ed._definition(ed._uuid).options.get("points") != curve.pointsText():
                host.save()
            return dict(result, plot=plot, rows=len(points))
        if control in TYPES:
            previous = ed.kind()
            if previous != TYPES[control] and getattr(ed._picker._fill, "su2_target", None):
                ed._picker.stop()
            refusal = host._refusal()
            if refusal:
                raise ValueError(refusal[1])
            result = host.controlTrigger(control)
            refusal = host._refusal()
            if refusal:
                ed.setKind(previous)
                raise ValueError(refusal[1])
            if ed.kind() != TYPES[control]:
                raise ValueError("Plot type did not change.")
            if ed._definition(ed._uuid).kind != ed.definitionKind():
                host.save()
            if ed._definition(ed._uuid).kind != ed.definitionKind():
                raise ValueError("The plot type was not saved.")
            return dict(result, plot=plot, kind=ed.kind())
        if control == P+"line.swap":
            if not all(ed.su2_coordinates[key].check() for key in ("p1","p2")):
                raise ValueError("Correct both line endpoints before swapping.")
        return dict(host.controlTrigger(control), plot=plot)

    async def run(plot, control, kind=None):
        try:
            return await run_active(plot, control, kind)
        except CommandError as exc:
            raise ValueError(str(exc)) from exc

    async def run_active(plot, control, kind):
        ed, host = target(control, RUN, plot, kind)
        before = ed.currentData()
        window._su2_plot_running = True
        try:
            result = await _await_action(ed, host, control)
            if active(plot, kind)[0] is not ed:
                raise ValueError("The active editor changed while plotting.")
            frame = ed.currentData()
            result["plotted"] = control == P+"plot" and frame is not before and bool(result["plotted"])
            if control == P+"plot" and not result["plotted"]:
                raise ValueError(result.get("status") or "No new data was plotted.")
            return dict(result, plot=plot, rows=len(frame) if result["plotted"] else 0)
        finally:
            window._su2_plot_running = False

    return {P+"list": checked(list_plots), P+"get": checked(get_plot),
            PREFIX+"state": checked(state), PREFIX+"data": checked(data), PREFIX+"control.set": checked(assign),
            PREFIX+"control.trigger": checked(trigger), PREFIX+"control.run": run}

