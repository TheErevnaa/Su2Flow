"""The histories of an SU2 run in Results > Plots: the list, Over time and FFT.

SU2 writes its history beside the result: one file per run, per zone and per
restart. The Plots page looks only into postProcessing, so these files are added
here. A history is named by its file, one column of it by ``history.csv#CL``. A
saved plot keeps the part below the project folder, so a project can be moved.
"""
from collections import namedtuple
from functools import wraps
import csv
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote

import numpy as np

from su2flow.late_imports import pd

RUNS = 'SU2Runs'
COUNTERS = ('Time_Iter', 'Outer_Iter', 'Inner_Iter')
CLOCK = 'Cur_Time'
SECONDS, STEPS, ITERATIONS = 'Time', 'Time iteration', 'Iteration'
_COLUMN = re.compile(r'(?i)(.*\.(?:csv|dat))#(.+)', re.DOTALL)
_HEADER = 1 << 20
_cache = {}

History = namedtuple('History', 'path label columns')


# ---------------------------------------------------------------- names
_QUANTITIES = {
    'Rho': 'density', 'RhoU': 'x momentum', 'RhoV': 'y momentum', 'RhoW': 'z momentum', 'RhoE': 'energy',
    'P': 'pressure', 'U': 'x velocity', 'V': 'y velocity', 'W': 'z velocity', 'T': 'temperature',
    'nu': 'turbulent viscosity', 'k': 'turbulent kinetic energy', 'w': 'specific dissipation rate',
}
_RESIDUALS = {'rms': 'Residual of', 'max': 'Largest residual of', 'bgs': 'Block residual of'}
_COEFFICIENTS = {
    'CD': 'Drag', 'CL': 'Lift', 'CSF': 'Side force', 'CEff': 'Lift to drag ratio',
    'CFx': 'Force x', 'CFy': 'Force y', 'CFz': 'Force z',
    'CMx': 'Moment x', 'CMy': 'Moment y', 'CMz': 'Moment z',
}


def plain(name):
    """The name shown for an SU2 history column, or None when SU2's own name stays."""
    text = str(name)
    match = re.fullmatch(r'(rms|max|bgs)\[(A_)?([^\]]+)\](.*)', text)
    if match:
        kind, adjoint, key, rest = match.groups()
        what = _QUANTITIES.get(key, key)
        return f"{_RESIDUALS[kind]} {'adjoint ' if adjoint else ''}{what}{rest} (log10)"
    match = re.fullmatch(r'([A-Za-z]+)(.*)', text, re.DOTALL)
    if match and match[1] in _COEFFICIENTS and re.fullmatch(r'|[\[(].+', match[2], re.DOTALL):
        return f'{_COEFFICIENTS[match[1]]} ({match[1]}){match[2] and " " + match[2]}'
    return None


# ---------------------------------------------------------------- references
def split(reference):
    """``(file, column or None)`` of a stored reference."""
    match = _COLUMN.fullmatch(str(reference))
    return (match[1], unquote(match[2])) if match else (str(reference), None)


def reference(path, column=None):
    return str(path) if column is None else f"{path}#{quote(column, safe='[]() ')}"


def _header(path):
    """Column names of an SU2 history, or None for every other file."""
    try:
        with Path(path).open(encoding='utf-8-sig', newline='') as stream:
            text = stream.read(_HEADER)
    except (OSError, UnicodeError):
        return None
    lines = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith('%')]
    if lines and Path(path).suffix.lower() == '.dat':
        if lines.pop(0).strip() != 'VARIABLES = \\':
            return None
    if not lines:
        return None
    fields = [f.strip() for f in next(csv.reader(lines[:1], skipinitialspace=True), [])]
    if fields and not fields[-1]:
        fields.pop()
    if not set(fields).intersection((*COUNTERS, CLOCK)):
        return None
    return [f'{key} · column {i}' if fields.count(key) > 1 else key for i, key in enumerate(fields, 1)]


def is_history(path):
    path = Path(split(path)[0])
    return path.suffix.lower() in ('.csv', '.dat') and _header(path) is not None


def _shown(fields):
    return [f for f in fields if f.split(' · column ')[0] not in (*COUNTERS, CLOCK)]


class Reference(type(Path())):
    """A history column as a path: it exists when the file has that column."""

    def is_file(self):
        path, column = split(self)
        return Path(path).is_file() and column in (_header(path) or ())


# ---------------------------------------------------------------- reading
def _settings(path):
    """Settings of the run that wrote ``path``."""
    for folder in list(Path(path).parents)[:3]:
        cfg = folder / 'case.cfg'
        if cfg.is_file():
            try:
                lines = cfg.read_text(encoding='utf-8-sig', errors='replace').splitlines()
            except OSError:
                return {}
            pairs = (line.partition('%')[0].partition('=') for line in lines)
            return {key.strip().upper(): value.strip() for key, sep, value in pairs if sep}
    return {}


def _table(path):
    """run_tables.read. A last line that SU2 is still writing is left out."""
    from . import run_tables
    with path.open('rb') as stream:
        size = stream.seek(0, os.SEEK_END)
        stream.seek(max(0, size - 1))
        whole = stream.read(1) in (b'\n', b'')
        if not whole:
            stream.seek(0)
            data = stream.read()
    if whole:
        return run_tables.read(path.parent, path.name)
    cut = data[:data.rfind(b'\n') + 1]
    last = data[len(cut):]
    first = next((line for line in cut.splitlines() if line.count(b',') and not line.lstrip().startswith(b'%')), b'')
    if last.rstrip(b' ,').count(b',') == first.rstrip(b' ,\r').count(b',') and not _writing(path):
        return run_tables.read(path.parent, path.name)      # complete, only without a line end
    with TemporaryDirectory(prefix='su2flow-history-') as folder:
        (Path(folder) / path.name).write_bytes(cut)
        return run_tables.read(folder, path.name)


def _writing(path):
    job = getattr(_window(), 'su2_job', None)
    folder = getattr(job, 'folder', None)
    return bool(folder and getattr(job, 'active', False) and path.is_relative_to(Path(folder)))


def _counter(data, name):
    """One counter column, also when SU2 wrote it more than once."""
    return next((v for k, v in data.items() if k.split(' · column ')[0] == name), None)


def frame(path):
    """All value columns of a history. X is the time of a time dependent run, else the iteration."""
    path = Path(path).resolve()
    stat = path.stat()
    key = (stat.st_size, stat.st_mtime_ns, _writing(path))
    if _cache.get(str(path), (None,))[0] == key:
        return _cache[str(path)][1]
    data = _table(path)
    steps = _counter(data, 'Time_Iter')
    settings = _settings(path)
    transient = steps is not None and (len(np.unique(steps)) > 1 or settings.get('TIME_DOMAIN') == 'YES')
    outer, inner = _counter(data, 'Outer_Iter'), _counter(data, 'Inner_Iter')
    if transient:
        counter = steps
    elif outer is not None and len(np.unique(outer)) > 1:
        counter = outer
    elif inner is not None:
        counter = inner
    else:
        counter = _counter(data, CLOCK) if steps is None else steps
    # The last row of each step: SU2 writes one row per inner iteration.
    rows = np.sort(len(counter) - 1 - np.unique(counter[::-1], return_index=True)[1])
    name, x = STEPS if transient else ITERATIONS, counter[rows]
    if transient or steps is None:
        clock = _counter(data, CLOCK)
        try:
            size = float(settings.get('TIME_STEP', '')) if transient else 0.0
        except ValueError:
            size = 0.0
        known = np.isfinite(size) and size > 0
        if known and settings.get('RESTART_SOL') == 'YES':
            name, x = SECONDS, x * size         # Cur_Time of a restart can begin at zero again
        elif clock is not None and np.isfinite(clock[rows]).all() and np.all(np.diff(clock[rows]) > 0):
            name, x = SECONDS, clock[rows]
        elif known:
            name, x = SECONDS, x * size
    out = pd.DataFrame({key: data[key][rows] for key in _shown(data)}, index=pd.Index(x, name=name))
    out = out.sort_index()
    if len(_cache) > 15:
        _cache.pop(next(iter(_cache)))
    _cache[str(path)] = key, out
    return out


def series(ref):
    """The frame of a whole history or of one column of it."""
    path, column = split(ref)
    data = frame(path)
    if column is None:
        return data.copy()
    if column not in data.columns:
        raise ValueError(f'{Path(path).name} has no column {column}.')
    return data[[column]].copy()


def spectrum_reason(data):
    """Why this series has no spectrum in Hz, '' when it has one."""
    if data.index.name in (STEPS, ITERATIONS):
        return 'This history counts iterations, not time. A spectrum needs a time dependent run with Cur_Time or TIME_STEP.'
    return ''


# ---------------------------------------------------------------- the run beside the result
def _window():
    from su2flow_ui.app import app
    try:
        return app.window
    except Exception:   # noqa: BLE001 - no window yet
        return None


def loaded(window, source):
    """Remember the folder of the result files that were just loaded."""
    while isinstance(source, dict):
        source = next(iter(source.values()))
    window.su2_result_folder = (Path(source).resolve().parent, _job_folder(window))


def _job_folder(window):
    folder = getattr(getattr(window, 'su2_job', None), 'folder', None)
    return Path(folder) if folder else None


def run_folder(window=None):
    """The folder of the shown result, or of the run started after it was loaded."""
    window = window or _window()
    if window is None:
        return None
    job = _job_folder(window)
    folder, then = getattr(window, 'su2_result_folder', None) or (None, None)
    if folder and folder.is_dir() and job == then:
        for parent in (folder, *list(folder.parents)[:2]):
            if (parent / 'case.cfg').is_file():
                return parent
        return folder
    if job and job.is_dir():
        return job
    from .desktop_series import start_folder
    newest = start_folder(window)
    return Path(newest) if newest else None


def _earlier(folder):
    """The run that ``folder`` continues, when both are in the same project."""
    try:
        name = json.loads((folder / 'manifest.json').read_text(encoding='utf8'))['continuation']['source']
        before = folder.parent / name
        return before if Path(name).name == name and before.is_dir() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _in_folder(folder):
    from .output_names import recorded_history
    places = {folder}
    named = recorded_history(folder)
    if named:
        places.add((folder / named).parent)
    for place in sorted(places):
        try:
            files = sorted(p for p in place.iterdir() if p.suffix.lower() in ('.csv', '.dat'))
        except OSError:
            continue
        for path in files:
            if not path.is_symlink() and path.is_file():
                fields = _header(path)
                if fields and _shown(fields):
                    yield path, _shown(fields)


def histories(window=None):
    """Every history beside the result: of the run, of each zone, of each restart and the runs it continues."""
    folder = run_folder(window)
    out, seen = [], set()
    first = folder
    while folder is not None and folder not in seen and len(seen) < 50:
        seen.add(folder)
        for path, columns in _in_folder(folder):
            name = path.relative_to(folder).as_posix()
            out.append(History(path, name if folder == first else f'{name} of {folder.name}', columns))
        folder = _earlier(folder)
    return out


def reason(window=None):
    """Why the list of histories is empty."""
    folder = run_folder(window)
    if folder is None:
        return 'No run yet. A run writes its history beside the result.'
    from .output_names import recorded_history
    return f'No {recorded_history(folder) or "history.csv"} beside this result'


def label(ref):
    """``history/CL`` for a column, ``history.csv`` for a file: the prefix of the columns of a plot."""
    path, column = split(ref)
    path = Path(path)
    name = path.stem
    if path.parent != run_folder() and path.parent.parent.name == RUNS:
        name += ' of ' + path.parent.name
    return f'{name}/{column}' if column is not None else f'{name}/{path.name}'


# ---------------------------------------------------------------- saved plots
def _project():
    from su2flow_ui.coredb.project import Project
    return Path(Project.instance().path) if Project.loaded() and Project.instance().path else None


def _below(text):
    """The reference below the project folder, None for every other path."""
    parts = PurePosixPath(split(text)[0].replace('\\', '/')).parts
    return bool(parts) and parts[0] == RUNS and '..' not in parts


def absolute(text):
    project = _project()
    if project is None or not _below(text):
        return text
    path, column = split(text)
    return reference(project.joinpath(*PurePosixPath(path.replace('\\', '/')).parts), column)


def portable(text):
    project = _project()
    path, column = split(text)
    if project is None or not (PureWindowsPath(path).is_absolute() or Path(path).is_absolute()):
        return text
    try:
        below = Path(path).relative_to(project)
    except ValueError:
        return text
    return reference(below.as_posix(), column) if below.parts[:1] == (RUNS,) else text


def options(kind, original, convert):
    key = {'history': 'paths', 'fft': 'file'}.get(kind)
    if not key or not original.get(key):
        return original
    values = original[key].split('|') if kind == 'history' else [original[key]]
    return {**original, key: '|'.join(map(convert, values))}


# ---------------------------------------------------------------- the page
def walk(tree):
    """Every item of the list, the columns below their file."""
    for i in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(i)
        yield item
        for j in range(item.childCount()):
            yield item.child(j)


def _signature():
    return [(str(h.path), h.label, tuple(h.columns)) for h in histories()]


def _fill(tab):
    from PySide6.QtCore import QSignalBlocker, Qt
    from PySide6.QtWidgets import QTreeWidgetItem
    role = Qt.ItemDataRole.UserRole
    chosen = set(tab.selectedPaths() or tab._selectedPaths)
    tab.su2_histories = _signature()
    with QSignalBlocker(tab._tree):
        yield
        for n, (path, text, columns) in enumerate(tab.su2_histories):
            top = QTreeWidgetItem([text])
            top.setData(0, role, path)
            top.setToolTip(0, f'{path}\nChoose a quantity below, or this line for all of them.')
            for column in columns:
                item = QTreeWidgetItem([plain(column) or column])
                item.setData(0, role, reference(path, column))
                item.setToolTip(0, column)
                top.addChild(item)
            tab._tree.addTopLevelItem(top)
            top.setExpanded(n == 0)
        for item in walk(tab._tree):
            if item.data(0, role) in chosen:
                item.setSelected(True)
    empty = tab._tree.topLevelItemCount() == 0
    tab.su2_reason.setText(reason() if empty else '')
    tab.su2_reason.setVisible(empty)


def renew(tab):
    """List again when a run has written a new history since."""
    if _signature() != getattr(tab, 'su2_histories', None):
        tab._scan()


def install():
    from su2flow_ui.base.plot import plot_labels
    from su2flow_ui.base.plot.plot_definition import PlotDefinition
    from su2flow_ui.case_io import post_file_reader
    from su2flow_ui.services.results import result_files
    from su2flow_ui.services.results_api import _plot_frames
    from su2flow_ui.services.results_api.plots import PlotsAPI
    from su2flow_ui.view.results.plots import plots_page, plot_editor_layout
    HistoryTab = plots_page.HistoryTab
    if getattr(HistoryTab, 'su2_run_histories', False):
        return
    HistoryTab.su2_run_histories = True

    reader = post_file_reader.readOutputSeries
    def read(path):
        return series(path) if is_history(path) else reader(path)
    post_file_reader.readOutputSeries = plots_page.readOutputSeries = read

    quantity = _plot_frames.quantity_label
    def named(root, path):
        return label(path) if is_history(path) else quantity(root, path)
    _plot_frames.quantity_label = named

    on_disk = result_files.case_path
    def case_path(text, root=None):
        found = absolute(str(text))
        if split(found)[1] is not None:
            return Reference(found)
        return on_disk(found, root)
    result_files.case_path = case_path

    serialize, parse = PlotDefinition.toElement, PlotDefinition.fromElement
    def xml(plot):
        from dataclasses import replace
        return serialize(replace(plot, options=options(plot.kind, plot.options, portable)))
    def definition(element):
        plot = parse(element)
        plot.options = options(plot.kind, plot.options, absolute)
        return plot
    PlotDefinition.toElement = xml
    PlotDefinition.fromElement = staticmethod(definition)

    short = plot_labels._short
    def plain_short(column):
        folder, name = short(column)
        base, at, when = name.partition(' @ ')
        return folder, (plain(base) or base) + at + when
    plot_labels._short = plain_short

    scan, show, build = HistoryTab._scan, HistoryTab.showEvent, HistoryTab.__init__
    @wraps(build)
    def create(tab, *args, **kwargs):
        from PySide6.QtWidgets import QLabel
        tab.su2_reason = QLabel()
        tab.su2_reason.setObjectName('historyReason')
        tab.su2_reason.setWordWrap(True)
        build(tab, *args, **kwargs)
        left = tab.layout().itemAt(0).layout()
        left.insertWidget(left.indexOf(tab._tree) + 1, tab.su2_reason)
        tab.su2_reason.setVisible(tab._tree.topLevelItemCount() == 0)
    @wraps(scan)
    def listed(tab, *args):
        for _ in _fill(tab):
            scan(tab)
    @wraps(show)
    def shown(tab, event):
        renew(tab)
        show(tab, event)
    HistoryTab.__init__, HistoryTab._scan, HistoryTab.showEvent = create, listed, shown

    PlotEditor = plots_page.PlotEditor
    x_text, answer = PlotEditor._xLabelText, PlotsAPI._build
    @wraps(x_text)
    def x_title(editor):
        data = getattr(editor, '_lastFrame', None)
        if editor.kind() == 'time' and data is not None and getattr(editor, '_lastKind', None) == 'time':
            editor._xStack.currentWidget().setText(plot_labels.xTitle(data.index.name) or 'Time [s]')
        return x_text(editor)
    @wraps(answer)
    async def plot_data(service, ctx, kind, *args, **kwargs):
        from dataclasses import replace
        result = await answer(service, ctx, kind, *args, **kwargs)
        if kind == 'time' and result.frame.index.name in (STEPS, ITERATIONS):
            result = replace(result, x_label=result.frame.index.name, x_dimensions=None)
        return result
    PlotEditor._xLabelText, PlotsAPI._build = x_title, plot_data

    picker, quantities = plot_editor_layout.refreshFftPicker, plot_editor_layout._fillQuantities
    @wraps(picker)
    def monitors(editor):
        renew(editor._tabs['time'])
        picker(editor)
        if editor._tabs['time']._tree.topLevelItemCount() == 0:
            editor._tabs['fft']._monitorPick.setItemText(0, reason())
    @wraps(quantities)
    def columns(editor):
        quantities(editor)
        combo = editor._tabs['fft']._quantityPick
        for i in range(combo.count()):
            combo.setItemText(i, plain(combo.itemData(i)) or combo.itemText(i))
    plot_editor_layout.refreshFftPicker, plot_editor_layout._fillQuantities = monitors, columns
