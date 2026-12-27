"""Models > Turbulence for the RANS closures and the FEM LES subgrid models of SU2 8.6.0."""
from types import SimpleNamespace
from PySide6.QtCore import QEvent,QSize,Qt
from PySide6.QtWidgets import (QButtonGroup,QCheckBox,QComboBox,QDialog,QFormLayout,QFrame,QGroupBox,
                               QHBoxLayout,QLabel,QLineEdit,QPushButton,QRadioButton,QScrollArea,QSizePolicy,
                               QVBoxLayout,QWidget)
from core.su2model.codecs import codec_for
from su2flow_ui.base.model.model import Models
from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
from su2flow_ui.view.widgets.layout_sizing import VScrollArea
from su2flow_ui.view.widgets.resizable_dialog import ResizableDialog
from .boundary_names import shown
from .box_captions import BoxGrid
from .desktop_energy import document
from .desktop_walls import WallFunctions
from .desktop_config import MODELS,apply_widgets,decode
from .operating import flow_type,note_start,start_edits
from .plain_names import of,option
from .setting_combo import SettingCombo
from .zone_status import by_zone
from .turbulence import INPUTS,INTENSITY,check_options,correlations,number

LABELS={'inviscid':'Inviscid','laminar':'Laminar','SpalartAllmaras':'Spalart–Allmaras (SA)',
        'kOmegaSST':'k-ω SST'}
HYBRID={'NONE':'Off · RANS','SA_DES':'DES','SA_DDES':'Delayed DES','SA_ZDES':'Delayed DES, vorticity based scale',
        'SA_EDDES':'Delayed DES, shear layer adapted scale'}
DES='DES_CONST'
ROUGH='KIND_ROUGHSST_MODEL'
FAMILY=('QGroupBox { border: none; margin-top: 16px; font-weight: bold; } '
        'QGroupBox::title { subcontrol-origin: margin; left: 0px; padding: 0px; }')
def zone_state(case,scope):
    solver=str(case.get('SOLVER',scope).value or '').removeprefix('INC_')
    if solver=='RANS':
        model=case.get('KIND_TURB_MODEL',scope).value
        text=next((LABELS[k] for k,(_,key) in MODELS.items() if key==model and key!='NONE'),'no turbulence model')
        return text+(' + LM' if case.get('KIND_TRANS_MODEL',scope).value=='LM' else '')
    if solver=='FEM_LES':
        return 'FEM LES'
    return next((LABELS[k] for k,(kind,_) in MODELS.items() if kind==solver),'Off')


INLETS='MARKER_INLET_TURBULENT'


def unreadable(case,key):
    """The text of a line that is in the file and that the solver does not know, or None."""
    held=case.get(key)
    return str(held.raw or '') if held.is_set and held.value is None else None


def foreign_inlets(case,model):
    """The boundaries whose turbulence values do not fit the model. SA takes one value, SST two (CConfig.cpp 5977-5989)."""
    if model not in INPUTS:
        return []
    return [str(row.marker) for row in case.get(INLETS).value or () if len(row.values)!=len(INPUTS[model])]


class Column(VScrollArea):
    """The right column. It never gets narrower than its boxes, since it has no sideways scroll bar."""
    def eventFilter(self,watched,event):
        if watched is self.widget() and event.type() in (QEvent.LayoutRequest,QEvent.Show):
            self.setMinimumWidth(max(300,self.minimumSizeHint().width()))
        return super().eventFilter(watched,event)


def bind(page):
    item=page.su2_turbulence=page._items[Models.TURBULENCE]
    item.dialogClass=Turbulence
    def status():
        doc=document()
        if doc and doc.session.case.zone_scopes():
            return by_zone(doc.session.case,lambda scope:zone_state(doc.session.case,scope))
        state=decode(doc.session.case) if doc else None
        if not state:
            if doc and doc.session.case.get('SOLVER').value=='FEM_LES':
                return 'FEM LES · '+str(doc.session.case.get('KIND_SGS_MODEL').value)
            if doc and doc.session.case.get('SOLVER').value in ('HEAT_EQUATION','ELASTICITY'):
                return 'Off'                    # neither solver has a flow
            solver=doc.session.case.get('SOLVER').value if doc else None
            if solver in (None,'NONE'):
                return 'Choose the Flow Type first'
            return 'Choose SA or SST' if solver in ('RANS','INC_RANS') else 'Solver settings'
        lm=doc.session.case.get('KIND_TRANS_MODEL').value=='LM'
        return LABELS[state[2]]+(' + LM' if lm else '')
    item._load=status
    item.load()


class Turbulence(ResizableDialog):
    LAYOUT_VERSION=3

    def preferredSize(self):
        return QSize(1040,720)

    def contentSafeMinimumSize(self):
        return QSize(860,600)

    def __init__(self,parent):
        doc=document()
        try:
            doc.current()
            message=''
        except ValueError as exc:
            message=str(exc)
        super().__init__(parent)
        self.setObjectName('TurbulenceModelDialog')
        self.setWindowTitle('Viscous model')
        self.original=doc.session.case
        self.state=decode(self.original)
        self.build()
        self.fem=self.original.get('SOLVER').value=='FEM_LES'
        if self.fem and not message:
            self.setup_fem(doc)
            return
        self.family('Basic',[(k,LABELS[k]) for k in ('inviscid','laminar')])
        self.family('RANS',[(k,LABELS[k]) for k in ('SpalartAllmaras','kOmegaSST')])
        if not self.state and self.original.get('SOLVER').value in ('RANS','INC_RANS'):
            self.state=(flow_type(self.original),bool(self.original.get('TIME_DOMAIN').value),None)  # still to choose
        if message or not self.state:
            if not message:
                from .desktop_general import link
                empty=self.original.get('SOLVER').value in (None,'NONE')
                message=('Choose the Flow Type on the General page first.' if empty else
                         'Use More settings for this solver or multizone configuration.')
                if self.original.get('SOLVER').value in ('HEAT_EQUATION','ELASTICITY'):
                    message='This solver has no turbulence model.'
                else:
                    self.go.setText(link('general','Open General') if empty else
                                    link('master/KIND_TURB_MODEL','Open More settings of Models'))
                    self.go.show()
            self.error.setText(message)
            self._ui.ok.setEnabled(False)
            self._resetButton.setEnabled(False)
            self.selector.setEnabled(False)
            self._ui.ok.setToolTip(self.error.text())
            self._resetButton.setToolTip(self.error.text())
            return
        self.inputs={}
        self.checks={}
        self.panels={}
        for model,fields in INPUTS.items():
            panel=self.panels[model]=QGroupBox('Free stream and corrections')
            form=QFormLayout(panel)
            form.setRowWrapPolicy(QFormLayout.WrapLongRows)
            if model=='SST':
                pair=BoxGrid()
                form.addRow('Free stream',pair)
            for field,(label,_) in fields.items():
                value=self.original.get(field).value
                box=self.inputs[field]=QLineEdit(str(float(value)) if value is not None else '')
                box.setObjectName(field)
                box.setAccessibleName(label)
                box.setToolTip(label+' · positive and finite\n'+field)
                if model!='SST':
                    form.addRow(label,box)
                box.textChanged.connect(self.update_preview)
            if model=='SST':
                boxes=[self.inputs[field] for field in fields]
                pair.place(boxes,['Intensity (fraction) >\xa00' if field==INTENSITY else 'Viscosity ratio >\xa00' for field in fields])
                for box,caption in zip(boxes,pair.captions):
                    caption.setToolTip(box.toolTip())
            key=model+'_OPTIONS'
            current=self.original.get(key).value or ()
            choices=self.checks[model]={}
            for value in doc.session.options(key):
                if value=='NONE':
                    continue
                words,code=option(key,value)
                check=choices[value]=QCheckBox(words)
                check.setToolTip(code)
                check.setChecked(value in current)
                check.toggled.connect(self.update_preview)
                form.addRow(check)
        self.extra(doc)
        self.transition=QGroupBox('Transition')
        layout=QFormLayout(self.transition)
        layout.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.lm=QCheckBox('Langtry–Menter')
        self.lm.setChecked(self.original.get('KIND_TRANS_MODEL').value=='LM')
        if unreadable(self.original,'KIND_TRANS_MODEL') is not None:
            self.lm.setTristate(True)                       # neither on nor off until the user decides
            self.lm.setCheckState(Qt.PartiallyChecked)
            self.lm.checkStateChanged.connect(self.decided)       # toggled is silent from undecided to on
        layout.addRow(self.lm)
        self.correlation=SettingCombo('',of('LM_OPTIONS'))
        flags=self.original.get('LM_OPTIONS').value or ()
        selected=correlations(flags)
        self.correlation.addItem('Default','DEFAULT')
        for name in doc.session.options('LM_OPTIONS'):
            if name not in ('NONE','DEFAULT','LM2015'):
                self.correlation.addItem(option('LM_OPTIONS',name)[0],name)
        if len(selected)>1:
            self.correlation.addItem('Resolve multiple correlations',None)
            self.correlation.setCurrentIndex(self.correlation.count()-1)
        elif selected:
            self.correlation.setCurrentIndex(self.correlation.findData(next(iter(selected))))
        layout.addRow('Correlation',self.correlation)
        self.lm2015=QCheckBox('LM2015 (3D only)')
        self.lm2015.setChecked('LM2015' in flags)
        if 'LM2015' not in flags and self.is_2d():
            from .button_state import state
            state(self.lm2015,'LM2015 needs a 3D mesh. This mesh is 2D.')
        layout.addRow(self.lm2015)
        self.sa_intensity=QLineEdit(self.inputs[INTENSITY].text())
        self.sa_intensity.setToolTip(self.inputs[INTENSITY].toolTip())
        layout.addRow('Turbulence intensity (fraction)',self.sa_intensity)
        self.sa_intensity.textChanged.connect(self.inputs[INTENSITY].setText)
        self.inputs[INTENSITY].textChanged.connect(self.sa_intensity.setText)
        self.lm.toggled.connect(self.show_settings)
        self.lm2015.toggled.connect(self.show_settings)
        self.correlation.currentIndexChanged.connect(self.update_preview)
        # The order on screen: transition, the inputs of the closure, walls and the summary.
        self.add(self.transition)
        for panel in reversed(tuple(self.panels.values())):
            self.add(panel)
        self.walls=WallFunctions(self.original,self)
        self.add(self.walls)
        for _,combo,_ in self.walls.rows:
            combo.currentIndexChanged.connect(self.update_preview)
        for box in self.walls.boxes.values():
            box.textChanged.connect(self.update_preview)
        self.written()
        self.group.buttonClicked.connect(self.show_settings)
        if self.state[2]:
            self.buttons[self.state[2]].setChecked(True)
        self.show_settings()

    def build(self):
        """Models on the left, the settings of the selected model on the right."""
        outer=QVBoxLayout(self)
        content=QHBoxLayout()
        content.setSpacing(12)
        outer.addLayout(content,1)
        left=QVBoxLayout()
        content.addLayout(left,3)
        self.caption=QLabel('SU2 8.6.0 · Finite-volume flow')
        left.addWidget(self.caption)
        self.selector=QGroupBox('Model')
        box=QVBoxLayout(self.selector)
        inside=QWidget()
        self.families=QVBoxLayout(inside)
        self.families.setContentsMargins(0,0,0,0)
        self.families.addStretch()
        area=QScrollArea()
        area.setFrameShape(QFrame.NoFrame)
        area.setWidgetResizable(True)
        area.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding)
        area.setWidget(inside)
        area.viewport().setAutoFillBackground(False)
        inside.setAutoFillBackground(False)
        box.addWidget(area)
        left.addWidget(self.selector,1)
        self.group=QButtonGroup(self)
        self.buttons={}
        settings=QWidget()
        self.right=QVBoxLayout(settings)
        self.right.setContentsMargins(0,0,0,0)
        self.heading=QLabel('Viscous model')
        font=self.heading.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF()*1.15)
        self.heading.setFont(font)
        self.right.addWidget(self.heading)
        self.error=QLabel()
        self.error.setWordWrap(True)
        self.right.addWidget(self.error)
        from .desktop_general import Links
        self.go=Links()
        self.go.hide()
        self.go.linkActivated.connect(self.follow)
        self.right.addWidget(self.go)
        self.notice=QLabel()
        self.notice.setObjectName('su2_turbulence_notice')
        self.notice.setWordWrap(True)
        self.notice.hide()
        self.right.addWidget(self.notice)
        self.right.addStretch()
        self.scroll=Column(self)
        self.scroll.setWidget(settings)
        self.scroll.setMinimumWidth(300)
        content.addWidget(self.scroll,2)
        row=QHBoxLayout()
        row.addStretch()
        self._resetButton=QPushButton('Reset to Defaults')
        self._resetButton.setObjectName('reset')
        self._resetButton.setToolTip('Restore the visible closure inputs and corrections.')
        ok,cancel=QPushButton('OK'),QPushButton('Cancel')
        ok.setObjectName('ok')
        cancel.setObjectName('cancel')
        ok.setDefault(True)
        for button in (self._resetButton,ok,cancel):
            row.addWidget(button)
        outer.addLayout(row)
        self._ui=SimpleNamespace(ok=ok,cancel=cancel)
        self._resetButton.clicked.connect(self._resetToDefaults)
        ok.clicked.connect(self._accept)
        cancel.clicked.connect(self.reject)

    def add(self,widget):
        self.right.insertWidget(self.right.count()-1,widget)

    def family(self,title,entries):
        box=QGroupBox(title)
        box.setStyleSheet(FAMILY)
        layout=QVBoxLayout(box)
        for key,label in entries:
            button=self.buttons[key]=QRadioButton(label)
            button.setObjectName(key)
            button.setToolTip('SU2 8.6.0 · '+label)
            layout.addWidget(button)
            self.group.addButton(button)
        self.families.insertWidget(self.families.count()-1,box)

    def written(self):
        group=CollapsibleGroup('What will be written','turbulenceWhatWillBeWritten',self)
        self.summary=QLabel()
        self.summary.setWordWrap(True)
        group.setBodyWidget(self.summary)
        self.add(group)

    def setup_fem(self,doc):
        self.caption.setText('SU2 8.6.0 · Finite-element LES')
        self.heading.setText('LES wall treatment')
        self.family('Subgrid model',[(k,option('KIND_SGS_MODEL',k)[0]) for k in doc.session.options('KIND_SGS_MODEL')])
        current=self.original.get('KIND_SGS_MODEL').value
        if current in self.buttons:
            self.buttons[current].setChecked(True)
        self.walls=WallFunctions(self.original,self)
        self.add(self.walls)
        self.written()
        self.group.buttonClicked.connect(self.update_preview)
        for combo,boxes in self.walls.details.items():
            combo.currentIndexChanged.connect(self.update_preview)
            for box in boxes:
                box.textChanged.connect(self.update_preview)
        self._resetButton.setToolTip('Restore the imported LES selection and wall treatment.')
        self.update_preview()

    def extra(self,doc):
        """The detached eddy forms of SA and the rough wall forms of SST."""
        form=self.panels['SA'].layout()
        self.hybrid=QComboBox()
        self.hybrid.setObjectName('HYBRID_RANSLES')
        self.hybrid.setToolTip('Detached eddy simulation with Spalart–Allmaras\nHYBRID_RANSLES')
        for key in doc.session.options('HYBRID_RANSLES'):
            self.hybrid.addItem(HYBRID.get(key,key),key)
        if unreadable(self.original,'HYBRID_RANSLES') is not None:
            self.hybrid.addItem('Choose a value',None)
        self.hybrid.setCurrentIndex(self.hybrid.findData(self.original.get('HYBRID_RANSLES').value))
        form.addRow('RANS–LES',self.hybrid)
        value=self.original.get(DES).value
        self.des=QLineEdit('' if value is None else str(float(value)))
        self.des.setObjectName(DES)
        self.des.setAccessibleName('DES constant')
        self.des.setToolTip('DES constant · positive and finite\n'+DES)
        form.addRow('DES constant',self.des)
        self.hybrid.currentIndexChanged.connect(self.show_settings)
        self.des.textChanged.connect(self.update_preview)
        self.rough=QComboBox()
        self.rough.setObjectName(ROUGH)
        self.rough.setToolTip('Wall condition of SST on walls that have a roughness height\n'+ROUGH)
        for key in doc.session.options(ROUGH):
            self.rough.addItem(option(ROUGH,key)[0],key)
        if unreadable(self.original,ROUGH) is not None:
            self.rough.addItem('Choose a value',None)
        self.rough.setCurrentIndex(self.rough.findData(self.original.get(ROUGH).value))
        self.rough.currentIndexChanged.connect(self.update_preview)
        self.panels['SST'].layout().addRow('Rough walls',self.rough)

    def selection(self):
        return next((k for k,b in self.buttons.items() if b.isChecked()),None)

    def follow(self,target):
        from .desktop_general import follow
        window=document().window
        self.reject()
        follow(window,target)

    def show_settings(self,*args):
        key=self.selection()
        model=MODELS[key][1] if key else None
        self.heading.setText('Settings for '+LABELS[key] if key else 'Viscous model')
        for name,panel in self.panels.items():
            panel.setVisible(name==model)
        self.walls.setVisible(model in INPUTS or bool(self.original.get("MARKER_WALL_FUNCTIONS").value) or self.walls.standard())
        self.transition.setVisible(model in INPUTS)
        self.panels['SA'].layout().setRowVisible(self.des,self.hybrid.currentData() not in (None,'NONE'))
        form=self.transition.layout()
        for box in (self.correlation,self.lm2015):
            form.setRowVisible(box,self.lm.checkState()==Qt.Checked)
        form.setRowVisible(self.sa_intensity,self.lm.checkState()==Qt.Checked and model=='SA')
        default='MALAN' if model=='SA' else 'MENTER_LANGTRY'
        self.correlation.setItemText(0,'Default · '+default)
        self.lm2015.setEnabled(not self.is_2d() or self.lm2015.isChecked())
        self._resetButton.setEnabled(model in INPUTS)
        self.update_preview()

    def decided(self,*_):
        self.lm.setTristate(False)
        self.show_settings()

    def is_2d(self):
        geometry=getattr(document().window,'su2_geometry',None)
        return bool(geometry and len(geometry[1].zones)==1 and geometry[1].zones[0].ndime==2)

    def _resetToDefaults(self):
        if self.fem:
            key=self.original.get('KIND_SGS_MODEL').value
            if key in self.buttons:
                self.buttons[key].setChecked(True)
            self.walls.reset()
            self.update_preview()
            return
        self.walls.reset()
        if self.lm.isChecked():
            self.inputs[INTENSITY].setText('0.05')
        self.lm.setChecked(False)
        self.correlation.setCurrentIndex(0)
        self.lm2015.setChecked(False)
        model=MODELS[self.selection()][1]
        for field,(_,value) in INPUTS.get(model,{}).items():
            self.inputs[field].setText(str(value))
        for check in self.checks.get(model,{}).values():
            check.setChecked(False)
        if model=='SA':
            self.hybrid.setCurrentIndex(self.hybrid.findData('NONE'))
            self.des.setText('0.65')
        elif model=='SST':
            self.rough.setCurrentIndex(self.rough.findData('WILCOX1998'))

    def input_number(self,label,box):
        try:
            return number(label,box.text())
        except ValueError:
            self.invalid_input=box
            raise

    def readable(self,key,label,chosen):
        """Keep a line that the solver does not know until the user has chosen its new value."""
        text=unreadable(self.original,key)
        if text is not None and not chosen:
            raise ValueError(f'{label} is {text} in the file. The solver does not know this value. Choose the value you want '
                             f'for {label} before applying.')

    def values(self):
        self.invalid_input=None
        if self.fem:
            if not any(b.isChecked() for b in self.buttons.values()):
                raise ValueError('Select an LES subgrid model.')
            return dict(KIND_SGS_MODEL=self.selection(),**self.walls.values(False))
        if not self.selection():
            raise ValueError('Choose SA or SST for this RANS case, or another model.')
        solver,model=MODELS[self.selection()]
        values={'SOLVER':('' if self.state[0] else 'INC_')+solver,'KIND_TURB_MODEL':model}
        if model in INPUTS:
            self.readable('KIND_TRANS_MODEL','Transition',self.lm.checkState()!=Qt.PartiallyChecked)
        active=model in INPUTS and self.lm.isChecked()
        values['KIND_TRANS_MODEL']='LM' if active else 'NONE'
        if active:
            corr=self.correlation.currentData()
            if unreadable(self.original,'LM_OPTIONS') is not None:
                raise ValueError('Review LM_OPTIONS under More settings before applying.')
            if not corr:
                raise ValueError('Select one transition correlation.')
            if self.lm2015.isChecked() and self.is_2d():
                raise ValueError('Clear LM2015 for a two-dimensional mesh.')
            flags=['LM2015'] if self.lm2015.isChecked() else []
            if corr!='DEFAULT':
                flags.append(corr)
            elif 'DEFAULT' in (self.original.get('LM_OPTIONS').value or ()):
                flags.append('DEFAULT')
            values['LM_OPTIONS']=flags
            if model=='SA':
                values[INTENSITY]=self.input_number('Transition intensity',self.sa_intensity)
        if model in INPUTS:
            for field,(label,_) in INPUTS[model].items():
                values[field]=self.input_number(label,self.inputs[field])
            options=[name for name,box in self.checks[model].items() if box.isChecked()]
            decoded=self.original.get(model+'_OPTIONS')
            if decoded.read_only or (decoded.is_set and decoded.value is None):
                raise ValueError('Review '+model+'_OPTIONS under More settings before applying.')
            check_options(model,options)
            values[model+'_OPTIONS']=options
            if model=='SA':
                self.readable('HYBRID_RANSLES','RANS–LES',self.hybrid.currentData())
                values['HYBRID_RANSLES']=self.hybrid.currentData()
                if self.hybrid.currentData()!='NONE':
                    values[DES]=self.input_number('DES constant',self.des)
            else:
                self.readable(ROUGH,'Rough walls',self.rough.currentData())
                values[ROUGH]=self.rough.currentData()
        if model!='SA' and self.original.get('HYBRID_RANSLES').value!='NONE':
            values['HYBRID_RANSLES']='NONE'  # Only the SA solver computes the DES length (CTurbSASolver.cpp 1023).
        values.update(self.walls.values(model in INPUTS))
        return values

    def update_preview(self,*args):
        if not hasattr(self,'summary'):
            return
        lost=self.lost_inlets()
        self.notice.setText(f'The turbulence values of {", ".join(lost)} belong to another model and do not fit this one. OK removes '
                            'them, and the free stream values act there. Enter new values for these inlets in Boundary Conditions.' if lost else '')
        self.notice.setVisible(bool(lost))
        try:
            values=self.values()
        except ValueError as exc:
            self.error.setText(shown(exc))
            self.summary.clear()
            return
        self.error.clear()
        lines=[]
        for key,value in values.items():
            spec=self.original.table.get(key)
            raw=codec_for(spec).encode(tuple(value) if isinstance(value,list) else value,spec)
            lines.append(key+' = '+raw)
        if lost:
            lines.append(f'{INLETS} is removed ({", ".join(lost)})')
        self.summary.setText(shown('\n'.join(lines)))

    def lost_inlets(self):
        return [] if self.fem or not self.selection() else foreign_inlets(self.original,MODELS[self.selection()][1])

    def _accept(self):
        doc=document()
        if doc.pending or doc.session.case is not self.original:
            self.error.setText('Settings changed. Cancel and reopen Viscous model.')
            return
        try:
            changes=[]
            for key,value in self.values().items():
                before=self.original.get(key).value
                if isinstance(value,list):
                    if set(value)==set(before or ())-{'NONE'}:
                        continue
                elif value==before:
                    continue
                changes.append(dict(key=key,value=value))
            if self.lost_inlets():
                changes.append(dict(key=INLETS,unset=True))
            if changes:
                solver=next((row['value'] for row in changes if row['key']=='SOLVER'),None)
                start=start_edits(self.original,solver) if solver else []
                doc.session.apply_fields(changes+start)
                if start:
                    note_start(doc.session.case,start)
                state=decode(doc.session.case)
                try:
                    apply_widgets(doc.window,state)
                except Exception:
                    doc.session.history()
                    apply_widgets(doc.window,decode(self.original))
                    raise
                doc.bound=state
                doc.loaded=True
                doc.refresh()
        except ValueError as exc:
            self.error.setText(shown(exc))
            if self.invalid_input is not None:
                self.invalid_input.setFocus()
                self.invalid_input.selectAll()
                self.scroll.ensureWidgetVisible(self.invalid_input)
            elif not self.walls.problem.isHidden():
                self.walls.setCollapsed(False)
                box=self.walls.invalid
                if box is not None:
                    box.setFocus()
                    box.selectAll()
                self.scroll.ensureWidgetVisible(box if box is not None else self.walls.problem)
            else:
                self.scroll.ensureWidgetVisible(self.error)
            return
        QDialog.accept(self)

