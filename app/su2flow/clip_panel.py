"""The small panel of a clip plane: direction, one box per number, slider, Other side and Off."""
from PySide6.QtCore import QCoreApplication, QSignalBlocker, Qt
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QSlider, QVBoxLayout)

AXES = dict(x=(1.0, 0.0, 0.0), y=(0.0, 1.0, 0.0), z=(0.0, 0.0, 1.0))
STEPS = 1000


def _tr(text):
    return QCoreApplication.translate('ClipPanel', text)


def travel(bounds, normal):
    """The lowest and highest distance of the model box along ``normal``."""
    low = high = 0.0
    for i, n in enumerate(normal):
        a, b = bounds[2*i]*n, bounds[2*i+1]*n
        low, high = low + min(a, b), high + max(a, b)
    return low, high


class ClipPanel(QFrame):
    """``plane()`` gives (position, direction); ``move(position, direction)`` sets it; ``off()`` ends the cut."""

    def __init__(self, parent, bounds, plane, move, off):
        super().__init__(parent)
        from su2flow_ui.view.results.workspace.section_panel import _CompactSpin
        self.setObjectName('clipPanel')
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setAutoFillBackground(True)
        self._bounds, self._plane, self._move = tuple(bounds), plane, move
        outer = QVBoxLayout(self)
        row = QHBoxLayout()
        self.axisButtons = {}
        group = QButtonGroup(self)
        for key, text in (('x', 'X'), ('y', 'Y'), ('z', 'Z'), ('free', _tr('Free'))):
            button = QPushButton(text)
            button.setObjectName('clipAxis' + key.upper())
            button.setCheckable(True)
            group.addButton(button)
            row.addWidget(button)
            button.clicked.connect(lambda _c=False, k=key: self.choose(k))
            self.axisButtons[key] = button
        outer.addLayout(row)
        grid = QGridLayout()
        self.position, self.direction = [], []
        for line, (label, boxes, name) in enumerate(((_tr('Position [m]'), self.position, 'Position'),
                                                     (_tr('Direction'), self.direction, 'Direction'))):
            grid.addWidget(QLabel(label), 2*line, 0, 1, 3)
            for i, axis in enumerate('XYZ'):
                box = _CompactSpin()
                box.setObjectName('clip' + name + axis)
                box.setRange(-1e9, 1e9)
                box.setPrefix(axis + ' ')
                box.setKeyboardTracking(False)
                box.inputRejected.connect(self._refuse)
                box.valueChanged.connect(lambda _v: self._typed())
                grid.addWidget(box, 2*line + 1, i)
                boxes.append(box)
        outer.addLayout(grid)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName('clipSlider')
        self.slider.setRange(0, STEPS)
        self.slider.valueChanged.connect(self._slid)
        outer.addWidget(self.slider)
        row = QHBoxLayout()
        self.otherSide = QPushButton(_tr('Other side'))
        self.otherSide.setObjectName('clipOtherSide')
        self.otherSide.clicked.connect(lambda: self._set(self._plane()[0], [-v for v in self._plane()[1]]))
        row.addWidget(self.otherSide)
        self.offButton = QPushButton(_tr('Off'))
        self.offButton.setObjectName('clipOff')
        self.offButton.clicked.connect(lambda: off())
        row.addWidget(self.offButton)
        outer.addLayout(row)
        self.message = QLabel('')
        self.message.setWordWrap(True)
        self.message.hide()
        outer.addWidget(self.message)
        self.read()

    def read(self, *_):
        """The boxes and the slider follow the plane."""
        position, normal = (tuple(float(v) for v in part) for part in self._plane())
        for boxes, values in ((self.position, position), (self.direction, normal)):
            for box, value in zip(boxes, values):
                with QSignalBlocker(box):
                    box.setValue(value)
        key = next((k for k, v in AXES.items() if all(abs(abs(a) - b) < 1e-9 for a, b in zip(normal, v))), 'free')
        self.axisButtons[key].setChecked(True)
        for box in self.direction:
            box.setEnabled(key == 'free')
        low, high = travel(self._bounds, normal)
        along = sum(p*n for p, n in zip(position, normal))
        with QSignalBlocker(self.slider):
            self.slider.setValue(round(STEPS*(along - low)/(high - low)) if high > low else 0)

    def choose(self, key):
        if key == 'free':
            for box in self.direction:
                box.setEnabled(True)
            return
        self._set(self._plane()[0], AXES[key])

    def _refuse(self, text):
        self.message.setText(text)
        self.message.show()
        self.adjustSize()

    def _typed(self):
        normal = [box.value() for box in self.direction]
        if not any(normal):
            self._refuse(_tr('The direction needs at least one number that is not zero.'))
            return
        self._set([box.value() for box in self.position], normal)

    def _slid(self, step):
        position, normal = self._plane()
        length = sum(n*n for n in normal)
        if not length:
            return
        low, high = travel(self._bounds, normal)
        shift = (low + (high - low)*step/STEPS - sum(p*n for p, n in zip(position, normal)))/length
        self._set([p + shift*n for p, n in zip(position, normal)], normal)

    def _set(self, position, normal):
        self.message.hide()
        self._move(tuple(float(v) for v in position), tuple(float(v) for v in normal))
        self.read()


def attach(view, bounds, plane, move, off):
    """Show the panel at the top left of the part of ``view`` that no panel covers
    (the Display button and the side bar are at the top right)."""
    from su2flow_ui.view.results.graphics.view_corners import freeArea
    panel = ClipPanel(view.parentWidget() or view, bounds, plane, move, off)
    panel.adjustSize()
    origin = view.mapTo(panel.parentWidget(), view.rect().topLeft())
    left, _bottom, _right, top = freeArea()
    panel.move(origin.x() + round(left*view.width()) + 12, origin.y() + max(48, round((1 - top)*view.height()) + 8))
    panel.show()
    panel.raise_()
    return panel


def close(panel):
    if panel is not None:
        panel.hide()
        panel.deleteLater()


def canvas_clip_off(view):
    """End the cut of the Clip plane button, so that the button follows."""
    from su2flow_ui.commands.shell import host
    provider = host.attached('viewport')
    try:
        canvas = provider._tools._canvas() if provider is not None else None
        if canvas is not None and canvas.view() is view:
            provider.setClip(False)
            return
    except Exception:       # no tool bar here: end the cut alone
        import logging
        logging.getLogger(__name__).debug('clip off without the tool bar', exc_info=True)
    view.setClip(False)
