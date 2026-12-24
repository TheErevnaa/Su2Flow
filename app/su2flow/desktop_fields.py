"""The rows of any SU2 key, the SU2 settings group, and their place on the setup pages."""
from PySide6.QtWidgets import (QCheckBox,QComboBox,QFormLayout,QLabel,QLineEdit,
    QPushButton,QVBoxLayout,QWidget,QBoxLayout,QGridLayout)
from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
from su2flow_ui.view.main_window.navigator_view import MenuItem
from .boundary_names import shown
from .list_fields import ListDraft,supported
from core.su2model.navigation import page_visible,panel_visible,group_visible

from .component_api import DESIGN_RECORDS
from .field_values import displayed_scheme
from .guided_geometry import GUIDANCE,show_row
from .field_errors import counted
from .keep_place import HeldButton,HeldLine
from .value_names import raised,unit_text

APPLY_TIP=('Writes the values you typed into the configuration. Enter in a box does the same.\n'
           'Lists and check boxes act at once. Save the configuration to keep the changes on disk.')


def apply_button(rows):
    button=QPushButton('Apply SU2 edits')
    button.setObjectName('su2_apply')
    button.setToolTip(APPLY_TIP)
    button.clicked.connect(rows.apply)
    return button


class FieldRows:
    """Rows for any SU2 key. Shared by the settings group and the native-position panels."""
    def field(self,form,key,scope,active):
        doc=self.document
        s=doc.session
        value=s.case.get(key,scope)
        item=s.nav.item(key)
        spec=s.schema.get(key)
        original=value.raw or ''
        text=doc.pending.get((scope,key),original)
        from .motion_inputs import titled
        from .generator_overlay import label_unit
        from .heat_guidance import titled as solid_title
        title=solid_title(s.case,scope,key,titled(s.case,key,item.label or spec.label or key))
        unit=label_unit(s,scope,key)
        label=QLabel(f'{title} ({unit_text(unit)})' if unit and not title.endswith(')') else title,wordWrap=True)
        help_text=key+'\n'+raised(GUIDANCE.get(key) or item.help or spec.description or '')
        from .dg_pressure_output import guidance
        help_text += guidance(s.case,scope,key)
        from .startup_aids import guidance as startup_guidance
        help_text += startup_guidance(key)
        from .linear_settings import guidance as linear_guidance
        help_text += linear_guidance(key)
        from .multigrid_settings import guidance as multigrid_guidance
        help_text += multigrid_guidance(key)
        from .reconstruction import guidance as reconstruction_guidance
        help_text += reconstruction_guidance(key)
        from .aero_conditions import guidance as aero_guidance
        help_text += aero_guidance(key)
        from .ffd_planes import guidance as plane_guidance
        help_text += plane_guidance(key)
        from .applicability import guidance as applicability_guidance
        help_text += applicability_guidance(key)
        from .heat_guidance import guidance as heat_guidance
        help_text += heat_guidance(s.case,scope,key)
        from .wall_heat_conditions import WALL, guidance as wall_heat_guidance
        help_text += wall_heat_guidance(key)
        from .setting_support import why
        unused=why(s.case,scope,key) if not active else ''
        repair=(key==WALL or bool(unused)) and not active and (value.is_set or (scope,key) in doc.pending)
        from .inverse_heat import guidance as inverse_heat_guidance
        help_text += inverse_heat_guidance(key)
        from .page_hints import helped
        help_text=helped(s.case,scope,key,help_text)
        if key=='CUSTOM_OBJFUNC':
            from .expressions import function_help
            help_text=key+'\nUse history values in a formula. SU2Flow adds configuration quotes when needed.\n'+function_help()
            help_text+='\nSet CUSTOM_OBJFUNC first in Objective Function or select it as an optimizer target.'
            if not value.read_only and isinstance(value.value,str):
                original=value.value
                text=doc.pending.get((scope,key),original)
        if repair:
            help_text+='\n'+(unused or 'Inactive for this solver.')+' Clear or correct the retained assignment before running.'
        elif not active:
            help_text+='\nRetained from the file. Not applicable to the current model.'
        label.setToolTip(help_text)
        if key in DESIGN_RECORDS and not value.read_only:
            from .desktop_design import TABLES
            kind=DESIGN_RECORDS[key]
            field=QPushButton('Edit '+TABLES[kind][0].lower()+'…')
            field.clicked.connect(lambda:self.edit_records(kind,scope))
        elif spec.codec=='numeric_list':
            from .desktop_numeric import NumericEditor
            from .numeric_fields import NumericDraft,components
            source=text if value.is_set or (scope,key) in doc.pending else ''
            field=NumericEditor(s,key,scope,source)
            if field.unit:
                label.setText(f'{label.text()} {field.unit}')
            saved=NumericDraft(components(original)) if value.is_set else NumericDraft(('',)*len(field.fields))
            field.changed.connect(lambda draft:self.stage(scope,key,draft,saved))
            field.accepted.connect(self.apply)
        elif supported(s.case.table.get(key)) and not value.read_only:
            from .desktop_lists import ListEditor
            saved=ListDraft.read(s.case.table.get(key),original if value.is_set else '')
            source=doc.pending.get((scope,key),saved)
            if key=='CUSTOM_OUTPUTS':
                from .desktop_outputs import OutputEditor
                field=OutputEditor(s,key,scope,source,doc.window)
            else:
                field=ListEditor(s,key,scope,source)
            field.changed.connect(lambda draft:self.stage(scope,key,draft,saved))
            field.accepted.connect(self.apply)
        elif spec.type=='bool' and original in ('YES','NO'):
            field=QCheckBox()
            from .applicability import forced
            fixed=forced(s.case,scope,key) if active and (scope,key) not in doc.pending else None
            if fixed:                       # shown as SU2 runs it. The configuration keeps its own value.
                text='YES' if fixed[0] else 'NO'
                help_text+='\n'+fixed[1]
                if value.is_set and text!=original:
                    help_text+=f' The configuration keeps {original}, which SU2 does not use.'
                label.setToolTip(help_text)
            field.setChecked(text=='YES')
            field.toggled.connect(lambda on:self.stage(scope,key,'YES' if on else 'NO',original,True))
        elif spec.type in ('enum','bool') or (spec.type=='python' and spec.is_enum):
            from .plain_names import of
            from .setting_combo import SettingCombo
            options=['YES','NO'] if spec.type=='bool' else list(s.options(key,scope))
            selected=displayed_scheme(key,original)
            text=displayed_scheme(key,text)
            retained=''
            if spec.type=='enum':
                from .selection import selection
                state=selection(s,key,scope,value)
                selected=state['display']
                if (scope,key) not in doc.pending:
                    text=selected
                if state['kind']=='retained':
                    retained=selected
                if state['reason']:
                    help_text+='\n'+state['reason']
                    label.setToolTip(help_text)
            elif selected!=original:
                help_text+=f'\nSU2 uses {selected}. The configuration keeps {original} until you change the method.'
                label.setToolTip(help_text)
            if text and text not in options:
                options.insert(0,text)
            field=SettingCombo(help_text,of(key))
            field.addItems(options)
            if retained:
                field.retain(retained,state['reason'])
            from .value_help import explain
            explain(field,key)
            if not text:
                field.setPlaceholderText('Select…')
            field.setCurrentIndex(field.findText(text) if text else -1)
            field.textActivated.connect(lambda t:self.stage(scope,key,t,selected,True))
        else:
            field=QLineEdit(text if value.is_set or (scope,key) in doc.pending else '')
            from .generator_overlay import grey
            placeholder=original or grey(s.case,scope,key,0,spec.template_example or '')
            if key=='CUSTOM_OBJFUNC' and not value.read_only:
                placeholder=placeholder.strip("'")
            field.setPlaceholderText(placeholder)
            field.textEdited.connect(lambda t:self.stage(scope,key,t,original if value.is_set else ''))
            field.returnPressed.connect(self.apply)
            if spec.type in ('int','double') and not value.read_only:
                from .field_errors import watch
                field.setAccessibleName(solid_title(s.case,scope,key,item.label or spec.label or key))
                from .value_ranges import box_problem,guidance as range_guidance
                help_text+=range_guidance(s.case,key,scope)
                label.setToolTip(help_text)
                watch(field,help_text,spec.type=='int',
                      lambda t:box_problem(doc.session.case,key,scope,0,t,spec.type=='int'))
        field.setObjectName('su2_'+key)
        if not isinstance(field,QComboBox) and not field.property('su2_error'):
            field.setToolTip(help_text)
        field.setEnabled((active or repair) and not value.read_only and key!='CONFIG_LIST'
                         and not (isinstance(field,QCheckBox) and fixed))
        form.addRow(label,field)
        if scope=='master' and key=='MARKER_INLET':
            from .inlet import SOLVERS
            if s.case.get('SOLVER').value in SOLVERS:
                button=QPushButton('Inlet formulas…')
                button.setObjectName('su2_inlet_formulas')
                button.clicked.connect(self.inlet)
                form.addRow(button)
        if (scope=='master' and key in ('MARKER_HEATFLUX','MARKER_ISOTHERMAL') and
                s.case.get('SOLVER').value=='HEAT_EQUATION'):
            button=QPushButton('Thermal formulas…')
            button.setObjectName('su2_thermal_'+key)
            button.clicked.connect(self.thermal)
            form.addRow(button)
        if key=='CONFIG_LIST' and scope=='master':
            manage=QPushButton('Manage SU2 zones…')
            manage.clicked.connect(doc.manage_zones)
            form.addRow(manage)
        if active and not value.read_only and key in ('MU_REF','MU_POLYCOEFFS','KT_POLYCOEFFS','MU_CONSTANT','THERMAL_CONDUCTIVITY_CONSTANT'):
            from .transport import MODELS,applicable
            model=next(m for m,keys in MODELS.items() if keys[0]==key)
            if applicable(doc.session,scope,model):
                button=QPushButton('Import transport properties…')
                button.setObjectName('su2_import_'+key)
                button.clicked.connect(lambda:self.import_material(scope,model))
                form.addRow(button)
        if key=='INC_DENSITY_INIT' and active and not value.read_only:
            from .liquid_properties import compatible
            if compatible(doc.session.case,scope):
                button=QPushButton('Import liquid density and Cp…')
                button.setObjectName('su2_import_liquid')
                button.clicked.connect(lambda:self.import_material(scope,'liquid'))
                form.addRow(button)
        if key=='INC_DENSITY_INIT' and active and not value.read_only:
            from .solution_properties import available
            if available(s,scope):
                button=QPushButton('Import solution or humid air…')
                button.setObjectName('su2_import_solution')
                button.clicked.connect(lambda:self.import_solution(scope))
                form.addRow(button)
        if key=='MATERIAL_DENSITY' and active and not value.read_only:
            from .solid_materials import applicable,structural
            mechanical=structural(doc.session,scope)
            if mechanical or applicable(doc.session,scope):
                button=QPushButton('Import elastic properties…' if mechanical else 'Import solid thermal properties…')
                button.setObjectName('su2_import_solid')
                button.clicked.connect(lambda:self.import_material(scope,'solid'))
                form.addRow(button)
        if active and not value.read_only:
            from .user_materials_dialog import FIRST,add_button
            if key in FIRST:
                add_button(self,form,scope,key)
        if key=='CP_POLYCOEFFS' and active and not value.read_only:
            button=QPushButton('Import heat capacity from library…')
            button.setObjectName('su2_import_cp')
            button.clicked.connect(lambda:self.import_material(scope,'cp'))
            form.addRow(button)
        if key=='MOLECULAR_WEIGHT' and active and not value.read_only:
            if s.case.get('FLUID_MODEL',scope).value=='FLUID_MIXTURE':
                button=QPushButton('Import mixture species…')
                button.setObjectName('su2_import_mixture')
                button.clicked.connect(lambda:self.import_fluid(scope,None))
                form.addRow(button)
        if active and not value.read_only and key in ('GAMMA_VALUE','THERMAL_EXPANSION_COEFF','SPECIFIC_HEAT_CP','PRANDTL_LAM'):
            from .fluid_models import applicable as fluid_applicable,model_for
            fluid='CONSTANT_PRANDTL' if key=='PRANDTL_LAM' else model_for(s.case,scope)
            wanted=dict(GAMMA_VALUE=('IDEAL_GAS','VW_GAS','PR_GAS'),THERMAL_EXPANSION_COEFF=('BOUSSINESQ',),
                        SPECIFIC_HEAT_CP=('INC_IDEAL_GAS',),PRANDTL_LAM=('CONSTANT_PRANDTL',))[key]
            if fluid in wanted and fluid_applicable(s,scope,fluid):
                button=QPushButton('Import gas model constants…' if key=='GAMMA_VALUE' else 'Import fluid constants…')
                button.setObjectName('su2_import_fluid_'+key)
                button.clicked.connect(lambda:self.import_fluid(scope,fluid))
                form.addRow(button)
        if key=='MARKER_PYTHON_CUSTOM' and scope=='master' and not s.case.zone_scopes():
            button=QPushButton('Python wrapper formulas…')
            button.setObjectName('su2_wrapper_formulas')
            button.clicked.connect(self.wrapper)
            form.addRow(button)

    def import_fluid(self,scope,model):
        from .desktop_fluid_materials import FluidImport,MixtureImport
        try:
            if self.document.pending:
                raise ValueError('Apply pending edits before opening the material library.')
            self.library=(FluidImport(self,self.document,scope,model) if model else
                          MixtureImport(self,self.document,scope))
            self.library.open()
        except ValueError as exc:
            self.message.setText(shown(exc))
            self.message.show()

    def import_solution(self,scope):
        from .desktop_fluid_materials import SolutionImport
        try:
            if self.document.pending:
                raise ValueError('Apply pending edits before opening the material library.')
            self.library=SolutionImport(self,self.document,scope)
            self.library.open()
        except ValueError as exc:
            self.message.setText(shown(exc))
            self.message.show()

    def wrapper(self):
        from .desktop_wrapper import WrapperDialog
        try:
            if self.document.pending:
                raise ValueError('Apply or revert pending edits before editing wrapper formulas.')
            self.wrapper_dialog=WrapperDialog(self.document)
            self.wrapper_dialog.open()
        except ValueError as exc:
            self.message.setText(shown(exc))
            self.message.show()

    def inlet(self):
        from .desktop_inlet import InletDialog
        try:
            if self.document.pending:
                raise ValueError('Apply or revert pending edits before editing inlet formulas.')
            self.inlet_dialog=InletDialog(self.document)
            self.inlet_dialog.open()
        except ValueError as exc:
            self.message.setText(shown(exc))
            self.message.show()

    def thermal(self):
        from .desktop_thermal import ThermalDialog
        if self.document.pending:
            self.message.setText('Apply or revert pending edits before editing thermal formulas.')
            self.message.show()
            return
        self.thermal_dialog=ThermalDialog(self.document)
        self.thermal_dialog.open()

    def edit_records(self,kind,scope):
        from .desktop_design import DesignDialog
        if self.document.pending:
            self.message.setText('Apply pending SU2 edits before editing design records.')
            self.message.show()
            return
        dialog=self.window()
        own=not isinstance(dialog,DesignDialog)
        if own:
            dialog=DesignDialog(self.document.window)
        records=dialog.records[kind]
        records.scope.setCurrentText(scope)
        records.reload()
        dialog.tabs.setCurrentWidget(records)
        if own:
            dialog.exec()
            dialog.deleteLater()
            self.document.refresh()

    def import_material(self,scope,model):
        from .desktop_materials import HeatCapacityImport,SolidImport,TransportImport,LiquidImport
        if self.document.pending:
            self.message.show()
            self.message.setText('Apply pending edits before opening the material library.')
            return
        dialog={'liquid':LiquidImport,'solid':SolidImport,'cp':HeatCapacityImport}.get(model)
        self.library=(dialog(self,self.document,scope) if dialog else
                      TransportImport(self,self.document,scope,model))
        self.library.open()

    def stage(self,scope,key,text,original,commit=False):
        pending=self.document.pending
        if text==original:
            pending.pop((scope,key),None)
        else:
            pending[scope,key]=text
        for group in self.document.groups:
            from shiboken6 import isValid
            if isValid(group):
                group.revert.setVisible(bool(pending))
        self.message.setVisible(bool(pending))
        self.message.setText(counted(pending))
        if commit:
            self.apply()
        else:
            from .desktop_native import mirror
            mirror(self)

    def apply(self):
        try:
            self.document.current()
            self.message.show()
            self.message.setText('SU2 edits applied')
        except Exception as exc:
            self.message.show()
            self.message.setText(shown(exc))
        from .save_notice import tell
        tell(self.message.text())            # the line above can be out of sight on a long page


class ParameterGroup(FieldRows,CollapsibleGroup):
    def __init__(self,page,document,page_id):
        super().__init__('SU2 settings','su2_'+page_id,page)
        self.document=document
        self.page_id=page_id
        self.body_widget=QWidget()
        self.column=QVBoxLayout(self.body_widget)
        self.column.setContentsMargins(0,0,0,0)
        self.scope=QComboBox()
        self.column.addWidget(self.scope)
        self.message=HeldLine()
        self.column.addWidget(self.message)
        self.revert=HeldButton('Revert pending edits…')
        self.revert.clicked.connect(document.revert_pending)
        self.column.addWidget(self.revert)
        self.revert.hide()
        self.container=None
        self.setBodyWidget(self.body_widget)
        self._toggle.toggled.connect(self.reload)
        self.scope.activated.connect(self.reload)
        document.groups.append(self)

    def reload(self,*_):
        if not self.isExpanded():
            return
        expanded=set()
        if self.container:
            expanded={g.objectName() for g in self.container.findChildren(CollapsibleGroup)
                      if g.isExpanded()}
            self.column.removeWidget(self.container)
            self.container.setParent(None)
            self.container.deleteLater()
        self.container=body=QWidget()
        self.column.addWidget(body)
        layout=QVBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        doc=self.document
        session=doc.session
        self.revert.setVisible(bool(doc.pending))
        self.message.clear()
        self.message.hide()
        try:
            doc.sync()
        except ValueError as exc:
            self.message.show()
            self.message.setText(shown(exc))
            return
        old=self.scope.currentText()
        self.scope.clear()
        self.scope.addItem('Master','master')
        for ident,name in session.zones().items():
            self.scope.addItem(name,ident)
        self.scope.setCurrentText(old)
        self.scope.setVisible(self.scope.count()>1)
        scope=self.scope.currentData()
        needs_solver=(scope=='master' and session.case.get('SOLVER',scope).value in (None,'NONE'))
        from .desktop_config import missing_zone_solver
        if self.page_id=='general' and missing_zone_solver(session.case,scope):
            needs_solver=True
            self.message.setText(f'{session.case.zone_filename(scope)} inherits MULTIPHYSICS. '
                                 'Choose a physical solver below in Solver Type.')
            self.message.show()
        elif needs_solver:
            self.message.setText('Choose a solver below to set up this case.' if self.page_id=='general'
                                 else 'Choose a solver in General → SU2 settings to see applicable options.')
            self.message.show()
        nav=session.nav
        page=next(p for section in nav.sections for p in section.pages if p.id==self.page_id)
        def visible(test,node):
            return test(node,session.case,scope,nav.definitions)
        for panel in page.panels:
            for group in panel.groups:
                normal=(visible(page_visible,page) and visible(panel_visible,panel)
                        and visible(group_visible,group))
                rows=[]
                for entry in group.items:
                    key=entry.key
                    if scope=='master' and key in ('SOLVER','TIME_DOMAIN','KIND_TURB_MODEL') and doc.bound:
                        continue
                    if not show_row(session.case,scope,key,doc.pending):
                        continue
                    active=normal and key in session.active[scope]
                    if active or session.case.is_set(key,scope) or (scope,key) in doc.pending:
                        rows.append((key,active))
                if not rows:
                    continue
                title=group.title or panel.title
                section=CollapsibleGroup(title,'su2_group_'+rows[0][0],body)
                section.setObjectName('su2_group_'+rows[0][0])
                section.setToolTip(panel.title+' / '+title)
                layout.addWidget(section)
                fields=QWidget()
                form=QFormLayout(fields)
                form.setContentsMargins(0,0,0,0)
                form.setRowWrapPolicy(QFormLayout.WrapLongRows)
                section.setBodyWidget(fields)
                for key,active in rows:
                    self.field(form,key,scope,active)
                if (section.objectName() in expanded or any((scope,k) in doc.pending for k,_ in rows)
                        or (needs_solver and any(k=='SOLVER' for k,_ in rows))):
                    section.setCollapsed(False)
        if not layout.count() and not needs_solver:
            self.message.show()
            self.message.setText('No applicable SU2 settings for this page.')
        elif layout.count():
            layout.addWidget(apply_button(self))


def install(cls):
    load=cls._loadForm
    def page_changed(window,current):
        load(window,current)
        name=MenuItem(current).name
        if not name.startswith(('MENU_SETUP_','MENU_SOLUTION_')):
            return
        ident=name.split('_',2)[2].lower().replace('cell_zone_conditions','zone_conditions')
        doc=window.su2_document
        page=window._menuPages[current].widget
        if page is None:
            return
        from .desktop_native import attach
        if not any(p.id==ident for s in doc.session.nav.sections for p in s.pages):
            attach(page,doc,ident)
            return
        old=getattr(page,'su2_parameters',None)
        if old and old.document is doc:
            old.reload()
            attach(page,doc,ident)
            return
        if old:
            old.setParent(None)
            old.deleteLater()
        box=page.layout()
        page.su2_parameters=group=ParameterGroup(page,doc,ident)
        if isinstance(box,QBoxLayout):
            index=box.count()
            while index and box.itemAt(index-1).spacerItem():
                index-=1
            box.insertWidget(index,group)
        elif isinstance(box,QGridLayout):
            box.addWidget(group,box.rowCount(),0,1,box.columnCount())
        else:
            box.addWidget(group)
        attach(page,doc,ident)
    cls._loadForm=page_changed
