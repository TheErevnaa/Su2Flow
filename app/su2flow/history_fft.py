"""Native-unit scalar FFT on recorded SU2 history columns."""
from functools import wraps
import numpy as np
from su2flow.late_imports import pd

from PySide6.QtWidgets import (
    QAbstractItemView, QBoxLayout, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QSizePolicy,
)

from .boundary_names import shown
from . import run_tables
from .desktop_fft import _number, amplitude
from .upstream86.aeroacoustics import resolve_column


def analyze(root, name, fields, time=None, sample_rate=None, window="hann", output="hz",
            time_from=None, time_to=None, length_m=None, velocity_m_s=None):
    if not isinstance(name, str) or not name.endswith((".csv", ".dat")):
        raise ValueError("Choose a numeric CSV or TECPLOT history from this run.")
    if (not isinstance(fields, list) or not fields or
            not all(isinstance(k, str) and k.strip() for k in fields)):
        raise ValueError("Choose one or more scalar columns.")
    if time is not None and (not isinstance(time, str) or not time.strip() or sample_rate is not None):
        raise ValueError("Choose a physical time column or supply a sample rate.")
    data = run_tables.read(root, name)
    names = [resolve_column(data, k) for k in fields]
    if len(set(names)) != len(names):
        raise ValueError("Each signal may only be selected once.")
    if sample_rate is None:
        time = resolve_column(data, time or "Cur_Time")
        if time in names:
            raise ValueError("The selected time column cannot also be a signal.")
        if time.casefold() in ("time_iter", "outer_iter", "inner_iter", "iteration", "iter", "time_step"):
            raise ValueError("Use physical time in seconds or specify the sampling rate in Hz.")
        seconds = data[time]
    else:
        rate = _number(sample_rate, "sampling rate in Hz", True)
        from .acoustics import validate_sample_rate
        # Retain the manual zero origin, but never silently change a recorded SU2 interval.
        clocks = [k for k in data if k.casefold() == "cur_time"]
        if any(k in names for k in clocks):
            raise ValueError("The recorded time column cannot also be a signal.")
        try:
            validate_sample_rate(data, rate, clocks=clocks)
        except ValueError as exc:
            raise ValueError(f"{exc} Review Cur_Time and repeated inner iterations, or select the time column for resampling.") from exc
        seconds = np.arange(len(data[names[0]]), dtype=float) / rate
    if not np.isfinite(seconds).all() or np.any(np.diff(seconds) <= 0):
        raise ValueError("History times must be finite and increasing. Check repeated inner iterations.")

    # All signals must share an identical time base. Refuse missing rows instead
    # of letting the editor resample each sensor onto different frequencies.
    frame = pd.DataFrame({k: data[k] for k in names}, index=seconds)
    columns = {}
    for key in names:
        series = amplitude(frame, key, window=window, output=output, time_from=time_from,
                           time_to=time_to, length_m=length_m, velocity_m_s=velocity_m_s)
        if series.attrs["omitted"]:
            raise ValueError(f"Missing samples in {key}. Choose a finite range for all signals.")
        if not columns:
            columns[series.index.name] = series.index.tolist()
            summary = dict(input=name, fields=names, time=time, sample_rate=sample_rate,
                           output=output, window=window, length_m=length_m,
                           velocity_m_s=velocity_m_s, **series.attrs)
        columns[series.columns[0]] = series.iloc[:, 0].tolist()
    return dict(summary=summary, columns=columns)


def commands(window):
    desktop = window

    def fft(name, fields, time=None, sample_rate=None, window="hann", output="hz",
            time_from=None, time_to=None, length_m=None, velocity_m_s=None):
        return analyze(desktop.su2_job.folder, name, fields, time, sample_rate, window,
                       output, time_from, time_to, length_m, velocity_m_s)

    return {"run.fft": fft}


class HistoryFFT(QDialog):
    def __init__(self, page):
        super().__init__(page)
        self.setWindowTitle("SU2 history FFT")
        self.resize(480, 510)
        self.root, self.name = page.root, page.files.currentText()
        form = QFormLayout(self)
        self.fields = QListWidget()
        self.fields.setSelectionMode(QAbstractItemView.MultiSelection)
        self.fields.addItems(list(page.source))
        form.addRow("Scalar columns", self.fields)
        self.time = QComboBox()
        self.time.addItem("Use sample rate")
        self.time.addItems(list(page.source))
        self.time.setCurrentText("Cur_Time")
        form.addRow("Time in seconds", self.time)
        self.rate = QLineEdit()
        self.rate.setPlaceholderText("First recorded row at 0 s")
        self.rate.setToolTip("If Cur_Time is recorded, the rate must match its uniform spacing. "
                             "For nonuniform samples choose the time column instead.")
        form.addRow("Sample rate [Hz]", self.rate)
        self.bounds = {}
        for key, label in (("time_from", "From [s]"), ("time_to", "To [s]")):
            box = QLineEdit()
            box.setPlaceholderText("auto")
            self.bounds[key] = box
            form.addRow(label, box)
        self.window_box = QComboBox()
        self.window_box.addItem("Hann", "hann")
        self.window_box.addItem("None (rectangular)", "none")
        form.addRow("Window", self.window_box)
        self.output = QComboBox()
        for title, key in (("Frequency [Hz]", "hz"), ("Period [s]", "period"),
                           ("Strouhal number f·D/U∞ [–]", "St")):
            self.output.addItem(title, key)
        form.addRow("X axis", self.output)
        self.length = QLineEdit()
        self.speed = QLineEdit()
        form.addRow("Characteristic length [m]", self.length)
        form.addRow("Reference speed [m/s]", self.speed)

        def sync():
            form.setRowVisible(self.rate, self.time.currentIndex() == 0)
            for box in (self.length, self.speed):
                form.setRowVisible(box, self.output.currentData() == "St")

        self.time.currentIndexChanged.connect(sync)
        self.output.currentIndexChanged.connect(sync)
        sync()
        form.addRow(QLabel("The mean and a steady drift are removed first. "
                           "Amplitude uses the original field units. For pressure levels in dB, "
                           "use Acoustics…", wordWrap=True))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.calculate)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def calculate(self):
        try:
            options = {k: float(b.text()) for k, b in self.bounds.items()
                       if b.text().strip().lower() not in ("", "auto")}
            if self.time.currentIndex():
                options["time"] = self.time.currentText()
            else:
                options["sample_rate"] = float(self.rate.text())
            if self.output.currentData() == "St":
                options.update(length_m=float(self.length.text()), velocity_m_s=float(self.speed.text()))
            self.result_data = analyze(self.root, self.name,
                                       [x.text() for x in self.fields.selectedItems()],
                                       window=self.window_box.currentData(),
                                       output=self.output.currentData(), **options)
        except (ValueError, OSError, OverflowError) as exc:
            QMessageBox.warning(self, self.windowTitle(), shown(exc))
            return
        self.accept()


def display(page, result):
    from .desktop_tables import NumericTable

    page.history.hide()
    page.baseline.hide()
    page.baseline.clear()
    page.stations.hide()
    page.stations.setChecked(False)
    page.surface.hide()
    page.scale.hide()
    page._welch_summary = None          # the text of an earlier sound spectrum
    page.note.setToolTip("")
    page.data = result["columns"]
    page.model = NumericTable(page.data)
    page.table.setModel(page.model)
    page.table.resizeColumnsToContents()
    for box in (page.x, page.y):
        box.clear()
        box.addItems(list(page.data))
    page.y.setCurrentIndex(1)
    page.draw.setEnabled(True)
    page.save_spectrum.setEnabled(True)
    info = result["summary"]
    interpolation = " · linearly resampled" if info["resampled"] else ""
    page.note.setText(f"FFT amplitude in native units · {info['samples']} samples · "
                      f"{info['window']} window{interpolation} · Refresh to restore history")


def install():
    from .desktop_tables import Tables

    init = Tables.__init__
    if getattr(init, "su2_fft", False):
        return
    read = Tables.read
    resize = Tables.resizeEvent

    def fit(page):
        row, actions = page.fft_rows
        # Keep both column names readable alongside the original spectrum actions.
        width = page.fontMetrics().horizontalAdvance("mic1_PSD_level_dB_per_Hz") + 36
        required = actions.sizeHint().width() + 2 * width + 4 * row.spacing() + 20
        narrow = page.layout().contentsRect().width() < required
        row.setDirection(QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight)

    def resized(page, event):
        resize(page, event)
        if hasattr(page, "fft_rows"):
            fit(page)

    def open_dialog(page):
        dialog = HistoryFFT(page)
        if dialog.exec():
            if (dialog.root, dialog.name) != (page.root, page.files.currentText()):
                QMessageBox.warning(page, "SU2 history FFT", "The selected run changed. Reopen the FFT.")
                return
            display(page, dialog.result_data)

    def sync(page):
        page.fft.setEnabled(bool(page.source) and page.files.currentText().endswith((".csv", ".dat")))

    @wraps(init)
    def setup(page, *args, **kwargs):
        init(page, *args, **kwargs)
        row = page.layout().itemAt(page.layout().count() - 1).layout()
        page.fft = QPushButton("FFT…")
        page.fft.setAutoDefault(False)
        page.fft.setToolTip("Native amplitude of recorded scalar histories")
        page.fft.clicked.connect(lambda: open_dialog(page))
        row.insertWidget(row.indexOf(page.acoustic), page.fft)
        axes, actions = QHBoxLayout(), QHBoxLayout()
        while row.count():
            widget = row.takeAt(0).widget()
            if widget in (page.x, page.y):
                widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                widget.currentTextChanged.connect(widget.setToolTip)
                widget.setToolTip(widget.currentText())
                axes.addWidget(widget, 1)
            elif isinstance(widget, QLabel):
                axes.addWidget(widget)
            else:
                actions.addWidget(widget)
        row.addLayout(axes)
        row.addLayout(actions)
        page.fft_rows = row, actions
        fit(page)
        sync(page)

    @wraps(read)
    def refresh(page, *args, **kwargs):
        read(page, *args, **kwargs)
        if hasattr(page, "fft"):
            sync(page)

    setup.su2_fft = True
    Tables.__init__ = setup
    Tables.read = refresh
    Tables.resizeEvent = resized
