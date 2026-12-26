"""Fit the original Reports quantity widgets to the available scroll viewport."""

from functools import wraps
from urllib.parse import unquote

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
)


def _su2():
    from su2flow_ui.app import app

    return getattr(app.window, "su2_document", None) is not None


def _target(entry):
    """Fill only missing display labels, never a stored option."""
    from su2flow_ui.services.results_api._quantity import words

    options = entry.options
    if entry.kind == "volume":
        if str(options.get("volumeId", "")).startswith("cgns:"):
            from su2flow_ui.app import app
            from .cgns_sections import items
            return next((name for key, name, _ in items(app.window)
                         if key == options["volumeId"]), "Missing mesh section")
        if (
            not options.get("volumeId")
            and not options.get("selection")
            and options.get("over") in (None, "", "all")
        ):
            return "Whole zone"
    if entry.kind == "flux":
        names = [
            unquote(token.removeprefix("boundary:"))
            for token in words(options.get("patches"))
        ]
        text = ", ".join(names) or "All boundaries"
        pattern = str(options.get("filter") or "").strip()
        return text + (f' ~ "{pattern}"' if pattern else "")
    return ""


class _DefinitionNotes(QObject):
    """Watch the model because refresh blocks the table's own signals."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        page._definitions.model().dataChanged.connect(self.changed)

    def changed(self, first, last, roles):
        if roles and Qt.DisplayRole not in roles and Qt.EditRole not in roles:
            return
        if not _su2():
            return
        table = self.page._definitions
        for row in range(first.row(), last.row() + 1):
            for column in range(first.column(), last.column() + 1):
                item = table.item(row, column)
                if item is None:
                    continue
                if (
                    column == 2
                    and item.text() in ("", "—")
                    and row < len(self.page._entries)
                ):
                    text = _target(self.page._entries[row])
                    if text and text != item.text():
                        item.setText(text)
                item.setToolTip(item.text())


def _direction(layout, stacked):
    direction = QBoxLayout.TopToBottom if stacked else QBoxLayout.LeftToRight
    if layout.direction() != direction:
        layout.setDirection(direction)


def _pair_rows(layout, first, second, leading):
    # Keep every widget in its original parent and tab order. The existing
    # stretch stays at the beginning of the header or end of the export row.
    for widget in (*first, *second):
        layout.removeWidget(widget)
    for index, pair in enumerate((first, second)):
        sub = QHBoxLayout()
        for widget in pair:
            sub.addWidget(widget)
        layout.insertLayout(index + int(leading), sub)


def _width(items, gap):
    visible = [item for item in items if not item.isHidden()]
    return (
        sum(item.sizeHint().width() for item in visible)
        + max(0, len(visible) - 1) * gap
    )


def _component_labels(box, captions):
    if box.property("su2Axes"):
        return
    line = box.layout()
    for index, caption in enumerate(captions):
        edit = line.takeAt(index).widget()
        group = QVBoxLayout()
        group.setSpacing(1)
        label = QLabel(caption, box)
        label.setBuddy(edit)
        edit.setAccessibleName(label.text())
        group.addWidget(label)
        group.addWidget(edit)
        line.insertLayout(index, group, 1)
    box.setProperty("su2Axes", True)


def _columns(widths, space, gap):
    for n in range(min(3, len(widths)), 1, -1):
        if sum(max(widths[i::n]) for i in range(n)) + gap * (n - 1) <= space:
            return n
    return 1


def _wrap_label(check, space):
    """Keep long user-defined marker and field labels readable in one column."""
    text = check.property("su2Caption") or check.text()
    if not check.property("su2Caption") and check.sizeHint().width() <= space:
        return
    check.setProperty("su2Caption", text)
    check.setAccessibleName(text)
    fm = check.fontMetrics()
    # Measure the style's indicator, padding and gap separately from the text.
    chrome = check.sizeHint().width() - max(
        fm.horizontalAdvance(s) for s in check.text().split("\n")
    )
    available = max(1, space - chrome - 4)
    lines = [""]
    for ch in text:
        if ch == "\n" or (
            lines[-1] and fm.horizontalAdvance(lines[-1] + ch) > available
        ):
            lines.append("")
        if ch != "\n":
            lines[-1] += ch
    check.setText("\n".join(lines))


def _checks(box, space):
    grid = box.layout()
    boxes = [grid.itemAt(i).widget() for i in range(grid.count())]
    if not boxes or not isinstance(boxes[0], QCheckBox):
        return
    for item in boxes:
        _wrap_label(item, space)
    widths = [item.sizeHint().width() for item in boxes]
    n = _columns(widths, space, grid.horizontalSpacing())
    if box.property("su2Columns") == n:
        return
    for item in boxes:
        grid.removeWidget(item)
    for i, item in enumerate(boxes):
        grid.addWidget(item, i // n, i % n)
    box.setProperty("su2Columns", n)


def _fit(form, space):
    for row, holder, _ in form._rows:
        line = holder.layout()
        label = line.itemAt(0).widget()
        box = line.itemAt(1).widget()
        box.ensurePolished()
        label_width = label.property("su2OriginalWidth") or label.width()
        remaining = space - label_width - line.spacing()
        if row.type == "v" or row.keys == ("fmin", "fmax"):
            captions = ("Minimum", "Maximum") if row.type == "nn" else ("X", "Y", "Z")
            _component_labels(box, captions)
            required = len(captions) * (
                box.fontMetrics().horizontalAdvance("−123.45678") + 16
            )
            # The method switch updates the drag and lift labels in place.
            # Keep enough room for their zero-angle reference text.
            label.setProperty("su2OriginalWidth", label_width)
            label.setWordWrap(True)
            label.setFixedWidth(space if required > remaining else label_width)
        elif row.type == "ch":
            widths = [c.sizeHint().width() for c in box.findChildren(QCheckBox)]
            required = max(widths, default=0)
            if form._kind == "collateral":
                gap = box.layout().horizontalSpacing()
                if _columns(widths, space, gap) > _columns(widths, remaining, gap):
                    required = space
        elif row.type in ("seg", "over", "snap"):
            group = box.layout()
            controls = [
                group.itemAt(i).widget()
                for i in range(group.count())
                if group.itemAt(i).widget()
            ]
            if row.type == "over":
                for combo in box.findChildren(QComboBox):
                    combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                    combo.setMinimumContentsLength(14)
                    combo.setToolTip(combo.currentText())
            required = _width(controls, group.spacing())
            _direction(group, required > space)
        else:
            required = box.minimumSizeHint().width()
        stacked = required > remaining
        _direction(line, stacked)
        if row.type == "ch":
            _checks(box, space if stacked else remaining)
        elif isinstance(box, QCheckBox):
            _wrap_label(box, space if stacked else remaining)
        if isinstance(box, QComboBox) and required > space:
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(10)


class _QuantityWidth(QObject):
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.viewport = page._stack.widget(1).viewport()
        self.head = page._definitionBox.layout().itemAt(0).layout()
        self.foot = page._exportBox.layout().itemAt(1).layout()
        self.units = (page._unitLabel, page._unitCombo)
        self.actions = (page._showInScene, page._compute)
        self.exports = (page._exportButton, page._copyButton, page._include)
        _pair_rows(self.head, self.units, self.actions, True)
        _pair_rows(self.foot, self.exports[:2], self.exports[2:], False)
        page._summary.setWordWrap(True)
        self.viewport.installEventFilter(self)
        self.definitions = page._definitions.viewport()
        self.definitions.installEventFilter(self)
        # A stretched column emits sectionResized before the next column has
        # settled. Measure wrapping only after that layout pass is complete.
        self.result_resize = QTimer(self)
        self.result_resize.setSingleShot(True)
        self.result_resize.timeout.connect(self.fit_result)
        page._results.horizontalHeader().sectionResized.connect(self.schedule_result)

    def schedule_result(self):
        if self.page._results.property("su2Collateral"):
            self.result_resize.start(0)

    def fit_result(self):
        if self.page._results.property("su2Collateral"):
            self.page._results.resizeRowsToContents()

    def fit_header(self):
        table = self.page._definitions
        header = table.horizontalHeader()
        needed = header.sectionSizeHint(3)
        # "Last value" takes what the three columns before it leave
        narrow = _su2() and self.definitions.width() - sum(header.sectionSize(i) for i in range(3)) < needed
        mode = QHeaderView.Fixed if narrow else QHeaderView.Stretch
        if header.sectionResizeMode(3) != mode:
            header.setSectionResizeMode(3, mode)
        if narrow:
            header.resizeSection(3, needed)
        item = table.horizontalHeaderItem(3)
        item.setToolTip(item.text())

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Resize, QEvent.Show):
            if watched is self.definitions:
                self.fit_header()
            else:
                self.fit()
        return False

    def fit(self):
        page = self.page
        if not page._form or not _su2():
            return
        # The content widget can already be wider than the screen because
        # of a previous minimum width. Measure the actual viewport instead.
        space = self.viewport.width()
        for margins in (
            page._body.contentsMargins(),
            page._definitionBox.contentsMargins(),
            page._definitionBox.layout().contentsMargins(),
        ):
            space -= margins.left() + margins.right()
        space = max(space - 2, 100)
        _direction(
            self.head, _width(self.units + self.actions, self.head.spacing()) > space
        )
        _direction(self.foot, _width(self.exports, self.foot.spacing()) > space)
        _fit(page._form, space)
        _fit(page._exportForm, space)


def install():
    """Install after the Classic report extensions, once per desktop process."""
    from su2flow_ui.view.results.workspace.quantities_page import QuantitiesPage

    original = QuantitiesPage._select
    if getattr(original, "su2_readability", False):
        return
    sync = QuantitiesPage.syncUnitCombo
    build = QuantitiesPage._buildCollectors
    show = QuantitiesPage.showResult

    @wraps(show)
    def show_result(page, result):
        table = page._results
        collateral = getattr(result, "kind", None) == "collateral" and _su2()
        if table.property("su2Collateral") and not collateral:
            for row in range(table.rowCount()):
                table.setRowHeight(row, table.verticalHeader().defaultSectionSize())
        table.setProperty("su2Collateral", collateral)
        show(page, result)
        if collateral:
            for row in range(table.rowCount()):
                for col in range(table.columnCount()):
                    item = table.item(row, col)
                    if item is not None:
                        item.setToolTip(item.text())
            table.resizeRowsToContents()

    @wraps(build)
    def collectors(page):
        build(page)
        page._su2_definition_notes = _DefinitionNotes(page)

    @wraps(sync)
    def native_units(page, result=None):
        from .desktop_quantities import KINDS

        sync(page, result)
        combo = getattr(page, "_unitCombo", None)
        if combo is None:
            return
        if not hasattr(page, "_su2_initial_unit_tip"):
            page._su2_initial_unit_tip = combo.toolTip()
        if not _su2():
            return
        if getattr(page._current, "kind", None) not in KINDS:
            combo.setToolTip(page._su2_initial_unit_tip)
        else:
            native = combo.findData("")
            if native >= 0:
                combo.setItemText(native, page.tr("Native"))
            combo.setToolTip(
                page.tr(
                    "Native shows the computed values without conversion. "
                    "These may be dimensional or nondimensional depending on the case. "
                    "Other choices apply to results with matching units."
                )
            )
        combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        if hasattr(page, "_su2_quantity_width"):
            page._su2_quantity_width.fit()

    @wraps(original)
    def select(page, entry):
        result = original(page, entry)
        if page._form is not None and _su2():
            if not hasattr(page, "_su2_quantity_width"):
                page._su2_quantity_width = _QuantityWidth(page)
                page._su2_quantity_width.fit_header()
            page._form.changed.connect(page._su2_quantity_width.fit)
            page._su2_quantity_width.fit()
        return result

    select.su2_readability = True
    QuantitiesPage._select = select
    QuantitiesPage.showResult = show_result
    QuantitiesPage.syncUnitCombo = native_units
    QuantitiesPage._buildCollectors = collectors
