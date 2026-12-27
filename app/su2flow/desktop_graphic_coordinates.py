"""Checks and narrow-width layout for the inherited Results graphic editor.

FoamFlow 1.1.7 gives every vector its own X, Y, Z boxes, so no box is made here.
"""

from functools import wraps
import re

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QBoxLayout, QCheckBox, QHBoxLayout, QScrollArea, QVBoxLayout

_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")
ROWS = {
    "Seeds": ("Point", "Point 2", "Normal"),
    "Sampling": ("Plane normal", "Box (min, max)"),
    "Filters": ("Origin", "Normal", "Bounds min", "Bounds max"),
}


def problem(title, texts):
    """The first problem of three coordinates, or of the six limits of a volume."""
    texts = [text.strip() for text in texts]
    volume = len(texts) == 6
    if volume and not any(texts):
        return ""  # the model bounds
    names = [end + axis for end in ("Min ", "Max ") for axis in "XYZ"] if volume else "XYZ"
    for name, text in zip(names, texts):
        if not _NUMBER.fullmatch(text) or abs(float(text)) > 1e30:
            return f"Enter one number for {title} {name}."
    values = [float(text) for text in texts]
    if volume:
        for axis, low, high in zip("XYZ", values[:3], values[3:]):
            if low > high:
                return f"{title}: Max {axis} must be at least Min {axis}."
        if values[:3] == values[3:]:
            return f"{title} needs some extent on at least one axis."
    elif title.lower().endswith("normal") and not any(values):
        return f"{title} needs a nonzero component."
    return ""


def _texts(boxes):
    """The typed texts of a base X, Y, Z row or min/max pair. None for another widget."""
    rows = getattr(boxes, "rows", None) or [boxes]
    if not all(hasattr(row, "boxes") for row in rows):
        return None
    return [box.text() for row in rows for box in row.boxes]


def _coordinate_check(editor, tab, label):
    def check(problems):
        form = editor.form(tab)
        boxes = form.field(label) if form is not None else None
        if boxes is None or boxes.isHidden():
            return  # the row does not apply to the chosen type
        texts = _texts(boxes)
        caption = form._form.labelForField(boxes)     # the words beside the boxes, such as "Point 1"
        shown = caption.text() if caption is not None and hasattr(caption, "text") and caption.text() else label
        message = problem(shown, texts) if texts is not None else ""
        if message and message not in problems:
            problems.append(message)
    return check


class _ViewAids(QObject):
    """Avoid forcing a horizontal scrollbar through all seed coordinate rows."""

    def __init__(self, editor, form, host):
        super().__init__(host)
        self.layout = host.layout()
        self.caption = form._form.labelForField(host)
        editor.installEventFilter(self)
        self.resize(editor.width())

    def resize(self, width):
        layout = self.layout
        required = sum(
            layout.itemAt(i).widget().sizeHint().width()
            for i in range(layout.count())
            if layout.itemAt(i).widget() is not None
        )
        required += self.caption.sizeHint().width() + layout.spacing() + 48
        layout.setDirection(
            QBoxLayout.TopToBottom if width < required else QBoxLayout.LeftToRight
        )

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize:
            self.resize(event.size().width())
        return False


class _Footer(QObject):
    """The first footer row: each caption on one line; what does not fit goes into a further row."""

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.buttons = [
            editor._advancedButton,
            editor._copySettingsButton,
            editor._propertyTools.resetButton,
        ]
        self.box = editor.findChild(QVBoxLayout, "results.graphicEditor.footer")
        first = self.box.itemAt(0).layout()
        self.rows = [first]
        for index in range(1, len(self.buttons)):      # further rows, empty while the first one holds all
            extra = QHBoxLayout()
            self.box.insertLayout(index, extra)
            self.rows.append(extra)
        self.placed = [len(self.buttons), 0, 0]
        self.later = QTimer(self)       # the rows are not rebuilt inside the layout's own resize
        self.later.setSingleShot(True)
        self.later.timeout.connect(self.update)
        for watched in (editor, *self.buttons):
            watched.installEventFilter(self)
        self.update()

    def update(self):
        outer = self.editor.layout().contentsMargins()
        inner = self.box.contentsMargins()
        width = (self.editor.width() - outer.left() - outer.right()
                 - inner.left() - inner.right())
        spacing = max(0, self.rows[0].spacing())
        groups, used = [[]], 0
        for button in self.buttons:
            need = 0 if button.isHidden() else button.sizeHint().width() + spacing
            if groups[-1] and used + need > width + spacing:
                groups.append([])
                used = 0
            groups[-1].append(button)
            used += need
        placed = [len(group) for group in groups]
        placed += [0] * (len(self.rows) - len(placed))
        if placed == self.placed:
            return
        for row in self.rows:
            for button in self.buttons:
                row.removeWidget(button)
        self.placed = placed
        for row, group in zip(self.rows, groups):
            for button in group:
                row.addWidget(button, 1)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Resize, QEvent.Show, QEvent.Hide, QEvent.FontChange):
            self.later.start(0)
        return False


class _ThresholdCaption(QObject):
    """Keep the native checkbox and make line breaks presentational only."""

    def __init__(self, form, button, viewport):
        super().__init__(button)
        self.form = form._form
        self.viewport = viewport
        self.button = button
        self.caption = button.text()
        self.wrap = self.caption
        self.width = None
        self.busy = False
        if not button.accessibleName():
            button.setAccessibleName(self.caption)
        viewport.installEventFilter(self)
        button.installEventFilter(self)
        self.adjust()

    def adjust(self):
        if self.busy:
            return
        self.busy = True
        try:
            box = self.button
            if self.width is None:
                box.setText(self.caption)
                self.width = box.minimumSizeHint().width()
                metrics = box.fontMetrics()
                words = self.caption.split()
                candidates = [
                    " ".join(words[:i]) + "\n" + " ".join(words[i:])
                    for i in range(1, len(words))
                ]
                self.wrap = min(
                    candidates,
                    key=lambda text: max(
                        metrics.horizontalAdvance(line) for line in text.splitlines()
                    ),
                    default=self.caption,
                )
            margins = self.form.contentsMargins()
            room = (
                self.viewport.width()
                - margins.left()
                - margins.right()
                - self.form.horizontalSpacing()
            )
            if box.isVisible():
                room = min(room, box.width())
            target = self.wrap if self.width > room else self.caption
            if QCheckBox.text(box) != target:
                box.setText(target)
            # property_tools._fieldText and command clients expect the exact original caption.
            if target != self.caption:
                box.text = lambda caption=self.caption: caption
            elif "text" in vars(box):
                del box.text
        finally:
            self.busy = False

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.FontChange, QEvent.StyleChange):
            self.width = None
        if event.type() in (
            QEvent.Resize,
            QEvent.Show,
            QEvent.FontChange,
            QEvent.StyleChange,
            QEvent.LayoutRequest,
        ):
            self.adjust()
        return False


class _ClipSpacing(QObject):
    def __init__(self, form, row, viewport):
        super().__init__(row)
        self.bounds = ()
        pair = form.field("Min · max")
        if pair is not None and pair.layout() is not None:
            panel = pair.layout()
            boxes = [
                panel.itemAt(i).widget()
                for i in range(panel.count())
                if panel.itemAt(i).widget()
            ]
            if len(boxes) == 2:
                self.bounds = tuple(
                    (b, b.minimumWidth(), b.styleSheet()) for b in boxes
                )
                for b in boxes:
                    b.valueChanged.connect(self.adjust)
                self.pair_gap = panel.spacing()
                pair.installEventFilter(self)
        self.form = form._form
        self.layout = row.layout()
        self.normal = self.layout.spacing()
        self.direction = self.layout.direction()
        self.viewport = viewport
        viewport.installEventFilter(self)
        row.installEventFilter(self)
        self.adjust()

    def adjust(self, *_):
        layout = self.layout
        boxes = [layout.itemAt(i).widget() for i in range(layout.count())]
        widths = [box.minimumSizeHint().width() for box in boxes if box is not None]
        if len(widths) < 2:
            return
        margins = self.form.contentsMargins()
        # WrapLongRows reserves one form spacing even on wrapped fields.
        fixed = (
            sum(widths)
            + margins.left()
            + margins.right()
            + self.form.horizontalSpacing()
        )
        if self.bounds:
            per_box = (
                self.viewport.width()
                - margins.left()
                - margins.right()
                - self.form.horizontalSpacing()
                - self.pair_gap
            ) // 2
            space = max(
                b.fontMetrics().horizontalAdvance(b.text()) for b, _, _ in self.bounds
            )
            compact = per_box < space + 62
            for box, initial, style in self.bounds:
                target = (
                    style + " QDoubleSpinBox {padding-left: 3px; padding-right: 3px;}"
                    if compact
                    else style
                )
                if box.styleSheet() != target:
                    box.setStyleSheet(target)
                preferred = box.minimumSizeHint().width()
                minimum = initial if per_box >= preferred else max(per_box, space + 38)
                if box.minimumWidth() != minimum:
                    box.setMinimumWidth(minimum)
        room = self.viewport.width() - fixed
        per_gap = room // (len(widths) - 1)
        stack = per_gap < min(2, self.normal)
        direction = QBoxLayout.TopToBottom if stack else self.direction
        gap = self.normal if stack else min(self.normal, per_gap)
        if layout.direction() != direction:
            layout.setDirection(direction)
        if layout.spacing() != gap:
            layout.setSpacing(gap)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Resize, QEvent.Show, QEvent.LayoutRequest):
            self.adjust()
        return False


def _fit_clip_options(editor):
    form = editor.form("Filters")
    if form is None:
        return
    row = form.field("Options")
    if (
        row is None
        or not isinstance(row.layout(), QBoxLayout)
        or hasattr(row, "su2_spacing")
    ):
        return
    panel = editor.filtersPanel()
    if panel is None or row.layout().indexOf(panel._clipInvert) < 0:
        return
    scroll = form.parentWidget()
    while scroll is not None and not isinstance(scroll, QScrollArea):
        scroll = scroll.parentWidget()
    if scroll is not None:
        row.su2_spacing = _ClipSpacing(form, row, scroll.viewport())
        button = form.field("Threshold")
        if isinstance(button, QCheckBox):
            button.su2_caption = _ThresholdCaption(form, button, scroll.viewport())


def _bind(editor):
    if not hasattr(editor, "su2_footer"):
        editor.su2_footer = _Footer(editor)
    for tab, labels in ROWS.items():
        for label in labels:
            editor._checks.append(_coordinate_check(editor, tab, label))
    seeds = editor.form("Seeds")
    host = seeds.field("View aids") if seeds is not None else None
    if host is not None and isinstance(host.layout(), QBoxLayout):
        host.su2_wrap = _ViewAids(editor, seeds, host)
    from . import desktop_contour_values
    desktop_contour_values.bind(editor)
    _fit_clip_options(editor)
    from . import desktop_graphic_tabs
    desktop_graphic_tabs.bind(editor)


def install():
    from su2flow_ui.view.results.workspace.graphic_editor import GraphicEditor

    build = GraphicEditor._build
    if getattr(build, "su2_coordinates", False):
        return

    @wraps(build)
    def adapted(editor):
        build(editor)
        if editor._graphic is not None:
            _bind(editor)

    adapted.su2_coordinates = True
    GraphicEditor._build = adapted
    from . import desktop_contour_values
    desktop_contour_values.install()
