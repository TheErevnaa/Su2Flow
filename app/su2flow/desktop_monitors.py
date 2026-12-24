"""Forms of the Monitors page: SU2 custom outputs, force coefficients and pressure probes."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView,QComboBox,QDialog,QFormLayout,QGroupBox,QLabel,QLineEdit,
    QListWidget,QListWidgetItem,QSpinBox,QPushButton,QDialogButtonBox,QPlainTextEdit,QMessageBox)
from su2flow_ui.app import app
from .boundary_names import shown
from . import mesh_scale, original_results as store
from .component_inputs import Components
from .desktop_api import Commands
from .original_commands_more import ZONE_FILE,recorded
from .output_symbols import FLOW

# kind, menu text, tooltip. Kinds are those of the monitors.* API.
MENU=(('force','Force coefficients…','Lift, drag and moments summed over the monitored boundaries'),
      ('point','Point probe…','A field value at one point'),
      ('surface','Surface report…','An average or integral over boundaries'),
      ('function','Function of outputs…','An expression of other history outputs'))


def document():
    window=getattr(app,'window',None)
    return getattr(window,'su2_document',None)


def zones(kind=None):
    """Configurations a monitor can go in, each with its label."""
    doc=document()
    if doc is None:
        return []
    case=doc.session.case
    names={'master':'Master',**doc.session.zones()}
    return [(scope,names.get(scope,scope)) for scope in case.scopes()
            if kind is None or not (scope=='master' and case.zone_scopes())      # SU2 writes no monitor of that Master
            and (kind=='function' or case.get('SOLVER',scope).value in FLOW)]


def refusal(kind):
    if document() is None:
        return 'Load an SU2 case first.'
    if not zones(kind):
        return 'This solver has no such output. Use a function of outputs.'
    if kind in ('force','surface','point') and not store.loaded(app.window):
        return 'Load an SU2 mesh first.'
    return ''


def rows():
    doc=document()
    if doc is None:
        return []
    found=[store.described_row(doc.session,row) for row in store.monitor_rows(doc.session)]
    return [row for row in found if row['type'] in store.SPEC]


def describe(row):
    if row['type']=='force':
        text='Forces on '+(', '.join(row['boundaries']) or 'no boundary')
    elif row['type']=='function':
        text='Function: '+row['expression']
    else:
        where=', '.join(str(t) for t in row['targets'])
        text=store.SURFACE.get(row['operation'],store.LABELS[row['type']])+' of '+row['expression']+(' at ' if row['type']=='point' else ' on ' if where else '')+where
    if len(document().session.case.scopes())>1:
        text+=' · '+dict(zones()).get(row['scope'],row['scope'])
    if row['history_note']:
        return text+(' · in no file, WRT_ZONE_HIST is NO' if row['history_note']==ZONE_FILE else ' · in no file')
    return text if row['in_history'] else text+' · not in the history file'


def follow(page):
    doc=document()
    if doc is not None and page not in doc.groups:
        doc.groups.append(page)


def remove(row):
    doc=document()
    doc.sync()
    from .original_commands_more import remove_monitor
    remove_monitor(doc.session,row['id'],row['scope'])
    doc.refresh()


class MonitorDialog(QDialog):
    """Name, zone, field and place of one monitor. Each value has its own box."""
    def __init__(self,page,kind,monitor=None):
        super().__init__(page)
        self.kind,self.monitor=kind,monitor
        self.setWindowTitle(('Edit ' if monitor else 'New ')+store.LABELS[kind].lower())
        self.resize(420,360)
        form=QFormLayout(self)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.scope=QComboBox()
        for ident,name in zones(kind):
            self.scope.addItem(name,ident)
        if monitor:
            if self.scope.findData(monitor['scope'])<0:
                self.scope.addItem(dict(zones()).get(monitor['scope'],monitor['scope']),monitor['scope'])
            self.scope.setCurrentIndex(self.scope.findData(monitor['scope']))
            self.scope.setEnabled(False)
            self.scope.setToolTip('A monitor stays in its zone. Add a new one for another zone.')
        if self.scope.count()>1:
            form.addRow('Configuration or zone',self.scope)
        self.name=self.report=self.field=self.point=self.markers=self.center=None
        if kind!='force':
            self.name=QLineEdit(monitor['id'] if monitor else '')
            self.name.setPlaceholderText(kind+'_1')
            form.addRow('Name',self.name)
        if kind=='surface':
            self.report=QComboBox()
            for value,label in store.SURFACE.items():
                self.report.addItem(label,value)
            form.addRow('Report type',self.report)
        if kind!='force':
            self.field=QComboBox()
            self.field.setEditable(True)
            self.field.lineEdit().setPlaceholderText('Such as 2 * DRAG' if kind=='function' else 'Such as PRESSURE')
            form.addRow('Expression' if kind=='function' else 'Field',self.field)
        if kind=='point':
            self.point=Components()
            form.addRow('Mesh coordinates',self.point)
        if kind in ('surface','force'):
            self.markers=QListWidget()
            self.markers.setSelectionMode(QAbstractItemView.NoSelection)
            form.addRow('Boundaries',self.markers)
        if kind=='force':
            self.center=QGroupBox('Moment origin')
            self.center.setCheckable(True)
            self.center.setToolTip('Check the box to set the point the moments are taken about.')
            self.origin=Components('XYZ')
            QFormLayout(self.center).addRow(self.origin)
            form.addRow(self.center)
        self.note=QLabel(wordWrap=True)
        form.addRow(self.note)
        self.buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        self.fill()
        self.scope.currentIndexChanged.connect(self.fill)

    def fill(self,*_):
        scope,held=self.scope.currentData(),self.monitor
        offered=store.choices(app.window,self.kind,scope)
        case=document().session.case
        self.note.setText(shown(held['history_note'] if held else recorded(case,scope)[1]))
        if self.field is not None:
            text=self.field.currentText() or (held['expression'] if held else '')
            self.field.clear()
            self.field.addItems([f for f in offered['fields'] if f.isidentifier()])     # a formula takes plain names only
            self.field.setCurrentText(text or ('PRESSURE' if 'PRESSURE' in offered['fields'] else ''))
        if self.report is not None and held:
            self.report.setCurrentIndex(self.report.findData(held['operation']))
        us=mesh_scale.us(case,scope)
        if self.point is not None:
            self.layout().labelForField(self.point).setText('Coordinates (ft)' if us else 'Mesh coordinates')
            self.point.build('XYZ'[:offered['dimension'] or 3],held['targets'] if held else ())
        if self.markers is not None:
            if self.kind=='force':
                chosen=[str(m) for m in case.get('MARKER_MONITORING',scope).value or ()]
            else:
                chosen=[str(t) for t in held['targets']] if held else []
            self.markers.clear()
            for name in dict.fromkeys([*chosen,*offered['surfaces']]):
                item=QListWidgetItem(name,self.markers)
                item.setFlags(item.flags()|Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked if name in chosen else Qt.Unchecked)
        if self.center is not None:
            self.center.setTitle('Moment origin (in)' if us else 'Moment origin')
            values=[case.get(k,scope) for k in store.ORIGIN]
            known=all(v.is_set and v.value for v in values)
            self.center.setChecked(known)
            self.origin.fill([v.value[0] if known else 0 for v in values])
            self.lengths=[len(v.value) if known else 1 for v in values]
            if max(self.lengths)>1:
                self.center.setChecked(False)
                self.center.setEnabled(False)
                self.center.setToolTip('This case has one origin for each boundary. Edit it in Reference Values.')

    def spec(self):
        result={}
        if self.report is not None:
            result['report_type']=self.report.currentData()
        if self.field is not None:
            result['field']=self.field.currentText()
        if self.point is not None:
            result['coordinate']=self.point.numbers()
        if self.markers is not None:
            chosen=[self.markers.item(i).text() for i in range(self.markers.count())
                    if self.markers.item(i).checkState()==Qt.Checked]
            if not chosen:
                raise ValueError('Check at least one boundary.')
            result['boundaries' if self.kind=='force' else 'surface']=chosen
        if self.center is not None and self.center.isChecked():
            result['center_of_rotation']=self.origin.numbers()
        return result

    def unchanged(self,spec,name):
        held=self.monitor
        if not held:
            return False
        if self.kind=='force':
            origin=spec.get('center_of_rotation')
            now=held['center_of_rotation']
            return (held['boundaries']==spec['boundaries'] and
                    (origin is None or now is not None and origin==[v[0] for v in now]))
        return (name in (None,held['id']) and held['expression']==spec['field'].strip()
                and (self.report is None or held['operation']==spec['report_type'])
                and (self.point is None or [float(t) for t in held['targets']]==spec['coordinate'])
                and (self.markers is None or [str(t) for t in held['targets']]==spec['surface']))

    def save(self):
        doc,scope=document(),self.scope.currentData()
        try:
            doc.sync()
            spec=self.spec()
            name=(self.name.text().strip() or None) if self.name is not None else None
            if not self.unchanged(spec,name):
                done=store.write(app.window,self.kind,scope,spec,name,self.monitor['id'] if self.monitor else None)
                if done['warnings']:
                    app.window.appendConsole(shown('\n'.join(done['warnings'])+'\n'))
        except (ValueError,KeyError) as exc:
            self.note.setText(shown(exc))
            return
        doc.refresh()
        self.accept()


def open_monitor(page,kind,monitor=None):
    doc=document()
    reason=refusal(kind)
    try:
        if not reason:
            doc.sync()
    except ValueError as exc:
        reason=str(exc)
    if reason:
        QMessageBox.information(page,'SU2 monitor',shown(reason))
        return
    page._dialog=MonitorDialog(page,kind,monitor)
    page._dialog.open()


class PressureDialog(QDialog):
    def __init__(self,page,window):
        super().__init__(page)
        self.api=Commands(window)
        self.setWindowTitle('SU2 pressure probes')
        self.resize(530,430)
        layout=QFormLayout(self)
        self.name=QLineEdit()
        self.name.setPlaceholderText('mic1')
        layout.addRow('Probe name',self.name)
        self.dimension=window.su2_geometry[1].zones[0].ndime
        self.target=Components('XYZ'[:self.dimension])
        # SU2 compares a probe with the coordinates it computes with: the mesh file in feet for a US case.
        self.us=mesh_scale.us(self.api.session.case)
        layout.addRow('Coordinates (ft)' if self.us else 'Mesh coordinates',self.target)
        self.point=QSpinBox()
        self.point.setRange(0,window.su2_base.GetNumberOfPoints()-1)
        use=QPushButton('Use mesh point ID')
        use.clicked.connect(self.use_point)
        layout.addRow(use,self.point)
        from widgets.rendering.coordinate_picker import CoordinatePicker
        self.mesh=window.su2_base
        self.view=window.renderingView().view()
        self.picker=CoordinatePicker(self.view,self)
        self.pick=QPushButton('Pick on viewport')
        self.pick.clicked.connect(self.arm)
        self.picker.pointPicked.connect(self.picked)
        self.picker.armedChanged.connect(lambda on:self.pick.setText(
            'Cancel viewport pick' if on else 'Pick on viewport'))
        self.finished.connect(self.release)
        layout.addRow(self.pick)
        self.nearest=QLabel(wordWrap=True)
        layout.addRow(self.nearest)
        self.stride=QSpinBox()
        self.stride.setRange(1,2147483647)
        self.stride.setValue(max(1,int(self.api.session.case.get('HISTORY_WRT_FREQ_TIME','master').raw or 1)))
        layout.addRow('Write every N time steps',self.stride)
        layout.addRow(QLabel('These CSV and write settings affect all history fields. Use fixed physical time steps for acoustic analysis.', wordWrap=True))
        self.preview=QPlainTextEdit(readOnly=True)
        layout.addRow(self.preview)
        self.buttons=QDialogButtonBox(QDialogButtonBox.Apply | QDialogButtonBox.Cancel)
        self.buttons.rejected.connect(self.reject)
        self.buttons.button(QDialogButtonBox.Apply).clicked.connect(self.save)
        self.check=self.buttons.addButton('Preview changes',QDialogButtonBox.ActionRole)
        self.check.clicked.connect(self.review)
        layout.addRow(self.buttons)
        self.target.changed.connect(self.reset)
        self.name.textChanged.connect(self.reset)
        self.stride.valueChanged.connect(self.reset)
        self.reset()

    def reset(self,*args):
        self.preview.clear()
        self.nearest.clear()
        self.buttons.button(QDialogButtonBox.Apply).setEnabled(False)
        self.reviewed=None

    def current(self):
        if getattr(self.api.w,'su2_base',None) is self.mesh:
            return True
        self.release()
        self.reset()
        self.nearest.setText('Mesh changed. Reopen pressure probes.')
        return False

    def arm(self):
        if not self.current():
            return
        if self.picker.isArmed():
            self.release()
            return
        canvas=self.api.w.renderingView()
        if (self.view._mouseObserver is not self.view._originalMouseObserver or
                canvas._ui.ruler.isChecked() or canvas.pickMode()):
            self.nearest.setText('Finish the current viewport tool before picking.')
            return
        self.picker.arm()
        self.nearest.setText('Click the mesh in the viewport to select a point.')

    def release(self,*args):
        if self.picker.isArmed():
            if self.view._mouseObserver is self.picker._handler:
                self.picker.disarm()
            else:
                self.picker._handler=None
                self.picker.armedChanged.emit(False)

    def picked(self,x,y,z):
        try:
            match=self.api.execute('mesh.nearest_point',coordinates=[x,y,z])
        except ValueError as exc:
            self.nearest.setText(shown(exc))
            return
        self.point.setValue(match['point'])
        self.use_point()
        self.nearest.setText(f"Selected mesh point {match['point']} · snap distance {match['distance']:.7g}")

    def points(self):
        return mesh_scale.feet(self.mesh) if self.us else self.mesh

    def use_point(self):
        if not self.current():
            return
        xyz=self.points().GetPoint(self.point.value())
        self.target.fill(xyz[:self.dimension])

    def review(self):
        if not self.current():
            return
        self.reset()
        try:
            xyz=self.target.numbers()
            self.params=dict(probes=[dict(name=self.name.text().strip(),coordinates=xyz)],
                             stride=self.stride.value())
            plan=self.api.execute('monitors.pressure',**self.params)
            from .probes import nearest
            near=nearest(self.points(),xyz+[0.]*(3-self.dimension))
            self.nearest.setText(f"Nearest mesh point {near['point']} · distance {near['distance']:.7g} {'ft' if self.us else 'mesh units'}. Check the location before applying.")
            lines=[f"{k} = {v}" for k,v in plan['changes'].items()]
            self.preview.setPlainText(shown('\n'.join(lines+plan['warnings'])))
            self.reviewed=plan
            self.buttons.button(QDialogButtonBox.Apply).setEnabled(True)
        except Exception as exc:
            self.preview.setPlainText(shown(exc))

    def save(self):
        if not self.current():
            return
        try:
            if not self.reviewed or self.reviewed!=self.api.execute('monitors.pressure',**self.params):
                self.review()
                return
            self.api.execute('monitors.pressure',apply=True,**self.params)
            self.api.w.appendConsole('SU2 pressure probe added to CUSTOM_OUTPUTS and HISTORY_OUTPUT.\n')
            self.accept()
        except Exception as exc:
            self.reset()
            self.preview.setPlainText(shown(exc))


def open_pressure(page):
    import su2_results
    window=app.window
    if not su2_results.active(window) or len(window.su2_geometry[1].zones)!=1:
        QMessageBox.information(page,'SU2 pressure probes','Load a single-zone SU2 mesh first.')
        return
    if isinstance(page._dialog,PressureDialog) and page._dialog.isVisible():
        page._dialog.raise_()
        return
    page._dialog=PressureDialog(page,window)
    page._dialog.show()
