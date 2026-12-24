"""Individual time inputs in the original Plots > Times row."""
from functools import wraps
import re

from PySide6.QtCore import QRegularExpression, Signal
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import QGridLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from su2flow_ui.services.results_api import plots


CONTROL = "results.plots.timeList"


def _single(value):
    if type(value) not in (str, float, int):
        raise ValueError("Enter one finite time in seconds.")
    token = str(value).strip()
    if not plots._float_value("tlist", token, [])[0]:
        raise ValueError("Enter one finite time in seconds.")
    return token


def _join(values):
    return ", ".join(_single(v) for v in values)


class TimeInputs(QWidget):
    """Preserve the original text contract for definitions and exact time resolution."""
    edited = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName(CONTROL)
        self.setAccessibleName("Times in seconds")
        self.fields = []
        self.rows = QVBoxLayout(self)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(3)
        self.add = QPushButton(self.tr("Add time"))
        self.add.setAutoDefault(False)
        self.add.setObjectName(CONTROL + ".add")
        self.add.setAccessibleName("Add time in seconds")
        self.add.clicked.connect(self.append)
        self.rows.addWidget(self.add)
        self.setText("")

    def _insert(self):
        row = QWidget()
        layout = QGridLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setVerticalSpacing(2)
        field = QLineEdit()
        field.setPlaceholderText(self.tr("Time [s]"))
        field.setValidator(QRegularExpressionValidator(QRegularExpression(plots._FLOAT_RE.pattern), field))
        field.warning = QLabel(wordWrap=True)
        field.warning.hide()
        field.inputRejected.connect(lambda: self._warn(field, self.tr("Enter one time per box. Use Add time for another.")))
        field.textChanged.connect(lambda: self._changed(field))
        remove = QPushButton("−")
        remove.setAutoDefault(False)
        remove.setToolTip(self.tr("Remove this time"))
        remove.clicked.connect(lambda: self.remove(field))
        layout.addWidget(field, 0, 0)
        layout.addWidget(remove, 0, 1)
        layout.addWidget(field.warning, 1, 0, 1, 2)
        layout.setColumnStretch(0, 1)
        self.rows.insertWidget(len(self.fields), row)
        self.fields.append(field)
        return field

    def _names(self):
        self.setFocusProxy(self.fields[0])
        for i, field in enumerate(self.fields, 1):
            field.setObjectName(f"{CONTROL}.{i}")
            field.setAccessibleName(f"Time {i} in seconds")
            field.warning.setObjectName(f"{CONTROL}.warning.{i}")
            field.warning.setAccessibleName(f"Time {i} input warning")
            remove = field.parentWidget().layout().itemAt(1).widget()
            remove.setObjectName(f"{CONTROL}.remove.{i}")
            remove.setAccessibleName(f"Remove time {i}")

    def _warn(self, field, message):
        field.warning.setText(message)
        field.warning.setVisible(bool(message))
        field.setToolTip(message or field.accessibleName())
        field.setAccessibleDescription(message)

    def _problem(self, field):
        if not field.text() and len(self.fields) == 1:
            return ""
        try:
            _single(field.text())
        except ValueError:
            return self.tr("Enter one finite time in seconds or remove this row.")
        return ""

    def require_complete(self):
        problems = []
        for i, field in enumerate(self.fields, 1):
            message = self._problem(field)
            if message:
                self._warn(field, message)
                problems.append(f"Time {i}. {message}")
        if problems:
            raise ValueError(problems[0])

    def _changed(self, field=None):
        if not self._loading:
            if field:
                self._warn(field, self._problem(field))
            self._raw = None
            self.edited.emit()

    def _drop(self, field):
        row = field.parentWidget()
        self.fields.remove(field)
        self.rows.removeWidget(row)
        row.hide()
        row.setParent(None)
        row.deleteLater()

    def append(self):
        new = self._insert()
        self._names()
        self._raw = None
        new.setFocus()

    def remove(self, field):
        if len(self.fields) == 1:
            field.clear()
            return
        self._drop(field)
        self._names()
        for box in self.fields:
            self._warn(box, self._problem(box))
        self._changed()

    def setText(self, text):
        # Preserve untouched legacy spelling, including exponent and separator choices.
        if isinstance(text, (list, tuple)):
            text = _join(text)
        tokens = [t for t in re.split(r"[\s,;]+", text) if t] or [""]
        self._loading = True
        try:
            while len(self.fields) > len(tokens):
                self._drop(self.fields[-1])
            while len(self.fields) < len(tokens):
                self._insert()
            for field, token in zip(self.fields, tokens):
                field.setText(token)
            self._names()
            for field in self.fields:
                self._warn(field, self._problem(field))
            self._raw = text
        finally:
            self._loading = False

    def text(self):
        if self._raw is not None:
            return self._raw
        return ", ".join(box.text() for box in self.fields)


def install():
    from su2flow_ui.view.results.plots import plots_page as pp

    editor = pp.PlotEditor
    host = pp.PlotEditorCommandHost
    bind = editor._bindAutosave
    if getattr(bind, "su2_times", False):
        return
    normalize = plots.normalize_options
    state = host.state
    control_set = host.controlSet
    options = editor._builderOptions
    selected = editor._plotTimes

    @wraps(bind)
    def attach(page):
        bind(page)
        old = page._timeList
        field = TimeInputs()
        field.setText(old.text())
        field.edited.connect(page._onEdited)
        form = page._timesForm
        label = form.labelForField(old)
        form.replaceWidget(old, field)
        old.hide()
        old.setObjectName("")
        old.deleteLater()
        page._timeList = field
        label.setBuddy(field)
        form.setRowVisible(field, page._times.currentData() == "list")

    @wraps(options)
    def checked_options(page, kind):
        if page._times.currentData() == "list":
            page._timeList.require_complete()
        return options(page, kind)

    @wraps(selected)
    def checked_times(page):
        if page._times.currentData() == "list":
            page._timeList.require_complete()
        return selected(page)

    @wraps(normalize)
    def structured(kind, patch, base=None):
        changes = dict(patch or {})
        problems = []
        for key in ("tlist", "timeList"):
            if isinstance(changes.get(key), (list, tuple)):
                try:
                    changes[key] = _join(changes[key])
                except ValueError as exc:
                    problems.append(plots._err("tlist", "malformed", str(exc)))
                    changes.pop(key)
        opts, errors, warnings, links = normalize(kind, changes, base)
        return opts, errors + problems, warnings, links

    @wraps(state)
    def describe(owner, controls=False):
        result = state(owner, controls)
        if controls:
            group = owner.editor._timeList
            result["controls"].append(dict(control=CONTROL, type="text", value=group.text(),
                                           shown=group.isVisibleTo(owner.editor), enabled=group.isEnabled()))
        return result

    @wraps(control_set)
    def assign(owner, control, value, kind=None):
        if control != CONTROL:
            if re.fullmatch(re.escape(CONTROL) + r"\.[0-9]+", control) and value != "":
                try:
                    value = _single(value)
                except ValueError as exc:
                    raise pp._plotBad("value", "malformed", str(exc)) from exc
            return control_set(owner, control, value, kind)
        owner._depth += 1
        try:
            group = owner._find(control, kind)
            if isinstance(value, str):
                errors = []
                plots.time_tokens(value, errors)
                if errors or plots._CONTROL_RE.search(value):
                    raise pp._plotBad("value", "malformed", "Use a list of finite times.")
            elif isinstance(value, list):
                try:
                    value = _join(value)
                except ValueError as exc:
                    raise pp._plotBad("value", "malformed", str(exc)) from exc
            else:
                raise pp._plotBad("value", "wrong_type", "A time list string or array is required.")
            group.setText(value)
            group.edited.emit()
            saved = owner._flush()
            return dict(control=control, value=group.text(), saved=saved, status=owner.editor._status.text())
        finally:
            owner._depth -= 1

    attach.su2_times = True
    editor._bindAutosave = attach
    editor._builderOptions = checked_options
    editor._plotTimes = checked_times
    plots.normalize_options = structured
    host.state = describe
    host.controlSet = assign
