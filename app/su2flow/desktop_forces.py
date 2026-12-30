"""General-page SU2 source terms and operating conditions."""
from PySide6.QtCore import Qt,QSignalBlocker
from PySide6.QtWidgets import QCheckBox,QComboBox,QFormLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,QWidget
from .boundary_names import shown
from .numeric_fields import NumericDraft,components
from .plain_names import of
from .desktop_general import Links,document,follow,populate
from .setting_combo import SettingCombo
from .value_names import unit_text
from .field_errors import changes,watch

from .operating import VARIABLE,initialization

VECTOR='BODY_FORCE_VECTOR'


class Operating:
    def __init__(self,page):
        self.page=page
        self.fields={}
        self.forms={}
        ui=page._ui
        forces,conditions=ui.formLayout,ui.formLayout_2
        conditions.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.notice=QLabel(wordWrap=True)
        self.notice.setTextFormat(Qt.PlainText)
        self.add(forces,'GRAVITY_FORCE','',QCheckBox('Standard gravity'))
        self.add(forces,'BODY_FORCE','',QCheckBox('Custom body force'))
        vector=QWidget()
        layout=QHBoxLayout(vector)
        layout.setContentsMargins(0,0,0,0)
        self.axes=[]
        for axis in 'XYZ':
            box=QLineEdit()
            box.setMinimumWidth(38)
            box.setObjectName('general_'+VECTOR+'_'+axis)
            box.setAccessibleName('Acceleration '+axis)
            watch(box,'SU2 name: '+VECTOR)
            box.textEdited.connect(self.edit_vector)
            box.editingFinished.connect(lambda b=box:self.apply(VECTOR,b))
            layout.addWidget(QLabel(axis))
            layout.addWidget(box,1)
            self.axes.append(box)
        self.unit=QLabel()
        layout.addWidget(self.unit)
        self.add(forces,VECTOR,'Acceleration',vector)
        self.offered=QWidget()                  # the direction a .foammesh file gives
        row=QHBoxLayout(self.offered)
        row.setContentsMargins(0,0,0,0)
        self.offer_text=QLabel(wordWrap=True)
        self.offer_text.setObjectName('gravityOfferText')
        self.offer_button=QPushButton('Point gravity this way')
        self.offer_button.setObjectName('applyGravityOffer')
        self.offer_button.setToolTip('Fill X, Y and Z with this direction. The magnitude stays.\nSU2 name: '+VECTOR)
        self.offer_button.clicked.connect(self.offer)
        row.addWidget(self.offer_text,1)
        row.addWidget(self.offer_button)
        forces.addRow(self.offered)
        self.add(forces,'INC_DENSITY_MODEL','Density Model',SettingCombo('INC_DENSITY_MODEL',of('INC_DENSITY_MODEL')))
        self.add(forces,'THERMAL_EXPANSION_COEFF','Expansion',QLineEdit())
        self.line=Links()                       # in place of the boxes that the window of a far-field boundary has
        self.line.setObjectName('su2_operating_link')
        self.line.linkActivated.connect(lambda target:follow(page.window(),target))
        conditions.addRow(self.line)
        self.add(conditions,'INIT_OPTION','Initialize From',SettingCombo('INIT_OPTION',of('INIT_OPTION')))
        self.add(conditions,'REYNOLDS_NUMBER','Reynolds Number',QLineEdit())
        self.add(conditions,'REYNOLDS_LENGTH','Reynolds Length',QLineEdit())
        self.add(conditions,'FREESTREAM_PRESSURE','Freestream Pressure',QLineEdit())
        self.add(conditions,'FLUID_MODEL','Fluid Model',SettingCombo('FLUID_MODEL',of('FLUID_MODEL')))
        self.add(conditions,'INIT_OPTION_INC','Initialize From',SettingCombo('INIT_OPTION_INC',of('INIT_OPTION_INC')))
        self.add(conditions,'INC_DENSITY_INIT','Initial Density',QLineEdit())
        self.add(conditions,'THERMODYNAMIC_PRESSURE','Operating Pressure',QLineEdit())
        forces.addRow(self.notice)

    def add(self,form,key,title,widget):
        self.fields[key]=widget
        self.forms[key]=form
        widget.setObjectName('general_'+key)
        widget.setToolTip('SU2 name: '+key)
        widget.setProperty('title',title)
        if title:
            form.addRow(title,widget)
        else:
            form.addRow(widget)
        if isinstance(widget,QComboBox):
            widget.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            widget.setMinimumContentsLength(8)
            widget.activated.connect(lambda _:self.select(key,widget.currentData()))
        elif isinstance(widget,QCheckBox):
            widget.clicked.connect(lambda state:self.select(key,'YES' if state else 'NO'))
        elif isinstance(widget,QLineEdit):
            widget.setAccessibleName(title)
            watch(widget,'SU2 name: '+key)
            widget.textEdited.connect(lambda text:self.stage(key,text))
            widget.editingFinished.connect(lambda:self.apply(key,widget))

    def stage(self,key,text):
        doc=document()
        old=doc.session.case.get(key)
        original=old.raw if old.is_set else ''
        if key==VECTOR:
            original=NumericDraft(components(original))
        self.page.su2_parameters.stage('master',key,text,original)

    def select(self,key,value):
        self.stage(key,value)
        self.apply(key,self.fields[key])

    def apply(self,key,widget):
        doc=document()
        if ('master',key) not in doc.pending:
            return
        try:
            doc.current()
        except (ValueError,ArithmeticError) as exc:
            self.notice.setText(shown(exc))
            self.notice.show()
            if isinstance(widget,QLineEdit):
                widget.selectAll()

    def edit_vector(self,*_):
        self.stage(VECTOR,NumericDraft(tuple(b.text() for b in self.axes)))

    def look(self):
        """Read the direction a .foammesh file gives, for the row that offers it."""
        from su2flow_ui.mesh.handoff_items import gravityOffer
        offer=gravityOffer([b.text() for b in self.axes],us=document().session.case.get('SYSTEM_MEASUREMENTS').value=='US')
        self.offer_text.setText(shown(offer['text'] if offer else ''))
        return offer

    def offer(self):
        offer=self.look()
        if offer:
            for box,value in zip(self.axes,offer['vector'],strict=True):
                box.setText(value)
            self.edit_vector()
            self.apply(VECTOR,self.axes[0])

    def refresh(self,doc,advanced,compressible):
        page=self.page
        page._ui.gravity.setVisible(not advanced)
        page._ui.groupBox_2.setVisible(not advanced)
        if advanced:
            return
        session=doc.session
        case=session.case
        def get(key):                           # a choice that waits for a refused box is shown, not the old one
            value=case.get(key).value
            waiting=doc.pending.get(('master',key))
            if not isinstance(waiting,str) or not waiting:
                return value
            return waiting=='YES' if isinstance(value,bool) else waiting
        from .far_field import elsewhere,summary
        there,moved=elsewhere(doc,'master'),[]
        def show(key,visible=True):
            box=self.fields[key]
            if visible and key in there:
                moved.append(key)
                visible=False
            self.forms[key].setRowVisible(box,visible)
            return box
        def toggle(key,visible,enabled):
            box=show(key,visible)
            with QSignalBlocker(box):
                box.setChecked(bool(get(key)))
                box.setEnabled(enabled)
        def combo(key,visible,choices,current=None):
            box=show(key,visible)
            if visible:
                state=session.field(key)['selection']
                if ('master',key) in doc.pending:
                    current=get(key)
                elif current is None or state['kind']=='retained':
                    current=state['display']
                offered=set(session.options(key))
                available=[v for v in choices if v in offered]
                retained=state['kind']=='retained' or bool(current and current not in available)
                reason=key+('\n'+state['reason'] if state['reason'] else '')
                populate(box,available,current,True,reason,retained)
                box.updateGeometry()
        system='us' if get('SYSTEM_MEASUREMENTS')=='US' else 'si'
        def unit(key):
            return unit_text(session.schema.get(key).unit[system])
        def scalar(key,visible):
            box=show(key,visible)
            if visible:
                label=self.forms[key].labelForField(box)
                label.setText(box.property('title')+(' ('+unit(key)+')' if session.schema.get(key).unit else ''))
                value=case.get(key)
                text=doc.pending.get(('master',key),value.raw if value.is_set else '')
                if box.text()!=text:
                    box.setText(text)
                box.setPlaceholderText('Default '+str(float(value.value)) if not value.is_set else '')
        body=bool(get('BODY_FORCE'))
        gravity=bool(get('GRAVITY_FORCE'))
        model=get('INC_DENSITY_MODEL')
        buoyant=not compressible and model=='BOUSSINESQ'
        variable=not compressible and model=='VARIABLE'
        flamelet=not compressible and model=='FLAMELET'
        toggle('GRAVITY_FORCE',compressible or gravity,gravity or not body)
        toggle('BODY_FORCE',True,body or not (gravity or buoyant))
        show(VECTOR,body)
        self.unit.setText(unit(VECTOR))
        if body:
            saved=case.get(VECTOR)
            pending=doc.pending.get(('master',VECTOR))
            values=pending.entries if pending is not None else components(saved.raw)
            if not values and not saved.is_set:
                values=tuple(str(float(v)) for v in saved.value)
            for i,box in enumerate(self.axes):
                text=values[i] if i<len(values) else ''
                if box.text()!=text:
                    box.setText(text)
        self.offered.setVisible(body and bool(self.offer_text.text()))
        combo('INC_DENSITY_MODEL',not compressible,
              [v for v in session.options('INC_DENSITY_MODEL') if not body or v!='BOUSSINESQ'])
        scalar('THERMAL_EXPANSION_COEFF',buoyant)
        viscous=compressible and get('SOLVER')!='EULER'
        reynolds=viscous and get('INIT_OPTION')=='REYNOLDS'
        combo('INIT_OPTION',viscous,['REYNOLDS','TD_CONDITIONS'])
        scalar('REYNOLDS_NUMBER',reynolds)
        scalar('REYNOLDS_LENGTH',reynolds)
        scalar('FREESTREAM_PRESSURE',compressible and (not reynolds or get('FREESTREAM_OPTION')=='DENSITY_FS'))
        fluid=get('FLUID_MODEL')
        combo('FLUID_MODEL',variable or flamelet,VARIABLE if variable else ['FLUID_FLAMELET'])
        init=initialization(case)
        conflict=not compressible and not variable and not flamelet and init=='OPERATING_PRESSURE'
        combo('INIT_OPTION_INC',variable or conflict,['DENSITY_INIT','OPERATING_PRESSURE'],init)
        scalar('INC_DENSITY_INIT',not compressible and not flamelet and (not variable or init=='DENSITY_INIT'))
        seed=variable and init=='DENSITY_INIT' and case.is_set('THERMODYNAMIC_PRESSURE')
        scalar('THERMODYNAMIC_PRESSURE',flamelet or seed or (variable and init=='OPERATING_PRESSURE'))
        self.line.setText(summary(doc,moved))
        self.forms['INIT_OPTION'].setRowVisible(self.line,bool(moved))
        notes=[]
        if doc.pending:
            wrong=[box.property('su2_error') for box in (*self.fields.values(),*self.axes) if box.property('su2_error')]
            notes.append(' '.join([*wrong[:1],changes(doc.pending)+' not applied yet.']))
        if seed:
            notes.append('Use positive operating pressure. The solver rescales it to match initial density.')
        if flamelet:
            notes.append('The flamelet table supplies density. Operating pressure is used for thermodynamic properties.')
        if gravity and not compressible:
            notes.append('Imported standard gravity is inactive here. Clear it to use a body force.')
        if body and (gravity or buoyant):
            notes.append('Choose only one force source.')
        if buoyant:
            notes.append('Boussinesq uses the energy equation and gravity along −Y in 2D or −Z in 3D.')
        if variable and fluid not in VARIABLE:
            notes.append('Select a compatible variable-density fluid under Operating Conditions.')
        if conflict:
            notes.append('Choose Initial Density under Operating Conditions for constant density.')
        self.notice.setText(shown('\n'.join(notes)))
        self.notice.setVisible(bool(notes))

