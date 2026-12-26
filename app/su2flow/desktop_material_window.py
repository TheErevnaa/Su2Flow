"""The Material window: the library with search, details and plot beside the material of one SU2 configuration.

"+" opens it at the library, the pencil at the values. SU2 keeps one material per configuration, so adding an entry replaces
the values of that configuration. The window shows both numbers before anything is written.
"""
import math

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QBoxLayout, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QSplitter, QTabWidget, QVBoxLayout, QWidget,
                               QWidgetAction)
from shiboken6 import isValid

from . import fixed_gas, material_groups
from . import material_offers as offers
from .boundary_names import shown
from .desktop_fields import ParameterGroup
from .material_browser import MaterialBrowser
from .value_names import unit_text
from .unit_label import with_unit

LIBRARY, PLOT, VALUES = range(3)
NARROW = 820                                # below this width the library stands above the rest
KEY = 'MaterialWindow'


def number(value, digits=6):
    if isinstance(value, (list, tuple)):
        return ', '.join(number(v, digits) for v in value) or '-'
    return '-' if value is None else f'{value:.{digits}g}'


def percent(error):
    return f'{100*error:.0f}' if error >= .1 else f'{100*error:.2g}'


def _same(one, other):
    one, other = ([v] if not isinstance(v, (list, tuple)) else list(v) for v in (one, other))
    return len(one) == len(other) and all(a is not None and b is not None and math.isclose(a, b, rel_tol=1e-6) for a, b in zip(one, other))


class Number(QDoubleSpinBox):
    """A box that keeps its decimals and shows only those that are used."""
    def textFromValue(self, value):
        text, point = super().textFromValue(value), self.locale().decimalPoint()
        return text.rstrip('0').rstrip(point) if point in text else text


class Tabs(QTabWidget):
    """The pages scroll or shrink. Their wish for height must not push the offer below them out of the window."""
    def hasHeightForWidth(self):
        return False


class Buttons(QWidget):
    """Buttons side by side, one below the other when the line is too narrow."""
    def __init__(self):
        super().__init__()
        self.line = QBoxLayout(QBoxLayout.LeftToRight, self)
        self.line.setContentsMargins(0, 0, 0, 0)
        self.made = []

    def add(self, button):
        self.made.append(button)
        self.line.addWidget(button, 0, Qt.AlignLeft)
        if len(self.made) == 1:
            self.line.addStretch()
        else:
            self.line.insertWidget(len(self.made)-1, button, 0, Qt.AlignLeft)

    def minimumSizeHint(self):
        return QSize(max((b.minimumSizeHint().width() for b in self.made), default=0), super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wide = sum(b.sizeHint().width() for b in self.made)+self.line.spacing()*len(self.made) <= self.width()
        self.line.setDirection(QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom)


class Values(ParameterGroup):
    """The rows of the Materials page, by property, for the zone that the window shows."""
    def __init__(self, page, document):
        super().__init__(page, document, 'materials', 'Values of the material')
        self.wanted = 'master'
        self._toggle.hide()
        self._body.layout().setContentsMargins(0, 0, 0, 0)
        self.setCollapsed(False)

    def footing(self, page):
        super().footing(None)           # its own line, at the end of these rows

    def reload(self, *_):
        unused = self.container and self.container.findChild(QWidget, material_groups.UNUSED)
        folded = not (unused and unused.isExpanded())           # as the user left it
        zones = self.document.session.zones()
        names = {'master': 'Whole case', **zones}
        if self.wanted not in names:
            self.wanted = 'master'
        if self.scope.findText(names[self.wanted]) < 0:         # the rows read the zone from this list, which stays hidden
            self.scope.addItem(names[self.wanted], self.wanted)
        self.scope.setCurrentText(names[self.wanted])
        super().reload()
        self.scope.hide()
        if self.container is None:
            return
        material_groups.arrange(self.container, self.document, self.wanted, folded)
        for button in self.container.findChildren(QPushButton):
            if button.objectName().startswith('su2_import_'):
                button.hide()                                   # the library is in this window
        self.align()
        fixed_gas.lock(self.container, self.document.session.case, self.wanted)

    def align(self):
        """All boxes start at one line, whatever their group is."""
        from .desktop_numeric import NumericEditor
        names = []
        for form in self.container.findChildren(QFormLayout):
            for row in range(form.rowCount()):
                label, field = (form.itemAt(row, role) for role in (QFormLayout.LabelRole, QFormLayout.FieldRole))
                label, field = label and label.widget(), field and (field.widget() or field.layout())
                if not isinstance(label, QLabel) or field is None:
                    continue
                names.append(label)
                found = [field] if isinstance(field, NumericEditor) else field.findChildren(NumericEditor)
                if len(found) == 1 and not found[0].flat:
                    found[0].one_line(label)
        self.names = names
        self.even()

    def even(self):
        names = [n for n in getattr(self, 'names', ()) if isValid(n)]
        if names:
            wish = max(n.fontMetrics().horizontalAdvance(n.text()) for n in names)+8
            for name in names:
                name.setFixedWidth(max(60, min(wish, int(.42*self.width()))))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.even()


class MaterialWindow(QDialog):
    def __init__(self, page, document, scope='master'):
        super().__init__(page)
        self.setObjectName('materialWindow')
        self.setWindowTitle('Material')
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.page, self.document, self.session = page, document, document.session
        self.zone = scope
        self.entry, self.result, self.state = None, None, {}
        self.touched, self.boxes, self.agreed, self.basis = False, {}, (), None
        self.off = set()                                         # groups that the user unticked
        self.models, self.before = {}, None                     # fits chosen instead of a constant, and the range before
        self.timer = QTimer(self, singleShot=True, interval=200)
        self.timer.timeout.connect(self.review)
        self._build()
        self.values.wanted = scope
        document.groups.append(self)
        self.browser.currentChanged.connect(lambda *_: self.choose())
        self.browser.pointed.connect(self._pointed)
        self._zones()
        self.values.reload()
        self.choose()
        from su2flow_ui.view.theming.live import onThemeChanged
        onThemeChanged(self, self.review, runNow=False)         # the colours of the table belong to the theme

    # ---------------------------------------------------------------- parts
    def _build(self):
        column = QVBoxLayout(self)
        self.zones = QComboBox(objectName='materialZone')
        self.zones.setAccessibleName('Configuration or zone')
        self.zone_row = QWidget()
        row = QHBoxLayout(self.zone_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel('Zone'))
        row.addWidget(self.zones, 1)
        self.zones.activated.connect(self._zone_chosen)
        column.addWidget(self.zone_row)
        self.splitter = QSplitter(Qt.Horizontal, objectName='materialSplitter')
        self.splitter.setChildrenCollapsible(False)
        self.browser = MaterialBrowser()
        self.browser.setMinimumWidth(250)
        self.splitter.addWidget(self.browser)
        self.right = QWidget()
        right = QVBoxLayout(self.right)
        right.setContentsMargins(4, 0, 0, 0)
        self.tabs = Tabs(objectName='materialTabs')
        self.tabs.addTab(self.browser.details, 'Details')
        self.tabs.addTab(self.browser.plot_page, 'Plot')
        self.values = Values(self, self.document)
        area = QScrollArea(objectName='materialValues', widgetResizable=True)
        area.setFrameShape(QFrame.NoFrame)
        holder = QWidget()
        inner = QVBoxLayout(holder)
        self.whose = QLabel(objectName='materialWhose', wordWrap=True)
        self.whose.setTextFormat(Qt.PlainText)
        inner.addWidget(self.whose)
        inner.addWidget(self.values)
        inner.addStretch()
        area.setWidget(holder)
        self.tabs.addTab(area, 'Values in the case')
        self.tabs.currentChanged.connect(self._tab_changed)
        right.addWidget(self.tabs, 2)
        self.from_library = QWidget()
        lower = QVBoxLayout(self.from_library)
        lower.setContentsMargins(0, 0, 0, 0)
        lower.addWidget(self._range())
        lower.addWidget(self._offer_box(), 1)
        right.addWidget(self.from_library, 3)
        self.splitter.addWidget(self.right)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([380, 780])
        self.outer = QScrollArea(objectName='materialOuter', widgetResizable=True)     # a low screen scrolls, nothing is cut off
        self.outer.setFrameShape(QFrame.NoFrame)
        self.outer.setWidget(self.splitter)
        column.addWidget(self.outer, 1)
        self.message = QLabel(objectName='materialNote', wordWrap=True)
        self.message.setTextFormat(Qt.PlainText)
        self.message.hide()
        column.addWidget(self.message)
        row = QHBoxLayout()
        self.more = QPushButton('More imports', objectName='materialMore')
        self.more.setToolTip('Single imports with their own range and limit, mixtures, measured data and saving')
        self._menu = QMenu(self)
        self._menu.setToolTipsVisible(True)
        self._menu.aboutToShow.connect(self._offer)
        self.more.setMenu(self._menu)
        self.add = QPushButton('Add to case', objectName='materialAdd')
        self.add.setProperty('primary', True)
        self.add.clicked.connect(self.commit)
        self.shut = QPushButton('Close', objectName='materialClose')
        self.shut.clicked.connect(self.close)
        row.addWidget(self.more)
        row.addStretch(1)
        row.addWidget(self.add)
        row.addWidget(self.shut)
        column.addLayout(row)
        for button in (self.more, self.add, self.shut):
            button.setAutoDefault(False)                        # Enter finishes an entry, it adds nothing
        from su2flow_ui.coredb.project import Project
        Project.instance().solverStatusChanged.connect(self._ready)

    def _range(self):
        box = self.range = QGroupBox('Operating range')
        self.grid = QGridLayout(box)
        self.phase, self.pressure, self.fraction = (QComboBox(objectName=n) for n in ('offerPhase', 'offerPressure', 'offerComposition'))

        def spin(name, suffix, high, decimals=4):
            made = Number(objectName=name)
            made.setDecimals(decimals)
            made.setRange(0, high)
            made.setProperty('unit', suffix)
            made.setKeyboardTracking(False)
            return made
        self.low, self.high = spin('offerMinimum', ' K', 1e6), spin('offerMaximum', ' K', 1e6)
        self.at, self.density = spin('offerTemperature', ' K', 1e6), spin('offerDensity', ' kg/m³', 1e6)
        self.density.setSpecialValueText('Give a value')
        self.humidity, self.absolute = spin('offerHumidity', ' %', 100, 3), spin('offerSavedPressure', ' Pa', 1e10, 1)
        self.fraction_label = QLabel('Composition')
        self.fields = {'phase': (QLabel('Phase'), self.phase), 'pressure': (QLabel('Pressure'), self.pressure),
                       'absolute': (QLabel('Pressure'), self.absolute), 'fraction': (self.fraction_label, self.fraction),
                       'humidity': (QLabel('Relative humidity'), self.humidity), 'low': (QLabel('T min'), self.low),
                       'high': (QLabel('T max'), self.high), 'at': (QLabel('Temperature'), self.at),
                       'density': (QLabel('Density (not in the library)'), self.density)}
        for label, widget in self.fields.values():
            label.setText(with_unit(label.text(), widget.property('unit')))
            label.setBuddy(widget)
            widget.setAccessibleName(label.text())
            widget.setMinimumWidth(110)
        self.at_note = QLabel(wordWrap=True)
        for name, combo in (('phase', self.phase), ('pressure', self.pressure), ('fraction', self.fraction)):
            combo.activated.connect(lambda _, n=name: self._state_chosen(n))
        self.humidity.valueChanged.connect(lambda *_: self.timer.start())
        for box_ in (self.low, self.high):
            box_.valueChanged.connect(self._typed)
        self.at.valueChanged.connect(self._typed)
        for box_ in (self.density, self.absolute):
            box_.valueChanged.connect(lambda *_: self.timer.start())
        self._place(())
        return box

    def _place(self, wanted):
        """Two pairs of label and box in a row. Only the boxes that this entry needs."""
        for label, widget in self.fields.values():
            self.grid.removeWidget(label)
            self.grid.removeWidget(widget)
            label.hide()
            widget.hide()
        self.grid.removeWidget(self.at_note)
        for index, name in enumerate(wanted):
            row, side = divmod(index, 2)
            for step, widget in enumerate(self.fields[name]):
                self.grid.addWidget(widget, row, 2*side+step)
                widget.show()
        self.grid.addWidget(self.at_note, len(wanted), 0, 1, 4)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnStretch(3, 1)
        self.placed = tuple(wanted)

    def _offer_box(self):
        box = self.offer = QGroupBox('Values for the case', objectName='materialOffer')
        column = QVBoxLayout(box)
        self.says = QLabel(wordWrap=True)
        column.addWidget(self.says)
        self.table_area = QScrollArea(objectName='materialOfferTable', widgetResizable=True)
        self.table_area.setFrameShape(QFrame.NoFrame)
        self.table_area.setStyleSheet('#materialOfferTable { background: transparent; }')
        self.table_area.setMinimumHeight(130)
        self.table_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        column.addWidget(self.table_area, 1)
        self.warning = QLabel(objectName='materialQuestions', wordWrap=True)
        self.warning.setTextFormat(Qt.PlainText)
        self.accept_box = QCheckBox('Use these values anyway', objectName='materialAccept')
        self.accept_box.toggled.connect(self._ready)
        column.addWidget(self.warning)
        column.addWidget(self.accept_box)
        self.warning.hide()
        self.accept_box.hide()
        return box

    # ---------------------------------------------------------------- places
    def sizeHint(self):
        room = self.screen().availableSize()
        return QSize(min(1180, room.width()-40), min(820, room.height()-60))

    def minimumSizeHint(self):
        return QSize(560, 420)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wanted = Qt.Vertical if event.size().width() < NARROW else Qt.Horizontal
        if wanted != self.splitter.orientation():
            self.splitter.setOrientation(wanted)
            self.splitter.setSizes([1, 2] if wanted == Qt.Vertical else [380, max(400, event.size().width()-380)])
            self._show_list()
        QTimer.singleShot(0, self, self._tall)

    def _tab_changed(self, index):
        self.right.layout().setStretch(0, 4 if index == PLOT else 2)     # a curve needs more room than a table
        QTimer.singleShot(0, self, self._tall)
        """The rows of the case need the whole height. The library offer belongs to the two other tabs."""
        self.from_library.setVisible(index != VALUES)
        self.add.setVisible(index != VALUES)
        self._show_list()

    def _show_list(self):
        """In a narrow window the list stands above the tabs. The values of the case then need its room."""
        self.browser.setVisible(self.tabs.currentIndex() != VALUES or self.splitter.orientation() == Qt.Horizontal)

    @property
    def revert(self):
        """The document shows this button on every group while edits are pending."""
        return self.values.revert

    def pending_changed(self):
        self._ready()

    # ---------------------------------------------------------------- the case
    def _zones(self):
        from .desktop_material_page import scopes
        found = scopes(self.session)
        if self.zone not in [scope for _, scope in found]:
            self.zone = found[0][1]
        self.zones.clear()
        for name, scope in found:
            self.zones.addItem(name, scope)
        self.zones.setCurrentIndex(self.zones.findData(self.zone))
        self.zone_row.setVisible(len(found) > 1)
        self.setWindowTitle('Material' if len(found) < 2 else 'Material of '+self.zones.currentText())

    def _zone_chosen(self, *_):
        self.show_zone(self.zones.currentData())

    def show_zone(self, scope):
        self.zone = self.values.wanted = scope
        self._zones()
        self.values.reload()
        self.choose(True)

    def reload(self, *_):
        """The SU2 document calls this after each change."""
        if not self.isVisible():
            return
        if self.session is not self.document.session:           # another configuration was opened
            self.session, self.touched = self.document.session, False
            self._zones()
            self.values.wanted = self.zone
            self.choose()
            return
        self._zones()
        self._follow()
        self.review()

    # ---------------------------------------------------------------- choosing an entry
    def choose(self, keep=False):
        """Take over the entry of the list, at the state and range that fit the case best."""
        item = self.browser.current
        self.entry = offers.reference(item) if item is not None else None
        self.off, self.touched, self.state = set(), keep and self.touched, {}
        self.models, self.before = {}, None
        self._block(self.density, 0)
        try:
            self.states = offers.choices(self.entry) if self.entry else []
        except (ValueError, KeyError, OSError):
            self.states = []                                    # the preview gives the reason
        self._start()
        self.review()

    def _pointed(self):
        if self.tabs.currentIndex() == VALUES:
            self.tabs.setCurrentIndex(LIBRARY)                  # the right side shows what was picked, not the case

    def _start(self, **wanted):
        if self.entry is None:
            self._place(())
            self.at_note.clear()
            self.range.hide()
            return
        try:
            self.state = offers.start(self.session, self.entry, self.zone, **wanted)
        except (ValueError, KeyError, OSError):
            self.state = dict(phase=None, pressure=None, composition=None, basis=None, minimum=None, maximum=None, temperature=300.)
        self._show_state()

    def _basis(self):
        """What the starting range depends on: the models that take library values and the temperature of the case."""
        return ([t['model'] for t in offers.targets(self.session, self.zone) if not t['reason']],
                offers.material_units.state(self.session.case, self.zone))

    def _follow(self):
        """The case changed. The range follows its models and temperature. What the user typed or chose stays."""
        if self.entry is None or self.basis == self._basis():
            return
        kept = {k: v for k, v in self.given().items() if k in ('phase', 'pressure', 'composition')}
        self.models, self.before = {}, None                     # the case may have another model now
        try:
            self.state = dict(offers.start(self.session, self.entry, self.zone, **kept), **kept)
        except (ValueError, KeyError, OSError):
            return                                              # the preview gives the reason
        self._show_state()

    def _block(self, box, value):
        box.blockSignals(True)
        box.setValue(value)
        box.blockSignals(False)

    def _options(self, combo, rows, wanted):
        combo.blockSignals(True)
        combo.clear()
        for text, value in rows:
            combo.addItem(text, value)
        combo.setCurrentIndex(next((i for i, (_, value) in enumerate(rows) if value == wanted), -1))
        combo.setEnabled(len(rows) > 1)
        combo.blockSignals(False)

    def _show_state(self):
        s, item = self.state, self.browser.current
        self.basis = self._basis()
        kind = offers.method(item)
        humid = item.id == offers.solution.HUMID
        same = lambda row, *keys: all(row[k] == s[k] for k in keys)
        phases = list(dict.fromkeys(r['phase'] for r in self.states if r['phase']))
        fractions = list(dict.fromkeys(r['composition'] for r in self.states if r['composition'] is not None))
        near = [r for r in self.states if same(r, 'phase') and (humid or same(r, 'composition'))]
        pressures = list(dict.fromkeys(r['pressure'] for r in near if r['pressure'] is not None))
        self._options(self.phase, [(p.capitalize(), p) for p in phases], s['phase'])
        self._options(self.pressure, [(f'{p/1000:g} kPa', p) for p in pressures], s['pressure'])
        self._options(self.fraction, [(f'{x:g}', x) for x in fractions], s['composition'])
        self.fraction_label.setText((s.get('basis') or 'Composition').capitalize())
        wanted = ['phase'] if phases else []
        if kind == 'saved' and s['pressure'] is not None:
            wanted.append('absolute')
            self._block(self.absolute, s['pressure'])
        elif pressures:
            wanted.append('pressure')
        if humid:
            wanted.append('humidity')
            self._block(self.humidity, 100*(s['composition'] or 0))
        elif fractions:
            wanted.append('fraction')
        solid = kind == 'solid'
        models = set(self.basis[0])
        interval = next((r['interval'] for r in self.states if same(r, 'phase', 'pressure') and (humid or same(r, 'composition'))), None)
        if s['minimum'] is not None:
            wanted += ['low', 'high']
            if not self.touched:
                self._block(self.low, s['minimum'])
                self._block(self.high, s['maximum'])
        if (solid and interval) or (kind == 'saved' and models & set(offers.transfer.SOLIDS)):
            wanted.append('at')
            if not self.touched:
                self._block(self.at, s['temperature'])
        if solid and offers.needs_density(self.entry):
            wanted.append('density')
        self._place(wanted)
        if 'at' in wanted or solid:
            text = 'The solver keeps these values at every temperature.' if interval or not solid else \
                   'The library gives one value without a temperature range.'
        else:
            text = f"Taken at {s['temperature']:g} K, the temperature of the case."
        if interval:
            starts, ends = self.basis[1], f'{interval[0]:.5g} to {interval[1]:.5g} K'
            if starts and not interval[0] <= starts <= interval[1]:
                text = f'The case starts at {starts:g} K, outside the library data from {ends}.'
            else:
                text += f' The library has data from {ends}.'
        self.at_note.setText(text)
        self.range.setVisible(bool(wanted))

    def _state_chosen(self, name):
        phase, pressure = self.phase.currentData(), self.pressure.currentData()
        fraction = self.fraction.currentData()                  # a typed range stays until another entry is chosen
        self._start(phase=phase, pressure=pressure if name != 'phase' else None, composition=fraction)
        self.review()

    def _typed(self, *_):
        self.touched = True
        self.timer.start()

    def given(self):
        """What the boxes say now."""
        if self.entry is None:
            return {}
        on, s = self.placed, self.state
        value = lambda name, box, other=None: box.value() if name in on else other
        return dict(phase=s['phase'], pressure=value('absolute', self.absolute, s['pressure']),
                    composition=self.humidity.value()/100 if 'humidity' in on else s['composition'],
                    minimum=value('low', self.low), maximum=value('high', self.high), temperature=value('at', self.at),
                    density=(self.density.value() or None) if 'density' in on else None, models=list(self.models.values()))

    def use(self, group, better=None):
        """Take the polynomial of a group instead of one value, or go back. Nothing is written before Add to case."""
        if better:
            if not self.models:
                self.before = self.low.value(), self.high.value(), self.touched
            self.models[group] = better['model']
            if (better['minimum'], better['maximum']) != (self.low.value(), self.high.value()):
                self._block(self.low, better['minimum'])
                self._block(self.high, better['maximum'])
                self.touched = True
        else:
            self.models.pop(group, None)
            if not self.models and self.before:
                low, high, self.touched = self.before
                self._block(self.low, low)
                self._block(self.high, high)
                self.before = None
        self.review()

    def plot(self, name):
        """Show one property with its range in the Plot tab."""
        self.browser.show_property(name)
        self.tabs.setCurrentIndex(PLOT)

    # ---------------------------------------------------------------- the offer
    def review(self, *_):
        self.timer.stop()
        self.result = None
        try:
            wanted = offers.targets(self.session, self.zone)
            self.browser.set_targets(wanted)
            if self.entry is not None:
                self.result = offers.preview(self.session, self.entry, self.zone, **self.given())
        except (ValueError, ArithmeticError, KeyError, OSError) as exc:
            self._say(shown(exc))
            wanted = []
        else:
            self._say('')
        self._table(self.result['rows'] if self.result else wanted)
        if self.result:
            self.browser.show_state(self.result['state']['phase'], self.result['state']['pressure'], self.result['state']['composition'])
            ready = [row for row in self.result['rows'] if row['ok']]
            self.browser.set_fits({name: rows for row in ready for name, rows in row['curve'].items()},
                                  {fit['name']: fit for row in ready for fit in row['spread']},
                                  {row['spread'][0]['name']: self._other(row) for row in ready if row['spread'] and self._other(row)})
        else:
            self.browser.set_fits({})
        self.browser.set_notice(self._refusal())
        self._whose()
        self._ready()

    def _refusal(self):
        """Why the case can take nothing of this entry, and where it fits."""
        if self.result is None or any(r['ok'] for r in self.result['rows']):
            return ''
        found = list(dict.fromkeys(shown(r['reason']) for r in self.result['rows'] if r['reason']))
        found.append(offers.remedy(self.entry, self.basis[0]))
        return ' '.join(['This case cannot use this entry now.', *filter(None, found)])

    def _whose(self):
        """Whose values the third tab shows, and which of them nobody wrote."""
        from .desktop_material_page import CHOICES, rows
        where = '' if self.zones.count() < 2 and self.zone == 'master' else \
            ', master configuration' if self.zone == 'master' else ', zone '+self.zones.currentText()
        text = f'Values of this case now{where}.'
        if self.entry is not None:
            fields = [f for r in self.result['rows'] if r['ok'] for f in r['fields']] if self.result else []
            same = [f['is_set'] and _same(f['current'], f['value']) for f in fields]
            text += (' The library selection on the left is added.' if same and all(same) else
                     ' The library selection on the left is added in part.' if any(same) else
                     ' The library selection on the left is not added yet.')
        free = [label for key, label, _, is_set in rows(self.session, self.zone)[1] if not is_set and key not in CHOICES]
        text += '\nGrey numbers are defaults. They are not written in the configuration.'
        if free:
            text += ' Defaults in use now: '+', '.join(dict.fromkeys(free))+'.'
        self.whose.setText(text)

    def _table(self, rows):
        body = QWidget(objectName='offerBody')
        body.setStyleSheet('#offerBody { background: transparent; }')       # the group box shows through
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 6, 0)
        grid.setHorizontalSpacing(12)
        self.boxes, at = {}, 0
        entry = self.result is not None

        def put(text, column, span=1, bold=False, muted=False, tip=''):
            from su2flow_ui.view.theming import status_colors
            label = QLabel(text, wordWrap=True)
            label.setTextFormat(Qt.PlainText)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            if bold:
                font = QFont(label.font())
                font.setBold(True)
                label.setFont(font)
            if muted:
                label.setStyleSheet(f'color: {status_colors.muted()};')
            label.setToolTip(tip)
            grid.addWidget(label, at, column, 1, span)
            return label
        if any(r.get('ok') for r in rows) or not entry:
            for column, text in enumerate(('Property', 'Now', 'New', 'Unit') if entry else ('Property', 'Now')):
                put(text, column, muted=True)
            at += 1
        for row in rows:
            if entry:
                box = QCheckBox(row['title'], objectName='offer_'+row['group'])
                box.setEnabled(row['ok'])
                box.setChecked(row['ok'] and row['group'] not in self.off)
                box.setToolTip('\n'.join(row['notes']) or row['reason'])
                box.toggled.connect(lambda on, g=row['group']: self._ticked(g, on))
                self.boxes[row['group']] = box
                grid.addWidget(box, at, 0, 1, 1 if row['reason'] or row['spread'] else 3)
                if row['ok'] and row['spread']:
                    grid.addWidget(self._choices(row), at, 1, 1, 2)
                if row['ok'] and row['errors']:
                    put(f"error {percent(row['error'])} %", 3, muted=True, tip='Largest difference from the library in the range')
            else:
                put(row['title'], 0, bold=True)
            if row['reason']:
                put(shown(row['reason']), 1, 3, muted=True)
            at += 1
            fields = row.get('fields') if entry else self._current(row)
            for field in fields or ():
                key = field['key']
                put('   '+field['label'], 0, tip='SU2 name: '+key)
                put('Default' if field['current'] is None else number(field['current'])+('' if field['is_set'] else ' (default)'), 1, tip='SU2 name: '+key)
                unit = unit_text(field['unit'].split(',')[0])+(' per power of K' if isinstance(field.get('value'), list) else '')
                if entry:
                    put(number(field['value']), 2, bold=True)
                    put(unit, 3, muted=True)
                at += 1
            if entry and row['ok'] and row['spread']:
                for fit in row['spread']:
                    put('   '+fit['short'], 0, 4, muted=True, tip=fit['text']).setObjectName('offerSpread_'+fit['name'])
                    at += 1
        grid.setRowStretch(at, 1)
        for column, stretch in enumerate((3, 3, 3, 2)):
            grid.setColumnStretch(column, stretch)
        self.table_area.setWidget(body)
        name = 'the case' if self.zones.count() < 2 else self.zones.currentText()
        self.says.setText(f'Adding replaces these values of {name}. The solver has one material here. One Undo takes it back.'
                          if any(r.get('ok') for r in rows) else 'Nothing of this entry fits the case now.' if entry else
                          'Choose a material to compare its values with these.')

    def _choices(self, row):
        """Show in plot, and the fit that follows the temperature where one value does not."""
        line = Buttons()
        def button(text, name, tip, run):
            made = QPushButton(text, objectName=name)
            made.setToolTip(tip)
            made.setAutoDefault(False)
            made.clicked.connect(run)
            line.add(made)
        button('Show in plot', 'offerPlot_'+row['group'], 'Library data, the values of the solver and the range in the Plot tab',
               lambda _=False, n=row['spread'][0]['name']: self.plot(n))
        other = self._other(row)
        if other:
            button(other[0], 'offerFit_'+row['group'], *other[1:])
        return line

    def _other(self, row):
        """Text, tooltip and action of the button that changes between one value and a polynomial, or None."""
        if row['better']:
            fit = row['better']
            text = f"Use a polynomial ({offers._percent(fit['error'])} %"
            wider = (fit['minimum'], fit['maximum']) != (self.result['state']['minimum'], self.result['state']['maximum'])
            text += f", {fit['minimum']:g} to {fit['maximum']:g} K)" if wider else ')'
            return (text,
                   f"Take five coefficients that follow the temperature from {fit['minimum']:g} to {fit['maximum']:g} K. "
                   'Add to case writes them with their model',
                   lambda _=False, g=row['group'], f=fit: self.use(g, f))
        elif row['group'] in self.models:
            return ('Use one value', 'Go back to one constant value', lambda _=False, g=row['group']: self.use(g))
        return None

    def _current(self, row):
        if row['reason'] or row['model'] is None:
            return []
        case = self.session.case
        return [dict(key=key, label=offers.LABELS[key], unit='', current=offers.now(case, key, self.zone),
                     is_set=case.is_set(key, self.zone))
                for key in offers._keys(row['model']) if key in offers.LABELS and key in self.session.active[self.zone]]

    def _ticked(self, group, on):
        (self.off.discard if on else self.off.add)(group)
        self._ready()

    def chosen(self):
        return [group for group, box in self.boxes.items() if box.isEnabled() and box.isChecked()]

    def _say(self, text):
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def _ready(self, *_):
        """Whether Add works now, and why not."""
        if not isValid(self.add):
            return
        from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
        from su2flow_ui.view.theming import status_colors
        asked = tuple(offers.questions(self.result, self.chosen())) if self.result else ()
        if asked != self.agreed:                                # another error needs another tick
            self.agreed = asked
            self.accept_box.blockSignals(True)
            self.accept_box.setChecked(False)
            self.accept_box.blockSignals(False)
        self.warning.setText('\n'.join(asked))
        self.warning.setStyleSheet(f'color: {status_colors.warning()};')
        self.warning.setVisible(bool(asked))
        self.accept_box.setVisible(bool(asked))
        self._tall()
        why = ('Choose a material first.' if self.entry is None else
               'Wait for the run to end.' if WorkflowAPIFacade.instance().is_solver_active() else
               'Apply or revert the typed values under Values in the case first.' if self.document.pending else
               'Tick at least one property that this entry can fill.' if not self.chosen() else
               'Tick "Use these values anyway" to accept the error.' if asked and not self.accept_box.isChecked() else '')
        self.add.setEnabled(not why)
        self.add.setToolTip(why or 'Write the ticked values into the configuration')
        if self.document.pending:
            self._say(why)
        elif self.message.text().startswith('Apply or revert'):
            self._say('')

    def _tall(self):
        """Lines that wrap keep their whole height, also when the window is low. The window scrolls then."""
        for label in (self.says, self.warning, self.at_note, self.browser.fit_text):
            width = label.width() if label is self.browser.fit_text else self.says.width()
            label.setMinimumHeight(max(0, label.heightForWidth(width)) if width > 50 and label.text() else 0)
        QTimer.singleShot(0, self, self._room)

    def _room(self):
        for box in (self.offer, self.range):
            inner, frame = box.layout(), box.contentsMargins()
            box.setMinimumHeight(inner.minimumSize().height()+frame.top()+frame.bottom())
        layout = self.right.layout()
        need = layout.minimumSize().height()                    # the labels that wrap have their height by now
        if need != self.right.minimumHeight():
            self.right.setMinimumHeight(need)

    def commit(self):
        if self.timer.isActive():
            self.review()                                       # a number was typed a moment ago
        if not self.add.isEnabled():
            return
        groups = self.chosen()
        try:
            if self.session is not self.document.session:
                raise ValueError('Another configuration was opened. Check the values again.')
            self.document.sync()
            result = offers.apply(self.session, self.entry, groups, self.zone, accept=self.accept_box.isChecked(), confirm=True,
                                  **self.given())
        except (ValueError, ArithmeticError, KeyError, OSError) as exc:
            self._say(shown(exc))
            return
        self.document.refresh()
        text = f"{result['name']} added: {', '.join(r['title'][0].lower()+r['title'][1:] for r in result['rows'])}."
        self._say(text)
        from .save_notice import tell
        tell(text)

    # ---------------------------------------------------------------- other imports
    def _offer(self):
        """Every single import, the fits and the save. What SU2 cannot use now is grey and says why."""
        from su2flow_ui.base.material.case_library import PROPERTY_LABELS
        from . import desktop_material_page as materials
        for part in self._menu.findChildren(QMenu):
            part.deleteLater()
        self._menu.clear()

        def heading(menu, text):                # small text that cannot be clicked, not an entry
            label = QLabel(text)
            label.setContentsMargins(8, 4, 8, 0)
            font = QFont(label.font())
            font.setPointSizeF(max(7.0, font.pointSizeF()*.85))
            label.setFont(font)
            label.setEnabled(False)
            action = QWidgetAction(menu)
            action.setText(text)
            action.setDefaultWidget(label)
            action.setEnabled(False)
            menu.addSeparator()
            menu.addAction(action)
        found = materials.imports(self.session, self.zone)
        heading(self._menu, 'Import from the library')
        for title, ident, run, reason in found:
            if not reason:
                action = self._menu.addAction(title, lambda r=run: self._import(r))
                action.setObjectName('su2_material_'+ident)
        rest = self._menu.addMenu('Not for these models')
        rest.setObjectName('su2_material_refused')
        for title, ident, _, reason in found:
            if reason:
                action = rest.addAction(f"{title.rstrip('…')}: {reason}")
                action.setObjectName('su2_material_'+ident)
                action.setEnabled(False)
        rest.menuAction().setVisible(bool(rest.actions()))
        fits = materials.fits(self.session, self.zone)
        if fits:
            heading(self._menu, 'Fit measured data')
            for prop in fits:
                action = self._menu.addAction(PROPERTY_LABELS[prop][0]+'…', lambda p=prop: self._open(materials.fit, p))
                action.setObjectName('su2_fit_'+prop)
        heading(self._menu, 'Save')
        for phase in materials.phases(self.session, self.zone):
            action = self._menu.addAction('Save to My library…' if phase is None else f'Save to My library as {phase}…',
                                          lambda p=phase: self._open(materials.save, p))
            action.setObjectName('su2_save_material'+('_'+phase if phase else ''))

    def _import(self, run):
        self.dialog = None
        self.values.library = None
        run(self.values)
        self.dialog = self.values.library
        if self.dialog is None:                                 # refused: the reason is on the rows of the case
            self._say(self.values.message.text())

    def _open(self, make, choice):
        try:
            self.dialog = make(self, self.zone, choice)
            self._say('')
            self.dialog.finished.connect(self.browser.refresh)  # a saved material appears under My library
        except ValueError as exc:
            self.dialog = None
            self._say(str(exc))


def open_window(page, scope='master', tab=LIBRARY):
    """Open the window of the Materials page, or bring it to the front."""
    from su2flow_ui.view.widgets.dialog_helper import findOpenEditor, showModelessEditor
    from .desktop_material_page import document
    found = findOpenEditor(page, KEY)
    if found is not None and found.document is not document():
        found.close()
        found = None
    if found is None:
        found = MaterialWindow(page, document(), scope)
        found.tabs.setCurrentIndex(tab)
        showModelessEditor(page, found, KEY, KEY)
    else:
        if tab == VALUES:                                       # the pencil asks for the case, not for a library entry
            found.browser.clear_choice()
            if found.zone != scope:
                found.show_zone(scope)
        found.tabs.setCurrentIndex(tab)
        found.show()
        found.raise_()
        found.activateWindow()
    if tab == LIBRARY:
        found.browser.search.setFocus()
    return found
