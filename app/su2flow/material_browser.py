"""The material library beside the material of the case: search, filters and categories, details and a plot. No case is changed here."""
import html

import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from . import material_offers as offers
from .library_names import title as model_title
from .user_materials_transfer import catalog

MINE = 'My library'
COMMON = 'Common materials (constant values)'
EXPAND = 80                                 # open every category when no more entries are left
KEY, GROUP = Qt.UserRole, Qt.UserRole+1
PHASES = ('liquid', 'gas', 'supercritical', 'solid')
GRADES = (('Any quality', None), ('Reference', 'reference'), ('Good or better', 'good'), ('Estimated or better', 'estimated'),
          ('Generic or better', 'generic'))
CONSTANTS = {'molWeight': 'Molar mass (kg/kmol)', 'Tc': 'Critical temperature (K)', 'pc': 'Critical pressure (Pa)',
             'Tb': 'Boiling point (K)', 'Ttriple': 'Triple point temperature (K)', 'ptriple': 'Triple point pressure (Pa)',
             'Tmin': 'Lowest temperature (K)', 'Tmax': 'Highest temperature (K)', 'rho': 'Density (kg/m³)',
             'cp': 'Heat capacity (J/(kg·K))', 'kappa': 'Conductivity (W/(m·K))', 'omega': 'Acentric factor',
             'Vc': 'Critical volume (m³/kmol)', 'Zc': 'Critical compressibility', 'hf298': 'Formation enthalpy at 298 K (J/kg)',
             'emissivity': 'Emissivity', 'E': 'Modulus of elasticity (Pa)', 'nu': 'Poisson ratio', 'alphav': 'Thermal expansion (1/K)',
             'Tmelt': 'Melting temperature (K)', 'pmax': 'Highest pressure (Pa)', 'pmin': 'Lowest pressure (Pa)',
             'rhoc': 'Critical density (kg/m³)', 'kappa_Tref': 'Conductivity given at (K)',
             'TminPsat': 'Lowest saturation temperature (K)', 'xmin': 'Lowest fraction', 'xmax': 'Highest fraction',
             'fractionBasis': 'Composition basis', 'referenceState': 'Reference state', 'thickness': 'Thickness (m)'}
PROPERTIES = {'rho': ('Density', 'kg/m³'), 'cp': ('Heat capacity', 'J/(kg·K)'), 'mu': ('Viscosity', 'Pa·s'),
              'kappa': ('Conductivity', 'W/(m·K)')}
CURVES = {'Density': 'rho', 'Cp': 'cp', 'Viscosity': 'mu', 'Conductivity': 'kappa'}     # names in the reviews


def group_name(item):
    if item.source == 'user':
        return MINE
    return COMMON if item.source == 'classic' else item.group


def number(value):
    if isinstance(value, bool):
        return 'yes' if value else 'no'
    if isinstance(value, float):
        return f'{value:.6g}'
    if isinstance(value, dict):
        return ', '.join(f'{k}: {number(v)}' for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return f'{len(value)} values' if len(value) > 6 else ', '.join(map(number, value))
    return str(value)


def tone(grade):
    return {'reference': 'status.success.text', 'good': 'status.success.text', 'estimated': 'status.warning.text',
            'generic': 'status.warning.text', 'low': 'status.danger.text'}.get(grade or '', 'status.muted.text')


def curves(entry):
    """Curves to plot: (label, {property: (temperatures, values)})."""
    from su2flow_ui.base.material.library.evaluate import model_curves, reference_datasets
    found = []
    for row in reference_datasets(entry):
        fields = {}
        for key in PROPERTIES:
            if key in row.fields:
                values = np.asarray(row.fields[key], float)
                keep = np.isfinite(values) & np.isfinite(row.T)
                if keep.any():
                    fields[key] = np.asarray(row.T)[keep], values[keep]
        if fields:
            found.append((row.label, fields))
    if found:
        return found
    fields = {}
    for key, function in (entry.functions or {}).items():
        name = key.removesuffix('_table')
        points = function.get('values') if isinstance(function, dict) and function.get('form') == 'table' else None
        if name in PROPERTIES and points:
            table = np.asarray(points, float)
            fields[name] = table[:, 0], table[:, 1]
    if fields:
        return [('Library table', fields)]
    for key, model in entry.all_models().items():
        low, high = model.T_range or (250., 400.)
        t = np.linspace(low, high, 80) if high > low else np.linspace(low*.9, low*1.1, 80)
        try:
            values = model_curves(model, t, p=101325., constants=entry.constants)
        except (ValueError, ArithmeticError, KeyError, TypeError):
            continue
        good = {k: (t, np.asarray(v, float)) for k, v in values.items() if k in PROPERTIES and np.isfinite(v).all()}
        if good:
            found.append((model_title(key), good))
    return found


class MaterialBrowser(QWidget):
    """Search, filters and categories. `details` and `plot_page` are placed by the window."""
    currentChanged = Signal(object)          # catalogue row or None
    pointed = Signal()                       # the user picked something on the list, also the same entry again

    def __init__(self, parent=None):
        super().__init__(parent)
        from su2flow_ui.view.theming.live import onThemeChanged
        self.setObjectName('materialBrowser')
        self.current, self.entry = None, None
        self.held = None                     # the chosen entry while the filters hide it
        self.wanted, self.fits, self.data = set(), {}, []
        self.spreads, self.fit_at = {}, None                     # range and error of the fits, and the data they belong to
        self.pools, self.nodes, self.leaves = {}, {}, {}
        self.wait = QTimer(self, singleShot=True, interval=250)
        self.wait.timeout.connect(self.filter)
        self._left()
        self._details()
        self._plot()
        onThemeChanged(self, self._theme)
        self.filter()
        self._show()

    # ---------------------------------------------------------------- parts
    def _left(self):
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 4, 0)
        column.addWidget(QLabel('Select a material from the library', wordWrap=True))
        self.search = QLineEdit(objectName='librarySearch', clearButtonEnabled=True)
        self.search.setPlaceholderText('Search name, formula or CAS number')
        self.search.setAccessibleName('Search the material library')
        self.search.textChanged.connect(lambda *_: self.wait.start())
        column.addWidget(self.search)
        box = QGroupBox('Filters')
        form = QFormLayout(box)
        self.phase, self.grade = QComboBox(objectName='libraryPhaseFilter'), QComboBox(objectName='libraryGradeFilter')
        self.phase.addItem('Any phase', None)
        for phase in PHASES:
            self.phase.addItem(phase.capitalize(), phase)
        for text, grade in GRADES:
            self.grade.addItem(text, grade)
        self.suitable = QCheckBox('Only kinds that this case can use', objectName='librarySuitableFilter')
        form.addRow('Phase', self.phase)
        form.addRow('Quality', self.grade)
        form.addRow(self.suitable)
        for combo in (self.phase, self.grade):
            combo.currentIndexChanged.connect(self.filter)
        self.suitable.toggled.connect(self.filter)
        column.addWidget(box)
        self.tree = QTreeWidget(objectName='libraryTree')
        self.tree.setHeaderLabels(['Material', 'Quality'])
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.setMinimumHeight(150)
        self.tree.itemExpanded.connect(self._fill)
        self.tree.currentItemChanged.connect(lambda node, _: self._chosen(node))
        self.filling = False
        self.tree.itemSelectionChanged.connect(self._point)
        self.tree.itemClicked.connect(self._point)
        self.tree.itemActivated.connect(self._point)
        column.addWidget(self.tree, 1)
        row = QHBoxLayout()
        self.count = QLabel(objectName='libraryCount', wordWrap=True)
        self.manage = QPushButton('Manage My library…', objectName='manageUserLibrary')
        self.manage.setAutoDefault(False)
        self.manage.clicked.connect(self._manage)
        row.addWidget(self.count, 1)
        row.addWidget(self.manage)
        column.addLayout(row)

    def _details(self):
        self.details = QScrollArea(objectName='libraryDetails', widgetResizable=True)
        self.details.setFrameShape(QFrame.NoFrame)
        page = QWidget()
        column = QVBoxLayout(page)
        self.name = QLabel(objectName='libraryTitle', wordWrap=True)
        self.name.setTextFormat(Qt.PlainText)
        self.about = QLabel(wordWrap=True)
        self.about.setTextFormat(Qt.PlainText)
        self.constants = QTableWidget(0, 2, objectName='libraryConstants')
        self.constants.horizontalHeader().hide()
        self.constants.verticalHeader().hide()
        self.constants.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.constants.horizontalHeader().setStretchLastSection(True)
        self.constants.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.constants.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cautions, self.sources = QLabel(wordWrap=True), QLabel(wordWrap=True, openExternalLinks=True)
        self.cautions.setTextFormat(Qt.PlainText)
        self.boxes = []
        self.notice = QLabel(objectName='libraryNotice', wordWrap=True)
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.hide()
        for widget in (self.name, self.notice, self.about):
            widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
            column.addWidget(widget)
        for text, widget in (('Constants', self.constants), ('Cautions', self.cautions), ('Sources', self.sources)):
            box = QGroupBox(text)
            QVBoxLayout(box).addWidget(widget)
            column.addWidget(box)
            self.boxes.append(box)
        column.addStretch()
        self.details.setWidget(page)

    def _plot(self):
        self.plot_page = QWidget(objectName='libraryPlotPage')
        column = QVBoxLayout(self.plot_page)
        form = QHBoxLayout()
        self.state, self.shown = QComboBox(objectName='libraryPlotData'), QComboBox(objectName='libraryPlotProperty')
        for text, combo in (('Library data', self.state), ('Property', self.shown)):
            label = QLabel(text)
            label.setBuddy(combo)
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
            form.addWidget(label)
            form.addWidget(combo, 1)
        column.addLayout(form)
        import pyqtgraph as pg
        self.plot = pg.PlotWidget()
        self.plot.setObjectName('libraryPlot')
        self.legend = self.plot.addLegend(offset=(10, 10))
        self.plot.setLabel('bottom', 'Temperature (K)')
        self.plot.setMinimumHeight(170)
        column.addWidget(self.plot, 1)
        self.whole = QCheckBox('Whole data range', objectName='libraryPlotWhole')
        self.whole.setToolTip('Show all library data instead of the surroundings of the chosen range')
        self.whole.toggled.connect(self.draw)
        self.fit_text = QLabel(objectName='libraryPlotFit', wordWrap=True)
        self.fit_text.setTextFormat(Qt.PlainText)
        self.fit_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        column.addWidget(self.fit_text)
        self.other = QPushButton(objectName='libraryPlotFitChoice')
        self.other.setAutoDefault(False)
        self.other.clicked.connect(lambda *_: self.others[self.shown.currentData()][2]())
        self.others = {}
        below = QHBoxLayout()
        below.addWidget(self.whole)
        below.addStretch(1)
        below.addWidget(self.other)
        column.addLayout(below)
        self.state.currentIndexChanged.connect(self._properties)
        self.shown.currentIndexChanged.connect(self.draw)

    # ---------------------------------------------------------------- tree
    def set_targets(self, targets):
        """Which kinds of entry the case can use. The others stay in the list, in a muted colour."""
        wanted = {t['model'] for t in targets if not t['reason']}
        if wanted != self.wanted:
            self.wanted = wanted
            self.filter()

    def filter(self, *_):
        self.wait.stop()
        library = catalog()
        text = self.search.text().strip()
        items = library.filter(text=text or None, phase=self.phase.currentData(), min_grade=self.grade.currentData())
        if self.suitable.isChecked():
            items = [i for i in items if offers.usable(i, self.wanted)]
        self.pools = {}
        for item in items:
            self.pools.setdefault(group_name(item), []).append(item)
        self.pools.setdefault(MINE, [])
        keep = self.current or self.held
        self.tree.blockSignals(True)
        self.tree.clear()
        self.nodes, self.leaves = {}, {}
        for name, pool in self.pools.items():
            node = QTreeWidgetItem(self.tree, [f'{name} ({len(pool)})', ''])
            node.setData(0, GROUP, name)
            node.setFirstColumnSpanned(True)
            font = node.font(0)
            font.setBold(True)
            node.setFont(0, font)
            if pool:
                node.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
            self.nodes[name] = node
        self.tree.blockSignals(False)
        if text or len(items) <= EXPAND:
            for name, node in self.nodes.items():
                if self.pools[name]:
                    node.setExpanded(True)
        self.count.setText(f'{len(items)} of {len(library)} materials')
        if keep is not None and any(i.key == keep.key for i in items):
            self.held = None
            self.filling = True                  # the list was built again, nobody picked this
            self.select(offers.reference(keep))
            self.filling = False
        elif keep is not None:
            self._chosen(None)
            self.held = keep
            self.count.setText(f'{self.count.text()}. {keep.name} stays chosen, the filter hides it.')

    def _fill(self, node):
        from su2flow_ui.view.theming import status_colors
        name = node.data(0, GROUP)
        if name is None or node.childCount():
            return
        muted = QBrush(QColor(status_colors.muted()))
        rows = []
        for item in self.pools[name]:
            leaf = QTreeWidgetItem([item.name, '' if item.grade == 'unrated' else item.grade or ''])
            leaf.setData(0, KEY, offers.reference(item))
            tip = [item.name, ', '.join(item.phases)]
            if item.T_range:
                tip.append(f'{item.T_range[0]:.6g} to {item.T_range[1]:.6g} K')
            if not offers.usable(item, self.wanted):
                leaf.setForeground(0, muted)
                tip.append('This case cannot use this kind of entry. Select it to see why.')
            leaf.setToolTip(0, '\n'.join(filter(None, tip)))
            leaf.setForeground(1, QBrush(QColor(status_colors.token(tone(item.grade)))))
            self.leaves[leaf.data(0, KEY)] = leaf
            rows.append(leaf)
        node.addChildren(rows)

    def select(self, reference):
        """Show one entry. False when the filters hide it."""
        item = offers.item_of(reference)
        node = self.nodes.get(group_name(item))
        if node is None:
            return False
        self._fill(node)
        leaf = self.leaves.get(reference)
        if leaf is None:
            return False
        node.setExpanded(True)
        self.tree.setCurrentItem(leaf)
        self.tree.scrollToItem(leaf)
        return True

    def _point(self, *_):
        if not self.filling and self.tree.selectedItems():
            self.pointed.emit()

    def clear_choice(self):
        self.held = None
        self.tree.setCurrentItem(None)
        self.tree.clearSelection()
        self._chosen(None)

    def set_notice(self, text):
        """Why the case cannot use the entry, at the top of the details."""
        from su2flow_ui.view.theming import status_colors
        self.notice.setText(text)
        self.notice.setStyleSheet(f'color: {status_colors.warning()};')
        self.notice.setVisible(bool(text))

    def _chosen(self, node):
        reference = node.data(0, KEY) if node is not None else None
        item = offers.item_of(reference) if reference else None
        if item is not None and self.current is not None and item.key == self.current.key and self.entry is not None:
            return
        self.current, self.entry = item, None
        if item is not None:
            self.held = None
        self.fits, self.spreads, self.fit_at = {}, {}, None
        self._show(node.data(0, GROUP) if node is not None else None)
        self.currentChanged.emit(item)

    def _manage(self):
        from su2flow_ui.view.setup.materials.user_library_dialog import UserLibraryDialog
        self.library = UserLibraryDialog.openUserLibraryManager(self)
        self.library.finished.connect(self.refresh)

    def refresh(self, *_):
        catalog().refresh()
        self.filter()

    # ---------------------------------------------------------------- details and plot
    def _show(self, group=None):
        for box in self.boxes:
            box.hide()
        self.details.verticalScrollBar().setValue(0)
        self.data = []
        if self.current is None:
            self.name.setText(group or 'Material library')
            count = len(self.pools.get(group, ())) if group else 0
            self.about.setText(f'{count} materials. Open the category and choose one.' if count else
                               'You have not saved a material yet. Use Save under More imports.' if group == MINE else
                               'Choose a material on the list. The search finds names, formulas and CAS numbers.')
        else:
            self._entry()
        self.state.blockSignals(True)
        self.state.clear()
        self.state.addItems([label for label, _ in self.data])
        self.state.setEnabled(bool(self.data))
        self.state.blockSignals(False)
        self._properties()

    def _entry(self):
        item = self.current
        self.name.setText(item.name)
        try:
            entry = self.entry = catalog().load_entry(item)
        except (OSError, ValueError, KeyError) as exc:
            self.about.setText(f'This entry cannot be read: {exc}')
            return
        bits = [group_name(item), ', '.join(entry.phases), entry.formula_plain, f'CAS {entry.cas}' if entry.cas else '',
                f'Quality: {entry.grade}' if entry.grade not in ('unrated', None) else '']
        self.about.setText('  ·  '.join(b for b in bits if b))
        rows = [(CONSTANTS[k], number(v)) for k, v in entry.constants.items() if k in CONSTANTS and v not in (None, {}, [])]
        self.constants.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                self.constants.setItem(i, j, QTableWidgetItem(text))
        self.constants.resizeRowsToContents()
        self.constants.setFixedHeight(sum(self.constants.rowHeight(i) for i in range(len(rows)))+4)
        cautions = [c.replace('SU2Flow classic value: single', 'Single') for c in entry.cautions]
        from .library_corrections import changed
        note = changed(item.id, ('rho', 'cp', 'mu', 'kappa'))
        if note:
            cautions.insert(0, note)
        self.cautions.setText('\n'.join('• '+c for c in cautions))
        sources = []
        for ref in entry.references:
            link = f' <a href="https://doi.org/{html.escape(ref.doi)}">doi:{html.escape(ref.doi)}</a>' if ref.doi else ''
            sources.append(html.escape(ref.citation.replace('\\url', ''))+link)
        tool = (entry.source_info or {}).get('tool')
        if not sources and tool and item.source == 'shipped':
            sources.append(html.escape(str(tool)))
        self.sources.setText('<br>'.join(dict.fromkeys(sources)))
        for box, on in zip(self.boxes, (rows, cautions, sources)):
            box.setVisible(bool(on))
        try:
            self.data = curves(entry)
        except (OSError, ValueError, KeyError, ArithmeticError) as exc:
            self.about.setText(self.about.text()+f'\nIts curves cannot be read: {exc}')

    def show_state(self, phase, pressure, composition):
        """Plot the library data of the chosen phase and pressure when the entry has them."""
        from su2flow_ui.base.material.library.evaluate import reference_datasets
        if self.entry is None:
            return
        rows = reference_datasets(self.entry)
        self.fit_at = None
        for index, row in enumerate(rows[:self.state.count()] if len(rows) == self.state.count() else ()):
            if (row.phase in (None, phase) and (row.p is None or pressure is None or abs(row.p-pressure) < 1)
                    and (row.fraction is None or composition is None or abs(row.fraction-composition) < 1e-9)):
                self.fit_at = index
                if index != self.state.currentIndex():
                    self.state.setCurrentIndex(index)
                return

    def set_fits(self, fits, spreads=None, others=None):
        """Curves that SU2 will use: {review name: rows of temperature, library value, SU2 value}."""
        self.fits = {CURVES[k]: v for k, v in fits.items() if k in CURVES}
        self.spreads = {CURVES[k]: v for k, v in (spreads or {}).items() if k in CURVES}
        self.others = {CURVES[k]: v for k, v in (others or {}).items() if k in CURVES}      # text, tip and action of a button
        self.draw()

    def show_property(self, name):
        """Choose the property of a fit, at the library data it was made from."""
        if self.fit_at is not None:
            self.state.setCurrentIndex(self.fit_at)
        self.shown.setCurrentIndex(max(0, self.shown.findData(CURVES.get(name))))

    def _properties(self, *_):
        index = self.state.currentIndex()
        fields = self.data[index][1] if 0 <= index < len(self.data) else {}
        old = self.shown.currentData()
        self.shown.blockSignals(True)
        self.shown.clear()
        for key in PROPERTIES:
            if key in fields:
                self.shown.addItem(PROPERTIES[key][0], key)
        self.shown.setCurrentIndex(max(0, self.shown.findData(old)) if self.shown.count() else -1)
        self.shown.setEnabled(bool(self.shown.count()))
        self.shown.blockSignals(False)
        self.draw()

    def draw(self, *_):
        from su2flow_ui.view.theming import chart_style
        self.plot.clear()
        self.fit_text.clear()
        self.whole.hide()
        self.other.hide()
        key, index = self.shown.currentData(), self.state.currentIndex()
        if key is None or not 0 <= index < len(self.data):
            self.plot.setTitle('No curve in the library for this selection' if self.current is not None else None)
            return
        self.plot.setTitle(None)
        name, unit = PROPERTIES[key]
        self.plot.setLabel('left', f'{name} ({unit})')
        t, values = self.data[index][1][key]
        rising = t[-1] == t[0] or values[-1] >= values[0]
        self.legend.anchor((0, 0) if rising else (1, 0), (0, 0) if rising else (1, 0), (10 if rising else -10, 10))    # beside the curve
        color = chart_style.referenceColor()
        self.plot.plot(t, values, pen=color, symbol='o' if len(t) < 60 else None, symbolSize=4, symbolBrush=color, symbolPen=None,
                       name='Library')
        self.plot.enableAutoRange()
        self.legend.setColumnCount(1)
        rows = self.fits.get(key)
        if rows is None or not len(rows):
            return
        if self.fit_at is not None and index != self.fit_at:
            self.fit_text.setText('These are other library data than the values for the case, so no curve is shown.')
            return
        self._fit(np.asarray(rows, float), np.asarray(t, float), np.asarray(values, float), self.spreads.get(key))

    def _fit(self, rows, t, values, fit):
        """The values of SU2 with their range: shaded, with its limits, and what SU2 does outside."""
        import pyqtgraph as pg
        from su2flow_ui.view.theming import chart_style
        if fit is None:
            self.plot.plot(rows[:, 0], rows[:, 2], pen=chart_style.seriesPen(0, 3), name='For the solver: in the chosen range')
            return
        low, high, color = fit['minimum'], fit['maximum'], pg.mkColor(chart_style.seriesColor(0))
        shade = pg.mkColor(color)
        shade.setAlpha(38)
        area = pg.LinearRegionItem((low, high), movable=False, brush=shade, pen=pg.mkPen(color, width=1))
        area.setZValue(-10)
        self.legend.setColumnCount(2)
        self.legend.anchor((.5, 0), (.5, 0), (0, 4))
        self.plot.addItem(area, ignoreBounds=True)
        self.whole.show()
        choice = self.others.get(self.shown.currentData())
        if choice:
            self.other.setText(choice[0])
            self.other.setToolTip(choice[1])
        self.other.setVisible(bool(choice))
        width = max(high-low, 1e-6)
        ends = (t.min(), t.max()) if self.whole.isChecked() else (max(t.min(), low-width), min(t.max(), high+width))
        ends = min(ends[0], low), max(ends[1], high)
        grid = np.linspace(*ends, 241)
        seen = np.interp(grid, t, values)
        inside = np.concatenate([seen, rows[:, 1], rows[:, 2]])
        outer = (np.full_like(grid, fit['value']) if fit['value'] is not None else
                 sum(c*grid**i for i, c in enumerate(fit['coefficients'])) if fit['coefficients'] else None)
        if outer is not None and ends != (low, high):
            pen = pg.mkPen(color, width=2, style=Qt.DashLine)
            for part, name in ((grid <= low, 'Outside the range'), (grid >= high, None)):
                if part.sum() > 1:
                    self.plot.plot(grid[part], outer[part], pen=pen, name=name)
        name = {'constant': 'For the solver: one value', 'polynomial': 'For the solver: polynomial'}.get(fit['kind'], 'For the solver')
        self.plot.plot(rows[:, 0], rows[:, 2], pen=chart_style.seriesPen(0, 3), name=name+' in the range')
        if fit['value'] is not None and low <= fit['temperature'] <= high:
            self.plot.plot([fit['temperature']], [fit['value']], pen=None, symbol='o', symbolSize=11, symbolBrush=color, symbolPen='w',
                           name=f"{fit['value']:.4g} at {fit['temperature']:g} K")
            wide = high-low > .3*(ends[1]-ends[0])                  # otherwise the two notes would cover each other
            for row, side in ((rows[0], 0), (rows[-1], 1)) if wide else ():     # how far SU2 is off at both limits
                off = row[2]/row[1]-1
                if abs(off) >= 1e-5:
                    note = pg.TextItem(f"The solver {abs(100*off):.2g} % {'low' if off < 0 else 'high'}" if abs(off) < .1 else
                                       f"The solver {abs(100*off):.0f} % {'low' if off < 0 else 'high'}", anchor=(side, 1.1 if off < 0 else -.1),
                                       color=chart_style.referenceColor())
                    note.setPos(row[0], row[1])
                    self.plot.addItem(note, ignoreBounds=True)
                    self.plot.plot([row[0]], [row[1]], pen=None, symbol='d', symbolSize=9, symbolBrush=chart_style.referenceColor(), symbolPen=None)
        bottom, top = inside.min(), inside.max()
        room = .2*(top-bottom) or .05*abs(top) or 1.
        self.plot.setXRange(*ends, padding=.02)
        self.plot.setYRange(bottom-room, top+2.2*room, padding=0)       # a fit that runs away outside does not flatten the data
        self.fit_text.setText(fit['text'])
        self.fit_text.setMinimumHeight(max(0, self.fit_text.heightForWidth(self.fit_text.width())) if self.fit_text.width() > 50 else 0)

    def _theme(self, *_):
        from su2flow_ui.view.theming import chart_style, status_colors
        self.name.setStyleSheet(f'font-size: 13pt; font-weight: 600; color: {status_colors.primary()};')
        self.about.setStyleSheet(f'color: {status_colors.muted()};')
        self.cautions.setStyleSheet(f'color: {status_colors.warning()};')
        chart_style.stylePlotWidget(self.plot, gridAlpha=.3)
        for node in self.nodes.values():
            if node.childCount():
                self.filter()
                break
        self.draw()
