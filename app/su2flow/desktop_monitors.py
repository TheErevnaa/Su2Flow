"""Forms of the Monitors page: SU2 custom outputs, force coefficients and pressure probes."""
from PySide6.QtWidgets import QDialog,QFormLayout,QLabel,QLineEdit,QSpinBox,QPushButton,QDialogButtonBox,QPlainTextEdit,QMessageBox
from su2flow_ui.app import app
from .boundary_names import shown
from . import mesh_scale, monitor_kinds as kinds, monitor_reports as reports, monitor_window as parts, original_results as store
from .component_inputs import Components
from .desktop_api import Commands

# kind, menu text, tooltip. Kinds are those of the monitors.* API.
MENU=(('force','Forces…','Lift, drag, forces and moments on boundaries, as coefficients'),
      ('force_report','Force report…','One force or moment, in newtons or as a coefficient, also in a direction of your own'),
      ('mass_flow','Flow through boundaries…','Mass flow, and averages of pressure, temperature and more where the flow passes'),
      ('heat_flux','Heat flux…','Heat flow and highest heat flux on boundaries'),
      ('surface','Surface report…','Average, integral, deviation, uniformity or difference of any field on boundaries'),
      ('point','Point…','A field value at one point'),
      ('structure','Structure…','Stress, load and displacement of a structure'),
      ('rotor','Rotor and propeller…','Thrust, torque and figure of merit'),
      ('turbo','Turbomachinery…','Efficiency, pressure ratio and the state at each blade row'),
      ('solver','Solver values…','CFL number, time step and the work of the linear solver'),
      ('function','Formula…','An expression of other history outputs'))

SECTIONS={'force':'Forces','mass_flow':'On boundaries','point':'At a point','structure':'Of the whole case',
          'function':'From other outputs'}                                                  # headings before these kinds


def document():
    window=getattr(app,'window',None)
    return getattr(window,'su2_document',None)


def zones(kind=None):
    """Configurations a monitor can go in, each with its label."""
    doc=document()
    if doc is None:
        return []
    case=doc.session.case
    names={'master':'Whole case',**doc.session.zones()}
    return [(scope,names.get(scope,scope)) for scope in case.scopes()
            if kind is None or not (scope=='master' and case.zone_scopes())      # SU2 writes no monitor of that Master
            and (kind is None or not without(case,scope,kind))]


def without(case,scope,kind):
    """Why this configuration has no monitor of a kind, or ''."""
    return '' if kind=='function' else (kinds if kind in kinds.KINDS else reports).refusal(case,scope,kind)


def refusal(kind):
    if document() is None:
        return 'Load a case first.'
    if not zones(kind):
        case=document().session.case
        scope=(case.zone_scopes() or ['master'])[0]
        return without(case,scope,kind)
    if kind not in ('function',*kinds.PLAIN) and not store.loaded(app.window):
        return 'Load a mesh first.'
    return ''


def rows():
    doc=document()
    if doc is None:
        return []
    return kinds.rows(doc.session)


def title(row):
    return store.LABELS[row['type']] if row['type'] in kinds.KINDS else row['id']


def running():
    """Why nothing can change now, or ''. The run has its own copy of the case, and its charts follow these monitors."""
    job=getattr(getattr(app,'window',None),'su2_job',None)
    return 'The solver is running. Stop it, or wait for its end, to change the monitors.' if getattr(job,'active',False) else ''


def switch(row,on):
    doc=document()
    doc.sync()
    if refused:=running():
        raise ValueError(refused)
    store.enable(app.window,row['id'],on,row['scope'])
    doc.refresh()


def describe(row):
    case,scope=document().session.case,row['scope']
    if row['type'] in kinds.PLAIN:
        words={v.name:v.words for v in kinds.offered(case,scope,row['type'])}
        held=[words[v] for v in row['values']]
        text=', '.join(held[:2])+(f' and {len(held)-2} more' if len(held)>2 else '')
    elif row['type'] in kinds.KINDS:
        text=store.LABELS[row['type']]+' on '+reports.places(row['boundaries'])
    elif row['type'] in reports.KINDS:
        from .monitor_display import report
        text=reports.words(case,scope,report(row))
    elif row['type']=='function':
        text='Formula: '+row['expression']
    else:
        text=reports.field_words(case,scope,row['expression'])+' at ('+', '.join(str(t) for t in row['targets'])+')'
    if len(case.scopes())>1:
        text+=' · '+dict(zones()).get(scope,scope)
    return text


def outputs(row):
    """The hint of a row: where the values go."""
    used=[parts.WORDS[name][0] for name in parts.WORDS if row.get(name)]
    text='Output: '+(', '.join(used) or 'none')
    if row.get('stop'):
        text+='. Stops the run when it has settled'
    return text if row.get('enabled',True) else 'Switched off. '+text


def follow_plots():
    if getattr(app,'window',None) is not None:
        parts.follow_plots(app.window)


def follow(page):
    doc=document()
    if doc is not None and page not in doc.groups:
        doc.groups.append(page)


def remove(row):
    doc=document()
    doc.sync()
    if refused:=running():
        raise ValueError(refused)
    from .original_commands_more import remove_monitor
    done=remove_monitor(doc.session,row['id'],row['scope'])
    doc.refresh()
    return ' '.join(done['warnings'])


def open_monitor(page,kind,monitor=None):
    doc=document()
    reason='' if monitor and kind in kinds.KINDS and store.loaded(app.window) else refusal(kind) or (
        '' if monitor else running())
    try:
        if not reason and not running():
            doc.sync()
    except ValueError as exc:
        reason=str(exc)
    if reason:
        QMessageBox.information(page,'Monitor',shown(reason))
        return
    from .monitor_dialogs import MonitorDialog
    page._dialog=MonitorDialog(page,kind,monitor)
    page._dialog.open()


class PressureDialog(QDialog):
    def __init__(self,page,window):
        super().__init__(page)
        self.api=Commands(window)
        self.setWindowTitle('Pressure probes')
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
            self.api.w.appendConsole('Pressure probe added to CUSTOM_OUTPUTS and HISTORY_OUTPUT.\n')
            self.accept()
        except Exception as exc:
            self.reset()
            self.preview.setPlainText(shown(exc))


def open_pressure(page):
    import su2_results
    window=app.window
    if not su2_results.active(window) or len(window.su2_geometry[1].zones)!=1:
        QMessageBox.information(page,'Pressure probes','Load a single-zone mesh first.')
        return
    if isinstance(page._dialog,PressureDialog) and page._dialog.isVisible():
        page._dialog.raise_()
        return
    page._dialog=PressureDialog(page,window)
    page._dialog.show()
