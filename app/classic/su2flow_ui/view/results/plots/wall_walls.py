"""The further walls of an "Around a wall" plot, and the start values of a new one."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QListWidget, QListWidgetItem


def patchNames(text) -> list:
    """The boundary names of a saved ``patch`` value, without repeats."""
    return list(dict.fromkeys(n.strip() for n in str(text or '').split(',') if n.strip()))


class AlsoWalls(QListWidget):
    """One tick box for each boundary other than the one in ``combo``."""

    def __init__(self, combo, parent=None):
        super().__init__(parent)
        self.setObjectName('results.plots.wall.alsoWalls')
        self.setToolTip(self.tr('Tick the further boundaries that make the same section, '
                                'for example the other side of a wing'))
        self.setMaximumHeight(96)
        self._combo = combo
        self._ticked = []
        self.itemChanged.connect(self._tick)
        combo.currentTextChanged.connect(self.refresh)
        combo.model().rowsInserted.connect(self.refresh)
        combo.model().rowsRemoved.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        first = self._combo.currentText().strip()
        names = [self._combo.itemText(i) for i in range(self._combo.count())]
        self.blockSignals(True)
        self.clear()
        for name in dict.fromkeys(names + self._ticked):   # a ticked name stays before the boundaries are read
            if name and name != first:
                item = QListWidgetItem(name, self)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if name in self._ticked else Qt.CheckState.Unchecked)
        self.blockSignals(False)

    def _tick(self, item):
        name = item.text()
        if item.checkState() == Qt.CheckState.Checked:
            self._ticked = list(dict.fromkeys(self._ticked + [name]))
        elif name in self._ticked:
            self._ticked.remove(name)

    def ticked(self) -> list:
        return list(self._ticked)

    def setTicked(self, names):
        self._ticked = patchNames(','.join(names))
        self.refresh()

    def allNames(self) -> str:
        """The boundary in the box and the ticked ones, as the plot keeps them."""
        return ', '.join(dict.fromkeys(patchNames(self._combo.currentText()) + patchNames(','.join(self._ticked))))

    def setAllNames(self, text):
        names = patchNames(text)
        self._ticked = names[1:]
        self._combo.setEditText(names[0] if names else '')
        self.refresh()


def spanNormal(bounds) -> int:
    """The axis of the span: the wider of y and z (the flow is along x); z for a flat model."""
    dx, dy, dz = (bounds[2 * i + 1] - bounds[2 * i] for i in range(3))
    if dz <= 1e-9 * max(dx, dy, 1e-300):
        return 2
    return 1 if dy > 1.001 * dz else 2


def isPressure(field) -> bool:
    """Whether a wall plot of ``field`` is drawn with negative values at the top (F221); no field: all of them."""
    return not field or 'pressure' in field.lower()


def followField(tab, field):
    """Set "Negative values at the top" when the user goes from a pressure to another quantity, or back."""
    old = tab._fields.text().split(',')[0].strip()
    if isPressure(old) != isPressure(field):
        tab._negativeUp.setChecked(isPressure(field))


def startWall(tab, bounds):
    """The usual form of a pressure plot along a wing, for a new plot."""
    if bounds is not None:
        tab._normal.setCurrentIndex(tab._normal.findData(spanNormal(bounds)))
    tab._xAxis.setCurrentIndex(max(0, tab._xAxis.findData('xc')))
    tab._negativeUp.setChecked(isPressure(tab._fields.text().split(',')[0].strip()))
