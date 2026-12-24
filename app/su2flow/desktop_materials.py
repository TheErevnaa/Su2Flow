"""Review a material transfer before writing the SU2 polynomial and molar mass."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QComboBox,QDoubleSpinBox,
    QDialogButtonBox,QLabel,QTableWidget,QTableWidgetItem,QAbstractItemView,QHeaderView)
from .boundary_names import shown
from . import materials
from .material_search import hint,searchable

def _check_tolerance(dialog,error):
    allowed=dialog.tolerance.value()
    if error>allowed/100:
        dialog.note.setText(f'Sampled error exceeds the selected {allowed:g}% limit. Review the interval.\n'
                            +dialog.note.text())
    dialog.apply.setEnabled(error<=allowed/100)


class HeatCapacityImport(QDialog):
    def __init__(self,parent,document,scope):
        super().__init__(parent)
        self.setWindowTitle('Material library · SU2 heat capacity')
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
            widget.setSuffix(' %' if widget is self.tolerance else ' K')
            widget.setValue(value)
            form.addRow(label,widget)
            widget.valueChanged.connect(self.review)
        self.table=QTableWidget(0,4)
        self.table.setHorizontalHeaderLabels(['T (K)','NASA-9 Cp','SU2 Cp','Error (%)'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        column.addWidget(self.table)
        self.note=QLabel(wordWrap=True)
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        column.addWidget(self.note)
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
                              f"CP_POLYCOEFFS = {fit['config']}\n{fit['limitation']}")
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
            self.note.setText(shown(exc))

    def commit(self):
        try:
            if self.session is not self.doc.session or self.doc.pending:
                raise ValueError('Apply pending edits and reopen the material library.')
            if not self.result or not self.apply.isEnabled():
                raise ValueError('Review the fit and selected error tolerance first.')
            self.session.apply_material(*self.values(),self.tolerance.value()/100,self.scope,True)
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
        self.temperature.setSuffix(' K')
        self.temperature.setValue(300)
        form.addRow('Evaluate at',self.temperature)
        self.range=QLabel()
        form.addRow('Source interval',self.range)
        self.table=QTableWidget(3,4)
        self.table.setHorizontalHeaderLabels(['SU2 field','Current','Proposed','Units'])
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
        self.solid.currentTextChanged.connect(self.review)
        self.temperature.valueChanged.connect(self.review)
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
            for i,(key,value) in enumerate(result['fields'].items()):
                old=self.case.get(key,self.scope).raw or 'Default'
                for j,text in enumerate((key,old,f'{value:.10g}',result['units'][key])):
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
        for widget,label,value in ((self.low,'Minimum temperature',250),(self.high,'Maximum temperature',500),
                                   (self.tolerance,'Maximum sampled error',1)):
            widget.setDecimals(4)
            widget.setRange(0,99.9999 if widget is self.tolerance else 1e6)
            widget.setSuffix(' %' if widget is self.tolerance else ' K')
            widget.setValue(value)
            form.addRow(label,widget)
            widget.valueChanged.connect(self.review)
        self.table=QTableWidget(0,4)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        layout.addWidget(self.table)
        self.note=QLabel(wordWrap=True)
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.note)
        buttons=QDialogButtonBox(QDialogButtonBox.Apply|QDialogButtonBox.Cancel)
        self.apply=buttons.button(QDialogButtonBox.Apply)
        self.apply.setText('Apply transport properties')
        self.apply.clicked.connect(self.commit)
        buttons.rejected.connect(self.reject)
        _no_default(buttons)
        layout.addWidget(buttons)
        self.fluid.currentTextChanged.connect(self.populate)
        self.bars.currentIndexChanged.connect(self.review)
        self.stored.toggled.connect(self.review)
        from .transport_review import saved
        review,self.review_note=saved(self.case,self.scope,self.model)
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
        self.bars.blockSignals(False)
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
                         minimum=self.low.value(),maximum=self.high.value(),stored=self.stored.isChecked())
        try:
            r=preview(**self.params)
            self.table.setHorizontalHeaderLabels(['T (K)','Library · '+r['unit'],'SU2 · '+r['unit'],'Error (%)'])
            self.table.setRowCount(len(r['curve']))
            for i,(t,y,p) in enumerate(r['curve']):
                for j,x in enumerate((t,y,p,100*abs(y-p)/y)):
                    self.table.setItem(i,j,QTableWidgetItem(f'{x:.8g}'))
            error=r['max_sample_relative_error']
            lines=[f"Maximum sampled error {100*error:.5g}% at {r['worst_temperature']:.6g} K · {r['source_points']} source points"]
            lines.extend(f'{k} = {v}' for k,v in r['fields'].items())
            lines.append(r['limitation'])
            if self.review_note:
                lines.append(self.review_note)
            self.note.setText('\n'.join(lines))
            _check_tolerance(self,error)
        except ValueError as exc:
            self.note.setText(shown(exc))

    def commit(self):
        try:
            if self.doc.session is not self.session or self.case is not self.session.case or self.doc.pending:
                raise ValueError('Configuration changed. Reopen the material library.')
            if self.apply.isEnabled():
                self.session.apply_transport(**self.params,tolerance=self.tolerance.value()/100,
                                             scope=self.scope,confirm=True)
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
        for widget,label,value in ((self.low,'Minimum temperature',defaults.get('minimum',temp-5)),
                                   (self.high,'Maximum temperature',defaults.get('maximum',temp+5)),
                                   (self.tolerance,'Maximum allowed error',100*defaults.get('tolerance',.01))):
            widget.setDecimals(5)
            widget.setRange(0,99.99999 if widget is self.tolerance else 1e6)
            widget.setSuffix(' %' if widget is self.tolerance else ' K')
            widget.setValue(value)
            form.addRow(label,widget)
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
        buttons=QDialogButtonBox(QDialogButtonBox.Apply|QDialogButtonBox.Cancel)
        self.apply=buttons.button(QDialogButtonBox.Apply)
        self.apply.setText('Apply both properties')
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
            for i,(key,prop) in enumerate(report['properties'].items()):
                old=self.case.get(key,self.scope).value
                old=float(old[0] if isinstance(old,(list,tuple)) else old)
                title=('Density','Cp')[i]+' · '+prop['unit']
                for j,text in enumerate([title,f'{old:.8g}',f"{prop['value']:.8g}",f"{100*prop['error']:.6g}%"]):
                    item=QTableWidgetItem(text)
                    item.setToolTip(f"{key} · largest relative difference at {prop['worst']:.6g} K")
                    self.table.setItem(i,j,item)
            ok=report['max_error']<=self.tolerance.value()/100
            self.apply.setEnabled(ok)
            note='Use fixed values at the initial temperature. Errors compare both constants to the interpolated CoolProp table. Pressure and transport settings stay unchanged.'
            if not ok:
                note+=' The error exceeds the selected tolerance.'
            self.note.setText((note+' '+self.warning).strip())
        except ValueError as exc:
            self.note.setText(shown(exc))

    def commit(self):
        try:
            if self.doc.session is not self.session or self.case is not self.session.case or self.doc.pending:
                raise ValueError('Configuration changed. Reopen the material library.')
            if self.apply.isEnabled():
                self.session.apply_liquid(**self.params,tolerance=self.tolerance.value()/100,confirm=True)
                self.doc.refresh()
                self.accept()
        except ValueError as exc:
            self.note.setText(shown(exc))
