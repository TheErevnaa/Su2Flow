"""Form for moving one saved user material into the settings of the case. One box per value."""
from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QLabel, QPushButton

from .boundary_names import shown
from . import fluid_models, solid_materials, user_materials_transfer as transfer
from .desktop_fluid_materials import _Transfer, model_box
from .desktop_materials import case_values
from .library_names import title
from .value_names import unit_text
from .unit_label import with_unit

# The first setting of each transfer carries the button.
FIRST = {'INC_DENSITY_INIT': ('CONSTANT_DENSITY', 'BOUSSINESQ'), 'MOLECULAR_WEIGHT': ('INC_IDEAL_GAS', 'INC_IDEAL_GAS_POLY'),
         'GAMMA_VALUE': ('IDEAL_GAS', *transfer.CUBIC), 'MU_CONSTANT': ('CONSTANT_VISCOSITY',), 'MU_REF': ('SUTHERLAND',),
         'MU_POLYCOEFFS': ('POLYNOMIAL_VISCOSITY',), 'THERMAL_CONDUCTIVITY_CONSTANT': ('CONSTANT_CONDUCTIVITY',),
         'KT_POLYCOEFFS': ('POLYNOMIAL_CONDUCTIVITY',), 'PRANDTL_LAM': ('CONSTANT_PRANDTL',), 'MATERIAL_DENSITY': ('SOLID',),
         'ELASTICITY_MODULUS': ('ELASTICITY',), 'MATERIAL_THERMAL_EXPANSION_COEFF': ('THERMAL_EXPANSION',)}
PROPERTIES = ('rho', 'cp', 'cv', 'mu', 'kappa', 'pr', *transfer.MECHANICAL)


def entries():
    current = transfer.catalog()
    current.refresh()
    return sorted(current.filter(source='user'), key=lambda item: item.name.lower())


def add_button(group, form, scope, key):
    """Offer the user library next to a field that it can fill."""
    models = [m for m in transfer.available(group.document.session, scope) if m in FIRST.get(key, ())]
    if not models or not entries():
        return None
    button = QPushButton('Import from My library…')
    button.setObjectName('su2_import_user_'+key)
    button.clicked.connect(lambda: open_import(group, scope, models[0]))
    form.addRow(button)
    return button


def open_import(group, scope, model=None):
    try:
        if group.document.pending:
            raise ValueError('Apply pending edits before opening the material library.')
        group.library = UserImport(group, group.document, scope, model)
        group.library.open()
    except ValueError as exc:
        group.message.setText(shown(exc))
        group.message.show()


class UserImport(_Transfer):
    def __init__(self, parent, document, scope, model=None):
        super().__init__(parent, document, scope, 'My library', ['Setting', 'Value', 'Unit'])
        self.ready = False
        self.saved = {r['model']: r for r in transfer.saved(self.session.case, scope)[0]}
        names = transfer.available(self.session, scope)
        if not names:
            raise ValueError('The current models take no library values.')
        self.model, self.material, self.phase = model_box(), QComboBox(), QComboBox()
        self.model.addItems(names)
        self.model.setCurrentText(model or names[0])
        for item in entries():
            self.material.addItem(f'{item.name} · {item.id}', item.id)
        self.form.addRow('Model', self.model)
        self.form.addRow('Material', self.material)
        self.form.addRow('Phase', self.phase)
        self.sources = {}
        for prop in PROPERTIES:
            box = self.sources[prop] = QComboBox()
            self.form.addRow(transfer.NAMES[prop]+' source', box)
            box.currentIndexChanged.connect(self.review)
        self.pressure = QDoubleSpinBox()
        self.pressure.setDecimals(1)
        self.pressure.setRange(0, 1e10)
        self.pressure.setSpecialValueText('As saved')
        self.form.addRow(with_unit('Pressure', 'Pa'), self.pressure)
        state = fluid_models._state(self.session.case, scope) or 300.
        self.matched = QLabel(f'{state:g} K, from the case')
        self.temperature = QDoubleSpinBox()
        self.temperature.setDecimals(4)
        self.temperature.setRange(0, 1e6)
        self.temperature.setValue(state)
        self.state = state
        self.form.addRow('Matched at', self.matched)
        self.form.addRow(with_unit('Solid temperature', 'K'), self.temperature)
        self.limits(state*.98, state*1.02, .02)
        self.unknown = QCheckBox('Accept data saved without a temperature range')
        self.form.addRow(self.unknown)
        self.apply.setText('Apply values')
        self.finish()
        self.model.currentTextChanged.connect(self.choose)
        self.material.currentIndexChanged.connect(self.choose)
        self.phase.currentIndexChanged.connect(self.choose_phase)
        self.pressure.valueChanged.connect(self.review)
        self.temperature.valueChanged.connect(self.review)
        self.unknown.toggled.connect(self.review)
        self.reopen()

    def reopen(self):
        """Show the last transfer of this property again."""
        old = self.saved.get(self.model.currentText())
        at = self.material.findData(old['material']) if old else -1
        if at >= 0:
            self.material.setCurrentIndex(at)
        self.choose()
        if at >= 0:
            self.ready = False
            self.phase.setCurrentText(old['phase'])
            for prop, key in old['sources'].items():
                self.sources[prop].setCurrentIndex(self.sources[prop].findData(key))
            for box, value in ((self.low, old['minimum']), (self.high, old['maximum']), (self.tolerance, 100*old['tolerance']),
                               (self.temperature, old['temperature']), (self.pressure, old['pressure'] or 0)):
                box.setValue(value)
            self.unknown.setChecked(old['unknown_range'])
            self.ready = True
            self.review()

    def choose(self, *_):
        self.ready = False
        self.reason, self.options = 'Choose a material from your library.', []
        model, solid = self.model.currentText(), self.model.currentText() in transfer.SOLIDS
        self.form.setRowVisible(self.matched, not solid)
        self.form.setRowVisible(self.temperature, solid)
        if self.material.currentData():
            try:
                rows = transfer.options(self.material.currentData(), model)['options']
                self.options = [r for r in rows if r['usable']]
                self.reason = ' '.join(dict.fromkeys(r['reason'] for r in rows if r['reason'])) or 'The material states no phase.'
            except ValueError as exc:
                self.reason = str(exc)
        self.phase.blockSignals(True)
        self.phase.clear()
        self.phase.addItems([r['phase'] for r in self.options])
        self.phase.blockSignals(False)
        self.choose_phase()

    def choose_phase(self, *_):
        self.ready = False
        row = self.options[self.phase.currentIndex()] if self.options and self.phase.currentIndex() >= 0 else dict(sources={})
        for prop, box in self.sources.items():
            box.clear()
            for item in row['sources'].get(prop, ()):
                span = f" · {item['interval'][0]:g}–{item['interval'][1]:g} K" if item['interval'] else ' · no stored range'
                if isinstance(item['pressure'], str):
                    span += f" · {item['pressure']}"
                box.addItem(title(item['key'])+span, item['key'])
            self.form.setRowVisible(box, box.count() > 0)
        self.ready = True
        self.review()

    def review(self, *_):
        if self.ready:
            super().review()

    def arguments(self):
        if not self.options:
            raise ValueError(self.reason)
        return dict(material=self.material.currentData(), model=self.model.currentText(), minimum=self.low.value(), maximum=self.high.value(),
                    phase=self.phase.currentText(), pressure=self.pressure.value() or None,
                    sources={p: b.currentData() for p, b in self.sources.items() if b.count()}, unknown_range=self.unknown.isChecked())

    def calculate(self):
        solid = self.model.currentText() in transfer.SOLIDS
        if self.model.currentText() in transfer.STRUCTURAL and solid_materials.several(self.session.case, self.scope):
            raise ValueError(solid_materials.several(self.session.case, self.scope))
        return transfer.preview(**self.arguments(), temperature=self.temperature.value() if solid else self.state)

    def show_result(self):
        rows = []
        for key, value, unit in case_values(self.original, self.scope, [(f['key'], f['value'], f['unit']) for f in self.result['fields']]):
            field = dict(key=key, value=value, unit=unit)
            values = value if isinstance(value, list) else [value]
            for i, value in enumerate(values):
                power = len(values) > 1
                rows.append((field['key']+(f' · power {i}' if power else ''), f'{value:.9g}',
                             unit_text(field['unit'].split(',')[0]+(('/K' if i==1 else f'/K^{i}') if power and i else ''))))
        if self.model.currentText() == 'THERMAL_EXPANSION':
            kept = self.session.case.get('MATERIAL_REFERENCE_TEMPERATURE', self.scope).value
            rows.append(('MATERIAL_REFERENCE_TEMPERATURE · not changed', f'{float(kept):.9g}', 'K'))
        rows += [(name+' error', f"{100*e['error']:.3g} at {e['worst']:.5g} K", '%') for name, e in self.result['errors'].items()]
        self.fill(rows)

    def write(self):
        solid = self.model.currentText() in transfer.SOLIDS
        try:
            transfer.apply(self.session, **self.arguments(), tolerance=self.tolerance.value()/100, scope=self.scope,
                           temperature=self.temperature.value() if solid else None, confirm=True, sha256=self.result['sha256'],
                           accept=self.anyway.isChecked())
        except transfer.Changed as exc:
            self.review()
            raise ValueError(f'{exc} The table shows the values of now.\n{self.note.text()}') from exc
