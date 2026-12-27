"""The window Add Series of Optimization > Design Variables: many variables from a few boxes."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QScrollArea,
                               QVBoxLayout, QWidget)

from . import design_series, target_names
from .boundary_names import shown
from .design_variables import rename, schema, unchanged_value, value_label
from .setting_combo import SearchCombo


class SeriesDialog(QDialog):
    def __init__(self, records):
        from .desktop_design import MarkerInputs, side_choices
        super().__init__(records)
        self.host = records
        self.scope = records.scope.currentData()
        self.setWindowTitle('Add Series of Design Variables')
        self.resize(520, 560)
        layout = QVBoxLayout(self)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        self.form = QFormLayout(body)
        self.form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.form.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        self.side = QComboBox()
        for words, side in side_choices('DesignVariable') + [('Both', 'both')]:
            self.side.addItem(words, side)
        self.side.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.side.setMinimumContentsLength(10)
        self.form.addRow('Used for', self.side)
        self.kind = SearchCombo()
        self.kind.setMinimumContentsLength(8)
        self.form.addRow('Kind', self.kind)
        from .page_hints import mesh_markers
        self.markers = MarkerInputs([], records.session.case.table.get('DV_MARKER'),
                                    mesh_markers(records.session, 'master'))
        self.form.addRow('Boundaries', self.markers)
        self.first_row = self.form.rowCount()
        self.boxes, self.rows = {}, []
        self.scale = QLineEdit('1.0')
        self.form.addRow('Scale', self.scale)
        self.value = QLineEdit()
        self.value.setToolTip('The same for every variable. Leave it empty to write no value.')
        self.form.addRow('Value (mesh units)', self.value)
        self.preview = QLabel(wordWrap=True)
        self.preview.setObjectName('design.seriesPreview')
        layout.addWidget(self.preview)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.commit)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.side.currentIndexChanged.connect(self.kinds)
        self.markers.rowsChanged.connect(self.watch_markers)
        self.watch_markers()
        self.kind.editTextChanged.connect(self.parameters)
        for box in (self.scale, self.value):
            box.textChanged.connect(self.read)
        self.kinds()
        self.kind.setEditText('HICKS_HENNE')

    def watch_markers(self):
        for box in self.markers.rows:
            if not box.property('counted'):
                box.setProperty('counted', True)
                box.textChanged.connect(self.read)
        if hasattr(self, 'kind'):
            self.read()

    def kinds(self, *_):
        side = self.side.currentData()
        previous = self.kind.currentText()
        names = design_series.kinds(side)
        self.kind.blockSignals(True)
        self.kind.fill(names, target_names.of('DesignVariable', names), previous)
        self.kind.setEditText(previous)
        self.kind.blockSignals(False)
        self.form.setRowVisible(self.scale, side != 'solver')
        self.form.setRowVisible(self.value, side != 'optimizer')
        self.parameters()

    def _box(self, label, key, text=''):
        box = QLineEdit(text)
        box.setObjectName('series.' + key)
        box.setAccessibleName(label)
        box.textChanged.connect(self.read)
        self.form.insertRow(self.first_row + len(self.rows), label, box)
        self.rows.append(box)
        return box

    def parameters(self, *_):
        held = {name: [b.currentText() if isinstance(b, QComboBox) else b.text() for b in boxes]
                for name, boxes in self.boxes.items()}
        for box in self.rows:
            self.form.removeRow(box)
        self.boxes, self.rows = {}, []
        name = self.kind.currentText().strip()
        side = self.side.currentData()
        self.form.labelForField(self.value).setText(value_label(name))
        written = self.host.session.case.get('DV_VALUE', self.scope).value
        self.value.setPlaceholderText(f'{unchanged_value(name):g}' if written else '')
        if name not in design_series.kinds(side):
            self.read()
            return
        system = self.host.session.case.get('FFD_COORD_SYSTEM', self.scope).value or 'CARTESIAN'
        for part in rename(name, schema('optimizer' if side == 'both' else side, name)['parameters'], system):
            key, label = part['name'], part['label']
            old = held.get(key, ())
            if 'fill' in part:
                continue
            if key == 'surface':
                box = QComboBox()
                for text, data in (('Upper and lower side', 'both'), ('Upper side', 'upper'), ('Lower side', 'lower')):
                    box.addItem(text, data)
                if old:
                    box.setCurrentText(old[0])
                box.currentTextChanged.connect(self.read)
                self.form.insertRow(self.first_row + len(self.rows), 'Side', box)
                self.rows.append(box)
                self.boxes[key] = [box]
                continue
            if key == 'x_loc':
                labels = 'First position (x / chord)', 'Last position (x / chord)', 'Number of positions'
                texts = old or ('0.05', '0.95', '19')
                self.boxes[key] = [self._box(t, f'{key}{i}', texts[i]) for i, t in enumerate(labels)]
                continue
            if key.endswith('_ind'):
                short = label.replace('Control point index ', '')
                labels = f'First {short} (empty for all)', f'Last {short} (empty for all)'
                texts = old or ('', '')
                self.boxes[key] = [self._box(t, f'{key}{i}', texts[i]) for i, t in enumerate(labels)]
                continue
            text = old[0] if old else '' if part['type'] == 'text' else '0'
            if key == 'ffd_tag' and not old:
                tags = self.host.session.design_variables(side if side != 'both' else 'solver', name,
                                                          None, self.scope).get('boxes') or ()
                text = tags[0] if len(tags) == 1 else ''
            self.boxes[key] = [self._box(label, key, text)]
        self.read()

    def values(self):
        result = {}
        for name, boxes in self.boxes.items():
            if name == 'surface':
                result[name] = boxes[0].currentData()
            elif name == 'x_loc':
                result[name] = dict(zip(('first', 'last', 'number'), (b.text().strip() for b in boxes)))
            elif name.endswith('_ind'):
                result[name] = dict(zip(('first', 'last'), (b.text().strip() for b in boxes)))
            else:
                result[name] = boxes[0].text().strip()
        return result

    def plan(self):
        side = self.side.currentData()
        markers = self.markers.values()
        if side != 'solver' and not markers:
            raise ValueError('Enter a boundary under Boundaries.')
        return self.host.session.design_series(
            side, self.kind.currentText().strip(), self.values(), markers,
            self.scale.text().strip() if side != 'solver' else 1.0,
            self.value.text().strip() if side != 'optimizer' else None, self.scope)

    def read(self, *_):
        try:
            self.preview.setText(self.plan()['message'])
        except Exception as exc:                            # the reason stands where the count stands
            self.preview.setText(shown(exc))

    def commit(self):
        try:
            steps = self.plan()['steps']
            self.host.session.apply_plan(steps)
        except Exception as exc:
            self.preview.setText(shown(exc))
            return
        self.host.reload()
        self.accept()
        self.host.changed()
