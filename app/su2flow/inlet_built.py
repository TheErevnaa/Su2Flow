"""Inlet profiles that the program builds: atmospheric, power law, pipe, channel, swirl and table.

The formulas and the file are in profile_shapes.py. The choice Values from is in inlet_profile.py. SU2 reads one file for
all inlets of a zone, so OK in the window of any inlet of the zone writes a new file. Its name comes from its content: undo
brings back the old name, and the old file is still there. What the user typed stays in a comment line, see given_values.py.
"""
from copy import deepcopy
from pathlib import Path

import numpy as np
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QGridLayout, QLabel, QLineEdit, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from . import profile_shapes as shapes, species_profiles as files
from .boundary_panels import Group
from .box_captions import BoxGrid
from .box_need import BOX_WIDTH
from .field_errors import mark, problem as box_problem
from .inlet_built_state import FILE, MG, MULTIGRID, USE, checks, grids, misfit  # noqa: F401

HIGHEST = (1 << 24)-1


# ---------------------------------------------------------------------- the file
def folder():
    """The folder for the file: that of the project, else the one where the run finds its input files."""
    from su2flow_ui.app import app
    from . import input_folder
    window = app.window
    found = getattr(getattr(window, '_project', None), 'path', None) or (input_folder.folder(window) if window is not None else None)
    if not found:
        raise ValueError('Save the project first. The profile file goes into its folder.')
    return Path(found)


def rows(case, draft, scope, zone, inputs, place):
    """(settings of the undo step, Made). ``draft`` is the case as it will be, ``place`` the folder of the file."""
    made = shapes.make(draft, scope, zone, inputs)
    name = shapes.store(made, place)
    found = [] if case.get(USE, scope).value is True else [(USE, True)]
    if str(case.get(FILE, scope).value) != name:
        found.append((FILE, name))
    if found and grids(case, scope):
        found.append((MG, 0))
    return found, made


def settings(dialog, source):
    """What OK in the window of an inlet writes. The file holds the numbers that the window shows now."""
    from . import boundary_form as form
    from .boundary_choices import real
    session, scope, marker, kind = dialog.session, dialog.scope, dialog.marker, real(dialog.shown)
    group = next((g for g in dialog.groups if isinstance(g, Built)), None)
    case, inputs = session.case, shapes.inputs_of(session.case, scope)
    before = dict(inputs)
    inputs.pop(marker, None)
    if source.built() and group is not None:
        inputs[marker] = group.inputs()
    draft = deepcopy(case, {id(case.table): case.table})
    for other in dialog.groups:
        if other is not group and not other.isHidden():
            for key, value in other.settings():
                draft.unset(key, scope) if value is None else session.write_field(draft, key, value, scope, False)
    values = form.named(kind, dialog.values.values())
    if dialog.type is not None:
        values[dialog.type_field] = dialog.type.currentText()
    optional = {}
    for entry in dialog.optional:
        if not entry['box'].isHidden() and entry['box'].isChecked():
            optional[entry['field']] = form.companion(entry['field'], entry['editor'].values())
        elif not entry['box'].isHidden() and entry['had']:
            optional[entry['field']] = None
    form.write(draft, scope, marker, kind, values, optional)
    zone = dialog.mesh()
    if zone is None:
        if inputs == before and draft.document(scope).to_text() == case.document(scope).to_text():
            return []
        raise ValueError('Load the mesh first. The profile needs the points of the inlet.')
    return rows(case, draft, scope, zone, inputs, folder())[0]


# ---------------------------------------------------------------------- the picture
class Curve(QWidget):
    """The speed to the right, the height or the distance upwards."""

    def __init__(self):
        super().__init__()
        self.setObjectName('su2_profile_curve')
        self.setMinimumHeight(118)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.line = None

    def show_line(self, line):
        self.line = line
        self.setVisible(line is not None)
        if line is not None:
            where, speed = line
            self.setAccessibleName(f'Speed from {speed.min():.4g} to {speed.max():.4g} m/s between {where[0]:.4g} and {where[-1]:.4g} m')
        self.update()

    def paintEvent(self, _event):
        if self.line is None:
            return
        where, speed = self.line
        try:
            from su2flow_ui.view.theming import status_colors
            ink, soft = QColor(status_colors.accent()), QColor(status_colors.muted())
        except ImportError:                 # a form that is built without the shell
            ink, soft = self.palette().highlight().color(), self.palette().placeholderText().color()
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            metrics = painter.fontMetrics()
            low, high = min(float(speed.min()), 0.), max(float(speed.max()), 0.)
            high = high if high > low else low+1
            ends = [f'{where[-1]:.4g} m', f'{where[0]:.4g} m']
            left = max(map(metrics.horizontalAdvance, ends))+8
            box = self.rect().adjusted(left, metrics.height()//2, -8, -metrics.height()-4)
            painter.setPen(QPen(soft, 1))
            painter.drawLine(box.bottomLeft(), box.bottomRight())
            painter.drawLine(box.bottomLeft(), box.topLeft())
            for text, y in zip(ends, (box.top(), box.bottom())):
                painter.drawText(0, y-metrics.height()//2, left-6, metrics.height(), Qt.AlignRight | Qt.AlignVCenter, text)
            end = f'{high:.4g} m/s'
            painter.drawText(box.left(), box.bottom()+3, box.width(), metrics.height(), Qt.AlignLeft | Qt.AlignTop, f'{low:.4g}')
            painter.drawText(box.left(), box.bottom()+3, box.width(), metrics.height(), Qt.AlignRight | Qt.AlignTop, end)
            span = float(where[-1]-where[0]) or 1.
            points = [QPointF(box.left()+(u-low)/(high-low)*box.width(), box.bottom()-(z-where[0])/span*box.height())
                      for z, u in zip(where.tolist(), speed.tolist())]
            painter.setPen(QPen(ink, 2))
            painter.drawPolyline(QPolygonF(points))


# ---------------------------------------------------------------------- the rows of a table
class Table(QWidget):
    """A position and a speed in each row, with add and remove."""

    def __init__(self, changed):
        super().__init__()
        self.changed, self.lines = changed, []
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)
        self.heads = [QLabel(), QLabel('Speed (m/s)')]
        for column, head in enumerate(self.heads):
            self.grid.addWidget(head, 0, column)
        self.add = QPushButton('Add row')
        self.add.clicked.connect(lambda: self.append(focus=True))
        self.load = QPushButton('Read CSV file…')
        self.load.setToolTip('A text file with the position and the speed in the first two columns.')
        self.load.clicked.connect(self.browse)

    def name(self, text):
        self.heads[0].setText(text)
        for line in self.lines:
            line[0].setAccessibleName(text)

    def fill(self, rows):
        for line in self.lines:
            for widget in line:
                self.grid.removeWidget(widget)
                widget.hide()
                widget.deleteLater()
        self.lines = []
        for row in rows or [['', ''], ['', '']]:
            self.append(row)

    def append(self, row=('', ''), focus=False):
        if len(self.lines) >= shapes.ROWS:
            return
        boxes = [QLineEdit(str(text)) for text in row]
        for box, head in zip(boxes, self.heads):
            box.setMinimumWidth(BOX_WIDTH)
            box.setAccessibleName(head.text())
            box.textChanged.connect(self.changed)
        remove = QPushButton('Remove')
        remove.setAutoDefault(False)
        line = [*boxes, remove]
        remove.clicked.connect(lambda: self.remove(line))
        self.lines.append(line)
        self.arrange()
        if focus:
            boxes[0].setFocus()
            self.changed()

    def remove(self, line):
        self.lines.remove(line)
        for widget in line:
            self.grid.removeWidget(widget)
            widget.hide()
            widget.deleteLater()
        self.arrange()
        self.changed()

    def arrange(self):
        """Each row has a free line below it for the message of box_notes."""
        for widget in (self.add, self.load):
            self.grid.removeWidget(widget)
        for i, line in enumerate(self.lines):
            for column, widget in enumerate(line):
                self.grid.addWidget(widget, 2*i+1, column, Qt.AlignTop)
            line[2].setEnabled(len(self.lines) > 2)
        last = 2*len(self.lines)+1
        self.grid.addWidget(self.add, last, 0)
        self.grid.addWidget(self.load, last, 1)
        chain = [box for line in self.lines for box in line]+[self.add, self.load]
        for one, two in zip(chain, chain[1:]):
            QWidget.setTabOrder(one, two)

    def rows(self):
        return [[line[0].text().strip(), line[1].text().strip()] for line in self.lines]

    def boxes(self):
        return [box for line in self.lines for box in line[:2]]

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self.window(), 'Table of an inlet profile', '', 'Tables (*.csv *.txt *.dat);;All files (*)')
        if path:
            self.read(path)

    def read(self, path):
        try:
            if Path(path).stat().st_size > 1_000_000:
                raise ValueError(f'The table takes up to {shapes.ROWS} rows. For more, write a profile file.')
            found = shapes.read_table(Path(path).read_text(encoding='utf-8'))
        except (OSError, UnicodeDecodeError):
            self.changed('The file could not be read as text.')
        except ValueError as exc:
            self.changed(f'{Path(path).name}: {exc}')
        else:
            self.fill(found)
            self.changed()


# ---------------------------------------------------------------------- the window part
class Built(Group):
    """The boxes of a built profile. They show only while Values from is Built profile."""

    def __init__(self, where):
        super().__init__()
        self.setObjectName('su2_built_profile')
        self.where, self.source, self.spot = where, None, None
        self.ndim = where.dimension or getattr(where.mesh(), 'ndime', 3)
        self.model = where.value('KIND_TURB_MODEL') if str(where.value('SOLVER')).endswith('RANS') else 'NONE'
        self.held = shapes.inputs_of(where.case, where.scope).get(where.marker)
        self.quiet = False
        self.covered, self.filled, self.values = [], [], None
        column = QVBoxLayout(self)
        self.body = QWidget()
        self.reason = QLabel(wordWrap=True, objectName='su2_built_refusal')
        column.addWidget(self.reason)
        column.addWidget(self.body)
        self.make()
        self.show_inputs(self.held or {})
        self.follow()

    # ------------------------------------------------------------ boxes
    def choice(self, name, title, entries):
        combo = QComboBox(objectName='su2_built_'+name)
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(10)
        for text, value in entries:
            combo.addItem(text, value)
        combo.setAccessibleName(title)
        self.line(name, title, combo)
        if name != 'terrain':                   # it only fills a box, see take_terrain
            combo.currentIndexChanged.connect(lambda *_: self.edited())
        self.combos[name] = combo
        return combo

    def box(self, name):
        box = QLineEdit(objectName='su2_built_'+name)
        box.setAccessibleName(shapes.label(name, self.ndim))
        box.setMinimumWidth(BOX_WIDTH)
        box.textChanged.connect(lambda *_: self.edited())
        self.fields[name] = box
        return box

    def line(self, name, title, widget):
        label = QLabel(title, wordWrap=True)
        label.setBuddy(widget)
        self.form.addRow(label, widget)
        self.lines[name] = (label, widget)

    def number(self, *names):
        for name in names:
            self.line(name, shapes.label(name, self.ndim), self.box(name))

    def triple(self, name, title, names):
        widget = QWidget()
        grid = BoxGrid(widget)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.place([self.box(n) for n in names], list('XYZ')[:len(names)])
        self.line(name, title, widget)

    def make(self):
        self.form = QFormLayout(self.body)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.combos, self.fields, self.lines = {}, {}, {}
        axes = 'XYZ'[:self.ndim]
        self.choice('shape', 'Shape', [(text, name) for name, text in shapes.SHAPES.items() if name != 'swirl' or self.ndim == 3])
        self.choice('over', 'Position is', [('Height above ground', 'height'), ('Distance from the centre', 'distance')])
        self.choice('given', 'Speed given as', [('Mean speed', 'mean'), ('Flow rate', 'flow')])
        self.number('forward')
        self.choice('turn', 'Rotation given as', [('Rotation speed (rpm)', 'rpm'), ('Swirl speed (m/s)', 'swirl')])
        self.number('rpm', 'swirl', 'speed', 'height')
        # The values are typed into the box below. Their source is named at profile_shapes.TERRAIN.
        self.terrain = self.choice('terrain', 'Terrain', [('Own value', None)]+[(f'{name} ({z0:g} m)', f'{z0:g}') for name, z0 in shapes.TERRAIN])
        self.terrain.activated.connect(self.take_terrain)
        self.number('roughness', 'exponent', 'mean', 'flow', 'n')
        self.choice('up', 'Up is', [(axis, axis) for axis in axes])
        self.number('ground', 'low', 'high')
        self.triple('centre', 'Centre (m)', ('cx', 'cy', 'cz')[:self.ndim])
        self.number('radius')
        self.table = Table(self.edited)
        self.form.addRow(self.table)            # three columns need the whole width
        self.lines['rows'] = None, self.table
        self.choice('direction', 'Direction', [('Normal to the boundary', 'normal'), (', '.join(axes[:-1])+' and '+axes[-1], 'xyz')])
        self.triple('xyz', 'Direction', 'xyz'[:self.ndim])
        self.number('intensity', 'ratio', 'factor')
        self.curve = Curve()
        self.form.addRow(self.curve)
        self.note = QLabel(wordWrap=True, objectName='su2_built_note')
        self.form.addRow(self.note)

    def take_terrain(self, *_):
        value = self.terrain.currentData()
        if value:
            self.fields['roughness'].setText(value)
        else:
            self.fields['roughness'].setFocus()

    # ------------------------------------------------------------ texts
    def show_inputs(self, inputs):
        held = {**shapes.DEFAULTS, 'up': 'Z' if self.ndim == 3 else 'Y', **inputs}
        self.quiet = True
        for name, combo in self.combos.items():
            if name != 'terrain':
                combo.setCurrentIndex(max(0, combo.findData(held.get(name))))
        for name, box in self.fields.items():
            box.setText(str(held.get(name, '')))
        self.table.fill(held.get('rows'))
        self.quiet = False
        self.edited()

    def texts(self):
        """Everything in the boxes, also of the shapes that are not shown."""
        return {**{n: c.currentData() for n, c in self.combos.items() if n != 'terrain'},
                **{n: b.text().strip() for n, b in self.fields.items()}, 'rows': self.table.rows()}

    def inputs(self):
        return shapes.trimmed(self.texts(), self.ndim, self.model)

    def draft(self):
        return self.texts()

    def restore(self, draft):
        self.show_inputs(draft)

    # ------------------------------------------------------------ what is shown
    def event(self, event):
        if event.type() == QEvent.ParentChange and self.source is None:
            source = getattr(self.window(), 'source', None)
            if source is not None:
                self.source = source
                source.changed.connect(self.follow)
                dialog = self.window()
                for combo in (dialog.type, dialog.findChild(QComboBox, 'su2_inlet_type')):
                    if combo is not None:
                        combo.currentIndexChanged.connect(self.follow)
                self.follow()
        return super().event(event)

    def on(self):
        return self.source is not None and self.source.built()

    def follow(self, *_):
        """Show the boxes for Built profile. A switched off group keeps no room, but it still forgets what was remembered."""
        on = self.on()
        said = self.refusal() if on else ''
        self.setTitle('Built profile' if on else '')
        self.body.setVisible(on and not said)
        self.reason.setText(said)
        self.reason.setVisible(bool(said))
        self.setMaximumHeight(HIGHEST if on else 0)
        self.setVisible(on or self.held is not None)
        self.cover(on and not said)
        if on:
            self.edited()

    def refusal(self):
        chosen = self.where.type()
        combo = self.window().findChild(QComboBox, 'su2_inlet_type')
        chosen = chosen or (combo.currentText() if combo is not None else str(self.where.value('INLET_TYPE')))
        return shapes.refusal(self.where.case, self.where.scope, self.where.kind, chosen)

    def cover(self, on):
        """The speed and the direction of the condition do not act with a built profile, so their rows go. The first value acts."""
        from shiboken6 import isValid
        values = getattr(self.window(), 'values', None)
        if values is not self.values and values is not None:
            self.values, self.covered = values, []
            values.changed.connect(self.recover)
        for form, widget in self.covered:
            if isValid(form) and isValid(widget):
                form.setRowVisible(widget, True)
        self.covered = []
        if values is None or not getattr(values, 'fields', None):
            return
        hidden = values.fields[1:]
        for box, text in self.filled if not on else ():
            if isValid(box):
                box.setText(text)
        self.filled = self.filled if on else []
        if on:                              # the record of SU2 needs numbers here, although it does not use them
            hidden = [box for box in hidden if isinstance(box, QLineEdit)]
            bad = [box for box in hidden if box_problem('', box.text(), optional=False)]
            if not bad and len(hidden) > 1 and not any(float(box.text()) for box in hidden[1:]):
                bad = hidden[1:2]           # a direction of 0
            self.filled += [(box, box.text()) for box in bad]
            for box in bad:
                box.setText('1' if box in hidden[:2] else '0')
        if on:
            for form in values.findChildren(QFormLayout):
                for row in range(form.rowCount()):
                    item = form.itemAt(row, QFormLayout.FieldRole) or form.itemAt(row, QFormLayout.SpanningRole)
                    widget = item.widget() if item is not None else None
                    if widget is None or widget is values.fields[0] or widget.isAncestorOf(values.fields[0]) or not form.isRowVisible(widget):
                        continue
                    form.setRowVisible(widget, False)
                    self.covered.append((form, widget))
        for form in values.findChildren(QFormLayout):
            group = form.parentWidget()
            if group is not values and group is not None and form.rowCount():
                group.setVisible(any(form.isRowVisible(row) for row in range(form.rowCount())))

    def recover(self):
        """The boxes of the condition were made again."""
        if self.on() and self.body.isVisibleTo(self) and not self.quiet:
            self.quiet = True
            self.cover(True)
            self.quiet = False

    def shown(self):
        """The names of the rows that this shape has."""
        texts = self.texts()
        shape, boxes = texts['shape'], shapes.boxes(texts, self.ndim, self.model)
        found = {'shape', 'direction', *(n for n in boxes if n not in ('x', 'y', 'z', 'cx', 'cy', 'cz'))}
        found |= {'xyz'} if 'x' in boxes else set()
        found |= {'centre'} if 'cx' in boxes else set()
        found |= {'terrain'} if shape == 'wind' else set()
        found |= {'given'} if shape in ('channel', *shapes.ROUND) else set()
        found |= {'turn'} if shape == 'swirl' else set()
        found |= {'rows', 'over'} if shape == 'table' else set()
        if shape in ('wind', 'power', 'channel') or shape == 'table' and texts['over'] == 'height':
            found.add('up')
        return found

    def edited(self, said=''):
        if self.quiet:
            return
        rows, names = self.shown(), self.lines
        for name, (_, widget) in names.items():
            self.form.setRowVisible(widget, name in rows)
        texts = self.texts()
        names['up'][0].setText('From wall to wall along' if texts['shape'] == 'channel' else 'Up is')
        names['xyz'][0].setText('')
        names['direction'][0].setText('Axis' if texts['shape'] == 'swirl' else 'Direction')
        names['centre'][0].setText('Point on the axis (m)' if texts['shape'] == 'swirl' else 'Centre (m)')
        self.table.name('Height (m)' if texts['over'] == 'height' else 'Distance (m)')
        at = self.terrain.findData(texts['roughness'])
        self.quiet = True
        self.terrain.setCurrentIndex(max(0, at))
        self.quiet = False
        self.tell(said if isinstance(said, str) else '')
        self.changed.emit()

    def tell(self, said=''):
        """The numbers of the mesh in the empty boxes, the picture and one line about the result."""
        if not self.on():
            return
        lines, found = [said] if said else [], None
        try:
            zone = self.where.mesh()
            if zone is None:
                lines.append('Load the mesh to see the profile. It needs the points of the inlet.')
            else:
                if self.spot is None or self.spot.zone is not zone:
                    self.spot = shapes.place(zone, self.where.marker)
                inputs, axis = self.inputs(), self.where.value('AXISYMMETRIC') is True
                try:
                    for name, value in shapes.from_mesh(inputs, self.spot, axis).items():
                        self.fields[name].setPlaceholderText(f'{value:.6g}')
                except shapes.Wrong:
                    pass
                found = shapes.shape(inputs, self.spot, self.model, axis)
        except shapes.Wrong:
            lines.append('The profile appears here when the boxes are filled.')
        except ValueError as exc:
            lines.append(str(exc))
        self.curve.show_line(None if found is None else found.curve)
        if found is not None:
            lines.append(self.result(found))
            lines += found.notes
        lines.append('The file of this profile holds all inlets of this zone. Inlets with typed numbers keep them.')
        if self.source is not None and grids(self.where.case, self.where.scope):
            lines.append(MULTIGRID+' OK switches multigrid off.')
        self.note.setText(' '.join(lines))

    def result(self, found):
        way = ' '.join(f'{v+0.:.4g}' for v in found.direction)
        text = f'{len(found.speed)} points with {found.speed.min():.4g} to {found.speed.max():.4g} m/s, '
        if found.ways is None:
            text += f'direction {way}.'
        else:
            lean = float(np.degrees(np.arccos(np.clip(found.ways@found.direction, -1, 1))).max())
            text += (f'axis {way}. The flow leans up to {lean:.3g} degrees from the axis. The picture shows the swirl speed. '
                     'A positive rotation is clockwise seen along the axis.')
        if found.k is not None and self.model in ('SST', 'SA'):
            text += (f' The turbulence belongs to the wind: k {found.k.max():.4g} m²/s², omega {found.omega.max():.4g} to '
                     f'{found.omega.min():.4g} 1/s.' if self.model == 'SST' else ' The turbulence belongs to the wind.')
        elif self.model == 'SST':
            text += f' The intensity is that of {found.scale:.4g} m/s, the same at every point.'
        if found.k is not None:
            text += ' The wind changes on its way, so check it in the empty domain first.'
        return text

    # ------------------------------------------------------------ OK
    def problem(self, box):
        """What is wrong with one box, or ''."""
        for name, field in self.fields.items():
            if field is box:
                try:
                    shapes.number(name, box.text(), self.ndim)
                except shapes.Wrong as exc:
                    return str(exc)
        return self.fault(box)

    def fault(self, box=None):
        """The first fault of the group as a whole at its box. Without ``box``: (box, text) or None."""
        found = None
        try:
            inputs = self.inputs()
            shapes.numbers(inputs, self.ndim, self.model)
            if inputs['shape'] == 'table':
                shapes.table(inputs['rows'], inputs.get('over'))
            if self.spot is not None:
                shapes.shape(inputs, self.spot, self.model, self.where.value('AXISYMMETRIC') is True)
        except shapes.Wrong as exc:
            place = self.table.lines[exc.at[0]][exc.at[1]] if isinstance(exc.at, tuple) else self.fields.get(exc.at)
            found = place, str(exc)
        except ValueError:
            pass                                # settings() says it
        if box is None:
            return found
        return found[1] if found and found[0] is box else ''

    def wrong(self):
        if not self.on() or self.refusal():
            return []
        inputs = self.inputs()
        boxes = [self.fields[name] for name in shapes.boxes(inputs, self.ndim, self.model)]
        said = [self.problem(box) for box in boxes]
        if inputs['shape'] == 'table':
            boxes, said = [*boxes, *self.table.boxes()], [*said, *self.cells()]
        mark(boxes, said, self.problem)
        return [box for box, text in zip(boxes, said) if text]

    def cells(self):
        """What is wrong with each box of the table."""
        names = [head.text() for head in self.table.heads]
        found = [box_problem(names[i % 2], box.text(), optional=False) for i, box in enumerate(self.table.boxes())]
        return found if any(found) else [self.fault(box) for box in self.table.boxes()]

    def given(self):
        if self.on():
            return [(shapes.TOPIC, self.inputs(), [])]
        return [(shapes.TOPIC, None, [])] if self.held is not None else []


# ---------------------------------------------------------------------- hooks
def groups(where):
    from .inlet_profile import KINDS
    return [Built(where)] if where.kind in KINDS and USE in where.session.active[where.home] else []


# ---------------------------------------------------------------------- API
DESCRIPTIONS = {'boundary.inlet.profile.build':
                'Builds the speed profile of one inlet: atmospheric wind, power law, pipe, channel, swirl or table. Shows the result, and with '
                'write it writes the profile file for all inlets of the zone and uses it. Undo restores the case in one step.'}


def commands(window):
    from . import boundary_form as form
    from .setup_ops import check_marker, check_scope, confirmed, contract, mesh_zones, result, session_of
    from .user_materials import project_root
    NUMBER, TEXT = dict(type='number'), dict(type='string')

    def build(marker, profile=None, write=False, scope='master', confirm=False):
        session = session_of(window)
        check_scope(session, scope)
        check_marker(window, scope, marker)
        zones = mesh_zones(window, scope)
        if len(zones) != 1:
            raise ValueError('Choose the zone of the inlet as scope.')
        case, zone = session.case, zones[0]
        place, held = form.condition(session, scope, marker)
        if (held or {}).get('kind') != 'inlet':
            raise ValueError(f'{marker} is no inlet. Set the condition first.')
        if place != scope:
            raise ValueError('The inlets are set for the whole case. A built profile needs an inlet list in the settings of the zone.')
        inputs, model = shapes.inputs_of(case, scope), case.get('KIND_TURB_MODEL', scope).value
        if profile is None:
            if marker not in inputs:
                raise ValueError(f'{marker} has no built profile yet. Give profile.')
        else:
            inputs[marker] = shapes.checked(profile, zone.ndime, model)
        if write:
            confirmed(confirm)
            changes, made = rows(case, case, scope, zone, inputs, project_root(window))
            form.apply(session, scope, marker, 'inlet', settings=changes, given=[(shapes.TOPIC, inputs[marker], [])])
        else:
            changes, made = [], shapes.make(case, scope, zone, inputs)
        found = made.shapes[marker]
        order = found.position.argsort(kind='stable')
        pick = order[[round(i*(len(order)-1)/20) for i in range(21)]] if len(order) > 21 else order
        columns = [c.name for c in next(i for i in made.items if i.marker == marker).columns]
        data = made.data[marker][pick][:, zone.ndime:]
        return dict(marker=marker, scope=scope, written=bool(write), file=made.opened if not write else files.opened_name(session.case, scope),
                    profile=inputs[marker], summary=shapes.summary(inputs[marker]), nodes=len(order), position=found.along,
                    minimum=float(found.speed.min()), maximum=float(found.speed.max()), direction=[float(v) for v in found.direction],
                    rows=[dict(position=float(found.position[i]), **{n: float(v) for n, v in zip(columns, row)}) for i, row in zip(pick, data)],
                    inlets=[dict(marker=i.marker, built=i.marker in inputs) for i in made.items],
                    changed=[key for key, _ in changes], notes=made.notes)

    described = result('The profile of the inlet at up to 21 of its points, and what the file holds.', marker=TEXT, scope=TEXT,
                       written=dict(type='boolean'), file=TEXT, profile=dict(type='object'), summary=TEXT, nodes=NUMBER, position=TEXT,
                       minimum=NUMBER, maximum=NUMBER, direction=dict(type='array', items=NUMBER),
                       rows=dict(type='array', items=dict(type='object')), inlets=dict(type='array', items=dict(type='object')),
                       changed=dict(type='array', items=TEXT), notes=dict(type='array', items=TEXT))
    return {'boundary.inlet.profile.build': contract(
        build, described, marker=dict(type='string', description='Name of the inlet.'),
        profile=dict(type='object', nullable=True, description=shapes.HELP),
        write=dict(type='boolean', description='False shows the result only. True writes the file and the settings.'),
        scope=dict(type='string', description='Existing configuration scope: master or a zone name.'),
        confirm=dict(type='boolean', required_for_action=True, description='Set true together with write.'))}
