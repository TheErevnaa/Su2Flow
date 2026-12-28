"""Import selected SU2 result columns into the classic Experiment plot overlay."""
from contextvars import ContextVar
import csv
from functools import wraps
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import re

import numpy as np
from .boundary_names import shown

_DIRECTORY = "SU2Experiments"
_COPY = ContextVar("su2_experiment_copy", default=())


def _recognized(path):
    if path.suffix.lower() != ".csv":
        return False
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            line = line.strip()
            if not line or line.startswith(("%", "#")):
                continue
            header = [s.strip() for s in next(csv.reader([line], skipinitialspace=True))]
            names = {"Time_Iter", "Cur_Time", "Inner_Iter", "Outer_Iter", "PointID",
                     "Global_Index", "EVALUATION", "Frequency_Hz"}
            return len([s for s in header if s]) > 2 and not names.isdisjoint(header)
    return False


def _payload(name, data, x, y):
    if not all(isinstance(field, str) and field in data for field in (x, y)) or x == y:
        raise ValueError("Choose two different numeric columns for X and Y.")
    a, b = data[x], data[y]
    if len(a) != len(b) or not len(a) or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("The selected columns must have matching, finite values in every row.")
    meta = dict(name=Path(name).name, x=x, y=y, rows=len(a))
    rows = [f"# {json.dumps(meta, ensure_ascii=True)}\n"]
    rows.extend(f"{i:.17g},{j:.17g}\n" for i, j in zip(a, b))
    return meta, "".join(rows).encode("ascii")


def _ref(value):
    path = PureWindowsPath(value)
    if path.parent.name == _DIRECTORY and re.fullmatch("[0-9a-f]{64}\\.csv", path.name):
        return Path(_DIRECTORY, path.name)
    return None


def _case():
    from .desktop_probes import _location
    from su2flow_ui.case_io.file_system import FileSystem
    project, case = _location()
    if case != project / FileSystem.CASE_DIRECTORY_NAME:
        raise ValueError("Select the open project's main case for comparison data.")
    return project, case


def _path(project, case, ref):
    expected = project.resolve(strict=True) / case.name / ref
    path = case / ref
    if case.resolve() != expected.parent.parent or path.parent.resolve() != expected.parent or path.resolve() != expected:
        raise ValueError("Comparison data cannot be redirected outside its project.")
    return path


def _read(project, case, ref):
    path = _path(project, case, ref)
    if not path.is_file():
        raise ValueError("The saved comparison data is missing. Import the columns again.")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != path.stem:
        raise ValueError("The saved comparison data has changed. Import the columns again.")
    return json.loads(raw.split(b"\n", 1)[0][2:]), raw


def _store(name, data, x, y):
    meta, raw = _payload(name, data, x, y)
    ref = Path(_DIRECTORY, sha256(raw).hexdigest() + ".csv")
    project, case = _case()
    target = _path(project, case, ref)
    target.parent.mkdir(exist_ok=True)
    try:
        with target.open("xb") as stream:
            stream.write(raw)
    except FileExistsError:
        _read(project, case, ref)
    return ref.as_posix(), meta


def _select(editor, path, data):
    from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel)
    dialog = QDialog(editor)
    dialog.setObjectName("su2.experiment.columns")
    dialog.setWindowTitle("Compare columns")
    layout = QFormLayout(dialog)
    layout.addRow(QLabel(path.name))
    x, y = QComboBox(), QComboBox()
    for axis, box in (("X", x), ("Y", y)):
        box.setObjectName("su2.experiment." + axis)
        box.addItems(list(data))
        layout.addRow(axis, box)
    if "Cur_Time" in data:
        x.setCurrentText("Cur_Time")
    y.setCurrentIndex(-1)
    y.setPlaceholderText("Choose a column")
    layout.addRow(QLabel("Save these columns in the project using their recorded units."))
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    def valid():
        buttons.button(QDialogButtonBox.Ok).setEnabled(y.currentIndex() >= 0 and x.currentText() != y.currentText())
    x.currentIndexChanged.connect(valid)
    y.currentIndexChanged.connect(valid)
    valid()
    layout.addRow(buttons)
    try:
        if dialog.exec() == QDialog.Accepted:
            return _store(path.name, data, x.currentText(), y.currentText())[0]
        return ""
    finally:
        dialog.deleteLater()


def _run_table(window, name):
    from .run_tables import csv_tables, read
    project, _ = _case()
    run = getattr(window.su2_job, "folder", None)
    base = project.resolve() / "SU2Runs"
    if not run or Path(run).resolve().parent != base or base.resolve() != base:
        raise ValueError("Select a saved run from the open project.")
    if not isinstance(name, str) or name not in csv_tables(run):
        raise ValueError("Select a CSV listed in the current run. Load a data file of your own in the window: "
                         "Results > Plots, Compare with, Experiment.")
    try:
        return read(run, name)
    except ValueError as exc:
        raise ValueError(f"{name}: {exc}") from exc


def commands(window):
    def attach(name, x, y):
        from su2flow_ui.view.results.plots.plots_page import PlotEditor
        editors = [e for e in window.findChildren(PlotEditor) if e.isVisibleTo(window)]
        if len(editors) != 1:
            raise ValueError("Open Results > Plots and select one active plot editor.")
        editor = editors[0]
        if editor._uuid is None or editor._definition(editor._uuid) is None:
            raise ValueError("Create or select a plot in the open project first.")
        data = _run_table(window, name)
        ref, meta = _store(name, data, x, y)
        editor._plotEditorCommandHost.experimentSet(True, ref)
        saved = editor._definition(editor._uuid).options
        if saved.get("expf") != ref or saved.get("exp") != "true":
            raise ValueError(editor._status.text() or "The selected plot could not be saved.")
        return dict(**meta, plot=str(editor._uuid), file=ref)

    return {"results.experiment.import": attach}


def install():
    from core.result_data import columns
    from su2flow_ui.base.plot import plot_builder
    from su2flow_ui.base.plot.plot_definition import PlotDefinitionManager
    from su2flow_ui.case_io.file_system import FileSystem
    from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
    from su2flow_ui.view.results.plots.plots_page import PlotEditor
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    original = PlotEditor._experimentToggled
    if getattr(original, "su2_columns", False):
        return
    reader = plot_builder.readXYFile
    init = PlotEditor.__init__

    def browse(editor):
        path, _ = QFileDialog.getOpenFileName(editor, editor.tr("Experiment data"), "",
                                              "Data (*.csv *.dat *.txt);;All (*)")
        try:
            if path and _recognized(Path(path)):
                return _select(editor, Path(path), columns(path))
            return path
        except (ValueError, OSError, csv.Error) as exc:
            QMessageBox.warning(editor, "Comparison", shown(exc))
            return ""

    def hint(editor, text=""):
        action = editor.tr("Right-click to import a different file or choose new columns.")
        editor._experiment.setToolTip((text + "\n" if text else "") + action)

    @wraps(init)
    def setup(editor, *args, **kwargs):
        init(editor, *args, **kwargs)
        button = editor._experiment
        action = button.addAction(editor.tr("Import comparison data…"))
        action.setObjectName("su2.experiment.replace")
        button.setContextMenuPolicy(Qt.ActionsContextMenu)

        def change():
            selected = browse(editor)
            if not selected:
                return
            editor._experimentFile = selected
            if button.isChecked():
                editor._experimentToggled(True)
            else:
                button.setChecked(True)

        action.triggered.connect(change)
        hint(editor)

    @wraps(original)
    def toggle(editor, on):
        if on and not editor._experimentFile and not editor._loading:
            path = browse(editor)
            if not path:
                editor._experiment.setChecked(False)
                return
            editor._experimentFile = path
        original(editor, on)
        hint(editor)
        ref = _ref(editor._experimentFile)
        if on and ref:
            try:
                meta, _ = _read(*_case(), ref)
            except (ValueError, OSError) as exc:
                editor._experiment.setText(shown(exc))
            else:
                editor._experiment.setText(f"{meta['name']} · {meta['y']} vs {meta['x']}")
                hint(editor, "Saved comparison in recorded units.")

    @wraps(reader)
    def read(path):
        ref = _ref(path)
        if ref is None:
            return reader(path)
        import io
        import pandas as pd
        project, case = _case()
        if Path(path) not in (ref, case / ref):
            raise ValueError("The comparison belongs to another project.")
        meta, raw = _read(project, case, ref)
        values = np.loadtxt(io.BytesIO(raw), delimiter=",", ndmin=2)
        return pd.DataFrame({meta["y"]:values[:, 1]}, index=pd.Index(values[:, 0], name=meta["x"]))

    previous = WorkflowAPIFacade.save_as
    copy = FileSystem._copyCaseForSaveAs.__func__

    @wraps(previous)
    async def save_as(self, src, dst, regions):
        refs = {_ref(p.options.get("expf", "")) for p in PlotDefinitionManager.plots()}
        refs.discard(None)
        if refs and _case()[0] != Path(src):
            raise ValueError("Save comparison data from the active project.")
        token = _COPY.set(tuple(refs))
        try:
            return await previous(self, src, dst, regions)
        finally:
            _COPY.reset(token)

    @wraps(copy)
    def copy_case(cls, sourcePath, projectPath, regions):
        copy(cls, sourcePath, projectPath, regions)
        for ref in _COPY.get():
            _, raw = _read(sourcePath, sourcePath / cls.CASE_DIRECTORY_NAME, ref)
            dest = _path(projectPath, projectPath / cls.CASE_DIRECTORY_NAME, ref)
            dest.parent.mkdir(exist_ok=True)
            with dest.open("xb") as stream:
                stream.write(raw)

    toggle.su2_columns = True
    PlotEditor.__init__ = setup
    PlotEditor._experimentToggled = toggle
    plot_builder.readXYFile = read
    WorkflowAPIFacade.save_as = save_as
    FileSystem._copyCaseForSaveAs = classmethod(copy_case)
