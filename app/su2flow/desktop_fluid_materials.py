"""Library dialogs for single-fluid constants and species mixtures."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView,QComboBox,QDialog,QDialogButtonBox,QDoubleSpinBox,QFormLayout,
    QGridLayout,QHeaderView,QLabel,QLineEdit,QScrollArea,QTableWidget,QTableWidgetItem,QVBoxLayout,QWidget)
from .boundary_names import shown
from . import fluid_models,mixture_properties,solution_properties
from .desktop_materials import _no_default,accept_box,agreed,case_values
from .material_search import hint,searchable
from .value_names import unit_text
from .unit_label import with_unit

def model_box():
    """The SU2 model of a transfer, with its plain name."""
    from .plain_names import of
    from .setting_combo import SettingCombo
    names=dict(of('FLUID_MODEL','INC_DENSITY_MODEL','VISCOSITY_MODEL','CONDUCTIVITY_MODEL'),SOLID='Solid heat conduction',
               ELASTICITY='Elasticity',THERMAL_EXPANSION='Thermal expansion',BOUSSINESQ='Boussinesq density')
    return SettingCombo('',names)


TITLES={'IDEAL_GAS':'ideal gas','VW_GAS':'Van der Waals gas','PR_GAS':'Peng-Robinson gas',
        'INC_IDEAL_GAS':'incompressible ideal gas','BOUSSINESQ':'Boussinesq fluid','CONSTANT_PRANDTL':'laminar Prandtl number'}


def choice(rows):
    box=QComboBox()
    box.setEditable(True)
    box.setInsertPolicy(QComboBox.NoInsert)
    searchable(box)
    texts=[f"{row['name']} · {row['phase']} · {row['pressure']/1000:g} kPa" for row in rows]
    for row,text in zip(rows,texts):
        box.addItem(text if texts.count(text)==1 else f"{text} · {row['material']}",
                    (row['material'],row['phase'],row['pressure']))
    return box


def chosen(box):
    index=box.currentIndex()
    if index<0 or box.itemText(index)!=box.currentText():
        index=box.findText(box.currentText(),Qt.MatchFixedString)
    if index<0:
        raise ValueError(hint(box,'Choose a fluid from the library list.'))
    return tuple(box.itemData(index))


def select(box,wanted):
    box.setCurrentIndex(next((i for i in range(box.count()) if tuple(box.itemData(i))==wanted),0))


class _Transfer(QDialog):
    """Shared interval, tolerance and apply behaviour."""
    def __init__(self,parent,document,scope,title,columns):
        super().__init__(parent)
        self.setWindowTitle('Material library · '+title)
        self.resize(680,600)
        self.doc,self.scope,self.session=document,scope,document.session
        self.original=self.session.case
        self.result=None
        self.column=QVBoxLayout(self)
        self.form=QFormLayout()
        self.low,self.high,self.tolerance=(QDoubleSpinBox() for _ in range(3))
        self.table=QTableWidget(0,len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.note=QLabel(wordWrap=True)
        self.note.setTextFormat(Qt.PlainText)
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        accept_box(self)
        self.buttons=QDialogButtonBox(QDialogButtonBox.Apply|QDialogButtonBox.Cancel)
        _no_default(self.buttons)
        self.apply=self.buttons.button(QDialogButtonBox.Apply)
        self.apply.clicked.connect(self.commit)
        self.buttons.rejected.connect(self.reject)

    def limits(self,low,high,tolerance):
        for box,label,value in ((self.low,'Minimum temperature',low),(self.high,'Maximum temperature',high),
                                (self.tolerance,'Maximum error',100*tolerance)):
            box.setDecimals(4)
            box.setRange(0,99.9999 if box is self.tolerance else 1e6)
            box.setValue(value)
            self.form.addRow(with_unit(label,'%' if box is self.tolerance else 'K'),box)
            box.valueChanged.connect(self.review)

    def finish(self):
        self.column.addLayout(self.form)
        for widget in (self.table,self.note,self.anyway,self.buttons):
            self.column.addWidget(widget)

    def fill(self,rows):
        self.table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,text in enumerate(row):
                self.table.setItem(i,j,QTableWidgetItem(text))

    def review(self,*_):
        self.result=None
        self.apply.setEnabled(False)
        self.table.setRowCount(0)
        try:
            self.result=self.calculate()
        except (ValueError,ArithmeticError) as exc:
            self.anyway.hide()
            self.note.setText(shown(exc))
            return
        self.show_result()
        error,allowed=self.result['max_error'],self.tolerance.value()/100
        notes=[f'Largest error {100*error:.3g}% against the library.',*self.result['notes']]
        if error>allowed:
            notes.insert(0,f'This is above the selected {100*allowed:g}% limit. Change the interval, or accept the error.')
        self.note.setText('\n'.join(notes))
        self.apply.setEnabled(agreed(self,error,error>allowed))

    def commit(self):
        try:
            if self.session is not self.doc.session or self.session.case is not self.original or self.doc.pending:
                raise ValueError('The configuration changed. Reopen the material library.')
            self.write()
        except (ValueError,ArithmeticError) as exc:
            self.note.setText(shown(exc))
            return
        self.doc.refresh()
        self.accept()


class FluidImport(_Transfer):
    def __init__(self,parent,document,scope,model):
        super().__init__(parent,document,scope,TITLES[model],['Setting','Value','Unit'])
        self.model=model
        old=next((r for r in fluid_models.saved(self.session.case,scope)[0] if r['model']==model),None)
        self.temperature=fluid_models._state(self.session.case,scope) or 300.
        self.fluid=choice(fluid_models.catalogue('',model))
        select(self.fluid,(old['material'],old['phase'],old['pressure']) if old else ('Air','gas',101325))
        self.form.addRow('Fluid and pressure',self.fluid)
        self.form.addRow('Matched at',QLabel(f'{self.temperature:g} K, from the case'))
        self.limits(old['minimum'] if old else self.temperature*.95,old['maximum'] if old else self.temperature*1.05,
                    old['tolerance'] if old else .02)
        self.apply.setText('Apply constants')
        self.finish()
        self.fluid.currentTextChanged.connect(self.review)
        self.review()

    def calculate(self):
        return fluid_models.preview(*chosen(self.fluid),self.model,self.low.value(),self.high.value(),self.temperature)

    def show_result(self):
        rows=[(key,f'{value:.9g}',unit) for key,value,unit in case_values(self.original,self.scope,[(f['key'],f['value'],f['unit']) for f in self.result['fields']])]
        rows+=[(name+' error',f"{100*e['error']:.3g} at {e['worst']:.5g} K",'%') for name,e in self.result['errors'].items()]
        self.fill(rows)

    def write(self):
        fluid_models.apply(self.session,*chosen(self.fluid),self.model,self.low.value(),self.high.value(),
                           self.tolerance.value()/100,self.scope,True,self.anyway.isChecked())


class MixtureImport(_Transfer):
    """One row per species. User-supplied numbers have their own box."""
    def __init__(self,parent,document,scope):
        super().__init__(parent,document,scope,'mixture species',['Species','Setting','Value','Unit'])
        case=self.session.case
        self.need=mixture_properties.setup(case,scope)
        old=mixture_properties.saved(case,scope)[0]
        catalogue=fluid_models.catalogue('','INC_IDEAL_GAS')
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        panel=QWidget()
        scroll.setWidget(panel)
        grid=QGridLayout(panel)
        grid.setColumnStretch(1,1)
        extra=[(self.need['turbulent_prandtl'],'turbulent_prandtl','Turbulent Prandtl number'),(self.need['lewis'],'lewis','Lewis number')]
        extra=[(key,label) for wanted,key,label in extra if wanted]
        for j,text in enumerate(['Species','Fluid and pressure',*(label for _,label in extra)]):
            grid.addWidget(QLabel(text,wordWrap=True),0,j)
        self.fluids=[]
        self.numbers={key:[] for key,_ in extra}
        count=self.need['species']
        for i in range(count):
            name=f'Y{i}' if i<count-1 else 'Remainder'
            grid.addWidget(QLabel(name),i+1,0)
            box=choice(catalogue)
            box.setAccessibleName(name+' fluid')
            saved=old['species'][i] if old else dict(material='Air',phase='gas',pressure=101325)
            select(box,(saved['material'],saved['phase'],saved['pressure']))
            box.currentTextChanged.connect(self.review)
            grid.addWidget(box,i+1,1)
            self.fluids.append(box)
            for j,(key,label) in enumerate(extra,2):
                field=QLineEdit(format(old[key][i],'.17g') if old and old[key] else '')
                field.setAccessibleName(f'{name} {label}')
                field.textChanged.connect(self.review)
                grid.addWidget(field,i+1,j)
                self.numbers[key].append(field)
        grid.setRowStretch(count+1,1)
        self.column.addWidget(scroll)
        t=self.need['temperature']
        self.limits(old['minimum'] if old else t*.95,old['maximum'] if old else t*1.05,old['tolerance'] if old else .05)
        self.apply.setText('Apply species lists')
        self.finish()
        self.review()

    def supplied(self,key):
        values=[]
        for field in self.numbers.get(key,()):
            try:
                values.append(float(field.text()))
                field.setToolTip('')
            except ValueError:
                message=field.accessibleName()+' needs one number. Use a separate box for each species.'
                field.setToolTip(message)
                raise ValueError(message) from None
        return values or None

    def arguments(self):
        species=[dict(zip(('material','phase','pressure'),chosen(box))) for box in self.fluids]
        return dict(species=species,minimum=self.low.value(),maximum=self.high.value(),scope=self.scope,
                    turbulent_prandtl=self.supplied('turbulent_prandtl'),lewis=self.supplied('lewis'))

    def calculate(self):
        return mixture_properties.preview(self.session,**self.arguments())

    def show_result(self):
        self.fill([(row['name'],f['key'],f"{f['values'][i]:.9g}",f['unit'])
                   for i,row in enumerate(self.result['species']) for f in self.result['fields']])

    def write(self):
        limit=self.tolerance.value()/100
        if self.anyway.isChecked():
            limit=max(limit,fluid_models.accepted(self.result['max_error']))
        mixture_properties.apply(self.session,**self.arguments(),tolerance=limit,confirm=True)


class SolutionImport(_Transfer):
    """Incompressible fits, solutions and humid air for the models selected in the case."""
    def __init__(self,parent,document,scope):
        super().__init__(parent,document,scope,'solutions and humid air',['Setting','Value','Unit'])
        case=self.session.case
        self.temperature=float(case.get('INC_TEMPERATURE_INIT',scope).value or 0)
        self.saved={solution_properties.group(r['model']):r for r in solution_properties.saved(case,scope)[0]}
        self.model=model_box()
        self.model.addItems(solution_properties.available(self.session,scope))
        if not self.model.count():
            raise ValueError('Select an SI incompressible viscous case with the energy equation and one fluid.')
        self.fluid,self.fraction,self.pressure=QComboBox(),QComboBox(),QComboBox()
        self.fluid.setEditable(True)
        self.fluid.setInsertPolicy(QComboBox.NoInsert)
        searchable(self.fluid)
        self.humidity=QDoubleSpinBox()
        self.humidity.setDecimals(3)
        self.humidity.setRange(0,100)
        self.humidity.setValue(50)
        self.basis=QLabel()
        self.form.addRow('Model',self.model)
        self.form.addRow('Fluid',self.fluid)
        self.form.addRow(self.basis,self.fraction)
        self.form.addRow(with_unit('Relative humidity at the initial temperature','%'),self.humidity)
        self.form.addRow('Library pressure',self.pressure)
        self.form.addRow('Matched at',QLabel(f'{self.temperature:g} K, from the case'))
        gas=self.model.itemText(0) in solution_properties.GASES
        # The humid-air table is coarse and ends at the dew point, so start with a wider warm side.
        self.limits(self.temperature*.98,self.temperature*(1.1 if gas else 1.02),.05)
        self.apply.setText('Apply values')
        self.finish()
        self.model.currentTextChanged.connect(self.choose_model)
        self.fluid.currentTextChanged.connect(self.choose_fluid)
        self.fraction.currentIndexChanged.connect(self.choose_fraction)
        self.humidity.valueChanged.connect(self.review)
        self.pressure.currentIndexChanged.connect(self.review)
        self.choose_model()

    def _fill(self,box,items,wanted=None):
        box.blockSignals(True)
        box.clear()
        for text,value in items:
            box.addItem(text,value)
        box.setCurrentIndex(max(0,box.findData(wanted)) if items else -1)
        box.blockSignals(False)

    def choose_model(self,*_):
        model=self.model.currentText()
        # Reopen this property's transfer, or follow the fluid already chosen for another property.
        old=self.saved.get(solution_properties.group(model)) or next(iter(self.saved.values()),{})
        self.rows={r['material']:r for r in solution_properties.catalogue('',model)}
        current=self.fluid.currentData() or old.get('material')
        self._fill(self.fluid,[(r['name'],m) for m,r in self.rows.items()],current)
        if old and current==old['material']:
            for box,value in ((self.low,old['minimum']),(self.high,old['maximum']),(self.tolerance,100*old['tolerance'])):
                box.blockSignals(True)
                box.setValue(value)
                box.blockSignals(False)
            if old['material']==solution_properties.HUMID:
                self.humidity.blockSignals(True)
                self.humidity.setValue(100*old['composition'])
                self.humidity.blockSignals(False)
        self.choose_fluid(old=old)

    def choose_fluid(self,*_,old=None):
        index=self.fluid.findText(self.fluid.currentText())
        row=self.rows.get(self.fluid.itemData(index)) if index>=0 else None
        self.row=row
        humid=bool(row and row['material']==solution_properties.HUMID)
        listed=bool(row and row['basis'] and not humid)
        values=list(dict.fromkeys(e['composition'] for e in row['entries'])) if row else []
        wanted=(old or {}).get('composition',self.fraction.currentData())
        self.basis.setText(row['basis'].capitalize() if listed else 'Composition')
        self._fill(self.fraction,[(f'{v:g}' if listed else 'Fixed',v) for v in values],wanted)
        self.fraction.setEnabled(listed)
        self.form.setRowVisible(self.fraction,not humid)
        self.form.setRowVisible(self.humidity,humid)
        self.choose_fraction(old=old)

    def choose_fraction(self,*_,old=None):
        value=self.fraction.currentData()
        pressures=dict.fromkeys(e['pressure'] for e in self.row['entries'] if e['composition']==value) if self.row else ()
        wanted=(old or {}).get('pressure',self.pressure.currentData() or 101325)
        self._fill(self.pressure,[(f'{p/1000:g} kPa',p) for p in pressures],wanted)
        self.review()

    def arguments(self):
        if not self.row or self.pressure.currentData() is None:
            raise ValueError('Choose a fluid from the library list.' if self.row else
                             hint(self.fluid,'Choose a fluid from the library list.'))
        humid=self.row['material']==solution_properties.HUMID
        return dict(material=self.row['material'],composition=self.humidity.value()/100 if humid else self.fraction.currentData(),
                    pressure=self.pressure.currentData(),model=self.model.currentText(),
                    minimum=self.low.value(),maximum=self.high.value())

    def calculate(self):
        return solution_properties.preview(**self.arguments(),temperature=self.temperature)

    def show_result(self):
        rows=[]
        for field in self.result['fields']:
            values=field['value'] if isinstance(field['value'],list) else [field['value']]
            for i,value in enumerate(values):
                power=len(values)>1
                rows.append((field['key']+(f' · power {i}' if power else ''),f'{value:.9g}',unit_text(field['unit'].split(',')[0]+(('/K' if i==1 else f'/K^{i}') if power and i else ''))))
        rows+=[(name+' error',f"{100*e['error']:.3g} at {e['worst']:.5g} K",'%') for name,e in self.result['errors'].items()]
        self.fill(rows)

    def write(self):
        solution_properties.apply(self.session,**self.arguments(),tolerance=self.tolerance.value()/100,scope=self.scope,
                                  confirm=True,accept=self.anyway.isChecked())
