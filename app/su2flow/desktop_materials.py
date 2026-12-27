"""Review a material transfer before writing the SU2 polynomial and molar mass."""
import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox,QDialog,QVBoxLayout,QFormLayout,QComboBox,QDoubleSpinBox,
    QDialogButtonBox,QLabel,QTableWidget,QTableWidgetItem,QAbstractItemView,QHeaderView)
from .boundary_names import label,shown
from . import material_units,materials
from .material_search import hint,searchable
from .unit_label import with_unit

def _check_tolerance(dialog,error):
    allowed=dialog.tolerance.value()
    if error>allowed/100:
        dialog.note.setText(f'Sampled error exceeds the selected {allowed:g}% limit. Change the interval, or accept the error.\n'
                            +dialog.note.text())
    dialog.apply.setEnabled(agreed(dialog,error,error>allowed/100))


def accept_box(dialog):
    """The user can take values above the limit after seeing their error."""
    dialog.anyway=QCheckBox('Use these values with the error shown')
    dialog.anyway.setObjectName('acceptError')
    dialog.anyway.toggled.connect(lambda *_:dialog.review())
    dialog.anyway.hide()
    dialog.agreed=None
    return dialog.anyway


def agreed(dialog,error,above):
    """Whether the values may be written. Another error needs another tick."""
    box=dialog.anyway
    if box.isChecked() and (not above or dialog.agreed not in (None,error)):
        box.blockSignals(True)
        box.setChecked(False)
        box.blockSignals(False)
    dialog.agreed=error if box.isChecked() else None
    box.setVisible(above)
    return not above or box.isChecked()


def case_values(case,scope,fields):
    """Library values in the unit system of the case: (key, value, unit)."""
    return [(key,value if isinstance(value,(list,str)) else material_units.to_case(case,scope,key,value),
             material_units.unit(case,scope,key,unit)) for key,value,unit in fields]


def _series(text):
    """'( a, b, c )' as separate terms, each with its power of the temperature."""
    powers=('constant','T','T²','T³','T⁴','T⁵','T⁶','T⁷')
    return ' · '.join(f'{float(x):.7g} ({powers[i] if i<len(powers) else i})'
                      for i,x in enumerate(text.strip('() ').split(',')))


def value_line(case,scope,key,text,unit):
    """One value that will be written, with the name of the page and the unit of the case."""
    if text.startswith('('):
        return f'{label(key)} ({unit}): {_series(text)}'
    _,number,unit=case_values(case,scope,[(key,float(text),unit)])[0]
    return f'{label(key)}: {number:.7g} {unit}'.rstrip()


def stored_text(raw):
    """The stored value of a setting without the brackets of the configuration file."""
    if raw is None or not str(raw).strip('() '):
        return 'Default'
    return ' · '.join(x.strip() for x in str(raw).strip('() ').split(',') if x.strip())


class HeatCapacityImport(QDialog):
    def __init__(self,parent,document,scope):
        super().__init__(parent)
        self.setWindowTitle('Material library · heat capacity')
        self.resize(640,600)
        self.doc=document
        self.scope=scope
        self.session=document.session
        self.result=None
        column=QVBoxLayout(self)
        form=QFormLayout()
        column.addLayout(form)
        self.species=QComboBox()
        self.species.setEditable(True)
        self.species.setInsertPolicy(QComboBox.NoInsert)
        searchable(self.species)
        for row in materials.catalogue():
            self.species.addItem(row['name'],row['id'])
        stored,self.saved_note=materials.saved(self.session.case,scope)
        self.species.setCurrentIndex(self.species.findData(stored['material'] if stored else 'N2'))
        form.addRow('NASA-9 gas',self.species)
        self.bounds=QLabel(wordWrap=True)
        form.addRow('Source',self.bounds)
        self.low,self.high,self.tolerance=(QDoubleSpinBox() for _ in range(3))
        preset=stored or dict(minimum=250,maximum=900,tolerance=.01)
        for widget,label,value in ((self.low,'Minimum temperature',preset['minimum']),
                                   (self.high,'Maximum temperature',preset['maximum']),
                                   (self.tolerance,'Maximum sampled error',100*preset['tolerance'])):
            widget.setDecimals(4)
            widget.setRange(0,99.9999 if widget is self.tolerance else 1e6)
            widget.setValue(value)
            form.addRow(with_unit(label,'%' if widget is self.tolerance else 'K'),widget)
            widget.valueChanged.connect(self.review)
        self.table=QTableWidget(0,4)
        self.table.setHorizontalHeaderLabels(['T (K)','NASA-9 Cp','Solver Cp','Error (%)'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        column.addWidget(self.table)
        self.note=QLabel(wordWrap=True)
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        column.addWidget(self.note)
        column.addWidget(accept_box(self))
        self.buttons=QDialogButtonBox(QDialogButtonBox.Apply|QDialogButtonBox.Cancel)
        self.apply=self.buttons.button(QDialogButtonBox.Apply)
        self.apply.setText('Apply Cp and molecular weight')
        self.apply.clicked.connect(self.commit)
        self.buttons.rejected.connect(self.reject)
        _no_default(self.buttons)
        column.addWidget(self.buttons)
        self.species.currentTextChanged.connect(self.review)
        self.review()

    def values(self):
        index=self.species.findText(self.species.currentText())
        if index<0:
            raise ValueError(hint(self.species,'Choose a gas from the library.'))
        return self.species.itemData(index),self.low.value(),self.high.value()

    def review(self,*_):
        self.result=None
        self.apply.setEnabled(False)
        self.bounds.clear()
        self.table.setRowCount(0)
        try:
            args=self.values()
            info=materials.properties(args[0])
            self.bounds.setText(f"{info['weight']} kg/kmol · "+', '.join(f'{a:g}–{b:g} K' for a,b in info['intervals']))
            self.bounds.setToolTip(str(info['source']))
            fit=materials.convert(*args)
            curve=fit['curve']
            self.table.setRowCount(len(curve['temperature']))
            for i,(t,y,p) in enumerate(zip(curve['temperature'],curve['source'],curve['fit'])):
                for j,x in enumerate((t,y,p,100*abs(y-p)/y)):
                    self.table.setItem(i,j,QTableWidgetItem(f'{x:.7g}'))
            self.note.setText(f"Cp in J/(kg K) · maximum sampled error {100*fit['max_sample_relative_error']:.5g}% "
                              f"at {fit['worst_temperature']:.5g} K over {fit['samples']} samples.\n"
                              f"{value_line(self.session.case,self.scope,'CP_POLYCOEFFS',fit['config'],'J/(kg K)')}\n"
                              f"{fit['limitation']}")
            self.result=fit
            if self.saved_note:
                self.note.setText(self.saved_note+'\n'+self.note.text())
            try:
                materials.check_transfer(self.session,self.scope,fit)
            except ValueError as exc:
                self.note.setText(shown(f'{exc}\n{self.note.text()}'))
                return
            _check_tolerance(self,fit['max_sample_relative_error'])
        except (ValueError,KeyError,TypeError,OSError) as exc:
            self.anyway.hide()
            self.note.setText(shown(exc))

    def commit(self):
        try:
            if self.session is not self.doc.session or self.doc.pending:
                raise ValueError('Apply pending edits and reopen the material library.')
            if not self.result or not self.apply.isEnabled():
                raise ValueError('Review the fit and selected error tolerance first.')
            materials.apply(self.session,*self.values(),self.tolerance.value()/100,self.scope,True,self.anyway.isChecked())
            self.doc.refresh()
            self.accept()
        except (ValueError,TypeError,OSError) as exc:
            self.note.setText(shown(exc))


def _no_default(buttons):
    """Enter in a box finishes that entry. It neither closes the window nor applies the material."""
    for button in buttons.buttons():
        button.setAutoDefault(False)


class SolidImport(QDialog):
    def __init__(self,parent,document,scope):
        from .solid_materials import catalogue,structural
        super().__init__(parent)
        self.resize(650,420)
        self.doc,self.scope=document,scope
        self.session=document.session
        self.properties='structural' if structural(self.session,scope) else 'thermal'
        self.setWindowTitle('Material library · '+('Structural solid' if self.properties=='structural' else 'Solid heat transfer'))
        self.case=self.session.case
        layout=QVBoxLayout(self)
        form=QFormLayout()
        layout.addLayout(form)
        self.solid=QComboBox()
        self.solid.setEditable(True)
        self.solid.setInsertPolicy(QComboBox.NoInsert)
        searchable(self.solid)
        for row in sorted(catalogue(properties=self.properties),key=lambda x:x['name'].casefold()):
            self.solid.addItem(row['name'],row)
        form.addRow('Handbook solid',self.solid)
        self.temperature=QDoubleSpinBox()
        self.temperature.setRange(0,1e6)
        self.temperature.setDecimals(4)
        self.start=material_units.state(self.case,scope) or 300.
        self.temperature.setValue(self.start)
        form.addRow(with_unit('Evaluate at','K'),self.temperature)
        self.range=QLabel()
        form.addRow('Source interval',self.range)
        self.table=QTableWidget(3,4)
        self.table.setHorizontalHeaderLabels(['Field','Current','Proposed','Units'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        layout.addWidget(self.table)
        self.note=QLabel(wordWrap=True)
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.note)
        buttons=QDialogButtonBox(QDialogButtonBox.Apply|QDialogButtonBox.Cancel)
        self.apply=buttons.button(QDialogButtonBox.Apply)
        self.apply.setText('Apply solid properties')
        self.apply.clicked.connect(self.commit)
        buttons.rejected.connect(self.reject)
        _no_default(buttons)
        layout.addWidget(buttons)
        self.solid.currentTextChanged.connect(self.choose)
        self.temperature.valueChanged.connect(self.review)
        self.choose()

    def choose(self,*_):
        """Start inside the data of the solid, as near to the temperature of the case as they allow."""
        index=self.solid.findText(self.solid.currentText())
        bounds=self.solid.itemData(index)['interval'] if index>=0 else None
        if bounds and self.temperature.value()==self.start:
            self.start=min(max(material_units.state(self.case,self.scope) or 300.,bounds[0]),bounds[1])
            self.temperature.blockSignals(True)
            self.temperature.setValue(self.start)
            self.temperature.blockSignals(False)
            self.start=self.temperature.value()
        self.review()

    def review(self,*_):
        from .solid_materials import preview,several
        self.apply.setEnabled(False)
        self.table.clearContents()
        self.range.clear()
        self.temperature.setEnabled(False)
        index=self.solid.findText(self.solid.currentText())
        if index<0:
            self.note.setText(hint(self.solid,'Select a solid from the library.'))
            return
        row=self.solid.itemData(index)
        bounds=row['interval']
        self.temperature.setEnabled(bool(bounds))
        self.range.setText(f'{bounds[0]:g}–{bounds[1]:g} K' if bounds else 'Constant design values')
        try:
            if self.properties=='structural' and several(self.case,self.scope):
                raise ValueError(several(self.case,self.scope))
            result=preview(row['id'],self.temperature.value() if bounds else None,self.properties)
            shown_values=case_values(self.case,self.scope,[(k,v,result['units'][k]) for k,v in result['fields'].items()])
            for i,(key,value,unit) in enumerate(shown_values):
                old=stored_text(self.case.get(key,self.scope).raw)
                for j,text in enumerate((label(key),old,f'{value:.7g}',unit)):
                    self.table.setItem(i,j,QTableWidgetItem(text))
            thermal='' if result['diffusivity'] is None else f"Thermal diffusivity {result['diffusivity']:.7g} m²/s · "
            self.note.setText(f"{thermal}{result['limitation']}\n"
                              + ' '.join(result['cautions'])+f"\n{result['source']} · {result['license']}")
            self.result=result
            self.apply.setEnabled(True)
        except ValueError as exc:
            self.note.setText(shown(exc))

    def commit(self):
        try:
            if self.doc.session is not self.session or self.case is not self.session.case or self.doc.pending:
                raise ValueError('The configuration changed. Reopen the library to review the current values.')
            if not self.apply.isEnabled():
                return
            r=self.result
            self.session.apply_solid(r['material'],r['temperature'],self.scope,True)
            self.doc.refresh()
            self.accept()
        except ValueError as exc:
            self.note.setText(shown(exc))



class TransportImport(QDialog):
    def __init__(self,parent,document,scope,model):
        from .transport import catalogue
        from PySide6.QtWidgets import QCheckBox
        super().__init__(parent)
        self.setWindowTitle('Material library · '+model.replace('_',' ').title())
        self.resize(710,610)
        self.doc,self.scope,self.model=document,scope,model
        self.session=document.session
        self.case=self.session.case
        layout=QVBoxLayout(self)
        form=QFormLayout()
        layout.addLayout(form)
        self.fluid=QComboBox()
        self.fluid.setEditable(True)
        self.fluid.setInsertPolicy(QComboBox.NoInsert)
        searchable(self.fluid)
        self.bars=QComboBox()
        self.rows={}
        for row in sorted(catalogue(model=model),key=lambda r:(r['material'].casefold(),r['pressure'],r['phase'])):
            self.rows.setdefault(row['material'],[]).append(row)
        self.fluid.addItems(list(self.rows))
        self.fluid.setCurrentText('Air')
        form.addRow('Fluid',self.fluid)
        form.addRow('Phase and pressure',self.bars)
        self.stored=QCheckBox('Use the stored Sutherland fit')
        if model=='SUTHERLAND':
            form.addRow(self.stored)
        else:
            self.stored.hide()
        self.low,self.high,self.tolerance=(QDoubleSpinBox() for _ in range(3))
        for widget,label,value in ((self.low,'Minimum temperature',0),(self.high,'Maximum temperature',0),
                                   (self.tolerance,'Maximum sampled error',1)):
            widget.setDecimals(4)
            widget.setRange(0,99.9999 if widget is self.tolerance else 1e6)
            widget.setValue(value)
            form.addRow(with_unit(label,'%' if widget is self.tolerance else 'K'),widget)
            widget.valueChanged.connect(self.review)
        self.table=QTableWidget(0,4)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        layout.addWidget(self.table)
        self.note=QLabel(wordWrap=True)
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.note)
        layout.addWidget(accept_box(self))
        buttons=QDialogButtonBox(QDialogButtonBox.Apply|QDialogButtonBox.Cancel)
        self.apply=buttons.button(QDialogButtonBox.Apply)
        self.apply.setText('Apply transport properties')
        self.apply.clicked.connect(self.commit)
        buttons.rejected.connect(self.reject)
        _no_default(buttons)
        layout.addWidget(buttons)
        self.fluid.currentTextChanged.connect(self.populate)
        self.bars.currentIndexChanged.connect(self.interval)
        self.stored.toggled.connect(self.review)
        from .transport_review import saved
        review,self.review_note=saved(self.case,self.scope,self.model)
        self.state=material_units.state(self.case,scope) or 300.
        self.auto=(self.low.value(),self.high.value())     # the interval that was set for the user
        if review:
            self.fluid.setCurrentText(review['material'])
            self.low.setValue(review['minimum'])
            self.high.setValue(review['maximum'])
            self.tolerance.setValue(100*review['tolerance'])
        self.populate()
        if review:
            for i in range(self.bars.count()):
                row=self.bars.itemData(i)
                a,b=row['interval']
                if (review['phase']==row['phase'] and review['pressure']==row['pressure'] and
                        a<=review['minimum']<review['maximum']<=b):
                    self.bars.setCurrentIndex(i)
                    self.stored.setChecked(review.get('stored',False))
                    break

    def populate(self,*_):
        self.bars.blockSignals(True)
        self.bars.clear()
        for row in self.rows.get(self.fluid.currentText(),[]):
            a,b=row['interval']
            self.bars.addItem(f"{row['phase']} · {row['pressure']} Pa · {a:.7g}–{b:.7g} K",row)
        near=lambda row:(max(row['interval'][0]-self.state,self.state-row['interval'][1],0),abs(math.log(row['pressure']/101325)))
        rows=self.rows.get(self.fluid.currentText(),[])
        if rows:
            self.bars.setCurrentIndex(rows.index(min(rows,key=near)))
        self.bars.blockSignals(False)
        self.interval()

    def interval(self,*_):
        """Start around the temperature of the case, inside the data. An interval that the user typed stays."""
        row=self.bars.currentData()
        if row and (self.low.value(),self.high.value())==self.auto:
            below,above=(2,2) if self.model.startswith('CONSTANT_') else (50,100)
            a,b=row['interval']
            low,high=max(a,self.state-below),min(b,self.state+above)
            if not low<high:                    # the data lie elsewhere
                low,high=(a,min(b,a+below+above)) if self.state<a else (max(a,b-below-above),b)
            for box,value in ((self.low,math.ceil(low*1e4)/1e4),(self.high,math.floor(high*1e4)/1e4)):
                box.blockSignals(True)
                box.setValue(value)
                box.blockSignals(False)
            self.auto=(self.low.value(),self.high.value())
        self.review()

    def review(self,*_):
        from .transport import preview
        self.apply.setEnabled(False)
        self.table.setRowCount(0)
        row=self.bars.currentData()
        available=bool(row and row['stored'] and self.model=='SUTHERLAND')
        self.stored.setEnabled(available)
        self.stored.setText('Use the stored Sutherland fit'+
                            (f" · {row['stored'][0]:.7g}–{row['stored'][1]:.7g} K" if available else ''))
        if not available:
            self.stored.setChecked(False)
        if not row:
            self.note.setText(hint(self.fluid,'Select a fluid from the library.'))
            return
        self.params=dict(material=row['material'],phase=row['phase'],pressure=row['pressure'],model=self.model,
                         minimum=self.low.value(),maximum=self.high.value(),stored=self.stored.isChecked(),
                         temperature=self.state if self.model.startswith('CONSTANT_') else None)
        try:
            if self.params['temperature'] and self.params['minimum']<self.params['maximum'] and \
                    not self.params['minimum']<=self.state<=self.params['maximum']:
                raise ValueError(f'The case starts at {self.state:g} K. Choose an interval that contains it, inside '
                                 f"{row['interval'][0]:g} to {row['interval'][1]:g} K.")
            r=preview(**self.params)
            self.table.setHorizontalHeaderLabels(['T (K)','Library · '+r['unit'],'Solver · '+r['unit'],'Error (%)'])
            self.table.setRowCount(len(r['curve']))
            for i,(t,y,p) in enumerate(r['curve']):
                for j,x in enumerate((t,y,p,100*abs(y-p)/y)):
                    self.table.setItem(i,j,QTableWidgetItem(f'{x:.8g}'))
            error=r['max_sample_relative_error']
            lines=[f"Maximum sampled error {100*error:.5g}% at {r['worst_temperature']:.6g} K · {r['source_points']} source points"]
            for key,text in r['fields'].items():
                unit='K' if key in ('MU_T_REF','SUTHERLAND_CONSTANT') else r['unit']
                lines.append(value_line(self.case,self.scope,key,text,unit))
            lines.append(r['limitation'])
            if self.review_note:
                lines.append(self.review_note)
            self.note.setText('\n'.join(lines))
            _check_tolerance(self,error)
        except ValueError as exc:
            self.anyway.hide()
            self.note.setText(shown(exc))

    def commit(self):
        try:
            if self.doc.session is not self.session or self.case is not self.session.case or self.doc.pending:
                raise ValueError('Configuration changed. Reopen the material library.')
            if self.apply.isEnabled():
                from . import transport
                transport.apply(self.session,**self.params,tolerance=self.tolerance.value()/100,
                                scope=self.scope,confirm=True,accept=self.anyway.isChecked())
                self.doc.refresh()
                self.accept()
        except ValueError as exc:
            self.note.setText(shown(exc))


class LiquidImport(QDialog):
    def __init__(self,parent,document,scope):
        super().__init__(parent)
        self.doc,self.session,self.scope=document,document.session,scope
        self.case=self.session.case
        self.setWindowTitle('Material library · Liquid density and heat capacity')
        self.resize(610,470)
        layout=QVBoxLayout(self)
        form=QFormLayout()
        layout.addLayout(form)
        self.fluid=QComboBox()
        self.fluid.setEditable(True)
        self.fluid.setInsertPolicy(QComboBox.NoInsert)
        searchable(self.fluid)
        self.pressure=QComboBox()
        form.addRow('Liquid',self.fluid)
        form.addRow('Library pressure',self.pressure)
        review=self.session.liquid_review(scope)
        self.warning=review['note']
        defaults=review['review'] or {}
        self.rows={}
        for row in self.session.execute('materials.liquid.list'):
            self.rows.setdefault(row['material'],[]).append(row)
        self.fluid.addItems(sorted(self.rows,key=str.casefold))
        self.fluid.setCurrentText(defaults.get('material','Water'))
        temp=float(self.case.get('INC_TEMPERATURE_INIT',scope).value or 0)
        form.addRow('Initial temperature',QLabel(f'{temp:g} K'))
        self.low,self.high,self.tolerance=(QDoubleSpinBox() for _ in range(3))
        for widget,label,value in ((self.low,'Minimum temperature',defaults.get('minimum',temp-2)),
                                   (self.high,'Maximum temperature',defaults.get('maximum',temp+2)),
                                   (self.tolerance,'Maximum allowed error',100*defaults.get('tolerance',.01))):
            widget.setDecimals(5)
            widget.setRange(0,99.99999 if widget is self.tolerance else 1e6)
            widget.setValue(value)
            form.addRow(with_unit(label,'%' if widget is self.tolerance else 'K'),widget)
            widget.valueChanged.connect(self.review)
        self.table=QTableWidget(2,4)
        self.table.setHorizontalHeaderLabels(['Property','Current','Proposed','Max. error'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.setFixedHeight(self.table.horizontalHeader().height()+2*self.table.rowHeight(0)+8)
        layout.addWidget(self.table)
        self.note=QLabel(wordWrap=True)
        self.note.setTextFormat(Qt.PlainText)
        layout.addWidget(self.note)
        layout.addWidget(accept_box(self))
        buttons=QDialogButtonBox(QDialogButtonBox.Apply|QDialogButtonBox.Cancel)
        self.apply=buttons.button(QDialogButtonBox.Apply)
        self.apply.setText('Apply values')
        self.apply.clicked.connect(self.commit)
        buttons.rejected.connect(self.reject)
        _no_default(buttons)
        layout.addWidget(buttons)
        self.fluid.currentTextChanged.connect(self.populate)
        self.pressure.currentIndexChanged.connect(self.review)
        self.populate()
        if defaults:
            self.pressure.setCurrentIndex(self.pressure.findData(defaults['pressure']))

    def populate(self,*_):
        self.pressure.blockSignals(True)
        self.pressure.clear()
        for row in self.rows.get(self.fluid.currentText(),[]):
            self.pressure.addItem(f"{row['pressure']} Pa  ·  {row['minimum']:.8g}–{row['maximum']:.8g} K",
                                  row['pressure'])
        rows=self.rows.get(self.fluid.currentText(),[])
        if rows:                                # liquid at the initial temperature, nearest to one atmosphere
            t=float(self.case.get('INC_TEMPERATURE_INIT',self.scope).value or 0)
            self.pressure.setCurrentIndex(rows.index(min(rows,key=lambda r:(max(r['minimum']-t,t-r['maximum'],0),abs(math.log(r['pressure']/101325))))))
        self.pressure.blockSignals(False)
        self.review()

    def review(self,*_):
        self.apply.setEnabled(False)
        self.table.clearContents()
        self.params=dict(material=self.fluid.currentText(),pressure=self.pressure.currentData(),
                         minimum=self.low.value(),maximum=self.high.value(),scope=self.scope)
        try:
            if self.fluid.currentText() not in self.rows:
                raise ValueError(hint(self.fluid,'Select a liquid from the library.'))
            report=self.session.liquid_preview(**self.params)
            self.table.setRowCount(len(report['properties']))
            for i,(key,prop) in enumerate(report['properties'].items()):
                old=self.case.get(key,self.scope).value
                old=float(old[0] if isinstance(old,(list,tuple)) else old)
                title=('Density','Cp')[i]+' · '+prop['unit']
                for j,text in enumerate([title,f'{old:.8g}',f"{prop['value']:.8g}",f"{100*prop['error']:.6g}%"]):
                    item=QTableWidgetItem(text)
                    item.setToolTip(f"{label(key)} · largest relative difference at {prop['worst']:.6g} K")
                    self.table.setItem(i,j,item)
            ok=report['max_error']<=self.tolerance.value()/100
            self.apply.setEnabled(agreed(self,report['max_error'],not ok))
            note='Use fixed values at the initial temperature. Errors compare the constants to the interpolated CoolProp table. Pressure and transport settings stay unchanged.'
            if not ok:
                note+=' The error exceeds the selected tolerance. Change the interval, or accept the error.'
            self.note.setText((note+' '+self.warning).strip())
        except ValueError as exc:
            self.anyway.hide()
            self.note.setText(shown(exc))

    def commit(self):
        try:
            if self.doc.session is not self.session or self.case is not self.session.case or self.doc.pending:
                raise ValueError('Configuration changed. Reopen the material library.')
            if self.apply.isEnabled():
                from . import liquid_properties
                liquid_properties.apply(self.session,**self.params,tolerance=self.tolerance.value()/100,confirm=True,
                                        accept=self.anyway.isChecked())
                self.doc.refresh()
                self.accept()
        except ValueError as exc:
            self.note.setText(shown(exc))
