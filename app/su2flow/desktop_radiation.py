"""Models > Radiation for the P1 model of SU2 8.6.0 and the volumetric heat source."""
from PySide6.QtCore import QSize,Qt
from PySide6.QtWidgets import (QButtonGroup,QComboBox,QDialog,QDialogButtonBox,QFormLayout,QGroupBox,QHeaderView,
    QLabel,QLineEdit,QRadioButton,QTableWidget,QTableWidgetItem,QTabWidget,QVBoxLayout,QWidget)
from su2flow_ui.base.model.model import Models
from su2flow_ui.view.setup.models.themed_style import themedStyle
from su2flow_ui.view.theming import status_colors
from su2flow_ui.view.widgets.layout_sizing import (ResponsiveGridWidget,VScrollArea,configure_form_layout,
    configure_responsive_tabs)
from su2flow_ui.view.widgets.resizable_dialog import ResizableDialog
from . import wall_radiation
from .boundary_names import label as named,shown
from .field_errors import plain,refused,summary,watch
from .value_ranges import box_problem
from .desktop_model_checks import ModelChecks
from .desktop_energy import document
from .radiation import COEFFS,EMISSION,SOLVERS,audit,check_number,markers
from .operating import energy
from .zone_status import by_zone
from .heat_source import KEYS


def bind(page):
    item=page.su2_radiation=page._items[Models.RADIATION]
    item.dialogClass=P1Dialog
    def status():
        doc=document()
        if not doc:
            return '—'
        case=doc.session.case
        def state(scope):
            model=case.get('RADIATION_MODEL',scope).value
            return 'Off' if model=='NONE' else str(model)
        return by_zone(case,state) if case.zone_scopes() else state('master')
    item._load=status
    item.load()


def muted(label,indent=''):
    label.setWordWrap(True)
    themedStyle(label,lambda: f'color: {status_colors.muted()}; {indent}')
    return label


class P1Dialog(ResizableDialog):
    LAYOUT_VERSION=2
    MODEL,BOUNDARIES,NUMERICS,CHECKS=range(4)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowTitle('Radiation Model')
        self._build()
        self._p1Radio.toggled.connect(self._updateTabStates)
        self.tabs.currentChanged.connect(self.preview)
        self._load()
        self._allowCompactTopLevelResize()

    def preferredSize(self):
        return QSize(820,720)

    def contentSafeMinimumSize(self):
        return QSize(680,560)

    def _build(self):
        outer=QVBoxLayout(self)
        self.error=QLabel()
        self.error.setWordWrap(True)
        self.tabs=QTabWidget()
        self.tabs.setObjectName('radiationTabs')
        outer.addWidget(self.tabs)
        outer.addWidget(self.error)
        choice=QGroupBox('Radiation Model')
        layout=QVBoxLayout(choice)
        self._offRadio=QRadioButton('Off — No radiation')
        self._offRadio.setObjectName('offRadio')
        self._p1Radio=QRadioButton('P1 — Diffusion approximation')
        self._p1Radio.setObjectName('p1Radio')
        group=QButtonGroup(self)
        for button in (self._offRadio,self._p1Radio):
            group.addButton(button)
            layout.addWidget(button)
        layout.addWidget(muted(QLabel('Best for optically thick media (τ > 3). Diffuse surfaces only.'),
                               'margin-left: 20px;'))
        self._infoLabel=muted(QLabel(),'padding: 4px;')
        self._absorptionPanel=QGroupBox('P1 properties')
        self._absorptionPanel.setObjectName('absorptionPanel')
        configure_form_layout(QFormLayout(self._absorptionPanel),wrap=True)
        columns=ResponsiveGridWidget(breakpoint=700)
        self._right=None
        for widgets in ((choice,self._infoLabel),(self._absorptionPanel,)):
            side=QWidget()
            column=QVBoxLayout(side)
            column.setContentsMargins(0,0,0,0)
            for widget in widgets:
                column.addWidget(widget)
            column.addStretch()
            columns.addSection(side)
            self._right=column
        self._boundariesTable=QTableWidget()
        self._numerics=QGroupBox('Radiation solver')
        QFormLayout(self._numerics)
        self._diagnosticsPanel=ModelChecks(self)
        self._previewText=self._diagnosticsPanel.preview_text
        numerics=QWidget()
        column=QVBoxLayout(numerics)
        column.addWidget(self._numerics)
        column.addStretch()
        for title,tip,widget,scroll in (
                ('Model','Radiation model and properties',columns,True),
                ('Boundaries','Wall emissivity',self._walls(),False),
                ('Numerics','Radiation numerics',numerics,True),
                ('Checks','Checks and the configuration',self._diagnosticsPanel,False)):
            page=QWidget()
            inside=QVBoxLayout(page)
            if scroll:
                area=VScrollArea(page,contentMaxWidth=1400)
                area.setWidget(widget)
                widget=area
            inside.addWidget(widget)
            self.tabs.setTabToolTip(self.tabs.addTab(page,title),tip)
        self.tabs.tabBar().setUsesScrollButtons(False)
        self.tabs.tabBar().setExpanding(False)
        configure_responsive_tabs(self.tabs,['Model','BC','Num.','Check'])
        self._buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        outer.addWidget(self._buttons)

    def _walls(self):
        page=QWidget()
        column=QVBoxLayout(page)
        column.setContentsMargins(0,0,0,0)
        self.noWall=QLabel()
        self.noWall.setObjectName('radiationNoWall')
        self.noWall.setWordWrap(True)
        self.noWall.linkActivated.connect(self.toBoundaries)
        self.noWall.hide()
        column.addWidget(self.noWall)
        column.addWidget(self._boundariesTable)
        return page

    def toBoundaries(self,_=None):
        window=document().window
        self.reject()
        window.navigateToMenu('MENU_SETUP_BOUNDARY_CONDITIONS')

    def _load(self):
        doc=document()
        self.original=None
        try:
            session=doc.current()
        except ValueError as exc:
            self.error.setText(shown(exc))
            self.tabs.setEnabled(False)
            return
        case=session.case
        for key in ('RADIATION_MODEL','P1_INITIALIZATION',*COEFFS,EMISSION,'HEAT_SOURCE',*KEYS):
            decoded=case.get(key)
            if decoded.read_only or (decoded.value is None and (key!=EMISSION or case.is_set(key))):
                self.error.setText(shown('Review '+key+' under More settings before editing Radiation.'))
                self.tabs.setEnabled(False)
                return
        self.original=case
        def get(key):
            return case.get(key).value
        from .desktop_heat import HeatGroup
        self.heat=HeatGroup(doc)
        self._right.insertWidget(1,self.heat)
        self.heat.edited.connect(self.error.clear)
        form=self._absorptionPanel.layout()
        self.init=QComboBox()
        self.init.addItem('Initial temperature','TEMPERATURE_INIT')
        self.init.addItem('Zero','ZERO')
        self.init.setCurrentIndex(self.init.findData(get('P1_INITIALIZATION')))
        form.addRow('Initialization',self.init)
        nf=self._numerics.layout()
        nf.addRow('Time discretization',QLabel(str(get('TIME_DISCRE_RADIATION'))))
        self.boxes={}
        units='1/ft' if get('SYSTEM_MEASUREMENTS')=='US' else '1/m'
        for key,label in zip(COEFFS,('Absorption ('+units+')','Scattering ('+units+')','Radiation CFL')):
            box=self.boxes[key]=QLineEdit(str(float(get(key))))
            box.setObjectName(key)
            box.setAccessibleName(label.split(' (')[0])
            self.watched(key,box,key)
            (nf if key==COEFFS[-1] else form).addRow(label,box)
        table=self._boundariesTable
        table.setColumnCount(3)
        table.setHorizontalHeaderLabels(['Boundary','Type','Emissivity (0 to 1)'])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        convection=wall_radiation.convective(case,'master')
        kinds={**markers(case,plain=True),**dict.fromkeys(convection,named(wall_radiation.CONVECTION))}
        entries=[(row.marker,str(float(row.values[0]))) for row in get(EMISSION) or ()]
        assigned={name for name,_ in entries}
        entries.extend((name,'') for name in kinds if name not in assigned)
        listed=assigned|set(kinds)
        entries.extend((name,'') for name in case.mesh_markers() or () if name not in listed)
        if not kinds:
            self.noWall.setText('No wall has a condition yet. Set it under <a href="walls">Boundary Conditions</a>.')
        self.noWall.setVisible(not kinds)
        table.setRowCount(len(entries))
        self.walls=[]
        for i,(name,value) in enumerate(entries):
            kind=kinds.get(name,'Imported' if name in assigned else 'Not set')
            for j,text in enumerate((name,kind)):
                item=QTableWidgetItem(text)
                if kind=='Not set':
                    item.setToolTip('This boundary has no condition yet. Set it under Boundary Conditions.')
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                table.setItem(i,j,item)
            box=QLineEdit(value)
            box.setPlaceholderText('Default 0')
            if name in convection:
                box.setToolTip(wall_radiation.UNUSED)
                box.setPlaceholderText('Not used')
                box.setEnabled(bool(value))             # a stored value can still be removed
            box.setAccessibleName(name+' emissivity')
            self.watched(EMISSION,box,'')
            table.setCellWidget(i,2,box)
            self.walls.append((name,box))
        solver=get('SOLVER')
        self._p1Radio.setEnabled(solver in SOLVERS)
        self._p1Radio.setToolTip('RADIATION_MODEL= P1' if solver in SOLVERS else 'P1 needs an incompressible flow solver.')
        info='Without a value the solver uses the emissivity 0, and the boundary reflects all radiation.'
        if solver not in SOLVERS:
            info='Choose an incompressible flow solver for P1.'
        elif not energy(case)[0]:
            info='Energy is off. Enable energy for temperature coupling.'
        self._infoLabel.setText(info)
        (self._p1Radio if get('RADIATION_MODEL')=='P1' else self._offRadio).setChecked(True)
        self._updateTabStates()

    def _updateTabStates(self):
        on=self._p1Radio.isChecked()
        self._absorptionPanel.setVisible(on)
        self.heat.setVisible(on)
        for index in (self.BOUNDARIES,self.NUMERICS,self.CHECKS):
            self.tabs.setTabVisible(index,on)

    def changes(self):
        case=self.original
        edits=[]
        def put(key,value):
            if case.get(key).value!=value:
                edits.append(dict(key=key,value=value))
        put('RADIATION_MODEL','P1' if self._p1Radio.isChecked() else 'NONE')
        if self._p1Radio.isChecked():
            put('P1_INITIALIZATION',self.init.currentData())
            put('HEAT_SOURCE',self.heat.switch.isChecked())
            pages=[(box,self.MODEL) for boxes in self.heat.fields.values() for box in boxes] if self.heat.switch.isChecked() else []
            pages+=[(box,self.NUMERICS if key==COEFFS[-1] else self.MODEL) for key,box in self.boxes.items()]
            pages+=[(box,self.BOUNDARIES) for _,box in self.walls if box.text().strip()]
            wrong=refused([box for box,_ in pages])
            if wrong:
                self.tabs.setCurrentIndex(dict(pages)[wrong[0]])
                wrong[0].setFocus()
                wrong[0].selectAll()
                raise ValueError(summary(wrong))
            if self.heat.switch.isChecked():
                for key,value in self.heat.read().items():
                    put(key,tuple(value) if isinstance(value,list) else value)
            for key,box in self.boxes.items():
                put(key,check_number(key,box.text()))
            rows=[dict(marker=name,values=[check_number(EMISSION,box.text())])
                  for name,box in self.walls if box.text().strip()]
            old=[dict(marker=r.marker,values=[float(r.values[0])]) for r in case.get(EMISSION).value or ()]
            if rows!=old:
                edits.append(dict(key=EMISSION,value=rows))
        return edits

    def watched(self,key,box,help_text):
        """Check a box on every edit. The line beside OK goes with the first one."""
        def limits(text):
            error,warning=box_problem(self.original,key,'master',0,text)
            try:
                check_number(key,text)
            except ValueError as exc:
                error=error or plain(exc)
            return error,warning
        watch(box,help_text,limits=limits)
        box.textEdited.connect(lambda _:self.error.clear())

    def preview(self,index):
        if index!=self.CHECKS or self.original is None:
            return
        from copy import deepcopy
        panel=self._diagnosticsPanel
        self.error.clear()
        panel.clearValidation()
        panel.setPreviewText('')
        try:
            case=deepcopy(self.original,{id(self.original.table):self.original.table})
            for row in self.changes():
                document().session.write_field(case,**row)
            problems,notes=audit(case)
            message=self.heat.report(case)
            if message:
                if message.startswith('Loaded mesh · 0 ') or message.startswith('Load a '):
                    panel.addValidationWarning(message)
                else:
                    panel.addValidationSuccess(message)
            for problem in problems:
                panel.addValidationError(problem)
            for note in notes:
                panel.addValidationWarning(note)
            if not problems and not notes:
                panel.addValidationSuccess('P1 settings passed local checks.')
            panel.setPreviewText(case.document().to_text())
        except ValueError as exc:
            self.error.setText(shown(exc))

    def accept(self):
        doc=document()
        if doc.pending or self.original is not doc.session.case:
            self.error.setText('Settings changed. Cancel and reopen Radiation.')
            return
        def check(case):
            errors,_=audit(case)
            if errors:
                raise ValueError(errors[0])
        try:
            edits=self.changes()
            if edits:
                doc.session.apply_checked_fields(edits,check)
                doc.refresh()
        except ValueError as exc:
            self.error.setText(shown(exc))
            return
        QDialog.accept(self)
