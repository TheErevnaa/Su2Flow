"""Named access to the FoamFlow 1.1.7 X, Y and Z boxes of the Plots editor."""
from functools import wraps

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel


def valid(text):
    from su2flow_ui.services.results_api import plots
    return plots._float_value('coordinate', text, [])[0]


class Coordinates:
    """One coordinate row. The base owns its boxes and the hidden carrier field."""
    def __init__(self, original, title, optional=False):
        from su2flow_ui.view.widgets.xyz_boxes import boxesOf
        self.original, self.title, self.optional = original, title, optional
        self.boxes = boxesOf(original)
        if self.boxes is None:
            raise RuntimeError(f'Cannot locate the {title} boxes in the Results editor.')
        self.fields = self.boxes.boxes
        row = self.boxes.layout()
        for i, (axis, box) in enumerate(zip('XYZ', self.fields)):
            box.setAccessibleName(f'{title} {axis} [m]')
            caption = QLabel(axis)
            caption.setBuddy(box)
            row.insertWidget(2 * i, caption)     # stays visible after a value is typed

    def texts(self):
        return [box.text().strip() for box in self.fields]

    def problem(self):
        if self.optional and not any(self.texts()):
            return ''
        for box in self.fields:
            if not valid(box.text()):
                return f'Enter one finite number for {box.accessibleName()}.'
        return ''

    def check(self):
        return not self.problem()


def register(editor, original, title, optional=False):
    if not hasattr(editor, 'su2_coordinates'):
        editor.su2_coordinates = {}
    group = editor.su2_coordinates[original.objectName()] = Coordinates(original, title, optional)
    return group


def install():
    from su2flow_ui.view.results.plots import plots_page as pp
    cls = pp.PlotEditor
    adapt, swap = cls._adaptTabs, cls._swapLine
    if getattr(adapt, 'su2_coordinates', False):
        return
    host = pp.PlotEditorCommandHost
    find, original_control = host._find, host.controlSet

    @wraps(adapt)
    def tabs(editor):
        adapt(editor)
        line, wall = editor.tab('line'), editor.tab('wall')
        for name, label in [('front', 'Front (min)'), ('rear', 'Rear (max)')]:
            index = wall._start.findData(name)
            wall._start.setItemData(index, wall._start.itemText(index), Qt.ToolTipRole)
            wall._start.setItemText(index, editor.tr(label))
        for original, title in ((line._p1, 'Start P1'), (line._p2, 'End P2'),
                                (wall._origin, 'Plane point'), (wall._startPoint, 'Start point')):
            register(editor, original, title, original is wall._startPoint)

    @wraps(swap)
    def swap_line(editor):
        for field in (editor.tab('line')._p1, editor.tab('line')._p2):
            problem = editor.su2_coordinates[field.objectName()].problem()
            if problem:
                editor._status.setText(problem)
                return
        return swap(editor)

    def box(self, name):
        # Scripts written before 1.1.7 address one coordinate as p1.x. The base calls it p1_x.
        row, dot, axis = str(name).rpartition('.')
        if dot and axis in ('x', 'y', 'z') and row in getattr(self.editor, 'su2_coordinates', {}):
            return f'{row}_{axis}'
        return name

    @wraps(find)
    def lookup(self, name, kind=None):
        name = box(self, name)
        group = getattr(self.editor, 'su2_coordinates', {}).get(name)
        if group is None:
            return find(self, name, kind)
        # The carrier is always hidden. Check the kind and state of its first box.
        find(self, group.fields[0].objectName(), kind)
        return group.original

    @wraps(original_control)
    def write(self, control, value, kind=None):
        control = box(self, control)
        groups = getattr(self.editor, 'su2_coordinates', {})
        if control in groups:
            parts = value.split(',') if isinstance(value, str) else value
            if groups[control].optional and value == '':
                return original_control(self, control, value, kind)
            if not isinstance(parts, (tuple, list)) or len(parts) != 3 or not all(valid(str(p)) for p in parts):
                raise pp._plotBad('value', 'malformed', 'Enter three finite XYZ coordinates.')
            value = ','.join(str(p).strip() for p in parts)
        elif any(control == box.objectName() for group in groups.values() for box in group.fields):
            if not valid(str(value)):
                raise pp._plotBad('value', 'malformed', 'Enter one finite coordinate.')
            value = str(value)
        return original_control(self, control, value, kind)

    tabs.su2_coordinates = True
    cls._adaptTabs = tabs
    cls._swapLine = swap_line
    host._find = lookup
    host.controlSet = write
