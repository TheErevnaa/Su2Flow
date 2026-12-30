"""The rows of any SU2 key, the group More settings, and their place on the setup pages."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox,QComboBox,QFormLayout,QLabel,QLineEdit,
    QPushButton,QVBoxLayout,QWidget,QBoxLayout,QGridLayout)
from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
from su2flow_ui.view.widgets.layout_sizing import FormColumns,open_beside
from su2flow_ui.view.main_window.navigator_view import MenuItem
from .boundary_names import shown
from .list_fields import ListDraft,supported
from core.su2model.navigation import page_visible,panel_visible,group_visible

from .component_api import DESIGN_RECORDS
from .field_values import displayed_scheme
from .box_hints import help_of,row as hint_row
from .guided_geometry import show_row
from .page_footer import PageFooter,footer_of,mark,said
from .value_names import unit_text
from .moment_origin import KEYS as MOMENT_KEYS,MomentOrigin

def tip(key,text):
    """The hint in words, and the SU2 name in the last line."""
    from .words import hint
    return f'{shown(hint(text))}\nSU2 name: {key}'


def beside_first(label):
    """The name of a tall editor stands beside its first box, not in the middle of the editor."""
    label.setAlignment(Qt.AlignLeft|Qt.AlignTop)
    label.setContentsMargins(0,max(0,(QLineEdit().sizeHint().height()-label.fontMetrics().height())//2),0,0)


def ignored_adjoint(case,scope,keys):
    """The line under the numerics of the continuous adjoint when the run is a discrete one."""
    if not {'CONV_NUM_METHOD_ADJFLOW','ADJ_JST_SENSOR_COEFF'}&set(keys):
        return ''
    if case.get('MATH_PROBLEM',scope).value!='DISCRETE_ADJOINT':
        return ''
    if case.get('INCONSISTENT_DISC',scope).value is True:
        return 'The discrete adjoint uses the scheme and the JST coefficients. SU2 ignores the other settings here.'
    return 'SU2 ignores these settings for the discrete adjoint. Set the flow scheme in Numerical Conditions.'


class FieldRows:
    """Rows for any SU2 key. Shared by the settings group and the native-position panels."""
    told=container=None

    def footing(self,page):
        """The line with Revert and Apply: the one of the page, or one below these rows. ``column`` gets that one."""
        self.footer=footer_of(page,self.document)
        if self.footer is None:
            self.footer=PageFooter(self.document)
            self.column.addWidget(self.footer)
        self.footer.add(self)
        self.message,self.revert,self.apply_box=self.footer.line,self.footer.revert,self.footer.apply_box

    def note(self,text,tip=''):
        """What these rows have to say themselves. The next time they are built it goes, unless they say it again."""
        if text:
            self.told=text
            self.message.setText(text)
            self.message.setToolTip(tip or text)
            self.message.show()
        elif self.told is not None:
            if self.message.text()==self.told:
                self.footer.reload()
            self.told=None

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
        help_text=help_of(key)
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
            help_text='Use history values in a formula. SU2Flow adds configuration quotes when needed.\n'+function_help()
            help_text+='\nSet CUSTOM_OBJFUNC first in Objective Function or select it as an optimizer target.'
            if not value.read_only and isinstance(value.value,str):
                original=value.value
                text=doc.pending.get((scope,key),original)
        if repair:
            help_text+='\n'+(unused or 'Inactive for this solver.')+' Clear or correct the retained assignment before running.'
        elif not active:
            help_text+='\nRetained from the file: not used by this model.'
        help_text=tip(key,help_text)
        label.setToolTip(help_text)
        from .inlet_velocity import page_line
        said=page_line(s.case,scope,key)
        if said and (scope,key) not in doc.pending:
            form.addRow(label,QLabel(said,wordWrap=True))
            return
        entry=s.case.table.get(key)
        a_list=supported(entry) and not value.read_only
        unread=a_list and value.is_set and ListDraft.fault(entry,original)      # kept as one text until it is corrected
        if key in MOMENT_KEYS:
            host=form.parentWidget()
            if host is not None and host.findChild(MomentOrigin) is not None:
                return                              # the row of X holds all three
        if key==MOMENT_KEYS[0] and not value.read_only:
            from .numeric_fields import NumericDraft,components
            held={k:s.case.get(k,scope) for k in MOMENT_KEYS}
            units=spec.unit or {}
            length=units.get('us' if s.case.get('SYSTEM_MEASUREMENTS',scope).value=='US' else 'si')
            label.setText(f'Moment origin ({unit_text(length)})' if length else 'Moment origin')
            field=MomentOrigin(s,scope,{k:doc.pending.get((scope,k),v.raw or '') for k,v in held.items()})
            was={k:NumericDraft(components(v.raw or '')) if v.is_set else NumericDraft(()) for k,v in held.items()}
            field.changed.connect(lambda k,draft:self.stage(scope,k,draft,was[k]))
            field.accepted.connect(self.apply)
            help_text='Point about which the moments are measured.\nSU2 name: REF_ORIGIN_MOMENT_X, _Y and _Z'
            label.setToolTip(help_text)
        elif spec.codec=='numeric_list':
            from .desktop_numeric import NumericEditor
            from .numeric_fields import NumericDraft,components
            source=text if value.is_set or (scope,key) in doc.pending else ''
            field=NumericEditor(s,key,scope,source)
            if field.unit and not label.text().endswith(')'):
                label.setText(f'{label.text()} {field.unit}')
            from .value_names import FLUID,SOLID
            # one value of one fluid or solid: the name on the left holds the unit, no second name over the box
            if key in FLUID|SOLID and len(field.fields)==1 and s.case.get('FLUID_MODEL',scope).value!='FLUID_MIXTURE':
                field.one_line(label)
            saved=NumericDraft(components(original)) if value.is_set else NumericDraft(('',)*len(field.fields))
            field.changed.connect(lambda draft:self.stage(scope,key,draft,saved))
            field.accepted.connect(self.apply)
        elif a_list and not unread:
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
            from .applicability import forced,in_use
            from .generator_overlay import solver_default
            waiting=(scope,key) in doc.pending
            fixed=forced(s.case,scope,key) if active and not waiting else None
            if active and not waiting:      # shown as SU2 runs it. The configuration keeps its own value.
                text,reason=in_use(s.case,scope,key)
                body,last=help_text.rsplit('\n',1)           # the SU2 name stays the last line
                if reason:
                    body+='\n'+reason
                if fixed and value.is_set and text!=original:
                    body+=f' The settings keep {original}, which the solver does not use.'
                help_text=body+'\n'+last
                label.setToolTip(help_text)
            field.setChecked(text=='YES')
            own=solver_default(s.case,scope,key)
            def ticked(on):
                now='YES' if on else 'NO'
                if own:                     # back to the default of this solver: no entry in the configuration
                    now='' if now==own[0] else now
                    self.stage(scope,key,now,original if value.is_set else '',True)
                else:
                    self.stage(scope,key,now,original,True)
            field.toggled.connect(ticked)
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
                help_text+=f'\nThe solver uses {selected}. The configuration keeps {original} until you change the method.'
                label.setToolTip(help_text)
            if text and text not in options:
                options.insert(0,text)
            field=SettingCombo(help_text,of(key))
            field.addItems(options)
            if s.case.table.get(key).default_kind=='value':
                standard=selected if not value.is_set else s.case.table.get(key).default
                field.mark_default('YES' if standard is True else 'NO' if standard is False else str(standard))
            if retained:
                field.retain(retained,state['reason'])
            from .choice_reasons import unfit
            grey_values=unfit(s,key,scope,options) if spec.type=='enum' else {}
            field.addItems(list(grey_values))       # after the fitting ones, grey, with the reason
            for choice,why in grey_values.items():
                field.retain(choice,why)
            from .value_help import explain
            explain(field,key)
            if not text:
                field.setPlaceholderText('Select…')
            field.setCurrentIndex(field.findText(text) if text else -1)
            # The shown default is a choice too: it is written when the configuration does not hold the key yet.
            kept=selected if value.is_set else None
            field.textActivated.connect(lambda t:self.stage(scope,key,t,kept,True))
        else:
            field=QLineEdit(text if value.is_set or (scope,key) in doc.pending else '')
            from .applicability import in_use
            from .generator_overlay import grey
            from .desktop_material_page import FILLED,_filled      # material numbers that SU2 fills in
            filled=''
            if key in FILLED:
                filled=_filled(s.case,scope,key,s.case.get('SYSTEM_MEASUREMENTS',scope).value=='US')
            placeholder=in_use(s.case,scope,key)[0] or filled or grey(s.case,scope,key,0,spec.template_example or '')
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
        FieldRows.show_waiting(self,field,key,scope,value)
        if not isinstance(field,QComboBox) and not field.property('su2_error'):
            field.setToolTip(help_text)
        field.setEnabled((active or repair) and not value.read_only and key!='CONFIG_LIST'
                         and not (isinstance(field,QCheckBox) and fixed))
        hint_row(label,field,key)
        if not isinstance(field,(QLineEdit,QComboBox,QCheckBox)):
            beside_first(label)
        form.addRow(label,field)
        if unread and (scope,key) not in doc.pending:
            from .field_errors import mark as flag
            flag([field],[f'SU2 cannot read this value: {original}. Correct it or remove it.'])
        if field.property('su2_error') or field.property('su2_warning'):
            from .box_notes import say
            say(field)                      # its row is on the page only now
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
            manage=QPushButton('Zones and meshes…')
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
            open_beside(self.library,self)
        except ValueError as exc:
            self.message.setText(shown(exc))
            self.message.show()

    def import_solution(self,scope):
        from .desktop_fluid_materials import SolutionImport
        try:
            if self.document.pending:
                raise ValueError('Apply pending edits before opening the material library.')
            self.library=SolutionImport(self,self.document,scope)
            open_beside(self.library,self)
        except ValueError as exc:
            self.message.setText(shown(exc))
            self.message.show()

    def wrapper(self):
        from .desktop_wrapper import WrapperDialog
        try:
            if self.document.pending:
                raise ValueError('Apply or revert pending edits before editing wrapper formulas.')
            self.wrapper_dialog=WrapperDialog(self.document)
            open_beside(self.wrapper_dialog,self)
        except ValueError as exc:
            self.message.setText(shown(exc))
            self.message.show()

    def inlet(self):
        from .desktop_inlet import InletDialog
        try:
            if self.document.pending:
                raise ValueError('Apply or revert pending edits before editing inlet formulas.')
            self.inlet_dialog=InletDialog(self.document)
            open_beside(self.inlet_dialog,self)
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
        open_beside(self.thermal_dialog,self)

    def import_material(self,scope,model):
        from .desktop_materials import HeatCapacityImport,SolidImport,TransportImport,LiquidImport
        if self.document.pending:
            self.message.show()
            self.message.setText('Apply pending edits before opening the material library.')
            return
        dialog={'liquid':LiquidImport,'solid':SolidImport,'cp':HeatCapacityImport}.get(model)
        self.library=(dialog(self,self.document,scope) if dialog else
                      TransportImport(self,self.document,scope,model))
        open_beside(self.library,self)

    def stage(self,scope,key,text,original,commit=False):
        pending=self.document.pending
        entered=text
        if isinstance(text,ListDraft):
            entered=text.filled(self.document.session.case.table.get(key))      # a new empty row is no change yet
        elif getattr(text,'blank',False) and getattr(original,'blank',False):
            entered=original
        if entered==original:
            pending.pop((scope,key),None)
        else:
            pending[scope,key]=text
        for group in self.document.groups:
            from shiboken6 import isValid
            if isValid(group):
                changed=getattr(group,'pending_changed',None)
                if changed is not None:
                    changed()
        editor=self.container.findChild(QWidget,'su2_'+('REF_ORIGIN_MOMENT_X' if key in MOMENT_KEYS else key)) if self.container is not None else None
        if editor is not None:
            mark(editor,key,text if (scope,key) in pending else None,original)
        if commit:
            self.apply()
        else:
            from .desktop_native import mirror
            mirror(self)

    def show_waiting(self,field,key,scope,value):
        """A coloured edge at the values that wait, also when the rows are built again."""
        from .numeric_fields import NumericDraft,components
        for each in MOMENT_KEYS if key==MOMENT_KEYS[0] else (key,):
            draft=self.document.pending.get((scope,each))
            if draft is not None:
                held=self.document.session.case.get(each,scope) if each!=key else value
                saved=NumericDraft(components(held.raw or '')) if held.is_set and isinstance(draft,NumericDraft) else NumericDraft(())
                mark(field,each,draft,saved)

    def editors(self,pending=None):
        """(key, editor) of the drafts of this zone that have a row here."""
        scope=self.scope.currentData() or 'master'
        for place,key in list(self.document.pending if pending is None else pending):
            editor=self.container.findChild(QWidget,'su2_'+key) if self.container is not None and place==scope else None
            if editor is not None:
                yield key,editor

    def go(self,target):
        """Show a box that needs a correction, also in a folded group."""
        node=target.parentWidget()
        while node is not None and node is not self:
            if isinstance(node,CollapsibleGroup):
                node.setCollapsed(False)
            node=node.parentWidget()
        target.setFocus()
        from .keep_place import area_of,show
        area=area_of(target)
        if area is not None:
            show(area,target)

    def apply(self):
        from .field_errors import corrections,plain,wrong
        boxes=[box for _,editor in self.editors() for box in wrong(editor)]
        if boxes:
            text,target=corrections(len(boxes)),boxes[0]
        else:
            target=None
            try:
                text=said(self.document.pending)
                self.document.current()
            except Exception as exc:
                text=plain(exc)
                failed=next((e for k,e in self.editors() if str(exc).startswith((k+' ',k+':',k+'='))),None)
                if failed is not None:
                    target=failed
        self.message.setText(text)
        self.message.show()
        if target is not None:
            self.go(target)             # after the line, which holds the page where it is
        # The status bar says it when the line is out of sight, as in a page that is not on the screen.
        if self.message.visibleRegion().isEmpty():
            from .save_notice import tell
            tell(text)


class ParameterGroup(FieldRows,CollapsibleGroup):
    def __init__(self,page,document,page_id,title='More settings'):
        super().__init__(title,'su2_'+page_id,page)
        self.document=document
        self.page_id=page_id
        self.body_widget=QWidget()
        self.column=QVBoxLayout(self.body_widget)
        self.column.setContentsMargins(0,0,0,0)
        self.scope=QComboBox()
        self.column.addWidget(self.scope)
        self.footing(page)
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
        self.column.insertWidget(1,body)        # below the choice of the zone
        layout=QVBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        doc=self.document
        session=doc.session
        self.note('')
        try:
            doc.sync()
        except ValueError as exc:
            self.note(shown(exc))
            return
        old=self.scope.currentText()
        self.scope.clear()
        self.scope.addItem('Whole case','master')
        for ident,name in session.zones().items():
            self.scope.addItem(name,ident)
        self.scope.setCurrentText(old)
        self.scope.setVisible(self.scope.count()>1)
        scope=self.scope.currentData()
        needs_solver=(scope=='master' and session.case.get('SOLVER',scope).value in (None,'NONE'))
        from .desktop_config import missing_zone_solver
        if self.page_id=='general' and missing_zone_solver(session.case,scope):
            needs_solver=True
            self.note(f'{session.case.zone_filename(scope)} inherits MULTIPHYSICS. '
                      'Choose a physical solver under Physics.')
        elif needs_solver:
            self.note('Choose the Flow Type at the top of the page, or another solver under Physics.' if self.page_id=='general'
                      else 'Choose the Flow Type on the General page first.')
        nav=session.nav
        page=next(p for section in nav.sections for p in section.pages if p.id==self.page_id)
        def visible(test,node):
            return test(node,session.case,scope,nav.definitions)
        from .desktop_material_page import idle as unread
        from .page_order import in_column
        if not hasattr(self,'places'):
            from .desktop_native import location
            self.places=location(nav)
        above=in_column(doc,scope,self.places,self.page_id) if getattr(self.parentWidget(),'su2_parameters',None) is self else ()
        for panel in page.panels:
            for group in panel.groups:
                normal=(visible(page_visible,page) and visible(panel_visible,panel)
                        and visible(group_visible,group))
                rows=[]
                for entry in group.items:
                    key=entry.key
                    if key in above:
                        continue                # its box is in the column of this page or of another one
                    if key in DESIGN_RECORDS and not session.case.get(key,scope).read_only:
                        continue                # the list of the same page edits it
                    if scope=='master' and key in ('SOLVER','TIME_DOMAIN','KIND_TURB_MODEL') and doc.bound:
                        continue
                    if not show_row(session.case,scope,key,doc.pending):
                        continue
                    active=normal and key in session.active[scope] and not unread(session.case,key,scope)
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
                section.setBodyWidget(fields)
                for key,active in rows:
                    self.field(form,key,scope,active)
                note=ignored_adjoint(session.case,scope,[key for key,_ in rows])
                if note:
                    text=QLabel(note)
                    text.setObjectName('su2_ignored_note')
                    text.setWordWrap(True)
                    form.addRow(text)
                if (section.objectName() in expanded or any((scope,k) in doc.pending for k,_ in rows)
                        or (needs_solver and any(k=='SOLVER' for k,_ in rows))):
                    section.setCollapsed(False)
        if self.page_id=='monitors':
            from .boundary_uses import add as add_table
            add_table(self,body,scope)
        if not layout.count() and not needs_solver:
            self.note('This page has no more settings in the current case.')
        FormColumns.again(self)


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
