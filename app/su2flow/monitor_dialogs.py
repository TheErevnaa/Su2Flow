"""The window of one monitor, in the form of the report windows of the shell: the name on top, the group of the kind with
report type, field and boundaries, and beside it where the values go and the further options."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QGroupBox, QLabel,
                               QLineEdit, QSpinBox, QVBoxLayout)

from . import (desktop_monitors as page, mesh_scale, monitor_kinds as kinds, monitor_options as options,
               monitor_reports as reports, monitor_window as parts, original_results as store)
from .boundary_names import shown
from .component_inputs import Components
from .original_commands_more import recorded
from su2flow_ui.view.widgets.screen_of import screenOf

# Values that SU2 writes to the history of a structure or heat run (CElasticityOutput.cpp 178-190, CHeatOutput.cpp
# 110-111). SU2 writes displacement and temperature at a point only to the result files.
PLAIN = (('VMS', 'Von Mises stress, largest value'), ('REFERENCE_NODE', 'Displacement of the reference node, distance to target'),
         ('TOPOL_COMPLIANCE', 'Structural compliance'), ('AVG_TEMPERATURE', 'Temperature, average on monitored boundaries'),
         ('TOTAL_HEATFLUX', 'Heat flow, total on monitored boundaries'))
ALL, OWN = 'all', 'own'


def combo(items=()):
    box = QComboBox()
    box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(16)
    for text, data in items:
        box.addItem(text, data)
    return box


def _of_zone(chosen, offered):
    """The chosen boundaries that the mesh of the new zone has too."""
    return [name for name in chosen.names() if name in offered['surfaces']]


def visible(form, widget, on):
    """A row of a form with its label."""
    widget.setVisible(on)
    if (label := form.labelForField(widget)) is not None:
        label.setVisible(on)


class MonitorDialog(QDialog):
    """Name, zone, field and place of one monitor. Each value has its own box."""

    def __init__(self, parent, kind, monitor=None):
        super().__init__(parent)
        self.kind, self.monitor, self.fixed = kind, monitor, kind in kinds.KINDS
        title = store.LABELS[kind]
        self.setWindowTitle(('Edit monitor: ' if monitor else 'New monitor: ')+title.lower())
        self.name = self.report = self.field = self.component = self.point = self.markers = self.second = None
        self.center = self.quantity = self.values = self.each = self.amount = self.where = self.direction = None
        self.catalogue = []
        self.filled = False                     # fill() ran once
        whole = QVBoxLayout(self)
        top = QFormLayout()
        self.scope = QComboBox()
        for ident, name in page.zones(kind):
            self.scope.addItem(name, ident)
        if monitor:
            if self.scope.findData(monitor['scope']) < 0:
                self.scope.addItem(dict(page.zones()).get(monitor['scope'], monitor['scope']), monitor['scope'])
            self.scope.setCurrentIndex(self.scope.findData(monitor['scope']))
            self.scope.setEnabled(False)
            self.scope.setToolTip('A monitor stays in its zone. Add a new one for another zone.')
        if not self.fixed:
            self.name = QLineEdit(monitor['id'] if monitor else '')
            self.name.setPlaceholderText(kind+'_1')
            top.addRow('Name', self.name)
        if self.scope.count() > 1:
            top.addRow('Configuration or zone', self.scope)
        whole.addLayout(top)
        self.columns = QGridLayout()
        whole.addLayout(self.columns, 1)
        self.group = QGroupBox(title)
        self.columns.addWidget(self.group, 0, 0, 3, 1)
        self.box = QVBoxLayout(self.group)
        self.form = QFormLayout()
        self.box.addLayout(self.form)
        getattr(self, '_'+kind, self._fixed)()
        side = QGroupBox('Output')
        QVBoxLayout(side).addWidget(self._outputs())
        self.columns.addWidget(side, 0, 1)
        self.columns.addWidget(self._advanced(), 1, 1)
        self.columns.setRowStretch(2, 1)
        self.columns.setColumnStretch(0, 1)
        self.columns.setColumnStretch(1, 1)
        self.groups = (self.group, side, self.advanced)
        self.limits = QLabel(wordWrap=True)
        self.limits.setObjectName('monitor_limits')
        self.limits.setProperty('tone', 'muted')
        whole.addWidget(self.limits)
        self.note = QLabel(wordWrap=True)
        whole.addWidget(self.note)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        whole.addWidget(self.buttons)
        self.resize(720, 420)
        if self.fixed and not monitor:          # one for each zone: begin with a zone that has none
            case = page.document().session.case
            free = [i for i in range(self.scope.count()) if not kinds.state(case, self.scope.itemData(i), kind)]
            self.scope.setCurrentIndex(free[0] if free else 0)
        self.fill()
        self.scope.currentIndexChanged.connect(self.fill)
        for box in (*self.outputs.boxes.values(), *filter(None, [self.each, self.time, self.settle])):
            box.toggled.connect(self.say)
        for box in filter(None, (self.report, self.field, self.quantity if kind == 'force_report' else None, self.amount, self.where)):
            box.currentTextChanged.connect(self.say)
        for one in filter(None, (self.markers, self.second, self.stops)):
            one.changed.connect(self.say)
        if self.values is not None:
            self.values.itemChanged.connect(self.say)

    # ------------------------------------------------------------- the group of the kind
    def _surface(self):
        self.report = combo((about.words, name) for name, about in reports.TYPES.items())
        self.form.addRow('Report type', self.report)
        self._fields()
        self.markers = parts.Chosen('Boundaries')
        self.box.addWidget(self.markers, 1)
        self.second = parts.Chosen('Boundaries to subtract')
        self.box.addWidget(self.second, 1)

    def _point(self):
        self._fields()
        self.place = QGroupBox('Coordinates')
        self.point = Components()
        QVBoxLayout(self.place).addWidget(self.point)
        self.box.addWidget(self.place)
        self.box.addStretch(1)

    def _fields(self):
        self.field = combo()
        self.field.setEditable(True)
        self.field.lineEdit().setPlaceholderText('Choose a field, or type an expression')
        self.field.currentTextChanged.connect(self._components)
        self.form.addRow('Field', self.field)
        self.component = combo()
        self.form.addRow('Component', self.component)

    def _components(self, *_):
        """The components of the chosen field. A scalar and a typed expression have none."""
        held = [f['component'] for f in self.catalogue if f['label'] == self.field.currentText().strip() and f['component']]
        before = self.component.currentText()
        if held != [self.component.itemText(i) for i in range(self.component.count())]:
            self.component.clear()
            self.component.addItems(held)
            self.component.setCurrentIndex(max(0, self.component.findText(before)))
        visible(self.form, self.component, bool(held))

    def expression(self):
        text = self.field.currentText().strip()
        part = self.component.currentText() if self.component is not None else ''
        return next((f['field'] for f in self.catalogue if f['label'] == text and f['component'] in ('', part)), text)

    def _function(self):
        self.quantity = combo()
        self.quantity.setPlaceholderText('Choose to fill the expression')
        self.quantity.activated.connect(lambda i: self.field.setCurrentText(self.quantity.itemData(i)))
        self.form.addRow('Quantity', self.quantity)
        self.field = combo()
        self.field.setEditable(True)
        self.field.lineEdit().setPlaceholderText('Such as 2 × Drag coefficient (choose names from the list)')
        self.form.addRow('Expression', self.field)
        self.box.addStretch(1)

    def _force_report(self):
        self.quantity = combo()
        self.form.addRow('Report', self.quantity)
        self.amount = combo((('Coefficient', 'coefficient'), ('Force or moment', 'force')))
        self.form.addRow('Value', self.amount)
        self.direction = Components()
        self.form.addRow('Direction', self.direction)
        self.where = combo((('All boundaries of the forces', ALL), ('Chosen boundaries', OWN)))
        self.form.addRow('Boundaries', self.where)
        self.markers = parts.Chosen('Chosen boundaries')
        self.box.addWidget(self.markers, 1)

    def _fixed(self):
        self.values = parts.new_list('Report', 150)
        self.box.addWidget(QLabel('Report'))
        self.box.addWidget(self.values, 2)
        if kinds.KINDS[self.kind].markers:
            self.markers = parts.Chosen('Boundaries')
            self.box.addWidget(self.markers, 1)
        if self.kind == 'force':
            self.center = QGroupBox('Moment origin')
            self.center.setCheckable(True)
            self.center.setToolTip('Check the box to set the point the moments are taken about.')
            self.origin = Components('XYZ')
            QVBoxLayout(self.center).addWidget(self.origin)
            self.box.addWidget(self.center)

    # ------------------------------------------------------------- the groups of every kind
    def _outputs(self):
        self.outputs = parts.Outputs()
        return self.outputs

    def _advanced(self):
        self.advanced = QGroupBox('Advanced')
        rows = QVBoxLayout(self.advanced)
        if self.kind in ('force', 'mass_flow', 'heat_flux', *reports.KINDS):
            self.each = QCheckBox('Separate values for each boundary')
            self.each.setObjectName('monitor_each')
            rows.addWidget(self.each)
        self.time = QCheckBox('Also write the time average')
        self.time.setObjectName('monitor_time_average')
        rows.addWidget(self.time)
        self.settle = self.stops = None
        if not self.fixed:
            self.settle = QCheckBox('Stop the run when the value has settled')
            self.settle.setObjectName('monitor_stop')
            rows.addWidget(self.settle)
        form = QFormLayout()
        if self.fixed:
            self.stops = parts.ChosenLine('Stop the run when settled')
            form.addRow('Stop the run when settled', self.stops)
        self.average = QSpinBox()
        self.average.setRange(0, 1000000)
        self.average.setSpecialValueText('None')
        self.average.setToolTip('The chart also shows the average over so many of the last iterations. 0 for none')
        form.addRow('Average in the chart, last iterations', self.average)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        rows.addLayout(form)
        self.when = QLabel(wordWrap=True)
        self.when.setObjectName('monitor_when')
        self.when.setProperty('tone', 'muted')
        rows.addWidget(self.when)
        return self.advanced

    # ------------------------------------------------------------- filling
    def fill(self, *_):
        """Read the case for the chosen zone. A new monitor keeps what the user entered when only the zone changes."""
        scope, held = self.scope.currentData(), self.monitor
        case = page.document().session.case
        if self.fixed and held is None and kinds.state(case, scope, self.kind):
            held = kinds.row(page.document().session, scope, self.kind)
        keep = self.filled and held is None and self.held is None
        self.held = held
        offered = store.choices(page.app.window, self.kind, scope)
        self.listed = reports.monitored(case, scope)
        self.note.setText(shown(held['history_note'] if held else '' if self.kind in kinds.PLAIN else recorded(case, scope)[1]))
        us, flat = mesh_scale.us(case, scope), offered['dimension'] == 2
        if self.component is not None:
            self._fill_field(offered, held)
        elif self.field is not None:
            text = self.field.currentText() or (held['expression'] if held else '')
            self.field.clear()
            self.field.addItems([f for f in offered['fields'] if f.isidentifier()])     # a formula takes plain names only
            self.field.setCurrentText(text)
            self._fill_quantity(case, scope, offered)
        if self.report is not None and held:
            self.report.setCurrentIndex(self.report.findData(held['report_type']))
        if self.amount is not None:
            self._fill_force(held, flat, offered, keep)
        if self.point is not None:
            self.place.setTitle('Coordinates (ft)' if us else 'Mesh coordinates')
            self.point.build('XYZ'[:offered['dimension'] or 3], held['targets'] if held else self.point.texts() if keep else ())
        if self.markers is not None:
            chosen = (kinds.marked(case, scope, kinds.KINDS[self.kind].markers) if self.fixed else
                      (held.get('surface') or held.get('boundaries') or []) if held else
                      _of_zone(self.markers, offered) if keep else [])
            self.markers.offer(offered['surfaces'], chosen)
        if self.second is not None:
            self.second.offer(offered['surfaces'], (held.get('second_surface') or []) if held else
                              _of_zone(self.second, offered) if keep else [])
        if self.values is not None:
            self.can, before = kinds.offered(case, scope, self.kind), parts.ticked(self.values) if keep else ()
            chosen = held['values'] if held else [v.name for v in self.can if v.name in before] or [v.name for v in (self.can if self.kind in ('force', 'rotor') else self.can[:1])]
            parts.tick_list(self.values, [(v.words, v.name) for v in self.can], chosen)
        if self.each is not None:
            apart = self.values is None or any(v.each for v in self.can)
            self.each.setVisible(apart)
            self.each.setChecked(self.kind == 'mass_flow' or bool(held['each_boundary'] if held else
                                                                  keep and self.each.isChecked()))
            self.each.setEnabled(self.kind != 'mass_flow')
            self.each.setToolTip('The solver always writes both, the total and the value of each boundary.' if self.kind == 'mass_flow'
                                 else 'Also give the values of each boundary, beside the total')
        if not keep:
            self.outputs.fill(parts.outputs_of(case, scope, held))
        parts.lock(self.outputs, case, scope, self.kind, held)
        if not keep:
            self.time.setChecked(bool(held and held.get('time_average')))
            self.average.setValue(held.get('average_over', 0) if held else 0)
        if self.settle is None:
            self.stops.offer(self._settling(), held.get('stop', []) if held else None if keep else [])
        elif not keep:
            self.settle.setChecked(bool(held and held.get('stop')))
        if self.center is not None:
            typed = (self.center.isChecked(), self.origin.texts())
            changed = keep and typed != self.center_read
            self._fill_center(case, scope, us)
            self.center_read = (self.center.isChecked(), self.origin.texts())
            if changed and self.center.isEnabled():
                self.center.setChecked(typed[0])
                self.origin.fill(typed[1])
        self.filled = True
        self.say()
        self.before = self.spec(False)
        if page.running():
            self.read_only()

    def _fill_field(self, offered, held):
        """The names of the fields. An expression that has no name stays as it is."""
        text, part = self.field.currentText(), self.component.currentText()
        self.catalogue = list(offered.get('catalogue', ()))
        self.field.clear()
        self.field.addItems(list(dict.fromkeys(f['label'] for f in self.catalogue)))
        if not text:
            raw = held['expression' if self.kind == 'point' else 'field'].strip() if held else 'PRESSURE'
            one = next((f for f in self.catalogue if f['field'] == raw), None)
            text, part = (one['label'], one['component']) if one else (raw if held else '', '')
        self.field.setCurrentText(text)
        self._components()
        if part:
            self.component.setCurrentText(part)

    def _fill_quantity(self, case, scope, offered):
        plain = case.get('SOLVER', scope).value in ('ELASTICITY', 'HEAT_EQUATION')
        self.quantity.clear()
        for name, title in PLAIN if plain else ():
            if name in offered['fields']:
                self.quantity.addItem(title, name)
        self.quantity.setCurrentIndex(-1)
        visible(self.form, self.quantity, self.quantity.count() > 0)

    def _fill_force(self, held, flat, offered, keep=False):
        now = held['quantity'] if held else self.quantity.currentData() or 'drag'
        self.quantity.clear()
        for name, (words, *_) in reports.QUANTITIES.items():
            if not flat or name not in reports.ONLY_3D:
                self.quantity.addItem(words, name)
        self.quantity.setCurrentIndex(max(0, self.quantity.findData(now)))
        size = offered['dimension'] or 3
        typed = self.direction.texts() if keep else []
        self.direction.build('XYZ'[:size], held['direction'] if held and held.get('direction') else
                             [*typed, *[0]*(size-len(typed))][:size] if typed else [1, 0, 0][:size])
        if held:
            self.amount.setCurrentIndex(self.amount.findData(held['amount']))
        own = held['boundaries'] if held else keep and self.where.currentData() == OWN
        self.where.setCurrentIndex(self.where.findData(OWN if own or not self.listed else ALL))

    def _fill_center(self, case, scope, us):
        self.center.setTitle('Moment origin (in)' if us else 'Moment origin')
        values = [case.get(k, scope) for k in store.ORIGIN]
        known = all(v.is_set and v.value for v in values)
        self.center.setChecked(known)
        self.origin.fill([v.value[0] if known else 0 for v in values])
        if known and max(len(v.value) for v in values) > 1:
            self.center.setChecked(False)
            self.center.setEnabled(False)
            self.center.setToolTip('This case has one origin for each boundary. Edit it in Reference Values.')

    def _settling(self):
        """{name: words} of the chosen values that can settle."""
        chosen = parts.ticked(self.values)
        return {v.name: v.words for v in self.can if v.name in chosen and kinds.settles(self.kind, v.name)}

    def read_only(self):
        """The solver runs: the window shows the settings and changes nothing."""
        for one in (*self.groups, self.name, self.scope):
            if one is not None:
                one.setEnabled(False)
        self.buttons.button(QDialogButtonBox.Ok).hide()
        self.buttons.button(QDialogButtonBox.Cancel).setText('Close')
        self.note.setText(page.running())

    # ------------------------------------------------------------- what is possible for the present choice
    def say(self, *_):
        case, scope = page.document().session.case, self.scope.currentData()
        if self.report is not None:
            about = reports.TYPES[self.report.currentData()]
            visible(self.form, self.field, bool(about.field))
            self._components() if about.field else visible(self.form, self.component, False)
            self.second.setVisible(bool(about.second))
            self.each.setVisible(not about.second)
            self.each.setEnabled(len(self.markers.names()) > 1)
        if self.amount is not None:
            self._say_force()
        self._say_options(case, scope)
        values = parts.ticked(self.values) if self.values is not None else ()
        each = self.each is not None and self.each.isChecked()
        self.limits.setText(parts.notes(case, scope, self.kind, self.outputs, values, each,
                                        self.markers.names() if self.markers is not None else ()))
        self.limits.setVisible(bool(self.limits.text()))
        self.note.setVisible(bool(self.note.text()))
        self.fit()

    def _say_force(self):
        what = self.quantity.currentData()
        single = bool(reports.QUANTITIES[what][2]) if what else False
        if not single and self.listed and self.where.currentData() != ALL:
            self.where.setCurrentIndex(self.where.findData(ALL))
        self.where.setEnabled(single and bool(self.listed))
        self.where.setToolTip('' if self.where.isEnabled() else
                              'The solver gives this value only for all boundaries together.' if self.listed else
                              'No boundary is in the list of the forces yet. Choose them here.')
        own = self.where.currentData() == OWN
        self.markers.setVisible(own)
        visible(self.form, self.direction, what == 'direction')
        self.each.setVisible(single)
        self.each.setEnabled(len(self.markers.names() if own else self.listed) > 1)

    def _say_options(self, case, scope):
        own = tuple(self._settling()) if self.fixed else ('x',)
        for name, box in (('time_average', self.time), ('stop', self.settle or self.stops)):
            why = options.refusal(case, scope, name, self.kind, own)
            box.setEnabled(not why)
            box.setToolTip(why or ('The running average of the solver, as a column of its own' if name == 'time_average' else
                                   'The run also ends when the value does not change any more'))
        if self.stops is not None:
            self.stops.offer(self._settling())
        stop = self.stops.names() if self.stops is not None else \
            [self.name.text().strip() or self.name.placeholderText()] if self.settle.isChecked() else []
        self.when.setText(shown(options.words(case, scope, stop)) if stop else '')
        self.when.setVisible(bool(stop))

    def fit(self):
        """High enough for all lines: a layout with texts that wrap does not see to it itself."""
        layout = self.layout()
        layout.activate()
        high = min(layout.totalMinimumHeightForWidth(self.width()), screenOf(self).availableGeometry().height()-80)
        self.setMinimumHeight(high)
        self.resize(self.width(), high)

    def showEvent(self, event):
        super().showEvent(event)
        self.fit()                              # the sizes of the theme are known now

    # ------------------------------------------------------------- storing
    def _written(self, check):
        """The field or expression. A missing one is named as its box is labeled."""
        text = self.expression()
        if check and not text.strip():
            raise ValueError('Enter an expression.' if self.kind == 'function' else 'Choose a field, or type an expression.')
        if check and set(text) & set('{};'):
            raise ValueError('Enter the expression without braces and semicolons.')
        return text

    def spec(self, check=True):
        result = {}

        def numbers(boxes, name):
            try:
                result[name] = boxes.numbers()
            except ValueError:
                if check:
                    raise
        if self.report is not None:
            about = reports.TYPES[self.report.currentData()]
            result['report_type'] = self.report.currentData()
            if about.field:
                result['field'] = self._written(check)
            if about.second:
                result['second_surface'] = self.second.names()
                if check and not result['second_surface']:
                    raise ValueError('Choose at least one boundary to subtract.')
        elif self.field is not None:
            result['field'] = self._written(check)
        if self.point is not None:
            numbers(self.point, 'coordinate')
        if self.amount is not None:
            result.update(quantity=self.quantity.currentData(), amount=self.amount.currentData())
            if result['quantity'] == 'direction':
                numbers(self.direction, 'direction')
                if check and not any(result['direction']):
                    raise ValueError('Enter a direction in which at least one number is not zero.')
        if self.markers is not None:
            all_ = self.where is not None and self.where.currentData() == ALL
            chosen = None if all_ else self.markers.names()
            if check and chosen == []:
                raise ValueError('Choose at least one boundary with Select.')
            result['surface' if self.kind == 'surface' else 'boundaries'] = chosen
        if self.values is not None:
            result['values'] = parts.ticked(self.values)
            if check and not result['values']:
                raise ValueError('Check at least one value under Report.')
        if self.each is not None and not self.each.isHidden():
            result['each_boundary'] = self.each.isChecked() and self.each.isEnabled() or self.kind == 'mass_flow'
        if self.center is not None and self.center.isChecked():
            result['center_of_rotation'] = self.origin.numbers()
        result['time_average'] = self.time.isChecked()
        result['stop'] = self.stops.names() if self.stops is not None else self.settle.isChecked()
        result['average_over'] = self.average.value()
        return {**result, **self.outputs.state()}

    def unchanged(self, spec, name):
        return bool(self.held) and name in (None, self.held['id']) and spec == self.before

    def given(self, spec):
        """What the program has to change. The rest of an existing monitor stays as SU2 reads it now."""
        if self.kind == 'mass_flow':
            spec = {k: v for k, v in spec.items() if k != 'each_boundary'}
        if self.held is None:
            return {k: v for k, v in spec.items() if v or k not in options.OPTIONS}
        keep = ('boundaries',) if self.fixed else tuple(k for k in spec if k not in store.REST)
        found = {k: v for k, v in spec.items() if k in keep or v != self.before.get(k)}
        if self.fixed and 'file' not in found and not self.outputs.boxes['file'].isChecked():
            case, scope = page.document().session.case, self.scope.currentData()
            if not kinds.tokens(self.kind, kinds.own(case, scope, 'HISTORY_OUTPUT')):
                found['file'] = False           # it was not written before either
        elif self.fixed and 'file' not in found:
            found['file'] = True
        return found

    def save(self):
        doc, scope, told, window = page.document(), self.scope.currentData(), '', page.app.window
        try:
            if refused := page.running():
                raise ValueError(refused)
            doc.sync()
            spec = self.spec()
            name = (self.name.text().strip() or None) if self.name is not None else None
            if not self.unchanged(spec, name):
                done = store.write(window, self.kind, scope, self.given(spec), name, self.held['id'] if self.held else None)
                if done['warnings']:
                    window.appendConsole(shown('\n'.join(done['warnings'])+'\n'))
                    told = shown(' '.join(done['warnings']))
        except (ValueError, KeyError) as exc:
            self.note.setText(shown(exc))
            self.note.show()
            self.fit()
            return
        doc.refresh()
        self.accept()
        if hasattr(self.parent(), 'tell'):
            self.parent().tell(told)
