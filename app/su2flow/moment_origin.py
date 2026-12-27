"""The moment origin as one row of X, Y and Z. SU2 keeps one list for each axis, one entry for each monitored boundary."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QLineEdit, QVBoxLayout, QWidget

from .box_captions import BoxGrid
from .box_need import BOX_WIDTH
from .numeric_fields import NumericDraft, components

KEYS = tuple('REF_ORIGIN_MOMENT_'+axis for axis in 'XYZ')


class MomentOrigin(QWidget):
    changed = Signal(str, object)            # key, NumericDraft
    accepted = Signal()

    def __init__(self, session, scope, sources):
        super().__init__()
        marks = session.case.get('MARKER_MONITORING', scope).value or ()
        marks = [str(m) for m in marks if str(m).upper() != 'NONE']
        held = [sources[k].entries if isinstance(sources[k], NumericDraft) else components(sources[k]) for k in KEYS]
        rows = max([len(marks), 1, *map(len, held)])
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        grid = BoxGrid()
        grid.setContentsMargins(0, 0, 0, 0)
        column.addLayout(grid)
        named = rows > 1
        self.held = [len(values) for values in held]
        self.boxes = []
        for r in range(rows):
            where = marks[r] if r < len(marks) else f'Entry {r+1}'
            line = []
            for c, (axis, values) in enumerate(zip('XYZ', held)):
                # one value holds for every monitored boundary (CConfig.cpp 4966-4973), so each row shows it
                box = QLineEdit(values[r] if r < len(values) else values[0] if len(values) == 1 else '',
                                objectName=f'su2_{KEYS[c]}_{r}')
                box.setAccessibleName(f'Moment origin {axis}' + (f', {where}' if named else ''))
                from .box_hints import help_of
                box.setToolTip(f'{box.accessibleName()}\n{help_of(KEYS[c])}\nSU2 name: {KEYS[c]}')
                box.setProperty('su2_help', box.toolTip())
                box.setMinimumWidth(BOX_WIDTH)
                box.textEdited.connect(lambda _, at=c: self.edited(at))
                box.returnPressed.connect(self.accepted.emit)
                line.append(box)
            self.boxes.append(line)
        names = [marks[r] if r < len(marks) else f'Entry {r+1}' for r in range(rows)] if named else ['']
        grid.place([box for line in self.boxes for box in line], [f'{name} {axis}'.strip() for name in names for axis in 'XYZ'])
        if rows > max(len(marks), 1):
            column.addWidget(QLabel(f'The configuration has {rows} entries for {len(marks)} monitored boundaries. '
                                    'All are kept.', objectName='momentExtra', wordWrap=True))

    def draft(self, axis):
        values = [line[axis].text() for line in self.boxes]
        while values and not values[-1].strip():
            values.pop()
        return NumericDraft(tuple(values))

    def complete(self, axis):
        """Every row of an axis. A box that nobody filled holds SU2's default, 0."""
        values = [line[axis].text() for line in self.boxes]
        return NumericDraft(tuple(v if v.strip() or self.held[axis] else '0' for v in values))

    def edited(self, axis):
        draft = self.draft(axis)
        if len(self.boxes) > 1 and draft.entries and not self.held[axis]:
            draft = self.complete(axis)
        self.changed.emit(KEYS[axis], draft)
        if len(self.boxes) < 2 or len(draft.entries) < 2:
            return
        for other in range(3):              # SU2 wants lists of one length for X, Y and Z
            if other != axis and self.held[other] != len(draft.entries):
                self.changed.emit(KEYS[other], self.complete(other))
